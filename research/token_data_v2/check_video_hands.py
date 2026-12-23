"""Compare stabilization against the unfiltered local decoder on validation clips."""
import json, hashlib
import torch
import numpy as np
from generate_local import HERE, OUT, Decoder
from video_motion import stabilize


@torch.inference_mode()
def run():
    torch.set_num_threads(2)
    cfg=json.loads((HERE/'checks.json').read_text())
    blob=HERE/'val.npz'
    assert hashlib.sha256(blob.read_bytes()).hexdigest()==cfg['val']['sha256']
    ck=torch.load(OUT/'full/decoder.pt',weights_only=True,map_location='cpu')
    net=Decoder().eval()
    net.load_state_dict(ck['state'])
    metrics=[]
    with np.load(blob) as d:
        offsets=d['motion_offsets']
        codes=d['motion']
    for a,b in zip(offsets,offsets[1:]):
        raw=net(torch.tensor(codes[a:b]).long()[None])[0]*ck['scale']+ck['mean']
        out=stabilize(raw)
        assert torch.equal(out[[0,-1]],raw[[0,-1]]) and torch.equal(raw[:,:18],out[:,:18])
        assert torch.equal(raw[:,120:],out[:,120:]) and torch.isfinite(out).all()
        delta=(out-raw)[:,18:120].reshape(-1,34,3).norm(dim=-1).rad2deg()
        assert float(delta.max()) <= 2.401
        def measure(p):
            fingers=p[:,30:120].reshape(-1,30,3)
            return [float(fingers.diff(n=i,dim=0).norm(dim=-1).mean()) for i in (1,2,3)]
        metrics.append([*measure(raw),*measure(out),float(delta.max())])
    values=np.asarray(metrics)
    assert np.isfinite(values).all()
    before=values[:,:3].mean(0)
    after=values[:,3:6].mean(0)
    print(json.dumps(dict(n=len(values),before=before.tolist(),after=after.tolist(),
          decrease_percent=((1-after/before)*100).tolist(),max_degree_change=float(values[:,6].max()))))
    assert after[2]<before[2] and after[0]>.9*before[0]
    # Rapid continuous bends, static holds, one-frame clips and large reversals.
    seq=torch.arange(10,dtype=torch.float32)[:,None].repeat(1,133)*.05
    for sample in (seq,seq[:1],torch.ones_like(seq),torch.tensor([0.,.6,0.])[:,None].repeat(1,133)):
        assert torch.equal(stabilize(sample),sample)


if __name__=='__main__':
    run()
