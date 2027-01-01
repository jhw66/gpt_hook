import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from codex_monitor.sources import Sources, directory_issue, inspect_sources
from codex_monitor.usage.account import Account, server
from codex_monitor.usage.engine import Engine


class SourceTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / 'config').mkdir()
        (self.root / 'data').mkdir()
        self.home = self.root / '个人 日志'
        (self.home / 'sessions').mkdir(parents=True)
        self.exe = self.root / 'codex.exe'
        self.exe.touch()
        self.sources = Sources(str(self.home), str(self.exe), True)

    def test_preferences_and_database_isolation(self):
        self.sources.save(self.root)
        with patch.dict(os.environ, CODEX_HOME=str(self.root)):
            self.assertEqual(Sources.load(self.root), self.sources)
            self.assertEqual(Sources().home, self.root)
            self.assertNotEqual(self.sources.database(self.root), Sources().database(self.root))
            self.assertEqual(self.sources.database(self.root), Engine(self.root).sources.database(self.root))
            self.assertEqual(Account(self.root).sources.home, self.home)
            self.assertEqual(self.sources.cli(), str(self.exe))

    def test_corrupt_preferences_cannot_enable_sync(self):
        for raw in ('{', 'null', '{"online":"false"}', '{"executable":"bad.exe","online":true}'):
            (self.root / 'config/sources.json').write_text(raw, encoding='utf8')
            self.assertEqual(Sources.load(self.root), Sources())

    def test_disabled_sync_never_starts_client_or_network(self):
        account = Account(self.root)
        with patch.object(account, 'sync') as sync:
            account.run()
            sync.assert_not_called()
        self.assertIn('已关闭', account.view[2]['limits'])

    def test_missing_client_with_existing_history(self):
        self.exe.unlink()
        self.assertIn('未找到', inspect_sources(self.sources)[0])
        self.assertIn('暂无', inspect_sources(self.sources)[2])
        (self.home / 'sessions/test.jsonl').touch()
        self.assertIn('已找到', inspect_sources(self.sources)[2])
        self.assertIn('登录文件', inspect_sources(self.sources)[3])

    def test_permission_and_missing_are_distinct(self):
        self.assertIn('未找到', directory_issue(self.root / 'missing'))
        with patch.object(Path, 'iterdir', side_effect=PermissionError):
            self.assertIn('无权', directory_issue(self.home))

    def test_missing_directory_is_not_reported_as_collecting(self):
        Sources(str(self.root / 'unplugged')).save(self.root)
        engine = Engine(self.root)
        with patch.object(engine.stop, 'wait', side_effect=lambda *_: engine.stop.set()):
            engine.run()
        self.assertIn('未找到', engine.health)
        self.assertFalse((self.root / 'unplugged').exists())

    def test_server_uses_exact_selected_cli_and_home(self):
        with patch('codex_monitor.usage.account.subprocess.Popen', side_effect=FileNotFoundError) as run:
            with self.assertRaises(FileNotFoundError), server(Mock(), self.sources):
                self.fail()
            self.assertEqual(run.call_args.args[0][0], str(self.exe))
            self.assertEqual(run.call_args.kwargs['env']['CODEX_HOME'], str(self.home))

    def test_login_probe_does_not_display_credentials(self):
        path = self.home / 'auth.json'
        path.write_text(json.dumps({'tokens': {'access_token': 'not-a-real-secret'}}), encoding='utf8')
        status = inspect_sources(self.sources)
        self.assertIn('待验证', status[3])
        self.assertNotIn('not-a-real-secret', str(status))
