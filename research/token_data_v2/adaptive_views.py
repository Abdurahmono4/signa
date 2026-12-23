"""Resume adaptive extraction in a separate cache. Never open validation/test videos."""
from concurrent.futures import ThreadPoolExecutor
import json, zipfile, time, msvcrt, zlib
from paired import ds, work, features, rows, bad, av


def records(name):
    with (work/name).open('rb') as f:
        for line in f:
            if line.endswith(b'\n'):
                yield json.loads(line)


def process():
    keys=[r['id'] for r in rows['train']]
    existing={r['id']:r for r in records('train.jsonl')}
    extras=list(records('extra.jsonl'))
    todo=[(r['id'],[v for v in ('front','side') if r.get(v+'_error')=='length']) for r in extras]
    todo+=[(k,['front','side']) for k in keys if existing.get(k,{}).get('skip')=='length']
    todo+=[(k,['front','side']) for k in reversed(keys) if k not in existing]
    log=work/'adaptive.jsonl'
    log.touch(exist_ok=True)
    done={r['id'] for r in records(log.name)}
    todo=[(k,vs) for k,vs in todo if vs and k not in done]
    print('pending',len(todo),flush=True)
    start=time.monotonic()
    with zipfile.ZipFile(ds/'train_rgb_front_clips.zip') as front, zipfile.ZipFile(ds/'train_rgb_side_clips.zip') as side:
        def read(task):
            k,vs=task
            row={'id':k}
            for view in vs:
                name='raw_videos/'+k.replace('rgb_front','rgb_'+view)+'.mp4'
                try:
                    if name in bad:raise ValueError('CRC exclusion')
                    row[view]=features(front if view=='front' else side,name,adaptive=True)
                except (KeyError,ValueError,zipfile.BadZipFile,av.error.FFmpegError,zlib.error,EOFError) as e:
                    row[view+'_error']=str(e)
            return row
        with log.open('a',encoding='utf8') as out,ThreadPoolExecutor(6) as pool:
            for i in range(0,len(todo),48):
                if i and i%240==0:
                    existing={r['id']:r for r in records('train.jsonl')}
                chunk=[t for t in todo[i:i+48] if 'x' not in existing.get(t[0],{})]
                for r in pool.map(read,chunk):
                    print(json.dumps(r,allow_nan=False),file=out,flush=True)
                print('checked',min(i+48,len(todo)),len(todo),'seconds',round(time.monotonic()-start),flush=True)


if __name__=='__main__':
    with (work/'adaptive.lock').open('a+b') as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        process()
