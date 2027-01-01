import math
from datetime import date, timedelta

from PIL import Image, ImageDraw, ImageFilter, ImageTk

from codex_monitor.ui.pages.dashboard import PAGES
from codex_monitor.ui.style import (
    AMBER,
    INK,
    LINE,
    MINT,
    NIGHT,
    SOFT,
    TRACK,
    VIOLET,
    compact,
    stamp,
)
from codex_monitor.usage.reports import shift_period


class LocalRecords:
    def work_placeholder(self):
        # Only decorative shapes are blurred. Never put estimates or chat titles
        # behind the notice or register chart/list click targets.
        s, p = self.scale, self.colors
        height = max(250, min(590, round(self.h / s) - 120))
        key = (s, height, p[SOFT], p[MINT], p[VIOLET])
        if getattr(self, 'work_mask_key', None) != key:
            image = Image.new('RGBA', (round(380 * s), round(height * s)))
            ink = ImageDraw.Draw(image)

            def bar(x, y, width, h, color=SOFT):
                ink.rounded_rectangle(
                    (x * s, y * s, (x + width) * s, (y + h) * s), radius=h * s / 2, fill=p[color] + '79'
                )

            bar(8, 12, 107, 9, MINT)
            bar(8, 37, 155, 23)
            bar(8, 78, 88, 8, MINT)
            bar(8, 99, 112, 8, VIOLET)
            for start, end, color in ((-90, 35, MINT), (35, 270, VIOLET)):
                ink.arc(
                    (272 * s, 9 * s, 370 * s, 107 * s), start, end, fill=p[color] + '99', width=round(11 * s)
                )
            for i in range(4):
                bar(20 + 95 * i, 140, 50, 10)
            for i, h in enumerate((25, 59, 42, 78, 52, 65, 34)):
                bar(13 + 52 * i, 260 - h, 37, h, MINT)
            for y in range(303, height - 36, 65):
                bar(8, y, 124, 12)
                bar(313, y, 58, 12)
                bar(8, y + 25, 360, 6, VIOLET)
            self.work_mask = ImageTk.PhotoImage(image.filter(ImageFilter.GaussianBlur(5 * s)), master=self.c)
            self.work_mask_key = key
        self.c.create_image(20 * s, 100 * s, image=self.work_mask, anchor='nw', tags='work-placeholder')
        y = 100 + height / 2
        self.card(91, y - 43, 238, 86, '#101a2e', 16)
        self.text(210, y - 15, 'Work 用量监测', 12, MINT, True, 'center')
        self.text(210, y + 13, '暂未实现此功能', 17, INK, True, 'center')
        return 100 + height

    def home(self):
        self.text(20, 30, '本机记录', 20, INK, True)
        if self.account:
            self.tabs(70, PAGES, 'home', self.navigate)
        for x, label, work in [(247, 'Codex', False), (342, 'Work', True)]:
            active = self.estimates == work
            self.text(x, 34, label, 13, MINT if active else SOFT, active, 'center')
            if active:
                self.indicator(('home', 37), x, 52)
            self.action(
                x - 42, 15, 84, 45, lambda w=work: self.change(source=True) if self.estimates != w else None
            )
        if not self.account:
            self.anchor_tabs(37)
        if self.estimates:
            self.matches = []
            return self.work_placeholder()
        r = self.report
        if r.first is None and not r.undated:
            self.matches = []
            reason = getattr(self.m.engine, 'empty_reason', '')
            if not isinstance(reason, str) or not reason:
                reason = '尚未读取到可统计的调用记录'
            self.text(20, 138, reason, 14, INK, True, limit=380)
            if self.account:
                self.button(20, 190, 180, '检查数据源', self.m.open_sources, True)
            return 242
        u = r.totals
        share = u.incoming / u.total if u.total and not u.other else None
        self.warm_ring()
        self.c.create_image(337 * self.scale, 154 * self.scale, image=self.ring)
        if share is not None:
            s = self.scale
            box = (295 * s, 112 * s, 379 * s, 196 * s)
            self.c.create_oval(*box, outline=MINT, width=8 * s)
            if share == 0:
                self.c.create_oval(*box, outline=VIOLET, width=8 * s)
            elif share < 1:
                self.c.create_arc(
                    *box, start=90, extent=360 * (1 - share), style='arc', outline=VIOLET, width=8 * s
                )
        self.text(337, 147, f'{share:.1%}' if share is not None else '—', 17, INK, True, 'center')
        self.text(337, 169, '输入占比', 10, SOFT, False, 'center')
        self.text(20, 111, ('累计' if self.period == '全部' else '本期') + ' TOKEN', 12, MINT, True)
        digits = f'{u.total:,}'
        self.text(18, 145, digits, min(36, 390 // len(digits)), INK, True, mono=True)
        self.text(20, 180, '●  输入  ' + f'{u.incoming:,}', 12, MINT, True)
        self.text(20, 201, '●  输出  ' + f'{u.outgoing:,}', 12, VIOLET, True)
        for i, (key, label) in enumerate(zip(('日', '周', '月', '全部'), ('今日', '本周', '本月', '累计'))):
            x = 20 + i * 97
            active = key == self.period and r.start <= date.today() <= r.end
            self.text(x + 44, 232, label, 12, MINT if active else SOFT, active, 'center')
            self.text(
                x + 44, 254, compact(r.current[key]), 15, MINT if active else INK, True, 'center', mono=True
            )
            if active:
                self.line(x + 20, 270, x + 68, MINT, 2)
            self.action(x, 216, 89, 57, lambda k=key: self.change(period=k))
        if self.period == '全部':
            interval = (r.first.strftime('%Y.%m.%d') + ' 起') if r.first else '尚无记录'
            self.text(20, 294, interval, 12, SOFT)
        else:
            self.pill(20, 294, 42, '‹', lambda: self.change(shift=-1))
            self.text(
                140,
                294,
                r.start.strftime('%Y.%m.%d')
                if self.period == '日'
                else r.start.strftime('%Y.%m.%d') + ' – ' + r.end.strftime('%m.%d'),
                12,
                INK,
                False,
                'center',
            )
            if r.end < date.today():
                self.pill(218, 294, 42, '›', lambda: self.change(shift=1))
        self.text(400, 294, '数据来源  ↗', 13, MINT, True, 'e')
        self.action(288, 278, 115, 32, lambda: self.navigate('records'))
        delta, self.chart_delta = self.chart_delta, 0
        if delta and self.m.motion:
            self.trend(abs(delta))

            def shift_chart(t):
                x = round(delta * 59 * self.scale * (1 - t))
                self.c.move('chart', x - self.chart_x, 0)
                self.chart_x = x

            self.animate('trend', 0.185, shift_chart, self.trend)
        else:
            self.trend()
        for i, day in enumerate(self.days):
            if day <= date.today():
                self.action(5 + 59 * i, 307, 56, 100, lambda d=day: self.pick_day(d))
                self.chart_targets[self.targets[-1]] = day
        self.text(20, 430, '任务用量对比', 16, INK, True)
        for x, label, by_turn in [(213, '按对话', False), (284, '按轮次', True)]:
            self.text(x, 430, label, 12, MINT if self.by_turn == by_turn else SOFT, True, 'center')
            self.action(
                x - 33, 414, 66, 32, lambda b=by_turn: self.change(group=True) if b != self.by_turn else None
            )
        self.line(320, 430, 322, LINE, 3)
        self.text(
            365,
            430,
            '按用量 ↓' if self.by_usage else '按用量',
            12,
            MINT if self.by_usage else SOFT,
            True,
            'center',
        )
        self.action(327, 413, 78, 34, self.toggle_sort)
        q = self.query.get().strip().casefold()
        self.matches = (
            [key for key in r.ranking if q in r.titles[key].casefold() or q in str(key).casefold()]
            if q
            else r.ranking.copy()
        )
        if self.by_usage:
            self.matches.sort(key=lambda k: -r.groups[k].total)
        y = 459
        if self.searching:
            self.search.configure(font=self.font(13))
            self.c.create_window(
                20 * self.scale,
                468 * self.scale,
                window=self.search,
                anchor='w',
                width=337 * self.scale,
                height=29 * self.scale,
            )
            self.search.lift()
            self.text(400, 468, '取消', 12, AMBER, True, 'e')
            self.action(362, 450, 45, 34, self.find)
            y += 44
        self.text(
            20,
            y,
            f'{len(self.matches)} 项   ·   ' + ('用量从高到低' if self.by_usage else '最近运行优先'),
            11,
            SOFT,
        )
        if not self.searching:
            self.text(400, y, '查找   Ctrl F', 11, SOFT, False, 'e')
            self.action(292, y - 13, 112, 26, self.find)
        y += 32
        for key in self.matches[self.offset : self.offset + 20]:
            group = r.groups[key]
            self.text(20, y, r.titles[key], 13, INK, True, limit=238)
            self.text(
                400, y, f'{group.total:,}' if group.records else '等待用量', 14, INK, True, 'e', mono=True
            )
            self.line(24, y + 21, 347, TRACK, 6)
            if group.total:
                end = 24 + 323 * group.total / r.peak
                split = 24 + (end - 24) * group.incoming / group.total
                self.line(24, y + 21, end, AMBER if group.other else VIOLET, 6)
                if group.incoming:
                    self.line(24, y + 21, split, MINT, 6)
            self.text(400, y + 21, f'{group.total / max(1, u.total):.1%}', 11, SOFT, False, 'e')
            self.text(
                20,
                y + 40,
                stamp(group.latest)
                + '   ·   '
                + (str(key[1])[:12] if self.by_turn else f'{len(r.turns[key])} 轮'),
                11,
                SOFT,
            )
            self.action(15, y - 13, 390, 65, lambda k=key: self.navigate('task', k))
            y += 69
        if not self.matches:
            reason = getattr(self.m.engine, 'empty_reason', None)
            empty = reason if isinstance(reason, str) and reason else '本期暂无可统计的用量记录'
            self.text(210, y + 10, '无匹配任务' if q else empty, 13, SOFT, False, 'center', limit=375)
            y += 48
        return self.pager(y, len(self.matches))

    def toggle_sort(self):
        self.by_usage = not self.by_usage
        self.offset = 0
        self.draw()

    def trend(self, pad=0):
        self.c.delete('chart')
        self.c.addtag_all('before_chart')
        today = date.today()
        center = (
            self.report.start if self.centered else shift_period(min(today, self.report.end), self.period, -3)
        )
        if self.period == '周':
            center -= timedelta(days=center.weekday())
        self.days = [shift_period(center, self.period, i) for i in range(-3, 4)]
        peak = max((self.report.series.get(d, 0) for d in self.days), default=0) or 1
        pts = []
        for i in range(-pad, 7 + pad):
            day = shift_period(center, self.period, i - 3)
            x = 33 + i * 59
            selected = day == self.report.start and self.period != '全部'
            if selected:
                self.line(x - 17, 396, x + 17, TRACK, 20)
                self.c.create_line(
                    x * self.scale,
                    325 * self.scale,
                    x * self.scale,
                    383 * self.scale,
                    fill=VIOLET,
                    dash=(2, 3),
                )
            color = MINT if selected else SOFT if day <= today else '#60718e'
            label = day.strftime('%y年%m月' if self.period == '月' else '%m/%d')
            if self.period == '周':
                label += '起'
            self.text(x, 395, label, 10 if self.period in ('周', '月') else 11, color, selected, 'center')
            if day > today:
                continue
            v = self.report.series.get(day, 0)
            y = 376 - 45 * min(1, v / peak)
            pts.extend((x * self.scale, y * self.scale))
            self.text(x, y - 12, compact(v), 10, INK, False, 'center', mono=True)
        curve = pts[:2]
        for i in range(2, len(pts), 2):
            mid = (pts[i - 2] + pts[i]) / 2
            curve.extend((mid, pts[i - 1], mid, pts[i + 1], pts[i], pts[i + 1]))
        for width, color in ((8, '#102936'), (5, '#13404a'), (2, MINT)):
            self.c.create_line(*curve, fill=color, width=width * self.scale, smooth='raw', splinesteps=24)
        for x, y in zip(pts[::2], pts[1::2]):
            a = 3 * self.scale
            self.c.create_oval(x - a, y - a, x + a, y + a, fill=MINT, outline=NIGHT)

        self.c.addtag_withtag('chart', '!before_chart')
        self.c.dtag('before_chart')

    def pick_day(self, day):
        self.chart_delta = self.days.index(day) - 3 if day in self.days else 0
        self.offset = 0
        self.centered = True
        self.day = day
        if self.period == '全部':
            self.period = '日'
        self.refresh(force=True)

    def pager(self, y, count):
        if count > 20:
            if self.offset:
                self.pill(
                    20, y, 84, '上一页', lambda: self.navigate(self.page, self.selected, self.offset - 20)
                )
            self.text(210, y, f'{self.offset // 20 + 1} / {math.ceil(count / 20)}', 12, SOFT, False, 'center')
            if self.offset + 20 < count:
                self.pill(
                    316, y, 84, '下一页', lambda: self.navigate(self.page, self.selected, self.offset + 20)
                )
            y += 35
        return y

    def records(self):
        r = self.report
        group = r.groups.get(self.selected) if self.selected else r.totals
        if group is None:
            return self.paragraph(42, '本期暂无对应记录。')
        self.title(
            '数据来源', r.titles.get(self.selected, 'Work 同步快照' if self.estimates else '本机 Codex 日志')
        )
        self.text(20, 112, f'{group.total:,} token', 24, INK, True, mono=True)
        self.text(20, 145, f'输入  {group.incoming:,}     输出  {group.outgoing:,}', 13, MINT, True)
        self.text(
            20,
            172,
            f'{len(group.records)} 条记录   ·   缺失 {group.missing} 条   ·   兼容记录 {group.legacy} 条',
            12,
            SOFT,
        )
        self.text(
            20,
            196,
            'Work 仅估算可见文字，按提问时间归档。'
            if self.estimates
            else '本机调用按响应时间归档，子代理计入根任务。',
            12,
            SOFT,
        )
        self.text(20, 218, '按本地日期统计，周一开始。缓存与推理不重复累计。', 11, SOFT)
        y = 244
        if group.other or r.undated:
            self.text(20, y, f'仅有总量 {group.other:,} token  ·  全部记录中 {r.undated} 条无日期', 11, AMBER)
            y += 25
        folder = self.m.root_path / 'data'
        if self.estimates:
            folder = folder / 'work-sync'
        self.text(20, y + 9, '打开数据目录 ↗', 13, MINT, True)
        self.action(15, y - 6, 155, 33, lambda: self.open_path(folder))
        y += 52
        records = sorted(group.records, key=lambda c: c['time'] or 0, reverse=True)
        self.text(20, y - 16, '点击用量或响应标识查看本地明细', 11, SOFT)
        y += 12
        for call in records[self.offset : self.offset + 20]:
            data = call['usage']
            self.text(
                20,
                y,
                stamp(call['time']) + '   ' + str(call.get('model') or '用量记录'),
                12,
                INK,
                True,
                limit=244,
            )
            files = r.paths[call['thread']]
            if self.estimates:
                files = [call['source_file']] if call.get('source_file') else []
            path = next((path for path in files if path.is_file()), None)
            if path:
                self.text(400, y, '定位原文件 ↗', 12, MINT, True, 'e')
                self.action(290, y - 14, 110, 28, lambda p=path: self.open_path(p))
            else:
                self.text(400, y, '本地索引 ↗', 12, MINT, True, 'e')
                self.action(290, y - 14, 110, 28, lambda row=call: self.open_record(row))
            self.action(18, y + 8, 382, 49, lambda row=call: self.open_record(row))
            self.text(
                20,
                y + 21,
                '输入  {}    输出  {}    缓存  {}    推理  {}'.format(
                    *(
                        data.get(k) if data.get(k) is not None else '—'
                        for k in (
                            'input_tokens',
                            'output_tokens',
                            'cached_input_tokens',
                            'reasoning_output_tokens',
                        )
                    )
                ),
                11,
                SOFT,
                limit=378,
            )
            self.text(20, y + 42, call['id'], 11, VIOLET, limit=378, mono=True)
            self.line(20, y + 58, 400)
            y += 79
        return self.pager(y, len(records))
