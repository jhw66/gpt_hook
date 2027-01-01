import time
from pathlib import Path
from tkinter import filedialog, messagebox

from codex_monitor import __version__
from codex_monitor.ui.style import INK, MINT, SOFT, TRACK
from codex_monitor.updates.service import MODES

LABELS = {
    'idle': '版本信息',
    'checking': '检查更新中…',
    'available': '有可用更新',
    'loading': '正在下载',
    'paused': '下载已暂停',
    'ready': '已验证，等待安装',
    'cleaning': '正在清理…',
    'error': '更新未完成',
}
HINTS = {
    'manual': '仅在你点击检查时连接 GitHub。',
    'ask': '后台检查，有新版本时由你决定下载和安装。',
    'auto': '发现更新后自动下载，安装前等待你的确认。',
    'exit': '自动下载并在退出刻度时安装。收起侧栏不会安装。',
}
COMPONENTS = {
    'core': '主程序',
    'python': 'Python 环境',
    'dotnet': '.NET 环境',
    'launcher': '启动器',
    'collector': '采集器',
    'work': 'Work 扩展',
    'docs': '文档',
}


def update_center(view):
    u = view.m.updates

    def local_update():
        view.modal = True
        try:
            selected = filedialog.askdirectory(
                parent=view.panel, title='选择包含 update.json 和签名的发布目录', mustexist=True
            )
        finally:
            view.modal = False
            view.c.focus_set()
        if selected:
            u.check(local=Path(selected))

    def install(rollback=False):
        prompt = (
            '回退至上一版本并重启刻度？仅允许兼容当前数据的版本。'
            if rollback
            else '安装更新并重启刻度？Codex 将继续运行。'
        )
        if messagebox.askokcancel('刻度 · 更新', prompt, parent=view.panel):
            if u.launch(rollback):
                view.m.exit(install=False)
            else:
                view.draw()

    view.card(18, 117, 384, 93, '#101a2e')
    view.text(
        34,
        145,
        '准备本地更新' if u.state == 'loading' and u.transfer.local is not None else LABELS[u.state],
        16,
        INK,
        True,
    )
    view.text(34, 182, '当前版本  v' + __version__ + '   ·   Windows x64', 11, SOFT)
    if u.enabled and u.state in ('idle', 'available', 'error'):
        view.pill(272, 144, 112, '本地更新', local_update)
        view.pill(272, 182, 112, '检查更新', u.check, True)
    y = 232
    if u.state == 'loading' and u.transfer.local is not None:
        view.text(20, y + 10, '正在校验和准备本地文件…', 12, SOFT)
        y += 30
    if u.message:
        y = view.paragraph(y, u.message)
    if u.feed:
        local = u.transfer.local is not None
        if local:
            y = view.paragraph(y, '本地签名包 · 请保留所选目录直到准备完成。')
        view.text(20, y + 12, 'v' + u.feed['version'], 16, MINT, True)
        done, total, full = u.values
        view.text(
            400,
            y + 12,
            ('完整包' if full else '增量包') + f'  {total / 1048576:.2f} MB',
            12,
            SOFT,
            False,
            'e',
        )
        y = view.paragraph(y + 37, ' · '.join(COMPONENTS[g] for g in sorted(u.transfer.changed)))
        if u.state in ('loading', 'ready', 'paused'):
            ratio = min(1, done / max(1, total))
            view.line(20, y + 8, 400, TRACK, 5)
            if ratio:
                view.line(20, y + 8, 20 + 380 * ratio, MINT, 5)
            view.text(20, y + 31, f'{done / 1048576:.2f} / {total / 1048576:.2f} MB    {ratio:.0%}', 11, SOFT)
            y += 56

        def defer():
            u.install_on_exit = not u.install_on_exit
            view.draw()

        choices = {
            'available': [
                ('准备安装' if local else '下载更新', u.download),
                ('稍后提醒', lambda: u.preference('update_later', time.time() + 86400)),
                ('跳过此版本', lambda: u.preference('update_skip', u.feed['version'])),
            ],
            'loading': [('暂停', lambda: setattr(u.transfer, 'control', 'pause')), ('取消下载', u.cancel)],
            'paused': [('继续下载', u.download), ('取消下载', u.cancel)],
            'error': [('重新准备' if local else '重新下载', u.download), ('清除缓存', u.cancel)],
            'ready': [
                ('安装并重启', install),
                ('取消预约' if u.install_on_exit else '退出时安装', defer),
                ('取消更新', u.cancel),
            ],
        }.get(u.state, [])
        for i, (text, action) in enumerate(choices):
            view.pill(20 + i * 130, y + 22, 118, text, action, i == 0)
        y += 58
        if u.install_on_exit:
            y = view.paragraph(y, '已预约退出时安装，下次打开刻度时验证。', MINT)
        view.text(20, y + 14, '本次更新', 13, INK, True)
        y = view.paragraph(y + 38, u.feed['notes'] or '维护更新')
    view.line(20, y + 6, 400)
    view.text(20, y + 39, '更新方式', 14, INK, True)
    for i, (mode, label) in enumerate(MODES.items()):
        view.pill(
            20 + i * 97, y + 81, 89, label, lambda k=mode: u.preference('update_mode', k), u.mode == mode
        )
    y = view.paragraph(y + 111, HINTS[u.mode])
    if u.m.config.get('update_skip') or u.m.config.get('update_later', 0) > time.time():

        def reset():
            u.preference('update_skip', None)
            u.preference('update_later', 0)
            u.next_check = 0

        view.pill(20, y + 22, 140, '恢复更新提醒', reset)
        y += 56
    view.line(20, y + 10, 400)
    view.text(20, y + 42, '安装与恢复', 14, INK, True)
    y = view.paragraph(y + 66, u.history or '安装前自动备份。启动验证失败时恢复原版本。')
    if u.enabled and u.previous.exists() and u.state in ('idle', 'available', 'error'):
        view.pill(20, y + 24, 152, '回退到上一版本', lambda: install(True))
        y += 56
    return y + 24
