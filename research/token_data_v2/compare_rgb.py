"""Validation-only paired bootstrap by source. Positive delta favors neural model."""
import sys
from paired_dl import *

def compare(out):
    torch.set_num_threads(3)
    info=json.loads((out/'result.json').read_text())
    ids=json.loads((out/'ids.json').read_text())
    data=load(info.get('mode')=='complete',None,info.get('view','paired'))
    for s in ids:
        index={r[0]:r for r in data[s]}
        data[s]=[index[k] for k in ids[s]]
    assert digest(json.dumps(data).encode())==info['data_hash']
    ck=torch.load(out/'best.pt',map_location='cpu',weights_only=True)
    model=network(len(ck['vocab'])+2,len(ck['center']))
    model.load_state_dict(ck['state'])
    model[0].padding_idx=0
    model.eval()
    words=[torch.tensor([ck['vocab'].get(w,0)+1 for w in r[2]]) for r in data['val']]
    with torch.no_grad():
        pred=(ck['center']+ck['scale']*model(nn.utils.rnn.pad_sequence(words,batch_first=True))).clamp_min(0)
    top=Counter(w for r in data['train'] for w in r[2]).most_common(512)
    cols={w:i for i,(w,_) in enumerate(top)}
    def design(s):
        x=torch.zeros(len(data[s]),512)
        for i,row in enumerate(data[s]):
            for w,n in Counter(row[2]).items():
                if w in cols:x[i,cols[w]]=n/len(row[2])
        return x,torch.tensor([r[3] for r in data[s]])
    x,y=design('train')
    v,t=design('val')
    v-=x.mean(0)
    x-=x.mean(0)
    avg=y.mean(0)
    weight=torch.linalg.solve(x.T@x+torch.eye(512),x.T@(y-avg))
    mse=lambda a:(a-t).square().mean(1).numpy()
    errors=np.stack([mse(avg),mse((avg+v@weight).clamp_min(0)),mse(pred)],1)
    assert abs(np.sqrt(errors[:,2].mean())-info['val_rmse'])<1e-5
    src=np.array([r[1] for r in data['val']])
    groups=np.stack([errors[src==s].mean(0) for s in np.unique(src)])
    rng=np.random.default_rng(1729)
    scores=np.sqrt(groups[rng.integers(len(groups),size=(5000,len(groups)))].mean(1))
    result=dict(order=['mean','word_frequency_ridge','neural'],sources=len(groups),
        clip_rmse=np.sqrt(errors.mean(0)).tolist(),source_rmse=np.sqrt(groups.mean(0)).tolist(),
        source_baseline_minus_neural_ci95=np.quantile(scores[:,:2]-scores[:,2:], [.025,.975],axis=0).T.tolist())
    print(result)
    write(out/'comparison.json',result)
if __name__=='__main__':compare(Path(sys.argv[1]))
