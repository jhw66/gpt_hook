import json
import sqlite3
import time
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

from codex_monitor.sources import Sources
from codex_monitor.ui.pages.account_display import percent, period_sum
from codex_monitor.usage.account import (
    Account,
    NoRedirect,
    build_groups,
    limit_data,
    request,
    usage_data,
)


class StatsTests(unittest.TestCase):
    def test_windows_are_not_positional(self):
        result = limit_data(
            {
                'rateLimits': {
                    'secondary': {'windowDurationMins': 300, 'usedPercent': 0},
                    'primary': {'windowDurationMins': 10080, 'usedPercent': 88},
                }
            }
        )
        self.assertEqual(result['codex']['windows'], {'300': [0, None], '10080': [88, None]})
        self.assertEqual(percent(114), '114.00%')
        self.assertEqual(percent(None), '—')

    def test_days_keep_zero_and_missing_distinct(self):
        r = usage_data(
            {
                'dailyUsageBuckets': [
                    {'startDate': '2026-01-02', 'tokens': 12},
                    {'startDate': '2026-01-02', 'tokens': 0},
                ]
            }
        )
        days = {date.fromisoformat(k): v for k, v in r['daily'].items()}
        self.assertEqual(period_sum(days, date(2026, 1, 2), date(2026, 1, 2)), 0)
        self.assertIsNone(period_sum(days, date(2026, 1, 1), date(2026, 1, 1)))

    def test_descendant_cycles(self):
        rows = build_groups([('a', 1)], [('a', 'b'), ('b', 'c'), ('c', 'a'), ('a', 'c')])
        self.assertEqual(rows[0]['descendant_thread_ids'], ['b', 'c'])

    def test_restart_isolation_and_errors(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'data').mkdir()
            a = Account(root)

            def fake(db, manual):
                a.select(db, 'first')
                for n in [1, 2]:
                    a.save(db, 'usage', {'total': n})
                a.stop.set()
                a.wake.set()

            a.sources = Sources(online=True)
            a.sync = fake
            a.run()
            b = Account(root)
            db = sqlite3.connect(a.path)
            try:
                b.select(db, 'first')
                self.assertEqual(b.values['usage']['total'], 2)
                b.fail('usage', HTTPError('', 403, '', {}, None))
                self.assertEqual(b.errors['usage'], '权限受限')
                self.assertGreater(b.blocked['usage'], time.time())
                b.select(db, 'second')
                self.assertEqual(b.view, ({}, {}, {}))
            finally:
                db.close()

    def test_fixed_destination(self):
        self.assertIsNone(NoRedirect().redirect_request())
        home = MagicMock()
        with patch('codex_monitor.usage.account.web.build_opener') as op:
            (home / 'auth.json').read_text.return_value = json.dumps(
                {'tokens': {'account_id': 'test', 'access_token': 'dummy'}}
            )
            with self.assertRaises(PermissionError):
                request('wrong', days=7, home=home)
            op.assert_not_called()
            op.return_value.open.return_value.__enter__.return_value.read.return_value = (
                b'{"units":"unknown"}'
            )
            with self.assertRaises(ValueError):
                request('test', days=30, home=home)
            self.assertEqual(op.return_value.open.call_args.args[0].host, 'chatgpt.com')
