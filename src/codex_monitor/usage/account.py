"""Read-only Codex statistics. Only numeric summaries and attribution are cached."""

import hashlib
import json
import os
import queue
import sqlite3
import subprocess
import threading
import time
import urllib.request as web
from collections import defaultdict
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError

from codex_monitor import __version__
from codex_monitor.http_policy import NoRedirect
from codex_monitor.sources import Sources, directory_issue

PERIOD = {'limits': 60, 'usage': 600, 'rank': 1200, 'week': 1800, 'month': 1800}
LABEL = {
    'limits': '套餐额度',
    'usage': '账户 Token',
    'rank': '聊天额度消耗',
    'week': '分类 · 7 天',
    'month': '分类 · 30 天',
}
FIVE = 'five_hour_limit_percent'
WEEK = 'weekly_limit_percent'


def pick(obj, fields):
    return {k: obj.get(k) for k in fields.split()}


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


@contextmanager
def server(stop, sources):
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT='1', CODEX_HOME=str(sources.home))
    with subprocess.Popen(
        [sources.cli(), 'app-server', '--stdio'],
        stdin=-1,
        stdout=-1,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW,
        env=env,
    ) as p:
        inbox = queue.SimpleQueue()

        def pump():
            for line in p.stdout:
                try:
                    inbox.put(json.loads(line))
                except ValueError:
                    continue
            inbox.put(None)

        threading.Thread(target=pump, daemon=True).start()

        def send(obj):
            p.stdin.write(json.dumps(obj).encode() + b'\n')
            p.stdin.flush()

        def rpc(i, name, params=None):
            send(dict(id=i, method=name, params=params or {}))
            until = time.monotonic() + 18
            while not stop.is_set() and time.monotonic() < until:
                try:
                    msg = inbox.get(timeout=0.2)
                except queue.Empty:
                    continue
                if msg is None:
                    raise OSError()
                if msg.get('id') == i and 'method' not in msg:
                    if 'error' in msg:
                        raise ValueError()
                    return msg['result']
            raise TimeoutError()

        try:
            rpc(
                1,
                'initialize',
                dict(
                    clientInfo=dict(name='usage_monitor', version=__version__),
                    capabilities=dict(experimentalApi=True),
                ),
            )
            send({'method': 'initialized'})
            yield rpc
        finally:
            p.stdin.close()
            try:
                p.wait(timeout=1)
            except subprocess.TimeoutExpired:
                p.terminate()


def limit_data(res):
    groups = dict(res.get('rateLimitsByLimitId') or {})
    default = res.get('rateLimits') or {}
    if default:
        groups.setdefault(default.get('limitId') or 'codex', default)
    data = {}
    for key, group in groups.items():
        windows = {}
        for name in ('primary', 'secondary'):
            w = group.get(name) or {}
            minutes, used, reset = (w.get(k) for k in ('windowDurationMins', 'usedPercent', 'resetsAt'))
            if (
                isinstance(minutes, int)
                and minutes > 0
                and isinstance(used, (float, int))
                and 0 <= used <= 100
            ):
                windows[str(minutes)] = [
                    used,
                    reset if isinstance(reset, (float, int)) and 0 < reset < 32503680000 else None,
                ]
        data[key] = dict(
            plan=group.get('planType'),
            windows=windows,
            credits=pick(group.get('credits') or {}, 'hasCredits unlimited balance'),
        )
    if not data:
        raise ValueError()
    return data


def usage_data(res):
    daily = {}
    for row in res.get('dailyUsageBuckets') or []:
        if isinstance(row.get('tokens'), int) and row['tokens'] >= 0:
            daily[datetime.fromisoformat(row['startDate']).date().isoformat()] = row['tokens']
    summary = pick(
        res.get('summary') or {},
        'lifetimeTokens peakDailyTokens longestRunningTurnSec currentStreakDays longestStreakDays',
    )
    if not daily and summary['lifetimeTokens'] is None:
        raise ValueError()
    return dict(summary=summary, daily=daily)


def request(account, days=None, batch=None, *, home):
    # Use the same signed-in CLI account. Never log, persist or forward credentials.
    tokens = json.loads((home / 'auth.json').read_text(encoding='utf-8-sig')).get('tokens') or {}
    if not tokens.get('access_token') or account != tokens.get('account_id'):
        raise PermissionError()
    url = 'https://chatgpt.com/backend-api/wham/usage/'
    headers = {
        'Authorization': 'Bearer ' + tokens['access_token'],
        'ChatGPT-Account-Id': account,
        'Content-Type': 'application/json',
    }
    data = None
    if days in (7, 30):
        end = datetime.now(timezone.utc).date()
        start = end - timedelta(days=days - 1)
        url += f'daily-token-usage-breakdown?start_date={start}&end_date={end}&group_by=day'
    elif batch:
        url += 'thread_usage/query_v2'
        data = json.dumps({'threads': batch}).encode()
    else:
        raise ValueError()
    with web.build_opener(NoRedirect).open(web.Request(url, data, headers), timeout=12) as response:
        result = json.loads(response.read(8_000_000))
    if not days:
        return result
    if result.get('units') != 'percent' or not result.get('data'):
        raise ValueError()
    rows = []
    for item in result['data']:
        values = item['product_surface_usage_values']
        rows.append(
            dict(
                day=item['date'],
                values={k: v for k, v in values.items() if isinstance(v, (int, float))},
                activity=[
                    pick(a, 'surface model thread_source turn_trigger value')
                    for a in item.get('attribution') or []
                    if isinstance(a.get('value'), (int, float))
                ],
            )
        )
    return dict(start=str(start), end=str(end), units='percent', rows=sorted(rows, key=lambda r: r['day']))


def build_groups(entries, edges):
    graph = defaultdict(set)
    for parent, child in edges:
        graph[parent].add(child)
    groups = []
    for root, created in entries:
        pending, seen = [root], set()
        while pending:
            node = pending.pop()
            if node in seen:
                continue
            seen.add(node)
            pending.extend(graph[node] - seen)
        ts = datetime.fromtimestamp(created, timezone.utc).isoformat(timespec='milliseconds')
        groups.append(
            dict(
                thread_id=root,
                created_at=ts.replace('+00:00', 'Z'),
                descendant_thread_ids=sorted(seen - {root}),
            )
        )
    return groups


def rankings(account, stop, home):
    with closing(sqlite3.connect((home / 'sqlite/codex.db').as_uri() + '?mode=ro', uri=True)) as db:
        entries = db.execute("""SELECT DISTINCT thread_id,source_created_at FROM local_thread_catalog
            WHERE COALESCE(missing_candidate,0)=0 AND source_kind in ('chatgpt','vscode')
            AND source_created_at IS NOT NULL ORDER BY source_updated_at DESC""").fetchall()
    with closing(sqlite3.connect((home / 'state_5.sqlite').as_uri() + '?mode=ro', uri=True)) as db:
        edges = db.execute('SELECT parent_thread_id,child_thread_id FROM thread_spawn_edges').fetchall()
    groups = build_groups(entries, edges)
    rows = {}
    fields = f'{FIVE} {WEEK} balance_usage_credits'
    for pos in range(0, len(groups), 100):
        if stop.is_set():
            raise InterruptedError()
        batch = groups[pos : pos + 100]
        sizes = {g['thread_id']: len(g['descendant_thread_ids']) for g in batch}
        res = request(account, batch=batch, home=home)
        for item in res['threads']:
            tid = item['thread_id']
            if tid not in sizes:
                continue
            rows[tid] = dict(
                pick(item, fields + ' data_status usage_source'),
                children=sizes[tid],
                as_of=res.get('data_as_of'),
                groups=[
                    pick(g, fields + ' model reasoning_effort speed product_experience')
                    for g in item.get('groups') or []
                ],
            )
    if groups and not rows:
        raise ValueError()
    return rows


def problem(exc):
    if isinstance(exc, HTTPError):
        return {401: '请重新登录', 403: '权限受限', 429: '请求受限'}.get(exc.code, 'HTTP ' + str(exc.code))
    if isinstance(exc, PermissionError):
        return '无访问权限' if exc.errno else '未登录或账户不匹配'
    if isinstance(exc, FileNotFoundError):
        return '未找到 Codex 或登录文件'
    if isinstance(exc, TimeoutError):
        return '查询超时'
    if isinstance(exc, sqlite3.Error):
        return '数据库不可用'
    if isinstance(exc, OSError):
        return '连接失败'
    return '数据格式异常'


class Account:
    def __init__(self, root):
        self.sources = Sources.load(root)
        self.path = root / 'data/account.sqlite3'
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.worker = threading.Thread(target=self.run, daemon=True, name='account')
        self.view = ({}, {}, {})
        self.busy = False
        self.active = True
        self.key = None
        self.due = {}
        self.blocked = {}
        self.values, self.times, self.errors = {}, {}, {}

    def publish(self):
        self.view = (self.values.copy(), self.times.copy(), self.errors.copy())

    def select(self, db, key):
        if key == self.key:
            return
        self.key = key
        self.values, self.times, self.errors, self.due, self.blocked = {}, {}, {}, {}, {}
        self.publish()
        for name, at, body in db.execute('SELECT name,at,body FROM snapshots WHERE owner=?', (key,)):
            try:
                value = json.loads(body)
            except ValueError:
                continue
            if name not in PERIOD or not isinstance(value, dict):
                continue
            self.values[name], self.times[name] = value, at
            if name not in ('usage', 'limits'):
                self.due[name] = min(at, time.time()) + PERIOD[name]
        self.publish()

    def save(self, db, name, value):
        at = time.time()
        with db:
            db.execute('REPLACE INTO snapshots VALUES(?,?,?,?)', (self.key, name, at, json.dumps(value)))
            if name == 'limits':
                db.execute('INSERT INTO history VALUES(?,?,?)', (self.key, at, json.dumps(value)))
                db.execute('DELETE FROM history WHERE at<?', (at - 90 * 86400,))
        self.values[name], self.times[name] = value, at
        self.errors.pop(name, None)
        self.due[name] = at + (300 if name == 'limits' and not self.active else PERIOD[name])
        self.publish()

    def fail(self, name, exc):
        self.errors[name] = problem(exc)
        delay = 180
        if isinstance(exc, HTTPError):
            if exc.code in (401, 403):
                delay = 3600
            if exc.code == 429:
                retry = str(exc.headers.get('Retry-After', ''))
                delay = max(900, int(retry)) if retry.isdecimal() else 1800
            self.blocked[name] = time.time() + delay
        self.due[name] = time.time() + delay
        self.publish()

    def sync(self, db, manual):
        now = time.time()

        def ready(name):
            return (
                not self.stop.is_set()
                and self.blocked.get(name, 0) <= now
                and (manual or self.due.get(name, 0) <= now)
            )

        home = self.sources.home
        # Select offline data only when the active local identity is known.
        try:
            login = json.loads((home / 'auth.json').read_text(encoding='utf-8-sig')).get('tokens') or {}
            local = login.get('account_id')
            del login
        except PermissionError:
            raise
        except (OSError, ValueError, AttributeError):
            local = None
        if local:
            self.select(db, digest(local))
        elif self.key:
            self.select(db, None)
        issue = directory_issue(home)
        if issue:
            self.errors['limits'] = issue
            self.due['limits'] = now + 180
            self.publish()
            return
        with server(self.stop, self.sources) as rpc:
            try:
                result = rpc(2, 'account/rateLimits/read')
            except ValueError:
                if not local:
                    raise PermissionError() from None
                raise
            account = result.get('accountId')
            if not account or (local and local != account):
                raise PermissionError()
            self.select(db, digest(account))
            self.save(db, 'limits', limit_data(result))
            if ready('usage'):
                try:
                    self.save(db, 'usage', usage_data(rpc(3, 'account/usage/read')))
                except Exception as exc:
                    self.fail('usage', exc)
        for name in ('week', 'month', 'rank'):
            if ready(name):
                try:
                    value = (
                        rankings(account, self.stop, home)
                        if name == 'rank'
                        else request(account, days=7 if name == 'week' else 30, home=home)
                    )
                    self.save(db, name, value)
                except Exception as exc:
                    self.fail(name, exc)

    def run(self):
        while not self.stop.is_set():
            self.busy = True
            manual = self.wake.is_set()
            self.wake.clear()
            try:
                with closing(sqlite3.connect(self.path, timeout=3)) as db:
                    db.executescript("""
                    CREATE TABLE IF NOT EXISTS snapshots(owner TEXT,name TEXT,at REAL,body TEXT,PRIMARY KEY(owner,name));
                    CREATE TABLE IF NOT EXISTS history(owner TEXT,at REAL,body TEXT,PRIMARY KEY(owner,at));
                    """)
                    if not self.sources.online:
                        self.errors['limits'] = '账户同步已关闭'
                        self.publish()
                        return
                    self.sync(db, manual)
            except Exception as exc:
                if isinstance(exc, PermissionError):
                    self.values, self.times, self.errors, self.key = {}, {}, {}, None
                self.fail('limits', exc)
            finally:
                self.busy = False
            self.wake.wait(max(10, min(300, self.due.get('limits', 0) - time.time())))

    def close(self):
        self.stop.set()
        self.wake.set()
        self.worker.join(timeout=3)
