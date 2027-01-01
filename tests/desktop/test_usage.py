import json
import time
from datetime import date
from unittest.mock import Mock, patch

from .window_case import WindowCase


class UsageTests(WindowCase):
    def test_week_month_selection_and_usage_sort(self):
        d = self.d
        for period in ('周', '月'):
            d.change(period=period)
            self.assertTrue(all((dt.weekday() == 0 if period == '周' else dt.day == 1) for dt in d.days))
            point = d.days[-2]
            expected = d.report.series.get(point, 0)
            d.c.event_generate('<Motion>', x=round(328 * d.scale), y=round(395 * d.scale))
            self.pump()
            hint = ''.join(
                d.c.itemcget(i, 'text') for i in d.c.find_withtag('hover') if d.c.type(i) == 'text'
            )
            self.assertIn(point.strftime('%Y.%m.%d'), hint)
            self.assertIn(f'{expected:,} token', hint)
            d.c.event_generate('<Leave>')
            self.assertFalse(d.c.find_withtag('hover'))
            d.pick_day(point)
            self.pump()
            self.assertEqual((d.days[3], d.period, d.report.totals.total), (point, period, expected))
        d.change(period='全部')
        d.navigate('home', None, 20)
        d.c.event_generate('<Button-1>', x=round(213 * d.scale), y=round(430 * d.scale))
        self.assertEqual(d.offset, 20)
        d.toggle_sort()
        self.assertEqual(d.matches[0], ('23', None))
        d.change(group=True)
        self.assertEqual(d.matches[0], ('23', '23'))
        d.toggle_sort()
        self.assertEqual(d.matches[0], ('0', '0'))

    def test_interrupt_tabs_and_local_chart(self):
        d = self.d
        canvas = d.c
        d.account = self.m.account = Mock(view=({}, {}, {}), busy=False)
        d.navigate('overview')
        d.navigate('analysis')
        self.assertIn('page', d.animations)
        self.assertIsNotNone(d.target(Mock(x=round(210 * d.scale), y=round(75 * d.scale))))
        d.navigate('directory')
        d.navigate('analysis')
        self.pump()
        self.assertEqual(d.slide_x, 0)
        self.assertIs(canvas, d.c)
        self.assertCountEqual(d.body.winfo_children(), [d.c, d.thumb, d.search, d.dir_entry])
        self.assertAlmostEqual(sum(d.c.coords(d.indicators['main'])[::2]) / 2, 82 * d.scale, delta=1)
        d.navigate('home')
        d.pick_day(d.days[1])
        self.assertIn('trend', d.animations)
        d.navigate('task', d.matches[0])
        d.select_section('代理')
        d.select_section('轮次')
        self.pump()
        self.assertFalse(d.c.find_withtag('chart'))
        self.assertEqual((d.slide_x, d.chart_x, d.section), (0, 0, '轮次'))
        self.m.motion = False
        d.back()
        d.tuck()
        d.show_usage()
        self.assertEqual(d.card_amount, 1)
        d.show()
        self.assertFalse(d.animations)
        self.assertEqual(d.open_amount, 1)

    def test_reopen_reuses_canvas_and_refreshes_changed_page(self):
        d = self.d
        d.c.yview_moveto(0.25)
        previous = d.c.yview()
        d.tuck()
        self.pump()
        with patch.object(d, 'draw', wraps=d.draw) as draw:
            d.show()
            draw.assert_not_called()
        self.pump()
        self.assertEqual(previous, d.c.yview())
        d.account = self.m.account = Mock(view=({}, {}, {}), busy=False)
        d.tuck()
        self.pump()
        d.show_usage()
        self.pump()
        d.show_edge(Mock(x=50, y=round(75 * self.m.dpi_scale)))
        self.pump()
        self.assertEqual(d.rendered_layout[0], 'overview')
        self.assertEqual(d.c.yview()[0], 0)
        d.navigate('home')
        d.navigate('overview')
        self.pump()
        self.assertFalse(d.history)

    def test_custom_calendar_and_credit_display(self):
        from codex_monitor.ui.date_picker import DatePicker
        from codex_monitor.ui.pages.account_display import credits

        self.assertEqual(
            [credits(v) for v in (None, '0E-10', '2.3100', '1E-8')], ['未提供', '0', '2.31', '<0.0001']
        )
        d = self.d
        self.m.motion = False
        self.m.zoom = 175
        d.geometry()
        d.navigate('analysis')
        self.pump()
        d.span = -1
        d.custom = (date(2024, 2, 1), date(2024, 2, 29))

        def press(tag):
            w = d.dialog
            a, b, c, e = w.bbox(tag)
            self.assertLessEqual(w.winfo_height(), d.h)
            for event in ('<Motion>', '<Button-1>'):
                w.event_generate(event, x=(a + c) // 2, y=(b + e) // 2)

        def pick():
            press('day29')
            press('shift1')
            press('day2')
            press('apply')

        for fn in (pick, lambda: press('cancel')):
            d.panel.after(80, fn)
            timeout = d.panel.after(1500, lambda: d.dialog and d.dialog.destroy())
            d.set_span(-1)
            d.panel.after_cancel(timeout)
            self.pump()
            self.assertFalse(d.modal)
            self.assertEqual(d.custom, (date(2024, 2, 29), date(2024, 3, 2)))
        today = date.today()
        picker = DatePicker(d, today, today)
        picker.shift(1)
        self.assertEqual(picker.month, today.replace(day=1))
        picker.view.destroy()

    def test_statistics_and_directory(self):
        from codex_monitor.usage.account import FIVE, WEEK, Account

        d = self.d
        a = d.account = self.m.account = Account(self.m.root_path)
        day = str(date.today())
        a.values = {
            'usage': {'daily': {day: 122}, 'summary': {'lifetimeTokens': 122}},
            'limits': {'codex': {'windows': {'300': [20, time.time() + 720]}}},
            'week': {'start': day, 'end': day, 'rows': [dict(day=day, values={'work_web': 14}, activity=[])]},
            'rank': {
                '0': {
                    FIVE: 4,
                    WEEK: 2,
                    'children': 0,
                    'groups': [],
                    'usage_source': 'unknown',
                    'data_status': 'partial',
                }
            },
        }
        a.publish()
        self.threads['new'] = dict(
            desktop=True, title='刚刚创建', last=time.time(), turns=[], catalog_status='仅聊天目录'
        )
        self.threads['0']['desktop'] = True
        d.refresh(True)
        self.m.motion = False
        title = '长标题混排 ABC123 测试详情换行并确保下方控件随标题下移。' * 3
        self.threads['0']['title'] = title
        for z in [75, 100, 125, 150, 175]:
            self.m.zoom = z
            d.geometry()
            for name in ['overview', 'analysis', 'directory', 'health']:
                d.navigate(name)
                self.pump()
                if name == 'analysis':
                    for i in [1, 2, 0]:
                        d.choose(analysis_mode=i)
            d.navigate('directory')
            d.dir_query.set('刚刚')
            self.assertEqual(d.found, ['new'])
            d.navigate('detail', 'new')
            self.pump()
            d.back()
            d.dir_query.set('')
            d.navigate('detail', '0')
            for page in ('detail', 'task'):
                if page == 'task':
                    d.open_local(False, '0')
                self.pump()
                self.assertEqual(d.page, page)
                labels = {
                    d.c.itemcget(i, 'text'): d.c.bbox(i) for i in d.c.find_all() if d.c.type(i) == 'text'
                }
                self.assertIn(title, labels)
                self.assertLess(labels[title][2], 401 * d.scale)
                self.assertLess(labels[title][3], labels['聊天详情'][1])

    def test_lock_both_views_and_guard_usage_routes(self):
        d, m = self.d, self.m
        m.motion = False
        d.account = m.account = Mock(view=({}, {}, {}), busy=False)
        d.navigate('directory')
        self.tap(320, 30)
        m.account.wake.set.assert_called_once()
        d.navigate('detail', '0')
        self.tap(315, 32)
        self.assertEqual(json.loads(m.config_path.read_text(encoding='utf-8'))['watch'], '0')
        self.tap(305, 134)
        self.assertEqual((d.page, d.selected), ('task', ('0', None)))
        d.select_section('代理')
        for route in ('overview', 'directory', 'analysis', 'records', 'home'):
            d.navigate(route)
            self.assertEqual((d.page, d.selected), ('detail', '0'))
        d.open_local(False, '1')
        self.assertEqual(d.selected, '0')
        d.run_tool('首页')
        d.run_tool('用量')
        self.assertEqual((d.page, d.selected), ('detail', '0'))
        d.back()
        self.assertEqual(d.page, 'summary')
        d.find()
        self.assertEqual((d.page, d.selected), ('detail', '0'))
        self.tap(300, 134)
        self.tap(300, 32)
        self.assertIsNone(m.config['watch'])
        self.tap(300, 32)
        self.assertEqual(m.config['watch'], '0')
        self.tap(72, 134)
        self.tap(325, 31)
        d.run_tool('用量')
        self.assertEqual(d.page, 'overview')
        d.navigate('detail', 'missing')
        self.tap(325, 31)
        self.tap(290, 134)
        self.assertEqual(d.page, 'task')
        self.tap(325, 31)
        self.assertIsNone(m.config['watch'])

    def test_handle_tracks_lowest_valid_remaining_quota(self):
        d, m = self.d, self.m
        m.motion = False
        m.config.update(chat_status=False, show_used=True)
        now = time.time()
        m.engine.limits = {300: (now, 59, now + 300), 10080: (now, 34, now + 400)}
        d.tuck()
        self.assertEqual(d.remaining_quota(now), 41)

        def progress():
            d.paint_handle()
            _, bottom, _, top = d.tab.coords('quota-progress')
            return round((bottom - top) / m.dpi_scale / 29 * 100), d.tab.itemcget('quota-progress', 'fill')

        length, color = progress()
        self.assertEqual(length, 41)
        m.engine.limits[10080] = (now, 95, now + 300)
        short, warning = progress()
        self.assertEqual(short, 5)
        self.assertNotEqual(warning, color)
        m.engine.limits[10080] = (now, 95, now - 1)
        self.assertEqual(progress()[0], 41)
        m.engine.limits = {}
        d.paint_handle()
        self.assertFalse(d.tab.find_withtag('quota-progress'))

    def test_rank_cache_and_collection_policy(self):
        import gc

        from codex_monitor.usage.account import FIVE, WEEK

        d = self.d
        d.account = self.m.account = Mock(
            view=(
                {
                    'rank': {
                        '0': {FIVE: 3, WEEK: None, 'data_status': 'partial'},
                        '1': {FIVE: 5, WEEK: 2, 'data_status': 'available'},
                    }
                },
                {},
                {},
            ),
            busy=False,
        )
        d.navigate('directory')
        self.pump()
        self.tap(286, 232)
        self.assertEqual(d.dir_order, 3)
        self.assertEqual(d.found[:2], ['1', '0'])
        self.tap(358, 232)
        self.assertEqual(d.dir_order, 4)
        self.assertEqual(d.found[0], '1')
        self.assertIn('0', d.found)
        self.assertNotIn(
            '消耗排行  ›', [d.c.itemcget(i, 'text') for i in d.c.find_all() if d.c.type(i) == 'text']
        )
        self.assertIn('项目 0', d.label_cache.values())
        self.assertEqual(gc.get_threshold()[-1], 100000)
        saved = self.m.gc_threshold
        self.m.window.after(900, self.m.window.quit)
        self.m.window.mainloop()
        self.assertEqual(gc.get_threshold(), saved)
