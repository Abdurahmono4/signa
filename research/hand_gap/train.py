"""Offline 2D gap restoration pilot. No hidden targets in model inputs."""
import hashlib
import json
import time
from pathlib import Path
import numpy as np
import torch
from torch import nn

ROOT=Path(__file__).resolve().parent
TIPS=[4,8,12,16,20]
GAPS=(2,4,8)


def load(split):
    base=ROOT/'data'
    info=json.loads((base/f'{split}.json').read_text())
    data=np.load(base/f'{split}.npy',allow_pickle=False)
    if hashlib.sha256(data.tobytes()).hexdigest()!=info['sha']:
        raise ValueError('Feature mismatch')
    assert data.shape==(len(info['rows']),12,21,2) and np.isfinite(data).all()
    return torch.from_numpy(data),info


def task(x,gap):
    start=(12-gap)//2
    end=start+gap
    alpha=torch.arange(1,gap+1).view(1,gap,1,1)/(gap+1)
    base=x.clone()
    base[:,start:end]=torch.lerp(x[:,start-1:start],x[:,end:end+1],alpha)
    mask=torch.zeros(len(x),12,1)
    mask[:,start:end]=1
    shift=base-base[:,start-1:start]
    velocity=torch.diff(base,dim=1,prepend=base[:,:1])
    inp=torch.cat([shift.flatten(2),velocity.flatten(2),mask],2)
    return inp.transpose(1,2),base,mask[:,:,0].bool()


class Refine(nn.Module):
    def __init__(self):
        super().__init__()
        self.layers=nn.Sequential(nn.Conv1d(85,48,3,padding=1),nn.GELU(),
            nn.Conv1d(48,48,3,dilation=2,padding=2),nn.GELU(),
            nn.Conv1d(48,48,3,dilation=4,padding=4),nn.GELU(),nn.Conv1d(48,42,1))
        nn.init.zeros_(self.layers[-1].weight)
        nn.init.zeros_(self.layers[-1].bias)

    def forward(self,x,gap):
        inp,base,mask=task(x,gap)
        residual=self.layers(inp).transpose(1,2).reshape_as(x)
        return base+residual*mask[:,:,None,None],base,mask


@torch.no_grad()
def evaluate(model,x):
    model.eval()
    result={}
    for g in GAPS:
        pred,base,mask=model(x,g)
        assert torch.equal(pred[~mask],x[~mask])
        def error(data):
            return (data[mask][:,TIPS]-x[mask][:,TIPS]).norm(dim=-1).mean().item()*100
        result[str(g)]=[error(base),error(pred)]
    return result


def main():
    torch.set_num_threads(3)
    torch.use_deterministic_algorithms(True)
    x,tr=load('train')
    v,va=load('val')
    assert not {r[1] for r in tr['rows']}&{r[1] for r in va['rows']}
    assert tr['manifest']==va['manifest']
    dest=ROOT/'runs'/str(time.time_ns())
    dest.mkdir(parents=True)
    print(dest,len(x),len(v),flush=True)
    # Check hidden values cannot affect features or interpolation.
    for g in GAPS:
        q=x[:4].clone()
        inp,base,mask=task(q,g)
        q[mask]+=100
        inp2,base2,_=task(q,g)
        assert torch.equal(inp,inp2) and torch.equal(base,base2)
    for seed in (1729,1730,1731):
        torch.manual_seed(seed)
        model=Refine()
        opt=torch.optim.AdamW(model.parameters(),lr=.002)
        best=float('inf')
        logs=[]
        start=time.perf_counter()
        path=dest/f'{seed}.pt'
        for epoch in range(12):
            model.train()
            total=0
            for j,ix in enumerate(torch.randperm(len(x)).split(128)):
                batch=x[ix]
                g=GAPS[(j+epoch)%3]
                pred,_,mask=model(batch,g)
                loss=nn.functional.smooth_l1_loss(pred[mask],batch[mask],beta=.03)
                opt.zero_grad()
                loss.backward()
                nn.utils.clip_grad_norm_(model.parameters(),1,error_if_nonfinite=True)
                opt.step()
                total+=len(ix)*loss.item()
            ev=evaluate(model,v)
            score=sum(pair[1] for pair in ev.values())/3
            row=dict(epoch=epoch+1,loss=total/len(x),val=ev,mean=score,seconds=time.perf_counter()-start)
            logs.append(row)
            if score<best:
                best=score
                torch.save(dict(state=model.state_dict(),seed=seed,train=tr['sha'],val=va['sha'],metrics=row),path)
            (dest/f'{seed}.json').write_text(json.dumps(logs,indent=2))
        ck=torch.load(path,weights_only=True)
        model.load_state_dict(ck['state'])
        assert evaluate(model,v)==ck['metrics']['val']
        print(seed,ck['metrics'],flush=True)


if __name__=='__main__':
    main()
