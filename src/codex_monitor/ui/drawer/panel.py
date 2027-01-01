"""Single-panel task explorer and edge navigation."""

import math
import os
import subprocess
import time
import tkinter as tk
from datetime import date

from PIL import Image, ImageDraw, ImageTk

from codex_monitor.brand import APP_NAME
from codex_monitor.platform import windows
from codex_monitor.platform.shell import system_program
from codex_monitor.ui.appearance import Appearance, PaletteCanvas, background
from codex_monitor.ui.controls import Controls
from codex_monitor.ui.drawer.canvas import Drawing
from codex_monitor.ui.drawer.edge import EdgePreview
from codex_monitor.ui.drawer.navigation import Navigation
from codex_monitor.ui.drawer.rail import Rail
from codex_monitor.ui.pages.dashboard import Dashboard
from codex_monitor.ui.pages.network.overview import NetworkPage
from codex_monitor.ui.pages.preferences import Preferences
from codex_monitor.ui.pages.records import LocalRecords
from codex_monitor.ui.pages.robot_settings import RobotSettings
from codex_monitor.ui.pages.summary import Summary
from codex_monitor.ui.pages.task_details import TaskDetails
from codex_monitor.ui.style import INK, LINE, MASK, MINT, NIGHT, SOFT, TRACK, VIOLET
from codex_monitor.usage.reports import Calendar, Report, local_totals


def orbit(scale, colors):
    # Supersample the rings and the softly lit orbital trails.
    size = round(126 * scale)
    image = Image.new('RGBA', (size * 3, size * 3), (11, 16, 32, 0))
    draw = ImageDraw.Draw(image, 'RGBA')
    factor = size * 3 / 126
    for n in range(52, 0, -1):
        r = n * factor
        c = 63 * factor
        draw.ellipse((c - r, c - r, c + r, c + r), fill=colors[TRACK])
    for i in range(5):
        box = tuple(v * factor for v in (3 + i * 2, 3 + i * 2, 123 - i * 2, 123 - i * 2))
        draw.arc(
            box,
            170 + i * 17,
            330 + i * 18,
            fill=colors[VIOLET] + f'{70 + i * 23:02x}',
            width=max(1, int(factor * 0.6)),
        )
    box = tuple(v * factor for v in (17, 17, 109, 109))
    thickness = round(8 * factor)
    draw.ellipse(box, outline=colors[LINE], width=thickness)
    for i in range(36):
        angle = math.radians(i * 10)
        x, y = (63 + 54 * math.cos(angle)) * factor, (63 + 54 * math.sin(angle)) * factor
        r = factor * (2 if i in (4, 20, 29) else 0.6)
        draw.ellipse((x - r, y - r, x + r, y + r), fill=colors[MINT if i % 2 else VIOLET])
    return ImageTk.PhotoImage(image.resize((size, size), Image.Resampling.LANCZOS))


class Drawer(
    EdgePreview,
    Navigation,
    Drawing,
    LocalRecords,
    TaskDetails,
    Preferences,
    RobotSettings,
    Summary,
    Rail,
    Controls,
    Dashboard,
    Appearance,
    NetworkPage,
):
    def __init__(self, monitor):
        self.m = monitor
        self.colors = {}
        self.controls = []
        self.settings_tab = 1
        self.subpage = None
        self.activity_open = False
        self.wardrobe_open = False
        self.robot_sample = None
        self.sample_timer = None
        self.init_network()
        self.panel = tk.Toplevel(monitor.window)
        self.panel.withdraw()
        self.panel.title(APP_NAME)
        self.panel.overrideredirect(True)
        self.panel.configure(bg=NIGHT)
        self.apply_layer()
        self.panel.attributes('-alpha', 0)
        self.panel.protocol('WM_DELETE_WINDOW', self.tuck)
        self.frame = tk.Frame(self.panel, bg=NIGHT)
        self.rail = PaletteCanvas(self.frame, self.colors, bg='#101a2e', highlightthickness=0)
        self.rail.bind('<Button-1>', self.rail_click)
        self.rail.bind('<Motion>', self.rail_hover)
        self.body = tk.Frame(self.frame, bg=NIGHT)
        self.c = self.canvas()
        self.thumb = tk.Frame(self.body, bd=0, highlightthickness=0, cursor='hand2')
        self.thumb._tb_no_autostyle = True
        self.thumb.bind('<Button-1>', self.begin_thumb)
        self.thumb.bind('<B1-Motion>', self.move_thumb)
        self.thumb.bind('<ButtonRelease-1>', lambda e: setattr(self, 'dragging', False))
        self.thumb.bind('<MouseWheel>', self.scroll)
        self.thumb.bind('<Enter>', lambda e: self.thumb.configure(bg=self.colors[MINT]))
        self.thumb.bind('<Leave>', lambda e: self.thumb.configure(bg=self.colors[LINE]))
        self.c.configure(yscrollcommand=self.position_thumb)
        self.c.place(x=0, y=0, relwidth=1, relheight=1)
        self.handle = tk.Toplevel(monitor.window, bg=MASK)
        self.handle._tb_no_autostyle = True
        self.handle.withdraw()
        self.handle.title('用量把手 · Codex')
        self.handle.overrideredirect(True)
        self.handle.attributes('-topmost', True)
        self.handle.attributes('-transparentcolor', MASK)
        self.tab = PaletteCanvas(self.handle, self.colors, bg=MASK, highlightthickness=0, cursor='hand2')
        self.tab.pack(fill='both', expand=True)
        self.tab.bind('<Button-1>', self.show_edge)
        self.tab.bind('<MouseWheel>', self.cycle_notice)
        self.notices = []
        self.notice_thread = None
        self.face_key = None
        self.hovered = False
        self.hover_timer = None
        self.leave_timer = None
        self.tab.bind('<Enter>', self.hover_enter)
        self.tab.bind('<Leave>', self.hover_leave)
        # Keep the edge hit target stationary. Fade a separate owned surface
        # instead of sliding text under a color-keyed, resizing window.
        self.preview_window = tk.Toplevel(self.handle, bg=MASK)
        self.preview_window._tb_no_autostyle = True
        self.preview_window.withdraw()
        self.preview_window.overrideredirect(True)
        self.preview_window.attributes('-topmost', True)
        self.preview_window.attributes('-transparentcolor', MASK)
        self.preview_window.attributes('-alpha', 0)
        self.preview_canvas = PaletteCanvas(
            self.preview_window, self.colors, bg=MASK, highlightthickness=0, cursor='hand2'
        )
        self.preview_canvas.pack(fill='both', expand=True)
        for event, callback in (
            ('<Enter>', self.hover_enter),
            ('<Leave>', self.hover_leave),
            ('<Button-1>', self.show_edge),
            ('<MouseWheel>', self.cycle_notice),
        ):
            self.preview_canvas.bind(event, callback)
        self.by_usage = False
        self.centered = False
        self.reports = {}
        self.left = monitor.config.get('edge') == 'left'
        self.period = '全部'
        self.day = date.today()
        self.by_turn = self.estimates = False
        self.mode = 'hidden'
        self.init_dashboard()
        start = monitor.config.get('start_page')
        if self.account:
            self.page = (
                start if start in ('overview', 'analysis', 'network', 'summary', 'home') else 'summary'
            )
        elif start == 'summary':
            self.page = start
        self.page, self.selected = self.usage_target(self.page, None)
        self.offset = 0
        self.signature = None
        self.fonts = {}
        self.label_cache = {}
        self.rendered_layout = None
        self.targets = []
        self.ring_key = None
        self.history = []
        self.animations = {}
        self.indicators = {}
        self.slide_x = 0
        self.card_amount = 0
        self.open_amount = 0
        self.active_turn = None
        self.section = '概览'
        self.query = tk.StringVar(self.panel)
        self.query.trace_add('write', self.filter_tasks)
        self.searching = False
        self.chart_x = 0
        self.chart_delta = 0
        self.search = tk.Entry(
            self.body,
            textvariable=self.query,
            relief='flat',
            bg=TRACK,
            fg=INK,
            insertbackground=MINT,
            selectbackground='#346277',
        )
        self.search.bind('<Return>', self.open_first)
        self.search.bind('<Down>', self.open_first)
        self.apply_colors()
        self.panel.bind('<Control-n>', lambda e: self.open_network())
        self.panel.bind('<Escape>', self.escape)
        self.panel.bind('<Control-h>', lambda e: self.tuck())
        self.panel.bind('<Control-Left>', lambda e: self.swap() if not self.left else None)
        self.panel.bind('<Control-Right>', lambda e: self.swap() if self.left else None)
        self.panel.bind('<Control-f>', self.find)
        self.panel.bind('<Control-comma>', lambda e: self.settings())
        self.panel.bind('<Control-Tab>', lambda e: self.cycle_section(1))
        self.panel.bind('<Control-Shift-Tab>', lambda e: self.cycle_section(-1))
        for key, step in [('equal', 25), ('plus', 25), ('minus', -25), ('0', 0)]:
            self.panel.bind('<Control-' + key + '>', lambda event, n=step: self.zoom(n))
        for key, step in [('Up', -1), ('Down', 1), ('Prior', -8), ('Next', 8)]:
            self.panel.bind('<' + key + '>', lambda event, n=step: self.scroll_rows(n))
        self.panel.bind('<Home>', lambda e: self.jump_to(0))
        self.panel.bind('<End>', lambda e: self.jump_to(1))
        self.search.bind('<MouseWheel>', self.scroll)
        self.modal = self.dragging = False
        for event in ('<Enter>', '<Leave>', '<Motion>'):
            self.panel.bind(event, self.track_pointer, add='+')
        self.panel.bind('<ButtonPress-1>', lambda e: setattr(self, 'dragging', True), add='+')
        self.panel.bind('<ButtonRelease-1>', lambda e: setattr(self, 'dragging', False), add='+')

    def canvas(self):
        canvas = PaletteCanvas(self.body, self.colors, bg=NIGHT, highlightthickness=0, takefocus=True)
        canvas.bind('<MouseWheel>', self.scroll)
        canvas.bind('<Button-1>', self.click)
        canvas.bind('<ButtonRelease-1>', self.release_module)
        canvas.bind('<B1-Motion>', self.drag_rate)
        canvas.bind('<ButtonRelease-1>', lambda e: setattr(self, 'rate_drag', None), add='+')
        canvas.bind('<Motion>', self.motion)
        canvas.bind('<Leave>', lambda e: canvas.delete('hover'))
        return canvas

    def animate(self, name, duration, step, finish=None, *, ease=None):
        self.cancel(name)
        if not self.m.motion or duration <= 0:
            step(1)
            if finish:
                finish()
            return
        duration *= self.m.config.get('motion_speed', 100) / 100
        start = time.perf_counter()

        # Drive progress by elapsed time. Skip missed frames rather than adding
        # the cost of rendering to every timer interval.
        def frame():
            elapsed = time.perf_counter() - start
            t = elapsed / duration if self.m.motion and elapsed < duration - 0.002 else 1
            step(ease(t) if ease else 1 - (1 - t) ** 3)
            if t < 1:
                due = min(duration, (round(elapsed * 60) + 1) / 60)
                delay = max(1, round((start + due - time.perf_counter()) * 1000))
                self.animations[name] = self.panel.after(delay, frame)
            else:
                self.animations.pop(name, None)
                if finish:
                    finish()

        frame()

    def cancel(self, name):
        timer = self.animations.pop(name, None)
        if timer:
            self.panel.after_cancel(timer)

    def geometry(self):
        self.area = windows.work_area(self.panel)
        left, top, right, bottom = self.area
        scale = min(self.m.scale, (right - left - 12) / 462)
        if scale != getattr(self, 'scale', None):
            self.fonts.clear()
            self.label_cache.clear()
            self.panel.after(320, self.prepare_assets)
        self.scale = scale
        self.w = round(420 * self.scale)
        self.rw = round(42 * self.scale)
        self.h = bottom - top
        self.full = self.w + self.rw
        self.move_only = windows.outer_edge(self.area, self.left)
        self.frame.place(x=0, y=0, width=self.full, height=self.h)
        self.rail.place(x=self.w if self.left else 0, y=0, width=self.rw, height=self.h)
        self.body.place(x=0 if self.left else self.rw, y=0, width=self.w, height=self.h)
        self.position(self.open_amount)

    def position(self, amount):
        # Keep the same backing surface while sliding. At an internal display
        # boundary clip the window so it never crosses onto the next monitor.
        self.open_amount = amount
        left, top, right, bottom = self.area
        width = max(1, round(self.full * amount))
        x = left if self.left else right - width
        if self.move_only:
            if self.left:
                x += width - self.full
            width = self.full
        elif self.left:
            self.frame.place_configure(x=width - self.full)
        geometry = f'{width}x{self.h}+{x}+{top}'
        if geometry != getattr(self, 'last_geometry', None):
            self.panel.geometry(geometry)
            self.last_geometry = geometry
        alpha = min(1, amount * 4)
        if alpha != getattr(self, 'panel_alpha', None):
            self.panel.attributes('-alpha', alpha)
            self.panel_alpha = alpha

    def prioritize_motion(self):
        self.m.begin_motion()
        self.motion_until = time.monotonic() + 0.30
        self.m.engine.ui_until = self.motion_until

    def handle_opacity(self, value):
        if getattr(self, 'handle_alpha', None) != value:
            self.handle.attributes('-alpha', value)
            self.handle_alpha = value

    def show(self):
        self.m.tray_only = False
        if self.mode == 'panel':
            self.panel.lift()
            self.c.focus_force()
            return
        self.prioritize_motion()
        self.hover_leave(immediate=True)
        self.mode = 'panel'
        self.geometry()
        # Withdraw keeps the canvas intact. Reuse it for the opening frames,
        # then let the normal refresh pick up incoming data after the slide.
        if self.rendered_layout != (self.page, self.scale, self.h, self.left):
            self.refresh(force=True)
            self.panel.update_idletasks()
        else:
            self.c.delete('hover')
        self.panel.deiconify()
        self.panel.lift()
        self.c.focus_force()
        start = self.open_amount
        visible = self.handle.winfo_ismapped()
        opacity = float(self.handle.attributes('-alpha'))

        def reveal(t):
            self.position(start + (1 - start) * t)
            if visible:
                self.handle_opacity(opacity * max(0, 1 - t * 2))

        self.animate('dock', 0.215 * (1 - start) ** 0.5, reveal, self.handle.withdraw)

    def handle_ready(self, opacity):
        self.hover_leave(immediate=True)
        self.paint_handle()
        self.handle_opacity(opacity)
        self.handle.deiconify()
        self.handle.lift()

    def tuck(self):
        if self.mode != 'panel':
            return
        self.disarm_power()
        if self.m.quiet:
            return self.hide_to_tray()
        self.cancel('scroll')
        self.prioritize_motion()
        self.mode = 'edge'
        self.track_pointer()
        opacity = float(self.handle.attributes('-alpha')) if self.handle.winfo_ismapped() else 0
        self.handle_ready(opacity)
        start = self.open_amount

        def close(t):
            self.position(start * (1 - t))
            self.handle_opacity(max(opacity, 1 - 3 * self.open_amount))

        self.animate(
            'dock', 0.165 * start**0.5, close, self.panel.withdraw, ease=lambda t: t * t * (3 - 2 * t)
        )

    def swap(self):
        if 'dock' in self.animations:
            return
        self.prioritize_motion()

        def arrive():
            self.left = not self.left
            self.m.save()
            self.geometry()
            self.draw()
            self.animate('dock', 0.185, self.position)

        self.animate(
            'dock', 0.135, lambda t: self.position(1 - t), arrive, ease=lambda t: t * t * (3 - 2 * t)
        )

    def apply_layer(self):
        self.panel.attributes('-topmost', self.m.topmost)
        if self.m.topmost and self.panel.winfo_ismapped():
            self.panel.lift()

    def toggle_pin(self):
        self.m.pin.set(not self.m.pin.get())
        self.apply_layer()
        self.m.save()
        self.draw()

    def zoom(self, step):
        self.m.change_zoom(step)
        return 'break'

    def refresh(self, force=False):
        if self.mode == 'edge':
            if 'card' not in self.animations:
                self.paint_handle()
            return
        if self.mode != 'panel':
            return
        if not force and (self.animations or time.monotonic() < getattr(self, 'motion_until', 0)):
            return
        if self.page == 'network' and self.net_tab == 6:
            self.route_tick()
        if self.panel.winfo_ismapped():
            dpi = windows.window_dpi(self.panel) / 96
            if abs(dpi - self.m.dpi_scale) > 0.02 or windows.work_area(self.panel) != self.area:
                self.m.dpi_scale = dpi
                self.geometry()
                force = True
        key = (self.day, self.period, self.by_turn, self.estimates)
        with self.m.engine.lock:
            self.m.engine.report_key = key
            prepared = getattr(self.m.engine, 'prepared', None)
            data = self.m.engine.usage_data
            calendar = getattr(self.m.engine, 'calendar', None)
        if not isinstance(prepared, tuple):
            prepared = None
        calls, threads, paths = data
        if self.account and self.page == 'overview' and getattr(self, 'last_rates', None) != self.rates():
            self.last_rates = self.rates()
            force = True
        if self.account and self.last_view is not self.account.view:
            self.last_view = self.account.view
            force = True
        signature = (
            date.today(),
            id(calendar),
            len(calls),
            calls[-1]['id'] if calls else None,
            len(paths),
            tuple(
                (
                    k,
                    v['title'],
                    v['last'],
                    v.get('desktop'),
                    v.get('catalog_status'),
                    tuple((t['id'], t['input'], t['output'], t.get('end')) for t in v.get('work_turns', ())),
                )
                for k, v in threads.items()
            ),
        )
        states = tuple(
            (k, run.get('status'), run.get('retry_count'), run.get('pending'))
            for k, v in threads.items()
            if (run := v.get('runtime'))
        )
        if states != getattr(self, 'last_states', None):
            self.last_states = states
            force = True
        reason = self.m.engine.empty_reason
        if reason != getattr(self, 'last_empty_reason', None):
            self.last_empty_reason = reason
            force = True
        if signature != self.signature:
            self.reports.clear()
            self.local_totals = prepared[2] if prepared else local_totals(data)
            self.signature = signature
        elif (
            not force
            and self.page not in ('task', 'health', 'summary', 'sources')
            and not (self.page == 'overview' and self.m.config.get('countdown'))
            and not (self.page == 'network' and self.net_tab in (0, 2, 3))
        ):
            return
        if prepared and prepared[:2] == (signature[0], key):
            self.reports[key] = prepared[3]
        if key not in self.reports:
            if len(self.reports) >= 12:
                self.reports.pop(next(iter(self.reports)))
            self.reports[key] = Report(
                data,
                self.day,
                self.period,
                self.by_turn,
                self.estimates,
                calendar if isinstance(calendar, Calendar) else None,
            )
        self.report = self.reports[key]
        self.report.threads = threads
        if (
            self.page != 'settings'
            or self.settings_tab in (1, 5)
            or self.rendered_layout != (self.page, self.scale, self.h, self.left)
        ):
            self.draw()

    def draw(self, direction=0):
        self.rate_drag = None
        if self.page != 'settings':
            self.disarm_power()
        if self.page != 'settings' or self.settings_tab != 4:
            self.timer_origin = None
        if self.sample_timer is not None:
            self.panel.after_cancel(self.sample_timer)
            self.sample_timer = None
        if self.page != 'settings' or self.settings_tab != 3:
            self.subpage = None
            self.robot_sample = None
            self.wardrobe_open = False
            self.activity_open = False
        self.cancel('scroll')
        self.cancel('page')
        self.cancel('preview')
        self.cancel('trend')
        self.chart_x = 0
        self.slide_x = 0
        self.direction = direction
        self.fixed_until = 0
        self.slide_end = None
        self.old_indicators = {k: sum(self.c.coords(item)[::2]) / 2 for k, item in self.indicators.items()}
        self.indicators = {}
        self.indicator_moves = {}
        if self.account:
            self.account_frame = self.account.view
        self.draw_rail()
        for widget in self.controls:
            widget.destroy()
        self.controls.clear()
        self.c.delete('all')
        self.targets = []
        self.tips = {}
        self.chart_targets = {}
        self.hover_target = None
        if getattr(self, 'background_scale', None) != self.scale:
            self.background_scale = self.scale
            theme = self.m.config.get('theme')
            extent = {'glass': 720, 'journal': 240}.get(theme, 306)
            tile = background(self.colors, self.w, round(extent * self.scale), theme)
            self.bands = [ImageTk.PhotoImage(tile, master=self.c)]
            if theme == 'glass':
                self.bands.append(
                    ImageTk.PhotoImage(tile.transpose(Image.Transpose.FLIP_TOP_BOTTOM), master=self.c)
                )
        end = {
            'summary': self.summary,
            'overview': self.overview,
            'analysis': self.analysis,
            'directory': self.directory,
            'health': self.health,
            'detail': self.detail,
            'home': self.home,
            'records': self.records,
            'task': self.task,
            'settings': self.preferences,
            'sources': lambda: self.source_page.draw(),
            'record': self.record,
            'network': self.network_page,
        }[self.page]()
        if self.account and self.page == 'overview':
            self.text(400, end + 6, '上传 / 下载   ' + self.rates(), 11, SOFT, False, 'e')
            end += 20
        self.content_height = max(self.h, round((end + 20) * self.scale))
        height = self.bands[0].height()
        count = (
            math.ceil(self.content_height / height)
            if self.m.config.get('theme') in ('glass', 'journal')
            else 1
        )
        for i in range(count):
            self.c.create_image(
                0,
                i * height,
                image=self.bands[i % len(self.bands)],
                anchor='nw',
                tags=('stationary', 'backdrop'),
            )
        self.c.tag_lower('backdrop')
        self.c.configure(scrollregion=(0, 0, self.w, self.content_height), yscrollincrement=1)
        self.rendered_layout = (self.page, self.scale, self.h, self.left)
        self.settle_content()

    def prepare_assets(self):
        # Tk resolves fallback glyphs lazily, even for a cached font. Prime
        # one group per idle slice, using the same layout path as real labels.
        if not self.m.running or getattr(self, 'primed_scale', None) == self.scale:
            return
        if self.animations:
            self.panel.after(100, self.prepare_assets)
            return
        self.primed_scale = scale = self.scale
        self.warm_ring()
        labels = 'Token 趋势 产品消耗 模型与活动 7 天 全部 自定义 区间累计 日周月 5 小时额度 每周额度 本地 Work 估算'
        groups = iter(
            [
                (20, True, '用量分析 全部对话 用量轨迹 网络'),
                (11, False, '空框无记录 · 灰色为零 最近运行优先 完整 部分统计 暂不可用 ›'),
                (12, True, labels + ' ● 输入 输出 本期 按对话 按轮次 按用量'),
                (
                    12,
                    False,
                    labels + ' 悬停查看数值 · 周/月按区间内记录汇总 有记录日均 峰值 完整 部分统计 暂不可用',
                ),
                (15, True, '每日活动'),
                (11, True, '活动强度'),
                (16, True, '任务用量对比'),
                (13, False, 'Work 估算'),
                (13, True, '数据来源 ↗'),
                (10, False, '输入占比'),
                (17, True, '0123456789.%'),
            ]
            + [(n, n not in (10, 12), None) for n in (12, 23, 14, 10, 15)]
        )

        def warm():
            if not self.m.running or self.scale != scale:
                return
            if self.animations:
                self.panel.after(100, warm)
                return
            group = next(groups, None)
            if group is None:
                return
            size, bold, value = group
            f = self.font(size, bold, value is None)
            item = self.c.create_text(-10000, -10000, text=value or '0123456789.,%', font=f)
            self.c.delete(item)
            self.panel.after(32, warm)

        self.panel.after_idle(warm)

    def warm_ring(self):
        if self.ring_key != self.scale:
            self.ring = orbit(self.scale, self.colors)
            self.ring_key = self.scale

    def open_path(self, path):
        try:
            if path.is_file():
                subprocess.Popen([system_program('explorer.exe'), '/select,', str(path)])
            elif path.is_dir():
                os.startfile(path)
            else:
                self.feedback('本机尚未生成该来源文件', False)
        except OSError:
            self.feedback('无法打开文件，请检查路径和权限', False)
