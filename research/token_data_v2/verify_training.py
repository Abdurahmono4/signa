"""Verify archive membership against per-epoch RGB supervision, no test split."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import zipfile

ROOT=Path(__file__).resolve().parent
DATA=ROOT.parents[1]/'datasets/how2sign'
CACHE=ROOT/'paired_rgb'
INPUT=CACHE/'complete_views_v2'


def read(p):
    return json.loads(p.read_text(encoding='utf8'))


def verify(run):
    summary=read(INPUT/'summary.json')
    for name,sha in summary['hashes'].items():
        if hashlib.sha256((INPUT/name).read_bytes()).hexdigest()!=sha:
            raise ValueError('Changed snapshot '+name)
    excluded=read(INPUT/'excluded.json')
    with (DATA/'how2sign_realigned_train.csv').open(encoding='utf-8-sig') as f:
        ids=[row['SENTENCE_NAME'] for row in csv.DictReader(f,delimiter='\t')]
    if len(ids)!=len(set(ids)) or set(excluded)-set(ids):
        raise ValueError('Annotation mismatch')
    expected={}
    for v in ('front','side'):
        with zipfile.ZipFile(DATA/f'train_rgb_{v}_clips.zip') as z:
            clips=[Path(n).stem.replace('rgb_'+v,'rgb_front') for n in z.namelist() if n.endswith('.mp4')]
        missing={key for key in excluded if excluded[key].get(v)=='absent'}
        if len(clips)!=len(set(clips)) or set(clips)!=set(ids)-missing:
            raise ValueError('Archive mismatch '+v)
        expected[v]=set(clips)-{key for key in excluded if v in excluded[key]}
    config=read(run/'config.json')
    logs=read(run/'epochs.json')
    if not config['complete'] or len(logs)!=config['epochs']:
        raise ValueError('Incomplete training')
    for e,log in enumerate(logs,1):
        cov=read(run/f'coverage-{e}.json')
        if log['epoch']!=e or len(cov['ids'])!=len(set(cov['ids'])):
            raise ValueError('Epoch coverage mismatch')
        for v,usable in expected.items():
            seen={k for k,n in zip(cov['ids'],cov[v],strict=True) if n==1}
            if seen!=usable or any(n not in (0,1) for n in cov[v]) or log[v+'_views']!=len(usable):
                raise ValueError(f'Epoch {e}: {v} missing {len(usable-seen)}, unexpected {len(seen-usable)}')
    stats=dict(epochs=len(logs),unique_clips=len(expected['front']|expected['side']),
               views=sum(map(len,expected.values())),front=len(expected['front']),side=len(expected['side']),
               token_pairs=config['matched'],rgb_only=config['extra'],
               checkpoint_sha256=hashlib.sha256((run/'best.pt').read_bytes()).hexdigest(),
               validation=read(run/'sampling_validation.json')['calibrated'])
    (run/'verified_coverage.json').write_text(json.dumps(stats,indent=2))
    print(json.dumps(stats,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--run',type=Path)
    args=parser.parse_args()
    verify(args.run or ROOT/'runs'/(CACHE/'attention.done').read_text().strip())
