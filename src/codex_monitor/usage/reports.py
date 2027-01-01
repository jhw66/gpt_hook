"""Local calendar periods and attribution for the usage drawer."""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta


def bounds(day, period):
    if period == '日':
        return day, day
    if period == '周':
        start = day - timedelta(days=day.weekday())
        return start, start + timedelta(days=6)
    if period == '月':
        start = day.replace(day=1)
        following = (start + timedelta(days=32)).replace(day=1)
        return start, following - timedelta(days=1)
    return date.min, date.max


@dataclass
class Usage:
    incoming: int = 0
    outgoing: int = 0
    other: int = 0
    missing: int = 0
    legacy: int = 0
    latest: float = 0
    records: list = field(default_factory=list)

    @property
    def total(self):
        return self.incoming + self.outgoing + self.other

    def add(self, call):
        self.latest = max(self.latest, call['time'] or 0)
        data = call['usage']
        incoming, outgoing = data.get('input_tokens'), data.get('output_tokens')
        if incoming is None or outgoing is None:
            if data.get('visible_estimate'):
                self.incoming += incoming or 0
                self.outgoing += outgoing or 0
                self.missing += 1
            elif data.get('total_tokens') is not None:
                self.other += data['total_tokens']
            else:
                self.missing += 1
        else:
            self.incoming += incoming
            self.outgoing += outgoing
        self.legacy += call['id'].startswith('legacy:')
        self.records.append(call)


def shift_period(start, period, count):
    if period == '月':
        year, month = divmod(start.year * 12 + start.month - 1 + count, 12)
        return date(year, month + 1, 1)
    return start + timedelta(days=count * (7 if period == '周' else 1))


def token_total(data):
    incoming, outgoing = data.get('input_tokens'), data.get('output_tokens')
    if incoming is None or outgoing is None:
        if data.get('visible_estimate'):
            return (incoming or 0) + (outgoing or 0)
        return data.get('total_tokens') or 0
    return incoming + outgoing


class Calendar:
    """Index the immutable usage snapshot once, independent of the selected view."""

    def __init__(self, calls):
        self.calls = calls
        self.buckets = defaultdict(list)
        self.daily = defaultdict(int)
        self.undated = 0
        self.total = 0
        for call in calls:
            total = token_total(call['usage'])
            self.total += total
            if call['time']:
                day = date.fromtimestamp(call['time'])
                self.buckets[day].append(call)
                self.daily[day] += total
            else:
                self.undated += 1
        self.first = min(self.daily, default=None)
        self.series = {'日': self.daily, '全部': self.daily, '周': defaultdict(int), '月': defaultdict(int)}
        for day, total in self.daily.items():
            for period in ('周', '月'):
                self.series[period][bounds(day, period)[0]] += total

    def recent(self, now):
        five_hours = week = 0
        start = now - 7 * 86400
        for row in self.between(date.fromtimestamp(start), date.fromtimestamp(now)):
            if start <= row['time'] <= now:
                total = token_total(row['usage'])
                week += total
                if row['time'] >= now - 5 * 3600:
                    five_hours += total
        return five_hours, week

    def between(self, start, end):
        if start == date.min:
            return self.calls
        return (call for day, rows in self.buckets.items() if start <= day <= end for call in rows)


def local_totals(data):
    calls, threads, _ = data
    owners = {t['id']: k for k, v in threads.items() for t in v['turns'] if t.get('root') == t['id']}
    totals = {}
    for call in calls:
        u = call['usage']
        if u.get('total_tokens') is None and (
            u.get('input_tokens') is None or u.get('output_tokens') is None
        ):
            continue
        owner = owners.get(call['root'], call['thread'])
        totals[owner] = totals.get(owner, 0) + token_total(u)
    return totals


class Report:
    def __init__(self, data, day, period, by_turn=False, estimates=False, calendar=None):
        calls, threads, paths = data
        self.paths = defaultdict(list)
        for path, thread in paths.items():
            self.paths[thread].append(path)
        self.start, self.end = bounds(day, period)
        self.totals = Usage()
        self.groups = defaultdict(Usage)
        self.turns = defaultdict(dict)
        self.threads = threads
        self.titles = {}
        owners = {
            turn['id']: tid
            for tid, chat in threads.items()
            for turn in chat['turns']
            if turn['id'] == turn['root']
        }
        if estimates:
            calls = [
                dict(
                    id=row['id'],
                    thread=tid,
                    turn=row['id'],
                    root=None,
                    time=row['start'],
                    source_file=row.get('source_file'),
                    usage=dict(input_tokens=row['input'], output_tokens=row['output'], visible_estimate=True),
                )
                for tid, chat in threads.items()
                for row in chat.get('work_turns', [])
            ]
            calendar = None
        calendar = calendar or Calendar(calls)
        self.daily = calendar.daily
        self.series = calendar.series[period]
        self.first = calendar.first
        self.undated = calendar.undated
        today = date.today()
        self.current = {key: calendar.series[key].get(bounds(today, key)[0], 0) for key in ('日', '周', '月')}
        self.current['全部'] = calendar.total
        for call in calendar.between(self.start, self.end):
            root = call['root']
            owner = owners.get(root, call['thread'])
            turn = root if root in owners else call['turn']
            key = (owner, turn if by_turn else None)
            self.titles[key] = threads.get(owner, {}).get('title') or owner or '归属待确认'
            self.totals.add(call)
            self.groups[key].add(call)
            self.turns[key].setdefault(turn, None)

        # A running turn can have tool activity before the first usage record.
        for tid, chat in threads.items():
            for row in chat.get('work_turns', []) if estimates else chat['turns']:
                root = row.get('root')
                owner = owners.get(root, tid)
                turn = root if root in owners else row['id']
                key = (owner, turn if by_turn else None)
                activity = max((row.get(k) or 0 for k in ('start', 'progress', 'end')))
                in_range = activity and self.start <= date.fromtimestamp(activity) <= self.end
                live = not estimates and not row.get('end') and row.get('status') != '状态待确认'
                if live and in_range:
                    self.titles[key] = threads[owner].get('title') or owner
                    self.groups[key].latest = max(self.groups[key].latest, activity)
                    self.turns[key].setdefault(turn, None)
                if key not in self.groups or turn not in self.turns[key]:
                    continue
                if in_range:
                    self.groups[key].latest = max(self.groups[key].latest, activity)
                if tid == owner and row['id'] == turn:
                    self.turns[key][turn] = row
        self.peak = max((group.total for group in self.groups.values()), default=0)
        self.ranking = sorted(self.groups, key=lambda key: -self.groups[key].latest)
