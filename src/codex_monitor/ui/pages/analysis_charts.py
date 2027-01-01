"""Token history, date navigation and product breakdowns."""

from collections import Counter
from datetime import date

from codex_monitor.ui.date_picker import DatePicker
from codex_monitor.ui.pages.account_display import DAY, SOURCES, percent
from codex_monitor.ui.style import (
    AMBER,
    INK,
    LINE,
    MINT,
    SOFT,
    VIOLET,
    amount,
)

SURFACES = {
    'desktop_app': 'Codex 桌面',
    'work_desktop': 'Work 桌面',
    'work_web': 'Work 网页',
    'work_mobile': 'Work 手机',
}
COLORS = [MINT, VIOLET, '#69b3ff', AMBER, SOFT]


class AnalysisCharts:
    def days_map(self):
        return {
            date.fromisoformat(k): v
            for k, v in self.account_frame[0].get('usage', {}).get('daily', {}).items()
        }

    def bars(self, points, y, height):
        peak = max([v or 0 for _, v in points] + [1])
        w = 378 / max(1, len(points))
        for i, (k, v) in enumerate(points):
            x = 21 + w * (i + 0.5)
            if v is not None:
                h = max(1, height * v / peak)
                self.c.create_rectangle(
                    (x - w * 0.33) * self.scale,
                    (y - h) * self.scale,
                    (x + w * 0.33) * self.scale,
                    y * self.scale,
                    outline='',
                    fill=VIOLET if k == self.focus_day else MINT,
                )
            else:
                self.line(x - 2, y, x + 2, LINE, 2)
            if len(points) <= 7 or i in (0, len(points) // 2, len(points) - 1):
                self.text(min(379, max(40, x)), y + 17, k.strftime('%m/%d'), 10, SOFT, False, 'center')
            self.action(x - w / 2, y - height, w, height + 25, lambda day=k: self.inspect_day(day))
            self.tips[self.targets[-1]] = f'{k}   ·   ' + (
                amount(v) + ' Token' if v is not None else '无记录'
            )

    def inspect_day(self, day):
        self.focus_day = day
        if self.page in ('overview', 'summary'):
            self.analysis_mode = 0
            self.span = 7
            self.graph = '日'
            self.navigate('analysis')
        else:
            self.draw()

    def set_span(self, span):
        if span == -1:
            if self.modal:
                return
            today = date.today()
            start = today - DAY * (self.span - 1) if self.span > 0 else min(self.days_map(), default=today)
            dates = self.custom if self.span == -1 else (start, today)
            chosen = DatePicker(self, *dates).show()
            if chosen is None:
                return
            self.custom = chosen
        self.choose(span=span, focus_day=None)

    def analysis(self):
        self.header('用量分析')
        self.tabs(
            122,
            {0: 'Token 趋势', 1: '产品消耗', 2: '模型与活动'},
            self.analysis_mode,
            lambda k: self.choose(analysis_mode=k),
        )
        if self.analysis_mode:
            return self.products()
        self.field(
            166,
            '时间范围',
            {7: '7 天', 30: '30 天', 90: '90 天', 0: '全部', -1: '自定义'},
            self.span,
            self.set_span,
        )
        days = self.days_map()
        if not days:
            return self.paragraph(210, '暂无账户记录，请在数据源页检查同步状态。')
        end = date.today()
        start = end - DAY * (self.span - 1) if self.span > 0 else min(days)
        if self.span == -1:
            start, end = self.custom
        valid = {k: v for k, v in days.items() if start <= k <= end}
        self.text(
            20, 209, f'{start}   —   {end}    ·    {len(valid)} / {(end - start).days + 1} 天有记录', 12, SOFT
        )
        self.text(20, 245, amount(sum(valid.values()) if valid else None), 23, INK, True, mono=True)
        self.text(400, 245, '已记录 Token', 12, SOFT, False, 'e')
        if valid:
            self.text(
                20,
                276,
                f'有记录日均  {sum(valid.values()) / len(valid):,.0f}      峰值  {max(valid.values()):,}',
                12,
                SOFT,
            )
        self.tabs(
            313, {k: k for k in ('日', '周', '月', '区间累计')}, self.graph, lambda k: self.choose(graph=k)
        )
        series = {}
        total = 0
        for i in range((end - start).days + 1):
            day = start + DAY * i
            key = (
                day - DAY * day.weekday()
                if self.graph == '周'
                else day.replace(day=1)
                if self.graph == '月'
                else day
            )
            series.setdefault(key, None)
            if day in valid:
                total += valid[day]
                series[key] = total if self.graph == '区间累计' else (series[key] or 0) + valid[day]
        self.bars(list(series.items()), 457, 105)
        k = self.focus_day
        self.text(
            20,
            506,
            (f'{k}   ·   ' + (amount(series[k]) + ' Token' if series[k] is not None else '无记录'))
            if k in series
            else '悬停查看数值 · 周/月按区间内记录汇总',
            12,
            MINT,
        )
        if self.indicators.get(('analysis', 313)) in self.indicator_moves:
            self.c.addtag_all('chart_area')
            self.slide_end = 530
        self.text(20, 553, '每日活动', 15, INK, True)
        self.text(400, 553, '空框无记录 · 灰色为零', 11, SOFT, False, 'e')
        y = 585
        peak = max([1, *valid.values()])
        first = start - DAY * start.weekday()
        s = self.scale
        for i in range((end - first).days + 1):
            day = first + i * DAY
            if day < start:
                continue
            x = 21 + (i // 7 % 27) * 14
            top = y + (i % 7) * 14 + (i // 189) * 115
            v = valid.get(day)
            color = (
                LINE if not v else ['#234758', '#237770', '#28a391', MINT][min(3, int(4 * (v / peak) ** 0.5))]
            )
            self.c.create_rectangle(
                x * s,
                top * s,
                (x + 11) * s,
                (top + 11) * s,
                fill=color if v is not None else '',
                outline=color,
            )
            self.action(x, top, 13, 13, lambda d=day: self.choose(graph='日', focus_day=d))
            self.tips[self.targets[-1]] = (
                str(day) + '   ·   ' + (amount(v) + ' Token' if v is not None else '无记录')
            )
        if (end - first).days < 105:
            self.text(265, 600, '活动强度', 11, SOFT, True)
            for i, color in enumerate([LINE, '#234758', '#237770', '#28a391', MINT]):
                self.line(272 + i * 25, 631, 278 + i * 25, color, 12)
            self.text(268, 658, '少', 11, SOFT)
            self.text(385, 658, '多', 11, SOFT, False, 'e')
        y += ((end - first).days // 189 + 1) * 115
        for day in sorted(valid, reverse=True)[self.offset : self.offset + 20]:
            y = self.metric(y, str(day), amount(valid[day]))
        return self.pager(y + 12, len(valid))

    def products(self):
        self.tabs(
            165,
            {'week': '最近 7 天', 'month': '最近 30 天'},
            self.window_key,
            lambda k: self.choose(window_key=k, product_day=None),
        )
        block = self.account_frame[0].get(self.window_key)
        if not block:
            return self.paragraph(210, '未取得分类数据，请检查登录状态和接口权限。')
        self.text(20, 207, f"{block['start']}  —  {block['end']}   UTC", 12, SOFT)
        self.text(20, 232, '区间相对值 · 不代表 Token 数或套餐额度', 12, AMBER)
        rows = block['rows']
        if self.analysis_mode == 2:
            self.tabs(
                270,
                {0: '全部', 1: 'Codex 桌面', 2: 'Work'},
                self.activity_scope,
                lambda i: self.choose(activity_scope=i),
            )
            y = 313
            for key, label in [
                ('model', '模型'),
                ('thread_source', '任务来源'),
                ('turn_trigger', '触发方式'),
            ]:
                totals = Counter()
                for row in rows:
                    for a in row['activity']:
                        surface = a['surface'] or ''
                        if self.activity_scope == 1 and surface != 'desktop_app':
                            continue
                        if self.activity_scope == 2 and not surface.startswith('work_'):
                            continue
                        if a['value'] > 0:
                            totals[a[key] or 'unknown'] += a['value']
                self.text(20, y, label + '   /   正值归属记录', 13, INK, True)
                y += 32
                if not totals:
                    y = self.metric(y, '无可用分类', '—')
                for title, v in totals.most_common():
                    self.text(20, y, SOURCES.get(title, title), 12, SOFT, limit=180)
                    self.line(208, y, 208 + 114 * v / max(totals.values()), MINT, 5)
                    self.text(400, y, '<0.01' if v < 0.005 else f'{v:.2f}', 12, INK, True, 'e')
                    y += 29
                y += 18
            return self.paragraph(y, '各维度分别统计，归属记录可能不完整。不得跨维度相加。')
        self.tabs(
            270, {False: '相对消耗', True: '当日构成'}, self.composition, lambda i: self.choose(composition=i)
        )
        for i, title in enumerate([*SURFACES.values(), '其他']):
            self.text(20 + i * 80, 313, title, 11, COLORS[i], True)
        y = 350
        for row in reversed(rows):
            data = row['values']
            parts = [data.get(k, 0) for k in SURFACES] + [
                sum(v for k, v in data.items() if k not in SURFACES)
            ]
            total = sum(parts)
            self.text(20, y, row['day'][5:], 12, MINT if self.product_day == row['day'] else SOFT)
            x = 75
            if total:
                for i, v in enumerate(parts):
                    width = 246 * v / (total if self.composition else max(100, total))
                    if width > 0:
                        self.line(x, y, x + width, COLORS[i], 7)
                    x += width
            self.text(
                400,
                y,
                ('100%' if self.composition else f'{total:.2f}') if total else '0 · 待核',
                12,
                INK,
                False,
                'e',
            )
            self.action(
                14,
                y - 14,
                390,
                28,
                lambda d=row['day']: self.choose(product_day=None if self.product_day == d else d),
            )
            y += 32
            if self.product_day == row['day']:
                for key, v in data.items():
                    if v or key in SURFACES:
                        y = self.metric(
                            y,
                            SURFACES.get(key, key),
                            percent(100 * v / total)
                            if self.composition and total
                            else '—'
                            if self.composition
                            else f'{v:.2f}',
                        )
                y += 12
        return self.paragraph(y, '点击日期展开来源。分类为零可能存在更新延迟，不能据此判断当天无使用。')
