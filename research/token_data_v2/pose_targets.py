"""Offline distillation labels from frozen reference decoder, never the test set."""
from pathlib import Path
import hashlib, sys, json, time
import numpy as np
import torch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/'backend/app/inference'))
import madis_runner as teacher


def main():
    model=Path(sys.argv[1]).resolve()
    out=HERE/'local_pose'
    out.mkdir(exist_ok=True)
    checks=json.loads((HERE/'checks.json').read_text())
    def checked(file,sha):
        p=HERE/file
        if hashlib.sha256(p.read_bytes()).hexdigest()!=sha:
            raise ValueError(file)
        return p
    rows=json.loads(checked('manifest.json',checks['manifest_sha256']).read_text('utf8'))['splits']
    for key in ('id','source','token_sha256'):
        assert not {r[key] for r in rows['train']} & {r[key] for r in rows['val']}
    teacher._check_source(model/'source')
    sys.path.insert(0,str(model/'source'))
    checkpoint=model/'assets/sft_how2sign.ckpt'
    teacher._verify_checkpoint(checkpoint)
    torch.set_num_threads(3)
    nets=teacher.load_motion_decoders(teacher._load_state(checkpoint,torch,np))
    mean,std=[teacher._load_stats(model/'assets'/f,torch) for f in ('mean.pt','std.pt')]
    for split,limit in [('val',32),('train',384)]:
        with np.load(checked(split+'.npz',checks[split]['sha256'])) as d:
            offsets=d['motion_offsets']
            codes=d['motion']
        for i in range(limit):
            path=out/f'{split}-{i}.npz'
            if path.exists(): continue
            x=codes[offsets[i]:offsets[i+1]]
            with torch.inference_mode():
                _,y,tail=teacher.decode_pose_streams(nets,[torch.tensor(a,dtype=torch.long) for a in x.T],mean,std)
            assert not any(tail.values()) and y.shape==(len(x)*4,133) and torch.isfinite(y).all()
            tmp=path.with_suffix('.tmp.npz')
            np.savez(tmp,x=x,y=y.numpy(),id=rows[split][i]['id'],teacher=teacher.CHECKPOINT_SHA256)
            tmp.replace(path)
            if (i+1)%32==0:print(split,i+1,flush=True)
if __name__=='__main__':main()
