"""Deterministic global pacing: preserve every frame instead of rushing long signs."""
def allocate_speech_pauses(items):
    """Extend a short sign into adjacent silence, never across other speech."""
    for item in items:
        item.update(source_start=item['start'], source_end=item['end'])
    for i, item in enumerate(items):
        if not item.get('supported'):
            continue
        missing = (item.get('duration_ms') or 0) / 1000 - (item['end'] - item['start'])
        for j, edge, boundary, direction in ((i+1, 'end', 'start', 1), (i-1, 'start', 'end', -1)):
            if missing <= 0 or not 0 <= j < len(items):
                continue
            pause = items[j]
            if pause.get('supported') or pause.get('unsupported') or pause.get('text'):
                continue
            if abs(pause[boundary] - item[edge]) > .001:
                continue
            # Leave room to transition between poses. Prefer trailing silence.
            extra = min(missing, max(0., pause['end'] - pause['start'] - .16))
            item[edge] += direction * extra
            pause[boundary] = item[edge]
            missing -= extra


def motion_time_scale(items,max_rate=1.25):
    required=1.
    for item in items:
        if not item.get('supported'):continue
        span=item['end']-item['start']
        if span<=0:raise ValueError('Harakat uchun nutq oralig‘i yaroqsiz.')
        required=max(required,(item.get('duration_ms') or 0)/1000/span/max_rate)
    if required>4:
        raise ValueError('Harakat nutqdan juda uzun: 4× dan ko‘p sekinlatish kerak. Qisqaroq gap bilan qayta tayyorlang.')
    return required

def tempo_filters(scale):
    tempo=1/scale;filters=[]
    while tempo<.5:
        filters.append('atempo=0.5');tempo/=.5
    filters.append(f'atempo={tempo:.10f}')
    return ','.join(filters)

def rocketbox_capture_fps(items):
    """MaDiS emits 24 poses/s; at up to 1.25x playback they need 30 samples/s."""
    for item in items:
        if item.get('supported') and item.get('duration_ms', 0) > (item['end'] - item['start']) * 1000 + .5:
            return 30
    return 24
