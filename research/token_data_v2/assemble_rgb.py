"""Build immutable training input from two independent extraction logs, by clip ID."""
from pathlib import Path
import csv, hashlib, json, math, time, sys, subprocess, zipfile, msvcrt
from collections import Counter

ROOT = Path(__file__).resolve().parent
DS = ROOT.parents[1]/'datasets/how2sign'
CACHE = ROOT/'paired_rgb'
OUT = CACHE/'complete_views_v2'
VIEWS = ('front','side')


def read(name):
    records = {}
    with (CACHE/name).open('rb') as stream:
        for line in stream:
            if not line.endswith(b'\n'):
                break
            r = json.loads(line)
            if records.setdefault(r['id'],r) != r:
                raise ValueError('Conflicting duplicate: '+r['id'])
    return records


def validated(x):
    if len(x)!=32 or not all(math.isfinite(y) and y>=0 for y in x):
        raise ValueError('Invalid RGB measurements')
    return x


def collect():
    from paired import rows, bad, features, av
    import zlib
    labels = {}
    with (DS/'how2sign_realigned_train.csv').open(encoding='utf-8-sig') as stream:
        for row in csv.DictReader(stream,delimiter='\t'):
            key = row['SENTENCE_NAME']
            if key in labels:
                raise ValueError('Duplicate label')
            labels[key] = row
    main = {r['id']:r for r in rows['train']}
    extra = read('extra.jsonl')
    if set(extra)!=set(labels)-set(main) or set(main)-set(labels):
        raise ValueError('Extra IDs do not match the annotation file')
    for key,r in {**main,**extra}.items():
        if r['source']!=labels[key]['VIDEO_ID'] or r['text'].strip()!=labels[key]['SENTENCE'].strip():
            raise ValueError('Annotation mismatch '+key)
    while True:
        first = read('train.jsonl')
        adaptive = read('adaptive.jsonl')
        missing = set(main)-set(first)-set(adaptive)
        print('remaining',len(missing),flush=True)
        if not missing:
            break
        time.sleep(60)
    stats = {}
    errors = {}
    recovered = {}
    for v in VIEWS:
        counts = Counter()
        with zipfile.ZipFile(DS/f'train_rgb_{v}_clips.zip') as z:
            videos = [Path(n).stem.replace('rgb_'+v,'rgb_front') for n in z.namelist() if n.endswith('.mp4')]
            if len(videos)!=len(set(videos)) or set(videos)-set(labels):
                raise ValueError('Unmatched or duplicate archive members')
            for key in labels:
                name = 'raw_videos/'+key.replace('rgb_front','rgb_'+v)+'.mp4'
                row = first.get(key,{})
                x = extra.get(key,{}).get(v)
                if 'x' in row:
                    x = row['x'][:32] if v=='front' else row['x'][32:]
                other = adaptive.get(key,{}).get(v)
                if x is not None and other is not None and x!=other:
                    raise ValueError('Inconsistent overlapping extraction '+key)
                if x is None:
                    x = other
                reason = None
                if name not in z.NameToInfo:
                    reason = 'absent'
                elif name in bad:
                    try:
                        digest = hashlib.sha256(z.read(name)).digest()
                        if any(hashlib.sha256(z.read(name)).digest()!=digest for _ in range(2)):
                            raise ValueError('Unstable file')
                        x=features(z,name,adaptive=True)
                    except (ValueError,zipfile.BadZipFile,av.error.FFmpegError,zlib.error,EOFError) as exc:
                        reason='CRC' if isinstance(exc,zipfile.BadZipFile) else str(exc).split(':')[0]
                elif extra.get(key,{}).get('skip'):
                    reason = 'overlap_or_empty'
                elif x is None:
                    try:
                        x=features(z,name,adaptive=True)
                    except (KeyError,ValueError,zipfile.BadZipFile,av.error.FFmpegError,zlib.error,EOFError) as exc:
                        reason=str(exc).split(':')[0]
                if reason:
                    errors.setdefault(key,{})[v]=reason
                    counts[reason]+=1
                else:
                    recovered.setdefault(key,{})[v]=validated(x)
                    counts['usable']+=1
            stats[v]=dict(counts,files=len(videos))
    out = CACHE/'complete_views_v2.tmp'
    out.mkdir(exist_ok=True)
    with (out/'train.jsonl').open('w',encoding='utf8') as stream:
        for key in main:
            views=recovered.get(key,{})
            rec={'id':key}
            if len(views)==2:
                rec['x']=views['front']+views['side']
            else:
                rec['skip']='single or unavailable'
            print(json.dumps(rec),file=stream)
    for v in VIEWS:
        only={k:r[v] for k,r in recovered.items() if k in main and len(r)==1 and v in r}
        (out/(v+'.json')).write_text(json.dumps(only))
    with (out/'extra.jsonl').open('w',encoding='utf8') as stream:
        for key,row in extra.items():
            print(json.dumps(dict(id=key,source=row['source'],text=row['text'],**recovered.get(key,{}))),file=stream)
    (out/'excluded.json').write_text(json.dumps(errors,indent=2))
    summary=dict(labels=len(labels),available=len(recovered),both=sum(len(r)==2 for r in recovered.values()),
                 views=stats,hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in out.iterdir() if p.name!='summary.json'})
    (out/'summary.json').write_text(json.dumps(summary,indent=2))
    out.rename(OUT)
    print(summary,flush=True)


if __name__=='__main__':
    with (CACHE/'assemble_v2.lock').open('a+b') as f:
        f.seek(0)
        msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        if not OUT.exists():
            collect()
        if '--prepare-only' in sys.argv:sys.exit(0)
        subprocess.run([sys.argv[1],'-B','paired_dl.py','--complete'],cwd=ROOT,check=True)
