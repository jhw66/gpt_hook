"""Drawer destinations, window modes and hide timer."""

import math
import time
import tkinter as tk

from ttkbootstrap.style.assets import Assets

from codex_monitor.ui.appearance import PaletteCanvas
from codex_monitor.ui.style import AMBER, INK, LINE, MINT, NIGHT, SOFT, TRACK

TOOLS = dict(
    zip(
        "返回 首页 用量 网络 设置 收起 查找 固定 置顶 换边 定时 专注 同步".split(),
        "arrow-left house pie-chart globe gear chevron-left search pin layers arrow-left-right clock moon arrow-repeat".split(),
    )
)
OPTIONAL = ('专注', '同步')


def layout(hidden, height):
    items = [k for k in TOOLS if k not in hidden]
    limit = max(1, int(height // 48))
    if len(items) <= limit:
        return items, []
    priority = ['收起', '返回', '首页', '用量', '网络', '设置', '固定', '置顶'] + items
    keep = list(dict.fromkeys(k for k in priority if k in items))[: limit - 1]
    return [k for k in items if k in keep] + ['更多'], [k for k in items if k not in keep]


class Rail:
    timer_seconds = 0
    timer_idle = False
    timer_alarm = None
    timer_origin = None

    def set_tools(self, hidden, reset=False):
        m = self.m
        hidden = set(hidden)
        m.config['hidden_tools'] = sorted(hidden)
        if '专注' in hidden:
            m.quiet = False
            m.tray_only = False
            m.top_bar.refresh()
        if '定时' in hidden:
            self.stop_timer()
        if '固定' in hidden:
            m.pin.set(False)
        if '查找' in hidden:
            self.searching = False
            if self.query.get():
                self.query.set('')
            if self.dir_query.get():
                self.dir_query.set('')
        if reset or '置顶' in hidden:
            m.topmost = reset
        self.apply_layer()
        m.save()
        self.draw()

    def tool_settings(self):
        hidden = self.m.config.get('hidden_tools', OPTIONAL)

        def toggle(name):
            keys = set(hidden)
            keys.symmetric_difference_update([name])
            self.set_tools(keys)

        self.text(20, 127, '工具栏入口', 16, INK, True)
        self.text(
            399, 127, f'显示 {sum(k not in hidden for k in TOOLS)} / {len(TOOLS)}', 11, SOFT, False, 'e'
        )
        y = 167
        for title, names in (
            ('页面与历史', list(TOOLS)[:5]),
            ('窗口与查找', list(TOOLS)[5:11]),
            ('快捷工具', OPTIONAL),
        ):
            self.text(20, y, title, 12, MINT, True)
            y += 38
            for i, name in enumerate(names):
                x = 20 + 194 * (i % 2)
                row = y + 48 * (i // 2)
                enabled = name not in hidden
                self.card(x, row - 20, 186, 40, '#101a2e')
                self.text(x + 15, row, name, 13, INK if enabled else SOFT, True)
                self.switch_mark(x + 132, row, enabled)
                self.action(x, row - 20, 186, 40, lambda n=name: toggle(n))
            y += 48 * ((len(names) + 1) // 2)
        self.button(
            20,
            y,
            380,
            '恢复默认工具栏',
            lambda: self.confirm('恢复默认工具栏', lambda: self.set_tools(OPTIONAL, reset=True)),
            True,
        )
        self.timer_y = y + 62
        if '定时' in hidden:
            return y + 40
        return self.timer_settings(self.timer_y)

    def timer_settings(self, y):
        if not hasattr(self, 'timer_draft'):
            self.timer_draft = dict(idle=False, seconds=60)
        draft = self.timer_draft
        self.text(20, y, '定时隐藏', 16, INK, True)
        self.text(398, y, self.timer_label(), 12, MINT, True, 'e')
        self.c.addtag_withtag('timer-value', self.c.find_all()[-1])

        def set_option(key, value):
            draft[key] = value
            self.draw()

        self.field(
            y + 47,
            '触发方式',
            {False: '倒计时', True: '空闲后'},
            draft['idle'],
            lambda v: set_option('idle', v),
        )
        seconds = draft['seconds']
        options = {10: '10 秒', 30: '30 秒', 60: '1 分钟', 300: '5 分钟', 600: '10 分钟'}
        self.segments(20, y + 94, 380, options, seconds, lambda v: set_option('seconds', v))
        self.text(20, y + 139, '自定时长', 13, INK, True)
        self.card(112, y + 123, 288, 32)
        if not hasattr(self, 'seconds_entry'):
            self.seconds_entry = tk.Entry(
                self.body, justify='right', bd=0, highlightthickness=0, relief='flat'
            )
            self.seconds_entry._tb_no_autostyle = True
            self.seconds_entry.bind('<MouseWheel>', self.scroll)
            self.seconds_entry.bind('<Return>', lambda e: self.start_timer())
            self.seconds_entry.bind('<KeyRelease>', self.edit_seconds)
        entry = self.seconds_entry
        entry.configure(
            font=self.font(13), bg=self.colors[TRACK], fg=self.colors[INK], insertbackground=self.colors[MINT]
        )
        if entry.get() != str(seconds):
            entry.delete(0, 'end')
            entry.insert(0, str(seconds))
        s = self.scale
        self.c.create_window(122 * s, (y + 139) * s, window=entry, width=232 * s, height=24 * s, anchor='w')
        entry.lift()
        self.text(384, y + 139, '秒', 12, SOFT, False, 'e')
        self.text(20, y + 183, '到时自动隐藏至托盘' if self.m.quiet else '到时收起至屏幕边缘', 12, SOFT)
        if self.timer_seconds:
            self.button(20, y + 235, 130, '取消定时', lambda: self.arm(False, 0), tone=AMBER)
            self.button(162, y + 235, 238, '更新定时', self.start_timer, True)
        else:
            self.button(20, y + 235, 380, '开始定时', self.start_timer, True)
        return y + 271

    def edit_seconds(self, event):
        value = self.seconds_entry.get()
        if event.keysym == 'Return' or str(self.timer_draft['seconds']) == value:
            return
        self.timer_draft['seconds'] = value
        self.draw()

    def start_timer(self):
        raw = self.seconds_entry.get().strip()
        if not raw.isdecimal() or len(raw) > 5 or not 1 <= int(raw) <= 86400:
            self.c.itemconfigure('timer-value', text='请输入 1 至 86400 秒')
            self.seconds_entry.focus_set()
            return
        self.timer_draft['seconds'] = int(raw)
        self.arm(**self.timer_draft)

    def run_tool(self, k):
        m = self.m
        if k == '返回':
            return self.back()
        if k == '首页':
            return self.navigate('summary')
        if k == '用量':
            return self.navigate('overview' if self.account else 'home')
        if k == '同步':
            if self.account:
                self.sync_now()
        elif k == '置顶':
            m.topmost = not m.topmost
            self.apply_layer()
            m.save()
            self.draw_rail()
        elif k in ('定时', '专注'):
            self.quick_tool(k)
        else:
            {
                '设置': self.settings,
                '网络': self.open_network,
                '收起': self.tuck,
                '查找': self.find,
                '固定': self.toggle_pin,
                '换边': self.swap,
            }[k]()

    def more_tools(self):
        if self.modal or not self.overflow:
            return
        s = self.scale
        cols = 1 if (54 + 44 * len(self.overflow)) * s <= self.h else 2
        rows = math.ceil(len(self.overflow) / cols)
        width, height = 150 * cols + 20, 54 + 44 * rows
        menu = PaletteCanvas(self.body, self.colors, bg=self.colors[NIGHT], highlightthickness=0)
        menu.place(
            relx=int(self.left),
            rely=1,
            x=round((-9 if self.left else 9) * s),
            y=-round(8 * s),
            anchor='se' if self.left else 'sw',
            width=round(width * s),
            height=round(height * s),
        )
        menu.create_rectangle(1, 1, width * s - 1, height * s - 1, outline=LINE, width=2 * s)
        menu.create_text(24 * s, 24 * s, text='更多工具', fill=INK, anchor='w', font=self.font(14, True))
        menu.create_text((width - 24) * s, 24 * s, text='×', fill=SOFT, font=self.font(18), tags='close')
        menu.tag_bind('close', '<Button-1>', lambda e: menu.destroy())
        selected = None

        def choose(name):
            nonlocal selected
            selected = name
            menu.destroy()

        assets = Assets(self.m.style)
        images = []
        for i, k in enumerate(self.overflow):
            x, y = 14 + 150 * (i % cols), 66 + 44 * (i // cols)
            color = '#60718e' if k in self.disabled_tools else MINT if k in self.lit_tools else INK
            tag = 'tool' + str(i)
            item = self.card(x, y - 18, 142, 36, TRACK, 10, menu)
            menu.addtag_withtag(tag, item)
            images.append(
                assets.icon(TOOLS[k], max(10, round(16 * s / assets.scaling.factor)), self.colors[color])
            )
            menu.create_image((x + 23) * s, y * s, image=images[-1], tags=tag)
            menu.create_text(
                (x + 46) * s, y * s, text=k, fill=color, anchor='w', font=self.font(13, True), tags=tag
            )
            if k in self.lit_tools:
                menu.create_text((x + 120) * s, y * s, text='✓', fill=color, font=self.font(13), tags=tag)
            if k not in self.disabled_tools:
                menu.tag_bind(tag, '<Button-1>', lambda e, n=k: choose(n))
                menu.tag_bind(tag, '<Enter>', lambda e: menu.configure(cursor='hand2'))
                menu.tag_bind(tag, '<Leave>', lambda e: menu.configure(cursor=''))
        self.show_layer(menu, dismiss_outside=True)
        if selected:
            self.run_tool(selected)

    def draw_rail(self):
        m = self.m
        s = self.scale
        h = self.h / s
        shown, self.overflow = layout(m.config.get('hidden_tools', OPTIONAL), h)
        active = {'summary': '首页', 'network': '网络', 'settings': '设置', 'sources': '设置'}.get(
            self.page, '用量'
        )
        lit = {active}
        if m.pin.get():
            lit.add('固定')
        if m.topmost:
            lit.add('置顶')
        if getattr(m, 'quiet', False):
            lit.add('专注')
        if self.timer_seconds:
            lit.add('定时')
        disabled = set()
        if not self.can_back():
            disabled.add('返回')
        if not self.account or self.account.busy:
            disabled.add('同步')
        self.disabled_tools = disabled
        self.lit_tools = lit
        update = getattr(getattr(m, 'updates', None), 'badge', False)
        key = (s, h, self.left, shown, active, lit, disabled, update)
        if key == self.rail_layout:
            return
        self.rail_layout = key
        rail = self.rail
        rail.delete('all')
        assets = Assets(m.style)
        self.rail_actions = []
        self.rail_images = []
        step = min(56, h / max(1, len(shown)))
        for i, k in enumerate(shown):
            y = (i + 0.5) * step
            if k == '收起':
                y = max(y, min(h / 2, h - step * (len(shown) - i - 0.5)))
            elif k not in list(TOOLS)[:5]:
                y = h - step * (len(shown) - i - 0.5)
            color = '#60718e' if k in disabled else MINT if k in lit or k == '收起' else SOFT
            if k == active:
                rail.create_line(2 * s, (y - 15) * s, 2 * s, (y + 15) * s, width=3 * s, fill=MINT)
            name = TOOLS.get(k, 'three-dots')
            if k == '收起' and not self.left:
                name = 'chevron-right'
            image = assets.icon(
                name, max(10, round(17 * s / assets.scaling.factor)), self.colors.get(color, color)
            )
            self.rail_images.append(image)
            rail.create_image(self.rw / 2, (y - 7) * s, image=image)
            rail.create_text(self.rw / 2, (y + 11) * s, text=k, font=self.font(10, k in lit), fill=color)
            if update and k == '设置':
                x = self.rw / 2 + 10 * s
                rail.create_oval(x, (y - 19) * s, x + 6 * s, (y - 13) * s, fill='#ff847e', outline='')
            if k not in disabled:
                self.rail_actions.append(
                    (y, self.more_tools if k == '更多' else lambda n=k: self.run_tool(n))
                )

    def quick_tool(self, k):
        if k == '定时':
            return self.timer_menu()
        self.m.quiet = not self.m.quiet
        self.hover_leave(immediate=True)
        self.m.top_bar.refresh()
        if self.page == 'settings' and self.settings_tab == 4:
            self.draw()
        else:
            self.draw_rail()

    def timer_label(self):
        if not self.timer_seconds:
            return '关闭'
        if self.m.deadline is None:
            label = f'移出后 {self.timer_seconds} 秒'
        else:
            left = max(0, math.ceil(self.m.deadline - time.monotonic()))
            label = ('空闲剩余 ' if self.timer_idle else '倒计时 ') + str(left) + ' 秒'
        draft = self.timer_draft
        if draft['idle'] != self.timer_idle or str(draft['seconds']) != str(self.timer_seconds):
            return '待更新 · 当前' + label
        return label

    def set_deadline(self, deadline):
        if self.timer_alarm is not None:
            self.panel.after_cancel(self.timer_alarm)
            self.timer_alarm = None
        self.m.deadline = deadline
        if deadline is not None:

            def ring():
                self.timer_alarm = None
                self.timer_tick()

            self.timer_alarm = self.panel.after(max(1, math.ceil((deadline - time.monotonic()) * 1000)), ring)

    def stop_timer(self):
        self.timer_idle = False
        self.timer_seconds = 0
        self.set_deadline(None)

    def arm(self, idle, seconds):
        self.stop_timer()
        if seconds:
            self.timer_idle, self.timer_seconds = idle, seconds
            self.timer_draft = dict(idle=idle, seconds=seconds)
            if idle:
                self.track_pointer()
            else:
                self.set_deadline(time.monotonic() + seconds)
        self.draw_rail()
        if self.page == 'settings' and self.settings_tab == 4:
            self.draw()

    def timer_menu(self):
        if self.page == 'settings' and self.subpage and not self.leave_editor():
            return
        # A toolbar shortcut can jump between two tabs on the same page.
        # Keep the original tab on repeated clicks, without growing history.
        if self.page == 'settings' and self.timer_origin is None:
            self.timer_origin = (self.settings_tab, 0 if self.subpage else self.c.yview()[0])
        self.settings_tab = 4
        self.subpage = None
        self.settings()
        self.draw()
        self.jump_to((self.timer_y - 30) * self.scale / self.content_height)

    def track_pointer(self, event=None):
        if not self.timer_idle:
            return
        # Compare the whole panel, so crossing a child Entry or the rail
        # does not count as leaving the window.
        p = self.panel
        x, y = p.winfo_pointerxy() if event is None else (event.x_root, event.y_root)
        dx, dy = x - p.winfo_rootx(), y - p.winfo_rooty()
        inside = 0 <= dx < p.winfo_width() and 0 <= dy < p.winfo_height()
        waiting = inside or self.mode != 'panel' or not p.winfo_ismapped() or 'dock' in self.animations
        if waiting and self.m.deadline is not None:
            self.set_deadline(None)
        elif not waiting and self.m.deadline is None:
            self.set_deadline(time.monotonic() + self.timer_seconds)
        else:
            return
        self.update_timer_label()

    def update_timer_label(self):
        if self.page == 'settings' and self.settings_tab == 4:
            self.c.itemconfigure('timer-value', text=self.timer_label())

    def timer_tick(self):
        m = self.m
        if not self.timer_seconds:
            return
        self.track_pointer()
        self.update_timer_label()
        if m.deadline is None:
            return
        if time.monotonic() < m.deadline or self.modal or self.dragging:
            return
        if self.panel.tk.call('grab', 'current', self.panel._w):
            return
        self.stop_timer()
        self.draw_rail()
        if self.page == "settings" and self.settings_tab == 4:
            self.draw()
        if m.quiet:
            self.hide_to_tray()
        else:
            self.tuck()

    def hide_to_tray(self):
        self.cancel('dock')
        self.cancel('scroll')
        self.hover_leave(immediate=True)
        self.mode = 'hidden'
        self.track_pointer()
        self.open_amount = 0
        self.panel.withdraw()
        self.handle.withdraw()
        self.preview_window.withdraw()
        self.m.tray_only = True
        self.m.top_bar.hide()
