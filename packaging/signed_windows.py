"""Explicit, offline build of the two portable formats and their matching update assets."""

import argparse
import shutil
from pathlib import Path

import build_windows
import release
from update_assets import pack, signing_key


def signed_archive(root, stage, number, key, dest, notes, production):
    icon = stage.parent / 'pyinstaller/CodexUsageMonitor/scale.ico'
    shutil.copyfile(icon, stage / 'scale.ico')
    source = stage / 'input.zip'
    release.portable_zip(root, stage, number, source)
    output = pack(source, dest, number, notes, key, stage, not production)
    release.verify(output)
    release.self_extractor(stage, output, number)
    print(f'Created signed Windows {number} assets in {dest}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--key', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--notes', type=Path, required=True)
    parser.add_argument('--production', action='store_true')
    args = parser.parse_args()
    key = signing_key(args.key, args.production)
    dest = args.output.resolve()
    if dest.exists():
        parser.error('Choose a new output directory')
    notes = args.notes.read_text(encoding='utf8')
    build_windows.build(
        True,
        lambda root, stage, number: signed_archive(root, stage, number, key, dest, notes, args.production),
    )
