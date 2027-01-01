"""End-to-end update fixture with a loopback release server and disposable Windows binaries."""

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from codex_monitor.updates.download import Interrupted, Transfer
from codex_monitor.updates.manifest import CORE, HOST, group, version

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'packaging'))
import release  # noqa: E402
import update_assets as assets  # noqa: E402

sys.path.pop(0)


class Policy(unittest.TestCase):
    def test_schema_guard(self):
        import sqlite3

        from codex_monitor.updates.health import data_check

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'data').mkdir()
            db = sqlite3.connect(root / 'data/account.sqlite3')
            db.executescript(
                'CREATE TABLE snapshots(owner,name,at,body); CREATE TABLE history(owner,at,body);'
            )
            data_check(root)
            db.execute('ALTER TABLE history ADD COLUMN newer TEXT')
            db.close()
            with self.assertRaises(ValueError):
                data_check(root)

    def test_custom_source_guard_includes_only_managed_databases(self):
        import sqlite3

        from codex_monitor.updates.health import data_check

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "data"
            data.mkdir()
            (data / "monitor-personal.sqlite3").write_bytes(b"unrelated")
            data_check(root)
            db = sqlite3.connect(data / "monitor-0123456789abcdef0123.sqlite3")
            db.execute("CREATE TABLE threads(id)")
            db.close()
            with self.assertRaisesRegex(ValueError, '格式不兼容'):
                data_check(root)

    def test_key_locations_and_channels(self):
        root = assets.HERE.parent
        path = root / 'signing-local/fixture.production.key'
        with patch.object(assets.subprocess, 'run') as git:
            self.assertEqual(assets.signing_key(path, True, generate=True), path)
            self.assertIn('check-ignore', git.call_args.args[0])
            git.side_effect = subprocess.CalledProcessError(1, 'git')
            with self.assertRaises(subprocess.CalledProcessError):
                assets.signing_key(path, True, generate=True)
        with self.assertRaises(ValueError):
            assets.signing_key(path, False, generate=True)
        with self.assertRaises(ValueError):
            assets.signing_key(root / 'dist/fixture.production.key', True, generate=True)
        with tempfile.TemporaryDirectory() as tmp:
            key = Path(tmp) / 'demo.key'
            key.touch()
            # The Windows build redirects TEMP into the checkout. Model an
            # external key relative to an isolated repository in either layout.
            with patch.object(assets, 'HERE', Path(tmp) / 'repo/packaging'):
                with self.assertRaises(FileExistsError):
                    assets.signing_key(key, False, generate=True)

    def test_boundaries(self):
        for name in ('../data/test', 'app/../main', 'config/a', 'docs/CON', 'docs/abc:ads', 'docs/x\\a'):
            with self.assertRaises(ValueError):
                group(name)
        self.assertGreater(version('1.10.0'), version('1.2.0'))


@unittest.skipUnless(sys.platform == 'win32', 'Windows bootstrap')
class UpdateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        base = Path(tmp.name)
        key = base / 'sample.key'
        subprocess.run([assets.compile_tool(base), 'generate', key], check=True)
        cls.dirs = []
        for i in range(3):
            source = base / f'{i}.zip'
            code = base / 'fake.cs'
            code.write_text(
                'using System.IO;class Fake{static void Main(){'
                + (
                    'if(System.Environment.GetCommandLineArgs().Length>1) File.WriteAllText("cache/updates/active/ready","ok");'
                    if i != 2
                    else ''
                )
                + '}}'
            )
            exe = base / 'fake.exe'
            subprocess.run([assets.CSC, '/nologo', '/target:winexe', '/out:' + str(exe), code], check=True)
            with ZipFile(source, 'w') as z:
                z.write(exe, '刻度/' + HOST)
                for name in (
                    '刻度.exe',
                    'app/_internal/python312.dll',
                    'app/collector/CodexNetworkCollector.exe',
                    'app/collector/runtime.dll',
                    'docs/a',
                    'work-browser/a',
                    'licenses/a',
                    'README.md',
                ):
                    z.writestr('刻度/' + name, b'dummy')
                z.writestr('刻度/app/_internal/large.dll', b'a' * 500000)
            work = base / str(i)
            work.mkdir()
            output = work / 'assets'
            cls.dirs.append(assets.pack(source, output, f'1.0.{i}', 'test', key, work, True))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with ZipFile(self.dirs[0]) as z:
            z.extractall(tmp.name)
        self.root = Path(tmp.name) / '刻度'
        self.cache = self.root / 'cache/updates'
        self.requests = []
        self.invalid_signature = False
        self.broken = False
        self.source = self.dirs[1].parent

        class Handler(BaseHTTPRequestHandler):
            def log_message(*args):
                pass

            def do_GET(h):
                name = h.path.split('/')[-1]
                if self.broken and name == 'core.zip':
                    self.requests.append((name, 0))
                    h.send_error(503)
                    return
                data = (self.source / name).read_bytes()
                if name == 'update.json.sig' and self.invalid_signature:
                    data = b'invalid'
                offset = int(h.headers.get('Range', 'bytes=0-')[6:-1])
                self.requests.append((name, len(data) - offset))
                h.send_response(206 if offset else 200)
                if offset:
                    h.send_header('Content-Range', f'bytes {offset}-{len(data) - 1}/{len(data)}')
                h.end_headers()
                h.wfile.write(data[offset:])

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.transfer = Transfer(self.root, lambda *a: None, 'http://127.0.0.1:' + str(server.server_port))

    def host(self, *args, ok=True):
        result = subprocess.run([self.root / HOST, *args], env=dict(os.environ, KEDU_TEST='1'), timeout=30)
        self.assertEqual(result.returncode, 0 if ok else 1)

    def test_self_extractor_to_incremental(self):
        from codex_monitor.brand import emblem

        directory = self.root.parent
        stage = directory / 'stage'
        stage.mkdir()
        icon = directory / 'pyinstaller/CodexUsageMonitor/scale.ico'
        icon.parent.mkdir(parents=True)
        emblem(64).save(icon)
        archive = directory / 'sample.zip'
        shutil.copyfile(self.dirs[0], archive)
        exe = release.self_extractor(stage, archive, '1.0.0')
        self.root = directory / '独立解压'
        subprocess.run([exe, '--extract', self.root], check=True, timeout=30)
        self.cache = self.root / 'cache/updates'
        self.transfer = Transfer(self.root, lambda *a: None, self.transfer.releases)
        self.test_incremental_and_rollback()

    def test_incremental_and_rollback(self):
        t = self.transfer
        t.check('1.0.0')
        self.assertEqual(t.changed, {'core'})
        t.download()
        self.assertEqual(self.requests[-1], ('core.zip', (self.source / 'core.zip').stat().st_size))
        self.assertEqual(len(self.requests), 3)
        self.host('--install', '2147483647', 'exit')
        self.assertTrue((self.cache / 'active/replaced').exists())
        self.host()
        settings = self.root / 'config/settings.json'
        settings.parent.mkdir(exist_ok=True)
        settings.write_text('{"new":42}')
        self.host('--rollback', '2147483647', 'now')
        self.assertEqual(settings.read_text(), '{"new":42}')
        self.assertIn('1.0.0', (self.cache / 'result.txt').read_text(encoding='utf8'))

    def test_local_incremental_rollback_then_online(self):
        t = self.transfer
        self.assertIsNone(t.check('1.0.0', self.dirs[0].parent))
        self.assertEqual(t.check('1.0.0', self.source)['version'], '1.0.1')
        t.download()
        self.assertFalse(t.full)
        self.assertEqual(t.done, t.total)
        self.assertEqual(self.requests, [])
        self.host('--install', '2147483647', 'exit')
        self.host()
        self.assertIn('1.0.1', (self.cache / 'result.txt').read_text(encoding='utf8'))
        self.host('--rollback', '2147483647', 'now')
        self.assertEqual(t.check('1.0.0')['version'], '1.0.1')
        self.assertIsNone(t.local)
        self.assertEqual(len(self.requests), 2)

    def test_local_full_and_reject_tampering_without_network(self):
        local = self.root.parent / 'local'
        local.mkdir()
        for name in ('update.json', 'update.json.sig', self.dirs[1].name):
            shutil.copyfile(self.source / name, local / name)
        t = self.transfer
        t.check('1.0.0', local)
        self.assertTrue(t.full)
        t.download()
        self.assertEqual(t.done, t.total)
        (local / self.dirs[1].name).write_bytes(b'bad')
        with self.assertRaisesRegex(ValueError, '校验失败'):
            t.download()
        (local / 'update.json.sig').write_bytes(b'bad')
        with self.assertRaisesRegex(ValueError, '签名'):
            t.check('1.0.0', local)
        self.assertEqual(self.requests, [])

    def test_pause_resume_and_cancel(self):
        t = self.transfer
        t.check('1.0.0')
        t.control = 'pause'
        with self.assertRaises(Interrupted):
            t.download()
        partial = (self.source / 'core.zip').read_bytes()[:100]
        (self.cache / 'core.zip.part').write_bytes(partial)
        (self.cache / 'core.zip.hash').write_text(t.feed['groups']['core']['sha256'])
        t.control = ''
        t.download()
        self.assertEqual(self.requests[-1][1], (self.source / 'core.zip').stat().st_size - 100)
        t.cancel()
        self.assertFalse(t.stage.exists())

    def test_fallback(self):
        self.broken = True
        self.transfer.check('1.0.0')
        with patch('codex_monitor.updates.download.time.sleep'):
            self.transfer.download()
        self.assertEqual(self.requests.count(('core.zip', 0)), 4)
        self.assertEqual(self.requests[-1][0], self.dirs[1].name)

    def test_bad_signature_never_falls_back(self):
        self.invalid_signature = True
        with self.assertRaisesRegex(ValueError, '签名'):
            self.transfer.check('1.0.0')
        self.assertEqual([n for n, _ in self.requests], ['update.json', 'update.json.sig'])

    def test_interrupted_trial_restores_snapshot(self):
        db = self.root / 'data/monitor.sqlite3'
        db.parent.mkdir()
        db.write_bytes(b'original')
        self.transfer.check('1.0.0')
        self.transfer.download()
        self.host('--install', '2147483647', 'exit')
        active = self.cache / 'active'
        (active / 'snapshot/data').mkdir(parents=True)
        shutil.copyfile(db, active / 'snapshot/data/monitor.sqlite3')
        (active / 'trial').touch()
        db.write_bytes(b'uncommitted')
        self.host()
        self.assertEqual(db.read_bytes(), b'original')
        self.assertIn('1.0.0', (self.root / 'app/installed.json').read_text())

    def test_interrupted_trial_recovers_custom_database_and_source_preference(self):
        self.transfer.check('1.0.0')
        self.transfer.download()
        self.host('--install', '2147483647', 'exit')
        active = self.cache / 'active'
        relative = 'data/monitor-0123456789abcdef0123.sqlite3'
        for name in (relative, relative + '-wal', 'config/sources.json'):
            backup = active / 'snapshot' / name
            backup.parent.mkdir(exist_ok=True, parents=True)
            backup.write_bytes(b'prior')
            if name != relative:
                (self.root / name).parent.mkdir(exist_ok=True)
                (self.root / name).write_bytes(b'trial')
        (active / 'trial').touch()
        self.host()
        for name in (relative, relative + '-wal', 'config/sources.json'):
            self.assertEqual((self.root / name).read_bytes(), b'prior')

    def test_tamper(self):
        self.transfer.check('1.0.0')
        self.transfer.download()
        (self.transfer.stage / CORE).write_bytes(b'invalid')
        self.host('--install', '2147483647', 'exit', ok=False)
        self.assertTrue((self.root / CORE).stat().st_size > 100)
        (self.root / 'app/installed.json.sig').write_bytes(b'bad')
        with self.assertRaises(ValueError):
            self.transfer.check('1.0.0')

    def test_failed_launch(self):
        self.source = self.dirs[2].parent
        self.transfer.check('1.0.0')
        self.transfer.download()
        self.host('--install', '2147483647', 'now', ok=False)
        self.assertIn('1.0.0', (self.root / 'app/installed.json').read_text())

    def test_interrupted_replacement(self):
        old = self.cache / 'active/old'
        shutil.copytree(self.root / 'app', old / 'app')
        for name in ('docs', 'work-browser', 'licenses'):
            shutil.copytree(self.root / name, old / name)
        for name in ('README.md', '刻度.exe'):
            shutil.copyfile(self.root / name, old / name)
        (old.parent / 'pending').touch()
        (self.root / CORE).unlink()
        self.host()
        self.assertTrue((self.root / CORE).is_file())
