"""Windows portable layout, shell discovery and startup registration."""

import os
import sys
import tempfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from codex_monitor import paths
from codex_monitor.platform import shell, startup


class PortableWindowsTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "吴's 测试 #1"
        self.root.mkdir()

    def test_layout_is_idempotent_and_keeps_prior_settings(self):
        with (
            patch.object(paths, 'ROOT', self.root),
            patch.dict(os.environ),
            patch.object(sys, 'pycache_prefix'),
        ):
            paths.prepare()
            settings = self.root / 'config/settings.json'
            settings.write_text('{"name":"保留"}', encoding="utf8")
            self.assertEqual(paths.prepare(), self.root)
            self.assertTrue((self.root / 'data/work-sync').is_dir())
            self.assertEqual(os.environ['TEMP'], str(self.root / 'temp'))
            self.assertIn('保留', settings.read_text(encoding='utf8'))

    def test_frozen_temp_and_runtime_paths_use_the_portable_root(self):
        with (
            patch.object(paths, 'ROOT', self.root),
            patch.dict(os.environ, TMPDIR='unrelated'),
            patch.object(sys, 'pycache_prefix'),
            patch.object(sys, 'frozen', True, create=True),
            patch.object(tempfile, 'tempdir', 'unrelated'),
        ):
            paths.prepare()
            for key in (
                'TEMP',
                'TMP',
                'TMPDIR',
                'DOTNET_CLI_HOME',
                'DOTNET_BUNDLE_EXTRACT_BASE_DIR',
                'PYTHONPYCACHEPREFIX',
            ):
                self.assertTrue(Path(os.environ[key]).is_relative_to(self.root), key)
            self.assertEqual(Path(tempfile.gettempdir()), self.root / 'temp')

    def test_logon_opt_in_never_starts_the_monitor(self):
        import main

        with (
            patch.object(main, 'prepare', return_value=self.root),
            patch.object(sys, 'argv', ['monitor.exe', '--enable-logon']),
            patch.object(sys, 'frozen', True, create=True),
            patch.object(startup, 'set_startup') as register,
            patch.object(main, 'RotatingFileHandler') as handler,
        ):
            self.assertEqual(main.main(), 0)
            register.assert_called_once_with(True, self.root)
            register.side_effect = RuntimeError('Task already exists')
            self.assertEqual(main.main(), 1)
            handler.assert_not_called()

    def test_codex_home_is_absolute_and_empty_uses_default(self):
        with patch.dict(os.environ, CODEX_HOME=''):
            self.assertEqual(paths.codex_home(), Path.home() / '.codex')
            os.environ['CODEX_HOME'] = str(self.root)
            self.assertEqual(paths.codex_home(), self.root.resolve())

    def test_path_supports_quotes_spaces_and_unicode(self):
        exe = self.root / 'codex.exe'
        exe.touch()
        with (
            patch.dict(os.environ, PATH=f'.{os.pathsep}"{self.root}"'),
            patch.object(shell, 'powershell') as ps,
        ):
            self.assertEqual(shell.codex_exe(), str(exe))
            ps.assert_not_called()

    def test_store_discovery_before_desktop_starts(self):
        exe = self.root / 'app/resources/codex.exe'
        exe.parent.mkdir(parents=True)
        exe.touch()
        with (
            patch.dict(os.environ, PATH=''),
            patch.object(shell.psutil, 'process_iter', return_value=[]),
            patch.object(shell, 'powershell', return_value=str(self.root)),
        ):
            self.assertEqual(shell.codex_exe(), str(exe))
            exe.unlink()
            self.assertRaises(FileNotFoundError, shell.codex_exe)

    def test_shell_is_absolute_and_output_is_utf8(self):
        with patch.object(shell.subprocess, 'run', return_value=Mock(returncode=0, stdout="测试\n")) as run:
            self.assertEqual(shell.powershell("echo 测试"), "测试")
            self.assertTrue(Path(run.call_args.args[0][0]).is_absolute())
            self.assertEqual(run.call_args.kwargs['encoding'], 'utf-8')

    def test_registration_escapes_paths_and_keeps_triggers_separate(self):
        for source, kind in [('windows', 9), ('codex', 0)]:
            script = startup._startup_script(self.root, source, True)
            self.assertIn(str(self.root).replace("'", "''"), script)
            self.assertIn(f'$kind={kind}', script)
            self.assertIn("$action.Arguments='--startup'", script)
            self.assertIn('$d.Principal.RunLevel=0', script)
