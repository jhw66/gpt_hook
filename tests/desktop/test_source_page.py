import json
import time
from unittest.mock import Mock, patch

from codex_monitor.sources import Sources

from .window_case import WindowCase


class SourcePageTests(WindowCase):
    def setUp(self):
        super().setUp()
        self.m.motion = False
        self.d.account = self.m.account = Mock(sources=Sources(), view=({}, {}, {}), busy=False)
        self.paths = (
            'C:\\Program Files\\WindowsApps\\' + 'Codex_' * 18 + '\\resources\\codex.exe',
            r'C:\Users\Test\.codex',
            '已找到会话日志',
            '已检测到登录凭据，在线状态待验证',
        )
        probe = patch('codex_monitor.ui.pages.sources.inspect_sources', return_value=self.paths)
        self.probe = probe.start()
        self.addCleanup(probe.stop)

    def labels(self):
        c = self.d.c
        return {c.itemcget(i, 'text'): c.coords(i) for i in c.find_all() if c.type(i) == 'text'}

    def press(self, label):
        x, y = self.labels()[label]
        self.tap(x / self.d.scale, y / self.d.scale)

    def wait_result(self):
        end = time.monotonic() + 3
        while self.d.source_page.pending:
            self.pump()
            time.sleep(0.01)
            self.assertLess(time.monotonic(), end)

    def test_unavailable_logs_show_setup_instead_of_zero(self):
        self.m.engine.usage_data = ([], {}, {})
        self.m.engine.empty_reason = '未找到 Codex 数据目录'
        self.d.refresh(True)
        self.d.navigate('home')
        self.pump()
        self.assertIn('未找到 Codex 数据目录', self.labels())
        self.assertNotIn('0', self.labels())
        with patch.object(self.m, 'open_sources') as setup:
            self.d.sync_now()
            setup.assert_called_once()
            self.m.account.wake.set.assert_not_called()

    def test_first_display_is_persisted_even_before_skip(self):
        children = self.m.window.winfo_children()
        origin = self.d.page
        self.m.welcome()
        self.assertEqual(self.d.page, 'sources')
        self.assertIn('欢迎使用刻度', self.labels())
        self.assertEqual(children, self.m.window.winfo_children())
        saved = json.loads(self.m.config_path.read_text(encoding='utf8'))
        self.assertTrue(saved['sources_seen'])
        self.press('跳过')
        self.assertEqual(self.d.page, origin)
        self.assertFalse((self.m.root_path / 'config/sources.json').exists())
        self.m.config = saved
        self.m.welcome()
        self.assertEqual(self.d.page, origin)
        self.d.navigate('settings')
        self.press('配置数据源  ›')
        self.assertIn('数据源与环境', self.labels())
        self.press('返回')
        self.assertEqual(self.d.page, 'settings')

    def test_existing_configuration_and_trial_skip_welcome(self):
        self.m.update_trial = True
        self.m.welcome()
        self.assertNotEqual(self.d.page, 'sources')
        self.m.update_trial = False
        Sources().save(self.m.root_path)
        self.m.welcome()
        self.assertNotEqual(self.d.page, 'sources')

    def test_rail_navigation_does_not_replay_welcome(self):
        self.m.welcome()
        self.d.navigate('settings')
        self.assertNotIn('sources', [page for page, *_ in self.d.history])

    def test_missing_codex_accepts_local_defaults_without_restart(self):
        self.probe.return_value = (
            '未找到 codex.exe，请安装或手动选择',
            self.paths[1],
            '未找到 Codex 数据目录',
            '无法检查登录状态',
        )
        self.m.welcome()
        self.wait_result()
        self.assertIn('未安装 Codex 也能使用网络工具和桌面机器人。', self.labels())
        with patch.object(self.m, 'restart') as restart:
            self.press('使用默认设置')
            restart.assert_not_called()
        self.assertTrue((self.m.root_path / 'config/sources.json').exists())
        self.assertEqual(Sources.load(self.m.root_path), Sources())

    def test_picker_reset_and_save(self):
        self.m.config['watch'] = '0'
        self.d.navigate('settings')
        self.m.open_sources()
        page = self.d.source_page
        folder = self.m.root_path / 'my codex'
        (folder / 'sessions').mkdir(parents=True)
        folder = folder.resolve()
        with patch('tkinter.filedialog.askdirectory', return_value=str(folder)):
            self.tap(379, 106)
        self.assertFalse(self.d.modal)
        self.assertEqual(page.draft.directory, str(folder))
        self.press('恢复自动')
        self.assertFalse(page.draft.directory)
        page.set_path('directory', str(folder))
        self.press('账户在线同步')
        self.d.draw()
        with patch.object(self.m, 'restart') as restart:
            self.press('保存并重启刻度')
            restart.assert_called_once()
        self.assertEqual(Sources.load(self.m.root_path), Sources(directory=str(folder), online=True))

    def test_invalid_program_does_not_restart_or_save(self):
        self.m.open_sources()
        with patch('tkinter.filedialog.askopenfilename', return_value=str(self.m.root_path / 'unknown.exe')):
            self.tap(379, 212)
        with patch.object(self.m, 'restart') as restart:
            self.press('保存并重启刻度')
            restart.assert_not_called()
        self.assertIn('请选择可访问的 codex.exe 文件', self.labels())
        self.assertFalse((self.m.root_path / 'config/sources.json').exists())

    def test_long_paths_and_status_fit_drawer(self):
        self.m.open_sources()
        self.wait_result()
        for zoom in (75, 100, 175):
            self.m.zoom = zoom
            self.d.geometry()
            self.d.refresh(True)
            self.assertTrue(any(x.endswith('codex.exe') and '…' in x for x in self.labels()))
            self.press('展开')
            self.assertIn(self.paths[0], self.labels())
            self.assertIn(self.paths[-1], self.labels())
            c = self.d.c
            for item in c.find_all():
                if c.type(item) == 'text':
                    left, _, right, _ = c.bbox(item)
                    self.assertGreaterEqual(left, 0)
                    self.assertLessEqual(right, self.d.w)
            self.press('收起')
