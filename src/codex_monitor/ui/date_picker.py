"""Mouse-first date range picker confined to the sidebar viewport."""

from calendar import monthrange
from datetime import date, timedelta

from codex_monitor.ui.appearance import PaletteCanvas
from codex_monitor.ui.style import AMBER, INK, LINE, MINT, NIGHT, SOFT, TRACK


class DatePicker:
    def __init__(self, drawer, start, end):
        self.drawer = drawer
        self.start, self.end = start, end
        self.today = date.today()
        self.month = start.replace(day=1)
        self.select_end = False
        self.result = None
        self.s = min(drawer.scale, (drawer.h - 14) / 430)
        self.view = PaletteCanvas(drawer.body, drawer.colors, bg=drawer.colors[NIGHT], highlightthickness=0)
        self.view.place(
            relx=0.5, rely=0.5, anchor='center', width=round(392 * self.s), height=round(430 * self.s)
        )
        self.actions = {}
        self.view.bind('<Button-1>', self.click)
        self.view.bind('<Motion>', lambda e: self.view.configure(cursor='hand2' if self.action() else ''))
        self.view.bind('<Return>', self.apply)
        self.view.bind('<MouseWheel>', lambda e: self.shift(-1 if e.delta > 0 else 1))
        self.view.bind('<Left>', lambda e: self.shift(-1))
        self.view.bind('<Right>', lambda e: self.shift(1))

    def show(self):
        self.draw()
        self.drawer.show_layer(self.view, dismiss_outside=True)
        return self.result

    def apply(self, event=None):
        self.result = self.start, self.end
        self.view.destroy()

    def shift(self, delta):
        year, month = divmod(self.month.year * 12 + self.month.month - 1 + delta, 12)
        target = date(year, month + 1, 1)
        if date(2000, 1, 1) <= target <= self.today:
            self.month = target
            self.draw()

    def edit(self, end):
        self.select_end = end
        self.month = (self.end if end else self.start).replace(day=1)
        self.draw()

    def pick(self, day):
        if self.select_end and day >= self.start:
            self.end = day
            self.select_end = False
        else:
            self.start = day
            self.end = max(self.end, day)
            self.select_end = True
        self.draw()

    def label(self, x, y, text, size=13, color=INK, bold=False, tag=''):
        f = self.drawer.font(round(size * self.s / self.drawer.scale), bold)
        self.view.create_text(x * self.s, y * self.s, text=text, font=f, fill=color, tags=tag)

    def button(self, tag, x, y, w, h, label, fn, fill=TRACK):
        v, s = self.view, self.s
        r = min(8, h / 3)
        a, b = x - w / 2, y - h / 2
        c, d = x + w / 2, y + h / 2
        points = (
            a + r,
            b,
            c - r,
            b,
            c,
            b,
            c,
            b + r,
            c,
            d - r,
            c,
            d,
            c - r,
            d,
            a + r,
            d,
            a,
            d,
            a,
            d - r,
            a,
            b + r,
            a,
            b,
        )
        v.create_polygon(*(n * s for n in points), smooth=True, fill=fill, outline='', tags=tag)
        self.label(x, y, label, 13, NIGHT if fill in (MINT, AMBER) else INK, True, tag)
        self.actions[tag] = fn

    def action(self):
        return next((self.actions[t] for t in self.view.gettags('current') if t in self.actions), None)

    def click(self, event):
        fn = self.action()
        if fn:
            fn()
            return 'break'

    def draw(self):
        v, s = self.view, self.s
        self.actions.clear()
        v.delete('all')
        v.configure(cursor='')
        v.create_rectangle(1, 1, 392 * s - 1, 430 * s - 1, outline=LINE, width=2 * s)
        self.label(196, 26, '自定义日期范围', 16, INK, True)
        for i, (name, day) in enumerate((('开始', self.start), ('结束', self.end))):
            self.button(
                'endpoint' + str(i),
                104 + 184 * i,
                67,
                176,
                36,
                f'{name}   {day}',
                lambda n=i: self.edit(bool(n)),
                MINT if self.select_end == i else TRACK,
            )
        m = self.month
        self.label(196, 113, f'{m.year} 年 {m.month} 月', 14, INK, True)
        for x, delta, mark in ((34, -12, '«'), (79, -1, '‹'), (313, 1, '›'), (358, 12, '»')):
            months = (self.today.year - m.year) * 12 + self.today.month - m.month
            if -(m.year - 2000) * 12 - m.month + 1 <= delta <= months:
                self.button('shift' + str(delta), x, 113, 36, 30, mark, lambda n=delta: self.shift(n))
            else:
                self.label(x, 113, mark, 15, LINE)
        for i, name in enumerate('一二三四五六日'):
            self.label(40 + i * 52, 153, name, 12, SOFT)
        for i in range(monthrange(m.year, m.month)[1]):
            day = m + timedelta(days=i)
            row, col = divmod(m.weekday() + i, 7)
            x, y = 40 + col * 52, 183 + row * 34
            if day > self.today:
                self.label(x, y, day.day, 13, LINE)
                continue
            color = (
                MINT if day in (self.start, self.end) else '#13404a' if self.start < day < self.end else NIGHT
            )
            self.button('day' + str(day.day), x, y, 48, 30, day.day, lambda d=day: self.pick(d), color)
        self.button('cancel', 87, 397, 142, 36, '取消', v.destroy, AMBER)
        self.button('apply', 274, 397, 204, 36, '应用范围', self.apply, MINT)
