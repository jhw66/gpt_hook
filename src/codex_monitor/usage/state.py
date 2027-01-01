"""Evidence-based state projection. Callers supply normalized source events."""

import json

TERMINAL = {"completed": "回答完毕", "failed": "执行失败", "interrupted": "已停止"}


def question_replies(blocks):
    """Read only the call IDs from the desktop's async reply envelopes."""
    tag = '<send_user_message_question_reply>'
    for block in blocks or []:
        text = block.get('text') if isinstance(block, dict) else None
        if not isinstance(text, str) or not text.lstrip().startswith(tag):
            continue
        try:
            rows, _ = json.JSONDecoder().raw_decode(text.lstrip()[len(tag) :].lstrip())
        except ValueError:
            continue
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            try:
                key = json.loads(row.get('questionItemId', ''))
            except (TypeError, ValueError):
                continue
            if (
                isinstance(key, list)
                and len(key) >= 2
                and key[0] == 'request_user_input_async'
                and isinstance(key[1], str)
            ):
                yield key[1]


def failure_status(error):
    """Classify a turn error without treating every server/tool failure as offline."""
    message = error
    if isinstance(error, dict):
        code = error.get('codex_error_info') or error.get('codexErrorInfo') or error.get('type')
        if isinstance(code, dict):
            code = next(iter(code), '')
        if str(code).replace('_', '').lower() in {
            'networkerror',
            'connectionerror',
            'responsestreamdisconnected',
            'responseconnectionfailed',
            'responsestreamdisconnectedbeforecompletion',
        }:
            return '网络错误'
        message = error.get('message', '')
    if any(
        part in str(message).lower()
        for part in (
            'stream disconnected',
            'connection reset',
            'connection timed out',
            'network is unreachable',
            'network error',
            'failed to connect',
            'error sending request for url',
            'dns error',
            '网络连接失败',
            '网络中断',
        )
    ):
        return '网络错误'
    return '执行失败'


class RuntimeState:
    def __init__(self):
        self.turn = None
        self.activities = {}
        self.tool_names = {}
        self.pending = {}
        self.status = "状态待确认"
        self.since = None
        self.last_progress = None
        self.model_at = 0
        self.retry_count = None
        self.error = None
        self.failure = None
        self.terminal = False
        self.reconnecting = False

    def apply(self, event):
        kind = event["kind"]
        at = event["time"]
        turn = event.get("turn_id")
        if self.last_progress is not None and at < self.last_progress:
            return
        if kind == "turn_started":
            self.turn = turn
            self.model_at = 0
            self.activities.clear()
            self.tool_names.clear()
            self.pending.clear()
            self.terminal = False
            self.error = None
            self.failure = None
            self.retry_count = None
            self.reconnecting = False
            self.since = at
        elif turn != self.turn or self.terminal:
            return
        if kind == "turn_completed":
            self.terminal = True
            self.retry_count = None
            self.activities.clear()
            self.tool_names.clear()
            self.pending.clear()
            self.reconnecting = False
            self.failure = None
            status = TERMINAL.get(event.get("outcome"), "状态待确认")
            self.error = event.get("error")
            if status == '执行失败':
                status = failure_status(self.error)
        else:
            item = event.get("id")
            if kind == "item_started":
                self.activities[item] = event.get("phase", "processing")
                if event.get("name"):
                    self.tool_names[item] = event["name"]
            elif kind == "item_completed":
                self.activities.pop(item, None)
                self.tool_names.pop(item, None)
                if self.pending.get(item, ('',))[0] == 'approval':
                    self.pending.pop(item, None)
            elif kind == "request_created":
                self.pending[item] = (event.get("request_type", "question"), event.get("blocking", False))
            elif kind == "request_resolved":
                self.pending.pop(item, None)
            elif kind == "questions_answered":
                for key in event['ids']:
                    self.pending.pop(key, None)
            elif kind == "network_error":
                self.error = event.get("error") or '网络错误'
                self.failure = '网络错误'
                self.reconnecting = False
            elif kind == "run_error":
                self.error = event.get("error")
                self.failure = failure_status(self.error)
                self.reconnecting = False
            elif kind == "retry_started":
                self.reconnecting = True
                self.retry_count = event.get("attempt", (self.retry_count or 0) + 1)
            elif kind == "connection_restored":
                self.retry_count = None
                self.error = None
                self.failure = None
                self.reconnecting = False
            status = self.project(kind)
        if status != self.status:
            self.status = status
            self.since = at
        self.last_progress = at

    def project(self, kind):
        if self.reconnecting:
            return "正在重连"
        if self.failure == '执行失败':
            return self.failure
        if self.error:
            return "网络中断或连接异常"
        blocked = {name for name, blocking in self.pending.values() if blocking}
        for request, label in (
            ("approval", "等待操作授权"),
            ("question", "等待用户回答"),
            ("agent", "等待子代理"),
        ):
            if request in blocked:
                return label
        phases = set(self.activities.values())
        for phase, label in (("output", "正在输出"), ("tool", "工具运行中"), ("reasoning", "正在推理")):
            if phase in phases:
                return label
        return "正在处理"

    @property
    def pending_question(self):
        return any(name == "question" for name, _ in self.pending.values())
