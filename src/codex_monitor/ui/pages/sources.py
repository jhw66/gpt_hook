"""First visit and later edits share a themed page in the main drawer."""

import os
import queue
import threading
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog

from codex_monitor.sources import directory_issue, inspect_sources
from codex_monitor.ui.style import AMBER, INK, MINT, SOFT, VIOLET


class SourcePage:
    def __init__(self, drawer, first):
        self.d = drawer
        self.first = first
        self.current = self.d.m.account.sources
        self.draft = self.current
        self.expanded = None
        self.result = None
        self.pending = None
        self.error = ''

    def detect(self, *, redraw=True):
        # A picker can replace a slow Store lookup. Only its newest result is relevant.
        pending = self.pending = queue.SimpleQueue()
        draft = self.draft
        self.error = ''
        self.result = None

        def probe():
            try:
                pending.put(inspect_sources(draft))
            except Exception:
                pending.put(('程序检测失败', '目录检测失败', '请检查路径和权限', '无法检查登录状态'))

        def poll():
            if self.d.page != 'sources' or self.d.source_page is not self or pending is not self.pending:
                return
            try:
                self.result = pending.get_nowait()
            except queue.Empty:
                self.d.panel.after(100, poll)
                return
            self.pending = None
            self.d.draw()

        threading.Thread(target=probe, daemon=True).start()
        self.d.panel.after(160, poll)
        if redraw:
            self.d.draw()

    def choose(self, key):
        self.d.modal = True
        try:
            if key == 'directory':
                path = filedialog.askdirectory(
                    parent=self.d.panel, title='选择包含 sessions 的 Codex 数据目录', mustexist=True
                )
            else:
                path = filedialog.askopenfilename(
                    parent=self.d.panel, title='选择可信的 codex.exe', filetypes=[('Codex', 'codex.exe')]
                )
        finally:
            self.d.modal = False
            self.d.c.focus_set()
        if path:
            try:
                self.set_path(key, str(Path(path).resolve()))
            except (OSError, RuntimeError):
                self.d.feedback('无法访问所选路径', False)

    def set_path(self, key, value):
        self.draft = replace(self.draft, **{key: value})
        self.expanded = None
        self.detect()

    def toggle_online(self):
        self.draft = replace(self.draft, online=not self.draft.online)
        self.d.draw()

    def apply(self):
        try:
            if self.draft.directory and self.draft.directory != self.current.directory:
                issue = directory_issue(self.draft.home)
                if issue:
                    raise ValueError(issue)
            if self.draft.executable and self.draft.executable != self.current.executable:
                try:
                    self.draft.cli()
                except OSError as exc:
                    raise ValueError('请选择可访问的 codex.exe 文件') from exc
            self.draft.save(self.d.m.root_path)
        except ValueError as exc:
            self.error = str(exc)
        except OSError:
            self.error = '保存失败，请检查配置目录的写入权限'
        else:
            if self.draft == self.current:
                self.d.back()
            else:
                self.d.m.restart()
            return
        self.d.draw()
        self.d.c.yview_moveto(1)

    def expand(self, key):
        self.expanded = None if self.expanded == key else key
        self.d.draw()

    def path_card(self, y, key, name, path, hint):
        d = self.d
        custom = bool(getattr(self.draft, key))
        program = key == 'executable'
        color = VIOLET if program else MINT
        valid = Path(path).is_absolute()
        long = valid and d.font(12).measure(path) > 344 * d.scale
        bottom = y + 62
        if long and self.expanded == key:
            bottom = d.wrapped_label(36, y + 39, 302, path, 12) + 5
        else:
            if long:
                tail = str(Path(*Path(path).parts[-2:]))
                suffix = '…\\' + tail
                if d.font(12).measure(suffix) > 210 * d.scale:
                    suffix = '…\\' + Path(path).name
                room = 302 - d.font(12).measure(suffix) / d.scale
                path = d.fit_text(path, 12, False, False, max(40, room)).rstrip('…') + suffix
            d.text(
                36,
                y + 49,
                path,
                12,
                INK if valid else (AMBER if self.result else SOFT),
                limit=302 if long else 344,
            )
        if long:
            d.text(380, y + 49, '收起' if self.expanded == key else '展开', 11, SOFT, anchor='e')
            d.action(30, y + 36, 360, bottom - y - 36, lambda: self.expand(key))
        # Keep the background below a variable number of wrapped path lines.
        card = d.card(20, y, 380, bottom - y + 34, '#101a2e', 13)
        d.c.tag_lower(card)
        s = d.scale

        def stroke(*points):
            d.c.create_line(
                *[(v + (36 if i % 2 == 0 else y + 14)) * s for i, v in enumerate(points)],
                fill=color,
                width=max(1, 1.5 * s),
                joinstyle='round',
                capstyle='round',
            )

        if program:
            stroke(1, 2, 7, 8, 1, 14)
            stroke(9, 14, 16, 14)
        else:
            stroke(0, 15, 0, 1, 6, 1, 9, 4, 17, 4, 17, 15, 0, 15)
            stroke(0, 7, 17, 7)
        d.text(63, y + 22, name, 14, INK, True)
        badge = 75 + d.font(14, True).measure(name) / s
        d.text(badge, y + 22, '自定义' if custom else '自动', 11, color, True)
        d.text(383, y + 22, '更改  ›', 12, MINT, True, 'e')
        d.action(28, y + 3, 364, 32, lambda: self.choose(key))
        if custom:
            d.text(383, bottom + 12, '恢复自动', 11, MINT, True, 'e')
            d.action(309, bottom - 2, 84, 31, lambda: self.set_path(key, ''))
            hint = '仅使用你信任的 codex.exe' if program else '切换目录不会移动原始日志'
        d.text(36, bottom + 12, hint, 11, SOFT, limit=266 if custom else 345)
        return bottom + 44

    def draw(self):
        d = self.d
        d.title('欢迎使用刻度' if self.first else '数据源与环境', '默认自动查找 Codex，路径不同可手动更改。')
        if self.pending:
            d.text(398, 31, '检测中…', 12, SOFT, anchor='e')
        else:
            d.pill(304, 31, 96, '重新检测', self.detect)
        program, home, logs, login = self.result or ('正在查找程序…', '正在查找目录…', '检测中…', '检测中…')
        hint = (
            '默认读取 CODEX_HOME 指向的目录'
            if os.environ.get('CODEX_HOME')
            else '默认读取用户目录下的 .codex 文件夹'
        )
        y = self.path_card(84, 'directory', 'Codex 数据目录', home, hint)
        y = self.path_card(
            y, 'executable', 'Codex 程序', program, '默认在 PATH 和 Microsoft Store 安装目录中查找'
        )
        d.text(20, y + 17, '本机检测', 14, INK, True)
        y += 47
        network = d.m.network
        for label, value, ready in (
            ('会话日志', logs, logs == '已找到会话日志'),
            ('登录状态', login, login.startswith('已检测到')),
            ('网络采集', network.status, network.active),
        ):
            d.line(23, y, 24, MINT if ready else (SOFT if value == '检测中…' else AMBER), 6)
            d.text(36, y, label, 12, SOFT)
            width = 292
            if d.font(12).measure(value) > width * d.scale:
                y = d.wrapped_label(36, y + 11, 360, value, 12) + 17
            else:
                d.text(398, y, value, 12, INK, anchor='e')
                y += 28
        if self.result and not Path(program).is_absolute():
            y = d.wrapped_label(20, y, 380, '未安装 Codex 也能使用网络工具和桌面机器人。', 11, SOFT) + 16
        d.line(20, y, 400)
        d.toggle(y + 29, '账户在线同步', self.draft.online, self.toggle_online)
        y = d.wrapped_label(
            20,
            y + 50,
            380,
            '默认关闭。开启后使用本机登录信息，向 chatgpt.com 查询额度、用量和排行。',
            11,
            SOFT,
        )
        y = d.wrapped_label(
            20, y + 5, 380, '排行会发送聊天 ID、创建时间和子代理 ID，不含标题和正文。', 11, SOFT
        )
        if self.error:
            y = d.wrapped_label(20, y + 12, 380, self.error, 12, AMBER)
        changed = self.draft != self.current
        y += 39
        if changed or self.first:
            d.button(20, y, 128, '跳过' if self.first else '取消', d.back)
            d.button(160, y, 240, '保存并重启刻度' if changed else '使用默认设置', self.apply, True)
        else:
            d.button(20, y, 380, '返回', d.back)
        if self.first:
            d.text(210, y + 42, '稍后可在「设置 → 常规 → 配置数据源」中修改', 11, SOFT, anchor='center')
            return y + 54
        return y + 23
