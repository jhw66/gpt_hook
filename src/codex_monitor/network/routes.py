"""Read-only matching of Windows sockets to local Clash Verge / Mihomo routes."""

import ctypes as ct
import http.client
import io
import json
import os
from collections import defaultdict
from dataclasses import dataclass
from ipaddress import ip_address
from urllib.parse import urlsplit
from urllib.request import getproxies

import psutil

from codex_monitor.network.adapters import local_snapshot
from codex_monitor.network.connections import local_connections


class PipeResponse:
    def __init__(self, stream):
        self.stream = stream

    def makefile(self, *args):
        return io.BufferedReader(self.stream)


def _read_routes():
    """Use only Verge's local pipe. No web controller credentials or config changes."""
    import msvcrt

    base = '\\\\.\\pipe\\'
    names = [n for n in os.listdir(base) if n.startswith('verge-mihomo-')]
    if len(names) != 1:
        raise OSError('No unique local controller')
    with open(base + names[0], 'r+b', buffering=0) as pipe:
        pid = ct.c_uint32()
        handle = ct.c_void_p(msvcrt.get_osfhandle(pipe.fileno()))
        if not ct.WinDLL('kernel32').GetNamedPipeServerProcessId(handle, ct.byref(pid)):
            raise OSError('Cannot identify pipe server')
        if psutil.Process(pid.value).name().lower() not in (
            'verge-mihomo.exe',
            'mihomo.exe',
            'verge-mihomo-alpha.exe',
        ):
            raise OSError('Unexpected pipe server')
        pipe.write(b'GET /connections HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n')
        with http.client.HTTPResponse(PipeResponse(pipe)) as response:
            response.begin()
            if response.status != 200:
                raise OSError('Controller unavailable')
            data = json.loads(response.read(8 * 1024 * 1024))
    return data.get('connections') or []


def address(value):
    try:
        parsed = ip_address(value.strip('[]').split('%')[0])
        return str(getattr(parsed, 'ipv4_mapped', None) or parsed)
    except ValueError:
        return ''


def configured_proxies():
    result = set()
    for kind, raw in getproxies().items():
        if kind not in ('http', 'https', 'all', 'socks'):
            continue
        try:
            parsed = urlsplit(raw if '://' in raw else '//' + raw)
            host = parsed.hostname or ''
            ips = ('127.0.0.1', '::1') if host == 'localhost' else (address(host),)
            result.update((ip, str(parsed.port)) for ip in ips if ip and parsed.port)
        except ValueError:
            continue
    return result


@dataclass(frozen=True)
class Route:
    app: str
    pid: int
    state: str
    evidence: str
    target: str


def chain_state(chain):
    if not chain or chain[0] in ('REJECT', 'REJECT-DROP', 'PASS', 'COMPATIBLE'):
        return '未判定'
    return '直连' if chain[0] == 'DIRECT' else '代理'


def match_routes(rows, connections, proxies, sources):
    # One socket can represent many destinations (especially UDP). Never
    # attribute an ambiguous tuple to whichever PID happened to be read first.
    flows = defaultdict(list)
    for item in connections:
        meta = item.get('metadata') or {}
        src = address(meta.get('sourceIP') or '')
        if src:
            flows[(meta.get('network'), src, str(meta.get('sourcePort')))].append(item)
    owners = defaultdict(set)
    for row in rows:
        owners[row.group, row.local].add(row.pid)
    result = []
    for row in rows:
        if row.group not in ('已连接', 'UDP'):
            continue
        proto = 'udp' if row.group == 'UDP' else 'tcp'
        host, port = row.local.rsplit(':', 1)
        source = address(host)
        dest, dport = row.remote.rsplit(':', 1) if row.remote else ('', '')
        remote = address(dest)
        matches = []
        for item in flows[proto, source, port]:
            m = item['metadata']
            tunnel = m.get('type', '').lower() == 'tun'
            if proto == 'tcp':
                if tunnel:
                    if str(m.get('destinationPort')) != dport:
                        continue
                elif str(m.get('inboundPort')) != dport or not ip_address(remote).is_loopback:
                    continue
            matches.append(item)
        if len(owners[row.group, row.local]) != 1 or (proto == 'tcp' and len(matches) > 1):
            matches = []
        for item in matches:
            meta = item['metadata']
            chain = item.get('chains') or []
            path = ' → '.join(reversed(chain)) or '无转发链'
            target = meta.get('host') or meta.get('destinationIP') or remote
            result.append(
                Route(
                    row.app,
                    row.pid,
                    chain_state(chain),
                    f"{meta.get('type', '')} · {path}",
                    f"{proto.upper()}  {target} 端口 {meta.get('destinationPort', '')}",
                )
            )
        if matches or proto == 'udp':
            continue
        if (remote, dport) in proxies:
            state, reason = '代理入口', '已连接系统代理，最终出口未知'
        elif not remote or not ip_address(remote).is_global:
            # Exclude local IPC, but keep unmatched private and virtual destinations separate.
            if remote and ip_address(remote).is_loopback:
                continue
            state, reason = '未判定', '内网或虚拟地址'
        elif source in sources:
            state, reason = '疑似直连', '源为本地网卡，未匹配到转发链'
        else:
            state, reason = '未判定', '未获取到转发链'
        result.append(Route(row.app, row.pid, state, reason, row.remote))
    return result


def route_snapshot():
    rows = local_connections()
    try:
        active = _read_routes()
    except (OSError, psutil.Error, http.client.HTTPException, ValueError):
        active = None
    sources = {
        address(ip.split('/')[0])
        for a in local_snapshot()[2]
        if a.up and a.mac and a.gateways
        for ip in a.ipv4 + a.ipv6
    }
    routes = match_routes(rows, active or [], configured_proxies(), sources)
    apps = defaultdict(list)
    for route in routes:
        apps[route.app].append(route)
    return active is not None, dict(apps)


def verdict(routes):
    states = {r.state for r in routes}
    if {'代理', '直连'} <= states:
        return '混合'
    for state in ('代理', '直连', '代理入口', '疑似直连'):
        if state in states:
            return state if len(states) == 1 else state + '*'
    return '未判定'
