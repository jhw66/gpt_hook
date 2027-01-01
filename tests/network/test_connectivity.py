import socket
import ssl
import time
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from codex_monitor.network.connectivity import Checks, Result, check_site, domain
from codex_monitor.network.meter import TrafficMeter
from codex_monitor.ui.pages.network.overview import speed


class ConnectivityTests(TestCase):
    def test_domains(self):
        self.assertEqual(domain(' HTTPS://Example.ORG/ '), 'example.org')
        self.assertEqual(domain('例子.中国'), 'xn--fsqu00a.xn--fiqs8s')
        for bad in (
            'http://a.com',
            'example.org/?foo',
            'localhost',
            '127.0.0.1',
            '[::1]',
            'foo.com:8080',
            'https://user:password@example.org',
            'bad.local',
            'a.b.net/path',
            'my site.com',
            '*.com',
            'a..org',
            'https://a.com/#token',
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                domain(bad)

    def test_public_only(self):
        with (
            patch('socket.getaddrinfo', return_value=[(None, None, None, None, ('192.168.0.1', 443))]),
            patch('codex_monitor.network.connectivity.build_opener') as opener,
        ):
            self.assertEqual(check_site('example.org').status, '非公网地址')
            opener.assert_not_called()

    def test_http_results_and_failures(self):
        with patch('codex_monitor.network.connectivity.build_opener') as opener:
            response = opener.return_value.open.return_value
            response.code = 200
            self.assertEqual(check_site('chatgpt.com').status, '可访问')
            req = opener.return_value.open.call_args.args[0]
            self.assertEqual(req.get_method(), 'HEAD')
            self.assertNotIn('Authorization', req.headers)
            self.assertNotIn('Cookie', req.headers)
            for code, status in (
                (302, '重定向'),
                (401, '需登录'),
                (403, '访问受限'),
                (405, '不支持 HEAD'),
                (421, '请求路由不匹配'),
                (429, '请求限流'),
                (503, '服务异常'),
            ):
                opener.return_value.open.side_effect = HTTPError(req.full_url, code, '', {}, BytesIO())
                result = check_site('chatgpt.com')
                self.assertEqual((result.code, result.status), (code, status))
            for error, status in (
                (TimeoutError(), '超时'),
                (ssl.SSLError(), 'TLS 失败'),
                (socket.gaierror(), '解析失败'),
            ):
                opener.return_value.open.side_effect = URLError(error)
                self.assertEqual(check_site('chatgpt.com').status, status)

    def test_mixed_dns_uses_only_public_destinations_when_direct(self):
        rows = [(0, 0, 0, 0, (ip, 443)) for ip in ('::1', '192.168.1.3', '1.1.1.1')]
        with (
            patch('socket.getaddrinfo', return_value=rows),
            patch('codex_monitor.network.connectivity.getproxies', return_value={}),
            patch('codex_monitor.network.connectivity.direct_head', return_value=200) as direct,
        ):
            self.assertEqual(check_site('example.org').code, 200)
            direct.assert_called_once_with('example.org', ['1.1.1.1'], 6)

    def test_meter_handles_reset_day_change_and_reconnect(self):
        m = TrafficMeter()
        day = date.today()
        m.sample({'a': (100, 80)}, 10, day)
        self.assertIsNone(m.view[None][0])
        m.sample({'a': (150, 92), 'b': (12000, 4)}, 12, day)
        self.assertEqual(m.view[None][:3], ((25, 6), (50, 12), (50, 12)))
        m.sample({'a': (1, 2)}, 13, day)
        self.assertEqual(m.view[None][0], (0, 0))
        m.sample({'a': (11, 4), 'b': (13000, 44)}, 14, day + timedelta(days=1))
        self.assertEqual(m.view[None][:3], ((10, 2), (60, 14), (10, 2)))
        self.assertIsNone(m.view['b'][0])
        self.assertEqual(speed(125000, True), '1.00 Mbps')
        self.assertEqual(speed(None), '—')

    def test_day_totals_survive_restart_without_counting_gap(self):
        day = date.today()
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'today.json'
            m = TrafficMeter(path)
            m.sample({'a': (1, 2)}, 1, day)
            m.sample({'a': (9, 8)}, 2, day)
            m.save()
            new = TrafficMeter(path)
            new.sample({'a': (100, 80)}, 10, day)
            new.sample({'a': (110, 90)}, 11, day)
            for k in (None, 'a'):
                self.assertEqual(new.view[k][1:3], ((10, 10), (18, 16)))
            new.sample({'a': (120, 92)}, 12, day + timedelta(days=1))
            new.save()
            restored = TrafficMeter(path)
            self.assertEqual(restored.daily[None], (18, 16))
            self.assertEqual(restored.days[day + timedelta(days=1)][None], (10, 2))
            path.write_text('{', encoding='utf8')
            self.assertEqual(TrafficMeter(path).daily, {})

    def test_checks_deadline_ignores_late_reply(self):
        c = Checks()
        c.pending.add('example.org')
        c.drain()
        self.assertFalse(c.pending)
        c.inbox.put((0, 'example.org', Result('旧结果', 1)))
        c.drain()
        self.assertEqual(c.results['example.org'].status, '超时')

    def test_checks_cancel_ignores_stale_results(self):
        checks = Checks()
        with patch('codex_monitor.network.connectivity.check_site', return_value=Result('测试', 1)):
            checks.start(['a.com', 'b.com', 'a.com'])
            until = time.monotonic() + 1
            while checks.pending and time.monotonic() < until:
                time.sleep(0.01)
                checks.drain()
            self.assertEqual(len(checks.results), 2)
            old = checks.batch
            checks.cancel()
            checks.inbox.put((old, 'a.com', Result('旧结果', 99)))
            checks.drain()
            self.assertEqual(checks.results['a.com'].ms, 1)
