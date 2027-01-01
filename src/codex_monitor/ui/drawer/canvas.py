from tkinter import font

from codex_monitor.ui.style import INK, LINE, MINT, NIGHT, SOFT, TRACK
from codex_monitor.usage.reports import bounds


class Drawing:
    def font(self, size, bold=False, mono=False, edge=False):
        scale = self.m.dpi_scale if edge else self.scale
        key = (size, bold, mono, scale, edge)
        if key not in self.fonts:
            # Small Chinese labels and chart ticks break up below 11 physical pixels.
            pixels = round(size * scale)
            if not edge and size >= 10:
                pixels = max(11, pixels)
            self.fonts[key] = font.Font(
                root=self.panel,
                family='Consolas' if mono else 'Microsoft YaHei UI',
                size=-max(1, pixels),
                weight='bold' if bold else 'normal',
            )
        return self.fonts[key]

    def fit_text(self, value, size, bold, mono, limit, *, edge=False):
        f = self.font(size, bold, mono, edge)
        scale = self.m.dpi_scale if edge else self.scale
        value = str(value).replace('\n', ' ')
        if limit:
            key = (size, bold, mono, limit, scale, value, edge)
            if key in self.label_cache:
                value = self.label_cache[key]
            else:
                if f.measure(value) > limit * scale:
                    lo, hi = 0, len(value)
                    while lo < hi:
                        mid = (lo + hi + 1) // 2
                        if f.measure(value[:mid] + '…') <= limit * scale:
                            lo = mid
                        else:
                            hi = mid - 1
                    value = value[:lo] + '…'
                if len(self.label_cache) >= 512:
                    self.label_cache.pop(next(iter(self.label_cache)))
                self.label_cache[key] = value
        return value

    def text(self, x, y, value, size=12, color=INK, bold=False, anchor='w', limit=None, mono=False):
        value = self.fit_text(value, size, bold, mono, limit) if limit else str(value).replace('\n', ' ')
        self.c.create_text(
            x * self.scale,
            y * self.scale,
            text=value,
            font=self.font(size, bold, mono),
            fill=color,
            anchor=anchor,
        )

    def line(self, x, y, end, color=LINE, width=1):
        s = self.scale
        return self.c.create_line(
            x * s, y * s, end * s, y * s, width=max(1, width * s), capstyle='round', fill=color
        )

    def action(self, x, y, width, height, func):
        self.targets.append((x, y, x + width, y + height, func))

    def pill(self, x, y, width, label, func, active=False):
        self.line(x + 14, y, x + width - 14, MINT if active else TRACK, 28)
        self.text(x + width / 2, y, label, 12, NIGHT if active else INK, True, 'center')
        self.action(x, y - 14, width, 28, func)

    def target(self, event):
        x, y = event.x / self.scale, self.c.canvasy(event.y) / self.scale
        if y > self.fixed_until and (self.slide_end is None or y < self.slide_end):
            x -= self.slide_x / self.scale
        if self.page == 'home' and 307 <= y <= 407:
            x -= self.chart_x / self.scale
        return next((t for t in reversed(self.targets) if t[0] <= x <= t[2] and t[1] <= y <= t[3]), None)

    def drag_rate(self, event):
        if self.rate_drag:
            self.rate_drag((event.x - self.slide_x) / self.scale)

    def click(self, event):
        if event.widget != self.c:
            return
        self.press_x = (event.x - self.slide_x) / self.scale
        item = self.target(event)
        self.cancel_other_power(item)
        if item:
            item[-1]()

    def motion(self, event):
        if 'scroll' in self.animations:
            return
        if event.widget != self.c or getattr(self, 'module_drag', None):
            return
        item = self.target(event)
        if item is self.hover_target and self.c.find_withtag('hover'):
            return
        self.hover_target = item
        self.c.configure(cursor='hand2' if item else '')
        self.c.delete('hover')
        if item:
            x, y, r, b, _ = item
            if item in self.tips:
                s = self.scale
                top = max(self.c.canvasy(0) + 17 * s, (y - 18) * s)
                self.c.create_line(
                    40 * s, top, 380 * s, top, width=28 * s, capstyle='round', fill=TRACK, tags='hover'
                )
                self.c.create_text(
                    210 * s, top, text=self.tips[item], font=self.font(12, True), fill=MINT, tags='hover'
                )
                return
            if item in self.chart_targets:
                if 'trend' in self.animations:
                    return
                day = self.chart_targets[item]
                start, end = bounds(day, '日' if self.period == '全部' else self.period)
                interval = start.strftime('%Y.%m.%d')
                if start != end:
                    interval += ' – ' + end.strftime('%Y.%m.%d' if start.year != end.year else '%m.%d')
                value = self.report.series.get(day, 0)
                s = self.scale
                self.c.create_line(
                    23 * s,
                    294 * s,
                    397 * s,
                    294 * s,
                    width=30 * s,
                    capstyle='round',
                    fill=TRACK,
                    tags='hover',
                )
                self.c.create_text(
                    210 * s,
                    294 * s,
                    text=f'{interval}   ·   {value:,} token',
                    font=self.font(12, True),
                    fill=MINT,
                    tags='hover',
                )

    def rail_target(self, event):
        return next((func for y, func in self.rail_actions if abs(event.y / self.scale - y) < 24), None)

    def rail_click(self, event):
        self.cancel_other_power()
        action = self.rail_target(event)
        if action:
            action()

    def rail_hover(self, event):
        self.rail.configure(cursor='hand2' if self.rail_target(event) else '')

    def title(self, label, sub=''):
        self.text(20, 31, label, 18, INK, True, limit=377)
        if sub:
            self.text(20, 61, sub, 12, SOFT, limit=380)

    def wrapped_label(self, x, y, width, text, size, color=INK, bold=False):
        # Return the bottom edge in the drawer's logical coordinates. Canvas
        # wraps both CJK text and unbroken host names with the actual font.
        s = self.scale
        item = self.c.create_text(
            x * s,
            y * s,
            text=str(text).replace('\n', ' '),
            anchor='nw',
            width=width * s,
            font=self.font(size, bold),
            fill=color,
        )
        return self.c.bbox(item)[3] / s

    def paragraph(self, y, value, color=SOFT):
        item = self.c.create_text(
            20 * self.scale,
            y * self.scale,
            text=value,
            width=376 * self.scale,
            fill=color,
            font=self.font(12),
            anchor='nw',
        )
        return self.c.bbox(item)[3] / self.scale + 12

    def metric(self, y, label, value, color=INK):
        self.text(20, y, label, 12, SOFT)
        available = 380 - self.font(12).measure(label) / self.scale - 12
        if self.font(13, True).measure(str(value)) > available * self.scale:
            return self.wrapped_label(20, y + 13, 376, value, 13, color, True) + 22
        self.text(400, y, value, 13, color, True, 'e')
        return y + 28
