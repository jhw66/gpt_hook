"""Configurable landing view using the existing account and local snapshots."""

from datetime import date, timedelta

from codex_monitor.ui.pages.account_display import live, status
from codex_monitor.ui.style import INK, LINE, MINT, SOFT, TRACK, VIOLET, amount

MODULES = ('剩余额度', '今日用量', '当前任务', '实时网络')


class Summary:
    def module_order(self):
        saved = self.m.config.get('module_order', [])
        return list(dict.fromkeys([k for k in saved if k in MODULES] + list(MODULES)))

    def summary_settings(self, start):
        self.layout_start = start
        items = self.module_order()
        hidden = self.m.config.get('hidden_modules', [])

        def move(i, j):
            if 0 <= j < len(items) and i != j:
                items.insert(j, items.pop(i))
                self.preference('module_order', items)

        def reset():
            self.m.config.pop('hidden_modules', None)
            self.m.config.pop('module_order', None)
            self.m.save()
            self.draw()

        self.text(20, start, '首页布局', 16, INK, True)
        self.text(275, start, '排序', 11, SOFT, False, 'center')
        self.text(365, start, '显示', 11, SOFT, False, 'center')
        for i, name in enumerate(items):
            y = start + 55 + i * 62
            visible = name not in hidden
            self.card(20, y - 26, 380, 52, '#101a2e')
            for x in (35, 40):
                for dy in (-5, 0, 5):
                    self.line(x, y + dy, x + 0.2, SOFT, 2.3)
            self.text(59, y, name, 13, INK if visible else SOFT, True)

            def grab(n=i):
                self.module_drag = (n, move)
                self.c.configure(cursor='fleur')
                self.c.focus_set()

            self.action(20, y - 24, 187, 48, grab)
            for x, step in ((252, -1), (297, 1)):
                enabled = 0 <= i + step < len(items)
                self.card(x - 18, y - 15, 36, 30, TRACK, 8)
                s = self.scale
                self.c.create_line(
                    (x - 5) * s,
                    (y - step * 2) * s,
                    x * s,
                    (y + step * 3) * s,
                    (x + 5) * s,
                    (y - step * 2) * s,
                    width=2 * s,
                    fill=INK if enabled else LINE,
                )
                if enabled:
                    self.action(x - 20, y - 19, 40, 38, lambda n=i, d=step: move(n, n + d))
            self.switch_mark(345, y, visible)
            self.action(
                329,
                y - 23,
                70,
                46,
                lambda n=name: self.preference('hidden_modules', sorted(set(hidden) ^ {n})),
            )
        self.button(20, start + 316, 176, '恢复默认布局', lambda: self.confirm('恢复默认布局', reset), True)
        self.button(208, start + 316, 192, '返回首页   ↗', lambda: self.navigate('summary'))
        return start + 355

    def release_module(self, event):
        drag = getattr(self, 'module_drag', None)
        self.module_drag = None
        if not drag:
            return
        self.c.configure(cursor='')
        if self.page == 'settings' and self.settings_tab == 1:
            index, move = drag
            pos = round((self.c.canvasy(event.y) / self.scale - self.layout_start - 55) / 62)
            move(index, max(0, min(len(MODULES) - 1, pos)))

    def summary(self):
        from codex_monitor.ui.pages.network.overview import speed

        bits = self.m.config.get("speed_unit") == "bits"
        self.text(20, 32, '首页', 20, INK, True)

        def edit():
            self.settings_tab = 1
            self.settings()
            self.jump_to((self.layout_start - 82) * self.scale / self.content_height)

        self.text(400, 32, '配置首页  ›', 12, MINT, True, 'e')
        self.action(285, 10, 118, 44, edit)
        y = 84
        updates = getattr(self.m, 'updates', None)
        if updates and updates.badge:

            def open_updates():
                self.settings_tab = 5
                self.settings()

            self.card(20, 62, 380, 48, '#142b37')
            label = '更新已就绪' if updates.state == 'ready' else '发现新版本'
            self.text(35, 86, label + '   v' + updates.feed['version'], 13, MINT, True)
            self.text(385, 86, '查看更新  ›', 12, MINT, True, 'e')
            self.action(20, 62, 380, 48, open_updates)
            y += 56
        for name in self.module_order():
            if name in self.m.config.get('hidden_modules', []):
                continue
            start = y
            first_hit = len(self.targets)
            self.text(20, y, name, 14, INK, True)
            self.text(397, y, '›', 17, SOFT, False, 'e')
            y += 40
            page = 'home'
            if name == '剩余额度':
                if self.account:
                    page = 'overview'
                windows = self.windows_data()
                for k, label, color in ((300, '5 小时', MINT), (10080, '每周', VIOLET)):
                    row = windows.get(k)
                    self.text(20, y, label, 12, SOFT)
                    self.line(100, y, 318, TRACK, 7)
                    if row:
                        _, used, reset = row
                        if used < 100:
                            self.line(100, y, 100 + 218 * (1 - used / 100), color, 7)
                    self.text(400, y, f'{100 - row[1]:g}%' if row else '—', 14, INK, True, 'e')
                    y += 37
                    if row and row[2]:
                        self.text(400, y - 16, self.reset_label(row[2]), 10, SOFT, False, 'e')
                        y += 12
            elif name == '今日用量':
                if self.account:
                    page = 'analysis'
                value = self.days_map().get(date.today())
                unavailable = self.account_frame[2].get('usage') or self.account_frame[2].get('limits')
                self.text(
                    20,
                    y,
                    amount(value) + ' Token' if value is not None else unavailable or '暂无记录',
                    19,
                    MINT,
                    True,
                    limit=375,
                )
                days = self.days_map()
                if days:
                    self.text(400, y, '近 7 天', 11, SOFT, False, 'e')
                    points = [
                        (key, days.get(key))
                        for key in (date.today() - timedelta(days=i) for i in range(6, -1, -1))
                    ]
                    self.bars(points, y + 85, 50)
                    y += 123
                else:
                    y += 42
            elif name == '当前任务':
                if self.account:
                    page = 'directory'
                tasks = sorted(
                    ((k, v) for k, v in self.report.threads.items() if live(v)),
                    key=lambda pair: pair[1].get('last') or 0,
                    reverse=True,
                )
                for tid, row in tasks[:3]:
                    if self.account:
                        self.action(16, y - 16, 388, 32, lambda key=tid: self.navigate('detail', key))
                    self.text(20, y, row.get('title') or '未命名', 12, INK, limit=234)
                    self.text(400, y, status(row, self.report.threads), 11, MINT, False, 'e', limit=140)
                    y += 34
                if not tasks:
                    self.text(20, y, '暂无运行中的任务', 12, SOFT)
                    y += 34
            else:
                page = 'network'
                view = self.m.network.meter.view
                sample = view.get(None) if isinstance(view, dict) else None
                down, up = sample[0] if sample and sample[0] else (None, None)
                self.text(378, start, '整机网卡', 11, SOFT, False, 'e')
                self.text(20, y, '↓ ' + speed(down, bits), 15, MINT, True, limit=180)
                self.text(220, y, '↑ ' + speed(up, bits), 15, VIOLET, True, limit=180)
                y += 40

            def enter(target=page):
                if target == 'network':
                    self.net_tab = 0
                    self.adapter = None
                if target == 'analysis':
                    self.analysis_mode = 0
                    self.span = 7
                    self.graph = '日'
                    self.focus_day = None
                self.navigate(target)

            # Targets are hit-tested in reverse. Keep chart columns and task
            # rows above the module's fallback action.
            self.targets.insert(first_hit, (16, start - 18, 404, y - 9, enter))
            self.line(20, y, 400)
            y += 36
        if y == 84:
            self.text(210, 190, '首页模块已全部隐藏', 15, SOFT, True, 'center')
            self.button(110, 243, 200, '选择首页模块', edit, True)
            return 280
        return y
