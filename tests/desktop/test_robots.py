import json
import time
from unittest.mock import Mock, patch

from codex_monitor.platform import windows

from .window_case import WindowCase


class RobotsTests(WindowCase):
    def test_companion_refresh_hover_wheel_and_setting(self):
        d, m = self.d, self.m
        m.motion = False
        u = m.dpi_scale
        self.threads['0']['turns'][0].update(end=None, status='正在处理')
        self.threads['1']['turns'][0].update(end=None, status='正在处理')
        self.threads['1'].update(runtime=dict(turn='1', pending={'q': ['question', True]}))
        d.tuck()
        self.pump()
        self.assertEqual((d.handle.winfo_width(), d.handle.winfo_height()), (round(26 * u), round(108 * u)))
        self.assertTrue(d.tab.find_withtag('companion'))
        self.assertEqual(d.notice.face, 'question')
        d.show_usage()
        self.pump()
        self.assertEqual(d.handle.winfo_height(), d.preview_window.winfo_height())
        self.assertEqual(d.tab.coords('join')[3], d.preview_window.winfo_height())
        self.assertEqual(d.preview_window.winfo_height(), round(108 * u) + round(50 * u))
        labels = [
            d.preview_canvas.itemcget(i, 'text')
            for i in d.preview_canvas.find_all()
            if d.preview_canvas.type(i) == 'text'
        ]
        self.assertIn('等待用户回答', labels)
        self.assertIn('项目 1', labels)
        d.tab.event_generate('<MouseWheel>', delta=-120)
        self.assertEqual(d.notice.thread, '0')
        d.preview_canvas.event_generate('<Button-1>', x=round(54 * u), y=round(21 * u))
        self.pump()
        self.assertEqual((d.page, d.active_turn), ('task', '0'))
        d.swap()
        d.tuck()
        self.pump()
        self.assertEqual(d.handle.winfo_height(), round(108 * u))
        self.threads['1']['runtime'].update(pending={}, status='正在重连')
        d.refresh()
        self.assertEqual(d.notice.face, 'retry')
        self.threads['1']['turns'][0].update(end=time.time(), status='网络错误')
        d.refresh()
        self.assertEqual(d.notice.face, 'offline')
        d.show()
        d.settings()
        d.choose(settings_tab=1)
        d.click(Mock(widget=d.c, x=round(360 * d.scale), y=round(628 * d.scale)))
        self.assertFalse(json.loads(m.config_path.read_text(encoding='utf-8'))['chat_status'])
        d.tuck()
        d.show_usage()
        self.pump()
        self.assertFalse(d.tab.find_withtag('companion'))
        self.assertEqual(d.handle.winfo_height(), round(108 * u))
        self.assertIsNone(d.notice)

    def test_top_status_independent_of_tray_edge_and_drawer_settings(self):
        d, m = self.d, self.m
        b = m.top_bar
        m.motion = False
        self.threads['0']['turns'][0].update(end=None, status='正在处理')
        d.preference('chat_status', False)
        d.preference('hover_preview', False)
        d.tuck()
        self.pump()
        self.assertFalse(d.notice)
        self.assertTrue(b.window.winfo_ismapped())
        self.assertTrue(b.window.attributes('-topmost'))
        d.handle.withdraw()
        d.mode = 'hidden'
        m.refresh()
        self.pump()
        self.assertFalse(d.panel.winfo_ismapped() or d.handle.winfo_ismapped())
        self.assertTrue(b.window.winfo_ismapped())
        self.assertEqual(b.rows[0].notice.face, 'busy')
        left, top, right, _ = windows.work_area(b.window)
        self.assertEqual(b.window.winfo_rooty(), top)
        self.assertAlmostEqual(
            b.window.winfo_rootx() + b.window.winfo_width() / 2, (left + right) / 2, delta=1
        )
        d.show()
        d.settings()
        d.choose(settings_tab=3)
        for enabled in (False, True):
            self.tap(378, 131)
            self.pump()
            self.assertEqual(json.loads(m.config_path.read_text(encoding='utf-8'))['top_status'], enabled)
            self.assertEqual(b.window.winfo_ismapped(), enabled)
            self.assertFalse(m.config['chat_status'])

    def test_top_hover_scroll_click_and_idle(self):
        d, m = self.d, self.m
        b = m.top_bar
        m.motion = False
        for i in range(10):
            self.threads[str(i)]['turns'][0].update(end=None, status='正在处理')
        self.threads['0']['title'] = '长标题和换行\n' * 40
        d.tuck()
        b.refresh()
        self.pump()
        compact = b.window.winfo_width()
        b.strip.event_generate('<Motion>', x=compact // 2, y=b.pixels // 2)
        m.window.after(215, m.window.quit)
        m.window.mainloop()
        self.pump()
        self.assertTrue(b.expanded)
        self.assertEqual(len(b.rows), 10)
        self.assertLess(b.popup.winfo_width(), compact)
        self.assertFalse(d.panel.winfo_ismapped())

        def labels():
            return [b.canvas.itemcget(i, 'text') for i in b.canvas.find_all() if b.canvas.type(i) == 'text']

        self.assertTrue(any('长标题' in text and text.endswith('…') for text in labels()))
        for _ in range(12):
            b.canvas.event_generate('<MouseWheel>', delta=-120)
        self.assertIn('项目 9', labels())
        self.assertEqual(b.offset, len(b.rows) - b.limit)
        self.assertTrue(any('长标题' in text for text in labels()))
        self.assertEqual(b.links[0][2].notice.thread, b.selected.key[0])
        with patch('codex_monitor.ui.topbar.open_thread', return_value=True) as launch:
            b.canvas.event_generate(
                '<Button-1>', x=round(275 * b.scale), y=round((b.links[-1][0] + 16) * b.scale)
            )
            self.pump()
            launch.assert_called_once_with('9')
        self.assertFalse(b.expanded)
        for i in range(10):
            self.threads[str(i)]['turns'][0].update(end=time.time() - 120, status='回答完毕')
        b.expand()
        self.pump()
        self.assertIn('空闲', labels())
        self.assertEqual(len(labels()), 2)
        self.assertFalse(b.links)
        b.canvas.event_generate('<Leave>')
        m.window.after(315, m.window.quit)
        m.window.mainloop()
        self.assertFalse(b.expanded)
        self.assertFalse(b.popup.winfo_ismapped())
        self.assertTrue(b.window.winfo_ismapped())

    def test_robot_samples_do_not_change_tasks_and_stop_on_navigation(self):
        from codex_monitor.ui.pages.robot_preview import GROUPS, SAMPLES

        d, b = self.d, self.m.top_bar
        self.m.motion = False
        d.settings()
        d.choose(settings_tab=3)
        tasks = [bot.key for bot in b.fleet.bots]
        d.robot_detail('动作预览')
        self.assertEqual(d.robot_sample, 'jump')
        self.assertCountEqual(SAMPLES, [k for group in GROUPS.values() for k in group])
        for i, group in enumerate(GROUPS.values()):
            self.tap(65 + i * 95, 482)
            self.assertEqual(d.robot_sample, group[0])
            last = len(group) - 1
            self.tap(80 + last % 3 * 129, 534 + last // 3 * 45)
            self.assertEqual(d.robot_sample, group[-1])
        for pose in SAMPLES:
            d.choose(robot_sample=pose)
            self.pump()
            self.assertTrue(d.c.find_withtag('robot-demo'))
            self.assertIsNotNone(d.sample_timer)
        self.assertEqual([bot.key for bot in b.fleet.bots], tasks)
        d.choose(settings_tab=0)
        self.assertIsNone(d.sample_timer)
        self.assertIsNone(d.robot_sample)

    def test_robot_pool_and_scene_controls(self):
        d, b = self.d, self.m.top_bar
        self.m.motion = False
        d.settings()
        d.choose(settings_tab=3)
        self.pump()

        def click(x, y):
            d.click(Mock(widget=d.c, x=round(x * d.scale), y=round(y * d.scale)))
            self.pump()

        click(375, 345)
        self.pump()
        self.assertEqual(len(b.fleet.bots), 6)
        d.robot_detail('行走设置')
        click(366, 302)
        self.assertEqual(self.m.config['robot_idle_jump'], 35)
        d.back()
        d.robot_detail('动作与互动')
        d.select_mode('自定义')
        d.editors['five'][2](20)
        self.assertEqual(sum(d.draft['pair'].values()), 68)
        d.editors['five'][2](101)
        self.assertEqual(d.draft['pair']['five'], 52)
        d.editors['five'][2](20)
        with patch.object(self.m, 'save', side_effect=OSError('disk full')), self.assertLogs(level='ERROR'):
            self.assertFalse(d.save_custom())
            self.assertIn('已保留修改', d.toast.cget('text'))
            self.assertEqual(d.draft['pair']['five'], 20)
        self.tap(360, 130)
        self.assertEqual(d.subpage, '动作预览')
        d.back()
        self.assertEqual(d.subpage, '动作与互动')
        self.assertEqual(d.draft['pair']['five'], 20)
        dot, box, set_value = d.editors['five']
        y = d.c.coords(dot)[1] / d.scale + 8
        self.tap(119, y)
        d.drag_rate(Mock(x=round(104 * d.scale)))
        self.assertEqual(d.draft['pair']['five'], 0)
        self.tap(385, y)
        self.assertEqual(d.draft['pair']['five'], 1)
        set_value(20)
        save = next(
            i for i in d.c.find_all() if d.c.type(i) == 'text' and d.c.itemcget(i, 'text') == '保存自定义'
        )
        self.tap(330, d.c.coords(save)[1] / d.scale)
        self.assertIn('保存成功', d.toast.cget('text'))
        d.select_mode('安静')
        d.select_mode('自定义')
        self.assertEqual(d.draft['pair']['five'], 20)
        d.back()
        cfg = json.loads(self.m.config_path.read_text('utf8'))
        self.assertEqual(cfg['robot_idle_rates_pair']['five'], 20)
        self.assertEqual(cfg['robot_idle_jump'], 35)
        self.assertEqual(cfg['robot_minimum'], 6)
        a, c = b.fleet.bots[:2]
        a.pinned = c.pinned = True
        a.x, c.x = 80, 220
        b.remember()
        saved = json.loads(self.m.config_path.read_text('utf8'))
        self.assertEqual(saved['robot_homes'][:2], [round(n / b.fleet.width, 6) for n in (80, 220)])

    def test_change_skin_only_in_settings(self):
        d, b = self.d, self.m.top_bar
        self.m.motion = False
        d.settings()
        d.choose(settings_tab=3)
        d.preference('robot_minimum', 3)
        a, second, third = b.fleet.bots
        self.pump()

        def click(x, y):
            d.click(Mock(widget=d.c, x=round(x * d.scale), y=round(y * d.scale)))
            self.pump()

        d.robot_detail('单独换装')
        self.assertTrue(d.wardrobe_open)
        click(250, 347)
        self.assertEqual(second.skin, 'mint')
        d.back()
        d.pick_skin(None)
        d.robot_detail('单独换装')
        self.assertTrue(self.m.config['robot_shuffle'])
        self.assertEqual(second.skin, 'mint')
        b.selected = third
        b.expand()
        labels = [b.canvas.itemcget(i, 'text') for i in b.canvas.find_all() if b.canvas.type(i) == 'text']
        self.assertTrue(any('#3' in label for label in labels))
        self.assertFalse(any(label in labels for label in ('跟随', '薄荷', '随机', '详情', '自由漫游')))
        b.collapse()
        click(310, 403)
        self.assertEqual(third.skin, 'sun')
        self.assertEqual(second.skin, 'mint')
        saved = json.loads(self.m.config_path.read_text('utf8'))
        self.assertEqual(saved['robot_outfits'], {'2': 'mint', '3': 'sun'})
        from codex_monitor.robots.fleet import Fleet

        restored = Fleet(saved, 900, 32)
        self.assertEqual([bot.skin for bot in restored.bots[1:]], ['mint', 'sun'])
        b.collapse()
        click(300, 232)
        self.assertFalse(self.m.config.get('robot_outfits'))

    def test_robot_selection_settings_and_protocol(self):
        d, b = self.d, self.m.top_bar
        self.m.motion = False
        d.settings()
        d.choose(settings_tab=3)
        for side in ('bottom', 'top'):
            d.preference('robot_side', side)
            b.expand()
            self.pump()
            _, top, _, bottom = windows.work_area(b.window)
            if side == 'bottom':
                self.assertEqual(b.window.winfo_rooty() + b.band, bottom)
                self.assertEqual(b.popup.winfo_rooty() + b.popup.winfo_height(), bottom - b.dock)
            else:
                self.assertEqual(b.window.winfo_rooty(), top)
                self.assertEqual(b.popup.winfo_rooty(), top + b.dock)
            b.collapse()
        for skin in ('sun', 'mint', 'pearl'):
            d.preference('robot_skin', skin)
            self.pump()
            self.assertEqual(b.skin, skin)
            self.assertEqual(len(d.skin_images), 3)
        for i in ('0', '1'):
            self.threads[i]['turns'][0].update(end=None, status='正在处理')
        b.refresh()
        b.selected = b.fleet.bots[-1]
        b.expand()
        self.assertEqual(b.rows[0].notice.thread, b.selected.key[0])
        with patch('codex_monitor.ui.topbar.open_thread', return_value=True) as launch:
            key = b.rows[1].notice.thread
            b.click(Mock(x=110 * b.scale, y=145 * b.scale))
            launch.assert_called_once_with(key)
            self.assertFalse(b.expanded)
        b.expand()
        with patch('codex_monitor.ui.topbar.open_thread', return_value=False) as launch:
            b.click(Mock(x=110 * b.scale, y=55 * b.scale))
            launch.assert_called_once_with(b.selected.key[0])
        self.assertIn('无法打开', b.failure)
        self.assertTrue(b.expanded)
