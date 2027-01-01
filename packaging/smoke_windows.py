"""Run only on a locally built, trusted ZIP. Never point this at an external download."""

import getpass
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from multiprocessing.connection import Client
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from release import LAUNCHER, PREFIX, sha256, verify
from verify_assets import check_signed_assets


def seed(home):
    sessions = home / 'sessions'
    sessions.mkdir(parents=True)
    entries = [
        dict(type='session_meta', payload=dict(id='sample')),
        dict(type='event_msg', payload=dict(type='task_started', turn_id='t', root_turn_id='t')),
        dict(
            type='token_usage_record',
            payload=dict(
                response_id='sample-call',
                thread_id='sample',
                turn_id='t',
                root_turn_id='t',
                usage=dict(input_tokens=100, output_tokens=20),
            ),
        ),
        dict(type='event_msg', payload=dict(type='task_complete', turn_id='t', duration_ms=2000)),
    ]
    lines = [
        json.dumps(dict(record, ordinal=i, timestamp=f'2026-01-01T00:00:0{i}Z'))
        for i, record in enumerate(entries)
    ]
    (sessions / 'demo.jsonl').write_text('\n'.join(lines) + '\n', encoding='utf8')


def check_app(root, launcher=False):
    exe = root / 'app/CodexUsageMonitor.exe'
    home = root.parent / ('模拟 Codex ' + root.name)
    seed(home)
    env = dict(os.environ, CODEX_HOME=str(home))
    env.pop('PYTHONPATH', None)
    env.pop('OPENAI_API_KEY', None)
    env.pop('CODEX_API_KEY', None)
    command = [exe, '--startup']
    primary = subprocess.Popen(command, env=env, cwd=root.parent)
    try:
        for _ in range(120):
            if primary.poll() is not None:
                raise RuntimeError('Primary process exited during startup')
            if (root / 'data/account.sqlite3').is_file() and list((root / 'data').glob('network-*.jsonl')):
                break
            time.sleep(0.25)
        else:
            raise RuntimeError('Timed out waiting for account and collector initialization')
        if launcher:
            subprocess.run([root / LAUNCHER], env=env, cwd=root.parent, check=True, timeout=12)
        else:
            subprocess.run(command, env=env, cwd=root.parent, check=True, timeout=12)
        key = (root / 'config/instance.key').read_bytes()
        suffix = hashlib.sha256((getpass.getuser() + str(root)).encode()).hexdigest()[:20]
        with Client(r'\\.\pipe\CodexUsageMonitor-' + suffix, family='AF_PIPE', authkey=key) as client:
            client.send('exit')
        if primary.wait(timeout=25) != 0:
            raise RuntimeError('Unclean shutdown')
    finally:
        if primary.poll() is None:
            primary.terminate()
            primary.wait(timeout=10)
    with closing(sqlite3.connect((root / 'data/monitor.sqlite3').as_uri() + '?mode=ro', uri=True)) as db:
        rows = db.execute('SELECT id,usage FROM calls').fetchall()
        if (
            len(rows) != 1
            or rows[0][0] != 'sample-call'
            or json.loads(rows[0][1]) != {'input_tokens': 100, 'output_tokens': 20}
        ):
            raise RuntimeError('Synthetic log import failed')
    json.loads((root / 'config/settings.json').read_text(encoding='utf8'))
    if not (root / 'data/work-sync').is_dir() or not (root / 'data/network.sqlite3').is_file():
        raise RuntimeError('Missing portable data directories')
    if 'ERROR' in (root / 'logs/monitor.log').read_text(encoding='utf8'):
        raise RuntimeError('Unexpected application error in monitor.log')
    captures = list((root / 'data').glob('network-*.jsonl'))
    first = json.loads(captures[0].read_text(encoding='utf8').splitlines()[0])
    if first['type'] != 'started' and not first.get('accessDenied'):
        raise RuntimeError('Unexpected collector state')
    print('PASS: Unicode path, portable databases, synthetic usage, single instance, clean shutdown')
    print('ETW:', 'permission required' if first.get('accessDenied') else 'started')


def main(archive):
    sfx = archive.with_suffix('.exe')
    for path in (archive, sfx):
        checksum = path.with_suffix(path.suffix + '.sha256').read_text(encoding='ascii').split()[0]
        if sha256(path) != checksum:
            raise ValueError(f'SHA256 mismatch for {path.name}')
    verify(archive)
    with TemporaryDirectory(prefix="刻度 测试 # ", dir=archive.parent) as folder:
        target = Path(folder) / "自解压 用户's 目录"
        command = [sfx, '--extract', target]
        subprocess.run(command, check=True, timeout=120)
        with ZipFile(archive) as bundle:
            expected = {name.removeprefix(PREFIX) for name in bundle.namelist()}
            actual = {file.relative_to(target).as_posix() for file in target.rglob('*') if file.is_file()}
            if actual != expected:
                raise RuntimeError('SFX file list differs from ZIP')
            for name in expected:
                if sha256(target / name) != hashlib.sha256(bundle.read(PREFIX + name)).hexdigest():
                    raise RuntimeError(f'SFX file differs from ZIP: {name}')
            bundle.extractall(folder)
        zip_root = Path(folder) / PREFIX
        if (zip_root / 'app/installed.json').is_file() or (archive.parent / 'update.json').exists():
            check_signed_assets(archive, zip_root)
        marker = target / 'config/settings.json'
        marker.parent.mkdir()
        marker.write_text('{"zoom": 100}', encoding='utf8')
        if (
            subprocess.run(command, timeout=15).returncode == 0
            or marker.read_text(encoding='utf8') != '{"zoom": 100}'
        ):
            raise RuntimeError('Non-empty target was not protected')
        print(f'PASS: {len(actual)} matching files, non-empty target protected')
        check_app(zip_root)
        check_app(target, launcher=True)


if __name__ == '__main__':
    main(Path(sys.argv[1]).resolve())
