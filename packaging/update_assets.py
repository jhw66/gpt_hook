"""Convert a clean portable ZIP into a separate update-enabled Windows distribution."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'src'))
from codex_monitor.updates.manifest import (  # noqa: E402
    CORE,
    GROUPS,
    HOST,
    INSTALLER,
    RECEIPT,
    SCHEMA,
    check_files,
    digest,
    group,
    version,
)
from codex_monitor.updates.manifest import verified as verified  # noqa: E402

sys.path.pop(0)
CSC = Path(os.environ.get('SystemRoot', 'C:/Windows')) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'


def signing_key(path, production, *, generate=False):
    """Accept an external key or a local file explicitly excluded from Git."""
    key = path.resolve(strict=not generate)
    if key.suffix != '.key' or production != key.name.endswith('.production.key'):
        raise ValueError('Use a dedicated .production.key for releases and a separate .key for tests')
    root = HERE.parent
    if key.is_relative_to(root):
        relative = key.relative_to(root)
        if relative.parent != Path('signing-local'):
            raise ValueError('Repository keys must be in signing-local/')
        # check-ignore also fails for an already tracked file. Fail closed without Git.
        subprocess.run(['git', 'check-ignore', '--quiet', '--', relative.as_posix()], cwd=root, check=True)
    if generate and key.exists():
        raise FileExistsError('Refusing to overwrite an existing signing key')
    return key


def compile_tool(folder, key=None, test=False):
    if key is None:
        tool = folder / 'Sign.exe'
        subprocess.run([CSC, '/nologo', '/out:' + str(tool), HERE / 'update/Sign.cs'], check=True)
        return tool
    public = subprocess.check_output([folder / 'Sign.exe', 'public', key], text=True)
    pin = folder / 'Pin.cs'
    pin.write_text('static class Pin { public const string Key = "' + public + '"; }')
    tool = folder / 'Host.exe'
    subprocess.run(
        [
            CSC,
            '/nologo',
            '/target:winexe',
            '/platform:x64',
            '/codepage:65001',
            *(['/win32icon:' + str(folder / 'scale.ico')] if (folder / 'scale.ico').exists() else []),
            '/reference:System.Web.Extensions.dll',
            '/out:' + str(tool),
            '/define:' + ('TEST' if test else 'PRODUCTION'),
            pin,
            *sorted((HERE / 'update/host').glob('*.cs')),
        ],
        check=True,
    )
    return tool


def info(data):
    return {'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()}


def signed(path, obj, key, signer):
    path.write_text(
        json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':')), encoding='utf8'
    )
    subprocess.run([signer, 'sign', key, path], check=True)


def pack(source, dest, number, notes, key, work, test):
    version(number)
    dest.mkdir(parents=True, exist_ok=False)
    signer = compile_tool(work)
    host = compile_tool(work, key, test)
    files = {}
    with ZipFile(source) as z:
        for item in z.namelist():
            if not item.startswith('刻度/'):
                raise ValueError(item)
            name = item[3:]
            if name == HOST:
                name = CORE
            if name in files or name.startswith(RECEIPT):
                raise ValueError(name)
            group(name)
            files[name] = z.read(item)
    files[INSTALLER] = host.read_bytes()
    receipt = dict(version=number, schema=SCHEMA, test=test, files={k: info(v) for k, v in files.items()})
    check_files(receipt['files'])
    signed(work / 'installed.json', receipt, key, signer)
    for name in (RECEIPT, RECEIPT + '.sig'):
        files[name] = (work / Path(name).name).read_bytes()

    def write_zip(name, entries):
        path = dest / name
        with ZipFile(path, 'w', ZIP_DEFLATED) as z:
            for entry in sorted(entries):
                z.writestr('刻度/' + entry, files[entry])
        return dict(name=name, sha256=digest(path), size=path.stat().st_size)

    groups = {g: write_zip(g + '.zip', [p for p in files if group(p) == g]) for g in GROUPS}
    inventory = {k: info(v) for k, v in files.items()}
    files[HOST] = host.read_bytes()
    full = write_zip(f'CodexUsageMonitor-v{number}-windows-x64-portable.zip', files)
    signed(
        dest / 'update.json',
        dict(version=number, test=test, notes=notes, files=inventory, groups=groups, full=full),
        key,
        signer,
    )
    return dest / full['name']


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('key', type=Path)
    parser.add_argument('--generate', action='store_true')
    parser.add_argument('--production', action='store_true')
    parser.add_argument('--source', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--version')
    parser.add_argument('--notes', type=Path)
    args = parser.parse_args()
    args.key = signing_key(args.key, args.production, generate=args.generate)
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        if args.generate:
            subprocess.run([compile_tool(work), 'generate', args.key], check=True)
        else:
            pack(
                args.source,
                args.output,
                args.version,
                args.notes.read_text(encoding='utf8'),
                args.key,
                work,
                not args.production,
            )
