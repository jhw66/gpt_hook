import json
import sqlite3
import time
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from codex_monitor.ui.companion import notices
from codex_monitor.ui.pages.account_display import status
from codex_monitor.ui.topbar import activity_rows
from codex_monitor.usage.signals import desktop_outage

from . import test_import


class DesktopSignals(unittest.TestCase):
    setUp = test_import.ImportTests.setUp
    tearDown = test_import.ImportTests.tearDown
    write = test_import.ImportTests.write

    def start(self):
        self.engine.codex_home = self.root
        self.at = int(time.time()) - 120
        self.engine.started = self.at - 1
        self.rows = [dict(type='session_meta', payload=dict(id='parent'))]
        self.add(0, 'event_msg', 'task_started', turn_id='t')

    def add(self, offset, kind, event, **payload):
        self.rows.append(dict(type=kind, timestamp=self.at + offset, payload=dict(type=event, **payload)))
        self.engine.ingest(self.write('events.jsonl', self.rows))

    def check(self, face, label, offline=False):
        with patch('codex_monitor.usage.signals.disconnected', return_value=offline):
            self.engine.publish()
        threads = self.engine.get()
        now = time.time()
        self.assertEqual(status(threads['parent'], threads), label)
        self.assertEqual(notices(threads, now)[0].face, face)
        row = activity_rows(threads, now)[0]
        self.assertEqual(row.notice.face, face)
        if face == 'retry':
            self.assertIn('2/5', row.progress)
        if face != 'busy':
            self.assertFalse(row.working)

    def test_correlate_retry_then_recover_only_on_model_progress(self):
        self.start()
        db = sqlite3.connect(self.root / 'logs_2.sqlite')
        try:
            db.execute(
                'CREATE TABLE logs(id INTEGER PRIMARY KEY,thread_id,ts,ts_nanos,target,feedback_log_body)'
            )

            def retry(thread, turn):
                body = f'retrying response stream turn_id={turn} request=Sampling retries=2 max_retries=5'
                db.execute(
                    'INSERT INTO logs VALUES(NULL,?,?,?,?,?)',
                    (thread, self.at + 3, 150000000, 'codex_core::responses_retry', body),
                )
                db.commit()

            retry('other', 't')
            retry('parent', 'old')
            self.check('busy', '正在处理')
            retry('parent', 't')
            self.check('retry', '正在重连 2/5', True)
            self.add(4, 'response_item', 'function_call_output', call_id='call')
            self.check('retry', '正在重连 2/5')
            self.add(5, 'response_item', 'reasoning')
            self.check('busy', '正在处理')
        finally:
            db.close()

    def test_offline_recovery_tools_and_blocking_requests(self):
        self.start()
        self.check('offline', '网络错误', True)
        self.check('busy', '正在处理')
        self.add(1, 'response_item', 'function_call', call_id='cmd', name='exec')
        self.check('busy', '工具运行中', True)
        self.add(2, 'event_msg', 'exec_approval_request', call_id='cmd')
        self.check('approval', '等待操作授权', True)
        self.add(3, 'response_item', 'function_call_output', call_id='cmd')
        self.add(4, 'event_msg', 'request_user_input', call_id='q')
        self.check('question', '等待用户回答', True)

    def test_missing_terminal_event_uses_matching_desktop_outcome(self):
        self.start()
        db = sqlite3.connect(self.root / 'thread_history_1.sqlite')
        try:
            db.execute('CREATE TABLE thread_turns(thread_id,turn_id,status,completed_at,error_json)')
            for outcome, message, face, label in [
                ('failed', 'usage limit', 'failed', '执行失败'),
                ('failed', 'connection reset', 'offline', '网络错误'),
                ('interrupted', '', 'stopped', '已停止'),
                ('completed', '', 'done', '回答完毕'),
            ]:
                db.execute('DELETE FROM thread_turns')
                db.execute(
                    'INSERT INTO thread_turns VALUES(?,?,?,?,?)',
                    ('parent', 't', outcome, int(time.time()), json.dumps(dict(message=message))),
                )
                db.commit()
                self.check(face, label, True)
        finally:
            db.close()

    def test_timeout_burst_requires_recent_distinct_desktop_events(self):
        now = int(time.time())
        day = datetime.fromtimestamp(now, timezone.utc).strftime('%Y/%m/%d')
        path = self.root / 'OpenAI.Codex/LocalCache/Local/Codex/Logs' / day / 'codex-desktop-app-t0-test.log'
        path.parent.mkdir(parents=True)

        def log(at):
            stamp = datetime.fromtimestamp(at, timezone.utc).isoformat(timespec='milliseconds')
            return stamp + ' warning sa_server_request_failed errorCode=ERR_CONNECTION_TIMED_OUT' + chr(10)

        path.write_text(log(now - 1) * 2)
        self.assertFalse(desktop_outage(now, self.root))
        path.write_text(log(now - 1) + log(now))
        self.assertEqual(desktop_outage(now, self.root), now)
        self.assertFalse(desktop_outage(now + 21, self.root))
