"""Process-scope ETW events; immutable samples and resumable local-file ingestion."""

import ctypes
import json
import os
import sqlite3
import subprocess
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date

from codex_monitor.intervals import union
from codex_monitor.network.meter import TrafficMeter


def classify_traffic(at, tasks, now):
    """Return owners as a set: shared bytes are never allocated repeatedly."""
    return {
        (t['thread'], t['id'])
        for t in tasks
        if t.get('start') is not None
        and t['start'] <= at < (t.get('network_end') or t.get('task_end') or now)
    }


class Network:
    def __init__(self, root):
        self.root = root
        self.status = '网络采集需要授权'
        self.sent_rate = self.received_rate = None
        self.session = None
        self.active = False
        self.tasks = []
        self.meter = TrafficMeter(root / 'data' / 'traffic-today.json')
        self.captured = None
        self.process = None
        self.last = None
        self.auto_request = False
        self.denied = False
        # One writer, handed off to the ingest thread after initialization.
        # Tk uses a separate connection so a disk commit never stalls a frame.
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='traffic')
        self.pending = None
        path = root / 'data' / 'network.sqlite3'
        self.db = sqlite3.connect(path, timeout=10, check_same_thread=False)
        self.db.executescript("""
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS samples(session TEXT,seq INTEGER,start REAL,end REAL,sent INTEGER,received INTEGER,lost INTEGER,PRIMARY KEY(session,seq));
CREATE TABLE IF NOT EXISTS traffic(session TEXT,seq INTEGER,time REAL,pid INTEGER,sent INTEGER,received INTEGER,PRIMARY KEY(session,seq));
CREATE INDEX IF NOT EXISTS traffic_time ON traffic(time);
CREATE TABLE IF NOT EXISTS cursors(path TEXT PRIMARY KEY,offset INTEGER);
CREATE TABLE IF NOT EXISTS capture_sessions(id TEXT PRIMARY KEY,version INTEGER);
CREATE TABLE IF NOT EXISTS process_cursor(session TEXT PRIMARY KEY,seq INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS process_daily(
 day TEXT, pid INTEGER, started INTEGER, name TEXT, app TEXT COLLATE NOCASE,
 down INTEGER NOT NULL, up INTEGER NOT NULL, PRIMARY KEY(day,pid,started,name,app));
""")
        self.reader = sqlite3.connect(path, timeout=1)
        self.reader.execute('PRAGMA query_only=ON')
        self.backlog = sorted(
            (root / 'data').glob('network-*.jsonl'), key=lambda p: p.stat().st_mtime, reverse=True
        )
        self.db.commit()

    def authorize(self):
        self.auto_request = False
        self.start(True)

    def start(self, elevated=False):
        if not self.meter.worker.is_alive():
            self.meter.worker.start()
        if self.active:
            return
        self.denied = False
        exe = self.root / 'app' / 'collector' / 'CodexNetworkCollector.exe'
        if not exe.exists():
            self.status = '网络采集器不可用'
            return
        self.process = None
        self.session = uuid.uuid4().hex
        self.file = self.root / 'data' / ('network-' + self.session + '.jsonl')
        self.stopfile = self.root / 'temp' / ('network-' + self.session + '.stop')
        arguments = [str(self.file), str(self.stopfile), str(os.getpid()), self.session]
        try:
            if elevated:
                shell = ctypes.windll.shell32
                shell.ShellExecuteW.restype = ctypes.c_void_p
                result = shell.ShellExecuteW(
                    None, 'runas', str(exe), subprocess.list2cmdline(arguments), str(self.root), 0
                )
                if not result or result <= 32:
                    self.status = '网络授权已取消或启动失败'
                    return
            else:
                self.process = subprocess.Popen(
                    [str(exe), *arguments], cwd=self.root, creationflags=0x08000000
                )
        except OSError as exc:
            self.status = '网络采集启动失败 · ' + str(exc)[:60]
            return
        self.active = True
        self.status = '网络采集器启动中'
        self.started = time.time()
        self.last = None
        self.captured = None

    def record_process_batch(self, session, event):
        # The sequence and the counts are committed together with the file
        # cursor. Replaying an already indexed file never doubles its totals.
        seq = int(event['seq'])
        cursor = self.db.execute('SELECT seq FROM process_cursor WHERE session=?', (session,)).fetchone()
        if cursor and cursor[0] >= seq:
            return
        rows = []
        for r in event['rows']:
            day = date.fromisoformat(r['day']).isoformat()
            down, up = int(r['down']), int(r['up'])
            if min(down, up) < 0:
                continue
            rows.append((day, int(r['pid']), int(r['started']), r['name'], r['app'], down, up))
        self.db.executemany(
            """INSERT INTO process_daily VALUES(?,?,?,?,?,?,?)
          ON CONFLICT(day,pid,started,name,app) DO UPDATE SET
          down=down+excluded.down, up=up+excluded.up""",
            rows,
        )
        self.db.execute('INSERT OR REPLACE INTO process_cursor VALUES(?,?)', (session, seq))

    def process_usage(self, day, by_process=False, app=None):
        params = [day.isoformat()]
        if not by_process:
            sql = """SELECT app,count(*),0,sum(down),sum(up) FROM process_daily
                   WHERE day=? GROUP BY app ORDER BY sum(down+up) DESC,app"""
        else:
            sql = 'SELECT name,pid,started,down,up FROM process_daily WHERE day=?'
            if app is not None:
                sql += ' AND app=?'
                params.append(app)
            sql += ' ORDER BY down+up DESC,name,pid'
        return self.reader.execute(sql, params).fetchall()

    def ingest(self, path, live=False, budget=1024 * 1024):
        session = path.stem.removeprefix('network-')
        row = self.db.execute('SELECT offset FROM cursors WHERE path=?', (str(path),)).fetchone()
        offset = row[0] if row else 0
        size = path.stat().st_size
        # Do not force a SQLite write/commit for an unchanged capture file.
        if offset == size:
            return True
        if offset > size:
            offset = 0
        consumed = 0
        totals = self.captured
        with path.open('rb') as source:
            source.seek(offset)
            while consumed < budget:
                line = source.readline()
                if not line or not line.endswith(b'\n'):
                    break
                offset += len(line)
                consumed += len(line)
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                kind = event.get('type')
                if kind == 'started':
                    self.db.execute(
                        'INSERT OR REPLACE INTO capture_sessions VALUES(?,?)',
                        (session, event.get('version', 1)),
                    )
                elif kind == 'error' and live:
                    self.denied = bool(event.get('accessDenied'))
                    self.status = (
                        '网络采集需要授权'
                        if event.get('accessDenied')
                        else '网络采集中断 · ' + event.get('message', '')[:80]
                    )
                    self.active = False
                    self.sent_rate = self.received_rate = None
                elif kind == 'process':
                    self.record_process_batch(session, event)
                elif kind == 'traffic':
                    self.db.execute(
                        'INSERT OR IGNORE INTO traffic VALUES(?,?,?,?,?,?)',
                        (
                            session,
                            event['seq'],
                            event['time'],
                            event['pid'],
                            event['sent'],
                            event['received'],
                        ),
                    )
                elif kind == 'sample':
                    inserted = self.db.execute(
                        'INSERT OR IGNORE INTO samples VALUES(?,?,?,?,?,?,?)',
                        (
                            session,
                            event['seq'],
                            event['start'],
                            event['end'],
                            event['sent'],
                            event['received'],
                            event['lost'],
                        ),
                    ).rowcount
                    if inserted and live:
                        down, up = totals or (0, 0)
                        totals = (down + event['received'], up + event['sent'])
                    if live:
                        seconds = max(0.001, event['end'] - event['start'])
                        self.sent_rate = event['sent'] / seconds
                        self.received_rate = event['received'] / seconds
                        self.last = event['end']
                        self.status = '网络采集中' if not event['lost'] else '网络采集发生事件丢失'
                elif kind == 'stopped' and live:
                    self.active = False
                    self.status = '网络采集已停止'
                    self.sent_rate = self.received_rate = None
        self.db.execute('INSERT OR REPLACE INTO cursors VALUES(?,?)', (str(path), offset))
        self.db.commit()
        self.captured = totals
        return consumed < budget

    def schedule_poll(self):
        if self.pending is not None:
            if not self.pending.done():
                return
            self.pending.result()
            self.pending = None
        if self.denied and self.auto_request:
            self.authorize()
        if self.active or self.backlog:
            self.pending = self.executor.submit(self.poll)

    def poll(self):
        try:
            until = time.monotonic() + 0.015
            while self.backlog:
                path = self.backlog[0]
                if not path.exists() or self.ingest(path):
                    self.backlog.pop(0)
                else:
                    break
                if time.monotonic() >= until:
                    break
            if not self.active:
                return
            if self.file.exists():
                self.ingest(self.file, live=True)
            if not self.active:
                return
            if self.process and self.process.poll() is not None:
                self.active = False
                self.status = '网络采集器已退出 · 可重试授权'
                self.sent_rate = self.received_rate = None
            elif self.last and time.time() - self.last > 5:
                self.status = '网络采集中断'
                self.sent_rate = self.received_rate = None
            elif not self.last and time.time() - self.started > 20:
                self.stopfile.write_text('stop', encoding='utf-8')
                self.active = False
                self.status = '网络采集器未响应 · 可重试授权'
        except (OSError, sqlite3.Error, KeyError, ValueError) as exc:
            self.db.rollback()
            self.status = '网络采集读取失败 · ' + str(exc)[:60]
            self.sent_rate = self.received_rate = None

    def read_coverage(self, turn, tasks):
        # Background task detail readers use their own WAL snapshot.
        url = (self.root / 'data' / 'network.sqlite3').resolve().as_uri() + '?mode=ro'
        with closing(sqlite3.connect(url, uri=True, timeout=1)) as reader:
            reader.execute('BEGIN')
            return self.coverage_values(turn, reader, tasks)

    def coverage_values(self, turn, reader=None, tasks=None):
        db = self.db if reader is None else reader
        tasks = self.tasks if tasks is None else tasks
        now = time.time()
        start = turn.get('start')
        if start is None:
            return None
        end = (
            turn.get('network_end')
            or turn.get('task_end')
            or (now if turn.get('active_children') or not turn.get('end') else turn['end'])
        )
        rows = db.execute(
            'SELECT start,end,lost FROM samples JOIN capture_sessions ON samples.session=capture_sessions.id WHERE end>? AND start<? AND version>=2',
            (start, end),
        ).fetchall()
        if not rows:
            return None
        exclusive = [0, 0]
        shared = [0, 0]
        overlapping = [
            t
            for t in tasks
            if t.get('start') is not None
            and t['start'] <= end
            and (t.get('network_end') or t.get('task_end') or now) > start
        ]
        for at, sent, received in db.execute(
            'SELECT time,sent,received FROM traffic WHERE time>=? AND time<?', (start, end)
        ):
            owners = classify_traffic(at, overlapping, now)
            bucket = shared if len(owners) > 1 else exclusive
            bucket[0] += sent
            bucket[1] += received
        covered = union([(a, b) for a, b, _ in rows], (start, end))
        return dict(
            exclusive=exclusive,
            shared=shared,
            covered=covered,
            partial=covered < end - start - 0.1 or any(r[2] for r in rows),
            since=max(start, min(r[0] for r in rows)),
        )

    def close(self):
        self.meter.stop.set()
        self.executor.shutdown(wait=True)
        self.reader.close()
        if self.meter.worker.is_alive():
            self.meter.worker.join(timeout=1)
        if self.session and self.active:
            self.stopfile.write_text('stop', encoding='utf-8')
        if self.process:
            try:
                self.process.wait(timeout=4)
            except subprocess.TimeoutExpired:
                pass
        # An elevated collector has no Popen handle. Give it a chance to
        # flush the last process batch before the next launch reads history.
        if self.active and self.session and self.file.exists():
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                with self.file.open('rb') as f:
                    f.seek(max(0, self.file.stat().st_size - 512))
                    if b'"type":"stopped"' in f.read():
                        break
                time.sleep(0.05)
        if self.session and self.file.exists():
            try:
                self.ingest(self.file, live=False, budget=10 * 1024 * 1024)
            except (OSError, sqlite3.Error, ValueError):
                self.db.rollback()
        self.db.commit()
        self.db.close()
