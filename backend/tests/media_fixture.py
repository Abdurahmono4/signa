"""Upload real videos and seed historical audio jobs through storage only."""
import shutil
import uuid

from backend.app.core import STORE, probe, save_job


def media_job(client, source):
    if source.suffix != '.wav':
        with source.open('rb') as media:
            response = client.post('/api/upload', files={'file': (source.name, media)})
        assert response.status_code == 201, response.text
        return response.json()

    ident = uuid.uuid4().hex
    (STORE / ident).mkdir()
    shutil.copyfile(source, STORE / ident / 'input.wav')
    job = dict(id=ident, name=source.name, kind='audio', ext='.wav',
               duration=float(probe(source)['format']['duration']), status='uploaded',
               progress=0, phase='Yuklandi', segments=[], translation=None, error=None)
    save_job(job)
    return job
