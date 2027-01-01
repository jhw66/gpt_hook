"""Explicit interface-bound ipify lookup on Windows, independent of system proxy settings."""

import ctypes as ct
import http.client
import socket
import ssl
import time
from ipaddress import ip_address

from codex_monitor.network.adapters import validated_address

U16, U32, Ptr = ct.c_uint16, ct.c_uint32, ct.c_void_p


class Query(ct.Structure):
    _fields_ = [
        ('version', U32),
        ('name', ct.c_wchar_p),
        ('kind', U16),
        ('flags', ct.c_uint64),
        ('servers', Ptr),
        ('index', U32),
        ('callback', Ptr),
        ('context', Ptr),
    ]


class Answer(ct.Structure):
    _fields_ = [
        ('version', U32),
        ('status', U32),
        ('flags', ct.c_uint64),
        ('records', Ptr),
        ('reserved', Ptr),
    ]


class Record(ct.Structure):
    _fields_ = [
        ('next', Ptr),
        ('name', Ptr),
        ('kind', U16),
        ('size', U16),
        ('flags', U32),
        ('ttl', U32),
        ('reserved', U32),
    ]


def resolve(host, nic, version):
    api = ct.WinDLL('dnsapi')
    kind, size = (1, 4) if version == 4 else (28, 16)
    # DNS_QUERY_BYPASS_CACHE | DNS_QUERY_NO_HOSTS_FILE | DNS_QUERY_TREAT_AS_FQDN
    request = Query(1, host, kind, 0x1048, None, nic.index)
    answer = Answer(1)
    code = api.DnsQueryEx(ct.byref(request), ct.byref(answer), None)
    addresses = []
    try:
        if code:
            raise OSError(code, 'DNS')
        node = answer.records
        while node:
            row = Record.from_address(node)
            if row.kind == kind and row.size == size:
                ip = ip_address(ct.string_at(node + ct.sizeof(Record), size))
                if ip.is_global and not ip.is_multicast:
                    addresses.append(str(ip))
            node = row.next
    finally:
        if answer.records:
            api.DnsFree(Ptr(answer.records), 1)
    return addresses


def direct_address(nic, version):
    """Keep interface selection local to these sockets. Never fall back to a default route."""
    v4 = version == 4
    index = nic.index if v4 else nic.index6
    if not index or not nic.up or not nic.index:
        raise OSError('Adapter unavailable')
    host = 'api64.ipify.org' if v4 else 'api6.ipify.org'
    family = socket.AF_INET if v4 else socket.AF_INET6
    level = socket.IPPROTO_IP if v4 else socket.IPPROTO_IPV6
    # IP_UNICAST_IF takes the IPv4 index in network order, IPV6_UNICAST_IF in host order.
    option = index.to_bytes(4, 'big' if v4 else 'little')
    sources = {s.split('/')[0].split('%')[0] for s in (nic.ipv4 if v4 else nic.ipv6)}
    if not sources:
        raise OSError('No source address')
    destinations = resolve(host, nic, version)
    context = ssl.create_default_context()
    deadline = time.monotonic() + 8
    for ip in destinations:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            with socket.socket(family, socket.SOCK_STREAM) as sock:
                sock.settimeout(min(3, remaining))
                sock.setsockopt(level, 31, option)
                sock.connect((ip, 443))
                if sock.getsockname()[0].split('%')[0] not in sources:
                    continue
                conn = http.client.HTTPSConnection(host, context=context)
                try:
                    conn.sock = context.wrap_socket(sock, server_hostname=host)
                    conn.request('GET', '/', headers={'Connection': 'close'})
                    with conn.getresponse() as response:
                        return validated_address(response, version)
                finally:
                    conn.close()
        except (OSError, http.client.HTTPException):
            continue
    raise OSError('No validated exit on this adapter')
