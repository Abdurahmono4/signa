"""Train ridge on measured motion energy in paired How2Sign views. Resume from JSONL."""
import io,json,zipfile,hashlib,time,sys
from pathlib import Path
import numpy as np
import av
root=Path(__file__).resolve().parent
ds=root.parents[1]/'datasets/how2sign'
work=root/'paired_rgb'
work.mkdir(exist_ok=True)
checks=json.loads((root/'checks.json').read_text())
def verified(name,key):
    p=root/name
    assert hashlib.sha256(p.read_bytes()).hexdigest()==key
    return p
rows=json.loads(verified('manifest.json',checks['manifest_sha256']).read_text(encoding='utf8'))['splits']
bad=set(json.loads((ds/'train-exclusions.json').read_text())['members'])
for ar in json.loads((ds/'train-integrity-final-001.json').read_text())['archives']:
    bad.update(r['member'] for r in ar.get('failed_entries',[]))
def features(z,name,adaptive=False):
    with av.open(io.BytesIO(z.read(name))) as c:
        if not c.streams.video: raise ValueError('no video stream: '+name)
        s=c.streams.video[0]
        s.thread_count=1
        # Native four-frame spacing whenever possible. For very short clips
        # measure actual adjacent differences, scaled to a four-frame interval.
        stride = min(4,max(1,(s.frames-1)//2)) if adaptive and s.frames else 4
        count=0
        prev=None
        changes=[]
        for i,f in enumerate(c.decode(s)):
            count+=1
            if i%stride: continue
            frame=f.reformat(width=48,height=32,format='gray').to_ndarray().astype('float32')
            if prev is not None:
                changes.append(abs(frame-prev).reshape(4,8,4,12).mean((1,3)).ravel())
            prev=frame
        if s.frames and count!=s.frames:
            raise ValueError('incomplete decode')
        if len(changes)<(1 if adaptive else 2):
            raise ValueError('length')
        if stride!=4:
            changes=np.asarray(changes)*(4.0/stride)
        return np.concatenate([np.mean(changes,0),np.std(changes,0)]).tolist()
def collect(split,limit):
    log=work/(split+'.jsonl')
    seen={}
    if log.exists():
        for line in log.read_text().splitlines():
            if line.strip():
                obj=json.loads(line)
                seen[obj['id']]=obj
    with np.load(verified(split+'.npz',checks[split]['sha256'])) as d:
        offsets=d['motion_offsets']
        tokens=d['motion']
    X,Y=[],[]
    with zipfile.ZipFile(ds/f'{split}_rgb_front_clips.zip') as front,zipfile.ZipFile(ds/f'{split}_rgb_side_clips.zip') as side,log.open('a') as out:
        for i,r in enumerate(rows[split]):
            key=r['id']
            if key not in seen:
                a='raw_videos/'+key+'.mp4'
                b=a.replace('rgb_front','rgb_side')
                item=dict(id=key)
                try:
                    if a in bad or b in bad:raise ValueError('excluded')
                    item['x']=features(front,a)+features(side,b)
                except (KeyError,ValueError,zipfile.BadZipFile,av.error.FFmpegError) as e:
                    item['skip']=str(e)
                seen[key]=item
                print(json.dumps(item),file=out,flush=True)
                if (i+1)%100==0:print(split,i+1,len(X),flush=True)
            target=tokens[offsets[i]:offsets[i+1],1:]
            if 'x' in seen[key] and len(target)>1:
                X.append(seen[key]['x'])
                Y.append((target[1:]!=target[:-1]).mean(0))
            if len(X)>=limit:break
    return np.array(X),np.array(Y)
def fit(n,k):
    v,t=collect('val',k)
    x,y=collect('train',n)
    assert len(x)>=100 and len(v)>=24
    mean=x.mean(0)
    scale=x.std(0)+1e-6
    a=(x-mean)/scale
    weights=np.linalg.solve(a.T@a+100*np.eye(a.shape[1]),a.T@(y-y.mean(0)))
    pred=np.clip((v-mean)/scale@weights+y.mean(0),0,1)
    result=dict(train=len(x),val=len(v),mae=abs(pred-t).mean(0).tolist(),constant_mae=abs(y.mean(0)-t).mean(0).tolist())
    path=work/str(len(x))
    np.savez(path,weights=weights,mean=mean,scale=scale,bias=y.mean(0))
    path.with_suffix('.json').write_text(json.dumps(result,indent=2))
    print(result,flush=True)
if __name__=='__main__':
    fit(128,32)
    fit(30684,256)
