"""Formatting, status and source labels shared by account and chat views."""

import time
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from codex_monitor.ui.companion import turn_status

SOURCES = {
    'user': '用户任务',
    'memory_consolidation': '记忆整理',
    'guardian_review': '自动审核',
    'subagent': '子代理',
    'composer': '输入框',
    'goal': '目标任务',
    'ambient_suggestions': '主动建议',
    'ambient_suggestion_safety': '建议安全检查',
    'chatgpt_handoff': '任务交接',
    'thread_description': '聊天描述',
    'unknown': '未知',
}
DAY = timedelta(days=1)


def percent(v):
    return f'{v:.2f}%' if isinstance(v, (int, float)) else '—'


def credits(value):
    if value is None:
        return '未提供'
    try:
        n = Decimal(str(value))
        if not n.is_finite():
            return '未提供'
        if not n:
            return '0'
        if abs(n) < Decimal('0.0001'):
            return '<0.0001' if n > 0 else '>-0.0001'
        return format(n, ',.4f').rstrip('0').rstrip('.')
    except InvalidOperation:
        return '未提供'


def full(at):
    return datetime.fromtimestamp(at).strftime('%Y-%m-%d %H:%M:%S') if at else '未提供'


def period_sum(days, start, end):
    valid = [v for k, v in days.items() if start <= k <= end]
    return sum(valid) if valid else None


def status(chat, threads=None):
    turn = next(iter(chat.get('turns', [])), {})
    if 'catalog_status' in chat:
        if chat.get('work_turns'):
            return '可见文字估算'
        return chat['catalog_status']
    for row in chat.get('turns', []):
        if row.get('active_children') or (row.get('end') is None and row.get('status') != '状态待确认'):
            current = turn_status(chat, row, threads or {}, time.time())
            if current:
                return current[1]
    return turn.get('status') or '状态待确认'


def live(chat):
    return any(
        (not t.get('end') and t.get('status') != '状态待确认') or t.get('active_children')
        for t in chat.get('turns', [])
    )
