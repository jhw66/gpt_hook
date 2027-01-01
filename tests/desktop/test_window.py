import json
import time
from datetime import date, timedelta
from unittest.mock import patch

from codex_monitor.platform import startup, windows

from .window_case import WindowCase


class WindowTests(WindowCase):
    def test_transparent_surfaces_and_pinned_layer(self):
        from codex_monitor.ui.style import MASK

        d, b = self.d, self.m.top_bar
        self.m.motion = False
        for theme in ('glass', 'paper', 'journal', 'glass'):
            d.preference('theme', theme)
            self.pump()
            for window, canvas in (
                (b.window, b.strip),
                (b.popup, b.canvas),
                (d.handle, d.tab),
                (d.preview_window, d.preview_canvas),
            ):
                self.assertEqual(str(window.attributes('-transparentcolor')), MASK)
                self.assertEqual(str(window.cget('bg')), MASK)
                self.assertEqual(str(canvas.cget('bg')), MASK)
        self.m.topmost = False
        d.apply_layer()
        for pinned in (True, False):
            d.toggle_pin()
            self.pump()
            self.assertEqual(self.m.pin.get(), pinned)
            self.assertFalse(d.panel.attributes('-topmost'))
            self.assertFalse(self.m.topmost)

    def test_docking_pin_and_reversal(self):
        d = self.d
        self.assertFalse(self.m.window.winfo_ismapped())
        self.assertEqual(d.rail.winfo_x(), 0)
        with patch.object(windows, 'foreground_is_external', return_value=True):
            d.toggle_pin()
            self.m.minimize_if_inactive()
            self.assertEqual(d.mode, 'panel')
            d.toggle_pin()
            self.m.minimize_if_inactive()
            self.assertGreater(len(self.pump()), 3)
        self.assertTrue(d.handle.winfo_ismapped())
        d.tab.event_generate('<Button-1>', x=5, y=15)
        self.assertGreater(len(self.pump()), 3)
        d.tuck()
        d.show()
        self.pump()
        self.assertEqual(d.panel.winfo_width(), d.full)
        d.swap()
        self.assertGreater(len(self.pump()), 4)
        self.assertEqual(d.rail.winfo_x(), d.w)
        self.assertEqual(json.loads(self.m.config_path.read_text(encoding='utf-8'))['edge'], 'left')
        d.rail.event_generate(
            '<Button-1>',
            x=8,
            y=round(next(y for y, fn in d.rail_actions if fn.__defaults__ == ('收起',)) * d.scale),
        )
        self.pump()
        self.assertEqual(d.mode, 'edge')

    def test_center_and_recent(self):
        d = self.d
        self.assertEqual(d.report.ranking[0], ('0', None))
        self.assertGreater(d.report.peak, d.report.groups['0', None].total)
        d.change(group=True)
        self.assertEqual(d.report.ranking[0], ('0', '0'))
        day = d.days[1]
        d.c.event_generate('<Button-1>', x=round(92 * d.scale), y=round(395 * d.scale))
        self.pump()
        self.assertEqual(d.days[3], day)
        self.assertEqual(d.period, '日')
        d.change(shift=1)
        self.assertEqual(d.days[3], day + timedelta(days=1))
        d.pick_day(date.today())
        self.pump()
        self.assertEqual(d.days[3], date.today())
        self.assertEqual(d.offset, 0)

    def test_outer_edge_moves_surface_and_internal_edge_clips(self):
        d = self.d
        for outer in (True, False):
            with patch.object(windows, 'outer_edge', return_value=outer):
                for left in (True, False):
                    d.left = left
                    d.geometry()
                    d.position(0.5)
                    self.m.window.update_idletasks()
                    visible = round(d.full * 0.5)
                    self.assertEqual(d.panel.winfo_width(), d.full if outer else visible)
                    edge = d.panel.winfo_x() + (d.panel.winfo_width() if left else 0)
                    self.assertEqual(edge, d.area[0] + visible if left else d.area[2] - visible)
                    self.assertEqual(d.panel.winfo_y(), d.area[1])
                    self.assertEqual(d.panel.winfo_height(), d.area[3] - d.area[1])
                    d.position(1)
                    self.m.window.update_idletasks()
                    self.assertEqual(d.panel.winfo_width(), d.full)

    def test_independent_startup_switches(self):
        d, m = self.d, self.m
        m.motion = False

        def drain():
            deadline = time.monotonic() + 3
            while m.startup_busy:
                self.assertLess(time.monotonic(), deadline)
                m.refresh()
                self.pump()

        with (
            patch.object(startup, 'startup_state', side_effect=lambda root, key: key == 'windows'),
            patch.object(startup, 'set_startup', side_effect=lambda value, root, key: value) as change,
        ):
            d.settings()
            drain()
            self.assertEqual(m.startup, {'windows': True, 'codex': False})
            for zoom in (75, 100, 125, 150, 175):
                m.zoom = zoom
                d.geometry()
                d.draw()
                labels = {
                    d.c.itemcget(i, 'text'): d.c.bbox(i) for i in d.c.find_all() if d.c.type(i) == 'text'
                }
                for name in ('登录 Windows 时启动', '打开 Codex 时启动'):
                    self.assertLess(labels[name][2], 350 * d.scale)
                self.assertLess(labels['登录 Windows 时启动'][3], labels['打开 Codex 时启动'][1])
                self.assertLess(labels['打开 Codex 时启动'][3], labels['网络采集'][1])
            self.tap(380, 209)
            drain()
            change.assert_called_once_with(True, m.root_path, 'codex')
            self.assertEqual(m.startup, {'windows': True, 'codex': True})
            self.tap(380, 169)
            drain()
            change.assert_called_with(False, m.root_path, 'windows')
            self.assertEqual(m.startup, {'windows': False, 'codex': True})
            self.tap(380, 209)
            drain()
            self.assertEqual(m.startup, {'windows': False, 'codex': False})
            self.assertFalse(m.network.authorize.called)

    def test_restart_from_settings_and_launch_failure(self):
        m, d = self.m, self.d
        m.motion = False
        d.settings()
        d.choose(settings_tab=3)
        self.pump()
        m.config['robot_minimum'] = 4
        with patch.object(windows, 'launch_replacement') as launch, patch.object(m, 'exit') as stop:
            d.choose(settings_tab=1)
            self.pump()
            d.jump_to(1)
            self.pump()
            self.assertGreater(d.c.canvasy(0), 56 * d.scale)
            self.assertFalse(hasattr(d, 'settings_bar'))
            d.jump_to(0)

            def press(x):
                self.tap(x, 28)

            press(245)
            self.assertEqual(d.pending_power, '重启')
            launch.assert_not_called()
            press(355)
            stop.assert_not_called()
            press(355)
            stop.assert_called_once()
            stop.reset_mock()
            press(245)
            launch.assert_not_called()
            press(245)
            launch.assert_called_once_with(m.root_path)
            stop.assert_called_once_with()
            self.assertEqual(json.loads(m.config_path.read_text('utf8'))['robot_minimum'], 4)
            stop.reset_mock()
            launch.side_effect = OSError
            with patch('tkinter.messagebox.showerror') as error, self.assertLogs(level='ERROR'):
                m.restart()
                error.assert_called_once()
            stop.assert_not_called()
            self.assertTrue(m.running)

    def test_edge_hover_and_expiry(self):
        d = self.d
        now = time.time()
        self.m.engine.limits = {300: (now, 35, now + 250), 10080: (now - 500, 23, now - 1)}
        d.tuck()
        self.pump()
        d.tab.event_generate('<Enter>')
        self.m.window.after(230, self.m.window.quit)
        self.m.window.mainloop()
        self.assertTrue(d.hovered)
        labels = [
            d.preview_canvas.itemcget(i, 'text')
            for i in d.preview_canvas.find_all()
            if d.preview_canvas.type(i) == 'text'
        ]
        self.assertIn('35%', labels)
        self.assertNotIn('23%', labels)
        d.tab.event_generate('<Leave>')
        self.pump()
        self.assertFalse(d.hovered)

    def test_reverse_card_and_reopen_during_close(self):
        d = self.d
        d.tuck()
        self.pump()
        for side in (False, True):
            d.left = side
            d.show_usage()
            self.pump()
            self.assertEqual(d.card_amount, 1)
            self.assertTrue(d.preview_window.winfo_ismapped())
            self.assertTrue(d.preview_canvas.find_withtag('card'))
            self.assertEqual(d.handle.winfo_width(), round(26 * self.m.dpi_scale))
            tab, card = d.tab, d.preview_canvas
            self.assertEqual(tab.winfo_rooty(), card.winfo_rooty())
            a, b = (tab, card) if side else (card, tab)
            self.assertEqual(a.winfo_rootx() + a.winfo_width(), b.winfo_rootx())
            self.assertEqual(tab.coords('join'), [0, 0, tab.winfo_width(), tab.winfo_height()])
            x0, y0, x1, y1 = card.coords('seam')
            self.assertEqual((y0, y1), (0, card.winfo_height()))
            self.assertEqual(x0 if side else x1, 0 if side else card.winfo_width())
            d.hover_leave(object())
            d.hover_enter()
            self.pump()
            self.assertTrue(d.hovered)
            d.hover_leave()
            d.hover_enter()
            self.pump()
            self.assertEqual(d.card_amount, 1)
            d.hover_leave()
            self.pump()
            self.assertFalse(d.tab.find_withtag('join'))
            self.assertFalse(d.preview_canvas.find_all())
            self.assertFalse(d.preview_window.winfo_ismapped())
        d.show()
        self.m.window.after(60, d.tuck)
        self.m.window.after(110, d.show)
        self.pump()
        self.assertEqual(d.open_amount, 1)
        self.assertFalse(d.handle.winfo_ismapped())
        self.assertEqual(d.panel.winfo_width(), d.full)
