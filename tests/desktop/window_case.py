import os
import queue
import tempfile
import threading
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from codex_monitor.platform import startup, windows
from codex_monitor.ui.monitor import Monitor


@unittest.skipUnless(os.name == 'nt', 'Windows desktop controls')
class WindowCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / 'config').mkdir()
        now = time.time()
        self.calls = []
        self.threads = {}
        for i in range(24):
            key = str(i)
            at = now - i * 86400
            call = dict(
                id='c' + key,
                thread=key,
                turn=key,
                root=key,
                time=at,
                usage=dict(input_tokens=100 + i, output_tokens=25),
            )
            turn = dict(
                id=key,
                root=key,
                thread=key,
                start=at - 8,
                end=at,
                elapsed=8,
                progress=at,
                status='回答完毕',
                calls=[call],
                input=100 + i,
                output=25,
                agent_turns=[dict(thread=key, start=at - 8, end=at, status='已完成')],
                tools=[],
                all_items=[],
            )
            self.calls.append(call)
            self.threads[key] = dict(title='项目 ' + key, turns=[turn], last=at)
        engine = Mock(
            lock=threading.Lock(),
            usage_data=(self.calls, self.threads, {}),
            get=Mock(return_value=self.threads),
            health='采集正常',
        )
        network = Mock(
            status='采集中',
            active=True,
            sent_rate=None,
            received_rate=None,
            read_coverage=Mock(return_value='无明细'),
            last=None,
            backlog=[],
            tasks=[],
        )
        # Exercise real Tk layouts and timers without displaying a test app.
        wm = tk.Wm.attributes

        def invisible(widget, *args):
            if len(args) == 2 and args[0] == '-alpha':
                return wm(widget, '-alpha', 0)
            return wm(widget, *args)

        for item in (
            patch.object(tk.Wm, 'attributes', invisible),
            patch.object(tk.Misc, 'focus_force'),
            patch.object(windows, 'foreground_is_external', return_value=False),
            patch.object(startup, 'startup_state', return_value=False),
            patch.object(Monitor, 'create_tray', return_value=Mock()),
        ):
            item.start()
            self.addCleanup(item.stop)
        self.m = Monitor(root, engine, network, Mock(messages=queue.Queue()))
        self.d = self.m.drawer
        # One update() may process several Configure events under load.
        self.positions = set()
        self.d.panel.bind(
            '<Configure>',
            lambda e: self.positions.add((e.x, e.width)) if e.widget == self.d.panel else None,
            add='+',
        )
        self.errors = []
        self.m.window.report_callback_exception = lambda kind, value, tb: self.errors.append(
            ''.join(__import__('traceback').format_exception(kind, value, tb))
        )
        self.addCleanup(self.close)
        self.pump()

    def pump(self):
        end = time.monotonic() + 3
        self.positions.clear()
        while True:
            self.m.window.update()
            self.positions.add((self.d.panel.winfo_x(), self.d.panel.winfo_width()))
            if not self.d.animations and self.d.leave_timer is None:
                break
            self.assertLess(time.monotonic(), end)
            time.sleep(0.006)
        self.assertFalse(self.errors)
        return self.positions.copy()

    def close(self):
        self.m.running = False
        if self.m.gc_timer is not None:
            self.m.end_motion()
        for name in list(self.d.animations):
            self.d.cancel(name)
        for timer in self.m.window.tk.call('after', 'info'):
            # Cancel the timer only. Its owning widget releases the command
            # during destroy(), including pending panel asset preparation.
            self.m.window.tk.call('after', 'cancel', timer)
        self.m.window.destroy()

    def tap(self, x, y):
        d = self.d
        e = Mock(widget=d.c, x=round(x * d.scale), y=round(y * d.scale - d.c.canvasy(0)))
        self.assertIsNotNone(d.target(e))
        d.motion(e)
        self.assertFalse(d.c.find_withtag('hover'))
        d.click(e)
