"""Generate all supported English phrases in one CPU process per uploaded video."""
import hashlib
import json
import sys
from pathlib import Path
import torch
from generate_local import Generator, Decoder, encode, verified_full, select_decoder, TEMPS, OUT


def stabilize(poses):
    """Correct only short reversals, never smooth across pauses or phrase boundaries."""
    if poses.shape[0]<3:
        return poses.clone()
    result=poses.clone()
    for start,end,cap in [(18,24,1.),(24,30,1.6),(30,120,2.4)]:
        q=poses[:,start:end].reshape(len(poses),-1,3)
        inc=q[1:-1]-q[:-2]
        out=q[2:]-q[1:-1]
        mag=lambda x:torch.linalg.vector_norm(x,dim=-1,keepdim=True)
        lo=torch.minimum(mag(inc),mag(out))
        hi=torch.maximum(mag(inc),mag(out))
        reverse=(inc*out).sum(-1,keepdim=True)<-.45*mag(inc)*mag(out)
        valid=reverse & (lo>.001) & (hi<.28) & (mag(inc+out)<.8*hi)
        # Preserve deliberate curled/extended holds and reduce isolated spikes only.
        delta=(out-inc)*.5
        amount=(cap*torch.pi/180/mag(delta).clamp_min(1e-7)).clamp_max(.38)
        result[1:-1,start:end]=(q[1:-1]+valid*delta*amount).flatten(1)
    return result


@torch.inference_mode()
def main(request,target):
    torch.set_num_threads(3)
    spec=json.loads(request.read_text('utf8'))
    checkpoint=verified_full()
    decoder_path=select_decoder()
    if checkpoint is None or decoder_path!=OUT/'full/decoder.pt':
        raise ValueError('Verified full training required')
    hashes=[hashlib.sha256(p.read_bytes()).hexdigest() for p in (checkpoint,decoder_path)]
    if hashes!=spec['weights']:
        raise ValueError('Weights changed during inference')
    ck=torch.load(checkpoint,weights_only=True,map_location='cpu')
    model=Generator(len(ck['vocab'])+2)
    model.load_state_dict(ck['state'])
    model.eval()
    d=torch.load(decoder_path,weights_only=True,map_location='cpu')
    decoder=Decoder()
    decoder.load_state_dict(d['state'])
    decoder.eval()
    target.mkdir(exist_ok=True)
    records=[]
    for i,seg in enumerate(spec['segments']):
        x=encode(ck['vocab'],seg['text'])
        if (x==1).any():
            raise ValueError('Unsupported word')
        seed=int.from_bytes(hashlib.sha256(x.numpy().tobytes()).digest()[:4],'little')
        torch.manual_seed(seed)
        codes=model([x],True,TEMPS)[0]
        raw=decoder(codes[None])[0]*d['scale']+d['mean']
        y=stabilize(raw)
        if not torch.isfinite(y).all() or y.shape!=(len(codes)*4,133):
            raise ValueError('Invalid output')
        filename=f'{i:04d}.json'
        meta=dict(id=seg['id'],text=seg['text'],fps=24,frame_count=len(y),duration=len(y)/24,
                  verified=False,model_revision=spec['revision'],run=checkpoint.parent.name,seed=seed)
        motion=dict(**meta,normalized=False,features=y.tolist(),adjusted_joint_frames=int(
            ((y[:,:120]-raw[:,:120]).reshape(len(y),40,3).abs().amax(-1)>1e-6).sum()))
        (target/filename).write_text(json.dumps(motion,allow_nan=False),encoding='utf8')
        records.append(dict(**meta,motion_json=filename))
        print(i+1,flush=True)
    tmp=target/'index.tmp'
    tmp.write_text(json.dumps(dict(status='ready',motions=records)),encoding='utf8')
    tmp.replace(target/'index.json')


if __name__=='__main__':
    main(Path(sys.argv[1]),Path(sys.argv[2]))
