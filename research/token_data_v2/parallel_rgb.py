from paired import *
from concurrent.futures import ThreadPoolExecutor
import zlib
def extract(task):
    key,front,side=task
    a='raw_videos/'+key+'.mp4'
    b=a.replace('rgb_front','rgb_side')
    try:
        if a in bad or b in bad:raise ValueError('excluded')
        return dict(id=key,x=features(front,a)+features(side,b))
    except (KeyError,ValueError,zipfile.BadZipFile,av.error.FFmpegError,zlib.error,EOFError) as e:
        return dict(id=key,skip=str(e))
def fill(split,n):
    log=work/(split+'.jsonl')
    seen=set()
    if log.exists():
        with log.open('rb+') as f:
            while True:
                pos=f.tell()
                line=f.readline()
                if not line:break
                if not line.endswith(b'\n'):
                    f.seek(pos)
                    f.truncate()
                    break
                seen.add(json.loads(line)['id'])
    todo=[r['id'] for r in rows[split][:n] if r['id'] not in seen]
    print(split,len(seen),'cached',len(todo),'pending',flush=True)
    with zipfile.ZipFile(ds/f'{split}_rgb_front_clips.zip') as front,zipfile.ZipFile(ds/f'{split}_rgb_side_clips.zip') as side,log.open('a') as out,ThreadPoolExecutor(3) as pool:
        for i in range(0,len(todo),24):
            for item in pool.map(extract,[(k,front,side) for k in todo[i:i+24]]):
                print(json.dumps(item),file=out,flush=True)
                seen.add(item['id'])
            print(time.strftime('%H:%M:%S'),split,len(seen),flush=True)
            if split=='train' and len(seen)%1000<24 and len(seen)>1000:
                fit(len(seen)-100,256)
if __name__=='__main__':
    fill('val',32)
    fill('train',132)
    if not (work/'128.npz').exists(): fit(128,32)
    fill('val',256)
    fill('train',len(rows['train']))
    fit(len(rows['train']),256)
