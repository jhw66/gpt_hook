"""App-level summaries of active network routes and connection evidence."""

import time

from codex_monitor.network.routes import route_snapshot, verdict
from codex_monitor.ui.style import AMBER, INK, MINT, SOFT, VIOLET


class RoutePage:
    def init_routes(self):
        self.route_app = None
        self.route_filter = '全部'
        self.route_start = 0
        self.route_auto = False
        self.next_routes = 0

    def refresh_routes(self):
        self.next_routes = time.monotonic() + 5
        self.run_network_job('routes', route_snapshot, 6)
        self.draw()

    def route_tick(self):
        if (
            self.route_auto
            and self.route_app is None
            and 'routes' not in self.jobs
            and time.monotonic() >= self.next_routes
        ):
            self.refresh_routes()

    def routes_page(self):
        if 'routes' not in self.jobs and 'routes' not in self.finished:
            self.next_routes = time.monotonic() + 5
            self.run_network_job('routes', route_snapshot, 6)
        online, apps = self.results.get('routes', (False, {}))
        self.text(20, 133, '应用分流', 15, INK, True)
        self.text(111, 133, self.finished.get('routes', ''), 11, SOFT)
        if self.route_app is not None:
            self.pill(276, 133, 124, '‹  返回应用', lambda: self.choose(route_app=None))
        else:
            self.pill(
                202,
                133,
                100,
                '自动 · 开' if self.route_auto else '自动 · 关',
                lambda: self.choose(route_auto=not self.route_auto),
                self.route_auto,
            )
            self.pill(314, 133, 86, '读取中' if 'routes' in self.jobs else '刷新', self.refresh_routes)
        if 'routes' not in self.results:
            self.text(20, 188, self.failures.get('routes', '正在读取系统连接与本地分流记录…'), 12, SOFT)
            return 236
        self.text(
            20,
            176,
            'Clash · 已读取实际转发链' if online else '未读取到 Clash 转发链 · 仅显示系统证据',
            12,
            MINT if online else AMBER,
            True,
        )
        if self.route_app is not None:
            return self.route_details(apps.get(self.route_app, []))
        self.text(20, 204, '显示当前连接，混合表示同一应用同时有代理与直连。', 11, SOFT)
        self.text(20, 226, '* 表示有待确认连接。每 5 秒刷新，详情页暂停。', 11, SOFT, limit=380)
        self.text(20, 248, '代理入口仅能确认接入代理，疑似直连仅根据网卡推断。', 11, SOFT)
        choices = ('全部', '代理', '直连', '混合', '待确认')

        def switch(key):
            self.choose(route_filter=key, route_start=0)

        self.segments(20, 285, 380, {k: k for k in choices}, self.route_filter, switch)
        selected = []
        for name, rows in apps.items():
            states = [r.state for r in rows]
            count = states.count('代理'), states.count('直连')
            unknown = len(states) - sum(count)
            label = verdict(rows)
            if (
                self.route_filter == '全部'
                or self.route_filter in states
                or self.route_filter == label
                or (self.route_filter == '待确认' and unknown)
            ):
                selected.append((name, rows, label, *count, unknown))
        selected.sort(key=lambda a: (-len(a[1]), a[0].casefold()))
        self.text(20, 331, '应用 / 活动连接', 12, SOFT)
        for x, label in ((236, '代理'), (291, '直连'), (346, '待定'), (400, '合计')):
            self.text(x, 331, label, 11, SOFT, False, 'e')
        y = 377
        self.route_start = min(self.route_start, max(0, (len(selected) - 1) // 10 * 10))
        for name, rows, label, proxy, direct, unknown in selected[self.route_start : self.route_start + 10]:
            self.text(20, y, name, 13, INK, True, limit=181)
            self.text(20, y + 22, label + '  ›', 11, self.route_color(label), True)
            for x, n, color in (
                (236, proxy, MINT),
                (291, direct, VIOLET),
                (346, unknown, AMBER),
                (400, len(rows), INK),
            ):
                self.text(x, y + 8, str(n), 12, color if n else SOFT, True, 'e')
            self.line(20, y + 41, 400)
            if 'routes' not in self.jobs:
                self.action(16, y - 18, 388, 59, lambda app=name: self.open_route_details(app))
            y += 62
        if not selected:
            self.text(210, y, '当前没有匹配的连接', 13, SOFT, False, 'center')
            y += 48
        y = self.route_pager(y, len(selected), 'route_start')
        self.text(20, y, '仅计进程关联的 TCP / UDP 会话，非历史流量。', 11, SOFT, limit=380)
        self.text(20, y + 22, '点击应用查看每条连接的目标和判断依据。', 11, SOFT)
        return y + 58

    def open_route_details(self, app):
        self.c.yview_moveto(0)
        self.choose(route_app=app, route_offset=0)

    @staticmethod
    def route_color(label):
        return {'代理': MINT, '直连': VIOLET, '混合': INK}.get(label.rstrip('*'), AMBER)

    def route_pager(self, y, count, field):
        if count <= 10:
            return y
        offset = getattr(self, field)

        def turn(delta):
            self.c.yview_moveto(0)
            self.choose(**{field: offset + delta})

        if offset:
            self.pill(20, y, 95, '上一页', lambda: turn(-10))
        self.text(210, y, f'{offset // 10 + 1} / {(count + 9) // 10}', 12, SOFT, False, 'center')
        if offset + 10 < count:
            self.pill(305, y, 95, '下一页', lambda: turn(10))
        return y + 46

    def route_details(self, rows):
        self.text(20, 219, self.route_app, 15, INK, True, limit=300)
        self.text(400, 219, f'{len(rows)} 条', 12, SOFT, False, 'e')
        self.text(20, 249, '按本次快照显示 · 点击记录复制目标和转发依据。', 11, SOFT)
        y = 297
        for r in rows[self.route_offset : self.route_offset + 10]:
            self.line(20, y - 20, 400)
            self.text(20, y, r.state, 12, self.route_color(r.state), True)
            self.text(400, y, f'PID {r.pid}', 11, SOFT, False, 'e')
            self.text(20, y + 23, r.target, 12, INK, limit=380)
            self.text(20, y + 46, r.evidence, 11, SOFT, limit=380)
            self.action(
                16,
                y - 18,
                388,
                85,
                lambda r=r: self.copy_value(f'{r.app}  PID {r.pid}  {r.state}\n{r.target}\n{r.evidence}'),
            )
            y += 87
        return self.route_pager(y, len(rows), 'route_offset') + 24
