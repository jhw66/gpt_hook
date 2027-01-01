"""Run before main creates workers, mutates settings or opens any databases."""

import sys
from pathlib import Path


def guard_update():
    if Path(sys.executable).name.lower() != 'monitorcore.exe':
        return
    root = Path(sys.executable).parent.parent
    active = root / 'cache/updates/active'
    if '--update-trial' in sys.argv:
        from codex_monitor.updates.health import preflight

        try:
            preflight(root)
        except Exception as exc:
            (root / 'cache/updates/health.txt').write_text(str(exc), encoding='utf8')
            raise SystemExit(1) from None
    elif (active / 'pending').exists() and not (active / 'ready').exists():
        raise SystemExit(1)


guard_update()
