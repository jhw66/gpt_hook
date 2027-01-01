"""Palette-aware canvas controls and embedded numeric editors."""

import tkinter as tk

import ttkbootstrap as ttk

from codex_monitor.ui.appearance import PaletteCanvas
from codex_monitor.ui.style import AMBER, INK, LINE, MINT, NIGHT, SOFT, TRACK, VIOLET


def initialize(root):
    # The singleton belongs to one Tcl interpreter, including its image cache.
    old = ttk.Style.instance
    if old is not None and old.master.tk is not root.tk:
        ttk.Style.instance = None
    return ttk.Style('bootstrap-dark')


class Controls:
    def card(self, x, y, width, height, fill=TRACK, radius=11, canvas=None):
        s = self.scale
        r = min(radius, width / 2, height / 2)
        right, bottom = x + width, y + height
        points = (
            x + r,
            y,
            right - r,
            y,
            right,
            y,
            right,
            y + r,
            right,
            bottom - r,
            right,
            bottom,
            right - r,
            bottom,
            x + r,
            bottom,
            x,
            bottom,
            x,
            bottom - r,
            x,
            y + r,
            x,
            y,
        )
        return (canvas or self.c).create_polygon(
            *(v * s for v in points), smooth=True, splinesteps=16, fill=fill, outline=''
        )

    def button(self, x, y, width, label, fn, primary=False, *, tone=None):
        fill = tone or (MINT if primary else TRACK)
        self.card(x, y - 17, width, 34, fill, 10)
        self.text(
            x + width / 2, y, label, 12, INK if fill == TRACK else NIGHT, True, 'center', limit=width - 10
        )
        self.action(x, y - 17, width, 34, fn)

    def copy_value(self, value):
        if not value:
            return
        text = str(value)
        try:
            self.panel.clipboard_clear()
            self.panel.clipboard_append(text)
            copied = self.panel.clipboard_get().replace('\r\n', '\n') == text.replace('\r\n', '\n')
        except tk.TclError:
            copied = False
        self.feedback('✓  复制成功' if copied else '复制失败，请重试', copied)

    def feedback(self, text, success=True):
        if getattr(self, 'toast', None) is not None:
            self.panel.after_cancel(self.toast_timer)
            self.toast.destroy()
        # A child of the viewport stays visible even at the end of a long adapter list.
        self.toast = tk.Label(
            self.body,
            text=text,
            bg=self.colors[MINT if success else AMBER],
            fg=self.colors[NIGHT],
            font=self.font(13, True),
            padx=round(19 * self.scale),
            pady=round(9 * self.scale),
        )
        self.toast._tb_no_autostyle = True
        self.toast.place(relx=0.5, rely=1, y=-round(24 * self.scale), anchor='s')
        self.toast.lift()

        def clear():
            self.toast.destroy()
            self.toast = None

        self.toast_timer = self.panel.after(1500, clear)

    def show_layer(self, layer, *, dismiss_outside=False):
        # Keep modal input, including Escape, local to the current viewport.
        if dismiss_outside:

            def outside(e):
                if not layer.winfo_exists():
                    return
                if not (0 <= e.x < layer.winfo_width() and 0 <= e.y < layer.winfo_height()):
                    layer.destroy()
                return 'break'

            layer.bind('<Button-1>', outside, add='+')
            layer.bind('<Escape>', lambda e: layer.destroy())
        layer.bindtags((layer._w,))
        self.dialog = layer
        self.modal = True
        self.dragging = False
        try:
            tk.Misc.lift(layer)
            layer.update_idletasks()
            layer.focus_set()
            layer.grab_set()
            layer.wait_window()
        finally:
            self.modal = False
            self.dialog = None
            if self.c.winfo_exists():
                self.c.focus_set()

    def prompt(self, title, options):
        # A local grab keeps every choice inside the panel, including at high DPI.
        if self.modal:
            return None
        s = self.scale
        layer = PaletteCanvas(self.body, self.colors, bg=self.colors[NIGHT], highlightthickness=0)
        layer.place(relx=0.5, rely=0.5, anchor='center', width=round(392 * s), height=round(156 * s))
        layer.create_rectangle(1, 1, 392 * s - 1, 156 * s - 1, outline=LINE, width=2 * s)
        layer.create_text(
            196 * s,
            36 * s,
            text=self.fit_text(title, 16, True, False, 352),
            font=self.font(16, True),
            fill=INK,
        )
        result = None

        def finish(value):
            nonlocal result
            result = value
            layer.destroy()
            return 'break'

        step = 360 / len(options)
        for i, (label, value, tone) in enumerate(options):
            x = 16 + i * step
            tag = 'choice' + str(i)
            item = self.card(x + 5, 96, step - 10, 38, tone, 10, layer)
            layer.addtag_withtag(tag, item)
            layer.create_text(
                (x + step / 2) * s,
                115 * s,
                text=label,
                font=self.font(13, True),
                fill=INK if tone == TRACK else NIGHT,
                tags=tag,
            )
            layer.tag_bind(tag, '<Button-1>', lambda e, v=value: finish(v))
            layer.tag_bind(tag, '<Enter>', lambda e: layer.configure(cursor='hand2'))
            layer.tag_bind(tag, '<Leave>', lambda e: layer.configure(cursor=''))
        layer.create_text(
            196 * s,
            65 * s,
            text='此操作会替换当前设置' if len(options) == 2 else '尚有未保存的修改',
            font=self.font(11),
            fill=SOFT,
        )
        layer.bind('<Escape>', lambda e: finish(None))
        layer.bind('<Return>', lambda e: finish(None))
        self.show_layer(layer)
        return result

    def confirm(self, title, fn):
        if self.prompt('确认' + title + '？', [('取消', False, TRACK), ('确认', True, AMBER)]):
            fn()

    def settings_header(self):
        self.text(20, 28, '侧栏设置', 19, INK, True)
        for name, x, color in [('重启', 204, VIOLET), ('退出', 306, MINT)]:
            armed = getattr(self, 'pending_power', None) == name
            prefix = '再点' if self.scale < 0.9 else '再次点击'
            warning = AMBER if self.m.config.get('accent') == 'rose' else '#ff787c'
            self.button(
                x,
                28,
                94,
                (prefix if armed else '') + name,
                lambda key=name: self.power_click(key),
                tone=warning if armed else color,
            )
            if armed:
                self.power_target = self.targets[-1]

    def cancel_other_power(self, target=None):
        if getattr(self, 'pending_power', None) and (target is None or target is not self.power_target):
            self.disarm_power()
            self.draw()

    def disarm_power(self):
        if getattr(self, 'power_timer', None):
            self.panel.after_cancel(self.power_timer)
        self.power_timer = self.pending_power = self.power_target = None

    def power_click(self, name):
        execute = getattr(self, 'pending_power', None) == name
        self.disarm_power()
        if execute:
            self.draw()
            if self.leave_editor():
                if name == '重启':
                    self.m.restart()
                else:
                    self.m.exit()
            return
        self.pending_power = name

        def expire():
            self.pending_power = self.power_timer = self.power_target = None
            if self.page == 'settings':
                self.draw()

        self.power_timer = self.panel.after(4000, expire)
        self.draw()

    def segments(self, x, y, width, values, current, change):
        self.card(x, y - 17, width, 34, TRACK, 11)
        step = (width - 6) / len(values)
        for i, (key, label) in enumerate(values.items()):
            left = x + 3 + i * step
            selected = current == key
            if selected:
                self.card(left, y - 14, step, 28, MINT, 8)
            self.text(
                left + step / 2, y, label, 12, NIGHT if selected else INK, selected, 'center', limit=step - 4
            )
            self.action(left, y - 17, step, 34, lambda k=key: change(k))

    def field(self, y, label, values, current, change, x=112):
        self.text(20, y, label, 13, INK, True)
        self.segments(x, y, 400 - x, values, current, change)

    def switch_mark(self, x, y, on):
        self.line(x + 10, y, x + 30, MINT if on else LINE, 20)
        center = x + (30 if on else 10)
        s = self.scale
        self.c.create_oval(
            (center - 7) * s,
            (y - 7) * s,
            (center + 7) * s,
            (y + 7) * s,
            fill=NIGHT if on else SOFT,
            outline='',
        )

    def toggle(self, y, label, on, fn):
        self.text(20, y, label, 13, INK, True)
        self.switch_mark(358, y, on)
        self.action(16, y - 19, 388, 38, fn)

    def link_row(self, y, label, fn, value=''):
        self.text(20, y, label, 13, INK, True)
        self.text(397, y, str(value) + '   ›', 12, SOFT, False, 'e', limit=210)
        self.action(16, y - 21, 388, 42, fn)
        self.line(20, y + 22, 400, LINE)
