"""Manual Windows smoke check using existing local statistics, without sending messages."""

import queue
import sqlite3
import time
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import ImageGrab

from codex_monitor.platform import windows
from codex_monitor.ui.monitor import Monitor
from codex_monitor.usage.account import Account
from codex_monitor.usage.engine import Engine

root = Path(__file__).resolve().parents[1]
windows.enable_dpi()
a = Account(root)
with sqlite3.connect(a.path.as_uri() + '?mode=ro', uri=True) as db:
    row = db.execute("SELECT owner FROM snapshots WHERE name='limits' ORDER BY at DESC").fetchone()
    if row and a.sources.online:
        a.select(db, row[0])
e = Engine(root)
e.db = sqlite3.connect(e.sources.database(root).as_uri() + '?mode=ro', uri=True)
e.db.row_factory = sqlite3.Row
e.titles(e.sources.home)
e.publish()
print('local calls', len(e.usage_data[0]), 'desktop', sum(bool(t.get('desktop')) for t in e.get().values()))
net = Mock(status='测试中', active=True, sent_rate=None, received_rate=None, last=None, backlog=[])
with patch.object(a.worker, 'start'), patch.object(Monitor, 'create_tray', return_value=Mock()):
    m = Monitor(root, e, net, Mock(messages=queue.Queue()), account=a)
d = m.drawer
m.motion = False
m.pin.set(True)
errors = []
m.window.report_callback_exception = lambda kind, val, tb: errors.append(kind)


def pump():
    for i in range(12):
        m.window.update()
        time.sleep(0.035)
    assert not errors, errors


def snap(key):
    pump()
    x, y = d.panel.winfo_rootx(), d.panel.winfo_rooty()
    if d.panel.winfo_ismapped():
        ImageGrab.grab((x, y, x + d.full, y + d.h), all_screens=True).save(
            root / 'temp' / ('review-' + key + '.png')
        )


try:
    pump()
    snap('account')
    for name in ('analysis', 'directory'):
        d.navigate(name)
        snap(name)
        if name == 'analysis':
            d.choose(analysis_mode=1)
            snap('products')
            d.choose(analysis_mode=2)
            pump()
    work = next((c for c in d.report.threads.values() if c.get('work_turns') and c.get('title')), None)
    assert work, '需要至少一个已同步文字统计的 Work 对话'
    d.dir_query.set(work['title'])
    pump()
    tid = next(k for k in d.found if d.report.threads[k] is work)
    d.navigate('detail', tid)
    snap('work')
    target = next(
        i for i in d.c.find_all() if d.c.type(i) == 'text' and '可见文字与轮次' in d.c.itemcget(i, 'text')
    )
    x, y = d.c.coords(target)
    assert 0 < x < d.w and 0 < y < d.h
    d.c.event_generate('<Button-1>', x=round(x), y=round(y))
    assert d.page == 'task'
    pump()
    assert len(d.report.turns[d.selected]) == len(work['work_turns'])
    d.tuck()
    pump()
    d.show_usage()
    pump()
    print('Work', len(d.report.turns[d.selected]), 'errors', errors)
finally:
    m.running = False
    m.window.destroy()
    e.db.close()
