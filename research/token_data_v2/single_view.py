"""Read independently recovered features when the other camera failed."""
import json,subprocess,sys
from pathlib import Path

def recover(view,rows):
    root=Path(__file__).resolve().parent
    cache=root/'paired_rgb'/('recovered-'+view+'.json')
    if not cache.exists():
        subprocess.run([str(root.parents[1]/'.venv/Scripts/python.exe'),'-B',__file__,view],check=True)
    by_id=json.loads(cache.read_text())
    return [(r,by_id[r['id']]) for r in rows if r['id'] in by_id]

if __name__=='__main__':
    from paired import ds,work,bad,features,av,zipfile
    import zlib
    view=sys.argv[1]
    assert view in ('front','side')
    failed={r['id'] for r in map(json.loads,(work/'train.jsonl').read_bytes().splitlines()) if 'skip' in r}
    found={}
    with zipfile.ZipFile(ds/f'train_rgb_{view}_clips.zip') as z:
        for k in sorted(failed):
            name='raw_videos/'+k.replace('rgb_front','rgb_'+view)+'.mp4'
            if name in bad:continue
            try:found[k]=features(z,name)
            except (KeyError,ValueError,zipfile.BadZipFile,av.error.FFmpegError,zlib.error,EOFError):continue
    tmp=work/('recovered-'+view+'.tmp')
    tmp.write_text(json.dumps(found))
    tmp.replace(tmp.with_suffix('.json'))
