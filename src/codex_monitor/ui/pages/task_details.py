import json
import time

from codex_monitor.ui.pages.account_display import SOURCES, full
from codex_monitor.ui.style import (
    AMBER,
    INK,
    MINT,
    SOFT,
    TRACK,
    VIOLET,
    amount,
    bytes_text,
    duration,
    stamp,
)


class TaskDetails:
    def cycle_section(self, step):
        if self.page == 'network':
            tabs = list(self.network_sections)
            self.network_tab(
                tabs[(tabs.index(self.net_tab if self.net_tab in tabs else 7) + step) % len(tabs)]
            )
        if self.page == 'task':
            labels = self.task_sections()
            self.select_section(labels[(labels.index(self.section) + step) % len(labels)])
        return 'break'

    def task_sections(self):
        return ['概览', '轮次'] if self.estimates else ['概览', '轮次', '代理', '工具', '时间线']

    def select_section(self, label):
        self.prioritize_motion()
        self.section = label
        self.offset = 0
        self.c.yview_moveto(0)
        self.draw()

    def select_turn(self, ident):
        self.active_turn = ident
        self.select_section('概览')

    def task(self):
        r = self.report
        y = self.chat_header(self.selected[0], True)
        if self.selected not in r.groups:
            return self.paragraph(y, '本机暂无此聊天的轮次记录。')
        group = r.groups[self.selected]
        owner = self.selected[0]
        chat = r.threads.get(owner, {})
        rows = chat.get('work_turns' if self.estimates else 'turns', [])
        ids = r.turns[self.selected]
        turns = [t for t in rows if t['id'] in ids]
        turn = next((t for t in turns if t['id'] == self.active_turn), turns[0] if turns else {})
        if self.selected[1]:
            y = self.paragraph(y, r.titles[self.selected], INK)
        number = ('≈' if self.estimates else '') + f'{group.total:,}'
        self.text(20, y + 17, number, min(25, 385 // len(number)), MINT, True, mono=True)
        self.text(
            400, y + 17, '所选期间 · ' + ('估算 token' if self.estimates else 'token'), 12, SOFT, False, 'e'
        )
        y = self.metric(
            y + 50,
            '可见提问 / 回复 ≈' if self.estimates else '期间输入 / 输出',
            f'{group.incoming:,}  /  {group.outgoing:,}',
        )
        if not self.m.config.get('watch'):
            self.text(20, y, '数据目录 ↗', 12, MINT, True)
            self.action(15, y - 13, 120, 26, self.data_folder)
            self.text(400, y, f'{len(group.records)} 条来源记录   ›', 12, MINT, True, 'e')
            self.action(192, y - 13, 213, 26, lambda: self.navigate('records', self.selected))
            y += 38
        else:
            y += 10
        labels = self.task_sections()
        for i, label in enumerate(labels):
            x = 49 + i * 79
            active = self.section == label
            self.text(x, y, label, 13, MINT if active else SOFT, True, 'center')
            if active:
                self.indicator(('task', y), x, y + 15)
            self.action(x - 33, y - 14, 66, 32, lambda name=label: self.select_section(name))
        self.anchor_tabs(y)
        y += 42
        if not turn:
            return self.paragraph(y, '此任务仅保留用量记录，可从上方来源查看调用明细。')
        if self.section == '轮次':
            for row in turns[self.offset : self.offset + 20]:
                self.text(20, y, stamp(row.get('start')), 13, INK, True)
                self.text(400, y, row.get('status', '—') + '   ›', 12, MINT, False, 'e', limit=220)
                self.text(
                    20,
                    y + 23,
                    f"输入 {amount(row.get('input'))}    输出 {amount(row.get('output'))}    耗时 {duration(row.get('elapsed'))}",
                    11,
                    SOFT,
                )
                self.action(15, y - 12, 390, 51, lambda k=row['id']: self.select_turn(k))
                y += 56
            return self.pager(y, len(turns))
        self.text(20, y, '本轮  ·  ' + stamp(turn.get('start')), 12, VIOLET, True)
        self.text(400, y, '切换轮次  ›', 12, MINT, False, 'e')
        self.action(275, y - 15, 128, 30, lambda: self.select_section('轮次'))
        y += 27
        if self.section == '代理':
            return self.agents(turn, y)
        if self.section in ('工具', '时间线'):
            return self.timeline(turn, y)
        status = turn.get('status', '—')
        run = chat.get('runtime', {})
        if run.get('turn') == turn['id'] and not turn.get('end') and status != '状态待确认':
            status = run.get('status', status)
            if run.get('since'):
                status += '  ' + duration(time.time() - run['since'])
            if run.get('tool_names'):
                status += ' · ' + ', '.join(run['tool_names'].values())
            if run.get('reconnecting') and run.get('retry_count'):
                status += (
                    f" · {run['retry_count']}/{run['retry_limit']}"
                    if run.get('retry_limit')
                    else f" · 第 {run['retry_count']} 次重连"
                )
            if run.get('error'):
                status += ' · ' + str(run['error'])
            for request, blocking in set(map(tuple, run.get('pending', {}).values())):
                if request == 'question' and '等待用户回答' not in status:
                    status += ' · 等待用户回答' if blocking else ' · 有问题待答'
                if request == 'approval' and '等待操作授权' not in status:
                    status += ' · 等待操作授权'
            if turn.get('progress') and time.time() - turn['progress'] > 30:
                status += ' · 暂无新进展'
        if turn.get('active_children'):
            status += f" · {turn['active_children']} 个运行中子任务"
        if turn.get('uncertain_children'):
            status += ' · 子任务状态待确认'
        y = self.paragraph(y, status, MINT) + 10
        y = self.metric(
            y,
            '可见提问 / 回复 ≈' if self.estimates else '本轮输入 / 输出',
            amount(turn.get('input')) + '  /  ' + amount(turn.get('output')),
        )
        y = self.metric(y, '观察耗时' if self.estimates else '整轮耗时', duration(turn.get('elapsed')))
        if self.estimates:
            return self.paragraph(y, 'Work 仅按可见文字估算。耗时来自网页观察或历史提问与回复的时间差。')
        incoming, cached = turn.get('input'), turn.get('cached')
        ratio = f'  ·  {cached / incoming:.1%}' if incoming and cached is not None else ''
        y = self.metric(y, '缓存输入 / 命中率', amount(cached) + ratio)
        y = self.metric(y, '推理输出', amount(turn.get('reasoning')))
        y = self.metric(y, '模型调用', str(len(turn.get('calls', []))) + ' 次')
        for key, label in [('body_speed', '正文速度'), ('throughput', '整轮有效吞吐')]:
            rate = turn.get(key)
            y = self.metric(y, label, f'{rate:.2f} token/s' if rate is not None else '数据不足')
        y = self.metric(y, '推理速度（估算）', '数据不足')
        y = self.metric(
            y, '首 token 延迟', f"{turn['ttft'] / 1000:.3f} 秒" if turn.get('ttft') is not None else '—'
        )
        y = self.metric(
            y, '工具占用 / 未归类', duration(turn.get('tool_time')) + '  /  ' + duration(turn.get('unknown'))
        )
        y = self.metric(y, '最后进展', full(turn.get('progress')))
        y += 23
        self.text(20, y, '采集状态', 15, INK, True)
        y += 35
        checks = [
            ('响应用量', turn.get('quality')),
            ('阶段记录', turn.get('stage_quality')),
            ('会话日志', self.m.engine.health),
            ('网络监测', self.m.network.status),
        ]
        for label, value in checks:
            if not value:
                continue
            self.text(20, y, label, 12, SOFT)
            self.text(400, y, value, 12, INK, False, 'e', limit=301)
            y += 30
        self.text(20, y, '推理、传输和排队耗时需要成对的时间记录。', 11, SOFT)
        y += 44
        self.line(20, y - 24, 400)
        self.text(20, y, '进程流量', 15, INK, True)

        net = self.m.network
        flow = self.m.flow_snapshot(turn)
        if isinstance(flow, dict):
            since = time.strftime('%H:%M:%S', time.localtime(flow['since']))
            label = '部分采集' if flow['partial'] else '已覆盖本轮'
            self.text(400, y, label + '  ·  自 ' + since, 11, AMBER if flow['partial'] else MINT, False, 'e')
        for i, (direction, rate) in enumerate((('↑  上传', net.sent_rate), ('↓  下载', net.received_rate))):
            x = 20 + 194 * i
            self.card(x, y + 23, 186, 99, '#101a2e')
            self.text(x + 14, y + 44, direction, 12, VIOLET if not i else MINT, True)
            self.text(x + 172, y + 44, '实时', 11, SOFT, False, 'e')
            self.text(
                x + 14,
                y + 70,
                bytes_text(rate) + '/s' if rate is not None else '未采集',
                17,
                INK,
                True,
                limit=160,
            )
            if isinstance(flow, dict):
                self.text(x + 14, y + 102, '本轮  ' + bytes_text(flow['exclusive'][i]), 12, SOFT, limit=160)
        y += 145
        if not isinstance(flow, dict):
            return self.paragraph(y, flow or '暂无可配对的本轮流量')
        up, down = flow['shared']
        if up or down:
            y = self.metric(y, '共享流量（另计）', '↑ ' + bytes_text(up) + '   ↓ ' + bytes_text(down))
        return self.paragraph(y, '可能包含后台通信' + ('  ·  历史流量补录中' if net.backlog else ''))

    def agents(self, turn, y):
        from codex_monitor.intervals import union

        rows = turn.get('agent_turns', [])
        calls = turn.get('calls', [])
        ids = dict.fromkeys(a['thread'] for a in rows + calls)
        for ident in ids:
            meta = self.report.threads.get(ident, {}).get('meta', {})
            name = (
                '主代理'
                if ident == self.selected[0]
                else meta.get('agent_nickname') or meta.get('agent_role') or '子代理'
            )
            self.text(20, y, name + '   ·   ' + ident[:12], 13, INK, True, limit=376)
            owned = [c for c in calls if c['thread'] == ident]
            own_turns = [t for t in rows if t['thread'] == ident]
            status = own_turns[0]['status'] if own_turns else '归属待确认'
            elapsed = sum(max(0, (t['end'] or time.time()) - t['start']) for t in own_turns if t.get('start'))
            y = self.metric(y + 27, status, duration(elapsed) if own_turns else '—')
            for field, label in [
                ('input_tokens', '输入'),
                ('output_tokens', '输出'),
                ('cached_input_tokens', '缓存'),
                ('reasoning_output_tokens', '推理'),
            ]:
                values = [c['usage'].get(field) for c in owned]
                y = self.metric(y, label, amount(sum(values)) if values and None not in values else '—')
            tools = [i for i in turn.get('tools', []) if i['thread'] == ident]
            y = self.metric(y, '工具占用', duration(union([(i['start'], i['end']) for i in tools])))
            body = [
                i
                for i in turn.get('all_items', [])
                if i['thread'] == ident
                and i['kind'] == 'AgentMessage'
                and i.get('phase') in ('final_answer', 'partial_answer')
            ]
            span = union([(i['start'], i['end']) for i in body])
            speed = (
                sum(i['tokens'] for i in body) / span
                if span
                and all(
                    i.get('tokens') is not None and i['start'] is not None and i['end'] is not None
                    for i in body
                )
                else None
            )
            y = self.metric(y, '正文速度', f'{speed:.2f} token/s' if speed is not None else '数据不足')
            y = self.metric(y, '最后进展', stamp(max((t.get('progress') or 0 for t in own_turns), default=0)))
            for field, label in [
                ('agent_role', '角色'),
                ('thread_source', '来源'),
                ('parent_thread_id', '父对话'),
                ('forked_from_id', '分叉来源'),
                ('attached_thread', '侧边聊天'),
            ]:
                if meta.get(field) is not None:
                    value = str(meta[field])
                    y = self.paragraph(
                        y, label + '   ' + (SOURCES.get(value, value) if field == 'thread_source' else value)
                    )
            if self.m.config.get('watch'):
                owned = []
            for i, call in enumerate(owned, 1):
                self.text(
                    20,
                    y + 10,
                    f"{i}   {call.get('model') or '模型调用'}   ·   {call.get('effort') or '—'}   ›",
                    12,
                    MINT,
                )
                self.action(18, y - 3, 381, 27, lambda c=call: self.open_record(c))
                y += 29
            y += 22
        return y if ids else self.paragraph(y, '本轮尚无代理记录。')

    def timeline(self, turn, y):
        items = turn.get('tools' if self.section == '工具' else 'all_items', [])
        if not items:
            return self.paragraph(y, '本轮尚无相关阶段记录。')
        span = max(0.001, turn.get('elapsed') or 0)
        origin = turn.get('start') or 0
        names = {
            'AgentMessage': '回复',
            'UserMessage': '提问',
            'Reasoning': '推理',
            'CommandExecution': '命令',
            'McpToolCall': '工具',
            'FileChange': '文件修改',
            'WebSearch': '搜索',
            'Extension': '扩展调用',
            'Plan': '计划',
            'CollabAgentToolCall': '代理协作',
            'ImageView': '查看图片',
        }
        for item in items[self.offset : self.offset + 20]:
            a, b = item.get('start'), item.get('end')
            kind = item['kind']
            name = item.get('name')
            label = name if name and name != kind else names.get(kind, kind)
            source = '主代理' if item['thread'] == self.selected[0] else item['thread'][:8]
            self.text(20, y, source + '  ·  ' + label, 12, INK, limit=293)
            self.line(22, y + 18, 398, TRACK, 4)
            if a is not None and b is not None and b >= a:
                x = 22 + 375 * max(0, min(1, (a - origin) / span))
                end = 22 + 375 * max(0, min(1, (b - origin) / span))
                self.line(x, y + 18, max(x + 0.5, end), VIOLET if kind == 'Reasoning' else MINT, 5)
                self.text(400, y, f'{b - a:.2f} s', 11, SOFT, False, 'e')
            else:
                self.text(400, y, '未配对', 11, SOFT, False, 'e')
            y += 46
        return self.pager(y, len(items))

    def data_folder(self):
        path = self.m.root_path / 'data'
        self.open_path(path / 'work-sync' if self.estimates else path)

    def open_record(self, call):
        self.current_record = call
        self.navigate('record', self.selected)

    def record(self):
        call = self.current_record
        self.title('调用明细', 'Work 同步快照' if self.estimates else 'monitor.sqlite3   /   calls')
        self.text(400, 60, '复制记录', 12, MINT, False, 'e')
        payload = json.dumps(call, ensure_ascii=False, indent=2, default=str)
        self.action(300, 42, 105, 32, lambda: self.copy_value(payload))
        return self.paragraph(105, payload, INK)
