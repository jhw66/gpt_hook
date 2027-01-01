"""Drawer components shared by address details and on-demand diagnostics."""

import threading
import time
from concurrent.futures import Future
from ipaddress import ip_interface

from codex_monitor.network.adapters import local_snapshot, public_address
from codex_monitor.network.connections import gateway_ping
from codex_monitor.network.direct_exit import direct_address
from codex_monitor.ui.style import AMBER, INK, MINT, SOFT, VIOLET


class AddressPage:
    def init_addresses(self):
        self.jobs = {}
        self.results = {}
        self.failures = {}
        self.finished = {}
        self.nic = None
        self.ping_target = None
        self.compared_nic = None

    def run_network_job(self, name, work, tab, timeout=12):
        """Workers only return values. All Tk operations stay on the UI thread."""
        if name in self.jobs:
            return
        future = Future()
        self.jobs[name] = future
        self.failures.pop(name, None)
        if name != 'routes':
            self.results.pop(name, None)
        self.finished.pop(name, None)
        deadline = time.monotonic() + timeout

        def worker():
            try:
                future.set_result(work())
            except Exception as error:
                future.set_exception(error)

        def poll():
            if not self.m.running or self.jobs.get(name) is not future:
                return
            if not future.done() and time.monotonic() < deadline:
                self.panel.after(100, poll)
                return
            del self.jobs[name]
            self.finished[name] = time.strftime('%H:%M:%S')
            if not future.done():
                self.failures[name] = '超时，请重试'
            elif future.exception():
                self.failures[name] = '读取失败，请重试'
            else:
                self.results[name] = future.result()
            if name in self.failures:
                self.results.pop(name, None)
            if self.page == 'network' and self.net_tab == tab:
                self.draw()

        threading.Thread(target=worker, daemon=True, name='network-' + name).start()
        self.panel.after(100, poll)

    def data_row(self, y, label, value, color=INK, copy=None):
        self.text(20, y, label, 12, SOFT, limit=91)
        end = y + 30
        if value and self.font(12, True).measure(value) > 282 * self.scale:
            end = self.wrapped_label(116, y - 9, 282, value, 12, color, True) + 21
        else:
            self.text(400, y, value or '—', 12, color, True, 'e')
        if value:
            self.action(17, y - 14, 386, end - y - 1, lambda: self.copy_value(copy or value))
        return end

    def query_exit(self, nic=None):
        if any(k in self.jobs for k in ('v4', 'v6', 'direct4', 'direct6')):
            return
        self.compared_nic = nic.name if nic else None
        for v in (4, 6):
            if nic:
                self.run_network_job('direct' + str(v), lambda v=v: direct_address(nic, v), 4, 18)
            self.run_network_job('v' + str(v), lambda v=v: public_address(v), 4)
        self.draw()

    def load_addresses(self):
        self.run_network_job('local', local_snapshot, 4)
        self.draw()

    def address_page(self):
        if 'local' not in self.jobs and 'local' not in self.finished:
            self.run_network_job('local', local_snapshot, 4)
        host, proxy, adapters = self.results.get('local', ('', None, []))
        self.text(20, 131, '本机网卡', 15, INK, True)
        self.text(120, 131, self.finished.get('local', ''), 11, SOFT)
        self.pill(309, 131, 91, '读取中' if 'local' in self.jobs else '刷新本机', self.load_addresses)
        if adapters:
            default = next((a for a in adapters if a.up and a.mac and a.gateways), adapters[0])
            nic = next((a for a in adapters if a.name == self.nic), default)
            index = adapters.index(nic)

            def switch(step):
                self.choose(nic=adapters[(index + step) % len(adapters)].name)

            name_end = self.wrapped_label(20, 167, 229, nic.name, 15, INK, True)
            self.action(20, 161, 230, name_end - 156, lambda: self.copy_value(nic.name))
            self.pill(260, 178, 39, '‹', lambda: switch(-1))
            self.text(330, 178, f'{index + 1} / {len(adapters)}', 11, SOFT, False, 'center')
            self.pill(361, 178, 39, '›', lambda: switch(1))
            top = max(198, name_end + 8)
            self.text(20, top + 7, '已连接' if nic.up else '未连接', 11, MINT if nic.up else AMBER, True)
            bottom = self.wrapped_label(79, top, 320, nic.description, 11, SOFT)
            self.action(79, top - 5, 320, bottom - top + 12, lambda: self.copy_value(nic.description))
            y = max(top + 45, bottom + 26)
            entries = []

            def row(label, value, color=INK):
                nonlocal y
                y = self.data_row(y, label, value, color)
                if value:
                    entries.append(f'{label}  {value}')

            for value in nic.ipv4 or ('',):
                row('本机 IPv4', value.split('/')[0], MINT)
            row('MAC 地址', nic.mac, VIOLET)
            for value in nic.ipv6 or ('',):
                row('本机 IPv6', value)
        else:
            self.text(
                20,
                180,
                self.failures.get('local', '正在读取网卡…' if 'local' in self.jobs else '未找到网卡'),
                12,
                SOFT,
            )
            y = 222
        self.line(20, y, 400)
        self.text(20, y + 34, '公网出口', 15, INK, True)
        busy = any(k in self.jobs for k in ('v4', 'v6', 'direct4', 'direct6'))
        if busy:
            self.text(400, y + 34, '正在查询…', 12, SOFT, False, 'e')
        else:
            self.pill(151, y + 34, 108, '仅当前路径', self.query_exit)
            if adapters and nic.up and nic.index:
                self.pill(270, y + 34, 130, '直连对比', lambda: self.query_exit(nic), True)
        y += 72
        if self.compared_nic:
            self.text(20, y, '直连网卡  ·  ' + self.compared_nic, 12, INK, True, limit=265)
            self.text(400, y, self.finished.get('v4', ''), 11, SOFT, False, 'e')
            y += 32
        for v in ('4', '6'):
            paths = [('v' + v, '代理路径' if proxy else '当前路径', MINT)]
            if self.compared_nic:
                paths.insert(0, ('direct' + v, '网卡直连', VIOLET))
            for key, label, color in paths:
                label += ' v' + v
                if key in self.results:
                    self.data_row(y, label, self.results[key], color)
                else:
                    message = (
                        '未取得地址'
                        if key in self.failures
                        else '查询中…'
                        if key in self.jobs
                        else '尚未查询'
                    )
                    self.text(20, y, label, 12, SOFT)
                    self.text(400, y, message, 12, AMBER if key in self.failures else SOFT, False, 'e')
                y += 30
        self.text(20, y, '直连时 ipify 可见该网卡出口 IP，不改系统设置。', 11, SOFT, limit=380)
        self.text(20, y + 21, '代理按系统分流。请选实体网卡，VPN 可能影响结果。', 11, SOFT, limit=380)
        if not adapters:
            return y + 50
        self.line(20, y + 48, 400)
        self.text(20, y + 80, '连接详情', 15, INK, True)

        def traffic():
            self.adapter = nic.name
            self.network_tab(0)

        self.pill(286, y + 80, 114, '查看速率  ›', traffic)
        y += 122
        row('主机名', host)
        for raw in nic.ipv4:
            if '/' in raw:
                ip = ip_interface(raw)
                row('子网掩码', str(ip.netmask))
                row('所在子网', str(ip.network))
        for addr in nic.gateways or ('',):
            row('网关', addr)
        for addr in nic.dns or ('',):
            row('DNS 服务器', addr)
        gw = next((addr for addr in nic.gateways if ':' not in addr and addr != '0.0.0.0'), None)
        if gw:
            y = self.gateway_check(y, nic.name, gw)
        row('DHCP v4', ('开启' if nic.dhcp else '关闭') if nic.dhcp is not None else '')
        row('链路速率', f'{nic.speed} Mbps' if nic.up and nic.speed > 0 else '')
        row('MTU', f'{nic.mtu} 字节' if nic.mtu else '')
        row('错误  收 / 发', ' / '.join(map(str, nic.errors)))
        row('丢弃  收 / 发', ' / '.join(map(str, nic.drops)))
        row('IPv4 路由', next((a.name for a in adapters if a.preferred), ''))
        row('HTTPS 代理', '检测到代理配置' if proxy else '未检测到显式配置')
        self.text(20, y, '路由按 1.1.1.1 在本机查表。链路速率为系统报告值。', 11, SOFT)
        self.text(20, y + 21, '错误与丢弃为系统累计计数，部分驱动不提供完整数据。', 11, SOFT)
        self.button(20, y + 63, 178, '复制本机信息', lambda: self.copy_value('\n'.join([nic.name, *entries])))
        self.button(222, y + 63, 178, '自动选择网卡', lambda: self.choose(nic=None))
        return y + 99

    def gateway_check(self, y, name, gw):
        def start():
            if 'ping' not in self.jobs:
                self.ping_target = (name, gw)
                self.run_network_job('ping', lambda: gateway_ping(gw), 4)
                self.draw()

        self.pill(20, y + 10, 150, '检测中…' if 'ping' in self.jobs else 'Ping 网关 × 4', start)
        self.text(400, y + 10, gw, 12, SOFT, False, 'e')
        self.action(180, y - 5, 223, 30, lambda: self.copy_value(gw))
        y += 53
        if self.ping_target != (name, gw):
            return y
        if 'ping' in self.failures:
            self.text(20, y, '系统无法执行 Ping，请稍后重试。', 12, AMBER)
            return y + 32
        if 'ping' in self.results:
            samples = self.results['ping']
            ok = [ms for ms in samples if ms is not None]
            self.text(20, y, '  /  '.join('无应答' if x is None else f'{x} ms' for x in samples), 12, INK)
            self.text(400, y, f'回复 {len(ok)} / 4', 12, MINT if len(ok) == 4 else AMBER, True, 'e')
            note = (
                f'平均 {sum(ok) / len(ok):.1f} ms  ·  丢包 {100 - 25 * len(ok)}%'
                if ok
                else '网关可能禁用 ICMP，无应答不代表断网。'
            )
            self.text(20, y + 23, note, 11, SOFT)
            y += 56
        return y
