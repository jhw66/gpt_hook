"""Persistent per-adapter byte counters."""

import json
import threading
import time
from collections import deque
from datetime import date

import psutil


class TrafficMeter:
    """Sample adapter deltas, ignoring hot-plug baselines and counter resets."""

    def __init__(self, path=None):
        self.stop = threading.Event()
        self.started = time.time()
        self.previous = None
        self.day = date.today()
        self.totals = {}
        self.daily = {}
        self.archive = {}
        self.days = {}
        self.path = path
        self.saved = True
        if path:
            try:
                record = json.loads(path.read_text(encoding='utf8'))
                tables = dict(record.get('archive', {}))
                tables[record['day']] = record['bytes']
                for stamp, table in tables.items():
                    try:
                        day = date.fromisoformat(stamp)
                    except (ValueError, TypeError):
                        continue
                    if not isinstance(table, dict):
                        continue
                    row = {
                        k or None: tuple(pair)
                        for k, pair in table.items()
                        if isinstance(pair, list)
                        and len(pair) == 2
                        and all(type(n) is int and n >= 0 for n in pair)
                    }
                    if day == self.day:
                        self.daily = row
                    elif None in row:
                        self.archive[day] = row
                self.days = {**self.archive, self.day: self.daily.copy()}
            except (OSError, ValueError, KeyError, AttributeError, TypeError):
                pass
        self.history = {}
        self.view = {}
        self.worker = threading.Thread(target=self.run, daemon=True, name='adapter-meter')

    def save(self):
        if not self.path:
            return

        def encode(table):
            return {k or '': pair for k, pair in table.items()}

        record = {
            'day': self.day.isoformat(),
            'bytes': encode(self.daily),
            'archive': {d.isoformat(): encode(row) for d, row in self.archive.items()},
        }
        try:
            tmp = self.path.with_suffix('.tmp')
            tmp.write_text(json.dumps(record), encoding='utf8')
            tmp.replace(self.path)
            self.saved = True
        except OSError:
            self.saved = False

    def run(self):
        next_save = time.monotonic() + 20
        while not self.stop.is_set():
            try:
                counters = psutil.net_io_counters(pernic=True, nowrap=False)
                self.sample(
                    {k: (v.bytes_recv, v.bytes_sent) for k, v in counters.items()},
                    time.monotonic(),
                    date.today(),
                )
            except (OSError, RuntimeError):
                self.view = {}
                self.previous = None
            if time.monotonic() >= next_save:
                self.save()
                next_save = time.monotonic() + 20
            self.stop.wait(1)
        self.save()

    def sample(self, counters, now, day):
        prev, then = self.previous or ({}, now)
        self.previous = counters, now
        if self.day != day:
            if None in self.daily:
                self.archive[self.day] = self.daily
            self.daily = self.archive.pop(day, {})
            self.day = day
        deltas = {
            k: tuple(max(0, v - old) for v, old in zip(pair, prev.get(k, pair)))
            for k, pair in counters.items()
        }
        if deltas:
            deltas[None] = tuple(map(sum, zip(*deltas.values())))
        view = {}
        for key, pair in deltas.items():
            for table in (self.totals, self.daily):
                table[key] = tuple(a + b for a, b in zip(table.get(key, (0, 0)), pair))
            rate = (
                tuple(v / (now - then) for v in pair) if now > then and (key is None or key in prev) else None
            )
            if key not in prev and key is not None:
                self.history.pop(key, None)
            history = self.history.setdefault(key, deque(maxlen=60))
            if rate:
                history.append(rate)
            view[key] = (rate, self.totals[key], self.daily[key], tuple(history))
        self.view = view
        self.days = {**self.archive, self.day: self.daily.copy()}
