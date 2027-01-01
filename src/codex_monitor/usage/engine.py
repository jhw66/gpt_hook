"""Coordinate log scans, catalog lookups and immutable report snapshots."""

import collections
import json
import sqlite3
import threading
import time
from contextlib import closing
from datetime import date

from codex_monitor.intervals import union
from codex_monitor.sources import Sources, directory_issue
from codex_monitor.usage.ingestion import LogIngestion, stamp
from codex_monitor.usage.reports import Calendar, Report, local_totals
from codex_monitor.usage.signals import reconcile
from codex_monitor.usage.work_sync import attach_work


class Engine(LogIngestion):
    def __init__(self, root):
        self.root = root
        self.sources = Sources.load(root)
        self.empty_reason = ""
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.snapshot = {}
        self.usage_data = ([], {}, {})
        self.source_files = {}
        self.calendar = None
        self.report_key = (date.today(), '全部', False, False)
        self.prepared = None
        self.limits = {}
        self.catalog = {}
        self.health = '正在导入历史'
        self.started = time.time()
        self.codex_home = None
        self.recent_runs = set()
        self.ui_until = 0
        self.worker = threading.Thread(target=self.run, daemon=True)

    def start(self):
        self.worker.start()

    def open_db(self):
        self.db = sqlite3.connect(self.sources.database(self.root))
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
PRAGMA journal_mode=WAL;
PRAGMA temp_store=MEMORY;
CREATE TABLE IF NOT EXISTS threads(id TEXT PRIMARY KEY,title TEXT,meta TEXT);
CREATE TABLE IF NOT EXISTS turns(thread TEXT,id TEXT,root TEXT,start REAL,end REAL,duration REAL,ttft REAL,status TEXT,model TEXT,effort TEXT,progress REAL,PRIMARY KEY(thread,id));
CREATE TABLE IF NOT EXISTS calls(id TEXT PRIMARY KEY,thread TEXT,turn TEXT,root TEXT,time REAL,usage TEXT,model TEXT,effort TEXT);
CREATE TABLE IF NOT EXISTS items(thread TEXT,turn TEXT,id TEXT,kind TEXT,start REAL,end REAL,tokens INTEGER,phase TEXT,name TEXT,PRIMARY KEY(thread,turn,id));
CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY,offset INTEGER,size INTEGER,mtime REAL);
CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS parser(thread TEXT PRIMARY KEY,state TEXT);
CREATE TABLE IF NOT EXISTS file_state(path TEXT PRIMARY KEY,state TEXT);
CREATE TABLE IF NOT EXISTS diagnostics(time REAL,message TEXT);
""")

    def run(self):
        self.open_db()
        base = self.sources.home
        self.codex_home = base
        initial = True
        while not self.stop.is_set():
            errors = []
            try:
                issue = directory_issue(base)
                files = list((base / 'sessions').rglob('*.jsonl')) + list(
                    (base / 'sessions').rglob('*.jsonl.zst')
                )
                files += list((base / 'archived_sessions').rglob('*.jsonl*'))
                if initial:
                    self.load_recent_limits(files)
                    self.load_recent_runs(base)
                    initial = False
                # Oldest first for inheritance baselines; incremental checks are cheap.
                for path in sorted(files, key=lambda p: str(p)):
                    if self.stop.is_set():
                        break
                    try:
                        self.ingest(path)
                    except Exception as exc:
                        self.db.rollback()
                        errors.append(path.name + ': ' + str(exc))
                try:
                    self.titles(base)
                except (sqlite3.Error, OSError) as exc:
                    errors.append("对话标题读取失败: " + str(exc))
                errors.extend(self.publish())
                self.empty_reason = issue or ('暂无会话日志' if not files else '')
                if errors:
                    self.empty_reason = issue or '日志读取失败，请检查数据源'
                self.health = issue or (
                    '日志读取失败 · ' + errors[0][:130]
                    if errors
                    else self.empty_reason or '日志采集中 · 阶段完成后更新'
                )
                for error in errors:
                    self.db.execute('INSERT INTO diagnostics VALUES(?,?)', (time.time(), error))
                self.db.commit()
            except Exception as exc:
                self.empty_reason = '采集异常，请检查数据源'
                self.health = '采集异常 · ' + str(exc)[:150]
            self.stop.wait(1)
        self.db.commit()
        self.db.close()

    def load_recent_runs(self, base):
        # The desktop index can retain abandoned inProgress entries for months.
        # Require matching recent rollout progress too, when publishing.
        path = base / 'thread_history_1.sqlite'
        if not path.exists():
            return
        try:
            with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=0.2)) as db:
                self.recent_runs = set(
                    db.execute(
                        "SELECT thread_id,turn_id FROM thread_turns WHERE status='inProgress' AND completed_at IS NULL"
                    )
                )
        except sqlite3.Error:
            # Older desktop versions may not have this optional index.
            self.recent_runs = set()

    def titles(self, base):
        index = {}
        index_path = base / 'session_index.jsonl'
        if index_path.exists():
            with index_path.open(encoding='utf-8') as entries:
                for line in entries:
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if row.get('id') and row.get('thread_name'):
                        index[row['id']] = row
        catalog = {}
        path = base / 'state_5.sqlite'
        if path.exists():
            with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=2)) as source:
                columns = {r[1] for r in source.execute('pragma table_info(threads)')}
                fields = ['id', 'name', 'title', 'created_at_ms', 'created_at', 'thread_source']
                query = 'SELECT ' + ','.join(f if f in columns else 'NULL' for f in fields) + ' FROM threads'
                for ident, name, title, ms, created, kind in source.execute(query):
                    catalog[ident] = {
                        'title': name or index.get(ident, {}).get('thread_name') or title or '新对话',
                        'created': ms / 1000 if ms else created or 0,
                        'source': kind,
                    }
        for ident, row in index.items():
            catalog.setdefault(ident, {'title': row['thread_name'], 'created': 0, 'source': None})
        # Work chats have a separate desktop catalog and may have no rollout.
        self.catalog = catalog
        desktop = base / 'sqlite' / 'codex.db'
        if not desktop.exists():
            return
        with closing(sqlite3.connect(desktop.as_uri() + '?mode=ro', uri=True, timeout=2)) as source:
            tables = {r[0] for r in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if 'local_thread_catalog' not in tables:
                return
            columns = {r[1] for r in source.execute('PRAGMA table_info(local_thread_catalog)')}
            if not {'thread_id', 'display_title', 'source_kind'} <= columns:
                return
            fields = [
                'source_kind',
                'thread_id',
                'display_title',
                'source_created_at',
                'source_updated_at',
                'source_recency_at',
            ]
            selection = ','.join(f if f in columns else 'NULL' for f in fields)
            query = (
                "SELECT " + selection + " FROM local_thread_catalog WHERE source_kind IN ('chatgpt','vscode')"
            )
            if 'missing_candidate' in columns:
                query += " AND COALESCE(missing_candidate,0)=0"
            observed = {}
            if 'active_chat_turns' in tables:
                active_columns = {r[1] for r in source.execute('PRAGMA table_info(active_chat_turns)')}
                if {'thread_id', 'observed_at_ms'} <= active_columns:
                    observed = dict(
                        source.execute(
                            'SELECT thread_id,MAX(observed_at_ms)/1000.0 FROM active_chat_turns GROUP BY thread_id'
                        )
                    )
            for kind, ident, title, created, updated, recent in source.execute(query):
                if not ident:
                    continue
                dates = [stamp(v) or 0 for v in (created, updated, recent, observed.get(ident))]
                old = catalog.get(ident, {})
                catalog[ident] = {
                    'title': title or old.get('title') or '新聊天',
                    'created': dates[0],
                    'activity': max(dates),
                    'source': 'chatgpt' if kind == 'chatgpt' else old.get('source'),
                    'desktop': True,
                    'observed': bool(observed.get(ident)),
                }

    def yield_to_drawer(self):
        # Let short gestures finish. On sustained input, publish in batches
        # rather than blocking updates or resuming a full scan in one burst.
        while not self.stop.is_set():
            now = time.monotonic()
            if now >= self.ui_until:
                return
            if now >= self.batch_after:
                time.sleep(0.002)
                return
            self.stop.wait(min(self.ui_until, self.batch_after) - now)

    def retire_snapshot(self, previous):
        # Releasing the last reference to a whole history recursively destroys
        # its calls, items and turns under the GIL. Keep the expensive objects
        # alive until after the swap, then release them in bounded batches.
        data = previous[0]
        calls, threads = data[:2]
        held = list(calls)
        held.extend(t for thread in threads.values() for t in thread['turns'])
        previous.clear()
        del data, calls, threads
        while held:
            del held[-128:]
            if time.monotonic() < self.ui_until:
                time.sleep(0.001)

    def publish(self):
        self.batch_after = time.monotonic() + 0.85
        self.yield_to_drawer()
        threads = {}
        states = dict(self.db.execute('SELECT thread,state FROM parser'))
        for row in self.db.execute('SELECT * FROM threads'):
            runtime = json.loads(states.get(row['id'], '{}')).get('_runtime', {})
            threads[row['id']] = {
                **dict(row),
                'meta': json.loads(row['meta']),
                'turns': [],
                'last': 0,
                'runtime': runtime,
            }
        for ident, info in self.catalog.items():
            thread = threads.setdefault(
                ident, {'id': ident, 'meta': {}, 'turns': [], 'runtime': {}, 'last': 0}
            )
            thread['title'] = info['title']
            thread['desktop'] = info.get('desktop', False)
            thread['created'] = info.get('created')
            thread['last'] = info.get('activity', info['created'])
            if info['source'] == 'chatgpt':
                thread['catalog_status'] = '桌面有活动标记' if info.get('observed') else '仅聊天目录'
            if info['source']:
                thread['meta']['thread_source'] = info['source']
        calls = []
        for i, row in enumerate(self.db.execute('SELECT * FROM calls ORDER BY time')):
            if i % 256 == 0:
                self.yield_to_drawer()
            call = dict(row)
            call['usage'] = json.loads(call['usage'])
            calls.append(call)
        by_turn = collections.defaultdict(list)
        by_root = collections.defaultdict(list)
        for i, call in enumerate(calls):
            if i % 512 == 0:
                self.yield_to_drawer()
            by_turn[(call['thread'], call['turn'])].append(call)
            if call['root']:
                by_root[call['root']].append(call)
        items = collections.defaultdict(list)
        for i, row in enumerate(self.db.execute('SELECT * FROM items')):
            if i % 256 == 0:
                self.yield_to_drawer()
            items[(row['thread'], row['turn'])].append(dict(row))
        all_turns = [dict(r) for r in self.db.execute('SELECT * FROM turns ORDER BY start DESC')]
        now = time.time()
        descendants_by_root = collections.defaultdict(list)
        for t in all_turns:
            descendants_by_root[t['root']].append(t)
            if t['end'] is None and (t['progress'] or 0) < self.started:
                confirmed = (t['thread'], t['id']) in self.recent_runs and (
                    t['progress'] or 0
                ) >= self.started - 300
                if not confirmed:
                    t['status'] = '状态待确认'
        if self.codex_home:
            reconcile(self.codex_home, threads, all_turns, now)
        # Round and agent lists consume turn snapshots directly.
        for t in all_turns:
            if t['end'] is None and t['status'] != '状态待确认':
                run = threads.get(t['thread'], {}).get('runtime', {})
                if run.get('turn') == t['id']:
                    t['status'] = run.get('status') or t['status']
        for i, turn in enumerate(all_turns):
            if i % 48 == 0:
                self.yield_to_drawer()
            tid = turn['thread']
            if tid not in threads:
                continue
            own = by_turn[(tid, turn['id'])]
            root_calls = (
                list({c['id']: c for c in by_root[turn['id']] + own}.values())
                if turn['root'] == turn['id']
                else own
            )
            turn['calls'] = root_calls or own
            turn['items'] = items[(tid, turn['id'])]
            for label, field in (
                ('input', 'input_tokens'),
                ('output', 'output_tokens'),
                ('cached', 'cached_input_tokens'),
                ('reasoning', 'reasoning_output_tokens'),
            ):
                turn[label] = (
                    sum(c['usage'][field] for c in turn['calls'])
                    if turn['calls'] and all(c['usage'].get(field) is not None for c in turn['calls'])
                    else None
                )
            descendants = descendants_by_root.get(turn['id'], [])
            turn['active_children'] = sum(
                t['thread'] != tid and t['end'] is None and t['status'] != '状态待确认' for t in descendants
            )
            turn['uncertain_children'] = sum(
                t['thread'] != tid and t['end'] is None and t['status'] == '状态待确认' for t in descendants
            )
            finish = max(
                [
                    t['end'] or (t['progress'] if t['status'] == '状态待确认' else now) or now
                    for t in descendants
                ]
                + [turn['end'] or (turn['progress'] if turn['status'] == '状态待确认' else now) or now]
            )
            turn['task_end'] = None if any(t['end'] is None for t in descendants or [turn]) else finish
            turn['network_end'] = finish
            turn['elapsed'] = max(0, finish - (turn['start'] or finish))
            if (
                not turn['active_children']
                and not turn['uncertain_children']
                and len(descendants) <= 1
                and turn['duration'] is not None
            ):
                turn['elapsed'] = turn['duration'] / 1000
            body = [
                i
                for i in turn['items']
                if i['kind'] == 'AgentMessage' and i['phase'] in ('final_answer', 'partial_answer')
            ]
            body_time = union([(i['start'], i['end']) for i in body])
            complete = body and all(
                i['tokens'] is not None and i['start'] is not None and i['end'] > i['start'] for i in body
            )
            turn['body_speed'] = (
                sum(i['tokens'] for i in body) / body_time if complete and body_time else None
            )
            all_items = [i for t in descendants or [turn] for i in items[(t['thread'], t['id'])]]
            tools = [
                i
                for i in all_items
                if i['kind']
                in (
                    'CommandExecution',
                    'McpToolCall',
                    'Extension',
                    'WebSearch',
                    'FileChange',
                    'CollabAgentToolCall',
                )
            ]
            turn['all_items'] = sorted(all_items, key=lambda i: i['start'] or i['end'] or 0)
            turn['agent_turns'] = [
                {
                    k: t.get(k)
                    for k in ('thread', 'id', 'start', 'end', 'status', 'model', 'effort', 'progress')
                }
                for t in descendants or [turn]
            ]
            turn['tools'] = tools
            turn['tool_time'] = union(
                [(i['start'], i['end']) for i in tools], (turn['start'] or finish, finish)
            )
            known = [(i['start'], i['end']) for i in all_items if i['kind'] != 'UserMessage']
            turn['unknown'] = max(0, turn['elapsed'] - union(known, (turn['start'] or finish, finish)))
            turn['quality'] = (
                '兼容区间记录 · 完整程度待确认'
                if any(c['id'].startswith('legacy:') for c in turn['calls'])
                else ('已记录响应用量' if turn['calls'] else '未提供')
            )
            turn['stage_quality'] = (
                '阶段记录不完整'
                if any(i['start'] is None or i['end'] is None for i in all_items) or not all_items
                else '已记录阶段区间 · 服务端阶段未提供'
            )
            turn['throughput'] = (
                turn['output'] / turn['elapsed']
                if turn['output'] is not None
                and turn['elapsed'] > 0
                and turn['status'] != '状态待确认'
                and not turn['uncertain_children']
                and turn['start'] is not None
                and all(
                    c['time'] >= turn['start'] - 0.001 and c['time'] <= finish + 0.001 for c in turn['calls']
                )
                else None
            )
            threads[tid]['turns'].append(turn)
            threads[tid]['last'] = max(threads[tid]['last'], turn['progress'] or 0)
        owners = {
            t['id']: thread for thread in threads.values() for t in thread['turns'] if t['id'] == t['root']
        }
        for thread in threads.values():
            for turn in thread['turns']:
                owner = owners.get(turn['root'])
                if owner:
                    owner['last'] = max(owner['last'], turn['progress'] or 0)
        failures = attach_work(self.root, threads)
        calendar = self.calendar if self.calendar and self.calendar.calls == calls else Calendar(calls)
        # Build the requested report on the log worker, outside the lock.
        # Publish it with the same data snapshot so the UI never mixes epochs.
        data = (calls, threads, dict(self.source_files))
        key = self.report_key
        today = date.today()
        self.yield_to_drawer()
        totals = local_totals(data)
        self.yield_to_drawer()
        report = Report(data, *key, calendar)
        previous = [self.usage_data, self.prepared, self.calendar]
        with self.lock:
            self.calendar = calendar
            self.snapshot = threads
            self.usage_data = data
            self.prepared = (today, key, totals, report)
        self.retire_snapshot(previous)
        return ["Work 同步文件无法读取 " + name for name in failures]

    def get(self):
        with self.lock:
            return self.snapshot
