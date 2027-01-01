"""Windows desktop application entry point."""

import logging
import sys
from logging.handlers import RotatingFileHandler

from codex_monitor.paths import ROOT, prepare


def main():
    root = prepare()
    if sys.argv[1:] == ['--enable-logon'] and getattr(sys, 'frozen', False):
        # The portable wizard runs this only after explicit opt-in. No monitor,
        # collector, or account sync is started just to register a logon task.
        from codex_monitor.platform.startup import set_startup

        try:
            set_startup(True, root)
        except Exception:
            return 1
        return 0

    handler = RotatingFileHandler(
        root / 'logs' / 'monitor.log', maxBytes=2_000_000, backupCount=3, encoding='utf-8'
    )
    logging.basicConfig(
        level=logging.INFO, handlers=[handler], format='%(asctime)s %(levelname)s %(message)s'
    )
    from codex_monitor.platform.windows import Instance, enable_dpi, wait_for_previous

    if len(sys.argv) == 3 and sys.argv[1] == '--restart-after':
        wait_for_previous(int(sys.argv[2]))
    enable_dpi()
    instance = Instance(root, '--startup' in sys.argv)
    if not instance.primary:
        return
    # Tk releases the GIL for each canvas operation. Keep the log worker's
    # Python timeslices short enough for multiple UI calls in a single frame.
    sys.setswitchinterval(min(sys.getswitchinterval(), 0.001))
    from codex_monitor.network.collector import Network
    from codex_monitor.ui.monitor import Monitor
    from codex_monitor.usage.account import Account
    from codex_monitor.usage.engine import Engine

    engine = Engine(root)
    network = Network(root)
    engine.start()
    monitor = Monitor(root, engine, network, instance, '--startup' in sys.argv, account=Account(root))
    if '--motion-check' in sys.argv:
        from codex_monitor.ui.motion_check import attach

        attach(monitor)
    monitor.run()


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception:
        import ctypes

        logging.exception('Application failed')
        log = ROOT / 'logs' / 'monitor.log'
        ctypes.windll.user32.MessageBoxW(
            None, f'启动失败，请确认解压目录可写。\n日志位置：{log}', '刻度 · Codex', 16
        )
        sys.exit(1)
