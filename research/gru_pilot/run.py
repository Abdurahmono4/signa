"""CPU-only, train/validation How2Sign token pilot. Run with --smoke first."""
import argparse, collections, csv, hashlib, json, math, platform, random, re, sys, time
from pathlib import Path
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F
from torch.nn.utils.rnn import pad_sequence, pack_padded_sequence

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'backend/app/inference'))
from reference_tokens import ARCHIVE_NAME, ARCHIVE_SHA256, open_verified, read_tokens

DATA = ROOT / 'datasets/how2sign'
SIZES = (96, 192, 192)
def save(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding='utf8')

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def words(text):
    return re.findall(r"[a-z0-9]+", text.lower())

def prepare(cfg, out):
    pools, hashes, counts = {}, {}, {}
    with open_verified(DATA/'madis-reference'/ARCHIVE_NAME) as archive:
        for split in ('train','val'):
            path = DATA/f'how2sign_realigned_{split}.csv'
            hashes[path.name] = sha(path)
            pool, seen = [], set()
            for row in csv.DictReader(path.open(encoding='utf-8-sig'), delimiter='\t'):
                name = row['SENTENCE_NAME']
                if name in seen: raise ValueError(f'Duplicate ID {name}')
                seen.add(name)
                try: codes = read_tokens(archive,name)
                except KeyError: continue
                text = row['SENTENCE'].strip()
                if not words(text): continue
                pool.append(dict(id=name,source=row['VIDEO_ID'],view=row['VIDEO_NAME'],text=text,
                                 length=len(codes),token_sha256=hashlib.sha256(codes.tobytes()).hexdigest()))
            pools[split] = pool
            counts[split] = len(pool)
        def keys(pool, key): return {key(r) for r in pool}
        keytext = lambda r:' '.join(words(r['text']))
        traintexts = keys(pools['train'],keytext)
        shared_sources = keys(pools['train'],lambda r:r['source']) & keys(pools['val'],lambda r:r['source'])
        shared_texts = traintexts & keys(pools['val'],keytext)
        pools['val'] = [r for r in pools['val'] if keytext(r) not in traintexts and r['source'] not in shared_sources]
        splits, arrays = {}, {}
        for split,pool in pools.items():
            pool.sort(key=lambda r:hashlib.sha256(f"{cfg['seed']}:{split}:{r['id']}".encode()).digest())
            splits[split] = pool[:cfg[split]]
            assert len(splits[split]) == cfg[split]
            arrays[split] = [torch.from_numpy(read_tokens(archive,r['id']).astype('int64')) for r in splits[split]]
    save(out/'manifest.json',dict(splits=splits,eligible=counts,csv_sha256=hashes,archive_sha256=ARCHIVE_SHA256,
        shared_source_ids=sorted(shared_sources),shared_normalized_text_count=len(shared_texts),
        signer_check='No explicit signer ID in CSV; signer-disjointness unverified'))
    return splits,arrays

class Model(nn.Module):
    def __init__(self,vocab,h):
        super().__init__()
        self.text = nn.Embedding(vocab,48,padding_idx=0)
        self.encoder = nn.GRU(48,h,batch_first=True)
        self.emb = nn.ModuleList(nn.Embedding(k+1,16) for k in SIZES)
        self.decoder = nn.GRU(48,h,batch_first=True)
        self.heads = nn.ModuleList(nn.Linear(h,k) for k in SIZES)
        self.length = nn.Linear(h,1)
    def encode(self,x,lens):
        _,h = self.encoder(pack_padded_sequence(self.text(x),lens,batch_first=True,enforce_sorted=False))
        return h,self.length(h[0]).squeeze(-1)
    def step(self,prev,h):
        x=torch.cat([emb(prev[:,:,j]) for j,emb in enumerate(self.emb)],-1)
        y,h=self.decoder(x,h)
        return [head(y) for head in self.heads],h

def distance(a,b):
    prev=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        cur=[i]
        for j,y in enumerate(b,1):
            cur.append(min(prev[j]+1,cur[-1]+1,prev[j-1]+(x!=y)))
        prev=cur
    return prev[-1]

def metrics(pred,truth):
    edits=[]; lengths=[]; valid=[]
    for a,t in zip(pred,truth):
        b=t.numpy()
        edits.append([distance(a[:,j].tolist(),b[:,j].tolist())/len(b) for j in range(3)])
        lengths.append(abs(len(a)-len(b)))
        valid.append(1<=len(a)<=100 and np.all((a>=0)&(a<np.array(SIZES))))
    e=np.mean(edits,0)
    return dict(edit=e.tolist(),macro_edit=float(e.mean()),length_mae=float(np.mean(lengths)),valid_rate=float(np.mean(valid)))

def retrieval(train,val,targets):
    docs=[collections.Counter(words(r['text'])) for r in train]
    df=collections.Counter(w for d in docs for w in d)
    idf={w:math.log((1+len(docs))/(1+n))+1 for w,n in df.items()}
    postings=collections.defaultdict(list)
    def vector(d):
        v={w:n*idf[w] for w,n in d.items() if w in idf}
        norm=math.sqrt(sum(x*x for x in v.values())) or 1
        return {w:x/norm for w,x in v.items()}
    for i,d in enumerate(docs):
        for w,x in vector(d).items():postings[w].append((i,x))
    result=[]
    for row in val:
        score=np.zeros(len(docs))
        for w,x in vector(collections.Counter(words(row['text']))).items():
            for i,y in postings[w]:score[i]+=x*y
        result.append(targets[int(score.argmax())].numpy())
    return result

def run(smoke):
    cfg=json.loads((HERE/'config.json').read_text())
    if smoke: cfg.update(train=24,val=8,epochs=1,batch=8)
    out=HERE/('smoke' if smoke else 'pilot')
    if not smoke and not (HERE/'smoke/results.json').exists():raise RuntimeError('Run smoke first')
    out.mkdir(exist_ok=True)
    torch.manual_seed(cfg['seed']);random.seed(cfg['seed']);np.random.seed(cfg['seed'])
    torch.set_num_threads(cfg['threads']);torch.use_deterministic_algorithms(True)
    splits,y=prepare(cfg,out)
    vocab={w:i+2 for i,w in enumerate(sorted({w for r in splits['train'] for w in words(r['text'])}))}
    texts={s:[torch.tensor([vocab.get(w,1) for w in words(r['text'])]) for r in rows] for s,rows in splits.items()}
    model=Model(len(vocab)+2,cfg['hidden']);opt=torch.optim.Adam(model.parameters(),lr=cfg['lr'])
    def batch(split,ix):
        x=[texts[split][i] for i in ix];t=[y[split][i] for i in ix]
        return pad_sequence(x,batch_first=True),torch.tensor(list(map(len,x))),pad_sequence(t,batch_first=True,padding_value=-100),torch.tensor(list(map(len,t)))
    bos=torch.tensor(SIZES).view(1,1,3)
    def epoch(split):
        train=split=='train'; model.train(train); order=torch.randperm(len(y[split])).tolist() if train else list(range(len(y[split])))
        sums=np.zeros(2);nt=0
        with torch.set_grad_enabled(train):
            for i in range(0,len(order),cfg['batch']):
                x,l,t,n=batch(split,order[i:i+cfg['batch']]);h,lp=model.encode(x,l)
                prev=torch.cat([bos.expand(len(t),1,3),t[:,:-1].clamp_min(0)],1)
                logits,_=model.step(prev,h)
                ce=sum(F.cross_entropy(z.transpose(1,2),t[:,:,j],ignore_index=-100) for j,z in enumerate(logits))/3
                le=F.smooth_l1_loss(lp,n.float().log());loss=ce+cfg['length_weight']*le
                if not torch.isfinite(loss): raise ValueError('Nonfinite loss')
                if train:
                    opt.zero_grad();loss.backward();nn.utils.clip_grad_norm_(model.parameters(),1);opt.step()
                sums += [ce.item()*n.sum().item(),le.item()*len(n)];nt+=n.sum().item()
        return sums[0]/nt+cfg['length_weight']*sums[1]/len(order)
    @torch.no_grad()
    def predict():
        result=[]
        for i in range(0,len(y['val']),cfg['batch']):
            x,l,_,_=batch('val',range(i,min(i+cfg['batch'],len(y['val']))))
            h,lp=model.encode(x,l);n=lp.clamp(0,math.log(100)).exp().round().long();prev=bos.expand(len(x),1,3);seq=[]
            for _ in range(int(n.max())):
                logits,h=model.step(prev,h);prev=torch.stack([z.argmax(-1) for z in logits],-1);seq.append(prev)
            arr=torch.cat(seq,1).numpy();result.extend(a[:int(k)] for a,k in zip(arr,n))
        return result
    baseline=metrics(retrieval(splits['train'],splits['val'],y['train']),y['val'])
    start=time.perf_counter();best=float('inf');logs=[]
    for e in range(1,cfg['epochs']+1):
        tr=epoch('train');vl=epoch('val');score=metrics(predict(),y['val'])
        log=dict(epoch=e,train_loss=tr,val_loss=vl,**score,seconds=time.perf_counter()-start)
        logs.append(log);save(out/'epochs.json',logs);print(log,flush=True)
        if score['macro_edit']<best:
            best=score['macro_edit'];chosen=log
            torch.save(dict(state=model.state_dict(),config=cfg,vocab=vocab,epoch=e,manifest_sha256=sha(out/'manifest.json')),out/'best.pt')
    save(out/'results.json',dict(best=chosen,retrieval=baseline,train_and_eval_seconds=time.perf_counter()-start,
        config=cfg,script_sha256=sha(Path(__file__)),torch=torch.__version__,numpy=np.__version__,python=platform.python_version()))
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--smoke',action='store_true');run(ap.parse_args().smoke)
