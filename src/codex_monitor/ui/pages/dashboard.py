"""Account overview, quota windows and synchronization controls."""

import time
import tkinter as tk
from datetime import date

from codex_monitor.ui.pages.account_display import (
    DAY,
    credits,
    full,
    period_sum,
    status,
)
from codex_monitor.ui.pages.analysis_charts import AnalysisCharts
from codex_monitor.ui.pages.chat_directory import ChatDirectory
from codex_monitor.ui.style import (
    AMBER,
    INK,
    MINT,
    SOFT,
    TRACK,
    VIOLET,
    amount,
    bytes_text,
    compact,
    duration,
    stamp,
)
from codex_monitor.usage.account import LABEL, PERIOD

PAGES = {'overview': '概览', 'directory': '对话', 'home': '本机记录'}


class Dashboard(AnalysisCharts, ChatDirectory):
    def init_dashboard(self):
        self.account = self.m.account
        self.account_frame = self.account.view if self.account else ({}, {}, {})
        self.page = 'overview' if self.account else 'home'
        self.span = 30
        self.custom = None
        self.graph = '日'
        self.focus_day = None
        self.product_day = None
        self.analysis_mode = 0
        self.window_key = 'week'
        self.composition = False
        self.activity_scope = 0
        self.dir_filter = 0
        self.dir_order = 0
        self.dir_query = tk.StringVar(self.panel)
        self.dir_query.trace_add('write', self.dir_search)
        self.dir_entry = tk.Entry(
            self.body, textvariable=self.dir_query, bg=TRACK, fg=INK, insertbackground=MINT, relief='flat'
        )
        self.dir_entry.bind('<MouseWheel>', self.scroll)
        self.dir_entry.bind(
            '<Return>', lambda e: self.navigate('detail', self.found[0]) if self.found else None
        )
        self.dir_entry.bind('<Escape>', lambda e: self.dir_query.set('') or 'break')
        self.last_view = None

    def dir_search(self, *args):
        if self.page == 'directory':
            self.offset = 0
            self.c.yview_moveto(0)
            self.draw()

    def choose(self, **settings):
        for k, v in settings.items():
            setattr(self, k, v)
        self.offset = 0
        self.draw()

    def tabs(self, y, options, current, fn):
        w = 384 / len(options)
        for i, (key, label) in enumerate(options.items()):
            x = 18 + (i + 0.5) * w
            active = key == current
            self.text(x, y, label, 12, MINT if active else SOFT, active, 'center', limit=w - 4)
            if active:
                self.indicator('main' if options is PAGES else (self.page, y), x, y + 15)
            self.action(x - w / 2, y - 15, w, 32, lambda k=key: fn(k))
        self.anchor_tabs(y)

    def header(self, title):
        self.text(20, 30, title, 20, INK, True)
        if self.account:
            self.button(
                276,
                30,
                124,
                '数据源设置'
                if self.account.sources.online is False
                else ('同步中…' if self.account.busy else '↻   立即同步'),
                self.sync_now,
                True,
            )
        self.tabs(75, PAGES, 'overview' if self.page == 'analysis' else self.page, self.navigate)
        self.line(20, 97, 400)

    def source_label(self, key):
        values, times, errors = self.account_frame
        at = times.get(key)
        note = errors.get(key) or errors.get('limits')
        if not note:
            note = (
                ('缓存过期' if time.time() - at > max(600, 2 * PERIOD[key]) else '同步') if at else '等待同步'
            )
        return note + (' · ' + stamp(at) if at else '') + '  ›'

    def windows_data(self):
        with self.m.engine.lock:
            raw = getattr(self.m.engine, 'limits', {})
            result = dict(raw) if isinstance(raw, dict) else {}
        if self.account:
            values, times, _ = self.account_frame
            current = values.get('limits', {}).get('codex', {})
            at = times.get('limits', 0)
            for key, (used, reset) in current.get('windows', {}).items():
                if at >= result.get(int(key), (0,))[0]:
                    result[int(key)] = (at, used, reset)
        return result

    def reset_label(self, reset):
        if not reset:
            return '重置时间未知'
        if reset <= time.time():
            return '等待更新'
        return (
            duration(reset - time.time()) + ' 后重置'
            if self.m.config.get('countdown')
            else stamp(reset) + ' 重置'
        )

    def overview(self):
        values, times, errors = self.account_frame
        plan = values.get('limits', {}).get('codex', {})
        self.header('账户概览')
        self.text(20, 122, '套餐剩余   /   ' + str(plan.get('plan') or '—').upper(), 12, SOFT, True)
        self.button(217, 122, 183, self.source_label('limits'), lambda: self.navigate('health'))
        windows = self.windows_data()
        for i, (mins, label, color) in enumerate(((300, '5 小时', MINT), (10080, '每周', VIOLET))):
            y = 158 + 63 * i
            self.text(20, y, label, 14, INK, True)
            record = windows.get(mins)
            self.line(23, y + 22, 397, TRACK, 7)
            if record:
                at, used, reset = record
                remaining = 100 - used
                color = '#ff787c' if remaining < 5 else AMBER if remaining < 20 else color
                if not reset or reset > time.time():
                    self.text(109, y, f'{remaining:g}% 剩余', 14, color, True)
                    if remaining:
                        self.line(23, y + 22, 23 + 374 * remaining / 100, color, 7)
                self.text(
                    400,
                    y,
                    ('日志 · ' if at != times.get('limits') else '') + self.reset_label(reset),
                    11,
                    SOFT,
                    False,
                    'e',
                )
            else:
                self.text(400, y, errors.get('limits') or '等待额度记录', 12, SOFT, False, 'e', limit=280)
        usage = values.get('usage', {})
        summary = usage.get('summary', {})
        days = self.days_map()
        self.text(20, 286, '账户累计 TOKEN', 12, MINT, True)
        self.button(217, 286, 183, self.source_label('usage'), lambda: self.navigate('health'))
        self.text(19, 324, amount(summary.get('lifetimeTokens')), 31, INK, True, mono=True)
        today = date.today()
        for i, (title, start) in enumerate(
            [('今日', today), ('本周', today - DAY * today.weekday()), ('本月', today.replace(day=1))]
        ):
            total = period_sum(days, start, today)
            self.text(20 + i * 129, 373, title, 12, SOFT)
            self.text(
                20 + i * 129, 398, compact(total) if total is not None else '—', 17, INK, True, mono=True
            )
        self.text(20, 431, '按接口日期汇总已返回记录 · 当天可能延迟', 11, SOFT)
        self.text(20, 474, '最近 7 天', 15, INK, True)
        self.text(400, 474, '趋势与热力图  ›', 12, MINT, True, 'e')
        self.action(15, 453, 390, 37, lambda: self.inspect_day(None))
        self.bars([(k, days.get(k)) for k in [today - DAY * i for i in reversed(range(7))]], 598, 89)
        self.line(20, 636, 400)
        y = 666
        for key, label in [
            ('peakDailyTokens', '单日峰值'),
            ('longestRunningTurnSec', '最长任务'),
            ('currentStreakDays', '连续使用'),
            ('longestStreakDays', '最长连续'),
        ]:
            v = summary.get(key)
            y = self.metric(
                y,
                label,
                duration(v)
                if key.endswith('Sec')
                else amount(v) + (' 天' if v is not None and key.endswith('Days') else ''),
            )
        y = self.metric(y, '额外积分', self.credit_text(plan))
        return self.watch_card(y + 20)

    def rates(self):

        n = self.m.network
        return '   /   '.join(
            bytes_text(v) + ('/s' if v is not None else '') for v in (n.sent_rate, n.received_rate)
        )

    def watch_card(self, y):
        chats = self.report.threads
        key = self.m.config.get('watch')
        fixed = key in chats
        if not fixed:
            key = max(
                (k for k, c in chats.items() if c.get('desktop')),
                key=lambda k: chats[k]['last'],
                default=None,
            )
        if not key:
            return y
        chat = chats[key]
        self.line(20, y, 400)
        self.text(20, y + 27, '已锁定' if fixed else '最近活动', 12, MINT, True)
        self.text(400, y + 27, status(chat, self.report.threads) + '   ›', 12, SOFT, False, 'e', limit=260)
        self.text(20, y + 55, chat['title'], 13, INK, True, limit=373)
        self.text(20, y + 81, full(chat.get('last')), 11, SOFT)
        v = self.local_totals.get(key)
        if v is not None:
            self.text(400, y + 81, compact(v) + ' 本机 Token', 11, VIOLET, False, 'e')
        self.action(14, y + 6, 390, 88, lambda: self.navigate('detail', key))
        return y + 106

    @staticmethod
    def credit_text(plan):
        c = plan.get('credits', {})
        return '无限制' if c.get('unlimited') else credits(c.get('balance'))

    def sync_now(self):
        if self.account.sources.online is False:
            self.m.open_sources()
            return
        if not self.account.busy:
            self.account.wake.set()
            self.feedback('已请求同步')
            self.panel.after(100, self.draw)

    def health(self):
        self.title('数据源与同步', '缓存仅保留统计字段 · 不保存登录凭据')
        self.pill(20, 105, 178, '数据源与环境', self.m.open_sources, True)
        if self.account.sources.online:
            self.pill(212, 105, 188, '正在同步…' if self.account.busy else '立即同步', self.sync_now)
        else:
            self.text(212, 105, '账户在线同步已关闭', 12, SOFT)
        y = 156
        for key, label in LABEL.items():
            y = self.metric(y, label, self.source_label(key).removesuffix('  ›'))
        y = self.metric(y, '日志', self.m.engine.health)
        y = self.metric(y, '网络', self.m.network.status)
        chats = self.report.threads
        y = self.metric(y, '桌面目录', str(sum(bool(c.get('desktop')) for c in chats.values())) + ' 条')
        y = self.metric(
            y, 'Work 文字快照', str(sum(bool(c.get('work_turns')) for c in chats.values())) + ' 个聊天'
        )
        y = self.metric(y, 'Work 真实 Token', '未提供')
        y = self.paragraph(
            y + 12,
            '排行与产品分类来自客户端统计接口，权限与返回格式可能变化。账户统计覆盖范围由服务端决定，不与本机或估算数据相加。',
        )
        for key, g in self.account_frame[0].get('limits', {}).items():
            y = self.metric(y + 15, key, g.get('plan') or '—')
            for minutes, (used, reset) in g['windows'].items():
                y = self.metric(y, minutes + ' 分钟', f'已用 {used:g}% · ' + self.reset_label(reset))
        return y + 12
