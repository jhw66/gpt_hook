import hashlib
import json
import re
import subprocess
from pathlib import PureWindowsPath

HOST = 'app/CodexUsageMonitor.exe'
CORE = 'app/MonitorCore.exe'
INSTALLER = 'app/UpdateEngine.exe'
RECEIPT = 'app/installed.json'
GROUPS = ('core', 'python', 'collector', 'dotnet', 'launcher', 'work', 'docs')
# Bump on any incompatible change to settings or any of the three database layouts.
SCHEMA = 'settings1-monitor1-account1-network1'


def version(value):
    if not re.fullmatch(r'(0|[1-9]\d{0,7})(\.(0|[1-9]\d{0,7})){2}', value, re.ASCII):
        raise ValueError('版本格式错误')
    return tuple(map(int, value.split('.')))


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def group(name):
    if any(
        not part or part.endswith((' ', '.')) or PureWindowsPath(part).is_reserved()
        for part in name.split('/')
    ) or re.search(r'[\\:\x00-\x1f<>|?*"]', name):
        raise ValueError('组件路径无效')
    if name == '刻度.exe':
        return 'launcher'
    if name == 'app/_internal/base_library.zip':
        return 'core'
    if name.startswith('app/_internal/'):
        return 'python'
    if name.startswith('app/collector/'):
        return 'collector' if name.startswith('app/collector/CodexNetworkCollector.') else 'dotnet'
    if name.startswith('work-browser/'):
        return 'work'
    if name.startswith(('licenses/', 'docs/')) or name == 'README.md':
        return 'docs'
    if name in (CORE, INSTALLER, RECEIPT, RECEIPT + '.sig'):
        return 'core'
    raise ValueError('清单包含未知文件')


def verified(root, path):
    # Read exactly the bytes verified by the pinned bootstrapper.
    raw = path.read_bytes()
    if len(raw) > 4_000_000:
        raise ValueError('更新清单过大')
    proc = subprocess.run(
        [root / HOST, '--verify', path.absolute(), hashlib.sha256(raw).hexdigest()],
        creationflags=subprocess.CREATE_NO_WINDOW,
        timeout=20,
    )
    if proc.returncode:
        raise ValueError('签名验证失败，已阻止更新')
    return json.loads(raw)


def check_files(files):
    if (
        not {
            CORE,
            INSTALLER,
            '刻度.exe',
            'app/_internal/python312.dll',
            'app/collector/CodexNetworkCollector.exe',
        }
        <= files.keys()
    ):
        raise ValueError('更新包缺少必要文件')
    if len(set(map(str.casefold, files))) != len(files):
        raise ValueError('重复的文件名')
    for name, info in files.items():
        group(name)
        if not re.fullmatch('[a-f0-9]{64}', info['sha256']) or not 0 <= info['size'] <= 2**31:
            raise ValueError('文件摘要无效')
