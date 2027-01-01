"""Data contract checked before the first start of an upgrade or downgrade."""

import json
import os
import re
import sqlite3
from contextlib import closing

from codex_monitor import __version__

from .manifest import RECEIPT, SCHEMA

TABLES = {
    'monitor': {
        'threads': 'id title meta',
        'calls': 'id thread turn root time usage model effort',
        'turns': 'thread id root start end duration ttft status model effort progress',
        'items': 'thread turn id kind start end tokens phase name',
        'events': 'id',
        'files': 'path offset size mtime',
        'parser': 'thread state',
        'file_state': 'path state',
        'diagnostics': 'time message',
    },
    'account': {'snapshots': 'owner name at body', 'history': 'owner at body'},
    'network': {
        'samples': 'session seq start end sent received lost',
        'traffic': 'session seq time pid sent received',
        'cursors': 'path offset',
        'capture_sessions': 'id version',
        'process_cursor': 'session seq',
        'process_daily': 'day pid started name app down up',
    },
}


def data_check(root):
    for filename in ('settings.json', 'sources.json'):
        settings = root / 'config' / filename
        if settings.exists():
            if not isinstance(json.loads(settings.read_text(encoding='utf-8-sig')), dict):
                raise ValueError('设置无法无损读取')
            with settings.open('r+b'):
                pass

    # Match the portable engine's snapshot scope, including inactive source databases.
    data = root / 'data'
    databases = [(name, data / f'{name}.sqlite3') for name in TABLES]
    databases.extend(
        ('monitor', path)
        for path in data.glob('monitor-*.sqlite3')
        if re.fullmatch(r'monitor-[0-9a-f]{20}\.sqlite3', path.name, re.I)
    )
    for name, path in databases:
        if not path.exists():
            continue
        tables = TABLES[name]
        with closing(sqlite3.connect(path.as_uri() + '?mode=rw', uri=True, timeout=3)) as db:
            if db.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                raise ValueError(name + ' 数据完整性检查失败')
            db.execute('BEGIN IMMEDIATE')
            for table, layout in tables.items():
                columns = [row[1] for row in db.execute(f'PRAGMA table_info({table})')]
                if columns != layout.split():
                    raise ValueError(name + ' 数据格式不兼容，无法安全切换版本')
            db.execute('CREATE TABLE _kedu_write_test(id INTEGER)')
            db.rollback()


def preflight(root):
    receipt = json.loads((root / RECEIPT).read_text(encoding='utf8'))
    if receipt['version'] != __version__ or receipt['schema'] != SCHEMA:
        raise ValueError('程序与签名清单版本不符')
    if not (root / 'cache/updates/active/trial').exists():
        raise ValueError('未找到安装事务')
    data_check(root)


def ready(root):
    with (root / 'cache/updates/active/ready').open('xb') as stream:
        stream.write(b'ok')
        stream.flush()
        os.fsync(stream.fileno())
