import time
from pathlib import Path
from unittest.mock import Mock, patch

from .window_case import WindowCase


class CenterTests(WindowCase):
    def test_center_and_reminders(self):
        self.m.motion = False
        u = self.m.updates
        self.assertEqual(u.mode, 'ask')
        self.d.settings()
        self.pump()
        self.tap(362, 75)
        self.assertEqual(self.d.settings_tab, 5)
        u.feed = {'version': '1.1.0', 'notes': '更新说明 ' * 30}
        u.transfer.changed = {'core', 'python', 'launcher'}
        u.values = (5, 10, False)
        for state in ('available', 'loading', 'ready', 'paused', 'error', 'cleaning'):
            u.state = state
            self.d.draw()
            self.pump()
        self.d.navigate('summary')
        self.pump()
        self.tap(120, 86)
        self.assertEqual(self.d.settings_tab, 5)
        self.assertEqual(self.d.page, 'settings')
        self.m.quiet = True
        self.assertFalse(u.badge)
        self.m.quiet = False
        self.m.tray = Mock()
        self.d.mode = 'hidden'
        u.tick()
        u.tick()
        self.m.tray.notify.assert_called_once()
        u.preference('update_later', time.time() + 60)
        self.assertFalse(u.badge)

    def test_local_update_picker_and_online_button(self):
        self.m.motion = False
        u = self.m.updates
        u.enabled = True
        u.check = Mock()
        self.d.settings()
        self.pump()
        self.tap(362, 75)
        self.pump()
        with patch('tkinter.filedialog.askdirectory', side_effect=['', 'D:/build/assets']):
            self.tap(315, 144)
            u.check.assert_not_called()
            self.tap(315, 144)
            u.check.assert_called_once_with(local=Path('D:/build/assets'))
        self.assertFalse(self.d.modal)
        self.tap(315, 182)
        u.check.assert_called_with()

    def test_mode_and_exit(self):
        self.m.motion = False
        u = self.m.updates
        u.state = 'ready'
        u.preference('update_mode', 'exit')
        self.assertTrue(u.install_on_exit)
        u.launch = Mock()
        self.d.tuck()
        self.pump()
        self.assertEqual(self.d.mode, 'edge')
        u.launch.assert_not_called()
        u.preference('update_mode', 'manual')
        self.assertFalse(u.install_on_exit)
