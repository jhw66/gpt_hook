"""Incremental rollout parsing and idempotent event storage."""

import hashlib
import io
import json
import time
from datetime import datetime

import zstandard

from codex_monitor.usage.state import (
    TERMINAL,
    RuntimeState,
    failure_status,
    question_replies,
)


def stamp(value):
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()
    except (AttributeError, ValueError):
        return None


class LogIngestion:
    def update_limits(self, payload, at):
        limits = payload.get('rate_limits')
        if not isinstance(limits, dict) or limits.get('limit_id') not in ('codex', None) or not at:
            return
        for name in ('primary', 'secondary'):
            window = limits.get(name)
            if not isinstance(window, dict):
                continue
            minutes = window.get('window_minutes')
            used = window.get('used_percent')
            reset = window.get('resets_at')
            if (
                minutes not in (300, 10080)
                or not isinstance(used, (float, int))
                or not 0 <= used <= 100
                or not isinstance(reset, (float, int))
                or not at < reset < 32503680000
            ):
                continue
            with self.lock:
                if at > self.limits.get(minutes, (0,))[0]:
                    self.limits[minutes] = (at, used, reset)

    def load_recent_limits(self, files):
        # Existing log cursors point to EOF. Bootstrap from recent tails only.
        recent = []
        for path in files:
            if path.suffix == '.jsonl':
                try:
                    recent.append((path.stat().st_mtime, path))
                except OSError:
                    continue
        for _, path in sorted(recent, reverse=True)[:20]:
            try:
                with path.open('rb') as stream:
                    stream.seek(max(0, stream.seek(0, 2) - 1024 * 1024))
                    for line in stream:
                        if b'"rate_limits"' not in line:
                            continue
                        try:
                            record = json.loads(line)
                        except ValueError:
                            continue
                        payload = record.get('payload')
                        if (
                            record.get('type') == 'event_msg'
                            and isinstance(payload, dict)
                            and payload.get('type') == 'token_count'
                        ):
                            self.update_limits(payload, stamp(record.get('timestamp')))
            except OSError:
                continue

    def ingest(self, path):
        stat = path.stat()
        cp = self.db.execute('SELECT * FROM files WHERE path=?', (str(path),)).fetchone()
        if (
            cp
            and cp['size'] == stat.st_size
            and cp['mtime'] == stat.st_mtime
            and self.db.execute('SELECT 1 FROM file_state WHERE path=?', (str(path),)).fetchone()
        ):
            if path not in self.source_files:
                opener = zstandard.open if path.suffix == '.zst' else open
                with opener(path, 'rt', encoding='utf-8') as stream:
                    self.source_files[path] = json.loads(stream.readline())['payload']['id']
            return
        compressed = path.suffix == '.zst'
        if compressed:
            raw = path.open('rb')
            stream = zstandard.ZstdDecompressor().stream_reader(raw)
        else:
            raw = path.open('rb')
            stream = raw
        try:
            first = stream.readline() if not compressed else None
            if compressed:
                stream = io.BufferedReader(stream)
                first = stream.readline()
            meta = json.loads(first).get('payload', {})
            thread = meta['id']
            self.source_files[path] = thread
            clean = {
                k: meta.get(k)
                for k in (
                    'id',
                    'session_id',
                    'parent_thread_id',
                    'forked_from_id',
                    'attached_thread',
                    'source',
                    'thread_source',
                    'subagent_history_start_ordinal',
                    'agent_nickname',
                    'agent_role',
                    'agent_path',
                    'history_base',
                    'forked_from_ordinal_exclusive',
                )
            }
            self.db.execute(
                'INSERT INTO threads VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET meta=excluded.meta',
                (thread, thread[:8], json.dumps(clean)),
            )
            state_row = self.db.execute('SELECT state FROM file_state WHERE path=?', (str(path),)).fetchone()
            state = json.loads(state_row[0]) if state_row else {}
            offset = len(first)
            if not compressed and cp and state_row and cp['offset'] <= stat.st_size:
                stream.seek(cp['offset'])
                offset = cp['offset']
            else:
                state = {}
            for line in stream:
                if not line.endswith(b'\n'):
                    break
                offset += len(line)
                try:
                    record = json.loads(line)
                except ValueError:
                    self.db.execute(
                        'INSERT INTO diagnostics VALUES(?,?)', (time.time(), path.name + ' invalid JSON')
                    )
                    continue
                key = hashlib.sha256((thread + '|').encode() + line).hexdigest()
                # Parser context must be replayed even when data is already deduplicated.
                self.event(thread, record, state, meta, key)
            self.db.execute('INSERT OR REPLACE INTO file_state VALUES(?,?)', (str(path), json.dumps(state)))
            prior = self.db.execute('SELECT state FROM parser WHERE thread=?', (thread,)).fetchone()
            prior_state = json.loads(prior[0]) if prior else {}
            if state.get('_last', 0) >= prior_state.get('_last', 0):
                self.db.execute('INSERT OR REPLACE INTO parser VALUES(?,?)', (thread, json.dumps(state)))
            self.db.execute(
                'INSERT OR REPLACE INTO files VALUES(?,?,?,?)',
                (str(path), offset, stat.st_size, stat.st_mtime),
            )
            self.db.commit()
        finally:
            stream.close()
            raw.close()

    def event(self, thread, r, s, meta, key):
        p = r.get('payload', {})
        if not isinstance(p, dict):
            return
        kind = r.get('type')
        event = p.get('type')
        at = stamp(r.get('timestamp')) or time.time()
        boundary = meta.get('subagent_history_start_ordinal')
        if boundary is None:
            boundary = meta.get('forked_from_ordinal_exclusive')
        inherited = boundary is not None and r.get('ordinal', boundary) < boundary
        if kind == 'turn_context':
            s.update(
                turn=p.get('turn_id', s.get('turn')),
                root=p.get('root_turn_id') or p.get('turn_id'),
                model=p.get('model'),
                effort=p.get('effort'),
            )
            if not inherited:
                self.db.execute(
                    'UPDATE turns SET model=?,effort=? WHERE thread=? AND id=?',
                    (s.get('model'), s.get('effort'), thread, s.get('turn')),
                )
        if kind == 'event_msg' and event == 'task_started':
            s.update(turn=p.get('turn_id'), root=p.get('root_turn_id') or p.get('turn_id'))
        if kind == 'event_msg' and event == 'thread_settings_applied':
            settings = p.get('thread_settings', {})
            if p.get('thread_id', thread) == thread:
                s.update(
                    model=settings.get('model', s.get('model')),
                    effort=settings.get('reasoning_effort', s.get('effort')),
                )
        fresh = self.db.execute('INSERT OR IGNORE INTO events VALUES(?)', (key,)).rowcount
        if inherited:
            if kind == 'event_msg' and event == 'token_count':
                total = (p.get('info') or {}).get('total_token_usage')
                if total:
                    s['total'] = total
            return
        if kind == 'event_msg' and event == 'token_count':
            self.update_limits(p, stamp(r.get('timestamp')))
        s['_last'] = max(s.get('_last', 0), at)
        turn = p.get('turn_id') or s.get('turn')
        normalized = None
        if kind == 'event_msg':
            common = {'time': at, 'turn_id': turn}
            if event == 'task_started':
                normalized = {**common, 'kind': 'turn_started'}
            elif event in ('task_complete', 'turn_aborted', 'task_failed'):
                outcome = (
                    'interrupted'
                    if event == 'turn_aborted'
                    else ('failed' if event == 'task_failed' or p.get('error') else 'completed')
                )
                normalized = {**common, 'kind': 'turn_completed', 'outcome': outcome, 'error': p.get('error')}
                if outcome == 'failed' and not normalized['error']:
                    normalized['error'] = p.get('message')
            elif event in ('item_started', 'item_completed'):
                item = p.get('item', {})
                phase = {
                    'Reasoning': 'reasoning',
                    'AgentMessage': 'output',
                    'CommandExecution': 'tool',
                    'McpToolCall': 'tool',
                }.get(item.get('type'), 'processing')
                normalized = {**common, 'kind': event, 'id': item.get('id'), 'phase': phase}
            elif event in ('network_error', 'connection_error', 'stream_error'):
                normalized = {**common, 'kind': 'network_error', 'error': p.get('message')}
            elif event == 'error':
                normalized = {
                    **common,
                    'kind': 'run_error',
                    'error': p.get('error') or p.get('message') or '执行失败',
                }
            elif event == 'retry_started':
                normalized = {**common, 'kind': event, 'attempt': p.get('attempt') or 1}
            elif event == 'connection_restored':
                normalized = {**common, 'kind': event}
            elif event in (
                'exec_approval_request',
                'apply_patch_approval_request',
                'request_permissions',
                'request_user_input',
            ):
                ident = p.get('call_id') or p.get('id')
                if ident:
                    normalized = {
                        **common,
                        'kind': 'request_created',
                        'id': ident,
                        'blocking': True,
                        'request_type': 'question' if event == 'request_user_input' else 'approval',
                    }
            elif event in (
                'approval_resolved',
                'request_resolved',
                'exec_command_begin',
                'patch_apply_begin',
            ):
                normalized = {**common, 'kind': 'request_resolved', 'id': p.get('call_id') or p.get('id')}
        if kind == 'retained_context' and event == 'verified_answer':
            normalized = {'kind': 'request_resolved', 'time': at, 'turn_id': turn, 'id': p.get('call_id')}
        prior = s.get('_runtime', {})
        if (
            kind == 'response_item'
            and event == 'message'
            and p.get('role') == 'user'
            and prior.get('pending')
        ):
            # Async questions return an acknowledgement immediately. Only the
            # matching reply envelope resolves one, not an unrelated user steer.
            replies = list(question_replies(p.get('content')))
            if replies:
                normalized = {'kind': 'questions_answered', 'time': at, 'turn_id': turn, 'ids': replies}
        if kind == 'response_item' and event in (
            'function_call',
            'custom_tool_call',
            'function_call_output',
            'custom_tool_call_output',
        ):
            call_id = p.get('call_id')
            if call_id and turn:
                names = s.setdefault('_tool_names', {})
                if event in ('function_call', 'custom_tool_call'):
                    name = p.get('name', '工具')
                    names[call_id] = name
                    short = name.rsplit('.', 1)[-1]
                    if short in (
                        'request_user_input',
                        'request_user_input_async',
                        'wait_agent',
                        'request_permissions',
                    ):
                        request = {'wait_agent': 'agent', 'request_permissions': 'approval'}.get(
                            short, 'question'
                        )
                        normalized = {
                            'kind': 'request_created',
                            'time': at,
                            'turn_id': turn,
                            'id': call_id,
                            'request_type': request,
                            'blocking': short != 'request_user_input_async',
                        }
                    else:
                        normalized = {
                            'kind': 'item_started',
                            'time': at,
                            'turn_id': turn,
                            'id': call_id,
                            'phase': 'tool',
                            'name': name,
                        }
                else:
                    name = names.pop(call_id, '').rsplit('.', 1)[-1]
                    if name == 'request_user_input_async':
                        normalized = None
                    else:
                        normalized = {
                            'kind': 'request_resolved'
                            if name in ('request_user_input', 'wait_agent', 'request_permissions')
                            else 'item_completed',
                            'time': at,
                            'turn_id': turn,
                            'id': call_id,
                        }
        # A new model response is also evidence of recovery if the log
        # omitted a connection_restored event. Tool results alone are not.
        model_progress = (
            kind == 'event_msg'
            and event in ('item_started', 'item_completed')
            and normalized['phase'] in ('reasoning', 'output')
            or kind == 'token_usage_record'
            and p.get('thread_id') == thread
            or kind == 'response_item'
            and (
                event in ('function_call', 'custom_tool_call', 'reasoning')
                or event == 'message'
                and p.get('role') == 'assistant'
            )
        )
        recovered = model_progress and (prior.get('error') or prior.get('reconnecting'))
        if normalized or model_progress:
            runtime = RuntimeState()
            runtime.__dict__.update(prior)
            if recovered:
                runtime.apply(dict(kind='connection_restored', time=at, turn_id=turn))
            if normalized:
                runtime.apply(normalized)
            if (
                (model_progress or event == 'connection_restored')
                and turn == runtime.turn
                and not runtime.terminal
            ):
                runtime.model_at = max(at, runtime.model_at)
            s['_runtime'] = runtime.__dict__

        if not fresh:
            if kind == 'event_msg' and event == 'token_count':
                total = (p.get('info') or {}).get('total_token_usage')
                if total:
                    s['total'] = total
            return
        if normalized and not (
            kind == 'event_msg'
            and event in ('task_started', 'task_complete', 'task_failed', 'turn_aborted', 'item_completed')
        ):
            self.db.execute(
                'UPDATE turns SET progress=MAX(COALESCE(progress,0),?) WHERE thread=? AND id=?',
                (at, thread, turn),
            )
        if kind == 'token_usage_record':
            self.db.execute(
                'INSERT OR IGNORE INTO calls VALUES(?,?,?,?,?,?,?,?)',
                (
                    p['response_id'],
                    p['thread_id'],
                    p['turn_id'],
                    p.get('root_turn_id') or (s.get('root') if p['thread_id'] == thread else None),
                    at,
                    json.dumps(p['usage']),
                    s.get('model') if p['thread_id'] == thread else None,
                    s.get('effort') if p['thread_id'] == thread else None,
                ),
            )
            if p['thread_id'] == thread:
                self.db.execute(
                    'UPDATE calls SET model=COALESCE(model,?),effort=COALESCE(effort,?) WHERE id=?',
                    (s.get('model'), s.get('effort'), p['response_id']),
                )
            self.db.execute(
                'UPDATE turns SET progress=MAX(COALESCE(progress,0),?) WHERE thread=? AND id=?',
                (at, p['thread_id'], p['turn_id']),
            )
            # Authoritative response records replace any legacy estimate in this turn.
            self.db.execute(
                "DELETE FROM calls WHERE thread=? AND turn=? AND id LIKE 'legacy:%'",
                (p['thread_id'], p['turn_id']),
            )
        elif kind == 'event_msg' and event == 'token_count':
            info = p.get('info') or {}
            current = info.get('total_token_usage')
            previous = s.get('total')
            if (
                current
                and previous is None
                and not any(meta.get(k) for k in ('history_base', 'forked_from_id', 'parent_thread_id'))
            ):
                last = info.get('last_token_usage')
                if last and all(current.get(k) == v for k, v in last.items()):
                    previous = {k: 0 for k in current}
            authoritative = self.db.execute(
                "SELECT 1 FROM calls WHERE thread=? AND turn=? AND id NOT LIKE 'legacy:%' LIMIT 1",
                (thread, turn),
            ).fetchone()
            if current and previous and turn and not authoritative:
                delta = {k: current.get(k, 0) - previous.get(k, 0) for k in current}
                if all(v >= 0 for v in delta.values()) and delta.get('total_tokens', 0) > 0:
                    self.db.execute(
                        'INSERT OR IGNORE INTO calls VALUES(?,?,?,?,?,?,?,?)',
                        (
                            'legacy:'
                            + hashlib.sha256(
                                json.dumps([thread, turn, current], sort_keys=True).encode()
                            ).hexdigest(),
                            thread,
                            turn,
                            s.get('root'),
                            at,
                            json.dumps(delta),
                            s.get('model'),
                            s.get('effort'),
                        ),
                    )
            if current:
                s['total'] = current
        elif kind == 'event_msg' and event == 'task_started':
            self.db.execute(
                'INSERT INTO turns VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(thread,id) DO UPDATE SET start=COALESCE(turns.start,excluded.start),root=COALESCE(turns.root,excluded.root),status=CASE WHEN excluded.progress>COALESCE(turns.end,0) THEN excluded.status ELSE turns.status END,end=CASE WHEN excluded.progress>COALESCE(turns.end,0) THEN NULL ELSE turns.end END,duration=CASE WHEN excluded.progress>COALESCE(turns.end,0) THEN NULL ELSE turns.duration END,progress=MAX(COALESCE(turns.progress,0),excluded.progress)',
                (
                    thread,
                    turn,
                    s.get('root'),
                    stamp(p.get('started_at')) or at,
                    None,
                    None,
                    None,
                    '正在处理',
                    s.get('model'),
                    s.get('effort'),
                    at,
                ),
            )
        elif kind == 'event_msg' and event in ('task_complete', 'turn_aborted', 'task_failed'):
            status = TERMINAL[normalized['outcome']]
            if normalized['outcome'] == 'failed':
                status = failure_status(normalized['error'])
            self.db.execute(
                'INSERT OR IGNORE INTO turns VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                (
                    thread,
                    turn,
                    p.get('root_turn_id') or s.get('root') or turn,
                    stamp(p.get('started_at')),
                    None,
                    None,
                    None,
                    status,
                    s.get('model'),
                    s.get('effort'),
                    at,
                ),
            )
            self.db.execute(
                'UPDATE turns SET end=?,duration=?,ttft=?,status=?,progress=MAX(COALESCE(progress,0),?) WHERE thread=? AND id=?',
                (
                    stamp(p.get('completed_at')) or at,
                    p.get('duration_ms'),
                    p.get('time_to_first_token_ms'),
                    status,
                    at,
                    thread,
                    turn,
                ),
            )
        elif kind == 'event_msg' and event == 'item_completed':
            item = p.get('item', {})
            owner = p.get('thread_id', thread)
            if not turn or not item.get('id'):
                return
            start = p.get('started_at_ms')
            end = p.get('completed_at_ms')
            name = item.get('tool') or item.get('type', '')
            self.db.execute(
                'INSERT OR REPLACE INTO items VALUES(?,?,?,?,?,?,?,?,?)',
                (
                    owner,
                    turn,
                    item['id'],
                    item.get('type'),
                    start / 1000 if start is not None else None,
                    end / 1000 if end is not None else None,
                    p.get('content_token_count'),
                    item.get('phase'),
                    str(name),
                ),
            )
            self.db.execute(
                'UPDATE turns SET progress=MAX(COALESCE(progress,0),?) WHERE thread=? AND id=?',
                (at, owner, turn),
            )
