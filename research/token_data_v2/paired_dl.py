"""Train text -> measured two-view RGB change statistics from scratch.
No external weights, token labels or test files. This is not a pose generator.
"""
import argparse, json, time, hashlib, re
from pathlib import Path
from collections import Counter
import torch
from torch import nn
import numpy as np

root=Path(__file__).resolve().parent
def digest(b):return hashlib.sha256(b).hexdigest()
def write(path,obj):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj,indent=2),encoding='utf8')
    tmp.replace(path)

def load(complete,limit,view='paired'):
    raw=(root/'manifest.json').read_bytes()
    assert digest(raw)==json.loads((root/'checks.json').read_text())['manifest_sha256']
    rows=json.loads(raw)['splits']
    cache=root/'paired_rgb'
    assembled=cache/'complete_views_v2'
    frozen=complete and assembled.exists()
    source=assembled if frozen else cache
    if frozen:
        report=json.loads((source/'summary.json').read_text())
        for name,expected in report['hashes'].items():
            if digest((source/name).read_bytes())!=expected:
                raise ValueError('Corrupt RGB cache '+name)
    data={}
    for s in ('train','val'):
        by_id={}
        folder=source if s=='train' else cache
        for line in (folder/(s+'.jsonl')).read_bytes().splitlines(keepends=True):
            if not line.endswith(b'\n') and not complete:break
            item=json.loads(line)
            if by_id.setdefault(item['id'],item)!=item:raise ValueError('Conflicting duplicate')
        ids={r['id'] for r in rows[s]}
        assert len(ids)==len(rows[s]) and set(by_id)<=ids
        if complete and set(by_id)!=ids:raise ValueError('Not finished')
        data[s]=[(r['id'],r['source'],tuple(re.findall('[a-z0-9]+',r['text'].lower())),by_id[r['id']]['x'])
                 for r in rows[s] if 'x' in by_id.get(r['id'],{})]
        if limit:data[s]=data[s][:(limit if s=='train' else 32)]
    if view!='paired':
        start=0 if view=='front' else 32
        for split in data:
            data[split]=[(i,s,t,x[start:start+32]) for i,s,t,x in data[split]]
    if complete and view!='paired':
        from single_view import recover
        if frozen:
            singles=json.loads((source/(view+'.json')).read_text())
            candidates=[(r,singles[r['id']]) for r in rows['train'] if r['id'] in singles]
        else:
            candidates=recover(view,rows['train'])
        for r,x in candidates:
            data['train'].append((r['id'],r['source'],tuple(re.findall('[a-z0-9]+',r['text'].lower())),x))
    if complete:
        extra={}
        for line in (source/'extra.jsonl').read_text().splitlines():
            r=json.loads(line)
            assert r['id'] not in extra
            extra[r['id']]=r
        import csv
        with (root.parents[1]/'datasets/how2sign/how2sign_realigned_train.csv').open(encoding='utf-8-sig') as f:
            expected={r['SENTENCE_NAME'] for r in csv.DictReader(f,delimiter='\t')}
        assert set(extra)==expected-{r['id'] for r in rows['train']}
        for r in extra.values():
            if view=='paired':
                if 'front' not in r or 'side' not in r:continue
                features=r['front']+r['side']
            else:
                if view not in r:continue
                features=r[view]
            data['train'].append((r['id'],r['source'],tuple(re.findall('[a-z0-9]+',r['text'].lower())),features))
    if frozen:
        expected=report['both'] if view=='paired' else report['views'][view]['usable']
        if len(data['train'])!=expected or len({r[0] for r in data['train']})!=expected:
            raise ValueError('Incomplete training set '+view)
    for col in (0,1,2):
        if {r[col] for r in data['train']} & {r[col] for r in data['val']}:
            raise ValueError('ID/source/text leakage')
    return data

def network(size,outputs=64):
    return nn.Sequential(nn.EmbeddingBag(size,48,mode='mean'),nn.Linear(48,96),
                         nn.SiLU(),nn.Dropout(.15),nn.Linear(96,outputs))

def main():
    parser=argparse.ArgumentParser()
    group=parser.add_mutually_exclusive_group(required=True)
    for option in ('smoke','snapshot','complete'):group.add_argument('--'+option,action='store_true')
    parser.add_argument('--view',choices=['front','side','paired'],default='paired')
    args=parser.parse_args()
    torch.use_deterministic_algorithms(True)
    torch.manual_seed(1729)
    torch.set_num_threads(3)
    data=load(args.complete,128 if args.smoke else None,args.view)
    mode=next(k for k,v in vars(args).items() if v)
    out=root/'runs'/('rgb-'+mode+'-'+args.view+'-'+str(time.time_ns()))
    out.mkdir()
    print(out,flush=True)
    freq=Counter(w for row in data['train'] for w in row[2])
    vocab={w:i+1 for i,w in enumerate(sorted(w for w,n in freq.items() if n>=3))}
    def prepare(s):
        items=data[s]
        words=[torch.tensor([vocab.get(w,0)+1 for w in r[2]]) for r in items]
        x=nn.utils.rnn.pad_sequence(words,batch_first=True)
        y=torch.tensor([r[3] for r in items],dtype=torch.float32)
        assert y.shape==(len(x),64 if args.view=='paired' else 32) and torch.isfinite(y).all()
        return x,y
    x,y=prepare('train')
    vx,vy=prepare('val')
    info=dict(train=len(x),val=len(vx),seed=1729,torch=str(torch.__version__),
              source_hash=digest(Path(__file__).read_bytes()),data_hash=digest(json.dumps(data).encode()),
              input='English text',view=args.view,mode=mode,target=f'{y.shape[1]} RGB change statistics',test_used=False)
    write(out/'ids.json',{s:[r[0] for r in v] for s,v in data.items()})
    print(info,flush=True)
    model=network(len(vocab)+2,y.shape[1])
    model[0].padding_idx=0
    opt=torch.optim.AdamW(model.parameters(),lr=.003)
    center=y.mean(0)
    scale=y.std(0).clamp_min(.0001)
    baseline=(vy-center).square().mean().sqrt().item()
    logs=[]
    best=float('inf')
    start=time.perf_counter()
    for epoch in range(1,2 if args.smoke else 11):
        model.train()
        total=0.
        for i in torch.randperm(len(x)).split(128):
            loss=(model(x[i])-(y[i]-center)/scale).square().mean()
            assert torch.isfinite(loss)
            opt.zero_grad()
            loss.backward()
            opt.step()
            total+=loss.item()*len(i)
        model.eval()
        with torch.no_grad():
            pred=(center+model(vx)*scale).clamp_min(0)
            err=(pred-vy).square().mean().sqrt().item()
        logs.append(dict(epoch=epoch,train_mse_standardized=total/len(x),val_rmse=err))
        write(out/'epochs.json',logs)
        if err<best:
            best=err
            torch.save(dict(state=model.state_dict(),vocab=vocab,center=center,scale=scale,epoch=epoch),out/'best.pt')
    ck=torch.load(out/'best.pt',weights_only=True)
    model.load_state_dict(ck['state'])
    with torch.no_grad():
        pred=(center+model(vx)*scale).clamp_min(0)
        assert abs((pred-vy).square().mean().sqrt().item()-best)<1e-6
    info.update(best_epoch=ck['epoch'],val_rmse=best,mean_baseline_rmse=baseline,
                seconds=time.perf_counter()-start,relative_improvement=1-best/baseline)
    write(out/'result.json',info)
    print(info,flush=True)
    if args.complete:
        from compare_rgb import compare
        compare(out)
        if args.view=='paired':
            import subprocess,sys
            for view in ('front','side'):
                subprocess.run([sys.executable,'-B',str(Path(__file__).resolve()),'--complete','--view',view],check=True)
def run_once():
    import msvcrt,sys
    cache=root/'paired_rgb'
    if '--complete' not in sys.argv or '--view' in sys.argv or not (cache/'complete_views_v2').exists():
        return main()
    with (cache/'complete.lock').open('a+b') as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            print('Complete RGB run already active')
            return
        signature=digest((cache/'complete_views_v2/summary.json').read_bytes())
        done=cache/'complete.done'
        if not done.exists() or done.read_text()!=signature:
            main()
            done.write_text(signature)
        for view in ('front','side'):
            target=cache/('recovered-'+view+'.json')
            write(target,json.loads((cache/'complete_views_v2'/(view+'.json')).read_text()))

if __name__=='__main__':run_once()
