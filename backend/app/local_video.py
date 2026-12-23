"""Read-only registry of the installed, coverage-checked local video model."""
from functools import lru_cache
from pathlib import Path
import hashlib
import json
import os
import re

BASE=Path(__file__).resolve().parents[2]/'research/token_data_v2'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@lru_cache(maxsize=1)
def installed():
    marker=BASE/'paired_rgb/attention.done'
    if os.environ.get('SIGNBRIDGE_LOCAL_GRU','auto')=='0' or not marker.is_file():
        return None
    name=marker.read_text().strip()
    if not re.fullmatch(r'rgb-attention-[0-9]+',name):
        raise ValueError('Invalid local run')
    run=BASE/'runs'/name
    report=json.loads((run/'verified_coverage.json').read_text())
    weights=[digest(run/'best.pt'),digest(BASE/'local_pose/full/decoder.pt')]
    cfg=json.loads((run/'config.json').read_text())
    if not (cfg['complete'] and report['checkpoint_sha256']==weights[0]
            and report['epochs']==cfg['epochs'] and report['views']==cfg['front']+cfg['side']
            and digest(BASE/'vocab.json')==cfg['checks']['vocab_sha256']):
        raise ValueError('Local model validation failed')
    signature=hashlib.sha256(''.join(weights+[digest(BASE/p) for p in (
        'generate_local.py','video_motion.py','local_decoder.py')]).encode()).hexdigest()[:16]
    return dict(revision='local-gru-'+signature,weights=weights,run=name)


def active():
    try:
        return installed()
    except (OSError,ValueError,KeyError,TypeError):
        return {'revision':'local-unavailable'}


def inspect(chunks):
    words=json.loads((BASE/'vocab.json').read_text())
    unsupported=[]
    for chunk in chunks:
        tokens=re.findall('[a-z0-9]+',chunk['text'].lower())
        if not 1<=len(tokens)<=100 or any(w not in words for w in tokens):
            unsupported.append(dict(chunk_id=chunk['id'],reason='tokenizer_unsupported'))
    return dict(checked_chunks=len(chunks),unsupported_chunks=unsupported)
