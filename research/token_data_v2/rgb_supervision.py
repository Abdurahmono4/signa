"""Masked RGB side task for all valid views, including clips without pose tokens."""
from paired_dl import load
import hashlib
import torch
from torch.nn.utils.rnn import pad_sequence


def build(rows, vocab, cfg):
    inputs = {}
    for camera, column in [('front',0), ('side',1)]:
        data = load(True,None,camera)
        for key,source,words,x in data['train']:
            record = inputs.setdefault(key,[source,words,None,None])
            if record[:2] != [source,words] or record[column+2] is not None:
                raise ValueError('Camera annotations disagree or duplicate')
            record[column+2] = x
    token_ids = [r['id'] for r in rows]
    extra = sorted(set(inputs)-set(token_ids))
    keys = token_ids + extra
    raw = torch.zeros(len(keys),64)
    mask = torch.zeros_like(raw,dtype=torch.bool)
    for i,k in enumerate(keys):
        if k not in inputs:
            continue
        for j,x in enumerate(inputs[k][2:]):
            if x is not None:
                sl = slice(j*32,j*32+32)
                raw[i,sl] = torch.tensor(x)
                mask[i,sl] = True
    counts = mask.sum(0)
    if not torch.isfinite(raw).all() or counts.min()<2:
        raise ValueError('Insufficient or invalid measurements')
    center = raw.sum(0)/counts
    scale = (((raw-center).square()*mask).sum(0)/(counts-1)).sqrt().clamp_min(.0001)
    features = (raw-center)/scale
    cfg.update(front=int(counts[0]),side=int(counts[-1]),extra=len(extra),
               measured_ids=len(inputs),rgb_sha256=hashlib.sha256(raw.numpy().tobytes()+mask.numpy().tobytes()).hexdigest())
    extra_text = [torch.tensor([vocab.get(w,1) for w in inputs[k][1]]) for k in extra]
    return keys,features,mask,extra_text


def extra_steps(model, head, params, opt, extra_text, targets, valid, weight, observed=None):
    total = 0.
    for i in range(0,len(extra_text),64):
        texts = extra_text[i:i+64]
        ids = slice(i,i+len(texts))
        h,_ = model.encode(pad_sequence(texts,batch_first=True),torch.tensor(list(map(len,texts))))
        loss = (head(h[0])-targets[ids]).square()[valid[ids]].mean()
        if not torch.isfinite(loss):
            raise ValueError('Non-finite auxiliary loss')
        opt.zero_grad()
        (weight*loss).backward()
        torch.nn.utils.clip_grad_norm_(params,1,error_if_nonfinite=True)
        opt.step()
        if observed is not None:
            observed[ids]+=valid[ids].short()
        total += loss.item()*len(texts)
    return total/max(1,len(extra_text))
