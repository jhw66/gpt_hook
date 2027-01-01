import unittest

from codex_monitor.network.connections import Connection
from codex_monitor.network.routes import match_routes, verdict


class RouteTests(unittest.TestCase):
    def flow(self, port, chain, kind='Tun', proto='tcp'):
        source = '127.0.0.1' if kind == 'HTTPS' else '192.168.0.10'
        return dict(
            chains=chain,
            metadata=dict(
                type=kind,
                sourceIP=source,
                network=proto,
                sourcePort=str(port),
                destinationPort='443',
                inboundPort=7897,
                host='example.org',
            ),
        )

    def test_evidence_mixed_and_direction(self):
        rows = [
            Connection('已连接', 'browser', 9, '127.0.0.1:501', '127.0.0.1:7897'),
            Connection('已连接', 'browser', 9, '192.168.0.10:502', '28.0.0.2:443'),
            Connection('已连接', 'browser', 9, '127.0.0.1:7897', '127.0.0.1:501'),
        ]
        flows = [self.flow(501, ['DIRECT', 'Local'], 'HTTPS'), self.flow(502, ['Node', 'GLOBAL'])]
        routes = match_routes(rows, flows, {('127.0.0.1', '7897')}, set())
        self.assertEqual([r.state for r in routes], ['直连', '代理'])
        self.assertEqual(verdict(routes), '混合')
        self.assertIn('GLOBAL → Node', routes[1].evidence)

    def test_controller_missing_and_unrelated_port(self):
        rows = [
            Connection('已连接', 'A', 9, '127.0.0.1:501', '127.0.0.1:7897'),
            Connection('已连接', 'A', 9, '192.168.0.10:502', '8.8.8.8:853'),
            Connection('已连接', 'B', 8, '28.0.0.1:503', '28.0.0.2:443'),
        ]
        routes = match_routes(rows, [self.flow(502, ['DIRECT'])], {('127.0.0.1', '7897')}, {'192.168.0.10'})
        self.assertEqual([r.state for r in routes], ['代理入口', '疑似直连', '未判定'])

    def test_udp_and_ambiguous_pid(self):
        row = Connection('UDP', 'A', 9, '192.168.0.10:505', '')
        flows = [self.flow(505, ['DIRECT'], proto='udp')]
        self.assertEqual(verdict(match_routes([row], flows, set(), set())), '直连')
        self.assertEqual(
            match_routes([row, Connection('UDP', 'B', 8, row.local, '')], flows, set(), set()), []
        )

    def test_ambiguous_tcp_chain_is_not_proof(self):
        row = Connection('已连接', 'A', 9, '192.168.0.10:505', '28.0.0.1:443')
        flows = [self.flow(505, ['DIRECT']), self.flow(505, ['Node'])]
        self.assertEqual(verdict(match_routes([row], flows, set(), set())), '未判定')
