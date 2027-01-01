"""Read-only adapter snapshots and explicit HTTPS exit-address checks."""

import ctypes as ct
import socket
from dataclasses import dataclass
from ipaddress import ip_address
from urllib.request import build_opener, getproxies

import psutil

from codex_monitor.http_policy import NoRedirect


class _Address(ct.Structure):
    pass


_Node = ct.POINTER(_Address)
_Address._fields_ = [
    ('alignment', ct.c_uint64),
    ('next', _Node),
    ('address', ct.c_void_p),
    ('length', ct.c_int),
]


class _Adapter(ct.Structure):
    pass


# Prefix of IP_ADAPTER_ADDRESSES_LH, through FirstGatewayAddress.
_U32, _Ptr = ct.c_uint32, ct.c_void_p
_Adapter._fields_ = [
    ('length', _U32),
    ('index', _U32),
    ('next', ct.POINTER(_Adapter)),
    ('id', _Ptr),
    ('unicast', _Ptr),
    ('anycast', _Ptr),
    ('multicast', _Ptr),
    ('dns', _Node),
    ('suffix', _Ptr),
    ('description', ct.c_wchar_p),
    ('name', ct.c_wchar_p),
    ('physical', ct.c_ubyte * 8),
    ('size', _U32),
    ('flags', _U32),
    ('mtu', _U32),
    ('kind', _U32),
    ('status', _U32),
    ('ipv6_index', _U32),
    ('zones', _U32 * 16),
    ('prefix', _Ptr),
    ('tx', ct.c_uint64),
    ('rx', ct.c_uint64),
    ('wins', _Ptr),
    ('gateways', _Node),
]


def _addresses(node):
    result = []
    while node:
        item = node.contents
        node = item.next
        if not item.address or item.length < 8:
            continue
        raw = ct.string_at(item.address, item.length)
        family = int.from_bytes(raw[:2], 'little')
        if family == socket.AF_INET:
            result.append(socket.inet_ntop(family, raw[4:8]))
        elif family == socket.AF_INET6 and len(raw) >= 28:
            scope = int.from_bytes(raw[24:28], 'little')
            result.append(socket.inet_ntop(family, raw[8:24]) + (f'%{scope}' if scope else ''))
    return tuple(dict.fromkeys(result))


def _windows_config():
    api = ct.WinDLL('iphlpapi')
    size = _U32(15360)
    for _ in range(3):
        buf = ct.create_string_buffer(size.value)
        # Include gateways, omit unicast/anycast/multicast lists supplied by psutil.
        status = api.GetAdaptersAddresses(socket.AF_UNSPEC, 0x87, None, buf, ct.byref(size))
        if status != 111:  # ERROR_BUFFER_OVERFLOW when the table has grown
            break
    if status:
        raise OSError(status, 'GetAdaptersAddresses')
    # A local route lookup only, no packet is transmitted.
    best = _U32()
    if api.GetBestInterface(0x01010101, ct.byref(best)):
        best.value = 0
    node = ct.cast(buf, ct.POINTER(_Adapter))
    result = {}
    while node:
        a = node.contents
        node = a.next
        if a.length < ct.sizeof(_Adapter) or not a.name:
            continue
        result[a.name] = dict(
            index=a.index,
            index6=a.ipv6_index,
            description=a.description or '',
            dns=_addresses(a.dns),
            gateways=_addresses(a.gateways),
            dhcp=bool(a.flags & 4),
            preferred=bool(best.value and a.index == best.value),
            mac=bytes(a.physical[: a.size]).hex(':').upper(),
        )
    return result


@dataclass(frozen=True)
class Adapter:
    name: str
    up: bool
    ipv4: tuple
    ipv6: tuple
    speed: int
    mtu: int
    errors: tuple
    drops: tuple
    mac: str = ''
    description: str = ''
    dns: tuple = ()
    gateways: tuple = ()
    dhcp: bool | None = None
    preferred: bool = False
    index: int = 0
    index6: int = 0


def local_snapshot():
    try:
        config = _windows_config()
    except (OSError, AttributeError):
        config = {}
    stats = psutil.net_if_stats()
    counters = psutil.net_io_counters(pernic=True, nowrap=False)
    adapters = []
    for name, items in psutil.net_if_addrs().items():
        info = config.get(name, {}).copy()
        v4, v6 = [], []
        for item in items:
            if item.family == socket.AF_INET:
                v4.append(item.address + ('/' + item.netmask if item.netmask else ''))
            elif item.family == socket.AF_INET6:
                v6.append(item.address)
            elif item.family == psutil.AF_LINK and not info.get('mac'):
                info['mac'] = item.address.replace('-', ':').upper()
        if info.get('mac') == '00:00:00:00:00:00':
            info['mac'] = ''
        stat, count = stats.get(name), counters.get(name)
        adapters.append(
            Adapter(
                name,
                bool(stat and stat.isup),
                tuple(v4),
                tuple(v6),
                stat.speed if stat else 0,
                stat.mtu if stat else 0,
                (count.errin, count.errout) if count else (),
                (count.dropin, count.dropout) if count else (),
                **info,
            )
        )
    adapters.sort(key=lambda a: (not a.up, not a.preferred, not a.gateways, not a.ipv4, a.name))
    return socket.gethostname(), bool(getproxies().get('https')), adapters


def public_address(version):
    """Return only a validated global address. Never copy an error page into the UI."""
    host = {4: 'api.ipify.org', 6: 'api6.ipify.org'}[version]
    with build_opener(NoRedirect).open('https://' + host + '/', timeout=6) as response:
        return validated_address(response, version)


def validated_address(response, version):
    raw = response.read(80).decode('ascii').strip()
    value = ip_address(raw)
    if (
        response.status != 200
        or value.version != version
        or '%' in raw
        or not value.is_global
        or value.is_multicast
    ):
        raise ValueError('Unexpected IP response')
    return str(value)
