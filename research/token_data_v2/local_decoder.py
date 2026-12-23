"""Research only. Local temporal decoder trained against MaDiS-decoded reference poses."""
import torch, json, time, numpy as np
from pathlib import Path
from torch import nn
from torch.nn.utils.rnn import pad_sequence
HERE=Path(__file__).resolve().parent
OUT=HERE/'local_pose'

class Decoder(nn.Module):
    def __init__(self):
        super().__init__()
        self.emb=nn.ModuleList(nn.Embedding(k+1,48,padding_idx=k) for k in (96,192,192))
        self.net=nn.Sequential(nn.Conv1d(144,160,3,padding=1),nn.SiLU(),
            nn.Conv1d(160,160,3,padding=1),nn.SiLU(),nn.Conv1d(160,532,1))
    def forward(self,x):
        z=torch.cat([layer(x[:,:,i]) for i,layer in enumerate(self.emb)],-1)
        return self.net(z.transpose(1,2)).transpose(1,2).reshape(len(x),-1,133)

def load(split,count):
    rows=[]
    for i in range(count):
        with np.load(OUT/f'{split}-{i}.npz') as d:
            rows.append((torch.tensor(d['x']).long(),torch.tensor(d['y']),str(d['id']),str(d['teacher'])))
    return rows

def train():
    torch.manual_seed(1729)
    torch.use_deterministic_algorithms(True)
    torch.set_num_threads(3)
    a,b=load('train',384),load('val',32)
    assert not {r[2] for r in a}&{r[2] for r in b} and len({r[3] for r in a+b})==1
    y=torch.cat([r[1] for r in a])
    mean,scale=y.mean(0),y.std(0).clamp_min(.01)
    model=Decoder()
    opt=torch.optim.AdamW(model.parameters(),lr=.003)
    logs=[]
    best=float('inf')
    start=time.perf_counter()
    for epoch in range(1,31):
        for training,rows in [(True,a),(False,b)]:
            model.train(training)
            total=steps=0
            order=torch.randperm(len(rows)) if training else torch.arange(len(rows))
            with torch.set_grad_enabled(training):
                for batch in order.split(32):
                    seq=[rows[i] for i in batch]
                    x=pad_sequence([r[0] for r in seq],batch_first=True,padding_value=-1)
                    mask=(x[:,:,0]>=0).repeat_interleave(4,1)
                    x=torch.where(x<0,torch.tensor([96,192,192]),x)
                    target=pad_sequence([r[1] for r in seq],batch_first=True)
                    pred=model(x)
                    err=pred-(target-mean)/scale
                    loss=err[mask].square().mean()+.2*err.diff(dim=1)[mask[:,1:]].square().mean()
                    assert torch.isfinite(loss)
                    if training:
                        opt.zero_grad()
                        loss.backward()
                        opt.step()
                    total+=float(err[mask].detach().square().sum())
                    steps+=int(mask.sum())*133
            if training: train_mse=total/steps
        val=total/steps
        logs.append(dict(epoch=epoch,train_mse=train_mse,val_mse=val))
        if val<best:
            best=val
            torch.save(dict(state=model.state_dict(),mean=mean,scale=scale,epoch=epoch,teacher=a[0][3]),OUT/'decoder.tmp')
            (OUT/'decoder.tmp').replace(OUT/'decoder.pt')
        if epoch%5==0:print(logs[-1],flush=True)
    baseline=float(((torch.cat([r[1] for r in b])-mean)/scale).square().mean())
    summary=dict(train=len(a),validation=len(b),mean_mse=baseline,best_mse=best,seconds=time.perf_counter()-start)
    (OUT/'decoder.json').write_text(json.dumps(dict(summary=summary,epochs=logs),indent=2))
    print(summary)
if __name__=='__main__':train()
