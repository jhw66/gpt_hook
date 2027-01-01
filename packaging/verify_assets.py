"""Cross-check the signed feed, portable files and seven independently downloadable archives."""

from zipfile import ZipFile

from release import PREFIX
from update_assets import GROUPS, HOST, RECEIPT, SCHEMA, check_files, digest, group, info, verified


def check_signed_assets(archive, root):
    # Use the shipped bootstrapper just like a client would. Only run on trusted local builds.
    feed = verified(root, archive.parent / 'update.json')
    receipt = verified(root, root / RECEIPT)
    if receipt['schema'] != SCHEMA or any(receipt[k] != feed[k] for k in ('version', 'test')):
        raise ValueError('Inconsistent update channel, schema or version')
    if archive.name != f"CodexUsageMonitor-v{feed['version']}-windows-x64-portable.zip":
        raise ValueError('Version mismatch')
    files = feed['files']
    check_files(files)
    if receipt['files'] != {k: v for k, v in files.items() if k not in (RECEIPT, RECEIPT + '.sig')}:
        raise ValueError('Installed receipt differs from the signed manifest')
    installed = {p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()}
    if installed != set(files) | {HOST} or set(feed['groups']) != set(GROUPS):
        raise ValueError('Unexpected portable files or update groups')
    if (root / 'docs/release.md').read_text(encoding='utf8') != feed['notes']:
        raise ValueError('Packaged release notes differ from the signed feed')
    for path, asset in [
        (archive, feed['full']),
        *((archive.parent / (g + '.zip'), feed['groups'][g]) for g in GROUPS),
    ]:
        if asset != dict(name=path.name, size=path.stat().st_size, sha256=digest(path)):
            raise ValueError(f'Bad manifest entry for {path.name}')
        if path == archive:
            continue
        expected = {name for name in files if group(name) == path.stem}
        with ZipFile(path) as bundle:
            if len(bundle.infolist()) != len(expected) or set(bundle.namelist()) != {
                PREFIX + n for n in expected
            }:
                raise ValueError(f'Component file list mismatch in {path.name}')
            for name in expected:
                if (
                    info(bundle.read(PREFIX + name)) != files[name]
                    or digest(root / name) != files[name]['sha256']
                ):
                    raise ValueError(f'Component differs from installed file: {name}')
    print(
        'PASS: both signatures, version',
        feed['version'],
        'channel',
        'TEST' if feed['test'] else 'PRODUCTION',
        'and',
        len(GROUPS),
        'components with',
        len(files),
        'managed files',
    )
