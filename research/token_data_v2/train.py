"""Train on the frozen token cache. Use --smoke before the full experiment."""
import argparse
import json
import time
from pathlib import Path
import numpy as np
import torch
from torch.nn import functional as F
from prepare import HERE, Model, SIZES, sha, save
from run import metrics


def load(split, checks):
    path = HERE/f'{split}.npz'
    if sha(path) != checks[split]['sha256']:
        raise ValueError('Changed file: '+str(path))
    with np.load(path,allow_pickle=False) as data:
        return {key:torch.from_numpy(data[key]).long() for key in data.files}


def batches(data, order, size):
    for group in order.split(size):
        def pad(key, filler):
            offsets = data[key+'_offsets']
            rows = [data[key][offsets[i]:offsets[i+1]] for i in group.tolist()]
            return torch.nn.utils.rnn.pad_sequence(rows,batch_first=True,padding_value=filler),torch.tensor(list(map(len,rows)))
        yield *pad('text',0), *pad('motion',-100)


def train(cfg, seed, smoke, data, vocab):
    torch.manual_seed(seed)
    model = Model(len(vocab)+2,cfg['hidden'])
    opt = torch.optim.Adam(model.parameters(),lr=cfg['lr'])
    output = HERE/('smoke' if smoke else 'runs')/f'{seed}-{time.time_ns()}'
    output.mkdir(parents=True)
    logs = []
    best = float('inf')
    start = time.perf_counter()
    for epoch in range(1,2 if smoke else cfg['epochs']+1):
        log = dict(epoch=epoch,seed=seed)
        predictions, targets = [], []
        for split in ('train','val'):
            training = split=='train'
            model.train(training)
            count = len(data[split]['text_offsets'])-1
            order = torch.randperm(count) if training else torch.arange(count)
            if smoke:
                order = order[:32]
            total_ce = total_length = steps = 0
            with torch.set_grad_enabled(training):
                for x,l,y,n in batches(data[split],order,cfg['batch']):
                    h,lp = model.encode(x,l)
                    bos = torch.tensor(SIZES).expand(len(x),1,3)
                    logits,_ = model.step(torch.cat([bos,y[:,:-1].clamp_min(0)],1),h)
                    ce = sum(F.cross_entropy(z.transpose(1,2),y[:,:,j],ignore_index=-100)
                             for j,z in enumerate(logits))/3
                    le = F.smooth_l1_loss(lp,n.float().log())
                    loss = ce + cfg['length_weight']*le
                    if not torch.isfinite(loss):
                        raise ValueError('Nonfinite loss')
                    total_ce += ce.item()*n.sum().item()
                    steps += n.sum().item()
                    total_length += le.item()*len(n)
                    if training:
                        opt.zero_grad()
                        loss.backward()
                        torch.nn.utils.clip_grad_norm_(model.parameters(),1,error_if_nonfinite=True)
                        opt.step()
                    else:
                        lengths = lp.clamp(0,np.log(100)).exp().round().long()
                        prev = bos
                        seq = []
                        for _ in range(int(lengths.max())):
                            heads,h = model.step(prev,h)
                            prev = torch.stack([z.argmax(-1) for z in heads],-1)
                            seq.append(prev)
                        predictions.extend(a[:int(k)] for a,k in zip(torch.cat(seq,1).numpy(),lengths))
                        targets.extend(a[:int(k)] for a,k in zip(y,n))
            log[split+'_loss'] = total_ce/steps + cfg['length_weight']*total_length/len(order)
        log.update(metrics(predictions,targets))
        log['repeats'] = [float(np.mean([np.mean(a[1:,j]==a[:-1,j]) for a in predictions if len(a)>1]))
                          if any(len(a)>1 for a in predictions) else None for j in range(3)]
        log['seconds'] = time.perf_counter()-start
        logs.append(log)
        save(output/'epochs.json',logs)
        if log['macro_edit']<best:
            best = log['macro_edit']
            torch.save(dict(state=model.state_dict(),epoch=epoch,vocab=vocab,config=cfg,seed=seed,
                            manifest_sha256=sha(HERE/'manifest.json')),output/'best.pt')
        print(log,flush=True)
    model.load_state_dict(torch.load(output/'best.pt',weights_only=True)['state'])
    print(output)


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--smoke',action='store_true')
    args = parser.parse_args()
    cfg = json.loads((HERE/'config.json').read_text())
    checks = json.loads((HERE/'checks.json').read_text())
    for key in ['manifest','vocab']:
        if sha(HERE/f'{key}.json')!=checks[key+'_sha256']:
            raise ValueError('Changed '+key)
    torch.set_num_threads(cfg['threads'])
    torch.use_deterministic_algorithms(True)
    data = {s:load(s,checks) for s in ['train','val']}
    vocab = json.loads((HERE/'vocab.json').read_text())
    for seed in cfg['seeds'][:1] if args.smoke else cfg['seeds']:
        train(cfg,seed,args.smoke,data,vocab)
