"""Single-writer continuation of paired feature extraction, with frozen splits."""
import sys, subprocess, time, json, msvcrt
from concurrent.futures import ThreadPoolExecutor
from zipfile import ZipFile
from parallel_rgb import work, ds, rows, extract, verified, checks

def resume(split):
    verified(split+'.npz', checks[split]['sha256'])
    path=work/(split+'.jsonl')
    seen={}
    with path.open('rb') as f:
        for line in f:
            if not line.endswith(b'\n'):
                raise ValueError('Incomplete cache line, inspect '+str(path))
            r=json.loads(line)
            if seen.setdefault(r['id'],r)!=r:
                raise ValueError('Conflicting duplicate '+r['id'])
    ids=[r['id'] for r in rows[split]]
    assert len(ids)==len(set(ids)) and set(seen)<=set(ids)
    todo=[k for k in ids if k not in seen]
    ok=sum('x' in r for r in seen.values())
    print(split,'cached',len(seen),'ok',ok,'pending',len(todo),flush=True)
    start=time.monotonic()
    with ZipFile(ds/f'{split}_rgb_front_clips.zip') as front, ZipFile(ds/f'{split}_rgb_side_clips.zip') as side, path.open('a',encoding='utf8') as log, ThreadPoolExecutor(3) as pool:
        for i in range(0,len(todo),24):
            for r in pool.map(extract,[(k,front,side) for k in todo[i:i+24]]):
                print(json.dumps(r),file=log,flush=True)
                ok+=int('x' in r)
            count=min(i+24,len(todo))
            print(time.strftime('%H:%M:%S'),split,'checked',len(seen)+count,'usable',ok,'remaining',len(todo)-count,'seconds',round(time.monotonic()-start),flush=True)

if __name__=='__main__':
    with (work/'resume.lock').open('a+b') as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        for s in ('val','train'):
            resume(s)
        subprocess.run([sys.argv[1],'-B','paired_dl.py','--complete'],check=True)
