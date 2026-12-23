import uuid
import pytest
from fastapi.testclient import TestClient
from backend.app import main
from backend.app.core import STORE, save_job
from backend.tests.test_frame_validation import png

def test_repeated_frames_are_bounded_and_retryable():
    with TestClient(main.app) as client:
        ident, token = uuid.uuid4().hex, uuid.uuid4().hex
        directory = STORE / ident / token
        directory.mkdir(parents=True)
        save_job(dict(id=ident, status='frames', render_token=token, frame_count=50, settings={}))
        url = f'/api/jobs/{ident}/frames/{token}/0'
        raw = png()
        for _ in range(2):
            assert client.put(url + '?repeat=48', content=raw).status_code == 200
        assert len(list(directory.glob('*.png'))) == 48
        assert all(p.read_bytes() == raw for p in directory.glob('*.png'))
        for index, repeat in [(0, 0), (0, 49), (49, 2)]:
            assert client.put(f'/api/jobs/{ident}/frames/{token}/{index}?repeat={repeat}', content=raw).status_code == 422
        assert client.put(url.replace(token, uuid.uuid4().hex), content=raw).status_code == 409

def test_export_cache_requires_same_content_model_revision_and_existing_result(monkeypatch):
    # This fixture explicitly targets the legacy MaDiS path.
    monkeypatch.setattr('backend.app.local_video.active',lambda:None)
    with TestClient(main.app):
        ident, token = uuid.uuid4().hex, uuid.uuid4().hex
        directory = STORE / ident / token
        directory.mkdir(parents=True)
        (directory / 'result.mp4').write_bytes(b'test fixture')
        (STORE / ident / 'input.mp4').write_bytes(b'test input')
        job = dict(id=ident, result_token=token, status='done', source_sha256='test-digest',
                   language='en', speech_model='small', ext='.mp4', kind='video',
                   transcript_revision=1, probe={'validation':'streams-v1'},
                   settings=dict(resolution=1080, subtitles=True, layout='side_by_side',
                                 close_panel=True, size=.30, appearance='navy-v1', engine='neural', motion_revision='paced-panel-v13', capture_quality='high'))
        save_job(job)
        assert main.reusable_export('test-digest', '.mp4', 'small') is None
        job['panel_revision'] = main.PANEL_REVISION
        save_job(job)
        assert main.reusable_export('test-digest', '.mp4', 'small')['id'] == ident
        with monkeypatch.context() as patch:
            patch.setattr('backend.app.local_video.active',lambda:dict(revision='local-v1'))
            assert main.reusable_export('test-digest', '.mp4', 'small') is None
            job['neural_summary']={'local_model':'local-v1'}
            save_job(job)
            assert main.reusable_export('test-digest', '.mp4', 'small')['id']==ident
            del job['neural_summary']
            save_job(job)
        job['settings']['motion_revision'] = 'jaw-retarget-v6'
        save_job(job)
        assert main.reusable_export('test-digest', '.mp4', 'small') is None
        job['settings']['motion_revision'] = 'paced-panel-v13'
        save_job(job)
        assert main.reusable_export('different', '.mp4', 'small') is None
        assert main.reusable_export('test-digest', '.mp4', 'base') is None
        job['probe'] = {}
        save_job(job)
        assert main.reusable_export('test-digest', '.mp4', 'small') is None
        job['probe'] = {'validation':'streams-v1'}
        job['transcript_revision'] = 2
        save_job(job)
        assert main.reusable_export('test-digest', '.mp4', 'small') is None
        job['transcript_revision'] = 1
        save_job(job)
        (directory / 'result.mp4').unlink()
        assert main.reusable_export('test-digest', '.mp4', 'small') is None


@pytest.mark.parametrize('width', [1280, 1920])
def test_signing_panel_preserves_field_and_yuv_alignment(width):
    for percent in range(20, 46):
        panel = round(width * percent / 200) * 2
        figure, height = main.signing_panel_size(width, panel)
        assert figure >= panel and panel / figure >= .52
        assert (figure - panel) % 4 == 0
        assert height % 2 == 0 and abs(height - .75 * figure) <= 1
        if percent == 30:
            assert .572 <= figure / width <= .575


def test_short_phrase_borrows_only_silence_instead_of_slowing_whole_video():
    from backend.app.timing import allocate_speech_pauses, motion_time_scale
    items = [
        dict(start=0., end=.46, supported=True, duration_ms=1333),
        dict(start=.46, end=1.36, supported=False, text=''),
        dict(start=1.36, end=8.42, supported=True, duration_ms=3167),
    ]
    assert motion_time_scale(items) == pytest.approx(2.31826, rel=1e-5)
    allocate_speech_pauses(items)
    assert items[0]['source_end'] == .46
    assert items[0]['end'] == items[1]['start'] == pytest.approx(1.2)
    assert items[2]['start'] == 1.36
    assert motion_time_scale(items) == 1.


def test_pause_is_shared_without_overlapping_or_covering_unsupported_speech():
    from backend.app.timing import allocate_speech_pauses
    items = [
        dict(start=0., end=1., unsupported=True),
        dict(start=1., end=2., supported=True, duration_ms=1400),
        dict(start=2., end=3.),
        dict(start=3., end=4., supported=True, duration_ms=2000),
        dict(start=4., end=6., unsupported=True),
    ]
    allocate_speech_pauses(items)
    assert items[1]['start'] == 1 and items[3]['end'] == 4
    assert items[2]['end'] - items[2]['start'] == pytest.approx(.16)
    assert all(a['end'] == b['start'] for a, b in zip(items, items[1:]))


def test_panel_capture_reduces_pixels_only_for_matching_video_layout():
    settings = dict(avatar_model='rocketbox', motion_revision='paced-panel-v13',
                    capture_quality='high', close_panel=True, size=.30, layout='side_by_side')
    assert main.frame_size(dict(kind='video', settings=settings)) == (576, 768)
    assert main.frame_size(dict(kind='audio', settings=settings)) == (1024, 768)
    for change in [dict(motion_revision='portrait-v12'), dict(layout='overlay'), dict(size=.4)]:
        assert main.frame_size(dict(kind='video', settings=settings | change)) == (1024, 768)
