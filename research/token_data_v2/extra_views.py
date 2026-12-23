"""Extract additional labelled views excluded by the token-only manifest."""
from paired import ds, rows, work, features, bad
import csv, json, re, zipfile, zlib, av, sys
from pathlib import Path

def words(t):return tuple(re.findall('[a-z0-9]+',t.lower()))
def run():
    existing={r['id'] for r in rows['train']}
    val_sources={r['source'] for r in rows['val']}
    val_texts={words(r['text']) for r in rows['val']}
    with (ds/'how2sign_realigned_train.csv').open(encoding='utf-8-sig') as f:
        labels=list(csv.DictReader(f,delimiter='\t'))
    log=work/'extra.jsonl'
    done={json.loads(l)['id'] for l in log.read_text().splitlines()} if log.exists() else set()
    with zipfile.ZipFile(ds/'train_rgb_front_clips.zip') as front, zipfile.ZipFile(ds/'train_rgb_side_clips.zip') as side, log.open('a',encoding='utf8') as out:
        for r in labels:
            key=r['SENTENCE_NAME']
            if key in existing or key in done:continue
            row=dict(id=key,source=r['VIDEO_ID'],text=r['SENTENCE'].strip())
            if not words(row['text']) or row['source'] in val_sources or words(row['text']) in val_texts:
                row['skip']='empty or validation overlap'
            else:
                for view,z in [('front',front),('side',side)]:
                    name='raw_videos/'+key.replace('rgb_front','rgb_'+view)+'.mp4'
                    try:
                        if name in bad:raise ValueError('excluded')
                        row[view]=features(z,name)
                    except (KeyError,ValueError,zipfile.BadZipFile,av.error.FFmpegError,zlib.error,EOFError) as exc:
                        row[view+'_error']=str(exc)
            print(json.dumps(row),file=out,flush=True)
            done.add(key)
            if len(done)%25==0:print(len(done),flush=True)
    print('complete',len(done),flush=True)
if __name__=='__main__':run()
