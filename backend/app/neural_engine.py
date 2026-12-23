"""Local MaDiS generation queue, kept separate from the speech environment."""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import queue
import re
import subprocess
import threading
import time
from . import local_video
from .neural_text import model_caption,INPUT_NORMALIZATION
from .neural_limits import check_chunks,MAX_MOTION_FRAMES
from .inference.synchronized_decoder import DECODER_GUARD

MODEL_REVISION = 'ceaed59c964820f2c13401a0870b2988686956ad'
CACHE_VERSION = 'signa-madis-plan-v6-aligned-tail-hold'
_guard = threading.Lock()
_states: dict[str, dict] = {}
_cancel: dict[str, threading.Event] = {}
_processes: dict[str, subprocess.Popen] = {}


def stop_process(process):
    if process.poll() is not None:
        return
    if os.name == 'nt':
        # The Windows venv executable can launch a base-Python child. Stop the
        # tree owned by this inference request so cancellation leaves no worker.
        try:
            result = subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), timeout=15)
            if result.returncode and process.poll() is None:
                process.terminate()
        except (OSError, subprocess.TimeoutExpired):
            if process.poll() is None:
                process.terminate()
    else:
        process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=10)


_idle_worker = None


def _release_worker(process, lines, base):
    """Keep at most one serialized CPU worker between consecutive uploads."""
    global _idle_worker
    def expire():
        global _idle_worker
        with _guard:
            if not _idle_worker or _idle_worker[0] is not process or _idle_worker[3] is not timer:
                return
            _idle_worker = None
        process.stdin.close()

    timer = threading.Timer(180, expire)
    timer.daemon = True
    with _guard:
        _idle_worker = (process, lines, base, timer)
    timer.start()


def _acquire_worker(command, base, request, output):
    global _idle_worker
    with _guard:
        idle, _idle_worker = _idle_worker, None
    if idle:
        process, lines, previous, timer = idle
        timer.cancel()
        if previous == base and process.poll() is None:
            try:
                process.stdin.write(json.dumps(dict(request=request, output=str(output))) + '\n')
                process.stdin.flush()
                return process, lines
            except OSError:
                pass
        stop_process(process)
    worker = subprocess.Popen([*command, '--worker'], stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8',
        errors='replace', creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    lines = queue.Queue()
    def read_output():
        for line in worker.stdout:
            lines.put(line)
    threading.Thread(target=read_output, daemon=True).start()
    return worker, lines


def shutdown():
    global _idle_worker
    with _guard:
        for event in _cancel.values():
            event.set()
        processes = list(_processes.values())
        if _idle_worker:
            _idle_worker[3].cancel()
            processes.append(_idle_worker[0])
            _idle_worker = None
    for process in processes:
        stop_process(process)


def readiness(root: Path):
    base = root / 'models' / 'MaDiS'
    required = {
        'sft_how2sign.ckpt': 6295891758,
        'Qwen3-0.6B-Base-en-zh-de.zip': 902653548,
        'mean.pt': 1909, 'std.pt': 1904,
    }
    missing = [name for name, size in required.items()
               if not (base / 'assets' / name).is_file()
               or (base / 'assets' / name).stat().st_size != size]
    runtime = base / 'runtime'
    if not (runtime / '.signa-ready.json').is_file() or not (runtime / '.venv' / 'Scripts' / 'python.exe').is_file():
        missing.append('CPU runtime')
    if not (base / 'source' / 'mGPT' / 'archs' / 'madis.py').is_file():
        missing.append('MaDiS source')
    qwen = base / 'assets' / 'Qwen3-0.6B-Base-en-zh-de'
    if not all((qwen / name).is_file() for name in ['config.json', 'pytorch_model.bin', 'tokenizer.json', 'map_ids.pkl']):
        missing.append('Qwen extraction')
    downloaded = 0
    newest = 0.
    for name, size in required.items():
        target = base / 'assets' / name
        if target.is_file() and target.stat().st_size == size:
            downloaded += size
            continue
        parts = base / 'assets' / 'range-parts' / name
        if parts.is_dir():
            entries = [part.stat() for part in parts.glob('*.part')]
            downloaded += min(size, sum(part.st_size for part in entries))
            newest = max([newest] + [part.st_mtime for part in entries])
    return {'ready': not missing, 'model': 'MaDiS-How2Sign',
            'revision': MODEL_REVISION, 'device': 'cpu', 'missing': missing,
            'installing': bool(missing) and time.time()-newest < 180,
            'downloaded_bytes': downloaded, 'total_bytes': sum(required.values())}


def chunks(segments):
    """Keep sentences together, with bounded inputs and estimated source timing."""
    result = []
    for index, segment in enumerate(segments):
        text = str(segment.get('text', '')).strip()
        words = text.split()
        if not words:
            continue
        aligned = segment.get('words') or []
        aligned_text = ' '.join(str(word.get('word', '')).strip() for word in aligned)
        if aligned and ' '.join(aligned_text.split()) == ' '.join(text.split()):
            group = []
            def add_group():
                if group:
                    result.append({'id': str(len(result)), 'text': ' '.join(str(w['word']).strip() for w in group),
                        'start': float(group[0]['start']), 'end': float(group[-1]['end']),
                        'segment_index': index})
            for word in aligned:
                if group and (float(word['start'])-float(group[-1]['end']) >= .5
                              or re.search(r'[.!?]$', str(group[-1]['word']).strip())
                              or len(group) >= 40):
                    add_group()
                    group = []
                group.append(word)
            add_group()
            continue
        phrases = re.split(r'(?<=[.!?])\s+', text)
        groups = []
        for phrase in phrases:
            tokens = phrase.split()
            while tokens:
                groups.append(' '.join(tokens[:40]))
                tokens = tokens[40:]
        start, end = float(segment['start']), float(segment['end'])
        cursor = start
        consumed = 0
        for phrase in groups:
            consumed += len(phrase.split())
            finish = start + (end-start) * consumed / len(words)
            result.append({'id': str(len(result)), 'text': phrase,
                           'start': cursor, 'end': finish, 'segment_index': index})
            cursor = finish
    merged = []
    for item in result:
        previous = merged[-1] if merged else None
        if (previous and item['start']-previous['end'] < .5
                and not re.search(r'[.!?]$', previous['text'])
                and item['end']-previous['start'] <= 16
                and len(previous['text'].split())+len(item['text'].split()) <= 40):
            previous['text'] += ' ' + item['text']
            previous['end'] = item['end']
        else:
            merged.append(dict(item))
    for index, item in enumerate(merged):
        item['id'] = str(index)
    return merged


def key_for(row):
    value = json.dumps([row['id'], row['revision'], row['segments'], row.get('local',{}).get('revision',MODEL_REVISION), CACHE_VERSION],
                       ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(value.encode()).hexdigest()[:32]


def folder(data, row):
    return data / 'neural' / key_for(row)


def ready_summary(path, key):
    plan = json.loads(path.read_text(encoding='utf-8'))
    return {'status': 'ready', 'phase': 'ready', 'progress': 100, 'key': key,
            'generated_phrases': int(plan.get('playable_signs', 0)),
            'unsupported_phrases': int(plan.get('unsupported_phrases', 0)),
            'partial_motion': bool(plan.get('partial_motion', False))}


def status(data, row):
    key = key_for(row)
    with _guard:
        state = _states.get(key)
        if state:
            return dict(state)
    path = folder(data, row) / 'plan.json'
    if path.is_file():
        return ready_summary(path, key)
    return {'status': 'idle', 'phase': 'idle', 'progress': 0, 'key': key}


def validated_unsupported(segments, unsupported_chunks=None):
    """Keep explicit tokenizer or motion failures as caption-only intervals."""
    by_id = {str(s['id']): s for s in segments}
    unsupported = {}
    for chunk in unsupported_chunks or []:
        if not isinstance(chunk, dict):
            raise ValueError('Qo‘llanmaydigan ibora ma’lumoti yaroqsiz.')
        ident = str(chunk.get('chunk_id', ''))
        if ident not in by_id or ident in unsupported:
            raise ValueError('Qo‘llanmaydigan ibora identifikatori yaroqsiz.')
        reason = chunk.get('reason', 'tokenizer_unsupported')
        if reason not in ('tokenizer_unsupported', 'invalid_motion'):
            raise ValueError('Qo‘llanmaydigan ibora sababi yaroqsiz.')
        unsupported[ident] = reason
    return unsupported


def enqueue(root, data, row, worker_lock, before_load, unsupported_chunks=None):
    segments = chunks(json.loads(row['segments'] or '[]'))
    unsupported = validated_unsupported(segments, unsupported_chunks)
    if not segments or len(unsupported) == len(segments):
        raise ValueError('Bu matn uchun avatar ijrosi mavjud emas. Matn va subtitrdan foydalaning.')
    check_chunks(len(segments)-len(unsupported))
    key = key_for(row)
    with _guard:
        existing = _states.get(key, {})
        if existing.get('status') in {'queued', 'processing'}:
            return dict(existing)
        if (folder(data, row) / 'plan.json').is_file():
            return ready_summary(folder(data, row) / 'plan.json', key)
        if any(state['status'] in {'queued', 'processing'} for state in _states.values()):
            raise RuntimeError('Boshqa avatar tayyorlanmoqda. Yakunlanishini kuting.')
        state = {'status': 'queued', 'phase': 'queued', 'progress': 0, 'key': key,
                 'unsupported_phrases': len(unsupported), 'generated_phrases': 0,
                 'completed_segments': 0, 'total_segments': len(segments)-len(unsupported)}
        _states[key] = state
        stop = _cancel[key] = threading.Event()
    thread = threading.Thread(target=_generate,
        args=(root, data, dict(row), worker_lock, before_load, stop, unsupported_chunks), daemon=True)
    thread.start()
    return dict(state)


def cancel(row):
    with _guard:
        event = _cancel.get(key_for(row))
        if event:
            event.set()
            return True
    return False


def cached_phrases(data, out, payload):
    """Each MaDiS segment is decoded independently. Never reuse its old timestamps."""
    wanted = {s['text'] for s in payload['segments']}
    settings = {k:v for k,v in payload.items() if k != 'segments'}
    found = {}
    for path in sorted((data/'neural').glob('*/request.json')):
        if path.parent == out:
            continue
        try:
            previous = json.loads(path.read_text('utf8'))
            phrases = {str(s['id']):s['text'] for s in previous.pop('segments')}
            if previous != settings or wanted.isdisjoint(phrases.values()):
                continue
            base = (path.parent/'motion').resolve()
            if not base.is_relative_to(path.parent.resolve()):
                continue
            index = json.loads((base/'index.json').read_text('utf8'))
            if index['status'] != 'ready':
                continue
            for m in index['motions']:
                text = m['text']
                if (text not in wanted or phrases.get(str(m['id'])) != text
                        or m['model_revision'] != MODEL_REVISION
                        or m.get('decoder_guard') != DECODER_GUARD
                        or m.get('input_normalization_version') != 'terminal-punctuation-compact-vocabulary-v1'):
                    continue
                src = (base/m['motion_json']).resolve()
                if not src.is_relative_to(base):
                    continue
                pose = json.loads(src.read_text('utf8'))
                frames = pose['features']
                if (pose.get('text',text) != text or not 4 <= len(frames) <= 400
                        or len(frames) != m['frame_count']
                        or any(len(f)!=133 or not all(map(math.isfinite,f)) for f in frames)):
                    continue
                if 'max_tokens' in settings and (pose.get('text') != text or pose.get('fps') != 24
                        or pose.get('model_revision') != MODEL_REVISION or pose.get('decoder_guard') != DECODER_GUARD
                        or abs(m['duration']-len(frames)/24) > .001):
                    continue
                found[text] = (m, pose)
                wanted.remove(text)
                if not wanted:
                    return found
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
            continue
    return found


def merge_phrases(out, payload, cached, index):
    target = out/'motion'
    target.mkdir(exist_ok=True)
    generated = {str(m['id']):m for m in index['motions']}
    ordered = []
    for i, seg in enumerate(payload['segments']):
        ident, text = str(seg['id']), seg['text']
        if text in cached:
            m, pose = cached[text]
            filename = f'{i:04d}.json'
            (target/filename).write_text(json.dumps(dict(pose,id=ident)),encoding='utf8')
            result = dict(m,id=ident,motion_json=filename,reused=True)
            result.pop('motion_npz',None)
            ordered.append(result)
        elif ident in generated:
            ordered.append(generated[ident])
    index.update(motions=ordered, segment_count=len(payload['segments']),
                 completed_segments=len(ordered), reused_segments=sum(s['text'] in cached for s in payload['segments']))
    temporary = target/'index.tmp'
    temporary.write_text(json.dumps(index),encoding='utf8')
    temporary.replace(target/'index.json')


def reuse_motion_request(data, out, payload):
    cached = cached_phrases(data, out, payload)
    if not all(s['text'] in cached for s in payload['segments']):
        return False
    merge_phrases(out, payload, cached, dict(status='ready',motions=[]))
    return True


def _generate(root, data, row, worker_lock, before_load, stop, unsupported_chunks=None):
    key = key_for(row)
    out = folder(data, row)
    out.mkdir(parents=True, exist_ok=True)
    process = None
    def update(**values):
        with _guard:
            _states[key].update(values)
    try:
        segments = chunks(json.loads(row['segments'] or '[]'))
        if not segments:
            raise ValueError('Nutq matni bo‘sh. Nutqli video yoki audio tanlang.')
        unsupported = validated_unsupported(segments, unsupported_chunks)
        compatible = [s for s in segments if s['id'] not in unsupported]
        if not compatible:
            raise ValueError('Bu matn uchun avatar ijrosi mavjud emas. Matn va subtitrdan foydalaning.')
        request = out / 'request.json'
        payload = {'segments': [{'id': s['id'], 'text': model_caption(s['text'])} for s in compatible],
                   'input_normalization': INPUT_NORMALIZATION,
                   'max_tokens': 100, 'threads': 8, 'seed': 1234}
        local=row.get('local')
        if local:
            payload=dict(**local,segments=[dict(id=s['id'],text=s['text']) for s in compatible])
        request.write_text(json.dumps(payload), encoding='utf-8')
        with worker_lock:
            if stop.is_set():
                raise InterruptedError()
            cached = {} if local else cached_phrases(data, out, payload)
            pending = [s for s in payload['segments'] if s['text'] not in cached]
            if local:
                update(status='processing',phase='generating_motion',progress=5)
                python=root/'models/MaDiS/runtime/.venv/Scripts/python.exe'
                with (out/'local.log').open('w',encoding='utf8') as log:
                    process=subprocess.Popen([str(python),'-B',str(local_video.BASE/'video_motion.py'),
                        str(request.resolve()),str((out/'motion').resolve())],stdout=log,stderr=log,
                        creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                    with _guard:
                        _processes[key]=process
                    started=time.monotonic()
                    while process.poll() is None:
                        if stop.wait(.2):
                            raise InterruptedError()
                        if time.monotonic()-started>120+5*len(compatible):
                            raise TimeoutError('Mahalliy model vaqt chegarasidan oshdi.')
                        done=len(list((out/'motion').glob('[0-9]*.json')))
                        update(completed_segments=min(done,len(compatible)),progress=min(95,5+round(90*done/len(compatible))))
                    if process.returncode:
                        raise ValueError('Mahalliy model ijro yarata olmadi. Model jurnalini tekshiring.')
                    process=None
            elif not pending:
                merge_phrases(out,payload,cached,dict(status='ready',motions=[]))
                update(status='processing', phase='reusing_motion', progress=95)
            else:
                if cached:
                    request = out/'pending.json'
                    request.write_text(json.dumps(dict(payload,segments=pending)),encoding='utf8')
                before_load()
                update(status='processing', phase='loading_model', progress=2)
                base = root / 'models' / 'MaDiS'
                command = [str(base / 'runtime' / '.venv' / 'Scripts' / 'python.exe'),
                           str(Path(__file__).resolve().parent / 'inference' / 'madis_runner.py'),
                           '--model-root', str(base.resolve()),
                           '--request', str(request), '--output-dir', str(out / 'motion'), '--debug']
                process, lines = _acquire_worker(command, base, dict(payload,segments=pending), out / 'motion')
                with _guard:
                    _processes[key] = process
                started = time.monotonic()
                log = []
                failure_message = ''
                while process.poll() is None or not lines.empty():
                    if stop.is_set():
                        raise InterruptedError()
                    if time.monotonic()-started > max(1800, 300*len(compatible)):
                        raise TimeoutError('Avatar tayyorlash vaqti tugadi. Qisqaroq video bilan sinang.')
                    try:
                        line = lines.get(timeout=.25)
                    except queue.Empty:
                        continue
                    log.append(line)
                    log = log[-200:]
                    try:
                        event = json.loads(line)
                        if event.get('event') in {'progress', 'segment_completed'}:
                            completed = len(compatible)-len(pending)+min(len(pending), max(0, int(event.get('completed_segments', 0))))
                            update(phase=event.get('stage', 'generating_motion'),
                                   completed_segments=completed,
                                   progress=min(95, max(5, round(5+90*completed/len(compatible)))))
                        elif event.get('event') == 'completed':
                            if process.poll() is None and not stop.is_set():
                                _release_worker(process, lines, base)
                                process = None
                            break
                        elif event.get('event') == 'failed':
                            failure_message = str(event.get('message', ''))
                    except (ValueError, TypeError):
                        pass
                (out / 'inference.log').write_text(''.join(log), encoding='utf-8')
                if process and process.returncode:
                    if 'ishora tokenlarini' in failure_message or 'motion tokens' in failure_message:
                        raise RuntimeError('ASL modeli bu gap uchun harakat yarata olmadi. Nutq matnini tekshirib qayta urinib ko‘ring.')
                    if 'Unsupported text tokens' in failure_message:
                        raise RuntimeError('Matndagi ayrim so‘zlar ASL modelining matn lug‘atida yo‘q. Nutq matnini tekshirish kerak.')
                    raise RuntimeError('ASL modeli ishga tushmadi. Model jurnalini tekshirish kerak.')
        index = json.loads((out / 'motion' / 'index.json').read_text(encoding='utf-8'))
        if cached and pending and index.get('status') == 'ready':
            merge_phrases(out,payload,cached,index)
        if index.get('status') != 'ready':
            raise ValueError('Model barcha gaplar uchun ijroni yakunlamadi.')
        if stop.is_set():
            raise InterruptedError()
        rejected = [{'chunk_id': entry['id'], 'reason': 'invalid_motion'}
                    for entry in index.get('rejected', [])]
        if not index['motions']:
            raise ValueError('Model yaroqli avatar harakati yaratmadi. Matn va subtitrni yuklab olishingiz mumkin.')
        plan = build_plan(row, segments, index['motions'], key, [*(unsupported_chunks or []), *rejected])
        if local: plan['local_model']=local['revision']
        temp = out / 'plan.tmp'
        temp.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        temp.replace(out / 'plan.json')
        update(status='ready', phase='ready', progress=100,
               generated_phrases=plan['playable_signs'], unsupported_phrases=plan['unsupported_phrases'],
               partial_motion=plan['partial_motion'])
    except InterruptedError:
        update(status='cancelled', phase='cancelled', error='Avatar tayyorlash bekor qilindi.')
    except Exception as exc:
        update(status='failed', phase='failed', error=str(exc))
    finally:
        try:
            if process:
                stop_process(process)
        finally:
            with _guard:
                _cancel.pop(key, None)
                _processes.pop(key, None)


def build_plan(row, segments, motions, key, unsupported_chunks=None):
    unsupported = validated_unsupported(segments, unsupported_chunks)
    by_id = {str(m['id']): m for m in motions}
    if len(by_id) != len(motions):
        raise ValueError('Model bir xil ibora uchun takroriy harakat qaytardi.')
    check_chunks(len(motions))
    if sum(int(m.get('frame_count',math.ceil(float(m.get('duration',0))*24))) for m in motions)>MAX_MOTION_FRAMES:
        raise ValueError('Harakat kadrlarining umumiy chegarasi oshdi. Videoni qisqaroq bo‘laklarga ajrating.')
    items = []
    position = 0.
    source_cursor = 0.
    def append(text, start, end, clip=None, segment_index=None, reason=None):
        nonlocal position
        span = max(0., end-start)
        motion_duration = float(clip['duration']) if clip else 0.
        rate = min(1.25, motion_duration/span) if clip and span > 0 else 1.
        rate = max(1., rate)
        duration = motion_duration/rate
        slot = max(span, duration)
        if slot <= 0:
            return
        items.append({'rendering': 'sign' if clip else 'unsupported' if reason else 'gap', 'word_text': text,
            'letter': None, 'segment_index': segment_index, 'start': start, 'end': end,
            'text': text, 'status': 'generated' if clip else 'unsupported' if reason else 'gap',
            'unsupported_reason': reason, 'sync_status': 'estimated',
            'timing': 'estimated' if clip else 'gap', 'word_count': len(text.split()), 'clip': clip,
            'media_start': start, 'media_end': end, 'media_play_start': start, 'media_play_end': end,
            'duration': duration, 'slot_duration': slot, 'hold_duration': max(0., slot-span),
            'playback_start': position, 'playback_end': position+slot,
            'clip_start': 0., 'clip_end': motion_duration, 'playback_rate': rate})
        position += slot
    for segment in segments:
        motion = by_id.get(segment['id'])
        reason = unsupported.get(segment['id'])
        if reason and motion is not None:
            raise ValueError('Qo‘llanmaydigan ibora uchun model harakati noto‘g‘ri biriktirilgan.')
        if not reason and (motion is None or not math.isfinite(float(motion.get('duration', 0))) or not 0 < float(motion.get('duration', 0)) <= 20):
            raise ValueError('Model barcha nutq bo‘laklari uchun harakat qaytarmadi.')
        start = max(source_cursor, min(float(row['duration']), float(segment['start'])))
        end = max(start, min(float(row['duration']), float(segment['end'])))
        if start > source_cursor:
            append('', source_cursor, start)
        if reason:
            append(segment['text'], start, end, segment_index=segment['segment_index'], reason=reason)
            source_cursor = end
            continue
        clip = {'id': f'neural-{key}-{segment["id"]}', 'phrase': segment['text'],
            'duration': float(motion['duration']), 'keyframes': [], 'status': 'model_generated',
            'source': row.get('local',{}).get('revision','MaDiS-How2Sign'), 'license': 'CC-BY-NC-ND-4.0',
            'neural_asset': f'/api/jobs/{row["id"]}/neural/motions/{segment["id"]}?key={key}'}
        append(segment['text'], start, end, clip, segment['segment_index'])
        source_cursor = end
    if source_cursor < float(row['duration']):
        append('', source_cursor, float(row['duration']))
    total_words = sum(len(s['text'].split()) for s in segments)
    generated_words = sum(item['word_count'] for item in items if item['clip'])
    unsupported_words = sum(item['word_count'] for item in items if item['unsupported_reason'])
    generated_count = sum(bool(item['clip']) for item in items)
    return {'job_id': row['id'], 'revision': row['revision'], 'mode': 'neural_asl','input_normalization':INPUT_NORMALIZATION,
        'playback': 'paced', 'language': 'ASL', 'input_language': 'en',
        'presentation': 'sentences', 'fingerspelling_enabled': False,
        'complete_translation': False, 'source_preview_enabled': True,
        'media_duration': row['duration'], 'playback_duration': position,
        'hold_duration': position-float(row['duration']), 'items': items,
        'playable_signs': generated_count, 'matched': generated_count, 'source_previews': 0,
        'unsupported_phrases': len(unsupported), 'unsupported_words': unsupported_words,
        'partial_motion': bool(unsupported), 'total_phrases': len(segments),
        'total_words': total_words, 'signed_words': generated_words, 'spelled_words': 0,
        'caption_words': unsupported_words, 'fingerspelling_letters': 0, 'dictionary_missing_words': [],
        'missing_words': [], 'limitations': ['Model yaratgan ASL ijrosi; ASL mutaxassisi tekshiruvi talab etiladi.',
            'Nutq va ishora vaqti taxminiy moslangan.',
            'Model qabul qilmagan iboralar ishoraga aylantirilmagan; ularning matni va vaqti subtitr uchun saqlangan.'],
        'spelling_limits': {'max_word_length': 0, 'max_letters': 0, 'max_added_seconds': 0, 'limited_words': []}}
