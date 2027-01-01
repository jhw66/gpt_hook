# -*- mode: python ; coding: utf-8 -*-


from pathlib import Path
from runpy import run_path

from PyInstaller.utils.win32 import versioninfo as vi

source = Path(SPECPATH).parent / 'src'
brand = run_path(str(source / 'codex_monitor' / 'brand.py'))
version = run_path(str(source / 'codex_monitor' / '__init__.py'))['__version__']
numbers = tuple(map(int, version.split('.'))) + (0,)
icon_path = Path(workpath) / 'scale.ico'

brand['emblem'](256).save(icon_path, sizes=[(n, n) for n in (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)])
info = vi.VSVersionInfo(
    ffi=vi.FixedFileInfo(filevers=numbers, prodvers=numbers, OS=0x40004, fileType=1),
    kids=[
        vi.StringFileInfo(
            [
                vi.StringTable(
                    '080404B0',
                    [
                        vi.StringStruct('FileVersion', version),
                        vi.StringStruct('ProductVersion', version),
                        vi.StringStruct('FileDescription', brand['APP_NAME']),
                        vi.StringStruct('ProductName', brand['APP_NAME']),
                        vi.StringStruct('OriginalFilename', 'CodexUsageMonitor.exe'),
                    ],
                )
            ]
        ),
        vi.VarFileInfo([vi.VarStruct('Translation', [2052, 1200])]),
    ],
)
a = Analysis(
    [str(source / 'main.py')],
    pathex=[str(source)],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[str(Path(SPECPATH) / 'update' / 'startup.py')],
    excludes=[],
    # Keep the LGPL tray library replaceable in the extracted app.
    module_collection_mode={'pystray': 'py'},
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='CodexUsageMonitor',
    icon=str(icon_path),
    version=info,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='CodexUsageMonitor',
)
