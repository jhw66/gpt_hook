import ctypes
import getpass
import hashlib
import os
import queue
import subprocess
import sys
import threading
from multiprocessing.connection import Client, Listener

CREATE_NO_WINDOW = 0x08000000


def launch_replacement(root):
    # Start first, so a failed launch leaves the current monitor intact.
    command = [sys.executable]
    if not getattr(sys, 'frozen', False):
        command.append(str(root / 'src' / 'main.py'))
    command.extend(['--restart-after', str(os.getpid())])
    return subprocess.Popen(
        command,
        cwd=root,
        creationflags=CREATE_NO_WINDOW,
        env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT='1'),
    )


def wait_for_previous(pid):
    # Defer opening databases and the single-instance mutex until the old
    # monitor has closed its collector, tray and workers.
    from ctypes import wintypes

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if handle:
        try:
            if kernel.WaitForSingleObject(handle, 60000) != 0:
                raise RuntimeError('等待旧监视器退出超时')
        finally:
            kernel.CloseHandle(handle)


class Instance:
    def __init__(self, root, autostart=False):
        self.messages = queue.Queue()
        suffix = hashlib.sha256((getpass.getuser() + str(root)).encode()).hexdigest()[:20]
        self.address = r'\\.\pipe\CodexUsageMonitor-' + suffix
        keypath = root / 'config' / 'instance.key'
        # Mutex serializes key creation and instance ownership.
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.CreateMutexW.restype = ctypes.c_void_p
        self.handle = kernel.CreateMutexW(None, False, 'Local\\CodexUsageMonitor-' + suffix)
        error = ctypes.get_last_error()
        if not self.handle:
            raise ctypes.WinError(error)
        self.primary = error != 183
        if self.primary:
            if not keypath.exists():
                keypath.write_bytes(os.urandom(32))
            self.key = keypath.read_bytes()
            self.listener = Listener(self.address, family='AF_PIPE', authkey=self.key)
            threading.Thread(target=self.listen, daemon=True).start()
        elif not autostart:
            import time

            for _ in range(20):
                try:
                    with Client(self.address, family='AF_PIPE', authkey=keypath.read_bytes()) as c:
                        c.send('show')
                    break
                except (OSError, EOFError):
                    time.sleep(0.1)

    def listen(self):
        while True:
            try:
                with self.listener.accept() as client:
                    command = client.recv()
                    if command in ('show', 'settings', 'exit', 'network'):
                        self.messages.put(command)
            except (OSError, EOFError):
                return

    def close(self):
        if hasattr(self, 'listener'):
            self.listener.close()
        if self.handle:
            kernel = ctypes.WinDLL('kernel32')
            kernel.CloseHandle.argtypes = [ctypes.c_void_p]
            kernel.CloseHandle(self.handle)


def enable_dpi():
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        pass


def _frame_handle(window):
    from ctypes import wintypes

    parent = ctypes.windll.user32.GetParent
    parent.argtypes = [wintypes.HWND]
    parent.restype = wintypes.HWND
    return parent(window.winfo_id())


def window_dpi(window):
    try:
        hwnd = _frame_handle(window)
        return ctypes.windll.user32.GetDpiForWindow(hwnd) or 96
    except AttributeError:
        return 96


def show_passive(window):
    """Map a Tk tool window without taking focus from the current application."""
    user = ctypes.windll.user32
    window.attributes('-disabled', True)
    try:
        window.update_idletasks()
        hwnd = ctypes.c_void_p(_frame_handle(window))
        style = user.GetWindowLongW(hwnd, -20)  # GWL_EXSTYLE
        user.SetWindowLongW(hwnd, -20, style | 0x08000000)  # WS_EX_NOACTIVATE
        window.state('normal')
        window.update_idletasks()
    finally:
        window.attributes('-disabled', False)


def foreground_is_external():
    # Tk uses separate native windows for the combobox popdown and settings.
    from ctypes import wintypes

    user = ctypes.windll.user32
    user.GetForegroundWindow.restype = wintypes.HWND
    hwnd = user.GetForegroundWindow()
    if not hwnd:
        return False
    process = wintypes.DWORD()
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    if not user.GetWindowThreadProcessId(hwnd, ctypes.byref(process)):
        return False
    return process.value != os.getpid()


def outer_edge(area, left):
    """Can the drawer move beyond this edge without covering another display?"""
    metric = ctypes.windll.user32.GetSystemMetrics
    origin = metric(76)  # SM_XVIRTUALSCREEN
    return area[0] == origin if left else area[2] == origin + metric(78)


def work_area(window):
    from ctypes import wintypes

    class Info(ctypes.Structure):
        _fields_ = [
            ('size', wintypes.DWORD),
            ('monitor', wintypes.RECT),
            ('work', wintypes.RECT),
            ('flags', wintypes.DWORD),
        ]

    user = ctypes.windll.user32
    user.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user.MonitorFromWindow.restype = wintypes.HANDLE
    monitor = user.MonitorFromWindow(window.winfo_id(), 2)
    info = Info()
    info.size = ctypes.sizeof(info)
    user.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Info)]
    if user.GetMonitorInfoW(monitor, ctypes.byref(info)):
        rect = info.work
        return rect.left, rect.top, rect.right, rect.bottom
    return 0, 0, window.winfo_screenwidth(), window.winfo_screenheight()
