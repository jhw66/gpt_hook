import unittest
from datetime import date, datetime

from codex_monitor.usage.reports import Calendar, Report, bounds, shift_period


class UsageTests(unittest.TestCase):
    def setUp(self):
        self.day = date(2024, 2, 29)
        root = dict(id='root', root='root')
        self.threads = {'main': dict(title='主任务', turns=[root]), 'child': dict(title='子任务', turns=[])}
        self.calls = [
            dict(
                id=str(i),
                thread=thread,
                turn=turn,
                root=owner,
                time=datetime.fromisoformat(when).timestamp(),
                usage=dict(
                    input_tokens=10, output_tokens=2, cached_input_tokens=8, reasoning_output_tokens=1
                ),
            )
            for i, (when, thread, turn, owner) in enumerate(
                [
                    ('2024-02-25T23:59:59', 'main', 'root', 'root'),
                    ('2024-02-26T00:00:00', 'child', 'sub', 'root'),
                    ('2024-02-29T23:59:59', 'main', 'root', 'root'),
                    ('2024-03-01T00:00:00', 'main', 'second', 'second'),
                ]
            )
        ]
        self.data = self.calls, self.threads, {}

    def test_calendar_and_root(self):
        self.assertEqual(bounds(self.day, '月'), (date(2024, 2, 1), self.day))
        for period, expected in [('日', 12), ('周', 36), ('月', 36), ('全部', 48)]:
            report = Report(self.data, self.day, period)
            self.assertEqual(report.totals.total, expected)
            self.assertEqual(report.groups['main', None].total, expected)
        by_turn = Report(self.data, self.day, '全部', by_turn=True)
        self.assertEqual([by_turn.groups[k].total for k in by_turn.ranking], [12, 36])

    def test_partial_and_work_are_separate(self):
        self.calls[0]['usage'] = {'total_tokens': 55}
        self.calls[1]['usage'] = {}
        self.threads['main']['work_turns'] = [dict(id='w', start=self.calls[2]['time'], input=5, output=4)]
        report = Report(self.data, self.day, '全部')
        self.assertEqual(report.totals.total, 79)
        self.assertEqual(report.totals.missing, 1)
        self.assertEqual(Report(self.data, self.day, '日', estimates=True).totals.total, 9)

    def test_recent_child_progress_and_peak_are_independent(self):
        self.threads['child']['turns'] = [
            dict(
                id='sub',
                root='root',
                progress=self.calls[3]['time'] + 20,
                status='已完成',
                end=self.calls[3]['time'] + 20,
            )
        ]
        self.calls[3]['usage']['input_tokens'] = 300
        report = Report(self.data, self.day, '全部', by_turn=True)
        self.assertEqual(report.ranking[0], ('main', 'root'))
        self.assertEqual(report.peak, 302)
        self.assertEqual(report.groups['main', 'root'].latest, self.calls[3]['time'] + 20)

    def test_calendar_rollover_and_trend(self):
        index = Calendar(self.calls)
        self.assertEqual(index.series['周'][date(2024, 2, 26)], 36)
        self.assertEqual(index.series['月'][date(2024, 2, 1)], 36)
        self.assertEqual(index.series['月'][date(2024, 3, 1)], 12)
        self.assertEqual(shift_period(date(2025, 1, 1), '月', -1), date(2024, 12, 1))
        self.assertEqual(shift_period(date(2024, 12, 30), '周', 1), date(2025, 1, 6))
        self.assertEqual(index.recent(self.calls[-1]['time']), (24, 48))

    def test_quota_latest_and_window_identity(self):
        from codex_monitor.usage.engine import Engine

        engine = Engine(None)

        def update(at, limit):
            engine.update_limits(
                {
                    'rate_limits': {
                        'limit_id': limit,
                        'secondary': {'window_minutes': 300, 'used_percent': at, 'resets_at': 999},
                        'primary': {'window_minutes': 10080, 'used_percent': at + 1, 'resets_at': 999},
                    }
                },
                at,
            )

        update(50, 'codex')
        update(30, 'codex')
        update(75, 'secondary-model')
        self.assertEqual(engine.limits, {300: (50, 50, 999), 10080: (50, 51, 999)})
