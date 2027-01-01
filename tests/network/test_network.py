import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from codex_monitor.network.collector import Network, classify_traffic


class TrafficTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / 'data').mkdir()
        self.network = Network(self.root)

    def tearDown(self):
        self.network.close()
        self.temp.cleanup()

    def test_shared_event_not_allocated(self):
        tasks = [
            dict(thread='a', id='t1', start=100, task_end=120),
            dict(thread='b', id='t2', start=105, task_end=115),
        ]
        self.assertEqual(len(classify_traffic(110, tasks, 130)), 2)
        self.assertEqual(len(classify_traffic(102, tasks, 130)), 1)
        self.assertEqual(len(classify_traffic(120, tasks, 130)), 0)

    def test_replay_and_partial_append(self):
        path = self.root / 'data' / 'network-test.jsonl'
        events = [
            dict(type='started', version=2),
            dict(type='sample', seq=0, start=100, end=110, sent=12, received=20, lost=0),
            dict(type='traffic', seq=1, time=105, pid=1, sent=12, received=20),
        ]
        path.write_text(''.join(json.dumps(e) + '\n' for e in events), encoding='utf-8')
        self.network.ingest(path)
        self.network.ingest(path)
        self.assertEqual(
            self.network.db.execute('select sum(sent),sum(received) from traffic').fetchone(), (12, 20)
        )
        self.network.tasks = [dict(thread='a', id='t', start=100, task_end=110)]
        result = self.network.coverage_values(dict(thread='a', id='t', start=100, end=110, task_end=110))
        self.assertEqual(result['exclusive'], [12, 20])
        self.assertFalse(result['partial'])
        result = self.network.coverage_values(dict(thread='a', id='t', start=95, end=110, task_end=110))
        self.assertTrue(result['partial'])
        self.network.db.execute('delete from cursors')
        self.network.ingest(path)
        self.assertEqual(self.network.db.execute('select count(*) from traffic').fetchone()[0], 1)

    def test_live_meter_does_not_rewrite_or_recount_unchanged_samples(self):
        path = self.root / 'data' / 'network-live.jsonl'
        event = dict(type='sample', seq=0, start=0, end=1, sent=7, received=15, lost=0)
        path.write_text(json.dumps(event) + '\n', encoding='utf8')
        self.network.ingest(path, live=True)
        n = self.network.db.total_changes
        self.network.ingest(path, live=True)
        self.assertEqual(self.network.db.total_changes, n)
        self.network.db.execute('delete from cursors')
        self.network.ingest(path, live=True)
        self.assertEqual(self.network.captured, (15, 7))

    def test_grouping_days_pid_reuse_and_replay(self):
        path = self.root / 'data' / 'network-daily.jsonl'
        day = date(2026, 12, 1)

        def row(pid, started, down, day='2026-12-01'):
            return dict(
                day=day, pid=pid, started=started, name='chrome', app='Google Chrome', down=down, up=10
            )

        batches = [
            dict(type='process', seq=1, rows=[row(22, 1, 120), row(22, 2, 100), row(34, 1, 5)]),
            dict(type='process', seq=2, rows=[row(22, 2, 60), row(34, 1, 45, '2026-12-02')]),
        ]
        path.write_text(''.join(json.dumps(event) + '\n' for event in batches))
        self.network.ingest(path)
        self.network.db.execute('DELETE FROM cursors')
        self.network.ingest(path)
        self.assertEqual(self.network.process_usage(day), [('Google Chrome', 3, 0, 285, 40)])
        self.assertEqual(
            self.network.process_usage(day, True, 'Google Chrome')[0], ('chrome', 22, 2, 160, 20)
        )
        self.assertEqual(self.network.process_usage(date(2026, 12, 2))[0][3:], (45, 10))
        self.assertEqual(self.network.process_usage(day, True, 'Codex'), [])
        self.assertIsNone(self.network.captured)

    def test_auto_request_once_only_after_access_denied(self):
        n = self.network
        n.file = self.root / 'data' / 'network-access.jsonl'
        n.file.write_text(json.dumps(dict(type='error', accessDenied=True)) + '\n')
        n.active = True
        self.assertFalse(n.auto_request)
        n.auto_request = True
        with patch.object(n, 'start') as launch:
            n.schedule_poll()
            n.pending.result(timeout=2)
            n.schedule_poll()
            n.schedule_poll()
            launch.assert_called_once_with(True)
        self.assertFalse(n.auto_request)

    def test_background_commit_and_gui_read(self):
        n = self.network
        path = self.root / 'data' / 'network-worker.jsonl'
        today = date.today()
        row = dict(day=today.isoformat(), pid=5, started=10, name='app', app='App', down=55, up=16)
        path.write_text(json.dumps(dict(type='process', seq=1, rows=[row])) + '\n')
        n.backlog.append(path)
        n.schedule_poll()
        n.pending.result(timeout=3)
        self.assertEqual(n.process_usage(today), [('App', 1, 0, 55, 16)])
        self.assertFalse(n.backlog)

    def test_old_samples_are_not_zero_bytes(self):
        self.network.db.execute("insert into samples values('old',0,100,110,100,200,0)")
        self.assertIsNone(self.network.coverage_values(dict(start=100, end=110, task_end=110)))

    def test_missing_collector_preserves_adapter_monitor(self):
        n = self.network
        n.start()
        self.assertFalse(n.active)
        self.assertTrue(n.meter.worker.is_alive())
        self.assertIn("不可用", n.status)

    def test_early_exit_allows_retry_without_stale_speed(self):
        n = self.network
        n.active = True
        n.file = self.root / 'data/network-failed.jsonl'
        n.sent_rate = 12
        from unittest.mock import Mock

        n.process = Mock()
        n.process.poll.return_value = 1
        n.poll()
        self.assertFalse(n.active)
        self.assertIsNone(n.sent_rate)
        self.assertIn('重试', n.status)
