from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from backend.app import neural_api as api


def test_preview_validation_and_missing_assets(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "ROOT", tmp_path)
    for text, code in [("...", 422), ("hello", 503)]:
        with pytest.raises(HTTPException) as error:
            api.local_motion(api.LocalMotionInput(text=text))
        assert error.value.status_code == code


def test_preview_releases_lock_on_unknown_words(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "ROOT", tmp_path)
    monkeypatch.setattr(api, "MODEL_ROOT", tmp_path)
    for name in ("models/MaDiS/runtime/.venv/Scripts/python.exe",
                 "research/token_data_v2/runs/attention-1797693831602417400/best.pt",
                 "research/token_data_v2/generate_local.py",
                 "research/token_data_v2/local_pose/decoder.pt"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    monkeypatch.setattr(api.subprocess, "run", lambda *a, **kw: SimpleNamespace(stdout='{"error":"unknown_words"}'))
    for _ in range(2):
        with pytest.raises(HTTPException) as error:
            api.local_motion(api.LocalMotionInput(text="unseenword"))
        assert error.value.status_code == 422
        assert not api._preview_lock.locked()

def test_local_vocabulary_preserves_unknown_intervals(tmp_path, monkeypatch):
    from backend.app import local_video
    monkeypatch.setattr(local_video, 'BASE', tmp_path)
    (tmp_path/'vocab.json').write_text('{"hello":2,"world":3}')
    segments=[dict(id='0',text='Hello, world!'),dict(id='1',text='Hello unseen')]
    assert local_video.inspect(segments)==dict(checked_chunks=2,unsupported_chunks=[
        dict(chunk_id='1',reason='tokenizer_unsupported')])
    assert segments[1]['text']=='Hello unseen'


def test_motion_cache_respects_local_revision():
    from backend.app.neural_engine import key_for
    raw=dict(id='one',revision=1,segments='[]')
    assert len({key_for(raw),key_for(dict(raw,local=dict(revision='a'))),
                key_for(dict(raw,local=dict(revision='b')))})==3
