"""Small, passive chat indicators for the existing edge handle."""

from dataclasses import dataclass

from PIL import Image, ImageDraw

from codex_monitor.ui.style import AMBER, SOFT

# The order doubles as notification priority. Keep semantic colors independent
# of the user's accent, so errors never look like successful completions.
FACES = {
    'approval': ('待授权', AMBER),
    'question': ('待回答', AMBER),
    'offline': ('网络错误', '#ff925c'),
    'failed': ('运行错误', '#ff787c'),
    'retry': ('重连中', '#ff925c'),
    'done': ('已完成', '#53e5a3'),
    'stopped': ('已停止', SOFT),
    'busy': ('运行中', '#69b3ff'),
    'idle': ('空闲', SOFT),
}
PRIORITY = {face: index for index, face in enumerate(FACES)}


@dataclass(frozen=True)
class Notice:
    thread: str
    turn: str
    title: str
    face: str
    detail: str


def live_status(runtime):
    status = runtime.get('status', '正在处理')
    pending = set(map(tuple, runtime.get('pending', {}).values()))
    if ('approval', True) in pending or status == '等待操作授权':
        return 'approval', '等待操作授权'
    if ('question', True) in pending or status == '等待用户回答':
        return 'question', '等待用户回答'
    if status in ('网络中断或连接异常', '网络错误'):
        return 'offline', '网络错误'
    if status == '执行失败':
        return 'failed', '运行错误'
    if status == '正在重连':
        count, limit = runtime.get('retry_count'), runtime.get('retry_limit')
        return 'retry', f'正在重连 {count}/{limit}' if count and limit else '正在重连'
    if ('question', False) in pending:
        return 'question', '有问题待答 · 仍在运行'
    return 'busy', status


def turn_status(chat, turn, threads, now):
    """A running child keeps its parent visible but never adds another chat."""
    active = []
    if turn.get('end') is None and turn.get('status') != '状态待确认':
        runtime = chat.get('runtime', {})
        active.append(
            live_status(
                runtime if runtime.get('turn') == turn['id'] else {'status': turn.get('status') or '正在处理'}
            )
        )
    if turn.get('active_children'):
        active.append(('busy', '子任务运行中'))
        for child in turn.get('agent_turns', []):
            if (
                child['thread'] == turn['thread']
                or child.get('end') is not None
                or child.get('status') == '状态待确认'
            ):
                continue
            runtime = threads.get(child['thread'], {}).get('runtime', {})
            if runtime.get('turn') == child['id']:
                face, detail = live_status(runtime)
                if face != 'busy':
                    active.append((face, '子任务 · ' + detail))
    if active:
        return min(active, key=lambda item: PRIORITY[item[0]])
    end = turn.get('task_end') or turn.get('end')
    if not end:
        return None
    age = now - end
    if age < 0:
        return None
    status = turn.get('status')
    if status in ('执行失败', '网络错误') and age < 45:
        return live_status({'status': status})
    if status == '已停止' and age < 8:
        return 'stopped', '运行已停止'
    if status == '回答完毕' and age < 12 and not turn.get('uncertain_children'):
        return 'done', '运行完成'


def notice_turns(threads, now):
    """Include older roots only while their children are still working."""
    for tid, chat in threads.items():
        # Engine publishes turns newest first. Older roots may still own live children.
        latest = True
        for turn in chat.get('turns', []):
            if turn['root'] != turn['id']:
                continue
            if not latest and not turn.get('active_children'):
                continue
            latest = False
            status = turn_status(chat, turn, threads, now)
            if not status:
                continue
            face, detail = status
            notice = Notice(tid, turn['id'], chat.get('title') or '新对话', face, detail)
            yield notice, turn


def notices(threads, now):
    """Show at most one notice per chat on the narrow edge handle."""
    result = []
    seen = set()
    for notice, turn in notice_turns(threads, now):
        if notice.thread in seen:
            continue
        seen.add(notice.thread)
        result.append((PRIORITY[notice.face], -(turn.get('end') or turn.get('start') or 0), notice))
    result.sort(key=lambda row: row[:2])
    return [row[2] for row in result]


def robot(face, ink, base, size, *, transparent=False):
    """Draw an antenna and expression at 4x resolution, then antialias."""
    image = Image.new('RGBA', (88, 88)) if transparent else Image.new('RGB', (88, 88), base)
    d = ImageDraw.Draw(image)
    d.line((44, 10, 44, 26), fill=ink, width=6)
    d.ellipse((37, 2, 51, 16), fill=ink)
    d.rounded_rectangle((6, 22, 82, 80), radius=18, fill=ink)
    d.rounded_rectangle((0, 41, 87, 61), radius=5, fill=ink)

    def stroke(*points):
        d.line(points, fill=base, width=7, joint='curve')

    if face == 'question':
        d.arc((30, 30, 57, 53), 170, 460, fill=base, width=7)
        stroke(44, 49, 44, 58)
        d.ellipse((39, 63, 49, 73), fill=base)
    elif face == 'approval':
        d.rounded_rectangle((32, 31, 56, 61), radius=11, outline=base, width=6)
        d.rounded_rectangle((24, 45, 64, 70), radius=5, fill=base)
        d.ellipse((40, 53, 48, 62), fill=ink)
    elif face == 'offline':
        for y, r in ((34, 31), (47, 19)):
            d.arc((44 - r, y, 44 + r, y + 2 * r), 222, 318, fill=base, width=7)
        d.ellipse((39, 63, 49, 73), fill=base)
        stroke(65, 31, 23, 73)
    elif face == 'retry':
        d.arc((24, 33, 63, 70), 5, 297, fill=base, width=7)
        d.polygon((64, 29, 64, 48, 45, 44), fill=base)
    else:
        for x in (28, 60):
            if face == 'failed':
                stroke(x - 7, 37, x + 7, 53)
                stroke(x + 7, 37, x - 7, 53)
            elif face == 'done':
                stroke(x - 8, 49, x, 40, x + 8, 49)
            elif face == 'idle':
                stroke(x - 8, 44, x, 49, x + 8, 44)
            elif face == 'stopped':
                stroke(x - 8, 50, x + 8, 50)
            else:
                d.rounded_rectangle((x - 5, 36, x + 5, 54), radius=5, fill=base)
        if face == 'done':
            stroke(32, 59, 44, 67, 56, 59)
        elif face == 'failed':
            stroke(34, 68, 44, 62, 54, 68)
        elif face == 'idle':
            d.ellipse((40, 60, 48, 68), fill=base)
        else:
            stroke(36, 64, 52, 64)
    return image.resize((size, size), Image.Resampling.LANCZOS)
