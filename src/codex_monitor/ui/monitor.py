"""Lifecycle, background services and preferences for the single usage drawer."""

import gc
import json
import logging
import queue
import sqlite3
import sys
import threading
import time
import tkinter as tk

import pystray
from PIL import ImageTk

from codex_monitor import __version__
from codex_monitor.brand import APP_NAME, emblem
from codex_monitor.platform import startup, windows
from codex_monitor.ui import controls
from codex_monitor.ui.drawer.panel import Drawer
from codex_monitor.ui.pages.sources import SourcePage
from codex_monitor.ui.topbar import TopBar
from codex_monitor.updates.service import Updates


class Monitor:
    def __init__(self, root, engine, network, instance, autostart=False, account=None):
        self.account = account
        self.root_path = root
        self.update_trial = getattr(sys, 'frozen', False) and '--update-trial' in sys.argv
        self.engine = engine
        self.network = network
        self.instance = instance
        self.events = queue.Queue()
        self.running = True
        self.config_path = root / 'config' / 'settings.json'
        try:
            values = json.loads(self.config_path.read_text(encoding='utf-8-sig'))
            self.config = values if isinstance(values, dict) else {}
        except (OSError, ValueError):
            self.config = {}
        self.window = tk.Tk()
        self.window.withdraw()
        self.window.title(APP_NAME)
        self.app_icon = ImageTk.PhotoImage(emblem(), master=self.window)
        self.window.iconphoto(True, self.app_icon)
        self.style = controls.initialize(self.window)
        self.window.report_callback_exception = self.callback_error
        self.dpi_scale = self.window.winfo_fpixels('1i') / 96
        self.zoom = self.config.get('zoom', 100)
        if self.zoom not in range(75, 176, 25):
            self.zoom = 100
        hidden = self.config.get('hidden_tools')
        if not isinstance(hidden, list):
            hidden = ['专注', '同步']
            self.config['hidden_tools'] = hidden
        # Migrate the former opt-in topmost shortcut once. Future opt-outs persist.
        if not self.config.get('independent_layers'):
            hidden = [k for k in hidden if k != '置顶']
            self.config.update(hidden_tools=hidden, independent_layers=True, topmost=True)
        self.pin = tk.BooleanVar(self.window, value='固定' not in hidden and self.config.get('pinned', False))
        self.topmost = '置顶' not in hidden and self.config.get('topmost', True)
        self.motion = self.config.get('motion', True)
        self.startup = {'windows': None, 'codex': None}
        self.startup_busy = {}
        self.focus_timer = None
        self.flow_pending = False
        self.flow_results = queue.SimpleQueue()
        self.flow_cache = {}
        self.gc_timer = None
        self.gc_threshold = None
        self.interactive_until = 0
        self.network.auto_request = self.config.get('auto_network') is True
        self.network.start()
        if account:
            account.worker.start()
        self.deadline = None
        self.quiet = self.tray_only = False
        self.updates = Updates(self)
        self.drawer = Drawer(self)
        self.top_bar = TopBar(self)
        self.drawer.panel.bind('<FocusOut>', self.check_focus_later, add='+')
        self.tray = self.create_tray()
        try:
            self.tray.run_detached()
        except Exception:
            logging.exception('Tray unavailable')
            self.tray = None
        if not autostart or not self.tray:
            self.drawer.show()
            self.welcome()
        self.window.after(400, self.refresh)

    def welcome(self):
        if not self.account or self.update_trial or self.config.get('sources_seen'):
            return
        if not (self.root_path / 'config/sources.json').exists():
            self.open_sources(first=True)

    def open_sources(self, first=False):
        if self.drawer.page == 'sources':
            return
        self.drawer.source_page = SourcePage(self.drawer, first)
        self.drawer.source_page.detect(redraw=False)
        self.drawer.navigate('sources')
        if self.drawer.page != 'sources':
            return
        # Remember presentation separately from consent and path overrides.
        if not self.config.get('sources_seen'):
            self.config['sources_seen'] = True
            try:
                self.save()
            except OSError:
                logging.exception('Cannot persist source onboarding state')
                self.drawer.feedback('无法保存引导状态，请检查配置目录权限', False)

    @staticmethod
    def callback_error(kind, value, tb):
        logging.error('Window callback failed', exc_info=(kind, value, tb))

    @property
    def scale(self):
        return self.dpi_scale * self.zoom / 100

    def change_zoom(self, step):
        zoom = max(75, min(175, self.zoom + step)) if step else 100
        if self.zoom != zoom:
            self.zoom = zoom
            self.save()
            self.drawer.geometry()
            self.drawer.draw()

    def check_focus_later(self, event=None):
        if self.focus_timer:
            self.window.after_cancel(self.focus_timer)
        self.focus_timer = self.window.after(self.config.get('blur_delay', 160), self.minimize_if_inactive)

    def begin_motion(self):
        # Generation 2 traverses all the retained history. Keep younger
        # collections enabled and restore the original policy after a gesture.
        now = time.monotonic()
        self.interactive_until = now + 0.70
        if self.gc_timer is None:
            self.gc_threshold = gc.get_threshold()
            self.gc_deadline = now + 8
            gc.set_threshold(*self.gc_threshold[:2], max(100000, self.gc_threshold[2]))
            self.gc_timer = self.window.after(710, self.end_motion)

    def end_motion(self):
        remaining = min(self.gc_deadline, self.interactive_until) - time.monotonic()
        if self.running and remaining > 0:
            self.gc_timer = self.window.after(max(1, int(remaining * 1000)), self.end_motion)
        else:
            gc.set_threshold(*self.gc_threshold)
            self.gc_timer = self.gc_threshold = None

    def minimize_if_inactive(self):
        self.focus_timer = None
        if (
            self.running
            and not getattr(self.drawer, 'modal', False)
            and self.drawer.mode == 'panel'
            and not self.pin.get()
            and not self.drawer.timer_idle
            and windows.foreground_is_external()
        ):
            self.drawer.tuck()

    def save(self):
        self.config.update(
            zoom=self.zoom,
            pinned=self.pin.get(),
            topmost=self.topmost,
            motion=self.motion,
            edge='left' if self.drawer.left else 'right',
        )
        temp = self.config_path.with_suffix('.tmp')
        temp.write_text(json.dumps(self.config, ensure_ascii=False, indent=2), encoding='utf-8')
        temp.replace(self.config_path)

    def flow_snapshot(self, turn):
        key = (turn['thread'], turn['id'])
        version = (turn.get('network_end'), self.network.last, len(self.network.backlog))
        cached = self.flow_cache.get(key)
        if cached and cached[0] == version:
            return cached[1]
        if not self.flow_pending:
            tasks = self.network.tasks

            def read():
                try:
                    result = self.network.read_coverage(turn, tasks)
                except (OSError, sqlite3.Error):
                    logging.exception('Network history query failed')
                    result = '流量记录暂不可用'
                self.flow_results.put((key, version, result))

            self.flow_pending = True
            threading.Thread(target=read, daemon=True).start()
            self.window.after(50, self.finish_flow)
        return cached[1] if cached else '正在读取本轮流量…'

    def finish_flow(self):
        if not self.running:
            return
        if self.flow_results.empty() or self.drawer.animations:
            self.window.after(50, self.finish_flow)
            return
        key, version, text = self.flow_results.get()
        self.flow_pending = False
        self.flow_cache[key] = (version, text)
        if len(self.flow_cache) > 64:
            del self.flow_cache[next(iter(self.flow_cache))]
        drawer = self.drawer
        if drawer.mode == 'panel' and drawer.page == 'task' and drawer.section == '概览':
            drawer.draw()

    def startup_task(self, source, enabled=None):
        if source in self.startup_busy:
            return
        self.startup_busy[source] = '查询中' if enabled is None else '更新中'

        def task():
            try:
                actual = (
                    startup.startup_state(self.root_path, source)
                    if enabled is None
                    else startup.set_startup(enabled, self.root_path, source)
                )
                self.events.put(('startup', source, actual))
            except Exception:
                logging.exception('Startup task failed: %s', source)
                self.events.put(('startup', source, None))

        threading.Thread(target=task, daemon=True).start()

    def create_tray(self):
        return pystray.Icon(
            'CodexUsageMonitor',
            emblem(),
            f'{APP_NAME} v{__version__}',
            menu=pystray.Menu(
                pystray.MenuItem('打开用量侧栏', lambda: self.events.put('show'), default=True),
                pystray.MenuItem('设置', lambda: self.events.put('settings')),
                pystray.MenuItem('更新中心', lambda: self.events.put('updates')),
                pystray.MenuItem('退出', lambda: self.events.put('exit')),
            ),
        )

    def refresh(self):
        if not self.running:
            return
        delay = 1000
        try:
            while not self.instance.messages.empty():
                self.events.put(self.instance.messages.get())
            while not self.events.empty():
                event = self.events.get()
                if isinstance(event, tuple):
                    _, source, actual = event
                    self.startup[source] = actual
                    action = self.startup_busy.pop(source, None)
                    if self.drawer.page == 'settings' and self.drawer.settings_tab == 1:
                        self.drawer.draw()
                        if action == '更新中':
                            label = 'Windows' if source == 'windows' else 'Codex'
                            if actual is None:
                                self.drawer.feedback(label + ' 启动设置失败，请重试', False)
                            else:
                                self.drawer.feedback(label + ' 自动启动已' + ('开启' if actual else '关闭'))
                elif event == 'show':
                    self.drawer.show()
                    self.welcome()
                elif event == 'settings':
                    self.drawer.show()
                    self.drawer.settings()
                elif event == 'updates':
                    self.drawer.show()
                    self.drawer.settings_tab = 5
                    self.drawer.settings()
                    self.drawer.draw()
                elif event == 'network':
                    self.network.authorize()
                elif event == 'exit':
                    self.exit()
                    return
            self.drawer.timer_tick()
            if self.drawer.animations and not getattr(self, 'poll_delayed', False):
                self.poll_delayed = True
                delay = 240
                return
            self.poll_delayed = False
            self.top_bar.refresh()
            self.network.schedule_poll()
            self.network.tasks = [
                turn
                for chat in self.engine.get().values()
                for turn in chat['turns']
                if turn['root'] == turn['id']
            ]
            if self.account:
                self.account.active = self.drawer.mode == 'panel' or any(
                    not t.get('end') and t.get('status') != '状态待确认' for t in self.network.tasks
                )
            self.updates.tick()
            self.drawer.refresh()
            if getattr(self, 'update_trial', False) and self.engine.worker.is_alive():
                from codex_monitor.updates.health import ready

                ready(self.root_path)
                self.update_trial = False
        finally:
            if self.running:
                self.window.after(delay, self.refresh)

    def restart(self):
        if not self.running:
            return
        try:
            self.save()
            windows.launch_replacement(self.root_path)
        except OSError:
            from tkinter import messagebox

            logging.exception('Unable to restart monitor')
            messagebox.showerror(
                '重启失败', '无法保存设置或启动新进程，当前监视器将继续运行。', parent=self.drawer.panel
            )
            return
        self.updates.install_on_exit = False
        self.exit()

    def exit(self, install=True):
        if install and self.updates.install_on_exit:
            self.updates.launch(defer=True)
        self.running = False
        self.top_bar.hide()
        if self.gc_timer is not None:
            self.window.after_cancel(self.gc_timer)
            self.end_motion()
        if self.focus_timer is not None:
            self.window.after_cancel(self.focus_timer)
        self.save()
        self.engine.stop.set()
        self.network.close()
        if self.tray:
            self.tray.stop()
        self.drawer.panel.withdraw()
        self.drawer.handle.withdraw()
        if self.account:
            self.account.close()
        self.engine.worker.join(timeout=10)
        self.instance.close()
        self.window.destroy()

    def run(self):
        self.window.mainloop()
