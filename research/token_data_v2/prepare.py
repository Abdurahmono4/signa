"""Build a local CPU training cache with frozen pilot validation IDs."""
from pathlib import Path
import sys
import json
import hashlib
import numpy as np
import torch
from torch.nn.utils.rnn import pad_sequence

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'gru_pilot'))
from run import prepare, words, sha, save, Model, SIZES


def build(out):
    original = HERE.parent / 'gru_pilot/pilot/manifest.json'
    pilot = json.loads(original.read_text(encoding='utf8'))
    splits, targets = prepare(dict(train=30684, val=256, seed=1729), out)
    for split in splits:
        old = pilot['splits'][split]
        if splits[split][:len(old)] != old:
            raise ValueError('Pilot selection changed: ' + split)
    for key in ('id', 'source', 'token_sha256', 'text'):
        def values(split):
            return {tuple(words(r[key])) if key == 'text' else r[key] for r in splits[split]}
        if values('train') & values('val'):
            raise ValueError('Leakage: ' + key)
    vocab = sorted({w for r in splits['train'] for w in words(r['text'])})
    ids = {w:i+2 for i,w in enumerate(vocab)}
    save(out/'vocab.json', ids)
    report = {'pilot_manifest_sha256':sha(original), 'vocab_size':len(ids)}
    for split, rows in splits.items():
        seqs = [np.array([ids.get(w,1) for w in words(r['text'])], dtype=np.int32) for r in rows]
        tokens = np.concatenate([t.numpy() for t in targets[split]]).astype(np.uint8)
        text = np.concatenate(seqs)
        file = out/f'{split}.npz'
        np.savez(file, text=text, motion=tokens,
                 text_offsets=np.cumsum([0]+list(map(len,seqs))),
                 motion_offsets=np.cumsum([0]+list(map(len,targets[split]))))
        with np.load(file,allow_pickle=False) as data:
            x,y = data['text'],data['motion']
            a,b = data['text_offsets'],data['motion_offsets']
            for i in range(len(rows)):
                if not np.array_equal(x[a[i]:a[i+1]],seqs[i]) or not np.array_equal(y[b[i]:b[i+1]],targets[split][i].numpy()):
                    raise ValueError(f'Cache mismatch: {split} {i}')
        report[split] = dict(samples=len(rows), steps=len(tokens), unknown_words=int((text==1).sum()),
                             words=len(text), sha256=sha(file))
    report['manifest_sha256'] = sha(out/'manifest.json')
    report['vocab_sha256'] = sha(out/'vocab.json')
    save(out/'checks.json', report)
    print(report)


def batch(folder, split, indices):
    if split not in ('train','val'):
        raise ValueError(split)
    with np.load(folder/f'{split}.npz',allow_pickle=False) as data:
        def unpack(key, pad):
            arr, offsets = data[key], data[key+'_offsets']
            rows = [torch.tensor(arr[offsets[i]:offsets[i+1]],dtype=torch.long) for i in indices]
            return pad_sequence(rows,batch_first=True,padding_value=pad),torch.tensor(list(map(len,rows)))
        return *unpack('text',0), *unpack('motion',-100)


if __name__ == '__main__':
    import tempfile
    with tempfile.TemporaryDirectory(dir=HERE) as tmp:
        folder = Path(tmp)
        build(folder)
        torch.manual_seed(1729)
        model = Model(len(json.loads((folder/'vocab.json').read_text()))+2,64)
        for split in ('train','val'):
            x,l,y,n = batch(folder,split,range(16))
            hidden,length = model.encode(x,l)
            prev = torch.cat([torch.tensor(SIZES).expand(len(x),1,3),y[:,:-1].clamp_min(0)],1)
            heads,_ = model.step(prev,hidden)
            loss = sum(torch.nn.functional.cross_entropy(z.transpose(1,2),y[:,:,j],ignore_index=-100)
                       for j,z in enumerate(heads))/3
            if split=='train':
                loss.backward()
            assert torch.isfinite(loss) and torch.isfinite(length).all()
            print(split, x.shape,y.shape,'forward OK')
        import shutil
        for f in folder.iterdir():
            shutil.copyfile(f,HERE/f.name)
