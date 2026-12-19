"""Collect consecutive 12-frame tracks without extracting the tarballs."""
from pathlib import Path
import hashlib
import itertools
import tarfile
import json
import numpy as np

ROOT = Path(__file__).resolve().parent
TOK = ROOT.parent/'token_data_v2'
BASE = ROOT.parents[1]/'datasets/how2sign'
OUT = ROOT/'data'


def windows(group, archive):
    frames = {}
    for member in group:
        people = json.load(archive.extractfile(member))['people']
        if len(people) != 1:
            continue
        person = people[0]
        body = np.asarray(person['pose_keypoints_2d']).reshape(-1, 3)
        hands = np.asarray([person[f'hand_{side}_keypoints_2d'] for side in ('left','right')], dtype=np.float32)
        if hands.shape != (2,63) or not np.isfinite(hands).all():
            continue
        shoulder = np.linalg.norm(body[2,:2]-body[5,:2])
        if min(body[2,2],body[5,2]) < .25 or not np.isfinite(shoulder) or shoulder < 10:
            continue
        frames[int(member.name.split('_')[-2])] = (hands.reshape(2,21,3),shoulder)
    # Both hands are collected independently, even when the other is absent.
    for side in range(2):
        candidates = []
        for t in sorted(frames):
            if not all(t+j in frames for j in range(12)):
                continue
            if candidates and t < candidates[-1][0]+12:
                continue
            x = np.stack([frames[t+j][0][side] for j in range(12)])
            if (x[:,:,2]>.2).all():
                scale = frames[t][1]
                xy = (x[:,:,:2]-x[0,0,:2])/scale
                if np.abs(xy).max()<3:
                    candidates.append((t,xy))
        for t,xy in candidates[:6]:
            yield side,t,xy


def main():
    OUT.mkdir(exist_ok=True)
    raw = (TOK/'manifest.json').read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    if sha!=json.loads((TOK/'checks.json').read_text())['manifest_sha256']:
        raise ValueError('Changed manifest')
    splits=json.loads(raw)['splits']
    for key in ('id','source','text'):
        if {r[key] for r in splits['train']} & {r[key] for r in splits['val']}:
            raise ValueError('Overlap: '+key)
    for s,limit in [('val',256),('train',2000)]:
        ids={r['id']:r['source'] for r in splits[s]}
        rows,tracks,seen=[],[],set()
        with tarfile.open(BASE/f'{s}_2D_keypoints.tar.gz','r|gz') as tar:
            files=(m for m in tar if m.isfile() and m.name.endswith('_keypoints.json'))
            for name,group in itertools.groupby(files,lambda m:m.name.split('/')[-2]):
                if name not in ids or name in seen:
                    continue
                for side,t,x in windows(group,tar):
                    rows.append([name,ids[name],side,t])
                    tracks.append(x)
                    seen.add(name)
                if len(seen)>=limit:
                    break
                if rows and len(rows)%100==0:
                    print(s,len(seen),len(rows),flush=True)
        if not rows:
            raise ValueError('No valid windows')
        x=np.asarray(tracks,dtype='float32')
        np.save(OUT/f'{s}.npy',x)
        info=dict(manifest=sha,clips=len(seen),sources=len({r[1] for r in rows}),
                  sha=hashlib.sha256(x.tobytes()).hexdigest(),rows=rows)
        (OUT/f'{s}.json').write_text(json.dumps(info))
        print('Saved',s,len(seen),len(rows),flush=True)


if __name__=='__main__':
    main()
