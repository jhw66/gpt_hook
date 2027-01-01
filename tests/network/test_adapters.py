import socket
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from codex_monitor.network import adapters


class AddressTests(unittest.TestCase):
    def test_check_version_and_reject_nonpublic_or_html(self):
        with patch.object(adapters, 'build_opener') as build:
            response = build.return_value.open.return_value.__enter__.return_value
            response.status = 200
            for data in (b'192.168.0.7', b'::1', b'ff02::1', b'2001:4860::1', b'<html>'):
                response.read.return_value = data
                with self.assertRaises(ValueError):
                    adapters.public_address(4)
            response.read.return_value = b' 8.8.8.8\n'
            self.assertEqual(adapters.public_address(4), '8.8.8.8')
            response.read.return_value = b'2001:4860:4860::8888'
            self.assertEqual(adapters.public_address(6), '2001:4860:4860::8888')
            build.return_value.open.assert_called_with('https://api6.ipify.org/', timeout=6)

    def test_partial_snapshot_without_windows_metadata(self):
        items = [
            SimpleNamespace(address='192.168.1.8', netmask='255.255.255.0', family=socket.AF_INET),
            SimpleNamespace(address='aa-bb-cc-dd-ee-ff', family=adapters.psutil.AF_LINK),
        ]
        with (
            patch.object(adapters, '_windows_config', side_effect=OSError),
            patch.object(adapters.psutil, 'net_if_addrs', return_value={'test': items}),
        ):
            nic = adapters.local_snapshot()[2][0]
        self.assertEqual(nic.ipv4, ('192.168.1.8/255.255.255.0',))
        self.assertEqual(nic.mac, 'AA:BB:CC:DD:EE:FF')
        self.assertIsNone(nic.dhcp)

    def test_bound_lookup_rejects_wrong_interface(self):
        from codex_monitor.network.direct_exit import direct_address

        nic = SimpleNamespace(up=True, index=12, index6=13, ipv4=('192.168.0.10/24',))
        with (
            patch('codex_monitor.network.direct_exit.resolve', return_value=['8.8.8.8']),
            patch('codex_monitor.network.direct_exit.socket.socket') as create,
            patch('codex_monitor.network.direct_exit.ssl.create_default_context') as tls,
        ):
            sock = create.return_value.__enter__.return_value
            sock.getsockname.return_value = ('192.168.0.20', 7890)
            with self.assertRaises(OSError):
                direct_address(nic, 4)
            sock.setsockopt.assert_called_once_with(socket.IPPROTO_IP, 31, (12).to_bytes(4, 'big'))
            tls.return_value.wrap_socket.assert_not_called()
