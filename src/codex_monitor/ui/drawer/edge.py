import time
from datetime import date

from PIL import ImageTk

from codex_monitor.ui.appearance import blend
from codex_monitor.ui.companion import FACES, notices, robot
from codex_monitor.ui.style import (
    AMBER,
    INK,
    LINE,
    MINT,
    SOFT,
    TRACK,
    VIOLET,
    compact,
    stamp,
)
from codex_monitor.usage.reports import Calendar


class EdgePreview:
    def hover_enter(self, event=None):
        if self.m.quiet:
            return
        if self.leave_timer is not None:
            self.handle.after_cancel(self.leave_timer)
            self.leave_timer = None
        if self.mode == 'edge' and not self.hovered and self.hover_timer is None:
            if self.card_amount > 0:
                self.show_usage()
            elif self.m.config.get('hover_preview', True):
                self.hover_timer = self.handle.after(self.m.config.get('hover_delay', 160), self.show_usage)

    def hover_leave(self, event=None, immediate=False):
        if self.leave_timer is not None:
            self.handle.after_cancel(self.leave_timer)
            self.leave_timer = None
        if self.hover_timer is not None:
            self.handle.after_cancel(self.hover_timer)
            self.hover_timer = None
        # Crossing between the two windows briefly fires Leave.
        if event is not None and self.hovered:
            self.leave_timer = self.handle.after(75, self.hover_leave)
            return
        self.notice_thread = None
        if immediate:
            self.cancel('card')
            self.hovered = False
            self.hide_card()
        elif self.hovered:
            self.hovered = False
            start = self.card_amount
            self.prioritize_motion()
            self.animate('card', 0.095 * start, lambda t: self.place_card(start * (1 - t)), self.hide_card)

    def hide_card(self):
        self.preview_window.withdraw()
        self.tab.delete('join')
        if getattr(self, 'extended_tab', False):
            self.handle_layout = None
            self.extended_tab = False
            self.handle.geometry(self.compact_tab_geometry)
        self.place_card(0)
        self.preview_canvas.delete('all')
        self.preview_key = None

    def cycle_notice(self, event):
        if not self.hovered or len(self.notices) < 2 or 'card' in self.animations:
            return
        index = self.notices.index(self.notice)
        self.notice_thread = self.notices[(index + (-1 if event.delta > 0 else 1)) % len(self.notices)].thread
        self.paint_handle()

    def show_edge(self, event):
        on_tab = event.widget is self.tab
        if self.hovered and not on_tab and self.notice and event.y < 50 * self.m.dpi_scale:
            notice = self.notice
            self.show()
            self.open_local(False, notice.thread, notice.turn)
            return
        card = self.hovered and self.account and not on_tab
        self.show()
        if card:
            self.navigate('overview')

    def show_usage(self):
        self.hover_timer = None
        if self.mode != 'edge':
            return
        if self.hovered:
            if 'card' not in self.animations:
                self.paint_handle()
            return
        self.prioritize_motion()
        start = self.card_amount
        self.hovered = True
        if not start:
            self.paint_handle()
            self.preview_window.deiconify()
            self.preview_window.lift()
        self.animate('card', 0.125 * (1 - start), lambda t: self.place_card(start + (1 - start) * t))

    def place_card(self, amount):
        self.card_amount = amount
        self.preview_window.attributes('-alpha', amount)

    def paint_handle(self):
        left, top, right, bottom = self.area
        u = self.m.dpi_scale
        width, height = round(26 * u), round(108 * u)
        now = time.time()
        self.notices = notices(self.m.engine.get(), now) if self.m.config.get('chat_status', True) else []
        index = next((i for i, n in enumerate(self.notices) if n.thread == self.notice_thread), 0)
        self.notice = notice = self.notices[index] if self.notices else None
        header = 50 if notice and self.hovered else 0
        x = left if self.left else right - width
        y = (top + bottom - height) // 2
        extra = round(header * u)
        if self.account:
            self.account_frame = self.account.view
        quota = self.remaining_quota(now)
        update = getattr(getattr(self.m, 'updates', None), 'badge', False)
        key = (self.area, self.left, u, notice, len(self.notices), extra, quota, update)
        if key != getattr(self, 'handle_layout', None):
            self.handle_layout = key
            self.compact_tab_geometry = f'{width}x{height}+{x}+{y}'
            self.extended_tab = bool(extra)
            self.handle.geometry(f'{width}x{height + extra}+{x}+{y}')
            self.paint_tab(width, height, u, notice, quota)
            if update:
                self.tab.create_oval(10 * u, 7 * u, 16 * u, 13 * u, fill='#ff847e', outline='')
        if not self.hovered:
            return
        # Fill the transparent corners behind the tab without changing its
        # anchor. Extend once for a notice, never resize during animation.
        if not self.tab.find_withtag('join'):
            self.tab.create_rectangle(0, 0, width, height + extra, fill='#18263e', outline='', tags='join')
            self.tab.tag_lower('join')
        card_width = round(254 * u)
        self.preview_window.geometry(
            f'{card_width}x{height + extra}+{x + width if self.left else x - card_width}+{y}'
        )
        self.paint_card(u, header, notice, index, now, key)

    def remaining_quota(self, now):
        windows = self.windows_data()
        valid = [
            max(0, min(100, 100 - used))
            for minutes, (_, used, reset) in windows.items()
            if minutes in (300, 10080) and used is not None and (not reset or reset > now)
        ]
        return min(valid, default=None)

    def paint_tab(self, width, height, u, notice, quota):
        c = self.tab
        c.delete('all')
        mid = width / 2
        c.create_line(
            mid, width / 2, mid, height - width / 2, width=width - 1, capstyle='round', fill='#18263e'
        )
        arrow = '›' if self.left else '‹'
        if notice:
            short, color = FACES[notice.face]
            face_key = (notice.face, self.colors[color], self.colors['#18263e'], round(20 * u))
            if self.face_key != face_key:
                self.face_image = ImageTk.PhotoImage(robot(*face_key), master=c)
                self.face_key = face_key
            c.create_image(mid, 18 * u, image=self.face_image, tags='companion')
            for i, char in enumerate(short):
                y = 57 + 14 * (i - (len(short) - 1) / 2)
                c.create_text(
                    mid, y * u, text=char, font=('Microsoft YaHei UI', -round(12 * u), 'bold'), fill=color
                )
            many = len(self.notices) > 1
            count = str(len(self.notices)) if len(self.notices) < 100 else '99+'
            c.create_text(
                mid,
                94 * u,
                text=count if many else arrow,
                fill=color,
                font=('Arial', -round((11 if many else 18) * u), 'bold'),
            )
        else:
            c.create_line(mid, 12 * u, mid, 41 * u, fill=LINE, width=3 * u, capstyle='round')
            if quota is not None:
                p = self.colors
                tint = (
                    blend(p['#ff787c'], p[AMBER], quota / 20)
                    if quota < 20
                    else blend(p[AMBER], p[MINT], min(1, (quota - 20) / 30))
                )
                c.create_line(
                    mid,
                    41 * u,
                    mid,
                    (41 - max(0.1, 29 * quota / 100)) * u,
                    fill=tint,
                    width=3 * u,
                    capstyle='round',
                    tags='quota-progress',
                )
            c.create_text(
                mid,
                height * 0.61,
                text='用\n量',
                font=('Microsoft YaHei UI', -round(12 * u), 'bold'),
                fill=INK,
            )
            c.create_text(mid, height * 0.84, text=arrow, fill=MINT, font=('Arial', -round(18 * u)))

    def paint_card(self, u, header, notice, index, now, key):
        c = self.preview_canvas
        if self.account:
            self.account_frame = self.account.view
        limits = self.windows_data()
        today = (
            self.account.view[0].get('usage', {}).get('daily', {}).get(str(date.today()))
            if self.account
            else None
        )
        with self.m.engine.lock:
            calendar = getattr(self.m.engine, 'calendar', None)
        signature = (
            key,
            index,
            limits,
            today,
            id(self.account_frame),
            int(now) if self.m.config.get('countdown') or today is None else None,
            tuple(bool(v[2] and v[2] <= now) for v in limits.values()),
        )
        if signature == getattr(self, 'preview_key', None):
            return
        self.preview_key = signature
        c.delete('all')
        origin = 0

        def label(x, y, value, color=INK, size=11, anchor='w', offset=header):
            c.create_text(
                origin + x * u,
                (y + offset) * u,
                text=value,
                fill=color,
                anchor=anchor,
                font=('Microsoft YaHei UI', -round(size * u)),
            )

        # Match the window's integer pixel bounds even at fractional DPI.
        w, h, r = round(254 * u), round(108 * u) + round(header * u), round(13 * u)
        cx = w - r if self.left else r
        c.create_rectangle(
            0 if self.left else r, 0, cx if self.left else w, h, fill=TRACK, outline='', tags='seam'
        )
        c.create_rectangle(0, r, w, h - r, fill=TRACK, outline='')
        for cy in (r, h - r):
            c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=TRACK, outline='')
        if notice:
            color = FACES[notice.face][1]
            many = len(self.notices) > 1
            label(21, 17, self.fit_text(notice.detail, 12, False, False, 128, edge=True), color, 12, offset=0)
            hint = f'滚轮切换  {index + 1}/{len(self.notices)}' if many else '查看详情  ›'
            label(232, 17, hint, SOFT, 10, 'e', offset=0)
            title = self.fit_text(' '.join(notice.title.split()), 11, False, False, 210, edge=True)
            label(21, 36, title, offset=0)
            c.create_line(origin + 21 * u, 50 * u, origin + 232 * u, 50 * u, fill=LINE, width=u)
        used_mode = self.m.config.get('show_used', not self.account)
        label(21, 17, '额度已用' if used_mode else '额度剩余', INK, 12)
        latest = max((v[0] for v in limits.values()), default=0)
        if latest:
            label(232, 17, '更新 ' + stamp(latest), SOFT, 10, 'e')
        for i, (minutes, title, color) in enumerate(((300, '5 小时', MINT), (10080, '1 周', VIOLET))):
            y = 40 + i * 33
            label(21, y, title)
            record = limits.get(minutes)
            if record and (not record[2] or record[2] > now):
                _, used, reset = record
                if used > 95:
                    color = '#ff787c'
                elif used > 80:
                    color = AMBER
                if not used_mode:
                    used = 100 - used
                label(75, y, f'{used:g}%', color, 12)
                label(232, y, self.reset_label(reset), SOFT, 10, 'e')
                bar_y = (y + 13 + header) * u
                c.create_line(
                    origin + 22 * u, bar_y, origin + 231 * u, bar_y, width=4 * u, fill=LINE, capstyle='round'
                )
                if used:
                    c.create_line(
                        origin + 22 * u,
                        bar_y,
                        origin + (22 + 209 * min(100, used) / 100) * u,
                        bar_y,
                        width=4 * u,
                        fill=color,
                        capstyle='round',
                    )
            else:
                label(232, y, '已过重置时间 · 等待更新' if record else '等待额度记录', AMBER, 10, 'e')
        if today is not None:
            label(21, 96, '今日 ' + compact(today) + ' Token', SOFT, 10)
            label(232, 96, '缓存' if self.account.view[2] else '账户统计', SOFT, 10, 'e')
        elif isinstance(calendar, Calendar):
            recent = calendar.recent(now)
            label(21, 96, f'近 5h  {compact(recent[0])}   /   近 7d  {compact(recent[1])} token', SOFT, 10)
        c.addtag_all('card')
