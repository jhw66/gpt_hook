"""Read-only desktop evidence. Never write transient network hints to usage history."""

import ctypes
import json
import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from codex_monitor.usage.state import TERMINAL, failure_status


class ConnectivityHint(ctypes.Structure):
    _fields_ = [
        ('level', ctypes.c_int),
        ('cost', ctypes.c_int),
        ('approaching', ctypes.c_ubyte),
        ('over', ctypes.c_ubyte),
        ('roaming', ctypes.c_ubyte),
    ]


def disconnected():
    hint = ConnectivityHint()
    try:
        result = ctypes.windll.iphlpapi.GetNetworkConnectivityHint(ctypes.byref(hint))
    except (OSError, AttributeError):
        return False
    # None or LocalAccess. Unknown (including boot) is not an outage.
    return result == 0 and hint.level in (1, 2)


def desktop_outage(now, packages):
    """Only count recent repeated desktop transport failures, never HTTP errors."""
    day = datetime.fromtimestamp(now, timezone.utc).strftime('%Y/%m/%d')
    pattern = f'*Codex*/LocalCache/Local/Codex/Logs/{day}/codex-desktop-*-t0-*.log'
    latest = 0
    for path in packages.glob(pattern):
        try:
            if path.stat().st_mtime < now - 20:
                continue
            with path.open('rb') as stream:
                stream.seek(max(0, stream.seek(0, 2) - 65536))
                lines = stream.read().splitlines()
        except OSError:
            continue
        times = set()
        for line in lines:
            if b'sa_server_request_failed' not in line or not any(
                code in line
                for code in (
                    b'ERR_INTERNET_DISCONNECTED',
                    b'ERR_CONNECTION_TIMED_OUT',
                    b'ERR_NETWORK_UNREACHABLE',
                )
            ):
                continue
            try:
                at = datetime.fromisoformat(line[:23].decode('ascii') + '+00:00').timestamp()
            except (ValueError, OverflowError, OSError):
                continue
            if now - 20 <= at <= now:
                times.add(at)
        if len(times) >= 2:
            latest = max(latest, max(times))
    return latest


RETRY = re.compile(
    r'retrying response stream turn_id=([^ ]+) .*?retries=([0-9]{1,4}) max_retries=([0-9]{1,4})'
)


def retry_event(db, thread, turn, since, now):
    rows = db.execute(
        """SELECT ts,ts_nanos,feedback_log_body FROM logs
        WHERE thread_id=? AND ts>=? AND target='codex_core::responses_retry'
        ORDER BY ts DESC,ts_nanos DESC,id DESC LIMIT 32""",
        (thread, int(since)),
    )
    for ts, nanos, body in rows:
        at = ts + (nanos or 0) / 1e9
        if since < at <= now:
            hit = RETRY.search(body) if isinstance(body, str) else None
            if hit and hit[1] == turn:
                return at, int(hit[2]), int(hit[3])


def read_index(path, callback):
    if not path.is_file():
        return
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=0.05)) as db:
            callback(db)
    except (sqlite3.Error, OSError):
        pass  # Desktop version without this index, or temporarily locked.


def reconcile(base, threads, turns, now):
    open_turns = [t for t in turns if t['end'] is None and t['thread'] in threads]
    if not open_turns:
        return

    def history(db):
        for t in open_turns:
            row = db.execute(
                """SELECT status,completed_at,error_json FROM thread_turns
                WHERE thread_id=? AND turn_id=?""",
                (t['thread'], t['id']),
            ).fetchone()
            if not row or row[0] not in TERMINAL or not isinstance(row[1], (int, float)):
                continue
            outcome, end, raw = row
            if not int(t['progress'] or t['start'] or 0) <= end <= now:
                continue
            status = TERMINAL[outcome]
            if outcome == 'failed':
                try:
                    status = failure_status(json.loads(raw or '{}'))
                except (ValueError, TypeError):
                    status = failure_status(raw)
            t.update(end=end, progress=end, status=status)
            run = threads[t['thread']]['runtime']
            if run.get('turn') == t['id']:
                run.update(
                    status=status,
                    terminal=True,
                    reconnecting=False,
                    pending={},
                    activities={},
                    tool_names={},
                    retry_count=None,
                    error=None,
                    since=end,
                )

    read_index(base / 'thread_history_1.sqlite', history)
    active = []
    for t in open_turns:
        run = threads[t['thread']]['runtime']
        if (
            t['end'] is None
            and t['status'] != '状态待确认'
            and run.get('turn') == t['id']
            and not run.get('terminal')
            and not run.get('failure')
            and not run.get('reconnecting')
            and not any(blocking for _, blocking in run.get('pending', {}).values())
        ):
            active.append((t, run))
    if not active:
        return

    def retries(db):
        for t, run in active:
            # Pre-upgrade parser snapshots only carry the general progress time.
            since = max(t['start'] or 0, run.get('model_at', t['progress']) or 0, now - 180)
            event = retry_event(db, t['thread'], t['id'], since, now)
            if event:
                at, attempt, limit = event
                run.update(
                    status='正在重连', reconnecting=True, since=at, retry_count=attempt, retry_limit=limit
                )

    read_index(base / 'logs_2.sqlite', retries)
    waiting = [
        (t, r)
        for t, r in active
        if not r.get('reconnecting') and 'tool' not in r.get('activities', {}).values()
    ]
    if not waiting:
        return
    offline = disconnected()
    local = Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local')
    outage = desktop_outage(now, local / 'Packages') if base == Path.home() / '.codex' else 0
    for t, run in waiting:
        progress = max(run.get('model_at') or 0, t['start'] or 0)
        if outage > progress or (offline and now - progress >= 2):
            run.update(status='网络中断或连接异常', since=outage if outage > progress else None)
