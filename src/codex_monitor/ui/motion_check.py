"""Opt-in timing check on the installed drawer, with live data and normal rendering."""

import ctypes
import gc
import json
import time


def expose(window, restore):
    # Tk marks override-redirect popups as tool windows. Let desktop accessibility
    # tools enumerate them for this run, without adding a caption or a frame.
    user = ctypes.windll.user32
    user.GetParent.restype = ctypes.c_void_p
    hwnd = ctypes.c_void_p(user.GetParent(window.winfo_id()))
    ex = user.GetWindowLongW(hwnd, -20)
    user.SetWindowLongW(hwnd, -20, (ex & ~0x80) | 0x40000)

    def reset():
        current = user.GetWindowLongW(hwnd, -20)
        user.SetWindowLongW(hwnd, -20, (current & ~0x40080) | (ex & 0x40080))
        return (user.GetWindowLongW(hwnd, -20) & 0x40080) == (ex & 0x40080)

    restore.append(reset)
    return [window.title(), bool(window.overrideredirect()), hex(user.GetWindowLongW(hwnd, -20))]


def attach(monitor):
    d = monitor.drawer
    root = monitor.window
    path = monitor.root_path / 'temp' / 'motion-check.json'
    restore = []
    d.preview_window.title('额度预览 · Codex')
    windows = (d.panel, d.handle, d.preview_window)
    info = {'windows': [expose(w, restore) for w in windows]}
    path.write_text(json.dumps(info, ensure_ascii=False), encoding='utf8')
    running = False
    clock = time.perf_counter
    events = []

    def timed(obj, method):
        original = getattr(obj, method)

        def trace(*args, **kwargs):
            if not running:
                return original(*args, **kwargs)
            start = clock()
            try:
                return original(*args, **kwargs)
            finally:
                elapsed = (clock() - start) * 1000
                if elapsed >= 2:
                    label = method
                    if method == 'text':
                        label += f' x{int(args[0])} y{int(args[1])} size{args[3] if len(args) > 3 else 12}'
                    events.append((start, label, round(elapsed, 2)))

        setattr(obj, method, trace)
        restore.append(lambda: setattr(obj, method, original))

    for method in (
        'text',
        'font',
        'draw',
        'draw_rail',
        'settle_content',
        'refresh',
        'position',
        'show',
        'tuck',
    ):
        timed(d, method)
    for method in ('measure', '__init__'):
        from tkinter import font

        timed(font.Font, method)
    for obj, method in (
        (monitor.engine, 'publish'),
        (monitor.engine, 'retire_snapshot'),
        (monitor.network, 'poll'),
        (monitor.network, 'schedule_poll'),
        (d.c, '_create'),
    ):
        timed(obj, method)

    def gc_event(phase, data):
        if phase == 'start':
            gc_event.start = clock()
        elif hasattr(gc_event, 'start'):
            elapsed = (clock() - gc_event.start) * 1000
            if elapsed >= 2:
                events.append((gc_event.start, 'gc' + str(data['generation']), round(elapsed, 2)))

    def run(event, preview=False):
        nonlocal running
        if running or d.mode != 'panel' or d.page != 'overview' or d.animations or not monitor.motion:
            return 'break'
        running = True
        rows = []
        events.clear()
        begin = clock()
        gc.callbacks.append(gc_event)
        steps = []
        for _ in range(3):
            for page in ('analysis', 'directory', 'home', 'overview'):
                steps.append((page, 85, lambda p=page: d.navigate(p)))
        steps.append(('settle', 250, lambda: None))
        for _ in range(6):
            steps.extend([('hide', 235, d.tuck), ('show', 290, d.show)])
        for _ in range(4):
            steps.extend([('reverse-hide', 80, d.tuck), ('reverse-show', 95, d.show)])
        steps.append(('finish', 350, d.show))
        if preview:

            def wheel(delta):
                for _ in range(4):
                    d.c.event_generate('<MouseWheel>', delta=delta)

            steps = [('directory', 300, lambda: d.navigate('directory'))]
            for sign in (-1, 1, -1, 1):
                for _ in range(7):
                    steps.append(('wheel', 52, lambda n=sign: wheel(n * 120)))
                steps.append(('settled', 240, lambda: None))
            steps.append(('hide', 285, d.tuck))
            for delay in (220, 60, 210, 55, 225, 205):
                steps.extend([('enter', delay, d.show_usage), ('leave', 165, d.hover_leave)])
            steps.extend([('restore', 285, d.show), ('finish', 280, lambda: d.navigate('overview'))])

        def advance():
            nonlocal running
            if not steps:
                gc.callbacks.remove(gc_event)
                running = False
                info['events'] = [
                    (round((at - begin) * 1000, 2), label, elapsed) for at, label, elapsed in events
                ]
                info.update(
                    rows=rows,
                    threads=len(d.report.threads),
                    width=d.full,
                    move_only=d.move_only,
                    open_x=d.area[0] if d.left else d.area[2] - d.full,
                )
                path.write_text(json.dumps(info, ensure_ascii=False), encoding='utf8')
                return
            name, delay, fn = steps.pop(0)
            start = clock()
            row = {'name': name, 'ticks': [], 'at': round((start - begin) * 1000, 2)}
            rows.append(row)
            fn()
            row['handler'] = round((clock() - start) * 1000, 2)

            def sample():
                if rows[-1] is not row:
                    return
                elapsed = round((clock() - start) * 1000, 2)
                row['ticks'].append(
                    [
                        elapsed,
                        d.panel.winfo_width(),
                        d.panel.winfo_ismapped(),
                        d.handle.winfo_ismapped(),
                        d.slide_x,
                        d.panel_alpha,
                        float(d.handle.attributes('-alpha')),
                        d.panel.winfo_x(),
                    ]
                )
                if preview:
                    row['ticks'][-1].extend(
                        [
                            d.c.canvasy(0),
                            d.preview_window.winfo_ismapped(),
                            round(d.card_amount, 3),
                            len(d.preview_canvas.find_all()),
                            d.handle.winfo_x(),
                            d.handle.winfo_width(),
                        ]
                    )
                if elapsed >= delay:
                    advance()
                else:
                    root.after(8, sample)

            root.after_idle(sample)

        advance()
        return 'break'

    d.panel.bind('<Control-Shift-F11>', run)
    d.panel.bind('<Control-Shift-F10>', lambda e: run(e, True))

    def finish(event):
        if running:
            return 'break'
        for binding in ('<Control-Shift-F10>', '<Control-Shift-F11>', '<Control-Shift-F12>'):
            d.panel.unbind(binding)
        info['restored'] = [fn() for fn in restore][: len(windows)]
        restore.clear()
        path.write_text(json.dumps(info, ensure_ascii=False), encoding='utf8')
        return 'break'

    d.panel.bind('<Control-Shift-F12>', finish)
