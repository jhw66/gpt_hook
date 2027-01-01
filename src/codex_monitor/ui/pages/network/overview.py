"""Network panel in the existing single-window drawer."""

import time
import tkinter as tk
from datetime import date, timedelta

from PIL import Image, ImageDraw, ImageFilter, ImageTk

from codex_monitor.network.connectivity import SITES, Checks, domain
from codex_monitor.ui.pages.network.address_page import AddressPage
from codex_monitor.ui.pages.network.route_page import RoutePage
from codex_monitor.ui.style import AMBER, INK, LINE, MINT, NIGHT, SOFT, TRACK, VIOLET, bytes_text


def speed(value, bits=False):
    if value is None:
        return '—'
    if bits:
        return f'{value * 8 / 1000000:.2f} Mbps'

    return bytes_text(value) + '/s'


class NetworkPage(AddressPage, RoutePage):
    network_sections = {0: '实时速率', 2: '每日流量', 3: '应用流量', 7: '网络诊断'}

    def init_network(self):
        self.init_addresses()
        self.init_routes()
        self.adapter = None
        self.adapters = []
        self.net_tab = 0
        self.daily_origin = None
        self.month = None
        self.daily_adapter = None
        self.flow_date = None
        self.process_mode = False
        self.app_filter = None
        self.flow_start = 0
        self.checks = Checks()
        self.target_entry = None
        self.target_note = ''
        self.custom_sites = []
        saved = self.m.config.get('test_sites', [])
        for raw in saved if isinstance(saved, list) else []:
            try:
                host = domain(str(raw))
            except ValueError:
                continue
            if host not in SITES and host not in self.custom_sites:
                self.custom_sites.append(host)

    def open_network(self):
        if self.page != 'network':
            self.navigate('network')
        else:
            self.jump_to(0)

    def network_page(self):
        self.text(20, 31, '网络', 20, INK, True)
        subtitle = {
            6: '当前连接  /  按应用',
            7: '按需检测',
            4: '点击数值复制  /  快照',
            1: 'HTTPS  /  按需检测',
            2: '按本机日期汇总',
            3: '应用与进程  /  ETW',
        }.get(self.net_tab, '实时速率  ·  ' + time.strftime('%H:%M:%S'))
        self.text(400, 31, subtitle, 11, SOFT, False, 'e')
        self.tabs(
            75, self.network_sections, 7 if self.net_tab in (1, 4, 6) else self.net_tab, self.network_tab
        )
        self.line(20, 97, 400)
        if self.net_tab in (1, 4, 6, 7):
            return self.diagnostics()
        if self.net_tab == 2:
            return self.daily_page()
        if self.net_tab == 3:
            return self.process_page()
        return self.traffic_page()

    def diagnostics(self):
        groups = (
            (4, '本机地址', '网卡和 IP', self.address_page),
            (6, '应用分流', '连接路径', self.routes_page),
            (1, '连通检测', 'HTTPS', self.test_page),
        )
        y = 143
        s = self.scale
        for key, label, note, render in groups:
            opened = self.net_tab == key
            self.card(20, y - 25, 380, 50, '#1a3446' if opened else '#101a2e')
            color = MINT if opened else INK
            self.text(71, y, label, 14, color, True)
            self.text(351, y, note, 11, SOFT, False, 'e')

            def stroke(*coords):
                self.c.create_line(
                    *(v * s for v in coords), width=1.65 * s, capstyle='round', joinstyle='round', fill=color
                )

            if key == 4:
                stroke(37, y - 7, 55, y - 7, 55, y + 5, 37, y + 5, 37, y - 7)
                stroke(46, y + 5, 46, y + 9)
                stroke(41, y + 9, 51, y + 9)
            elif key == 6:
                stroke(37, y, 43, y, 49, y - 6, 55, y - 6)
                stroke(43, y, 49, y + 6, 55, y + 6)
                for h in (-6, 6):
                    stroke(52, y + h - 3, 55, y + h, 52, y + h + 3)
            else:
                stroke(36, y, 41, y, 45, y - 8, 49, y + 8, 52, y, 57, y)
            delta = 3 if opened else -3
            stroke(369, y + delta, 375, y - delta, 381, y + delta)
            self.action(20, y - 25, 380, 50, lambda k=key: self.network_tab(7 if self.net_tab == k else k))
            if opened:
                # Existing pages start below a 100-unit header. Translate their
                # canvas items and hit regions together, including Entry windows.
                first = len(self.c.find_all())
                hit = len(self.targets)
                shift = y + 30 - 100
                end = render()
                for item in self.c.find_all()[first:]:
                    self.c.addtag_withtag('diagnostic-body', item)
                self.c.move('diagnostic-body', 0, shift * s)
                self.targets[hit:] = [
                    (x, a + shift, r, b + shift, fn) for x, a, r, b, fn in self.targets[hit:]
                ]
                y = end + shift + 31
            else:
                y += 61
        return y

    def network_tab(self, key):
        if key == 7 and self.net_tab not in (1, 4, 6, 7):
            saved = self.m.config.get('diagnostic_open')
            if saved in (1, 4, 6):
                key = saved
        if key == self.net_tab:
            return
        if key in (1, 4, 6, 7):
            self.m.config['diagnostic_open'] = None if key == 7 else key
            self.m.save()
        if key != 3:
            self.daily_origin = None
        self.c.focus_set()
        self.c.yview_moveto(0)
        self.choose(net_tab=key)

    def cycle_adapter(self, step):
        views = self.m.network.meter.view
        # Keep the order stable while stepping through the adapters.
        if self.adapter is None or set(self.adapters) != {k for k in views if k}:
            self.adapters = sorted((k for k in views if k), key=lambda k: (-sum(views[k][1]), k))
        options = [None] + self.adapters
        i = options.index(self.adapter) if self.adapter in options else 0
        self.adapter = options[(i + step) % len(options)]
        self.draw()

    def capture_gate(self, top, height):
        # Render unavailable rows offscreen. No screenshots or private values
        # are needed. Cache the blur for the one-second refresh cycle.
        s = self.scale
        p = self.colors
        w, h = round(380 * s), round(height * s)
        key = (w, h, p[TRACK], p[SOFT], p[MINT])
        if getattr(self, 'gate_key', None) != key:
            image = Image.new('RGBA', (w, h))
            draw = ImageDraw.Draw(image)
            draw.rounded_rectangle((0, 0, w - 1, h - 1), radius=round(12 * s), fill=p[TRACK])
            rows = Image.new('RGBA', image.size)
            ink = ImageDraw.Draw(rows)
            count = max(2, round(height / 32))
            for i in range(count):
                y = (i + 0.5) * h / count
                for x, end, color in ((17, 85 + (i % 3) * 15, SOFT), (300 + (i % 2) * 20, 362, MINT)):
                    ink.rounded_rectangle(
                        (x * s, y - 4 * s, end * s, y + 4 * s), radius=3 * s, fill=p[color] + '88'
                    )
            image.alpha_composite(rows.filter(ImageFilter.GaussianBlur(4 * s)))
            self.gate_image = ImageTk.PhotoImage(image, master=self.c)
            self.gate_key = key
        self.c.create_image(20 * s, top * s, image=self.gate_image, anchor='nw', tags='capture-gate')
        size = min(56, max(25, height * 0.34))
        x, y = 210, top + height / 2 - 11
        self.c.create_polygon(
            x * s,
            (y - size * 0.51) * s,
            (x - size * 0.56) * s,
            (y + size * 0.42) * s,
            (x + size * 0.56) * s,
            (y + size * 0.42) * s,
            fill=AMBER,
            outline=AMBER,
            joinstyle='round',
            width=3 * s,
            tags='capture-alert',
        )
        self.text(x, y + size * 0.08, '!', round(size * 0.66), NIGHT, True, 'center')
        self.text(x, y + size * 0.5 + 14, '授权进程采集', 12, INK, True, 'center')
        width = max(114, size * 1.3)
        self.action(x - width / 2, top, width, height, self.request_capture)

    def request_capture(self):
        net = self.m.network
        if net.active or self.modal:
            return
        self.modal = True
        try:
            net.authorize()
        finally:
            self.modal = False
        self.draw()
        if not net.active:
            self.feedback(net.status[:23], False)

    def traffic_page(self):

        net = self.m.network
        meter = net.meter
        view = meter.view
        self.text(20, 130, self.adapter or '整机 · 所有网卡', 14, INK, True, limit=256)
        self.pill(298, 130, 46, '‹', lambda: self.cycle_adapter(-1))
        self.pill(354, 130, 46, '›', lambda: self.cycle_adapter(1))
        rate, total, day, history = view.get(self.adapter, (None, None, None, ()))
        bits = self.m.config.get('speed_unit') == 'bits'
        for i, (x, title, color) in enumerate(((20, '↓  下载', MINT), (218, '↑  上传', VIOLET))):
            self.text(x, 178, title, 13, color, True)
            self.text(x, 210, speed(rate[i] if rate else None, bits), 20, INK, True, limit=182, mono=True)
        self.text(20, 253, '最近 60 次采样', 11, SOFT)
        peak = max((max(pair) for pair in history), default=0)
        self.text(400, 253, '峰值  ' + speed(peak if history else None, bits), 11, SOFT, False, 'e')
        for y in (275, 313, 351):
            self.line(20, y, 400, LINE)
        for i, color in enumerate((MINT, VIOLET)):
            if len(history) < 2:
                continue
            points = []
            for index, pair in enumerate(history):
                x = 398 - (len(history) - 1 - index) * 376 / 59
                y = 350 - 74 * pair[i] / max(1, peak)
                points.extend((x * self.scale, y * self.scale))
            self.c.create_line(*points, fill=color, width=2 * self.scale, joinstyle='round')
            x, y = points[-2:]
            r = 3 * self.scale
            self.c.create_oval(x - r, y - r, x + r, y + r, fill=color, outline='')
        if not rate:
            self.text(
                210,
                313,
                '等待网卡数据'
                if not self.adapter or self.adapter in view
                else '网卡已断开，可切换到其他网卡',
                12,
                SOFT,
                False,
                'center',
            )

        def size(value):
            return bytes_text(value) if value is not None else '—'

        for i, (name, pair) in enumerate((('统计范围', None), ('今日已记录', day), ('本次运行', total))):
            y = 386 + i * 32
            self.text(20, y, name, 12, SOFT)
            for j, x in enumerate((206, 302, 400)):
                val = (
                    ('下载', '上传', '合计')[j]
                    if i == 0
                    else size((pair[j] if j < 2 else sum(pair)) if pair else None)
                )
                self.text(x, y, val, 11, SOFT if not i else INK, bool(i), 'e', limit=93)
        since = time.strftime('%m/%d %H:%M', time.localtime(meter.started))
        note = '本次启动 ' + since + ' · 今日仅累计监视器运行期间的流量'
        self.text(
            20,
            483,
            note if meter.saved else '今日记录保存失败，退出后可能丢失。',
            11,
            SOFT if meter.saved else AMBER,
            limit=380,
        )
        self.text(20, 506, '多网卡或 VPN 可能重复计数，可用箭头单选网卡。', 11, SOFT, limit=380)
        self.line(20, 533, 400)
        self.text(20, 564, 'Codex 进程流量', 15, INK, True)
        if net.active:
            self.text(400, 564, net.status, 11, MINT, False, 'e', limit=225)
            self.metric(
                601,
                '当前下载 / 上传',
                speed(net.received_rate, bits) + '   /   ' + speed(net.sent_rate, bits),
            )
            self.metric(632, '本次采集总量', size(sum(net.captured) if net.captured else None))
            if net.captured:
                self.metric(663, '已下载 / 已上传', '   /   '.join(size(n) for n in net.captured))
            else:
                self.text(20, 663, '未收到进程采样时显示横线，整机统计仍可用。', 11, SOFT)
        else:
            self.capture_gate(584, 104)
        self.text(20, 714, '进程流量包含后台通信，不能与整机流量重复相加。', 11, SOFT, limit=378)

        def details():
            self.nic = self.adapter
            self.network_tab(4)

        def daily():
            self.daily_adapter = self.adapter
            self.month = None
            self.network_tab(2)

        self.line(20, 741, 400)
        self.choices(780, '速率单位', 'speed_unit', {'bytes': '字节 / 秒', 'bits': 'Mbps'}, 'bytes')
        self.button(20, 844, 121, '本机地址  ›', details)
        self.button(149, 844, 121, '每日流量  ›', daily)
        self.button(278, 844, 122, '前往连通测试  ›', lambda: self.network_tab(1))
        return 873

    def daily_page(self):

        month = self.month or date.today().replace(day=1)
        last = (month + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        days = self.m.network.meter.days

        def change(value):
            self.month = value.replace(day=1) if value else None
            self.c.yview_moveto(0)
            self.draw()

        self.text(20, 130, month.strftime('%Y 年 %m 月'), 15, INK, True)
        self.pill(204, 130, 48, '‹', lambda: change(month - timedelta(days=1)))
        self.pill(262, 130, 76, '本月', lambda: change(None))
        if last < date.today():
            self.pill(348, 130, 48, '›', lambda: change(last + timedelta(days=1)))
        selected = self.daily_adapter
        tables = [(d, table) for d, table in sorted(days.items(), reverse=True) if month <= d <= last]
        adapters = {k for _, table in tables for k in table if k}
        if selected:
            adapters.add(selected)
        options = [None] + sorted(adapters)

        def cycle(step):
            self.choose(daily_adapter=options[(options.index(selected) + step) % len(options)])

        self.text(20, 178, selected or '整机 · 所有网卡', 14, INK, True, limit=256)
        if len(options) > 1:
            self.pill(298, 178, 46, '‹', lambda: cycle(-1))
            self.pill(354, 178, 46, '›', lambda: cycle(1))
        rows = [(d, t[selected]) for d, t in tables if selected in t]
        self.text(
            20, 230, bytes_text(sum(sum(pair) for _, pair in rows)) if rows else '—', 25, INK, True, mono=True
        )
        self.text(400, 230, f'{len(rows)} 天有记录', 12, SOFT, False, 'e')
        if rows:
            down, up = (sum(pair[i] for _, pair in rows) for i in range(2))
            self.text(20, 269, '↓  ' + bytes_text(down), 13, MINT, True)
            self.text(210, 269, '↑  ' + bytes_text(up), 13, VIOLET, True)
        self.text(20, 307, '仅统计运行期间的增量，缺少记录的日期不计为零。', 11, SOFT)
        self.text(
            20,
            330,
            '按网卡名归组。应用进程仅支持整机视图。'
            if selected
            else '点击日期查看应用与进程。VPN 可能导致整机重复计数。',
            11,
            SOFT,
        )
        self.flow_columns(370, '日期')
        peak = max((sum(pair) for _, pair in rows), default=0)
        y = 410
        for d, pair in rows:
            self.flow_columns(y, '今天' if d == date.today() else d.strftime('%m/%d'), pair)
            self.line(20, y + 18, 400, TRACK, 4)
            if sum(pair):
                x = 20 + 380 * pair[0] / peak
                if pair[0]:
                    self.line(20, y + 18, x, MINT, 4)
                if pair[1]:
                    self.line(x, y + 18, x + 380 * pair[1] / peak, VIOLET, 4)
            if not selected:
                self.action(15, y - 18, 390, 44, lambda d=d: self.select_day(d))
            y += 51
        if not rows:
            self.text(210, y + 22, '当前范围本月暂无采样', 13, SOFT, False, 'center')
        return y + 62

    def flow_columns(self, y, label, pair=None):

        self.text(20, y, label, 12, INK if pair else SOFT, bool(pair), limit=118)
        for i, (x, title) in enumerate(((219, '下载'), (307, '上传'), (400, '合计'))):
            value = bytes_text(pair[i] if i < 2 else sum(pair)) if pair else title
            self.text(x, y, value, 11, (MINT, VIOLET, INK)[i] if pair else SOFT, i == 2, 'e', limit=84)

    def select_day(self, day):
        if self.net_tab == 2:
            self.daily_origin = self.c.yview()[0]
        self.flow_date = None if day == date.today() else day
        self.process_mode = False
        self.app_filter = None
        self.flow_start = 0
        self.c.yview_moveto(0)
        if self.net_tab != 3:
            self.network_tab(3)
        else:
            self.draw()

    def process_page(self):

        net = self.m.network
        day = self.flow_date or date.today()

        def mode(process, app=None):
            self.choose(process_mode=process, app_filter=app, flow_start=0)
            self.c.yview_moveto(0)

        self.text(20, 130, day.isoformat(), 15, INK, True)
        self.pill(204, 130, 48, '‹', lambda: self.select_day(day - timedelta(days=1)))
        self.pill(262, 130, 76, '今天', lambda: self.select_day(date.today()))
        if day < date.today():
            self.pill(348, 130, 48, '›', lambda: self.select_day(day + timedelta(days=1)))
        rows = net.process_usage(day, self.process_mode, self.app_filter)
        if not net.active and not rows and day == date.today() and not self.app_filter:
            self.text(20, 182, '整机网卡', 12, SOFT)
            whole = net.meter.days.get(day, {}).get(None)
            self.text(400, 182, bytes_text(sum(whole)) if whole else '未记录', 13, INK, True, 'e')
            self.text(20, 228, '应用与进程', 15, INK, True)
            self.capture_gate(253, 202)
            return 479
        self.tabs(177, {False: '按应用', True: '按进程'}, self.process_mode, mode)
        whole = net.meter.days.get(day, {}).get(None)
        self.text(20, 221, '整机网卡', 12, SOFT)
        self.text(400, 221, bytes_text(sum(whole)) if whole else '未记录', 13, INK, True, 'e')
        title = self.app_filter or ('进程采集合计' if net.active else '已记录进程流量')
        self.text(20, 251, title, 12, MINT, True, limit=235)
        self.text(
            400, 251, bytes_text(sum(r[3] + r[4] for r in rows)) if rows else '未记录', 13, INK, True, 'e'
        )
        if not net.active and day == date.today():
            self.capture_gate(266, 68)
        else:
            self.text(20, 284, '进程按 TCP / UDP 统计，范围与整机不同，不能相加。', 11, SOFT)
            self.text(20, 307, net.status if net.active else '历史采集记录', 11, SOFT, limit=235)
        if self.app_filter:
            self.pill(20, 353, 166, '‹  返回全部应用', lambda: mode(False))
        else:
            note = (
                '进程名下方为 PID 和启动时间'
                if self.process_mode
                else '按程序名或软件包归组 · 点击应用查看所属进程'
            )
            self.text(20, 350, note, 11, SOFT)
        if not rows:
            self.text(210, 431, '当天暂无进程记录', 15, INK, True, 'center')
            self.text(210, 466, '授权后约 5 秒汇总一次，仅记录有流量的进程。', 12, SOFT, False, 'center')
            self.text(210, 491, '未授权时段无法补录，仍可查看整机每日流量。', 12, SOFT, False, 'center')
            return 535
        self.flow_columns(390, '进程' if self.process_mode else '应用')
        y = 431
        for name, n, started, down, up in rows[self.flow_start : self.flow_start + 20]:
            self.flow_columns(y, name, (down, up))
            if self.process_mode:
                note = f'PID {n}'
                if started:
                    note += '  ·  ' + time.strftime('%m/%d %H:%M:%S', time.localtime(started / 1000))
            else:
                note = f'{n} 个进程   ›'
                self.action(15, y - 16, 390, 51, lambda app=name: mode(True, app))
            self.text(20, y + 20, note, 11, SOFT)
            self.line(20, y + 37, 400)
            y += 56

        def turn(step):
            self.flow_start += step
            self.c.yview_moveto(0)
            self.draw()

        if self.flow_start:
            self.pill(20, y + 10, 94, '上一页', lambda: turn(-20))
        self.text(
            210, y + 10, f'{self.flow_start // 20 + 1} / {(len(rows) + 19) // 20}', 12, SOFT, False, 'center'
        )
        if len(rows) > self.flow_start + 20:
            self.pill(306, y + 10, 94, '下一页', lambda: turn(20))
        return y + 50

    def start_checks(self, hosts):
        if self.checks.pending:
            return
        self.target_note = ''
        self.checks.start(hosts)
        batch = self.checks.batch
        self.draw()

        def update():
            if not self.m.running or batch != self.checks.batch:
                return
            pending = len(self.checks.pending)
            self.checks.drain()
            if self.page == 'network' and self.net_tab == 1 and len(self.checks.pending) != pending:
                self.draw()
            if self.checks.pending:
                self.panel.after(150, update)

        self.panel.after(150, update)

    def batch_checks(self):
        if self.checks.pending:
            self.checks.cancel()
            self.draw()
        else:
            self.start_checks([*SITES, *self.custom_sites])

    def edit_sites(self, remove=None):
        if self.checks.pending:
            return
        if remove:
            self.custom_sites.remove(remove)
            self.checks.results.pop(remove, None)
        else:
            try:
                host = domain(self.target_entry.get())
            except ValueError:
                self.target_note = '请输入公网域名，如 example.org，不含路径、端口或参数。'
                self.draw()
                return 'break'
            if host not in SITES and host not in self.custom_sites:
                self.custom_sites.append(host)
            self.target_entry.delete(0, 'end')
        self.m.config['test_sites'] = self.custom_sites.copy()
        self.m.save()
        self.target_note = ''
        if remove:
            self.draw()
        else:
            self.start_checks([host])
        return 'break'

    def test_page(self):
        busy = bool(self.checks.pending)
        self.text(20, 132, '平台连通性', 15, INK, True)
        self.pill(262, 132, 138, '停止测试' if busy else '全部测试  ↗', self.batch_checks, not busy)
        self.text(20, 171, '点击平台测试 HTTPS 首页，不发送登录信息。', 11, SOFT, limit=380)
        self.text(20, 194, '耗时含解析和连接，收到响应不代表能登录或对话。', 11, SOFT, limit=380)
        if self.target_entry is None:
            self.target_entry = tk.Entry(self.body, relief='flat', bd=0, highlightthickness=0)
            self.target_entry._tb_no_autostyle = True
            self.target_entry.bind('<Return>', lambda e: self.edit_sites())
            self.target_entry.bind('<MouseWheel>', self.scroll)
        field = self.target_entry
        field.configure(
            font=self.font(12), bg=self.colors[TRACK], fg=self.colors[INK], insertbackground=self.colors[MINT]
        )
        self.c.create_window(
            20 * self.scale,
            237 * self.scale,
            window=field,
            anchor='w',
            width=246 * self.scale,
            height=30 * self.scale,
        )
        field.lift()
        self.pill(275, 237, 125, '添加并测试', self.edit_sites)
        self.text(
            20,
            271,
            self.target_note or '自定义域名，例如 example.org   ·   保存到本机',
            11,
            AMBER if self.target_note else SOFT,
            limit=380,
        )
        y = 314
        for host in [*self.custom_sites, *SITES]:
            result = self.checks.results.get(host)
            custom = host not in SITES
            x = 356 if custom else 400
            self.text(20, y, SITES.get(host, host), 13, INK, True, limit=195)
            self.text(20, y + 21, '自定义站点' if custom else host, 11, SOFT, limit=193)
            if host in self.checks.pending:
                self.text(x, y + 9, '测试中…', 12, SOFT, False, 'e')
            elif result:
                code = str(result.code) + '  ' if result.code else ''
                color = MINT if result.code and result.code < 400 else AMBER
                self.text(x, y, code + result.status, 12, color, True, 'e')
                elapsed = f'{result.ms} ms   ·   ' if result.ms else ''
                self.text(
                    x,
                    y + 21,
                    elapsed + time.strftime('%H:%M:%S', time.localtime(result.at)),
                    11,
                    SOFT,
                    False,
                    'e',
                )
            else:
                self.text(x, y + 9, '测试  ›', 12, MINT, True, 'e')
            if not busy:
                self.action(15, y - 16, x - 10, 48, lambda h=host: self.start_checks([h]))
                if custom:
                    self.text(390, y + 9, '移除', 11, SOFT, False, 'e')
                    self.action(
                        360,
                        y - 16,
                        43,
                        48,
                        lambda h=host: self.confirm('移除 ' + h, lambda: self.edit_sites(h)),
                    )
            self.line(20, y + 37, 400)
            y += 56
        return y + 8
