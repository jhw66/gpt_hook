"""Fetch only content authorized by a signed feed. Never trust ZIP member paths."""

import http.client
import shutil
import time
from urllib.request import Request, urlopen
from zipfile import BadZipFile, ZipFile

from .manifest import CORE, GROUPS, HOST, RECEIPT, SCHEMA, check_files, digest, group, verified, version

RELEASES = 'https://github.com/jhw66/gpt_hook/releases'


class Interrupted(Exception):
    pass


class Transfer:
    def __init__(self, root, report, releases=RELEASES):
        self.root = root
        self.cache = root / 'cache/updates'
        self.stage = self.cache / 'stage'
        self.report = report
        self.releases = releases
        self.control = ''
        self.total = self.done = 0
        self.local = None

    def check(self, current, local=None):
        self.cache.mkdir(parents=True, exist_ok=True)
        self.local = local
        path = self.cache / 'update.json' if local is None else local / 'update.json'
        if local is None:
            self.fetch_manifest()
        feed = verified(self.root, path)
        installed = verified(self.root, self.root / RECEIPT)
        if installed['test'] != feed['test'] or installed['version'] != current:
            raise ValueError('版本或签名通道不匹配')
        if version(feed['version']) <= version(current):
            return None
        files = feed['files']
        check_files(files)
        self.feed = feed
        self.changed = {
            group(name)
            for name, entry in files.items()
            if not (self.root / name).is_file() or digest(self.root / name) != entry['sha256']
        }
        self.changed.add(group(CORE))
        self.full = local is not None and any(not (local / (g + '.zip')).is_file() for g in self.changed)
        self.total = (
            feed['full']['size'] if self.full else sum(feed['groups'][g]['size'] for g in self.changed)
        )
        self.done = 0
        return feed

    def fetch_manifest(self):
        for suffix in ('', '.sig'):
            with urlopen(f'{self.releases}/latest/download/update.json{suffix}', timeout=20) as reply:
                data = reply.read(4000001)
                if len(data) > 4000000:
                    raise ValueError('清单过大')
                (self.cache / ('update.json' + suffix)).write_bytes(data)

    def tick(self):
        if self.control:
            raise Interrupted(self.control)
        self.report(self.done, self.total, self.full)

    def fetch(self, asset):
        name = asset['name']
        if name not in {g + '.zip' for g in GROUPS} | {
            f"CodexUsageMonitor-v{self.feed['version']}-windows-x64-portable.zip"
        }:
            raise ValueError('未知下载文件')
        if self.local is not None:
            source = self.local / name
            if source.stat().st_size != asset['size'] or digest(source) != asset['sha256']:
                raise ValueError('本地更新包校验失败，请检查文件是否来自同一次构建')
            self.done += asset['size']
            return source
        path = self.cache / (name + '.part')
        tag = self.cache / (name + '.hash')
        if not tag.exists() or tag.read_text() != asset['sha256']:
            path.unlink(missing_ok=True)
            tag.write_text(asset['sha256'])
        offset = path.stat().st_size if path.exists() else 0
        if offset < asset['size']:
            url = f"{self.releases}/download/v{self.feed['version']}/{name}"
            req = Request(url, headers={'Range': f'bytes={offset}-'} if offset else {})
            with urlopen(req, timeout=20) as reply:
                if reply.status == 200:
                    offset = 0
                elif reply.status != 206 or not reply.headers.get('Content-Range', '').startswith(
                    f'bytes {offset}-'
                ):
                    raise OSError('下载位置无效')
                self.done += offset
                with path.open('ab' if offset else 'wb') as out:
                    while block := reply.read(128 * 1024):
                        if out.tell() + len(block) > asset['size']:
                            raise OSError('下载大小异常')
                        out.write(block)
                        self.done += len(block)
                        self.tick()
        else:
            self.done += offset
        if path.stat().st_size != asset['size'] or digest(path) != asset['sha256']:
            if path.stat().st_size >= asset['size']:
                path.unlink()
            raise OSError('下载文件不完整')
        return path

    def extract(self, asset, component):
        expected = {k for k in self.feed['files'] if not component or group(k) == component}
        with ZipFile(self.fetch(asset)) as z:
            names = {'刻度/' + k for k in expected}
            if not component:
                names.add('刻度/' + HOST)
            if len(names) != len(z.infolist()) or set(z.namelist()) != names:
                raise ValueError('压缩包与清单不匹配')
            for name in expected:
                self.tick()
                path = self.stage / name
                path.parent.mkdir(exist_ok=True, parents=True)
                entry = z.getinfo('刻度/' + name)
                if entry.file_size != self.feed['files'][name]['size']:
                    raise ValueError('组件大小无效')
                with z.open(entry) as src, path.open('wb') as dst:
                    shutil.copyfileobj(src, dst)

    def clear(self):
        if self.stage.exists():
            shutil.rmtree(self.stage)

    def cancel(self):
        self.clear()
        for path in self.cache.glob('*.part'):
            path.unlink()

    def download(self):
        try:
            self._download()
        except Interrupted as exc:
            if str(exc) == 'cancel':
                self.cancel()
            raise

    def _download(self):
        self.clear()
        files = self.feed['files']
        needed = sum(i['size'] for i in files.values()) + self.feed['full']['size']
        if shutil.disk_usage(self.cache).free < needed:
            raise OSError('磁盘空间不足')
        self.done = 0
        if not self.full:
            for component in sorted(self.changed):
                before = self.done
                for attempt in range(4):
                    self.tick()
                    self.done = before
                    try:
                        self.extract(self.feed['groups'][component], component)
                        break
                    except (OSError, http.client.HTTPException, BadZipFile):
                        if attempt == 3 or self.local is not None:
                            self.full = True
                        else:
                            time.sleep(2**attempt)
                if self.full:
                    break
        if self.full:
            self.clear()
            self.total = self.feed['full']['size']
            self.done = 0
            self.tick()
            self.extract(self.feed['full'], None)
        for name, item in files.items():
            self.tick()
            dest = self.stage / name
            if not self.full and group(name) not in self.changed:
                dest.parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(self.root / name, dest)
            if digest(dest) != item['sha256']:
                raise ValueError('组件校验失败')
        self.tick()
        receipt = verified(self.root, self.stage / RECEIPT)
        if receipt['schema'] != SCHEMA:
            raise ValueError('新版数据格式不兼容，已阻止安装')
        if receipt['files'] != {k: v for k, v in files.items() if k not in (RECEIPT, RECEIPT + '.sig')}:
            raise ValueError('签名清单与安装文件不一致')
        if receipt['version'] != self.feed['version'] or receipt['test'] != self.feed['test']:
            raise ValueError('安装清单版本不匹配')
