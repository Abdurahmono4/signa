import torch,json,time,sys,hashlib
from torch import nn
from torch.nn import functional as F
from train import HERE,load,sha,batches,metrics,SIZES,save
from prepare import words,Model
from run import retrieval
import numpy as np
from torch.nn.utils.rnn import pack_padded_sequence,pad_packed_sequence
torch.set_num_threads(4)
torch.use_deterministic_algorithms(True)
seed=1729
cfg=dict(seed=seed,batch=128,epochs=3,hidden=64,lr=.003,drop_prev=.35)
checks=json.loads((HERE/'checks.json').read_text())
for k in ('manifest','vocab'):
    assert sha(HERE/(k+'.json'))==checks[k+'_sha256']
rows=json.loads((HERE/'manifest.json').read_text(encoding='utf8'))['splits']
for key in ('id','source','token_sha256','text'):
    def vals(s):
        return {tuple(words(r[key])) if key=='text' else r[key] for r in rows[s]}
    assert not vals('train').intersection(vals('val'))
data={s:load(s,checks) for s in ('train','val')}
vocab=json.loads((HERE/'vocab.json').read_text())
rgb = '--rgb' in sys.argv
if rgb:
    from paired_dl import load as load_rgb
    complete = '--complete' in sys.argv
    if complete:
        if not (HERE/'paired_rgb/complete_views_v2/summary.json').is_file():
            raise ValueError('Prepare and validate the full training snapshot first')
        from rgb_supervision import build,extra_steps
        keys,features,available,extra_text=build(rows['train'],vocab,cfg)
        mask=available[:len(rows['train'])].any(1)
        cfg.update(rgb_weight=.1,matched=int(mask.sum()),complete=True)
    else:
        measured = load_rgb(complete,None)['train']
        lookup = {r[0]:r[3] for r in measured}
        mask = torch.tensor([r['id'] in lookup for r in rows['train']])
        raw = torch.tensor([lookup.get(r['id'], [0.]*64) for r in rows['train']])
        assert mask.sum()>1 and torch.isfinite(raw).all()
        center = raw[mask].mean(0)
        scale = raw[mask].std(0).clamp_min(.0001)
        features = (raw-center)/scale
        cfg.update(rgb_weight=.1, matched=int(mask.sum()), complete=complete,
                   rgb_sha256=hashlib.sha256(raw.numpy().tobytes()+mask.numpy().tobytes()).hexdigest())
        available=mask[:,None].expand_as(features)
    print('RGB supervision',cfg['matched'],flush=True)
out=HERE/'runs'/(('rgb-attention-' if rgb else 'attention-')+str(time.time_ns()))
out.mkdir(parents=True)
print(out,flush=True)
save(out/'config.json',dict(**cfg,checks=checks))
class Attention(Model):
    def __init__(self):
        super().__init__(len(vocab)+2,64)
        self.mix=nn.Linear(128,64)
    def encode(self,x,l):
        enc,h=self.encoder(pack_padded_sequence(self.text(x),l,batch_first=True,enforce_sorted=False))
        self.keys=pad_packed_sequence(enc,batch_first=True)[0]
        self.mask=torch.arange(x.size(1))[None,None,:]>=l[:,None,None]
        return h,self.length(h[0]).squeeze(-1)
    def step(self,prev,h):
        x=torch.cat([emb(prev[:,:,j]) for j,emb in enumerate(self.emb)],-1)
        if self.training:
            x=F.dropout1d(x,p=cfg['drop_prev'])
        z,h=self.decoder(x,h)
        a=(z@self.keys.transpose(1,2)/8).masked_fill(self.mask,-torch.inf).softmax(-1)
        y=z+torch.tanh(self.mix(torch.cat([z,a@self.keys],-1)))
        return [head(y) for head in self.heads],h
def targets(s):
    d=data[s]
    return [d['motion'][a:b] for a,b in zip(d['motion_offsets'],d['motion_offsets'][1:])]
truth=targets('val')
def rep(pred):
    entries=[(p[1:]==p[:-1]).mean(0) for p in pred if len(p)>1]
    return np.mean(entries,0).tolist() if entries else None
def evaluate(pred):
    return dict(**metrics(pred,truth),repeats=rep(pred))
def fit(smoke):
    torch.manual_seed(seed)
    m=Attention()
    params=list(m.parameters())
    if rgb:
        with torch.random.fork_rng(devices=[]):
            auxiliary=nn.Linear(64,64)
        params+=list(auxiliary.parameters())
        save(out/'matched.json',[r['id'] for r,ok in zip(rows['train'],mask) if ok])
        if complete:
            save(out/'all_views.json',dict(ids=keys,front=available[:,0].tolist(),side=available[:,-1].tolist()))
    opt=torch.optim.Adam(params,lr=cfg['lr'])
    best=float('inf')
    logs=[]
    start=time.perf_counter()
    for e in range(1,2 if smoke else cfg['epochs']+1):
        log={'epoch':e}
        for s in ('train','val'):
            train=s=='train'
            m.train(train)
            order=torch.randperm(len(rows[s])) if train else torch.arange(len(rows[s]))
            if smoke:order=order[:32]
            total=le=steps=0
            pred=[]
            seen=0
            rgb_total=0.
            matched=0
            if train and rgb and complete and not smoke:
                observed=torch.zeros_like(available,dtype=torch.int16)

            with torch.set_grad_enabled(train):
                for x,l,y,n in batches(data[s],order,cfg['batch']):
                    h,lp=m.encode(x,l)
                    bos=torch.tensor(SIZES).expand(len(x),1,3)
                    logits,_=m.step(torch.cat([bos,y[:,:-1].clamp_min(0)],1),h)
                    ce=sum(F.cross_entropy(z.transpose(1,2),y[:,:,j]) for j,z in enumerate(logits))/3
                    err=F.smooth_l1_loss(lp,n.float().log())
                    loss=ce+.25*err
                    if rgb and train:
                        ids=order[seen:seen+len(x)]
                        seen+=len(x)
                        if complete and not smoke:
                            observed[ids]+=available[ids].short()
                        valid=mask[ids]
                        if valid.any():
                            aux=(auxiliary(h[0])-features[ids]).square()[available[ids]].mean()
                            loss=loss+cfg['rgb_weight']*aux
                            matched+=int(valid.sum())
                            rgb_total+=aux.item()*int(valid.sum())
                    assert torch.isfinite(loss)
                    total+=ce.item()*n.sum().item()
                    steps+=n.sum().item()
                    le+=err.item()*len(n)
                    if train:
                        opt.zero_grad()
                        loss.backward()
                        nn.utils.clip_grad_norm_(params,1,error_if_nonfinite=True)
                        opt.step()
                    else:
                        lens=lp.clamp(0,np.log(100)).exp().round().long()
                        prev=bos
                        seq=[]
                        for _ in range(int(lens.max())):
                            heads,h=m.step(prev,h)
                            prev=torch.stack([a.argmax(-1) for a in heads],-1)
                            seq.append(prev)
                        pred.extend(a[:int(k)] for a,k in zip(torch.cat(seq,1).numpy(),lens))
            if train and rgb and not smoke:
                assert matched==int(mask.sum()) and seen==len(rows['train'])
                log.update(rgb_samples=matched,rgb_mse=rgb_total/matched)
                if complete and extra_text:
                    log['extra_mse']=extra_steps(m,auxiliary,params,opt,extra_text,
                        features[seen:],available[seen:],cfg['rgb_weight'],observed[seen:])
                if complete:
                    if not torch.equal(observed,available.short()):
                        raise ValueError('Skipped or double-counted camera features')
                    log.update(front_views=int(observed[:,0].sum()),side_views=int(observed[:,32].sum()),
                               video_ids=int(observed.any(1).sum()),extra_ids=len(extra_text))
                    save(out/f'coverage-{e}.json',dict(ids=keys,front=observed[:,0].tolist(),side=observed[:,32].tolist()))
            log[s+'_loss']=total/steps+.25*le/len(order)
        if smoke:
            assert len(pred)==32
            print('smoke OK',flush=True)
            return
        log.update(evaluate(pred))
        log['seconds']=time.perf_counter()-start
        logs.append(log)
        save(out/'epochs.json',logs)
        if log['macro_edit']<best:
            best=log['macro_edit']
            torch.save(dict(state=m.state_dict(),config=cfg,epoch=e,vocab=vocab),out/'best.pt')
            save(out/'best_predictions.json',[a.tolist() for a in pred])
        print(log,flush=True)
    m.load_state_dict(torch.load(out/'best.pt',weights_only=True)['state'])
if __name__=='__main__':
    fit(True)
    if not rgb:
        base=evaluate(retrieval(rows['train'],rows['val'],targets('train')))
        base['reference_repeats']=rep([a.numpy() for a in truth])
        save(out/'tfidf.json',base)
        print(base,flush=True)
    if '--smoke-only' not in sys.argv:
        fit(False)
