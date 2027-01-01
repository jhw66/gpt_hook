import os
import sys
import tempfile
from pathlib import Path

ROOT = (
    Path(sys.executable).resolve().parent.parent
    if getattr(sys, 'frozen', False)
    else Path(__file__).resolve().parents[2]
)


def codex_home():
    configured = os.environ.get('CODEX_HOME')
    return Path(configured).expanduser().resolve() if configured else Path.home() / '.codex'


def prepare():
    for name in ('data', 'data/work-sync', 'config', 'logs', 'cache', 'temp'):
        (ROOT / name).mkdir(parents=True, exist_ok=True)
    os.environ['TEMP'] = str(ROOT / 'temp')
    os.environ['TMP'] = str(ROOT / 'temp')
    os.environ['TMPDIR'] = str(ROOT / 'temp')
    if getattr(sys, 'frozen', False):
        # A library may already have cached the default Windows temporary folder.
        tempfile.tempdir = str(ROOT / 'temp')
    sys.pycache_prefix = str(ROOT / 'cache' / 'pycache')
    os.environ['PYTHONPYCACHEPREFIX'] = str(ROOT / 'cache' / 'pycache')
    os.environ['DOTNET_CLI_HOME'] = str(ROOT / 'cache' / 'dotnet-home')
    os.environ['DOTNET_CLI_TELEMETRY_OPTOUT'] = '1'
    os.environ['DOTNET_BUNDLE_EXTRACT_BASE_DIR'] = str(ROOT / 'cache' / 'dotnet-bundle')
    os.environ['DOTNET_GENERATE_ASPNET_CERTIFICATE'] = 'false'
    return ROOT
