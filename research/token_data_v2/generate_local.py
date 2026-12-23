"""Standalone local research generator. No MaDiS imports or model calls at inference."""
from pathlib import Path
import argparse, re, json, time, hashlib, math
import torch
import numpy as np
from torch import nn
from torch.nn.utils.rnn import pad_sequence, pack_padded_sequence, pad_packed_sequence
from local_decoder import Decoder, OUT, HERE

SIZES=(96,192,192)
TEMPS=(.66,.73,.62)

class Generator(nn.Module):
    def __init__(self,size):
        super().__init__()
        self.text=nn.Embedding(size,48,padding_idx=0)
        self.encoder=nn.GRU(48,64,batch_first=True)
        self.emb=nn.ModuleList(nn.Embedding(n+1,16) for n in SIZES)
        self.decoder=nn.GRU(48,64,batch_first=True)
        self.heads=nn.ModuleList(nn.Linear(64,n) for n in SIZES)
        self.length=nn.Linear(64,1)
        self.mix=nn.Linear(128,64)

    def forward(self,rows,sample,temperature=(1.,1.,1.)):
        lens=torch.tensor(list(map(len,rows)))
        x=pad_sequence(rows,batch_first=True)
        enc,h=self.encoder(pack_padded_sequence(self.text(x),lens,batch_first=True,enforce_sorted=False))
        keys=pad_packed_sequence(enc,batch_first=True)[0]
        mask=torch.arange(x.size(1))[None,None,:]>=lens[:,None,None]
        lengths=self.length(h[0]).squeeze(-1).clamp(0,math.log(100)).exp().round().long()
        prev=torch.tensor(SIZES).expand(len(rows),3)
        seq=[]
        for _ in range(int(lengths.max())):
            inp=torch.cat([e(prev[:,j]) for j,e in enumerate(self.emb)],-1)
            z,h=self.decoder(inp[:,None],h)
            att=(z@keys.transpose(1,2)/8).masked_fill(mask,-torch.inf).softmax(-1)
            y=(z+torch.tanh(self.mix(torch.cat([z,att@keys],-1))))[:,0]
            def choose(logits):
                if not sample:return logits.argmax(1)
                return torch.multinomial(logits.softmax(-1),1).squeeze(1)
            prev=torch.stack([choose(head(y)/t) for head,t in zip(self.heads,temperature)],-1)
            seq.append(prev)
        return [s[:int(k)] for s,k in zip(torch.stack(seq,1),lengths)]

def encode(vocab,text):
    words=re.findall('[a-z0-9]+',text.lower())
    if not words or len(words)>100:raise ValueError('Use 1 to 100 English words')
    return torch.tensor([vocab.get(w,1) for w in words])

def evaluate(model,folder):
    with np.load(HERE/'val.npz') as data:
        def rows(k):
            a=data[k+'_offsets']
            return [torch.tensor(data[k][i:j]).long() for i,j in zip(a,a[1:])]
        inputs,truth=rows('text'),rows('motion')
    def distance(a,b):
        prev=list(range(len(b)+1))
        for i,x in enumerate(a,1):
            cur=[i]
            for j,y in enumerate(b,1):
                cur.append(min(cur[-1]+1,prev[j]+1,prev[j-1]+(x!=y)))
            prev=cur
        return prev[-1]/len(b)
    def score(poses):
        vals=[[distance(x.tolist(),y.tolist()) for x,y in zip(p.T,t.T)] for p,t in zip(poses,truth)]
        return dict(macro_edit=float(np.mean(vals)),repeats=torch.stack([(p[1:]==p[:-1]).float().mean(0) for p in poses if len(p)>1]).mean(0).tolist(),
            length_mae=float(np.mean([abs(len(p)-len(t)) for p,t in zip(poses,truth)])))
    result={'validation_count':len(inputs)}
    result['reference']=score(truth)
    for sample,name,temp in [(False,'greedy',1.),(True,'sampling',1.)]+[(True,str(t),t) for t in (.9,.8,.7,.6,.5)]+[(True,'calibrated',None)]:
        torch.manual_seed(1729)
        pred=model(inputs,sample,TEMPS if temp is None else (temp,)*3)
        result[name]=score(pred)
        result[name]['shifted_pair_edit']=score(pred[1:]+pred[:1])['macro_edit']
    print(result,flush=True)
    (folder/'sampling_validation.json').write_text(json.dumps(result,indent=2))

@torch.inference_mode()
def select_decoder():
    """Use a completed run only after same-split validation and provenance checks."""
    pilot = OUT / "decoder.pt"
    full = OUT / "full"
    candidate = full / "decoder.pt"
    if not candidate.is_file():
        return pilot
    try:
        report = json.loads((full/"metrics.json").read_text())
        baseline, old, new = report["mse_mean_pilot_final"]
        if not (report["train"] == 30684 and report["val"] == 256
                and 0 <= new < min(old, baseline) and math.isfinite(new)):
            return pilot
        state = torch.load(full/"last.pt", map_location="cpu", weights_only=True)
        if state["checks"] != json.loads((HERE/"checks.json").read_text()):
            return pilot
        if state["seen"] != report["train"] or state["pilot"] != hashlib.sha256(pilot.read_bytes()).hexdigest():
            return pilot
        saved = torch.load(candidate, map_location="cpu", weights_only=True)
        if saved["teacher"] != state["teacher"]:
            return pilot
        if any(not torch.equal(saved[k],state[k]) for k in ("mean","scale")):
            return pilot
        if all(torch.equal(t, saved["state"][k]) for k,t in state["state"].items()):
            return candidate
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, EOFError):
        pass
    return pilot

def verified_full():
    try:
        name=(HERE/'paired_rgb/attention.done').read_text().strip()
        if not re.fullmatch(r'rgb-attention-[0-9]+',name):
            return None
        path=HERE/'runs'/name
        report=json.loads((path/'verified_coverage.json').read_text())
        cfg=json.loads((path/'config.json').read_text())
        ck=path/'best.pt'
        if (cfg['complete'] and cfg['epochs']==report['epochs']
                and cfg['checks']==json.loads((HERE/'checks.json').read_text())
                and cfg['measured_ids']==report['unique_clips']
                and cfg['front']+cfg['side']==report['views']
                and hashlib.sha256(ck.read_bytes()).hexdigest()==report['checkpoint_sha256']):
            return ck
    except (OSError,ValueError,KeyError,TypeError):
        pass
    return None


def preview_checkpoint(base):
    """Only compare complete runs using the same split and validation protocol."""
    winner = base
    try:
        previous = json.loads(base.with_name('sampling_validation.json').read_text())['calibrated']
        best = previous['macro_edit'],previous['length_mae']
    except (OSError,ValueError,KeyError,TypeError):
        return base
    candidates = ['rgb-attention-1798017704346898000']
    for name in candidates:
        if not re.fullmatch(r'rgb-attention-[0-9]+', name):
            continue
        folder = HERE/'runs'/name
        try:
            def read(filename):
                return json.loads((folder/filename).read_text())
            cfg = read('config.json')
            scores = read('sampling_validation.json')
            logs = read('epochs.json')
            if (cfg['checks'] != json.loads(base.with_name('config.json').read_text())['checks']
                    or scores['validation_count'] != 256 or len(logs)!=cfg['epochs']
                    or not all(r['rgb_samples']==cfg['matched'] for r in logs)):
                continue
            calibrated = scores['calibrated']
            quality = calibrated['macro_edit'],calibrated['length_mae']
            if (folder/'best.pt').is_file() and 0 <= quality[0] < best[0] and 0 <= quality[1] <= best[1]:
                winner, best = folder/'best.pt',quality
        except (OSError,KeyError,ValueError,TypeError):
            continue
    return winner

@torch.inference_mode()
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--checkpoint',type=Path,required=True)
    ap.add_argument('--text')
    ap.add_argument('--pipe',action='store_true')
    ap.add_argument('--decoder',type=Path,default=None)
    ap.add_argument('--evaluate',action='store_true')
    args=ap.parse_args()
    if args.pipe:
        import sys
        payload=json.loads(sys.stdin.readline())
        args.text=payload['text']
        # The research view demonstrates the complete training run explicitly.
        # Retain the earlier selection rule for installations without a verified run.
        args.checkpoint=verified_full() or preview_checkpoint(args.checkpoint)
    if not args.text:ap.error('Missing English text')
    torch.set_num_threads(3)
    ck=torch.load(args.checkpoint,map_location='cpu',weights_only=True)
    vocab=ck['vocab']
    model=Generator(len(vocab)+2)
    model.load_state_dict(ck['state'])
    model.eval()
    if args.evaluate:
        cfg=json.loads(args.checkpoint.with_name('config.json').read_text())
        assert hashlib.sha256((HERE/'val.npz').read_bytes()).hexdigest()==cfg['checks']['val']['sha256']
        evaluate(model,args.checkpoint.parent)
    args.decoder=args.decoder or select_decoder()
    d=torch.load(args.decoder,map_location='cpu',weights_only=True)
    decoder=Decoder()
    decoder.load_state_dict(d['state'])
    decoder.eval()
    start=time.perf_counter()
    torch.manual_seed(1729)
    seq=encode(vocab,args.text)
    if (seq==1).any():
        if args.pipe:
            print(json.dumps(dict(error='unknown_words')))
            return
        raise ValueError('Unknown words in prompt')
    tokens=model([seq],True,TEMPS)[0]
    poses=decoder(tokens[None])[0]*d['scale']+d['mean']
    assert torch.isfinite(poses).all() and poses.shape==(4*len(tokens),133)
    elapsed=time.perf_counter()-start
    dest=OUT/('demo-'+str(time.time_ns()))
    folder=dest/'model/0000'
    item=dict(id='1',text=args.text)
    data=dict(**item,features=poses.tolist(),frame_count=len(poses),fps=24,normalized=False,
        generator='local attention GRU + sampled tokens + distilled CNN',verified=False,
        seed=1729,temperature=TEMPS,full_training=args.checkpoint.resolve()==verified_full(),decoder_version=args.decoder.parent.name,run=args.checkpoint.parent.name,tokens=tokens.tolist(),inference_seconds=elapsed)
    if args.pipe:
        print(json.dumps(data,allow_nan=False))
        return
    folder.mkdir(parents=True)
    (folder/'motion.json').write_text(json.dumps(data))
    (dest/'samples.json').write_text(json.dumps([item]))
    print(dest,len(poses),elapsed)
if __name__=='__main__':main()
