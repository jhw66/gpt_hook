"""User-initiated HTTPS availability checks."""

import http.client
import ipaddress
import queue
import re
import socket
import ssl
import threading
import time
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, getproxies, proxy_bypass

from codex_monitor.http_policy import NoRedirect

SITES = {
    'chatgpt.com': 'ChatGPT',
    'api.openai.com': 'OpenAI API',
    'www.google.com': 'Google',
    'github.com': 'GitHub',
    'www.youtube.com': 'YouTube',
    'www.cloudflare.com': 'Cloudflare',
    'discord.com': 'Discord',
    'www.wikipedia.org': 'Wikipedia',
}


def domain(value):
    raw = value.strip()
    if not raw or any(c.isspace() or ord(c) < 32 for c in raw):
        raise ValueError()
    url = urlsplit(raw if '://' in raw else 'https://' + raw)
    if (
        url.scheme != 'https'
        or not url.hostname
        or url.username is not None
        or ':' in url.netloc
        or url.path not in ('', '/')
        or url.query
        or url.fragment
    ):
        raise ValueError()
    try:
        host = url.hostname.rstrip('.').encode('idna').decode('ascii').lower()
    except UnicodeError:
        raise ValueError() from None
    labels = host.split('.')
    if (
        len(host) > 253
        or len(labels) < 2
        or not re.fullmatch('[a-z][a-z0-9-]+', labels[-1])
        or labels[-1] in ('local', 'localhost', 'internal', 'lan', 'home')
        or not all(re.fullmatch('[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', part) for part in labels)
    ):
        raise ValueError()
    return host


def direct_head(host, addresses, timeout):
    # Pin only the TCP destination. TLS still verifies the requested hostname.
    end = time.monotonic() + timeout
    last_error = None
    for address in addresses:
        remaining = end - time.monotonic()
        if remaining <= 0:
            raise TimeoutError()
        conn = http.client.HTTPSConnection(host, timeout=remaining)
        conn._create_connection = lambda dest, *args, **kw: socket.create_connection(
            (address, dest[1]), *args, **kw
        )
        try:
            conn.request('HEAD', '/', headers={'User-Agent': 'UsageMonitor/1.0'})
            with conn.getresponse() as response:
                return response.status
        except ssl.SSLError:
            raise
        except OSError as exc:
            last_error = exc
        finally:
            conn.close()
    raise last_error or TimeoutError()


@dataclass(frozen=True)
class Result:
    status: str
    ms: int
    code: int | None = None
    at: float = 0


def check_site(host, timeout=6):
    start = time.perf_counter()
    code = None
    try:
        host = domain(host)
        if host not in SITES:
            addrs = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
            addresses = [ipaddress.ip_address(row[4][0]) for row in addrs]
            public = [str(addr) for addr in addresses if addr.is_global and not addr.is_multicast]
            if not public:
                return Result('非公网地址', 0, None, time.time())
            if not getproxies().get('https') or proxy_bypass(host):
                code = direct_head(host, public, timeout)
        if code is None:
            req = Request('https://' + host + '/', method='HEAD', headers={'User-Agent': 'UsageMonitor/1.0'})
            try:
                response = build_opener(NoRedirect).open(req, timeout=timeout)
            except HTTPError as error:
                response = error
            with response:
                code = response.code
        if 200 <= code < 300:
            status = '可访问'
        elif 300 <= code < 400:
            status = '重定向'
        elif code == 401:
            status = '需登录'
        elif code in (403, 451):
            status = '访问受限'
        elif code == 405:
            status = '不支持 HEAD'
        elif code == 407:
            status = '代理需登录'
        elif code == 421:
            status = '请求路由不匹配'
        elif code == 429:
            status = '请求限流'
        elif code >= 500:
            status = '服务异常'
        else:
            status = '已响应'
    except (OSError, URLError, http.client.HTTPException, ValueError) as error:
        reason = getattr(error, 'reason', error)
        if isinstance(reason, ssl.SSLError):
            status = 'TLS 失败'
        elif isinstance(reason, socket.gaierror):
            status = '解析失败'
        elif isinstance(reason, TimeoutError):
            status = '超时'
        elif isinstance(reason, ValueError):
            status = '域名无效'
        else:
            status = '连接失败'
    return Result(status, round((time.perf_counter() - start) * 1000), code, time.time())


class Checks:
    def __init__(self):
        self.pending = set()
        self.results = {}
        self.inbox = queue.SimpleQueue()
        self.batch = 0
        self.deadline = 0

    def start(self, hosts):
        if self.pending:
            return
        self.batch += 1
        generation = self.batch
        work = queue.Queue()
        for host in dict.fromkeys(hosts):
            self.pending.add(host)
            self.results.pop(host, None)
            work.put(host)
        self.deadline = time.monotonic() + 10 * ((work.qsize() + 3) // 4)

        def worker():
            while generation == self.batch:
                try:
                    host = work.get_nowait()
                except queue.Empty:
                    return
                self.inbox.put((generation, host, check_site(host)))

        for _ in range(min(4, work.qsize())):
            threading.Thread(target=worker, daemon=True, name='https-check').start()

    def cancel(self):
        self.batch += 1
        self.pending.clear()

    def drain(self):
        while not self.inbox.empty():
            batch, host, result = self.inbox.get()
            if batch == self.batch:
                self.results[host] = result
                self.pending.discard(host)
        if self.pending and time.monotonic() >= self.deadline:
            for host in self.pending:
                self.results[host] = Result('超时', 0, None, time.time())
            self.cancel()
