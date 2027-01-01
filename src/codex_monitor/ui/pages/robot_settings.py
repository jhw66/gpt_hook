"""Robot preferences. Edits stay separate from the live Fleet config until saved."""

import logging
import time
import tkinter as tk
from copy import deepcopy

from PIL import ImageTk

from codex_monitor.robots.activities import GREETINGS, GROUPS, PAIRS, rate_key, rates
from codex_monitor.robots.fleet import IDLE_CHANCES
from codex_monitor.robots.sprites import SKINS, sprite
from codex_monitor.ui.style import AMBER, INK, LINE, MINT, NIGHT, SOFT, TRACK

CATEGORIES = {
    'idle': (
        '独处时',
        dict(zip(IDLE_CHANCES, ['慢慢散步', '左右张望', '原地挥手', '翻书阅读', '喝热饮', '伸懒腰'])),
    ),
    'pair': ('双人互动', PAIRS),
    'group': ('集体活动', GROUPS),
    'greet': ('相遇问候', GREETINGS),
}
PRESETS = {'安静': (20, 30, 25, 5), '自然': (39, 60, 50, 10), '活跃': (60, 80, 70, 20)}


def current(cfg):
    idle = {k: cfg.get('robot_idle_' + k, v) for k, v in IDLE_CHANCES.items()}
    return dict(idle=idle, **{k: rates(cfg, k) for k in ('pair', 'group', 'greet')})


def preset(name):
    result = current({})
    for group, total in zip(result.values(), PRESETS[name]):
        base = sum(group.values())
        n = before = 0
        for key, value in group.items():
            n += value
            after = round(n * total / base)
            group[key] = after - before
            before = after
    return result


def mode(cfg):
    return cfg.get('robot_mode', '自然' if current(cfg) == current({}) else '自定义')


def apply_rates(cfg, name, values):
    if mode(cfg) == '自定义' and 'robot_custom' not in cfg:
        cfg['robot_custom'] = current(cfg)
    if name == '自定义':
        cfg['robot_custom'] = deepcopy(values)
    cfg['robot_mode'] = name
    for k, v in values['idle'].items():
        cfg['robot_idle_' + k] = v
    for k in ('pair', 'group', 'greet'):
        cfg[rate_key(k)] = values[k].copy()


class RobotSettings:
    draft = None
    group_open = 'pair'
    dirty = False

    def robot_detail(self, name):
        preview = {self.subpage, name} == {'动作与互动', '动作预览'}
        if not preview and not self.leave_editor():
            return
        self.subpage = name
        self.wardrobe_open = name == '单独换装'
        self.robot_sample = 'jump' if name == '动作预览' else None
        self.sample_start = time.monotonic()
        self.c.yview_moveto(0)
        self.draw()

    def leave_editor(self):
        if self.dirty:
            result = self.prompt(
                '保存自定义动作？', [('取消', None, TRACK), ('放弃修改', False, AMBER), ('保存', True, MINT)]
            )
            if result is None or (result and not self.save_custom()):
                return False
        self.dirty = False
        self.draft = None
        return True

    def save_custom(self):
        cfg = self.m.config
        old = cfg.copy()
        apply_rates(cfg, '自定义', self.draft)
        try:
            self.m.save()
        except OSError:
            cfg.clear()
            cfg.update(old)
            logging.exception('Saving custom robot actions failed')
            self.feedback('保存失败，已保留修改', False)
            return False
        self.dirty = False
        self.m.top_bar.refresh()
        self.draw()
        self.feedback('✓  保存成功')
        return True

    def select_mode(self, name):
        if not self.leave_editor():
            return
        cfg = self.m.config
        if name == '自定义':
            values = cfg.get('robot_custom', current(cfg))
        else:
            values = preset(name)
        apply_rates(cfg, name, values)
        self.m.save()
        self.m.top_bar.refresh()
        self.draw()

    def behavior(self):
        cfg = self.m.config
        selected = mode(cfg)
        self.text(400, 130, '预览动作  ›', 12, MINT, True, 'e')
        self.action(304, 108, 100, 42, lambda: self.robot_detail('动作预览'))
        self.segments(
            20,
            192,
            380,
            {name: name for name in [*PRESETS, '自定义']},
            selected,
            lambda name: self.select_mode(name) if name != selected else None,
        )
        if selected != '自定义':
            for i, (k, (title, _)) in enumerate(CATEGORIES.items()):
                y = 250 + i * 46
                self.text(20, y, title, 13, INK)
                weight = sum(current(cfg)[k].values())
                self.line(120, y, 327, TRACK, 7)
                if weight:
                    self.line(120, y, 120 + 207 * weight / 100, MINT, 7)
                self.text(400, y, f'{weight}%', 13, MINT, True, 'e')
            return 440
        if self.draft is None:
            self.draft = current(cfg)
        y = 250
        self.editors = {}
        self.rate_limits = {}
        self.balances = {}

        def toggle(key):
            self.group_open = None if self.group_open == key else key
            self.draw()

        for k, (title, actions) in CATEGORIES.items():
            opened = self.group_open == k
            self.text(41, y, title, 14, INK, True)
            points = (21, y - 3, 31, y - 3, 26, y + 3) if opened else (23, y - 5, 23, y + 5, 29, y)
            self.c.create_polygon(*(v * self.scale for v in points), fill=SOFT)
            self.balances[k] = self.c.create_text(
                398 * self.scale, y * self.scale, anchor='e', font=self.font(12), fill=SOFT
            )
            self.action(16, y - 20, 388, 40, lambda key=k: toggle(key))
            y += 46
            if opened:
                for a, label in actions.items():
                    self.rate_row(k, a, label, y)
                    y += 44

                def change_group(reset, key=k):
                    self.draft[key] = current({})[key] if reset else dict.fromkeys(self.draft[key], 0)
                    self.draw()

                self.button(
                    20,
                    y,
                    172,
                    '本组清零',
                    lambda fn=change_group: self.confirm('本组清零', lambda: fn(False)),
                    tone=AMBER,
                )
                self.button(
                    216,
                    y,
                    184,
                    '恢复本组默认',
                    lambda fn=change_group: self.confirm('恢复本组默认', lambda: fn(True)),
                    True,
                )
                y += 53
            self.line(20, y - 24, 400, LINE)

        def cancel():
            self.dirty = False
            self.draft = None
            self.draw()

        self.button(20, y, 124, '取消', cancel, tone=AMBER)
        self.button(156, y, 244, '保存自定义', self.save_custom, True)
        self.refresh_rates()
        return y + 42

    def refresh_rates(self):
        for k, item in self.balances.items():
            remaining = 100 - sum(self.draft[k].values())
            self.c.itemconfigure(item, text=('睡觉 ' if k == 'idle' else '不触发 ') + str(remaining) + '%')
        for key, action, bar in self.rate_limits.values():
            group = self.draft[key]
            limit = 100 - sum(group.values()) + group[action]
            x = (104 + 159 * limit / 100) * self.scale
            _, y, _, _ = self.c.coords(bar)
            self.c.coords(bar, x, y, 263 * self.scale, y)
            self.c.itemconfigure(bar, state='hidden' if limit == 100 else 'normal')
        self.dirty = self.draft != current(self.m.config)

    def rate_row(self, k, a, label, y):
        group = self.draft[k]
        self.text(20, y, label, 12, INK)
        s = self.scale
        left, right = 104, 263
        self.line(left, y, right, LINE, 6)
        self.rate_limits[a] = (k, a, self.line(left, y, right, TRACK, 6))
        fill = self.line(left, y, left + 0.1, MINT, 6)
        dot = self.c.create_oval(0, 0, 1, 1, fill=MINT, outline=NIGHT, width=2 * s)
        self.card(280, y - 15, 120, 30, TRACK, 10)
        box = tk.Entry(
            self.c,
            relief='flat',
            bd=0,
            highlightthickness=0,
            justify='right',
            font=self.font(12, True),
            bg=self.colors[TRACK],
            fg=self.colors[INK],
            insertbackground=self.colors[MINT],
        )
        box._tb_no_autostyle = True
        self.controls.append(box)
        self.c.create_window(333 * s, y * s, window=box, width=32 * s, height=22 * s)
        self.text(351, y, '%', 11, SOFT)

        def paint():
            x = left + (right - left) * group[a] / 100
            self.c.coords(fill, left * s, y * s, max(left + 0.1, x) * s, y * s)
            self.c.itemconfigure(fill, state='normal' if group[a] else 'hidden')
            self.c.coords(dot, (x - 8) * s, (y - 8) * s, (x + 8) * s, (y + 8) * s)

        def set_value(raw, typing=False):
            limit = 100 - sum(group.values()) + group[a]
            try:
                n = round(float(raw))
            except (OverflowError, ValueError):
                n = group[a]
            group[a] = max(0, min(limit, n))
            if not typing or n != group[a]:
                box.delete(0, 'end')
                box.insert(0, str(group[a]))
            paint()
            self.refresh_rates()

        def commit(event):
            if box.winfo_exists() and self.draft is not None:
                set_value(box.get())

        box.insert(0, str(group[a]))
        box.bind('<KeyRelease>', lambda e: set_value(box.get(), True) if box.get().isdecimal() else None)
        box.bind('<<Paste>>', lambda e: box.after_idle(commit, None))
        box.bind('<FocusOut>', commit)
        box.bind('<Return>', commit)
        box.bind('<MouseWheel>', self.scroll)
        box.bind('<Button-1>', lambda e: box.after_idle(lambda: box.select_range(0, 'end')))
        for x, step, label in ((295, -1, '−'), (385, 1, '+')):
            self.text(x, y, label, 16, INK, True, 'center')
            self.action(x - 15, y - 17, 30, 34, lambda n=step: set_value(group[a] + n))

        def slide(x):
            set_value((x - left) * 100 / (right - left))

        def begin():
            self.rate_drag = slide
            self.c.focus_set()
            slide(self.press_x)

        self.action(left - 8, y - 16, right - left + 16, 32, begin)
        paint()
        self.editors[a] = (dot, box, set_value)

    def walk_settings(self):
        rows = [
            ('行走速度', 'speed', {0.25: '慢悠悠', 0.5: '轻快', 0.85: '快步'}, 0.5),
            ('途中停留', 'pause', {0: '不停', 1: '1–3 秒', 2: '2–6 秒'}, 1),
            ('跳过同伴', 'idle_jump', (0, 5, 20, 35), 5),
            ('穿过同伴', 'idle_portal', (0, 5, 10, 15), 0),
            ('边界传送', 'idle_edge', (0, 5, 15, 45), 5),
            ('传送冷却', 'cooldown', {n: str(n) + ' 秒' for n in (10, 30, 60)}, 30),
        ]
        for i, (label, key, options, default) in enumerate(rows):
            key = 'robot_' + key
            if isinstance(options, tuple):
                options = {n: str(n) + '%' for n in options}
            self.field(
                194 + 54 * i,
                label,
                options,
                self.m.config.get(key, default),
                lambda n, k=key: self.preference(k, n),
            )
        return 520

    def pick_skin(self, key):
        if key:
            self.m.config['robot_skin'] = key
        self.m.config['robot_shuffle'] = not key
        self.m.top_bar.refresh()
        self.m.save()
        self.draw()

    def robot_settings(self):
        self.skin_images = []
        cfg = self.m.config
        if self.subpage:
            self.text(20, 130, '‹ 返回', 12, MINT, True)
            self.action(16, 108, 83, 42, self.back)
            self.text(210, 130, self.subpage, 16, INK, True, 'center')
            if self.subpage == '行走设置':
                return self.walk_settings()
            if self.subpage == '动作与互动':
                return self.behavior()
            if self.wardrobe_open:
                return self.robot_wardrobe()
            from codex_monitor.ui.pages.robot_preview import show_sample

            return show_sample(self)
        self.toggle(
            131,
            '屏幕边缘机器人',
            cfg.get('top_status', True),
            lambda: self.preference('top_status', not cfg.get('top_status', True)),
        )
        self.text(20, 184, '默认造型', 13, INK, True)
        self.text(400, 184, '单独换装  ›', 12, MINT, True, 'e')
        self.action(285, 162, 115, 43, lambda: self.robot_detail('单独换装'))
        for i, (key, label) in enumerate([*SKINS.items(), (None, '随机')]):
            x = 64 + 97 * i
            active = key == (None if cfg.get('robot_shuffle') else cfg.get('robot_skin', 'pearl'))
            if key:
                img = ImageTk.PhotoImage(sprite(key, round(46 * self.scale)), master=self.c)
                self.skin_images.append(img)
                self.c.create_image(x * self.scale, 238 * self.scale, image=img)
            else:
                self.text(x, 238, '?', 24, SOFT, True, 'center')
            self.text(x, 281, label, 12, MINT if active else SOFT, active, 'center')
            if active:
                self.line(x - 28, 298, x + 28, MINT, 3)
            self.action(x - 44, 209, 88, 92, lambda k=key: self.pick_skin(k))
        self.field(
            345,
            '常驻数量',
            {i: f'{i} 只' for i in range(1, 7)},
            cfg.get('robot_minimum', 1),
            lambda n: self.preference('robot_minimum', n),
        )
        self.choices(397, '行走位置', 'robot_side', {'top': '上边缘', 'bottom': '下边缘'}, 'top')
        self.choices(449, '显示大小', 'robot_size', {26: '小', 32: '标准', 42: '大'}, 32)
        for i, label in enumerate(('行走设置', '动作与互动')):
            self.link_row(
                514 + 50 * i, label, lambda n=label: self.robot_detail(n), mode(cfg) if i == 1 else ''
            )
        return 604
