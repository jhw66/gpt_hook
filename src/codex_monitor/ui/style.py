from datetime import datetime

NIGHT = '#0b1020'
INK = '#f3f6ff'
SOFT = '#a8b6d3'
MINT = '#53f3d1'
VIOLET = '#b09bff'
LINE = '#25334d'
TRACK = '#1b2841'
AMBER = '#ffbe85'
MASK = '#010203'


def compact(value):
    for threshold, unit in ((10**9, 'B'), (10**6, 'M'), (1000, 'k')):
        if value >= threshold:
            return f'{value / threshold:.2f}{unit}'
    return str(value)


def stamp(value):
    return datetime.fromtimestamp(value).strftime('%m/%d %H:%M') if value else '时间未知'


def amount(value):
    return f'{value:,}' if value is not None else '—'


def duration(value):
    if value is None:
        return '—'
    minutes, seconds = divmod(max(0, int(value)), 60)
    hours, minutes = divmod(minutes, 60)
    return f'{hours}:{minutes:02}:{seconds:02}' if hours else f'{minutes}:{seconds:02}'


def bytes_text(value):
    if value is None:
        return '未采集'
    for unit in ('B', 'KB', 'MB', 'GB'):
        if value < 1024:
            return f'{value:.1f} {unit}'
        value /= 1024
    return f'{value:.1f} TB'
