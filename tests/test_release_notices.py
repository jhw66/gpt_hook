"""Require the project license, replacement tray library and GNU notices in portable builds."""

import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'packaging'))
import release  # noqa: E402

sys.path.pop(0)


class ReleaseNotices(unittest.TestCase):
    def test_license_and_library_requirements(self):
        entries = dict.fromkeys(release.REQUIRED, b'fixture')
        entries['licenses/LICENSE'] = (ROOT / 'LICENSE').read_bytes()
        for name in ('COPYING.LGPL', 'COPYING'):
            entries['licenses/pystray-0.19.5/' + name] = b'notice'

        with tempfile.TemporaryDirectory() as folder:
            archive = Path(folder) / 'portable.zip'

            def check(files):
                with ZipFile(archive, 'w') as bundle:
                    for path, data in files.items():
                        bundle.writestr(release.PREFIX + path, data)
                release.verify(archive)

            check(entries)
            for path in (
                'licenses/LICENSE',
                'licenses/pystray-0.19.5/COPYING',
                'licenses/pystray-0.19.5/COPYING.LGPL',
                'app/_internal/pystray/_win32.py',
                'licenses/zstd.txt',
            ):
                with self.subTest(path=path), self.assertRaises(ValueError):
                    check({k: v for k, v in entries.items() if k != path})
            with self.assertRaisesRegex(ValueError, 'stale project license'):
                check({**entries, 'licenses/LICENSE': b'outdated'})
