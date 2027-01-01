"""Explicit release contents, bundled notices and archive checks."""

import json
import os
import shutil
import subprocess
import sys
from importlib.metadata import distribution
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from update_assets import digest as sha256

PREFIX = '刻度/'
LAUNCHER = '刻度.exe'
EXTENSION = (
    'manifest.json',
    'observe.js',
    'sync.html',
    'sync.js',
    'worker.js',
    'tokenizer.js',
    'LICENSE-tokenizer.txt',
)
DOCUMENTS = (
    'README.md',
    'docs/guide.md',
    'docs/architecture.md',
    'docs/third-party.md',
    'docs/release.md',
    'docs/updates.md',
)
REQUIRED = (
    LAUNCHER,
    'app/CodexUsageMonitor.exe',
    'app/collector/CodexNetworkCollector.exe',
    'app/_internal/python312.dll',
    'app/_internal/base_library.zip',
    *DOCUMENTS,
    *('work-browser/' + name for name in EXTENSION),
    'licenses/python.txt',
    'licenses/dotnet/LICENSE.TXT',
)


def add_notices(stage, nuget):
    dest = stage / 'licenses'
    dest.mkdir()
    python = Path(sys.base_prefix)
    shutil.copyfile(python / 'LICENSE.txt', dest / 'python.txt')
    for entry in (python / 'tcl').glob('*/license.terms'):
        shutil.copyfile(entry, dest / (entry.parent.name + '.txt'))
    for name in ('pillow', 'psutil', 'pystray', 'six', 'zstandard', 'ttkbootstrap', 'pyinstaller'):
        dist = distribution(name)
        target = dest / f'{name}-{dist.version}'
        target.mkdir()
        for item in dist.files:
            if '.dist-info/' in str(item) and item.name.upper().startswith(('LICENSE', 'COPYING', 'NOTICE')):
                shutil.copyfile(dist.locate_file(item), target / item.name)
        if not any(target.iterdir()):
            raise ValueError(f'Missing license for {name}')
    deps = json.loads(
        (stage / 'app/collector/CodexNetworkCollector.deps.json').read_text(encoding='utf-8-sig')
    )
    packages = [key for key, value in deps['libraries'].items() if value['type'] != 'project']
    (dest / 'dotnet').mkdir()
    (dest / 'dotnet/packages.txt').write_text('\n'.join(sorted(packages)) + '\n', encoding='utf8')
    runtime = next(
        k.split('/')[1]
        for k in packages
        if k.lower().startswith('runtimepack.microsoft.netcore.app.runtime.win-x64/')
    )
    for name in ('LICENSE.TXT', 'THIRD-PARTY-NOTICES.TXT'):
        shutil.copyfile(
            nuget / 'microsoft.netcore.app.runtime.win-x64' / runtime / name, dest / 'dotnet' / name
        )


def verify(path, prefix=PREFIX):
    with ZipFile(path) as bundle:
        files = set(bundle.namelist())
        if len({name.casefold() for name in files}) != len(bundle.infolist()):
            raise ValueError('Duplicate portable path')
        missing = [name for name in REQUIRED if prefix + name not in files]
        if missing:
            raise ValueError(f'Missing release files: {missing}')
        for name in files:
            if (
                not name.startswith(prefix)
                or any(part in {'', '.', '..'} for part in name.split('/'))
                or '\\' in name
                or ':' in name
            ):
                raise ValueError(f'Unexpected release path: {name}')
            item = name[len(prefix) :].lower()
            if item.split('/')[0] not in {
                LAUNCHER,
                'app',
                'work-browser',
                'licenses',
                'docs',
                'readme.md',
            } or item.endswith(
                (
                    '.sqlite3',
                    '.sqlite',
                    '.db',
                    '.key',
                    '.pem',
                    '.log',
                    '.lnk',
                    '.jsonl',
                    '.pdb',
                    'settings.json',
                    'auth.json',
                )
            ):
                raise ValueError(f'Unexpected release file: {name}')
        if bundle.testzip() is not None:
            raise ValueError('Corrupt release archive')


def compile_portable(stage, output, version, payload=None):
    """Use the Windows inbox .NET Framework compiler. The wizard needs no external runtime files."""
    source = Path(__file__).resolve().parent / 'portable'
    csc = Path(os.environ['SystemRoot']) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    if not csc.is_file():
        raise SystemExit('Windows .NET Framework 4.x compiler missing')
    digest = sha256(payload) if payload else ''
    metadata = stage / 'Bundle.cs'
    metadata.write_text(
        f'''using System.Reflection;
[assembly: AssemblyTitle("刻度 · Codex")]
[assembly: AssemblyVersion("{version}.0")]
[assembly: AssemblyFileVersion("{version}.0")]
internal static class Bundle {{
    public const string Version = "{version}";
    public const string Prefix = "{PREFIX}";
    public const string Sha256 = "{digest}";
}}
''',
        encoding='utf-8-sig',
    )
    icon = stage.parent / 'pyinstaller/CodexUsageMonitor/scale.ico'
    args = [
        csc,
        '/nologo',
        '/target:winexe',
        '/platform:x64',
        '/optimize+',
        '/codepage:65001',
        f'/win32icon:{icon}',
        f'/win32manifest:{source / "portable.manifest"}',
        f'/out:{output}',
        '/reference:System.IO.Compression.dll',
        metadata,
        source / 'Portable.cs',
        source / 'PortableForm.cs',
    ]
    if payload:
        args.extend(['/define:SFX', f'/resource:{payload},portable.zip', source / 'Payload.cs'])
    subprocess.run(args, check=True)


def portable_zip(root, stage, version, output):
    """Assemble exactly the same launcher, docs and dependencies for both build modes."""
    compile_portable(stage, stage / LAUNCHER, version)
    with ZipFile(output, 'w', ZIP_DEFLATED) as bundle:
        bundle.write(stage / LAUNCHER, PREFIX + LAUNCHER)
        for folder in ('app', 'licenses'):
            for entry in sorted((stage / folder).rglob('*')):
                if entry.is_file():
                    bundle.write(entry, PREFIX + entry.relative_to(stage).as_posix())
        for item in DOCUMENTS:
            bundle.write(root / item, PREFIX + item)
        for item in EXTENSION:
            bundle.write(root / 'work-browser' / item, PREFIX + 'work-browser/' + item)
    verify(output)


def self_extractor(stage, archive, version):
    target = archive.with_suffix('.exe')
    compile_portable(stage, target, version, archive)
    for file in (archive, target):
        file.with_suffix(file.suffix + '.sha256').write_text(
            sha256(file) + '  ' + file.name + '\n', encoding='ascii', newline='\n'
        )
    return target


def archive(root, stage, version):
    # Never overwrite signed assets with an unsigned local preview.
    dist = root / 'build/preview'
    dist.mkdir(exist_ok=True, parents=True)
    output = stage / f'CodexUsageMonitor-v{version}-windows-x64-portable.zip'
    portable_zip(root, stage, version, output)
    exe = self_extractor(stage, output, version)
    for artifact in (output, exe):
        artifact.replace(dist / artifact.name)
        checksum = artifact.with_suffix(artifact.suffix + '.sha256')
        checksum.replace(dist / checksum.name)
    print(f'Unsigned preview: {dist}')
