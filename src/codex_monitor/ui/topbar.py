"""Passive task robots and their chat popover on either desktop edge."""

import math
import os
import time
import tkinter as tk
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from tkinter import font
from uuid import UUID

from PIL import ImageOps, ImageTk

from codex_monitor.platform import windows
from codex_monitor.robots.duos import duo_pose
from codex_monitor.robots.fleet import JUMP_HEIGHT, Fleet, smooth
from codex_monitor.robots.poses import pose_frame
from codex_monitor.robots.sprites import SKINS, shared_prop, sprite
from codex_monitor.ui.companion import FACES, PRIORITY, Notice, notice_turns
from codex_monitor.ui.style import INK, LINE, MASK, NIGHT, SOFT, TRACK, duration


@dataclass(frozen=True)
class Activity:
    notice: Notice
    elapsed: str
    progress: str
    working: bool
    finished: bool
    end: float | None = None


def age_text(seconds):
    if seconds < 5:
        return '刚刚更新'
    if seconds < 60:
        return f'{int(seconds)} 秒前更新'
    if seconds < 3600:
        return f'{int(seconds / 60)} 分钟前更新'
    return f'{int(seconds / 3600)} 小时前更新'


def activity_rows(threads, now):
    """Keep only display data, never a reference to the whole engine snapshot."""
    rows = []
    for notice, turn in notice_turns(threads, now):
        children = turn.get('active_children', 0)
        end = None if children else turn.get('task_end') or turn.get('end')
        start = turn.get('start')
        elapsed = duration((end or now) - start) if start else '—'
        runtime = threads[notice.thread].get('runtime', {})
        if runtime.get('turn') != notice.turn:
            runtime = {}
        parts = []
        if end:
            parts.append(datetime.fromtimestamp(end).strftime('%H:%M:%S') + ' 结束')
        elif notice.face == 'busy':
            tools = runtime.get('tool_names', {})
            if tools:
                name = next(iter(tools.values())).rsplit('.', 1)[-1]
                parts.append(
                    {
                        'exec': '执行操作',
                        'wait': '等待工具返回',
                        'js': '操作界面',
                        'exec_command': '执行命令',
                        'shell_command': '执行命令',
                    }.get(name, name)
                )
            else:
                parts.append(notice.detail)
        elif notice.detail == '正在重连' and runtime.get('retry_count') and not runtime.get('retry_limit'):
            parts.append(f"第 {runtime['retry_count']} 次重连")
        else:
            parts.append(notice.detail)
        if children:
            parts.append(f'{children} 个子任务运行中')
        completed = sum(item.get('end') is not None for item in turn.get('tools', ()))
        if completed:
            parts.append(f'已完成 {completed} 次工具调用')
        if not end:
            last = max(
                [turn.get('progress') or 0] + [a.get('progress') or 0 for a in turn.get('agent_turns', ())]
            )
            if last:
                parts.append(age_text(now - last))
        async_question = notice.face == 'question' and any(
            kind == 'question' and not blocking for kind, blocking in runtime.get('pending', {}).values()
        )
        working = not end and (notice.face == 'busy' or async_question)
        row = Activity(notice, elapsed, '  ·  '.join(parts), working, bool(end), end)
        rows.append((PRIORITY[notice.face], -(end or start or 0), row))
    rows.sort(key=lambda entry: entry[:2])
    return [row for _, _, row in rows]


def summary(rows):
    """Keep the working count visible even when another state takes priority."""
    if not rows:
        return 'idle', '空闲', ''
    counts = Counter(row.notice.face for row in rows)
    face = rows[0].notice.face
    working = sum(row.working for row in rows)
    if face == 'busy':
        return face, '运行中', str(working)
    label = FACES[face][0] + ' ' + str(counts[face])
    return face, label, f'运行 {working}' if working else ''


def open_thread(thread):
    try:
        key = str(UUID(thread))
        if key != thread.lower():
            return False
        os.startfile('codex://threads/' + key)
        return True
    except (ValueError, AttributeError, OSError):
        return False


def surface(parent, title):
    w = tk.Toplevel(parent)
    w._tb_no_autostyle = True
    w.withdraw()
    w.title(title)
    w.overrideredirect(True)
    w.attributes('-topmost', True)
    w.attributes('-transparentcolor', MASK)
    w.configure(bg=MASK)
    canvas = tk.Canvas(w, bg=MASK, highlightthickness=0, takefocus=False, cursor='hand2')
    canvas._tb_no_autostyle = True
    canvas.pack(fill='both', expand=True)
    return w, canvas


class TopBar:
    """A color-keyed strip passes clicks between actors to the desktop below."""

    def __init__(self, monitor):
        self.m = monitor
        self.window, c = surface(monitor.window, '聊天状态 · Codex')
        self.strip = c
        self.popup, self.canvas = surface(self.window, '机器人动态 · Codex')
        for widget in (self.window, self.popup):
            widget.protocol('WM_DELETE_WINDOW', self.collapse)
        c.bind('<Enter>', self.point)
        c.bind('<Motion>', self.point)
        c.bind('<Leave>', self.leave)
        c.bind('<Button-1>', self.press)
        c.bind('<Double-Button-1>', self.press)
        c.bind('<B1-Motion>', self.drag)
        c.bind('<ButtonRelease-1>', self.release)
        self.canvas.bind('<Enter>', lambda e: self.cancel())
        self.canvas.bind('<Leave>', self.leave)
        self.canvas.bind('<Motion>', self.motion)
        self.canvas.bind('<MouseWheel>', self.scroll)
        self.canvas.bind('<Button-1>', self.click)
        self.rows = []
        self.backgrounds = []
        self.expanded = False
        self.timer = self.animation = self.selected = self.down = self.last_click = None
        self.offset = 0
        self.hover = -1
        self.signature = self.fleet = None
        self.links = []
        self.fonts = {}
        self.items = {}
        self.failure = ''
        self.prop = lru_cache(maxsize=64)(self.prop)
        self.photo = lru_cache(maxsize=240)(self.photo)
        self.refresh()

    def cancel(self):
        if self.timer is not None:
            self.window.after_cancel(self.timer)
            self.timer = None

    def hit(self, e):
        for b, (item, _) in reversed(list(self.items.items())):
            if b.action in ('split', 'merge'):
                continue
            x, y = self.strip.coords(item)
            if abs(x - e.x) <= self.pixels / 2 and abs(y - e.y) <= self.pixels / 2:
                return b

    def point(self, e):
        b = self.hit(e)
        if b is None or b.action in ('jump', 'portal', 'split', 'merge'):
            return self.leave()
        if b is not self.selected:
            self.collapse()
            b.action = ''
            self.selected = b
        elif self.timer and not self.expanded:
            return
        self.cancel()
        if not self.expanded:
            self.timer = self.window.after(200, self.expand)

    def leave(self, event=None):
        if self.down or (self.timer and self.expanded):
            return
        self.cancel()
        self.timer = self.window.after(230, self.collapse)

    def expand(self):
        self.cancel()
        if not self.fleet or self.down:
            return
        self.selected = self.selected or self.fleet.bots[0]
        self.expanded = True
        self.refresh()

    def collapse(self):
        self.cancel()
        self.expanded = False
        self.selected = None
        self.offset = 0
        self.hover = -1
        self.failure = ''
        self.signature = None
        self.popup.withdraw()

    def hide(self):
        self.collapse()
        if self.animation is not None:
            self.window.after_cancel(self.animation)
        self.animation = self.down = self.last_click = None
        self.window.withdraw()

    def press(self, e):
        b = self.hit(e)
        if not b or b.action in ('jump', 'portal'):
            return
        self.collapse()
        self.selected = b
        b.x = self.fleet.free_position(b.x, b)
        self.down = (e.x_root, e.y_root, b.x)
        self.dragging = False
        b.action = ''

    def drag(self, e):
        if not self.down:
            return
        x, y, origin = self.down
        if max(abs(e.x_root - x), abs(e.y_root - y)) >= 4 * self.scale:
            self.dragging = True
            self.last_click = None
        if self.dragging:
            self.selected.x = self.fleet.free_position(origin + (e.x_root - x) / self.scale, self.selected)

    def release(self, e):
        if not self.down:
            return
        self.drag(e)
        b = self.selected
        self.down = None
        t = time.monotonic()
        if self.dragging:
            b.x = self.fleet.free_position(b.x, b)
            b.animate('drop', t, b.x, 0.32)
            b.pause = t + 0.6
        elif self.last_click and self.last_click[0] is b and t - self.last_click[1] < 0.48:
            b.pinned = not b.pinned
            self.last_click = None
            b.heart = 0
            b.wave = t + 0.7
        else:
            self.last_click = (b, t)
            b.heart = t + 1.25
        self.remember()
        self.selected = None
        if not self.dragging:
            self.point(e)

    def remember(self):
        pin = self.fleet.home()
        homes = self.fleet.homes()
        if not any(homes):
            homes = []
        slots = [b.number for b in self.fleet.bots if b.leave is None]
        changed = len(slots) <= self.fleet.minimum and self.m.config.get('robot_slots') != slots
        if changed:
            self.m.config['robot_slots'] = slots
        if changed or pin != self.m.config.get('robot_home') or homes != self.m.config.get('robot_homes', []):
            self.m.config.update(robot_home=pin, robot_homes=homes)
            self.m.save()

    def prop(self, kind, frame, size, inverted):
        im = shared_prop(kind, frame, size, inverted).copy()
        im.putalpha(im.getchannel('A').point(lambda v: 255 if v >= 115 else 0))
        return ImageTk.PhotoImage(im, master=self.strip)

    def photo(self, skin, size, face, pose, frame, pinned, direction, inverted):
        im = sprite(skin, size, face, pose, frame, pinned, inverted).copy()
        if direction < 0 and face == 'busy' and not pinned and '-' not in pose:
            im = ImageOps.mirror(im)
        # Tk's Windows transparentcolor requires a binary edge, not a dark matte.
        im.putalpha(im.getchannel('A').point(lambda v: 255 if v >= 115 else 0))
        return ImageTk.PhotoImage(im, master=self.strip)

    def animate(self):
        now, t = time.time(), time.monotonic()
        f = self.fleet
        f.tick(now, t, self.selected)
        for b in self.items.keys() - set(f.bots):
            self.strip.delete(self.items.pop(b)[0])
        fast = bool(f.pairs or f.groups)
        self.strip.delete('shared')
        self.strip.delete('portal')
        for b in f.bots:
            focus = b is self.selected
            face = b.face(now)
            pose, frame, height = pose_frame(b, face, t, now, focus, focus and self.down)
            p = b.progress(t)
            size = self.pixels
            x = round(b.x * self.scale)
            y = self.band - size / 2 - round(size * height)
            if self.inverted:
                y = self.band - y
            if b.action == 'portal':
                self.draw_portal(b, p, size, y)
                size = max(2, round(size * (1 - smooth((0.48 - abs(p - 0.5)) / 0.4))))
            if b.action in ('split', 'merge'):
                phase = p if b.action == 'split' else 1 - p
                # Keep the new sprite small while it clears its parent's visor.
                size = max(2, round(size * smooth((phase - 0.26) / 0.74)))
            fast |= bool(b.action or b.moving or pose in ('grab', 'wave', 'cheer', 'heart'))
            photo = self.photo(b.skin, size, face, pose, frame, b.pinned, b.direction, self.inverted)
            if b not in self.items:
                self.items[b] = (self.strip.create_image(x, y, image=photo), photo)
            else:
                item, previous = self.items[b]
                if previous is not photo:
                    self.strip.itemconfigure(item, image=photo)
                    self.items[b] = (item, photo)
                if self.strip.coords(item) != [x, y]:
                    self.strip.coords(item, x, y)
        for pair in f.pairs:
            if pair.left.duet not in ('five', 'book', 'toast', 'gift'):
                continue
            _, frame, lift = duo_pose(pair.kind, pair.left.phase, -1)
            x = round((pair.left.x + pair.right.x) * self.scale / 2)
            y = self.pixels / 2 + round(lift * self.pixels)
            image = self.prop(pair.kind, frame, self.pixels, self.inverted)
            self.strip.create_image(x, y if self.inverted else self.band - y, image=image, tags='shared')
        if self.selected in self.items:
            self.strip.tag_raise(self.items[self.selected][0])
        self.animation = self.window.after(32 if fast else 120, self.animate)

    def draw_portal(self, b, p, size, y):
        # Open the entry first, followed by the exit. Keep the two rings
        # behind the sprite and the gap between them transparent.
        for pos, phase, color in ((b.origin, p, '#aa83ff'), (b.target, 1 - p, '#66ecff')):
            if phase >= 0.78:
                continue
            radius = size * 0.46 * math.sin(math.pi * phase / 0.78)
            if radius < 1:
                continue
            x = pos * self.scale
            w = radius * 0.57
            bounds = (x - w, y - radius, x + w, y + radius)
            self.strip.create_oval(*bounds, outline=color, width=2, tags='portal')
            for angle in (0, 180):
                self.strip.create_arc(
                    *bounds,
                    start=angle + 540 * p,
                    extent=74,
                    style='arc',
                    outline='white',
                    width=2,
                    tags='portal',
                )
        self.strip.tag_lower('portal')

    def scroll(self, event):
        if self.expanded and len(self.rows) > self.limit:
            self.offset += 1 if event.delta < 0 else -1
            self.refresh()

    def row_at(self, event):
        if not self.expanded:
            return -1
        y = event.y / self.scale
        return next((i for i, (start, end, _) in enumerate(self.links) if start <= y < end), -1)

    def motion(self, event):
        if self.expanded:
            self.cancel()
        i = self.row_at(event)
        if i != self.hover:
            self.hover = i
            self.highlight()

    def highlight(self):
        self.canvas.configure(cursor='hand2' if self.hover >= 0 else '')
        for i, item in enumerate(self.backgrounds):
            self.canvas.itemconfigure(item, fill=self.colors[TRACK if self.hover == i else NIGHT])

    def click(self, event):
        if getattr(self, 'update_hint', False) and event.y < 50 * self.scale:
            self.m.events.put('updates')
            self.collapse()
            return
        i = self.row_at(event)
        if i < 0:
            return
        row = self.links[i][2]
        if open_thread(row.notice.thread):
            self.collapse()
        else:
            self.failure = '无法打开 Codex'
            self.refresh()

    def refresh(self):
        cfg = self.m.config
        if self.m.quiet or self.m.tray_only or not cfg.get('top_status', True):
            if self.animation is not None:
                self.hide()
            return
        w = self.window
        left, top, right, bottom = windows.work_area(w)
        scale = windows.window_dpi(w) / 96 if w.winfo_ismapped() else self.m.dpi_scale
        self.scale = s = min(scale, (right - left - 8) / 360)
        now = time.time()
        self.rows = activity_rows(self.m.engine.get(), now)
        self.skin = cfg.get('robot_skin', 'pearl')
        size = cfg.get('robot_size', 32)
        self.pixels = round(size * s)
        self.dock = round(self.pixels * 1.16)
        self.band = math.ceil(self.pixels * (1 + JUMP_HEIGHT))
        width = (right - left) / s
        if self.fleet is None:
            self.fleet = Fleet(cfg, width, size)
        if (self.fleet.width, self.fleet.size) != (width, size):
            self.fleet.resize(width, size)
        self.fleet.sync(self.rows, now, time.monotonic())
        self.remember()
        self.inverted = cfg.get('robot_side', 'top') == 'top'
        base = top if self.inverted else bottom - self.band
        geometry = f'{right - left}x{self.band}+{left}+{base}'
        if getattr(self, 'geometry', None) != geometry:
            w.geometry(geometry)
            self.geometry = geometry
        if self.animation is None:
            self.animate()
            windows.show_passive(w)
        if not self.expanded:
            return
        b = self.selected
        # Keep the selected robot's task anchored while scrolling other chats.
        own = next((r for r in self.rows if (r.notice.thread, r.notice.turn) == b.key), None)
        if not own and b.leave is not None:
            own = b.row
        others = [r for r in self.rows if (r.notice.thread, r.notice.turn) != b.key]
        self.rows = ([own] if own else []) + others
        room = int(((bottom - top - self.dock) / s - 112 - (57 if own else 0)) // 35)
        count = max(1, min(4, room))
        self.limit = count + int(bool(own))
        self.offset = min(max(0, self.offset), max(0, len(others) - count))
        visible = others[self.offset : self.offset + count]
        face = b.face(now)
        label, key = FACES[face]
        health = self.m.engine.health
        if not self.rows and health == '正在导入历史':
            label = '同步中'
        elif not self.rows and isinstance(health, str) and health.startswith(('采集异常', '日志读取失败')):
            label, key = '采集异常', FACES['failed'][1]
        self.update_hint = (
            not self.rows
            and not self.failure
            and label not in ('同步中', '采集异常')
            and self.m.drawer.mode == 'edge'
            and getattr(getattr(self.m, 'updates', None), 'badge', False)
        )
        if self.update_hint:
            label = '查看更新  ›'
        self.colors = self.m.drawer.colors
        theme = (cfg.get('theme'), cfg.get('accent'), s)
        if theme != getattr(self, 'theme', None):
            self.fonts.clear()
            self.theme = theme
        signature = (
            b.number,
            b.skin,
            theme,
            left,
            top,
            right,
            face,
            label,
            self.offset,
            len(others),
            own,
            visible,
            self.failure,
            b.x,
            self.band,
            self.inverted,
            bottom,
        )
        if signature == self.signature:
            return
        width = 306 if self.rows else 196
        heading = 50 + (57 if own else 0)
        height = heading + (26 + 35 * len(visible) if visible else 0) + (8 if self.rows else 0)
        if self.failure:
            height += 23
        pixels = round(width * s)
        w = self.popup
        x = max(left, min(right - pixels, left + round(b.x * s) - pixels // 2))
        y = top + self.dock if self.inverted else bottom - self.dock - round(height * s)
        w.geometry(f'{pixels}x{round(height * s)}+{x}+{y}')
        self.canvas.delete('all')
        self.backgrounds = []
        self.links = []
        self.box(0, 0, width, height, min(42, height / 2), self.colors[NIGHT])
        self.avatar = ImageTk.PhotoImage(
            sprite(b.skin, round(30 * s), face, 'type' if face == 'busy' else 'stand'), master=self.canvas
        )
        self.canvas.create_image(30 * s, 25 * s, image=self.avatar)
        self.text(54, 25, f'{SKINS[b.skin]}  #{b.number}', 14, self.colors[INK], True)
        self.text(width - 18, 25, label, 12, self.colors[key], True, anchor='e')
        dot = width - 28 - self.font(12, True).measure(label) / s
        self.canvas.create_oval(
            (dot - 3) * s, 22 * s, (dot + 3) * s, 28 * s, fill=self.colors[key], outline=''
        )
        if own:
            self.task_link(own, 49, True)
        if visible:
            y = heading + 13
            caption = (
                '其他任务'
                if len(others) <= count
                else f'其他任务  {self.offset + 1}–{self.offset + len(visible)} / {len(others)}'
            )
            self.text(18, y, caption, 11, self.colors[SOFT], True)
            start = 28 + self.font(11, True).measure(caption) / s
            self.canvas.create_line(start * s, y * s, (width - 18) * s, y * s, fill=self.colors[LINE])
            for i, row in enumerate(visible):
                self.task_link(row, heading + 26 + 35 * i, False)
        if self.failure:
            self.text(18, height - 17, self.failure, 11, self.colors[FACES['failed'][1]])
        if self.hover >= len(self.links):
            self.hover = -1
        self.highlight()
        if not w.winfo_ismapped():
            windows.show_passive(w)
        self.signature = signature

    def task_link(self, row, y, own):
        s = self.scale
        end = y + (56 if own else 35)
        self.links.append((y, end, row))
        self.backgrounds.append(self.box(8, y, 298, end, 15, self.colors[NIGHT]))
        n = row.notice
        short, key = FACES[n.face]
        mid = y + 17
        self.text(18, mid, n.title, 14 if own else 12, self.colors[INK], own, limit=245 if own else 187)
        if own:
            progress = row.progress.split('  ·  ', 1)[0] or n.detail
            self.text(18, y + 39, progress, 11, self.colors[SOFT], limit=185)
            self.text(286, y + 39, row.elapsed, 11, self.colors[SOFT], anchor='e')
        else:
            self.text(265, mid, short, 11, self.colors[key], anchor='e')
        self.canvas.create_line(
            278 * s,
            (mid - 4) * s,
            282 * s,
            mid * s,
            278 * s,
            (mid + 4) * s,
            fill=self.colors[SOFT],
            width=max(1, round(1.6 * s)),
            capstyle='round',
        )

    def font(self, size, bold=False):
        if (size, bold) not in self.fonts:
            self.fonts[size, bold] = font.Font(
                root=self.window,
                family='Microsoft YaHei UI',
                size=-round(size * self.scale),
                weight='bold' if bold else 'normal',
            )
        return self.fonts[size, bold]

    def text(self, x, y, value, size, color, bold=False, anchor='w', limit=None):
        s = self.scale
        f = self.font(size, bold)
        if limit:
            value = ' '.join(value.split())
            if f.measure(value) > limit * s:
                lo, hi = 0, len(value)
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    if f.measure(value[:mid] + '…') <= limit * s:
                        lo = mid
                    else:
                        hi = mid - 1
                value = value[:lo] + '…'
        self.canvas.create_text(x * s, y * s, text=value, font=f, anchor=anchor, fill=color)

    def box(self, x, y, right, bottom, radius, color):
        r = radius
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
        return self.canvas.create_polygon(
            *(v * self.scale for v in points), smooth=True, fill=color, outline=''
        )
