"""One full CPU distillation pass. Atomic resume by completed batch, train only."""
import hashlib, json, os, sys, time, msvcrt
from local_decoder import Decoder, torch, HERE, OUT, np, Path
from pose_targets import teacher

RUN=OUT/'full'
RUN.mkdir(exist_ok=True)
def save(name,state):
    tmp=RUN/(name+'.tmp')
    torch.save(state,tmp)
    tmp.replace(RUN/name)

def run(root):
    torch.manual_seed(1729)
    torch.set_num_threads(3)
    torch.use_deterministic_algorithms(True)
    checks=json.loads((HERE/'checks.json').read_text())
    def check(name,sha):
        p=HERE/name
        if hashlib.sha256(p.read_bytes()).hexdigest()!=sha:raise ValueError(name)
        return p
    rows=json.loads(check('manifest.json',checks['manifest_sha256']).read_text('utf8'))['splits']
    for k in ('id','source','token_sha256'):
        assert not set(r[k] for r in rows['train']).intersection(r[k] for r in rows['val'])
    def batches(split):
        with np.load(check(split+'.npz',checks[split]['sha256'])) as d:
            off=d['motion_offsets']
            x=torch.tensor(d['motion']).long()
        assert len(off)-1==len(rows[split]) and off[0]==0 and off[-1]==len(x)
        sizes=np.diff(off)
        assert sizes.min()>0 and sizes.max()<=100
        groups=[]
        for length in np.unique(sizes):
            ix=np.flatnonzero(sizes==length)
            for start in range(0,len(ix),16):
                groups.append(torch.stack([x[off[i]:off[i+1]] for i in ix[start:start+16]]))
        np.random.default_rng(1729).shuffle(groups)
        return groups
    train=batches('train')
    validation=batches('val')
    initial=torch.load(OUT/'decoder.pt',weights_only=True)
    assert initial['teacher']==teacher.CHECKPOINT_SHA256
    mean,scale=initial['mean'],initial['scale']
    student=Decoder()
    student.load_state_dict(initial['state'])
    opt=torch.optim.AdamW(student.parameters(),lr=.0005)
    state=dict(next_batch=0,seen=0,checks=checks,teacher=initial['teacher'],mean=mean,scale=scale,
               pilot=hashlib.sha256((OUT/'decoder.pt').read_bytes()).hexdigest())
    if (RUN/'last.pt').exists():
        saved=torch.load(RUN/'last.pt',weights_only=True)
        assert all(saved[k]==state[k] for k in ('checks','teacher','pilot'))
        state=saved
        student.load_state_dict(saved['state'])
        opt.load_state_dict(saved['optimizer'])
        assert state['seen']==sum(len(b) for b in train[:state['next_batch']])
    print('resume',state['seen'],'train',sum(map(len,train)),'val',sum(map(len,validation)),flush=True)
    teacher._check_source(root/'source')
    sys.path.insert(0,str(root/'source'))
    path=root/'assets/sft_how2sign.ckpt'
    teacher._verify_checkpoint(path)
    nets=teacher.load_motion_decoders(teacher._load_state(path,torch,np))
    mu,std=[teacher._load_stats(root/'assets'/file,torch) for file in ('mean.pt','std.pt')]
    @torch.no_grad()
    def targets(x):
        body,left,right=[net.decode(x[:,:,j].contiguous()) for j,net in enumerate(nets)]
        y=torch.cat([body[:,:,:30],left,right,body[:,:,30:]],2)*std+mu
        assert y.shape==(len(x),4*x.size(1),133) and torch.isfinite(y).all()
        return (y-mean)/scale
    probe=next(b for b in train if len(b)>1)
    torch.testing.assert_close(targets(probe[:2])[:1],targets(probe[:1]),rtol=.001,atol=.001)
    start=time.monotonic()
    for i in range(state['next_batch'],len(train)):
        x=train[i]
        error=student(x)-targets(x)
        loss=error.square().mean()+.2*error.diff(dim=1).square().mean()
        assert torch.isfinite(loss)
        opt.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(student.parameters(),1,error_if_nonfinite=True)
        opt.step()
        state.update(next_batch=i+1,seen=state['seen']+len(x))
        if i==0 or (i+1)%16==0 or i+1==len(train):
            state.update(state=student.state_dict(),optimizer=opt.state_dict())
            save('last.pt',state)
            print('trained',state['seen'],'batch',i+1,'of',len(train),'loss',round(loss.item(),5),'elapsed',round(time.monotonic()-start),flush=True)
    assert state['seen']==len(rows['train'])
    student.eval()
    pilot=Decoder()
    pilot.load_state_dict(initial['state'])
    pilot.eval()
    scores=np.zeros(3)
    count=0
    with torch.no_grad():
        for x in validation:
            y=targets(x)
            scores+=[err.square().sum().item() for err in (y,pilot(x)-y,student(x)-y)]
            count+=y.numel()
    summary=dict(train=state['seen'],val=len(rows['val']),mse_mean_pilot_final=(scores/count).tolist())
    (RUN/'metrics.json').write_text(json.dumps(summary,indent=2))
    save('decoder.pt',dict(state=student.state_dict(),mean=mean,scale=scale,teacher=initial['teacher']))
    print(summary,flush=True)

if __name__=='__main__':
    with (RUN/'train.lock').open('a+b') as f:
        f.seek(0)
        msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        run(Path(sys.argv[1]).resolve())
