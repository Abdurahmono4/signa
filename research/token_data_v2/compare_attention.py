"""Exploratory source-paired comparison of validation edit and length error."""
from pathlib import Path
import argparse, json, hashlib
import numpy as np
import torch
from generate_local import Generator, HERE, TEMPS
from train import load
from run import distance


def score(checkpoint, inputs, targets, checks):
    cfg=json.loads((checkpoint/'config.json').read_text())
    if cfg['checks']!=checks:
        raise ValueError('Comparison requires the same token dataset')
    ck=torch.load(checkpoint/'best.pt',map_location='cpu',weights_only=True)
    model=Generator(len(ck['vocab'])+2)
    model.load_state_dict(ck['state'])
    model.eval()
    torch.manual_seed(1729)
    predicted=model(inputs,True,TEMPS)
    values=[]
    for generated,truth in zip(predicted,targets,strict=True):
        edit=[distance(a.tolist(),b.tolist())/len(truth) for a,b in zip(generated.T,truth.T)]
        values.append([np.mean(edit),*edit,abs(len(generated)-len(truth))])
    result=np.array(values)
    reference=json.loads((checkpoint/'sampling_validation.json').read_text())['calibrated']
    np.testing.assert_allclose(result.mean(0)[[0,4]],[reference['macro_edit'],reference['length_mae']],atol=1e-6)
    return result


@torch.inference_mode()
def compare(candidate):
    torch.set_num_threads(3)
    checks=json.loads((HERE/'checks.json').read_text())
    raw=(HERE/'manifest.json').read_bytes()
    if hashlib.sha256(raw).hexdigest()!=checks['manifest_sha256']:
        raise ValueError('Manifest changed')
    sources=np.array([r['source'] for r in json.loads(raw)['splits']['val']])
    data=load('val',checks)
    def rows(key):
        offsets=data[key+'_offsets']
        return [data[key][a:b] for a,b in zip(offsets,offsets[1:])]
    x,y=rows('text'),rows('motion')
    assert len(sources)==len(x)==len(y)
    before=score(HERE/'runs/attention-1797693831602417400',x,y,checks)
    after=score(candidate,x,y,checks)
    diffs=before-after
    grouped=np.stack([diffs[sources==s].mean(0) for s in np.unique(sources)])
    rng=np.random.default_rng(1729)
    boot=grouped[rng.integers(len(grouped),size=(5000,len(grouped)))].mean(1)
    result=dict(split='validation',n=len(x),sources=len(grouped),positive_favors_candidate=True,
                metrics=['macro_edit','body_edit','left_edit','right_edit','length_mae'],
                baseline_clip_mean=before.mean(0).tolist(),candidate_clip_mean=after.mean(0).tolist(),
                source_mean_gain=grouped.mean(0).tolist(),
                source_gain_ci95=np.quantile(boot,[.025,.975],axis=0).T.tolist())
    (candidate/'validation_comparison.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(result))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--run',type=Path)
    options=parser.parse_args()
    compare(options.run or HERE/'runs'/(HERE/'paired_rgb/attention.done').read_text().strip())
