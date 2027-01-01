import json
import time
from unittest.mock import Mock, patch

from codex_monitor.platform import windows

from .window_case import WindowCase


class NavigationTests(WindowCase):
    def test_timer_shortcut_returns_to_settings_origin(self):
        d = self.d
        self.m.motion = False
        d.settings()
        d.choose(settings_tab=0)
        history = list(d.history)
        d.run_tool('定时')
        d.run_tool('定时')
        self.assertTrue(d.can_back())
        self.assertEqual(d.settings_tab, 4)
        d.back()
        self.assertEqual((d.page, d.settings_tab, d.history), ('settings', 0, history))
        self.assertIsNone(d.timer_origin)
        d.choose(settings_tab=1)
        d.jump_to(0.1)
        scroll = d.c.canvasy(0)
        d.timer_menu()
        d.back()
        self.assertEqual(d.settings_tab, 1)
        self.assertAlmostEqual(d.c.canvasy(0), scroll, delta=1)
        d.timer_menu()
        d.navigate('summary')
        self.assertIsNone(d.timer_origin)

    def test_intervening_action_disarms_power(self):
        d = self.d
        self.m.motion = False
        d.settings()
        d.choose(settings_tab=0)
        with patch.object(self.m, 'exit') as stop:
            self.tap(355, 28)
            self.assertEqual(d.pending_power, '退出')
            self.tap(160, 182)
            self.assertIsNone(d.pending_power)
            self.tap(355, 28)
            stop.assert_not_called()
            d.rail_click(Mock(y=-100))
            self.assertIsNone(d.pending_power)

    def test_scroll_thumb_and_settings_return(self):
        d = self.d
        self.m.motion = False
        d.settings()
        self.pump()
        self.assertTrue(d.thumb.winfo_ismapped())
        d.begin_thumb(Mock(y_root=5))
        d.move_thumb(Mock(y_root=d.h + 5))
        d.thumb.event_generate('<ButtonRelease-1>')
        self.pump()
        self.assertAlmostEqual(d.c.yview()[1], 1, places=3)
        self.assertFalse(d.dragging)
        d.settings()
        self.pump()
        self.assertEqual(d.c.yview()[0], 0)
        d.navigate('home')
        d.find()
        self.assertGreater(d.c.yview()[0], 0)
        d.find()
        self.assertEqual(d.c.yview()[0], 0)
        d.change(source=True)
        d.navigate('home')
        self.pump()
        self.assertFalse(d.thumb.winfo_ismapped())

    def test_more_tools_in_panel(self):
        d = self.d
        self.m.motion = False
        for left in (True, False):
            d.left = left
            d.overflow = ['换边', '定时']
            observed = []

            def press():
                w = d.dialog
                observed.append(0 <= w.winfo_x() and w.winfo_x() + w.winfo_width() <= d.body.winfo_width())
                for event in ('<Motion>', '<Button-1>'):
                    w.event_generate(event, x=round(65 * d.scale), y=round(110 * d.scale))

            d.panel.after(60, press)
            timeout = d.panel.after(1000, lambda: d.dialog and d.dialog.destroy())
            with patch.object(d, 'run_tool') as run:
                d.more_tools()
                d.panel.after_cancel(timeout)
                run.assert_called_once_with('定时')
            self.assertEqual(observed, [True])
            self.pump()

    def test_prompt_is_inside_drawer(self):
        d = self.d
        self.m.motion = False
        d.settings()
        self.pump()
        checked = []

        def click():
            w = d.dialog
            checked.append(
                (
                    w.winfo_toplevel() == d.panel,
                    w.winfo_x() >= 0,
                    w.winfo_x() + w.winfo_width() <= d.body.winfo_width(),
                )
            )
            for event in ('<Motion>', '<Button-1>'):
                w.event_generate(event, x=round(282 * d.scale), y=round(115 * d.scale))

        d.panel.after(80, click)
        d.panel.after(700, lambda: d.dialog and d.dialog.destroy())
        accept = Mock()
        d.confirm('恢复默认布局', accept)
        accept.assert_called_once()
        self.assertEqual(checked, [(True, True, True)])
        self.assertFalse(d.modal)

    def test_idle_tracks_whole_panel_not_keyboard_or_focus(self):
        d, m = self.d, self.m
        m.motion = False
        d.settings()
        d.choose(settings_tab=4)
        self.pump()
        p = d.panel
        x, y = p.winfo_rootx(), p.winfo_rooty()
        outside = (x - 1, y + 30)
        with (
            patch.object(p, 'winfo_pointerxy', return_value=(x + 30, y + 50)) as pointer,
            patch('codex_monitor.ui.drawer.rail.time.monotonic', return_value=10) as clock,
        ):
            d.arm(True, 10)
            clock.return_value = 60
            d.timer_tick()
            self.assertIsNone(m.deadline)
            self.assertEqual(d.mode, 'panel')
            d.track_pointer(Mock(x_root=x + p.winfo_width() - 1, y_root=y + 60))
            self.assertIsNone(m.deadline)
            pointer.return_value = outside
            d.track_pointer()
            self.assertEqual(m.deadline, 70)
            with patch.object(windows, 'foreground_is_external', return_value=True):
                m.minimize_if_inactive()
            self.assertEqual(d.mode, 'panel')
            clock.return_value = 69
            d.timer_tick()
            self.assertEqual(m.deadline, 70)
            pointer.return_value = (x, y)
            d.track_pointer()
            self.assertIsNone(m.deadline)
            self.assertIsNone(d.timer_alarm)
            clock.return_value = 73
            m.pin.set(True)
            pointer.return_value = outside
            d.track_pointer()
            self.assertEqual(m.deadline, 83)
            clock.return_value = 82.9
            d.timer_tick()
            self.assertEqual(d.mode, 'panel')
            clock.return_value = 83
            d.timer_tick()
            self.assertEqual(d.mode, 'edge')
            self.assertFalse(d.timer_seconds)
            d.show()
            pointer.return_value = (x, y)
            d.arm(False, 10)
            d.track_pointer()
            self.assertEqual(m.deadline, 93)
            clock.return_value = 94
            d.timer_tick()
            self.assertEqual(d.mode, 'edge')

    def test_configurable_rail_timer(self):
        from codex_monitor.ui.drawer.rail import OPTIONAL, layout

        d = self.d
        m = self.m
        m.motion = False
        shown, extra = layout(OPTIONAL, 310)
        self.assertIn('更多', shown)
        self.assertNotIn('同步', shown + extra)
        d.settings()
        d.choose(settings_tab=4)
        self.assertFalse(d.controls)
        self.tap(170, 205)
        self.assertIn('返回', m.config['hidden_tools'])
        self.tap(130, 569)
        self.assertNotIn('专注', m.config['hidden_tools'])
        d.quick_tool('专注')
        d.tuck()
        self.pump()
        self.assertTrue(m.tray_only)
        for w in (d.panel, d.handle, d.preview_window, m.top_bar.window, m.top_bar.popup):
            self.assertFalse(w.winfo_ismapped())
        d.show()
        with patch.object(d.panel, 'winfo_pointerxy', return_value=(-9999, -9999)):
            d.arm(True, 10)
            self.assertGreater(m.deadline, time.monotonic())
        d.arm(False, 10)
        m.deadline = 1
        d.timer_tick()
        self.assertTrue(m.tray_only)
        d.show()
        self.assertTrue(m.quiet)
        self.assertFalse(m.tray_only)
        self.pump()
        d.arm(False, 10)
        self.tap(130, 569)
        self.assertFalse(m.quiet)
        self.assertTrue(m.top_bar.window.winfo_ismapped())
        m.deadline = 1
        d.timer_tick()
        self.assertEqual(d.mode, 'edge')
        d.show()
        d.arm(False, 10)
        d.toggle_pin()
        self.assertTrue(m.topmost and m.pin.get())
        d.set_tools(['定时', '固定', '置顶'])
        self.assertIsNone(m.deadline)
        self.assertFalse(m.topmost or m.pin.get())
        self.assertFalse(d.c.find_withtag('timer-value'))
        d.set_tools(OPTIONAL, reset=True)
        self.pump()
        self.assertTrue(m.topmost)
        self.assertTrue(d.panel.attributes('-topmost'))

    def test_one_panel_navigation(self):
        d = self.d
        d.c.yview_moveto(0.3)
        prev = d.c.yview()[0]
        d.navigate('task', d.matches[0])
        self.pump()
        for name in ('代理', '工具', '时间线', '轮次', '概览'):
            d.select_section(name)
            self.pump()
        d.navigate('records', d.selected)
        self.pump()
        d.open_record(self.calls[0])
        self.pump()
        self.assertEqual(d.page, 'record')
        for page in ('records', 'task', 'home'):
            d.back()
            self.pump()
            self.assertEqual(d.page, page)
        self.assertAlmostEqual(d.c.yview()[0], prev, delta=0.02)
        self.assertFalse(self.m.window.winfo_ismapped())
        self.assertFalse(d.handle.winfo_ismapped())
        self.assertCountEqual(self.m.window.winfo_children(), [d.panel, d.handle, self.m.top_bar.window])

    def test_search_settings_and_zoom(self):
        d = self.d
        d.find()
        d.query.set('项目 12')
        self.pump()
        self.assertEqual(d.matches, [('12', None)])
        d.open_first(None)
        self.pump()
        d.settings()
        self.pump()
        self.assertEqual(d.page, 'settings')
        d.preview()
        self.pump()
        d.zoom(25)
        self.assertEqual(self.m.zoom, 125)
        d.zoom(0)
        self.assertEqual(self.m.zoom, 100)
        self.assertEqual(json.loads(self.m.config_path.read_text(encoding='utf-8'))['zoom'], 100)
        d.back()
        self.pump()
        self.assertEqual(d.page, 'task')

    def test_work_and_settings_stay_in_drawer(self):
        self.threads['0']['work_turns'] = [
            dict(id='w', start=time.time(), input=50, output=6, elapsed=12, status='可见文字估算')
        ]
        d = self.d
        self.m.motion = False
        d.find()
        self.assertTrue(d.searching)
        self.tap(342, 34)
        self.pump()
        self.assertTrue(d.c.find_withtag('work-placeholder'))
        labels = [d.c.itemcget(i, 'text') for i in d.c.find_all() if d.c.type(i) == 'text']
        self.assertIn('暂未实现此功能', labels)
        self.assertNotIn('任务用量对比', labels)
        self.assertFalse(any('≈' in label for label in labels))
        self.assertFalse(d.matches or d.chart_targets or d.search.winfo_ismapped())
        d.find()
        d.open_first(None)
        self.assertFalse(d.searching)
        self.assertEqual(d.page, 'home')
        self.tap(247, 34)
        self.assertFalse(d.c.find_withtag('work-placeholder'))
        self.assertTrue(d.matches)
        d.open_local(True, '0')
        self.pump()
        self.assertEqual(d.task_sections(), ['概览', '轮次'])
        self.assertEqual(d.report.groups[d.selected].total, 56)
        d.navigate('records', d.selected)
        self.pump()
        d.open_record(d.report.groups[d.selected].records[0])
        self.pump()
        self.assertEqual(d.page, 'record')
        d.settings()
        self.pump()
        self.m.window.update()
        self.assertCountEqual(self.m.window.winfo_children(), [d.panel, d.handle, self.m.top_bar.window])
        self.assertFalse(self.m.window.winfo_ismapped())
        self.assertTrue(d.panel.winfo_ismapped())

    def test_scroll_coalescing_reversal_and_page_change(self):
        d = self.d
        d.jump_to(0)
        for _ in range(12):
            d.scroll(Mock(state=0, delta=-10))
        self.pump()
        self.assertAlmostEqual(d.c.canvasy(0), 40 * d.scale, delta=1)
        d.scroll_rows(8)
        pending = d.animations['scroll']
        d.scroll_rows(8)
        self.assertEqual(d.animations['scroll'], pending)
        d.scroll_rows(-1)
        self.pump()
        self.assertAlmostEqual(d.c.canvasy(0), 20 * d.scale, delta=1)
        d.scroll_rows(1000)
        self.pump()
        self.assertEqual(d.c.yview()[1], 1)
        d.scroll_rows(-8)
        d.navigate('settings')
        self.pump()
        self.assertEqual(d.c.canvasy(0), 0)
        self.assertNotIn('scroll', d.animations)

    def test_canvas_sort_reset_and_timer(self):
        d, m = self.d, self.m
        m.motion = False
        d.navigate('directory')
        self.tap(283, 185)
        self.assertEqual(d.dir_filter, 3)
        self.tap(288, 232)
        self.assertEqual(d.dir_order, 3)
        d.settings()
        y = d.layout_start + 55
        self.tap(296, y)
        self.assertEqual(d.module_order()[1], '剩余额度')
        self.tap(46, y + 62)
        d.release_module(Mock(y=round((y + 186) * d.scale)))
        self.assertEqual(d.module_order()[3], '剩余额度')
        self.tap(365, y)
        with patch.object(d, 'prompt', side_effect=[False, True, False, True]) as ask:
            self.tap(110, y + 261)
            self.assertTrue(m.config['hidden_modules'])
            self.tap(110, y + 261)
            self.assertNotIn('hidden_modules', m.config)
            self.assertNotIn('module_order', m.config)
            self.tap(306, y + 261)
            self.assertEqual(d.page, 'summary')
            d.settings()
            d.choose(settings_tab=4)
            self.tap(170, 205)
            self.tap(135, d.timer_y - 62)
            self.assertIn('返回', m.config['hidden_tools'])
            self.tap(135, d.timer_y - 62)
            self.assertNotIn('返回', m.config['hidden_tools'])
            self.assertEqual(ask.call_count, 4)
        d.timer_menu()
        y = d.timer_y
        self.tap(320, y + 47)
        self.tap(45, y + 94)
        self.tap(220, y + 235)
        self.assertTrue(d.timer_idle)
        self.assertEqual(d.timer_seconds, 10)
        self.tap(56, y + 235)
        self.assertIsNone(m.deadline)
        d.seconds_entry.delete(0, 'end')
        d.seconds_entry.insert(0, '77')
        self.tap(206, y + 235)
        self.assertEqual(d.timer_seconds, 77)
