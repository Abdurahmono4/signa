"""Exercise complete training on an isolated slice of actual train and validation rows."""
import json, runpy, sys, tempfile, shutil
from pathlib import Path
from unittest.mock import patch
import numpy as np
import train, paired_dl

src=train.HERE


def main(tmp):
    folder=tmp/'research/token_data_v2'
    cache=folder/'paired_rgb'
    complete=cache/'complete_views_v2'
    complete.mkdir(parents=True)
    ds=tmp/'datasets/how2sign'
    ds.mkdir(parents=True)
    source=json.loads((src/'manifest.json').read_text('utf8'))['splits']
    selected={}
    checks={}
    for split,count in [('train',64),('val',32)]:
        records={}
        with (src/'paired_rgb'/(split+'.jsonl')).open() as f:
            for line in f:
                if not line.endswith('\n'):break
                row=json.loads(line)
                records[row['id']]=row
        indices=[i for i,r in enumerate(source[split]) if 'x' in records.get(r['id'],{})][:count]
        assert len(indices)==count
        selected[split]=[source[split][i] for i in indices]
        dest=complete if split=='train' else cache
        with (dest/(split+'.jsonl')).open('w') as f:
            for r in selected[split]:
                print(json.dumps(records[r['id']]),file=f)
        raw={}
        with np.load(src/(split+'.npz')) as a:
            for key in ['text','motion']:
                off=a[key+'_offsets']
                parts=[a[key][off[i]:off[i+1]] for i in indices]
                raw[key]=np.concatenate(parts)
                raw[key+'_offsets']=np.cumsum([0]+list(map(len,parts)))
        np.savez(folder/(split+'.npz'),**raw)
        checks[split]=dict(sha256=train.sha(folder/(split+'.npz')))
    extra=[r for r in map(json.loads,(src/'paired_rgb/extra.jsonl').read_text().splitlines()) if 'side' in r and 'front' not in r][:3]
    (complete/'extra.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in extra))
    for v in ['front','side']:
        (complete/(v+'.json')).write_text('{}')
    (complete/'summary.json').write_text(json.dumps(dict(both=64,views={'front':{'usable':64},'side':{'usable':67}},
        hashes={p.name:train.sha(p) for p in complete.iterdir()})))
    (ds/'how2sign_realigned_train.csv').write_text('SENTENCE_NAME\n'+''.join(r['id']+'\n' for r in selected['train']+extra))
    (folder/'manifest.json').write_text(json.dumps(dict(splits=selected)))
    shutil.copyfile(src/'vocab.json',folder/'vocab.json')
    for key in ['manifest','vocab']:
        checks[key+'_sha256']=train.sha(folder/(key+'.json'))
    (folder/'checks.json').write_text(json.dumps(checks))
    with patch.object(train,'HERE',folder),patch.object(paired_dl,'root',folder),patch.object(sys,'argv',['attention_run.py','--rgb','--complete']):
        runpy.run_path(str(src/'attention_run.py'),run_name='__main__')
    run=next((folder/'runs').iterdir())
    for epoch in (1,2,3):
        seen=json.loads((run/f'coverage-{epoch}.json').read_text())
        assert sum(seen['front'])==64 and sum(seen['side'])==67
    print('OK 64 paired + 3 side-only in all 3 epochs')


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:
        main(Path(tmp))
