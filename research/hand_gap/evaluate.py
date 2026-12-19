"""Paired source-cluster bootstrap on validation. Positive differences favour TCN."""
import sys
from pathlib import Path
import numpy as np
import torch
import json
from train import load, Refine, GAPS, TIPS

def main(folder):
    torch.set_num_threads(3)
    x,info=load('val')
    tr=load('train')[1]
    models=[]
    for seed in (1729,1730,1731):
        ck=torch.load(folder/f'{seed}.pt',map_location='cpu',weights_only=True)
        assert ck['train']==tr['sha'] and ck['val']==info['sha']
        m=Refine()
        m.load_state_dict(ck['state'])
        models.append(m.eval())
    errors=[]
    with torch.no_grad():
        for g in GAPS:
            pred,base,mask=models[0](x,g)
            def score(p):
                return (p[mask][:,TIPS]-x[mask][:,TIPS]).norm(dim=-1).reshape(len(x),-1).mean(1).numpy()*100
            errors.append(np.stack([score(base),score(pred),*[score(m(x,g)[0]) for m in models[1:]]],1))
    e=np.array(errors,dtype=np.float64)
    src=np.array([r[1] for r in info['rows']])
    side=np.array([r[2] for r in info['rows']])
    a=e.mean(0)
    clusters=np.stack([a[src==s].mean(0) for s in np.unique(src)])
    gain=clusters[:,0]-clusters[:,1:].mean(1)
    draws=np.random.default_rng(1729).choice(gain,size=(10000,len(gain))).mean(1)
    def summary(rows):
        base=rows[:,0].mean()
        learned=rows[:,1:].mean()
        return dict(linear=base,tcn=learned,relative_gain=100*(base-learned)/base)
    out=dict(train_clips=tr['clips'],train_sources=tr['sources'],train_windows=len(tr['rows']),
             val_clips=info['clips'],val_sources=len(clusters),val_windows=len(x),
             windows=summary(a),source_macro=summary(clusters),
             source_delta_ci95=np.quantile(draws,[.025,.975]).tolist(),
             left=summary(a[side==0]),right=summary(a[side==1]),
             gaps={g:summary(row) for g,row in zip(GAPS,e)})
    (folder/'summary.json').write_text(json.dumps(out,indent=2))
    print(out)

if __name__=='__main__':
    main(Path(sys.argv[1]))
