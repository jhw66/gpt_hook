"""One update worker per monitor, independent of page navigation."""

import logging
import os
import queue
import subprocess
import sys
import threading
import time
from urllib.error import HTTPError

from codex_monitor import __version__

from .download import Interrupted, Transfer
from .manifest import HOST, RECEIPT, SCHEMA, verified, version

MODES = {'manual': '手动检查', 'ask': '半自动', 'auto': '自动下载', 'exit': '退出安装'}


class Updates:
    def __init__(self, monitor):
        self.m = monitor
        self.root = monitor.root_path
        self.cache = self.root / 'cache/updates'
        self.enabled = bool(
            getattr(sys, 'frozen', False)
            and (self.root / RECEIPT).is_file()
            and sys.executable.lower().endswith('monitorcore.exe')
        )
        self.transfer = Transfer(self.root, self.progress)
        self.events = queue.SimpleQueue()
        self.state = 'idle'
        self.message = (
            '尚未检查更新' if self.enabled else '当前为开发版或旧便携包，需使用支持更新的签名版本。'
        )
        self.feed = None
        self.values = (0, 0, False)
        self.next_check = time.time() + 15
        self.notified = None
        self.install_on_exit = False
        self.last_progress = 0
        self.history = ''
        if self.enabled:
            try:
                self.history = (self.cache / 'result.txt').read_text(encoding='utf8')
            except OSError:
                pass

    @property
    def mode(self):
        mode = self.m.config.get('update_mode')
        return mode if mode in MODES else 'ask'

    @property
    def badge(self):
        return bool(
            self.feed
            and not self.m.quiet
            and self.feed['version'] != self.m.config.get('update_skip')
            and self.m.config.get('update_later', 0) < time.time()
        )

    @property
    def previous(self):
        return self.cache / 'previous/old' / RECEIPT

    def preference(self, key, value):
        self.m.config[key] = value
        self.m.save()
        if key == 'update_mode':
            self.install_on_exit = value == 'exit' and self.state == 'ready'
            if value in ('exit', 'auto') and self.state == 'available' and self.badge:
                self.download()
        if key == 'update_skip':
            self.install_on_exit = False
        self.m.drawer.draw()

    def progress(self, done, total, full):
        now = time.monotonic()
        if now - self.last_progress > 0.15:
            self.events.put(('progress', (done, total, full)))
            self.last_progress = now

    def work(self, state, fn):
        self.state = state
        self.message = ''

        def task():
            try:
                self.events.put(fn())
            except Interrupted as exc:
                self.events.put(('paused' if str(exc) == 'pause' else 'available', None))
            except HTTPError as exc:
                self.events.put(
                    (
                        'error',
                        '更新源尚未开放或暂无发布' if exc.code == 404 else f'更新源错误 · HTTP {exc.code}',
                    )
                )
            except Exception as exc:
                logging.exception('Update worker')
                self.events.put(('error', str(exc) or '更新失败，请稍后重试'))

        threading.Thread(target=task, daemon=True).start()

    def check(self, manual=True, local=None):
        if not self.enabled or self.state not in ('idle', 'available', 'error'):
            return
        self.next_check = time.time() + 12 * 3600
        self.feed = None
        self.install_on_exit = False

        def fetch():
            feed = self.transfer.check(__version__, local)
            if feed and not manual and self.m.config.get('update_skip') == feed['version']:
                return 'skipped', None
            return 'checked', (feed, manual)

        self.work('checking', fetch)

    def download(self):
        if self.state not in ('available', 'paused', 'error') or not self.feed:
            return
        self.transfer.control = ''

        def run():
            self.transfer.download()
            return 'ready', None

        self.work('loading', run)

    def cancel(self):
        self.install_on_exit = False
        if self.state == 'loading':
            self.transfer.control = 'cancel'
        else:
            self.work('cleaning', lambda: ('available', self.transfer.cancel()))

    def launch(self, rollback=False, defer=False):
        if not self.enabled or (not rollback and self.state != 'ready'):
            return False
        try:
            if rollback:
                old = verified(self.root, self.previous)
                if old['schema'] != SCHEMA or version(old['version']) >= version(__version__):
                    raise ValueError('没有可无损回退的旧版本')
                self.m.config['update_skip'] = __version__
            self.m.save()
            subprocess.Popen(
                [
                    self.root / HOST,
                    '--rollback' if rollback else '--install',
                    str(os.getpid()),
                    'exit' if defer else 'now',
                ],
                cwd=self.root,
            )
            return True
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            self.message = str(exc)
            return False

    def tick(self):
        if (
            self.enabled
            and self.mode != 'manual'
            and time.time() >= self.next_check
            and self.state in ('idle', 'error', 'available')
            and not (self.feed and self.transfer.local is not None)
        ):
            self.check(False)
        while not self.events.empty():
            kind, value = self.events.get()
            if kind == 'progress':
                self.values = value
            elif kind == 'checked':
                self.feed, manual = value
                self.state = 'available' if self.feed else 'idle'
                if self.feed:
                    self.values = (0, self.transfer.total, self.transfer.full)
                    if not manual and self.mode in ('auto', 'exit'):
                        self.download()
                else:
                    self.message = (
                        '本地包版本不高于当前版本，未安装'
                        if self.transfer.local is not None
                        else '已是最新版本'
                    )
            elif kind == 'skipped':
                self.state = 'idle'
                self.message = '已跳过此版本'
            else:
                self.state = kind
                if kind == 'error':
                    self.message = value
                if kind == 'ready':
                    self.install_on_exit = self.mode == 'exit'
                    self.values = (self.transfer.total, self.transfer.total, self.transfer.full)
        if (
            self.badge
            and self.notified != self.feed['version']
            and self.m.drawer.mode == 'hidden'
            and self.m.tray
        ):
            self.notified = self.feed['version']
            try:
                self.m.tray.notify('打开设置中的更新中心查看详情', '刻度 · 发现新版本 ' + self.notified)
            except Exception:
                logging.exception('Tray update notice unavailable')
