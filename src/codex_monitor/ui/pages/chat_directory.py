"""Chat directory filters, ranking, pinned conversations and details."""

from datetime import date, datetime

from codex_monitor.ui.pages.account_display import credits, full, live, percent, status
from codex_monitor.ui.style import (
    INK,
    MINT,
    NIGHT,
    SOFT,
    TRACK,
    VIOLET,
    amount,
    compact,
    stamp,
)
from codex_monitor.usage.account import FIVE, WEEK

STATE = {'available': '完整', 'partial': '部分统计', 'unavailable': '暂不可用'}


class ChatDirectory:
    def open_local(self, work, tid=None, turn_id=None):
        locked = self.m.config.get('watch')
        if locked and tid != locked:
            self.navigate('detail', locked)
            return
        self.estimates = work
        self.by_turn = False
        self.period = '全部'
        self.day = date.today()
        self.by_usage = tid is None
        self.searching = False
        if self.query.get():
            self.query.set('')
        self.refresh(True)
        if turn_id is not None and turn_id not in self.report.turns.get((tid, None), {}):
            # A failed/stopped turn may have ended before any usage was logged.
            self.navigate('detail', tid)
        elif tid is not None:
            self.navigate('task', (tid, None))
            if turn_id is not None:
                self.select_turn(turn_id)
        else:
            self.navigate('home')

    def directory(self):
        self.header('全部对话')
        chats = self.report.threads
        keys = [k for k, t in chats.items() if t.get('desktop')]
        if not keys:
            keys = [k for k, t in chats.items() if 'catalog_status' in t or t.get('turns')]
        ranking = self.account_frame[0].get('rank', {})
        quota = {3: FIVE, 4: WEEK}.get(self.dir_order)
        if quota:
            keys = list(dict.fromkeys([*keys, *ranking]))
            chats = {k: chats.get(k, {}) for k in keys}
        work = {k for k in keys if 'catalog_status' in chats[k]}
        self.card(20, 115, 380, 40)
        s = self.scale
        self.c.create_oval(34 * s, 127 * s, 46 * s, 139 * s, outline=SOFT, width=1.6 * s)
        self.c.create_line(45 * s, 138 * s, 50 * s, 143 * s, fill=SOFT, width=1.6 * s)
        self.dir_entry.configure(font=self.font(13))
        self.c.create_window(60 * s, 135 * s, window=self.dir_entry, anchor='w', width=247 * s, height=26 * s)
        self.dir_entry.lift()
        self.text(386, 135, '清空 ×' if self.dir_query.get() else '搜索标题', 12, MINT, True, 'e')
        self.action(
            311,
            115,
            89,
            40,
            lambda: self.dir_query.set('') if self.dir_query.get() else self.dir_entry.focus_set(),
        )
        counts = {0: f'全部 {len(keys)}', 1: f'Codex {len(keys) - len(work)}', 2: f'Work {len(work)}'}
        # The matching count remains visible below the filters.
        for i, title in counts.items():
            if self.font(12, True).measure(title) > 70 * self.scale:
                counts[i] = title.split()[0]
        self.segments(
            20,
            185,
            380,
            {**counts, 3: '运行中', 4: '有实测'},
            self.dir_filter,
            lambda k: self.choose(dir_filter=k),
        )
        compact_labels = self.scale < 0.9
        self.segments(
            20,
            232,
            380,
            {
                0: '最近活动',
                1: '创建时间',
                2: '本机用量' if compact_labels else '本地 Token',
                3: '5h 额度' if compact_labels else '5 小时额度',
                4: '每周额度',
            },
            self.dir_order,
            lambda k: self.choose(dir_order=k),
        )
        q = self.dir_query.get().strip().casefold()

        def include(k):
            if q and q not in (chats[k].get('title') or k).casefold():
                return False
            if self.dir_filter == 1:
                return k not in work
            if self.dir_filter == 2:
                return k in work
            if self.dir_filter == 3:
                return live(chats[k])
            if self.dir_filter == 4:
                return k in self.local_totals
            return True

        def order(k):
            if self.dir_order == 1:
                return chats[k].get('created') or 0
            if self.dir_order == 2:
                return self.local_totals.get(k, -1)
            if quota:
                v = ranking.get(k, {}).get(quota)
                return v if v is not None else -1
            return chats[k].get('last') or 0

        self.found = sorted(filter(include, keys), key=order, reverse=True)
        self.offset = min(self.offset, max(0, (len(self.found) - 1) // 20 * 20))
        hint = (
            '历史消耗由高到低 · 不代表当前已用额度'
            if quota
            else '本机用量由高到低'
            if self.dir_order == 2
            else '按时间从新到旧'
        )
        self.text(20, 277, hint, 11, SOFT, limit=286)
        self.text(400, 277, f'{len(self.found)} 个对话', 12, MINT, True, 'e')
        self.line(20, 297, 400)
        y = 323
        for tid in self.found[self.offset : self.offset + 20]:
            chat = chats[tid]
            self.text(20, y, chat.get('title') or tid, 13, INK, True, limit=248)
            self.text(
                400,
                y,
                status(chat, self.report.threads),
                11,
                MINT if live(chat) else SOFT,
                False,
                'e',
                limit=118,
            )
            note = 'Work' if tid in work else 'Codex'
            if quota:
                note += '  ·  历史消耗  ' + percent(ranking.get(tid, {}).get(quota))
            elif tid in self.local_totals:
                note += '  ' + compact(self.local_totals[tid])
            elif chat.get('work_turns'):
                note += f"  {len(chat['work_turns'])} 轮估算"
            at = chat.get('created' if self.dir_order == 1 else 'last')
            date_label = full(at)
            if self.font(11).measure(note + '    ' + date_label) > 380 * s:
                date_label = stamp(at)
            self.text(20, y + 23, note, 11, VIOLET)
            self.text(400, y + 23, date_label, 11, SOFT, False, 'e')
            self.action(15, y - 15, 390, 55, lambda k=tid: self.navigate('detail', k))
            y += 61
        if not self.found:
            reason = getattr(self.m.engine, 'empty_reason', '')
            if not keys and not q and isinstance(reason, str) and reason:
                self.button(20, y + 60, 180, '检查数据源', self.m.open_sources, True)
                self.text(20, y, reason, 13, SOFT, limit=380)
                return y + 105
            return self.paragraph(y, '没有匹配的对话。')
        return self.pager(y, len(self.found))

    def watch(self, key):
        self.m.config['watch'] = key
        self.m.save()
        self.draw()
        self.feedback('已锁定此聊天' if key else '已解除锁定')

    def chat_header(self, tid, task=False):
        chat = self.report.threads.get(tid, {})
        work = 'catalog_status' in chat
        locked = self.m.config.get('watch') == tid
        s = self.scale
        self.text(20, 31, '任务详情' if task else '聊天详情', 19, INK, True)
        self.card(253, 12, 147, 37, MINT if locked else TRACK, 12)
        color = NIGHT if locked else INK
        # Lock body and shackle are drawn at the current DPI, without emoji fallback.
        self.card(267, 28, 16, 12, color, 3)
        x = 270 if locked else 277
        self.c.create_arc(
            x * s, 20 * s, (x + 10) * s, 35 * s, start=0, extent=180, style='arc', outline=color, width=2 * s
        )
        self.text(295, 31, '已锁定 · 解锁' if locked else '锁定此聊天', 12, color, True)
        self.action(248, 9, 157, 43, lambda: self.watch(None if locked else tid))
        bottom = self.wrapped_label(20, 59, 376, chat.get('title') or tid, 14, INK, True)
        shift = max(0, bottom - 81)
        self.text(
            20,
            94 + shift,
            full(chat.get('last')) + '   ·   ' + status(chat, self.report.threads),
            11,
            SOFT,
            limit=380,
        )

        def switch(local):
            if local == task:
                return
            if local:
                self.open_local(work, tid)
            else:
                self.navigate('detail', tid)

        self.segments(
            20,
            134 + shift,
            380,
            {False: '聊天详情', True: '可见文字与轮次' if work else '本机轮次与代理'},
            task,
            switch,
        )
        return 184 + shift

    def detail(self):
        tid = self.selected
        chat = self.report.threads.get(tid, {})
        work = 'catalog_status' in chat
        y = self.chat_header(tid)
        if work:
            rows = chat.get('work_turns', [])
            y = self.metric(y, '实际输入 / 缓存输入', '未提供')
            y = self.metric(y, '实际输出 / 推理输出', '未提供')
            y = self.metric(y, '文字快照', f'{len(rows)} 轮' if rows else '尚未同步')
            if rows:
                for field, label in [
                    ('input', '可见提问'),
                    ('output', '可见回复'),
                    ('total', '可见文字合计'),
                ]:
                    fields = ('input', 'output') if field == 'total' else (field,)
                    counts = [r[f] for r in rows for f in fields if r.get(f) is not None]
                    value = (
                        '≈'
                        + amount(sum(counts))
                        + (' · 部分' if len(counts) < len(rows) * len(fields) else '')
                        if counts
                        else '未提供'
                    )
                    y = self.metric(y, label, value, VIOLET)
            y = self.paragraph(y, '可见文字为估算，不含隐藏上下文和内部推理。产品分类只覆盖账户层面。')
            if not self.m.config.get('watch'):
                self.text(20, y + 9, '查看产品消耗  ›', 12, MINT, True)
                self.action(16, y - 8, 198, 34, self.to_products)
                y += 50
        else:
            y = self.metric(y, '本机记录 Token', amount(self.local_totals.get(tid)))
        return self.plan_detail(y, tid)

    def to_products(self):
        self.analysis_mode = 1
        self.navigate('analysis')

    def plan_detail(self, y, tid):
        row = self.account_frame[0].get('rank', {}).get(tid)
        self.line(20, y, 400)
        self.text(20, y + 30, '聊天累计消耗', 15, INK, True)
        if not row:
            return self.paragraph(y + 58, '未取得此聊天的服务器统计。')
        y += 62
        y = self.metric(y, '数据状态', STATE.get(row['data_status'], '未提供'))
        y = self.metric(y, '5 小时 / 每周', percent(row[FIVE]) + '   /   ' + percent(row[WEEK]))
        y = self.metric(y, '关联子代理', str(row['children']))
        y = self.metric(
            y,
            '消耗来源',
            {'included_plan': '套餐内', 'unknown': '未知'}.get(
                row['usage_source'], row['usage_source'] or '未提供'
            ),
        )
        if row.get('as_of'):
            y = self.metric(y, '统计截止', full(datetime.fromisoformat(row['as_of']).timestamp()))
        if row.get('balance_usage_credits') is not None:
            y = self.metric(y, '额外积分消耗', credits(row['balance_usage_credits']))
        for g in row['groups']:
            y = self.paragraph(
                y, '  ·  '.join(str(g[k] or '—') for k in ('model', 'reasoning_effort', 'speed')), VIOLET
            )
            y = self.metric(y, '5 小时 / 每周', percent(g[FIVE]) + '   /   ' + percent(g[WEEK]))
        return y + 10
