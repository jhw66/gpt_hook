import math
import time
from datetime import date

from codex_monitor.ui.pages.dashboard import PAGES
from codex_monitor.ui.style import LINE, MINT
from codex_monitor.usage.reports import shift_period


class Navigation:
    def position_thumb(self, first, last):
        if not hasattr(self, 'h') or not self.colors:
            return
        first, last = float(first), float(last)
        if last - first >= 0.999999:
            self.thumb.place_forget()
            return
        self.thumb_height = min(self.h, max(round(36 * self.scale), round(self.h * (last - first))))
        top = round((self.h - self.thumb_height) * first / (1 - last + first))
        self.thumb.configure(bg=self.colors[MINT if self.dragging else LINE])
        self.thumb.place(
            relx=1,
            x=-round(4 * self.scale),
            y=top,
            anchor='ne',
            width=max(4, round(5 * self.scale)),
            height=self.thumb_height,
        )

    def begin_thumb(self, event):
        self.cancel('scroll')
        self.dragging = True
        self.thumb_origin = event.y_root - self.thumb.winfo_y()

    def move_thumb(self, event):
        travel = self.h - self.thumb_height
        if self.dragging and travel > 0:
            ratio = max(0, min(1, (event.y_root - self.thumb_origin) / travel))
            self.jump_to(ratio * (1 - self.h / self.content_height))

    def scroll(self, event):
        if event.state & 4:
            return self.zoom(25 if event.delta > 0 else -25)
        step = self.m.config.get('scroll_step', 2)
        return self.scroll_rows(-event.delta * step / 120)

    def jump_to(self, fraction):
        self.cancel('scroll')
        self.c.delete('hover')
        self.c.yview_moveto(fraction)
        return 'break'

    def scroll_rows(self, rows):
        # Accumulate the destination, never queue a separate animation per
        # wheel event. A direction change starts at the current visible pixel.
        if not rows or self.content_height <= self.h:
            return 'break'
        active = 'scroll' in self.animations
        if not active:
            self.c.delete('hover')
        pos = self.c.canvasy(0)
        distance = rows * 20 * self.scale
        base = self.scroll_goal if active and (self.scroll_goal - pos) * distance > 0 else pos
        self.scroll_goal = max(0, min(self.content_height - self.h, base + distance))
        if not self.m.motion:
            return self.jump_to(self.scroll_goal / self.content_height)
        self.prioritize_motion()
        if active:
            return 'break'
        self.scroll_clock = time.perf_counter()
        self.animations['scroll'] = self.panel.after(1, self.scroll_frame)
        return 'break'

    def scroll_frame(self):
        now = time.perf_counter()
        dt = max(0.008, now - self.scroll_clock)
        self.scroll_clock = now
        pos = self.c.canvasy(0)
        remaining = self.scroll_goal - pos
        portion = 1 - math.exp(-dt / 0.035)
        done = abs(remaining) <= 2
        step = remaining if done else math.copysign(max(1, abs(remaining) * portion), remaining)
        self.c.yview_moveto(round(pos + step) / self.content_height)
        if done or self.c.canvasy(0) == pos:
            self.animations.pop('scroll', None)
            return
        delay = max(1, round(1000 * (1 / 60 - (time.perf_counter() - now))))
        self.animations['scroll'] = self.panel.after(delay, self.scroll_frame)

    def escape(self, event=None):
        if self.searching and self.page == 'home':
            self.find()
        elif self.can_back():
            self.back()
        else:
            self.tuck()
        return 'break'

    def indicator(self, key, x, y):
        # Preserve the on-screen position even if another click interrupts a slide.
        s = self.scale
        item = self.line(x - 15, y, x + 15, MINT, 3)
        self.indicators[key] = item
        delta = self.old_indicators.get(key, x * s) - x * s
        if abs(delta) >= 1:
            self.indicator_moves[item] = delta
            if not self.direction:
                self.direction = 1 if delta < 0 else -1

    def anchor_tabs(self, y):
        if y == 75 or self.indicators.get((self.page, y)) in self.indicator_moves:
            self.c.addtag_all('stationary')
            self.fixed_until = y + 18

    def settle_content(self):
        if not self.m.motion or not self.direction:
            return
        self.c.addtag_withtag(
            'moving', '!stationary' if self.slide_end is None else 'chart_area&&!stationary'
        )
        distance = round(self.scale * (12 if self.indicator_moves else 22)) * self.direction
        previous = 0

        def slide(t):
            nonlocal previous
            remaining = 1 - t
            offset = round(distance * remaining)
            if offset != self.slide_x:
                self.c.move('moving', offset - self.slide_x, 0)
                self.slide_x = offset
            for item, delta in self.indicator_moves.items():
                self.c.move(item, round(delta * remaining) - round(delta * previous), 0)
            previous = remaining

        self.animate('page', 0.145, slide)

    def page_slide(self, direction, scroll=0):
        self.prioritize_motion()
        self.draw(direction)
        self.c.yview_moveto(scroll)
        self.c.focus_set()

    def usage_target(self, page, key):
        locked = self.m.config.get('watch')
        if not locked or page in ('summary', 'settings', 'network', 'sources'):
            return page, key
        if page == 'task' and key and key[0] == locked:
            return page, key
        return 'detail', locked

    def back_index(self):
        for i in reversed(range(len(self.history))):
            page, key, _, _ = self.history[i]
            if self.usage_target(page, key) == (page, key):
                return i
        return None

    def navigate(self, page, key=None, offset=0):
        page, key = self.usage_target(page, key)
        if self.page == 'settings' and self.subpage:
            if not self.leave_editor():
                return
            self.subpage = None
        if page == self.page and key == self.selected:
            self.offset = offset
            self.c.yview_moveto(0)
            self.draw()
            return
        direction = 1
        if self.page in PAGES and page in PAGES:
            direction = 1 if tuple(PAGES).index(page) > tuple(PAGES).index(self.page) else -1
        if self.m.config.get('watch') and self.page in ('task', 'detail') and page in ('task', 'detail'):
            pass  # Switching locked views should not fill the back stack.
        elif self.page in PAGES and page in PAGES and page != 'home':
            if self.history and self.history[-1][0] in PAGES:
                self.history.pop()
        elif self.page != 'sources':
            self.history.append((self.page, self.selected, self.offset, self.c.yview()[0]))
        self.page, self.selected, self.offset = page, key, offset
        if page == 'task':
            self.section = '概览'
            self.active_turn = None
        self.page_slide(direction)

    def can_back(self):
        return bool(
            self.back_index() is not None
            or self.subpage
            or self.timer_origin is not None
            or (
                self.page == 'network'
                and (
                    self.net_tab in (1, 4, 6)
                    or (self.net_tab == 3 and (self.app_filter or self.daily_origin is not None))
                )
            )
        )

    def back(self):
        if self.page == 'network':
            if self.net_tab == 6 and self.route_app:
                return self.choose(route_app=None)
            if self.net_tab in (1, 4, 6):
                return self.network_tab(7)
            if self.net_tab == 3:
                if self.app_filter:
                    return self.choose(app_filter=None, process_mode=False, flow_start=0)
                if self.daily_origin is not None:
                    pos = self.daily_origin
                    self.network_tab(2)
                    self.c.yview_moveto(pos)
                    return
        if self.page == 'settings' and self.subpage:
            self.robot_detail('动作与互动' if self.subpage == '动作预览' else None)
            return
        if self.page == 'settings' and self.timer_origin is not None:
            self.settings_tab, scroll = self.timer_origin
            self.timer_origin = None
            return self.page_slide(-1, scroll)
        index = self.back_index()
        if index is None:
            return
        self.page, self.selected, self.offset, scroll = self.history[index]
        del self.history[index:]
        self.page_slide(-1, scroll)

    def settings(self):
        if self.page == 'settings':
            if self.subpage:
                self.robot_detail(None)
            else:
                self.jump_to(0)
            return
        for source in self.m.startup:
            self.m.startup_task(source)
        self.navigate('settings', self.selected)

    def find(self, event=None):
        if self.m.config.get('watch'):
            self.navigate('detail', self.m.config['watch'])
            self.feedback('解锁后可查找其他对话', False)
            return 'break'
        if self.page == 'settings' and self.subpage and not self.leave_editor():
            return 'break'
        if self.account and self.page not in ('home', 'task', 'records', 'record', 'directory'):
            self.navigate('directory')
        if self.page == 'directory':
            self.dir_entry.focus_set()
            return 'break'
        if self.estimates:
            self.feedback('暂未实现此功能', False)
            return 'break'
        if self.page != 'home':
            self.cancel('preview')
            self.history.clear()
            self.page, self.selected = 'home', None
            self.searching = False
        if not self.searching:
            self.search_origin = self.c.yview()[0]
            self.search_offset = self.offset
            self.searching = True
            self.query.set('')
            self.search.focus_set()
        else:
            self.searching = False
            self.query.set('')
            self.offset = getattr(self, 'search_offset', 0)
            if self.offset:
                self.draw()
            self.jump_to(getattr(self, 'search_origin', 0))
            self.c.focus_set()
        return 'break'

    def filter_tasks(self, *args):
        self.offset = 0
        self.draw()
        if self.searching:
            self.c.yview_moveto(410 * self.scale / max(1, self.content_height))

    def open_first(self, event):
        if self.matches:
            self.navigate('task', self.matches[0])
        return 'break'

    def change(self, period=None, shift=0, group=False, source=False):
        if period:
            self.period = period
            self.centered = period == '日'
            self.day = date.today()
        if shift:
            self.day = shift_period(self.report.start, self.period, shift)
            self.chart_delta = self.days.index(self.day) - 3 if self.day in self.days else shift
            self.centered = True
        if group:
            self.by_turn = not self.by_turn
        if source:
            if self.query.get():
                self.query.set('')
            self.estimates = not self.estimates
            self.searching = False
            self.chart_delta = 0
            self.c.focus_set()
        self.offset = 0
        if not group:
            self.c.yview_moveto(0)
        self.refresh(force=True)
