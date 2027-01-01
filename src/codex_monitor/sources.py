"""Portable Codex source preferences. No system environment or Codex settings are changed."""

import hashlib
import json
import os
import stat
from dataclasses import asdict, dataclass
from pathlib import Path

from codex_monitor.paths import codex_home
from codex_monitor.platform.shell import codex_exe


@dataclass(frozen=True)
class Sources:
    directory: str = ''
    executable: str = ''
    online: bool = False

    @property
    def home(self):
        return Path(self.directory) if self.directory else codex_home()

    def cli(self):
        if not self.executable:
            return codex_exe()
        exe = Path(self.executable)
        if not exe.is_absolute() or exe.name.lower() != 'codex.exe' or not stat.S_ISREG(exe.stat().st_mode):
            raise FileNotFoundError('codex.exe')
        return str(exe)

    def database(self, root):
        # Keep the original DB for automatic discovery. Manual sources are independent.
        if not self.directory or self.home == codex_home():
            return root / 'data/monitor.sqlite3'
        key = hashlib.sha256(os.path.normcase(str(self.home)).encode()).hexdigest()[:20]
        return root / 'data' / f'monitor-{key}.sqlite3'

    def save(self, root):
        path = root / 'config/sources.json'
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding='utf8')
        tmp.replace(path)

    @classmethod
    def load(cls, root):
        try:
            data = json.loads((root / 'config/sources.json').read_text(encoding='utf-8-sig'))
            result = cls(**data)
            for path in (result.directory, result.executable):
                if not isinstance(path, str) or (path and (not Path(path).is_absolute() or '\x00' in path)):
                    raise ValueError()
            if type(result.online) is not bool:
                raise ValueError()
            return result
        except (OSError, ValueError, TypeError):
            return cls()


def directory_issue(home):
    try:
        names = {child.name.lower() for child in home.iterdir()}
        if not names.intersection(
            {
                'sessions',
                'archived_sessions',
                'state_5.sqlite',
                'auth.json',
                'session_index.jsonl',
                'sqlite',
                'thread_history_1.sqlite',
                'config.toml',
            }
        ):
            return '未找到 Codex 数据，请选择包含 sessions 的上级目录'
        for name in ('sessions', 'archived_sessions'):
            if name in names:
                with os.scandir(home / name) as entries:
                    next(entries, None)
    except PermissionError:
        return '无权读取 Codex 数据目录'
    except FileNotFoundError:
        return '未找到 Codex 数据目录'
    except (ValueError, OSError):
        return 'Codex 数据目录不可用'
    return ''


def login_status(home):
    try:
        auth = json.loads((home / 'auth.json').read_text(encoding='utf-8-sig'))
        tokens = auth.get('tokens') or {}
        if tokens.get('access_token'):
            return '已检测到登录凭据，在线状态待验证'
        if auth.get('OPENAI_API_KEY'):
            return 'API 密钥模式，可能没有套餐额度'
        return '未登录或缺少登录凭据'
    except FileNotFoundError:
        return '未发现本地登录文件，请检查登录方式'
    except PermissionError:
        return '无权读取登录文件'
    except (ValueError, OSError, AttributeError):
        return '登录文件不可用'


def inspect_sources(sources):
    try:
        program = sources.cli()
    except PermissionError:
        program = '无权访问 Codex 程序'
    except FileNotFoundError:
        program = '未找到 codex.exe，请安装或手动选择'
    except Exception:
        program = '自动检测失败，请手动选择程序'
    home = sources.home
    issue = directory_issue(home)
    if issue:
        return program, str(home), issue, '无法检查登录状态'
    try:
        logs = any(
            next((home / name).rglob(pattern), None) is not None
            for name in ('sessions', 'archived_sessions')
            for pattern in ('*.jsonl', '*.jsonl.zst')
        )
    except OSError:
        return program, str(home), '无法检查会话日志', login_status(home)
    return program, str(home), '已找到会话日志' if logs else '目录可用，暂无会话日志', login_status(home)
