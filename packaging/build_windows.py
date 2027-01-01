"""Build from a fresh staging tree, never from the user's installed copy."""

import argparse
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory

from release import add_notices, archive

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / 'build'
CACHE = ROOT / 'cache'


def configure():
    if (
        sys.version_info[:2] != (3, 12)
        or sys.platform != 'win32'
        or platform.machine().lower() not in ('amd64', 'x86_64')
        or sys.maxsize < 2**32
    ):
        raise SystemExit('Build on Windows x64 using 64-bit Python 3.12.')
    os.chdir(ROOT)
    for folder in (BUILD, CACHE, ROOT / 'temp'):
        folder.mkdir(exist_ok=True)
    os.environ.update(
        TEMP=str(ROOT / 'temp'),
        TMP=str(ROOT / 'temp'),
        PYTHONPATH=str(ROOT / 'src'),
        PYTHONPYCACHEPREFIX=str(CACHE / 'pycache'),
        PYINSTALLER_CONFIG_DIR=str(CACHE / 'pyinstaller'),
        DOTNET_CLI_HOME=str(BUILD / 'dotnet-home'),
        DOTNET_CLI_TELEMETRY_OPTOUT='1',
        DOTNET_GENERATE_ASPNET_CERTIFICATE='false',
        NUGET_PACKAGES=str(CACHE / 'nuget'),
        NUGET_HTTP_CACHE_PATH=str(CACHE / 'nuget-http'),
    )
    local = BUILD / 'dotnet/dotnet.exe'
    if local.exists():
        os.environ['DOTNET_ROOT'] = str(local.parent)
        return str(local)
    return shutil.which('dotnet') or sys.exit('Install the .NET 10 SDK first.')


def run(*args):
    subprocess.run(args, check=True)


def build(release, packager=archive):
    dotnet = configure()
    version = run_path(str(ROOT / 'src/codex_monitor/__init__.py'))['__version__']

    run(sys.executable, '-B', '-m', 'unittest', 'discover', '-s', 'tests')
    run(dotnet, 'run', '--project', 'tests/collector/CollectorTests.csproj', '-c', 'Release')
    with TemporaryDirectory(dir=BUILD, prefix='stage-') as tmp:
        stage = Path(tmp)
        run(
            sys.executable,
            '-B',
            '-m',
            'PyInstaller',
            '--noconfirm',
            '--distpath',
            stage,
            '--workpath',
            BUILD / 'pyinstaller',
            'packaging/CodexUsageMonitor.spec',
        )
        app = (stage / 'CodexUsageMonitor').rename(stage / 'app')
        run(
            dotnet,
            'publish',
            'src/collector/CodexNetworkCollector.csproj',
            '-c',
            'Release',
            '-o',
            app / 'collector',
            '--self-contained',
            'true',
            # The collector owns its version independently of the desktop UI.
            '-p:IncludeSourceRevisionInInformationalVersion=false',
            '-p:DebugType=None',
            '-p:DebugSymbols=false',
        )
        if release:
            add_notices(stage, CACHE / 'nuget')
            packager(ROOT, stage, version)
        else:
            shutil.copytree(app, ROOT / 'app', dirs_exist_ok=True)
            print('Built app/CodexUsageMonitor.exe')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument(
        '--release', action='store_true', help='Build local portable ZIP, self-extractor and checksums'
    )
    build(parser.parse_args().release)
