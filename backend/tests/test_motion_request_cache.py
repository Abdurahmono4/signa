import json
from backend.app.neural_engine import reuse_motion_request, MODEL_REVISION, DECODER_GUARD

def test_request_cache_rejects_mismatches_and_invalid_paths(tmp_path):
    source = tmp_path / 'neural' / 'previous'
    motion = source / 'motion'
    motion.mkdir(parents=True)
    payload = dict(segments=[dict(id='0', text='Hello.')], seed=1234)
    (source / 'request.json').write_text(json.dumps(payload))
    (motion / 'pose.json').write_text(json.dumps(dict(features=[[0]*133]*4)))
    record = dict(id='0', text='Hello.', model_revision=MODEL_REVISION,
                  decoder_guard=DECODER_GUARD,
                  input_normalization_version='terminal-punctuation-compact-vocabulary-v1',
                  motion_json='pose.json', frame_count=4)
    index = dict(status='ready', motions=[record])
    (motion / 'index.json').write_text(json.dumps(index))
    target = tmp_path / 'neural' / 'next'
    target.mkdir()
    assert reuse_motion_request(tmp_path, target, payload)
    assert json.loads((target/'motion/index.json').read_text())['motions'][0]['motion_json']=='0000.json'
    assert not reuse_motion_request(tmp_path, target, dict(payload, seed=999))
    record['motion_json'] = str(tmp_path/'outside.json')
    (tmp_path/'outside.json').write_text(json.dumps(dict(features=[[0]*133]*4)))
    (motion/'index.json').write_text(json.dumps(index))
    assert not reuse_motion_request(tmp_path, target, payload)

def test_phrase_cache_mixed_order_repeated_and_unseen(tmp_path):
    from backend.app.neural_engine import cached_phrases, merge_phrases
    base = tmp_path / 'neural' / 'source'
    motion = base / 'motion'
    motion.mkdir(parents=True)
    source = dict(segments=[dict(id='0', text='Turn left.')],seed=1234)
    (base/'request.json').write_text(json.dumps(source))
    m = dict(id='0',text='Turn left.',model_revision=MODEL_REVISION,decoder_guard=DECODER_GUARD,
             input_normalization_version='terminal-punctuation-compact-vocabulary-v1',
             motion_json='pose.json',frame_count=4)
    (motion/'index.json').write_text(json.dumps(dict(status='ready',motions=[m])))
    (motion/'pose.json').write_text(json.dumps(dict(id='0',text=m['text'],features=[[1]*133]*4)))
    out = tmp_path/'neural'/'new'
    out.mkdir()
    req = dict(seed=1234,segments=[dict(id=str(i),text=t) for i,t in enumerate(
        ['Turn right.','Turn left.','Turn left.'])])
    cached = cached_phrases(tmp_path,out,req)
    assert list(cached)==['Turn left.']
    index = dict(status='ready',motions=[dict(id='0',text='Turn right.')])
    merge_phrases(out,req,cached,index)
    assert index['reused_segments']==2
    assert [(m['id'],m['text']) for m in index['motions']]==[(s['id'],s['text']) for s in req['segments']]
    assert json.loads((out/'motion/0002.json').read_text())['id']=='2'
    (motion/'pose.json').write_text(json.dumps(dict(features=[[0]*132]*4)))
    assert not cached_phrases(tmp_path,out,req)
