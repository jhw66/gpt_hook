"""Shared network diagnostics for routes and gateways."""

import ctypes as ct
import os
import socket
import time
from dataclasses import dataclass
from ipaddress import IPv4Address

import psutil


def gateway_ping(address):
    """Four short echo requests to the selected adapter's IPv4 gateway."""
    target = IPv4Address(address)
    if target.is_multicast or target.is_unspecified or int(target) == 0xFFFFFFFF:
        raise ValueError('Invalid gateway')
    api = ct.WinDLL('iphlpapi')
    api.IcmpCreateFile.restype = ct.c_void_p
    handle = ct.c_void_p(api.IcmpCreateFile())
    if not handle.value or handle.value == ct.c_void_p(-1).value:
        raise OSError('ICMP unavailable')
    try:
        samples = []
        for index in range(4):
            if index:
                time.sleep(0.25)
            reply = ct.create_string_buffer(256)
            count = api.IcmpSendEcho(
                handle,
                ct.c_uint32(int.from_bytes(target.packed, 'little')),
                b'monitor',
                7,
                None,
                reply,
                len(reply),
                1000,
            )
            # IP_ECHO_REPLY begins with Address, Status, RoundTripTime (DWORDs).
            ok = count and reply.raw[:4] == target.packed and not any(reply.raw[4:8])
            samples.append(int.from_bytes(reply.raw[8:12], 'little') if ok else None)
        return tuple(samples)
    finally:
        api.IcmpCloseHandle(handle)


@dataclass(frozen=True)
class Connection:
    group: str
    app: str
    pid: int
    local: str
    remote: str

    @property
    def detail(self):
        return f'{self.group}  {self.app}  PID {self.pid}  {self.local}' + (
            ' → ' + self.remote if self.remote else ''
        )


def endpoint(addr):
    if not addr:
        return ''
    ip, port = addr
    return f'[{ip}]:{port}' if ':' in ip else f'{ip}:{port}'


def local_connections():
    # Filter out other interactive sessions before reading executable names.
    kernel = ct.WinDLL('kernel32')

    def session(pid):
        sid = ct.c_uint32()
        if kernel.ProcessIdToSessionId(pid, ct.byref(sid)):
            return sid.value

    current = session(os.getpid())
    names = {}
    result = []
    for conn in psutil.net_connections(kind='inet'):
        if conn.type == socket.SOCK_DGRAM:
            group = 'UDP'
        elif conn.status == psutil.CONN_LISTEN:
            group = '监听'
        elif conn.status == psutil.CONN_ESTABLISHED:
            group = '已连接'
        else:
            continue
        if not conn.laddr or not conn.pid:
            continue
        pid = conn.pid
        if pid not in names:
            owner = session(pid)
            names[pid] = None
            if owner == 0:
                names[pid] = '系统服务'
            elif current is not None and owner == current:
                try:
                    names[pid] = psutil.Process(pid).name()
                except psutil.Error:
                    names[pid] = '不可读进程'
        if names[pid]:
            result.append(Connection(group, names[pid], pid, endpoint(conn.laddr), endpoint(conn.raddr)))
    return sorted(result, key=lambda c: (c.app.casefold(), c.pid, c.local, c.remote))
