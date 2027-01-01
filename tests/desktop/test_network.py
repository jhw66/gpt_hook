import json
import time
from datetime import date, timedelta
from unittest.mock import Mock, patch

from .window_case import WindowCase


class NetworkTests(WindowCase):
    def test_capture_gate_scales_and_preserves_available_data(self):
        from codex_monitor.network.meter import TrafficMeter

        d, m = self.d, self.m
        m.motion = False
        net = m.network
        net.active = False
        net.captured = None
        net.meter = TrafficMeter()
        net.process_usage.return_value = []
        d.open_network()

        def triangle():
            (item,) = d.c.find_withtag('capture-alert')
            x, y, r, b = d.c.bbox(item)
            return ((x + r) / 2 / d.scale, (y + b) / 2 / d.scale, (r - x) / d.scale)

        def labels():
            return [d.c.itemcget(i, 'text') for i in d.c.find_all() if d.c.type(i) == 'text']

        x, y, medium = triangle()
        self.assertIn('前往连通测试  ›', labels())
        self.tap(x, y)
        net.authorize.assert_called_once()
        self.assertTrue(d.c.find_withtag('capture-gate'))
        d.network_tab(3)
        self.assertIn('整机网卡', labels())
        self.assertGreater(triangle()[2], medium)
        net.process_usage.return_value = [('demo.exe', 1, 0, 120, 300)]
        d.draw()
        self.assertIn('demo.exe', labels())
        x, y, small = triangle()
        self.assertLess(small, medium)
        net.authorize.side_effect = lambda: setattr(net, 'active', True)
        self.tap(x, y)
        self.assertEqual(net.authorize.call_count, 2)
        self.assertFalse(d.c.find_withtag('capture-gate'))
        d.network_tab(0)
        self.assertFalse(d.c.find_withtag('capture-alert'))
        self.assertIn('当前下载 / 上传', labels())

    def test_network_addresses_on_demand(self):
        from codex_monitor.network.adapters import Adapter
        from codex_monitor.network.meter import TrafficMeter

        d = self.d
        self.m.motion = False
        self.m.network.meter = TrafficMeter()
        self.m.network.captured = None
        physical = Adapter(
            'Wi-Fi',
            True,
            ('192.168.0.7/255.255.255.0',),
            ('fe80::2%3',),
            72,
            1500,
            (1, 2),
            (3, 4),
            'AA:BB:CC:DD:EE:FF',
            gateways=('192.168.0.1',),
        )
        tunnel = Adapter('VPN', True, (), (), 0, 1300, (), (), preferred=True)

        def wait():
            until = time.monotonic() + 2
            while d.jobs and time.monotonic() < until:
                self.pump()
                time.sleep(0.01)
            self.assertFalse(d.jobs)

        def labels():
            return [d.c.itemcget(i, 'text') for i in d.c.find_all() if d.c.type(i) == 'text']

        with (
            patch(
                'codex_monitor.ui.pages.network.address_page.local_snapshot',
                return_value=('host', True, [tunnel, physical]),
            ),
            patch(
                'codex_monitor.ui.pages.network.address_page.public_address',
                side_effect=lambda v: '8.8.8.8' if v == 4 else '2001:4860::1',
            ) as lookup,
        ):
            d.open_network()
            d.network_tab(4)
            wait()
            lookup.assert_not_called()
            for text in ('Wi-Fi', '192.168.0.7', '192.168.0.0/24', physical.mac, 'fe80::2%3', 'VPN'):
                self.assertIn(text, labels())
            d.query_exit()
            wait()
            self.assertIn('8.8.8.8', labels())
            self.assertIn('2001:4860::1', labels())
            d.choose(nic='VPN')
            self.assertNotIn(physical.mac, labels())
            self.assertEqual(lookup.call_count, 2)
            with patch(
                'codex_monitor.ui.pages.network.address_page.direct_address',
                side_effect=lambda a, v: '9.9.9.9' if v == 4 else '2001:4860::2',
            ):
                d.choose(nic='Wi-Fi')
                d.query_exit(physical)
                wait()
                for value in ('9.9.9.9', '2001:4860::2', '8.8.8.8', '2001:4860::1'):
                    self.assertIn(value, labels())
                d.query_exit()
                wait()
                self.assertNotIn('9.9.9.9', labels())
            d.cycle_section(1)
            self.assertEqual(d.net_tab, 0)
            meter = self.m.network.meter
            meter.sample({'Wi-Fi': (0, 0), 'VPN': (0, 0)}, 0, date.today())
            meter.sample({'Wi-Fi': (500, 250), 'VPN': (300, 250)}, 1, date.today())
            d.network_tab(2)
            d.choose(daily_adapter='Wi-Fi')
            from codex_monitor.ui.style import bytes_text

            self.assertIn(bytes_text(750), labels())
            self.assertNotIn(bytes_text(1300), labels())
            d.choose(daily_adapter=None)
            self.assertIn(bytes_text(1300), labels())

    def test_summary_routes_individual_days_tasks_and_adapter_rates(self):
        from codex_monitor.network.meter import TrafficMeter
        from codex_monitor.ui.pages.network.overview import speed

        d, m = self.d, self.m
        m.motion = False
        today = date.today()
        d.account = m.account = Mock(view=({'usage': {'daily': {str(today): 300}}}, {}, {}), busy=False)
        m.network.active = False
        meter = m.network.meter = TrafficMeter()
        meter.sample({'Wi-Fi': (0, 0)}, 0, today)
        meter.sample({'Wi-Fi': (8192, 2048)}, 1, today)
        self.threads['0']['turns'][0]['end'] = None
        d.navigate('summary')

        def labels():
            return {
                d.c.itemcget(i, 'text'): d.c.coords(i)[1] / d.scale
                for i in d.c.find_all()
                if d.c.type(i) == 'text'
            }

        self.assertIn('↓ ' + speed(8192), labels())
        d.click(Mock(widget=d.c, x=round(102 * d.scale), y=round((labels()['今日用量'] + 114) * d.scale)))
        self.assertEqual((d.page, d.focus_day, d.span), ('analysis', today - timedelta(days=5), 7))
        d.back()
        self.tap(66, labels()['当前任务'] + 40)
        self.assertEqual((d.page, d.selected), ('detail', '0'))
        d.back()
        d.adapter = 'Wi-Fi'
        self.tap(66, labels()['实时网络'] + 40)
        self.assertEqual((d.page, d.net_tab, d.adapter), ('network', 0, None))
        d.back()
        d.preference('hidden_modules', d.module_order())
        self.tap(210, 243)
        self.assertEqual((d.page, d.settings_tab), ('settings', 1))

    def test_summary_and_diagnostics(self):
        d = self.d
        self.m.motion = False
        d.navigate('summary')
        d.preference('module_order', ['实时网络'])
        self.assertEqual(d.module_order()[0], '实时网络')
        d.settings()
        self.tap(367, d.layout_start + 55)
        self.assertIn('实时网络', self.m.config['hidden_modules'])
        d.net_tab = 7
        d.open_network()
        self.assertNotIn(5, d.network_sections)
        self.assertFalse(hasattr(d, 'fill_tool'))
        self.assertIn('本机地址', [d.c.itemcget(i, 'text') for i in d.c.find_all() if d.c.type(i) == 'text'])

    def test_diagnostic_accordion_and_visible_copy_feedback(self):
        from codex_monitor.network.adapters import Adapter
        from codex_monitor.network.meter import TrafficMeter

        d, m = self.d, self.m
        m.motion = False
        m.network.meter = TrafficMeter()
        m.network.captured = None
        d.open_network()
        d.network_tab(7)
        self.assertEqual(d.net_tab, 7)
        self.assertFalse(d.jobs)
        d.finished.update(local='11:22', routes='11:23')
        nic = Adapter(
            'Demo',
            True,
            ('192.168.0.7/24',),
            (),
            72,
            1500,
            (1, 2),
            (3, 4),
            'AA:BB:CC:DD:EE:FF',
            gateways=('192.168.0.1', '192.168.0.2'),
        )
        d.results.update(local=('host', False, [nic]), routes=(False, {}))

        def labels():
            return {d.c.itemcget(i, 'text'): d.c.coords(i) for i in d.c.find_all() if d.c.type(i) == 'text'}

        def select(name):
            x, y = labels()[name]
            self.tap(x / d.scale, y / d.scale)
            self.pump()

        self.tap(375, 143)
        self.assertEqual(d.net_tab, 4)
        self.assertNotIn('平台连通性', labels())
        self.assertEqual(json.loads(m.config_path.read_text(encoding='utf-8'))['diagnostic_open'], 4)
        d.jump_to(1)
        clipboard = []
        with (
            patch.object(d.panel, 'clipboard_clear'),
            patch.object(d.panel, 'clipboard_append', side_effect=clipboard.append),
            patch.object(d.panel, 'clipboard_get', side_effect=lambda: clipboard[-1]),
        ):
            for value in ('192.168.0.0/24', '192.168.0.1', '192.168.0.2'):
                select(value)
                self.assertEqual(clipboard[-1], value)
                self.assertIn('复制成功', d.toast.cget('text'))
            select('复制本机信息')
            self.assertIn('网关  192.168.0.2', clipboard[-1])
            self.assertIn('复制成功', d.toast.cget('text'))
            self.assertTrue(d.toast.winfo_ismapped())
            self.assertGreater(d.toast.winfo_y(), 0)
            self.assertLess(d.toast.winfo_y() + d.toast.winfo_height(), d.body.winfo_height())
            with patch.object(d.panel, 'clipboard_get', return_value='different'):
                select('192.168.0.2')
                self.assertIn('复制失败', d.toast.cget('text'))
        select('连通检测')
        self.assertEqual(d.net_tab, 1)
        self.assertNotIn('本机网卡', labels())
        self.assertIn('平台连通性', labels())
        select('应用分流')
        self.assertEqual(d.net_tab, 6)
        self.assertNotIn('平台连通性', labels())
        self.assertIn('自动 · 关', labels())
        d.network_tab(0)
        d.network_tab(7)
        self.assertEqual(d.net_tab, 6)
        self.tap(375, 204)
        self.assertEqual(d.net_tab, 7)
        self.assertIsNone(json.loads(m.config_path.read_text(encoding='utf-8'))['diagnostic_open'])
        d.network_tab(0)
        d.network_tab(7)
        self.assertEqual(d.net_tab, 7)

    def test_routes_summary_and_details(self):
        from codex_monitor.network.routes import Route

        d = self.d
        self.m.motion = False
        d.net_tab = 6
        rows = [
            Route('example.exe', 1, '直连', 'DIRECT', 'one'),
            Route('example.exe', 1, '代理', 'node', 'two'),
        ]
        d.results['routes'] = (True, {'example.exe': rows})
        d.finished['routes'] = '12:34:56'

        def labels():
            return [d.c.itemcget(i, 'text') for i in d.c.find_all() if d.c.type(i) == 'text']

        d.open_network()
        self.assertIn('混合  ›', labels())
        d.choose(route_filter='待确认')
        self.assertNotIn('example.exe', labels())
        d.choose(route_filter='直连')
        self.assertIn('example.exe', labels())
        d.open_route_details('example.exe')
        self.assertIn('DIRECT', labels())
        self.assertIn('node', labels())
        d.route_auto = True
        with patch.object(d, 'refresh_routes') as refresh:
            d.route_tick()
            refresh.assert_not_called()
            d.choose(route_app=None)
            d.route_tick()
            refresh.assert_called_once()
