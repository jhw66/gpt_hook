import math

from PIL import ImageTk

from codex_monitor.ui.style import INK, LINE, MINT, NIGHT, SOFT, TRACK, VIOLET


class Preferences:
    def preferences(self):
        m = self.m
        self.settings_header()

        def tab(k):
            if not self.leave_editor():
                return
            self.disarm_power()
            self.timer_origin = None
            self.subpage = None
            self.c.yview_moveto(0)
            self.choose(settings_tab=k)

        self.tabs(75, {1: '常规', 0: '外观', 4: '工具栏', 3: '机器人', 5: '更新'}, self.settings_tab, tab)
        self.line(20, 97, 400)
        if self.settings_tab == 5:
            from codex_monitor.ui.pages.updates import update_center

            return update_center(self)
        if self.settings_tab == 4:
            return self.tool_settings()
        if self.settings_tab == 0:
            return self.appearance_settings()

        def switch(y, label, note, enabled, callback):
            self.text(20, y, label, 13, INK, True)
            self.text(20, y + 21, note, 11, SOFT, limit=308)
            self.switch_mark(358, y + 9, enabled)
            self.action(16, y - 13, 388, 51, callback)

        def toggle_motion():
            m.motion = not m.motion
            m.save()
            self.draw()

        def option(y, label, note, key, default=False):
            enabled = m.config.get(key, default)
            switch(y, label, note, enabled, lambda: self.preference(key, not enabled))

        if self.settings_tab == 3:
            return self.robot_settings()

        self.text(20, 130, '系统与启动', 15, INK, True)
        self.text(400, 130, '自动启动后在托盘运行', 11, SOFT, False, 'e')
        for y, source, label in (
            (169, 'windows', '登录 Windows 时启动'),
            (209, 'codex', '打开 Codex 时启动'),
        ):
            enabled = m.startup[source]

            def toggle(key=source):
                current = m.startup[key]
                m.startup_task(key, None if current is None else not current)
                self.draw()

            if source in m.startup_busy or enabled is None:
                self.text(20, y, label, 13, INK, True)
                self.text(
                    398,
                    y,
                    m.startup_busy.get(source, '重试'),
                    12,
                    SOFT if source in m.startup_busy else MINT,
                    False,
                    'e',
                )
                if source not in m.startup_busy:
                    self.action(16, y - 19, 388, 38, toggle)
            else:
                self.toggle(y, label, enabled, toggle)
        self.text(20, 254, '网络采集', 13, INK, True)
        self.text(20, 275, m.network.status, 11, SOFT, limit=250)
        if not m.network.active:
            self.button(285, 263, 115, '授权采集', m.network.authorize)
        option(310, '启动时自动申请网络采集', '授权后按应用记录每日流量，仅保存在本机', 'auto_network')
        self.button(20, 368, 180, '统计数据目录  ↗', lambda: self.open_path(m.root_path / 'data'))
        if self.account:
            self.button(220, 368, 180, '配置数据源  ›', m.open_sources)
        self.line(20, 398, 400)
        self.text(20, 424, '窗口与交互', 15, INK, True)
        self.preview_box()
        self.action(19, 437, 173, 106, self.preview)
        self.text(219, 458, '停靠位置', 12, SOFT)
        for x, left in [(323, True), (376, False)]:
            self.text(
                x, 458, '左侧' if left else '右侧', 13, MINT if self.left == left else SOFT, True, 'center'
            )
            self.action(x - 22, 443, 44, 30, lambda side=left: self.swap() if side != self.left else None)
        self.text(219, 503, '收放预览   ↻', 13, MINT, True)
        self.action(210, 481, 172, 40, self.preview)
        self.choices(576, '失焦后收起', 'blur_delay', {0: '立即', 160: '0.16 秒', 500: '0.5 秒'}, 160)
        option(628, '收起时显示聊天状态', '把手显示当前任务状态，悬停查看详情', 'chat_status', True)
        option(689, '把手悬停预览', '鼠标停在把手时展开聊天状态和额度卡片', 'hover_preview', True)
        self.choices(755, '把手悬停等待', 'hover_delay', {80: '0.08 秒', 160: '0.16 秒', 400: '0.4 秒'}, 160)
        y = 814
        if self.account:
            option(y, '悬浮卡显示已用额度', '关闭时显示剩余额度', 'show_used')
            option(y + 60, '重置倒计时', '关闭时显示本地重置时间', 'countdown')
            y += 120
        self.line(20, y - 10, 400)
        y = self.summary_settings(y + 24)
        self.line(20, y, 400)
        switch(y + 36, '平滑动效', '关闭后直接切换页面和停靠位置', m.motion, toggle_motion)
        self.choices(y + 104, '动画速度', 'motion_speed', {70: '快速', 100: '标准', 140: '舒缓'}, 100)
        self.choices(y + 157, '滚轮步长', 'scroll_step', {1: '小', 2: '中', 4: '大'}, 2)
        self.line(20, y + 202, 400)
        self.text(20, y + 238, '键盘操作', 14, MINT, True)
        y += 278
        for name, keys in [
            ('查找任务', 'Ctrl + F'),
            ('网络监控', 'Ctrl + N'),
            ('收起侧栏', 'Ctrl + H'),
            ('设置', 'Ctrl + ,'),
            ('调整 / 还原缩放', 'Ctrl + 滚轮 / Ctrl + 0'),
            ('左右停靠', 'Ctrl + ← / →'),
            ('切换任务页签', 'Ctrl + Tab'),
            ('返回或收起', 'Esc'),
        ]:
            y = self.metric(y, name, keys)
        return y + 20

    def robot_wardrobe(self):
        from codex_monitor.robots.sprites import OUTFITS, sprite

        m = self.m
        fleet = m.top_bar.fleet
        self.text(20, 179, '单独造型优先于默认造型。', 11, SOFT)
        if not fleet or not m.config.get('top_status', True):
            self.text(20, 236, '开启屏幕边缘机器人后可单独换装', 13, SOFT)
            return 510

        def apply(bot, key):
            fleet.set_outfit(bot, key)
            m.save()
            self.draw()

        def shuffle():
            fleet.shuffle_outfits()
            self.draw()

        def follow():
            for bot in fleet.bots:
                fleet.set_outfit(bot, 'default')
            m.config.pop('robot_outfits', None)
            m.save()
            self.draw()

        for x, label, fn, enabled in (
            (20, '重抽随机造型', shuffle, any(b.outfit == 'random' for b in fleet.bots)),
            (220, '全部跟随默认', follow, bool(m.config.get('robot_outfits'))),
        ):
            if enabled:
                self.button(x, 232, 180, label, fn, fn == follow)
            else:
                self.card(x, 215, 180, 34, '#101a2e')
                self.text(x + 90, 232, label, 12, SOFT, False, 'center')
        y = 291
        for b in sorted(fleet.bots, key=lambda b: b.number):
            img = ImageTk.PhotoImage(sprite(b.skin, round(36 * self.scale)), master=self.c)
            self.skin_images.append(img)
            self.c.create_image(39 * self.scale, y * self.scale, image=img)
            self.text(65, y, f'#{b.number}', 12, INK, True)
            current = m.config.get('robot_outfits', {}).get(str(b.number), 'default')
            self.segments(100, y, 300, OUTFITS, current, lambda key, bot=b: apply(bot, key))
            y += 56
        return y

    def preview_box(self, amount=1):
        s = self.scale
        self.c.delete('mini')

        def stroke(x, y, r, b, width, color):
            self.c.create_line(
                x * s, y * s, r * s, b * s, width=width * s, fill=color, capstyle='round', tags='mini'
            )

        stroke(65, 177, 146, 177, 93, TRACK)
        stroke(61, 222, 150, 222, 4, LINE)
        for i in range(4):
            stroke(57, 155 + i * 14, 113 - i * 7, 155 + i * 14, 4, LINE)
        x = 33 if self.left else 178
        sign = 1 if self.left else -1
        width = 6 + 48 * amount
        self.c.create_rectangle(
            x * s, 140 * s, (x + sign * width) * s, 214 * s, fill=NIGHT, outline='', tags='mini'
        )
        if amount > 0.5:
            for i in range(4):
                stroke(
                    x + sign * 7,
                    151 + i * 15,
                    x + sign * (width - 8 - i * 3),
                    151 + i * 15,
                    3,
                    MINT if i % 2 == 0 else VIOLET,
                )
        stroke(x + sign * width, 171, x + sign * width, 183, 4, MINT)
        self.c.move('mini', 0, 313 * s)

    def preview(self):
        self.animate(
            'preview', 0.82, lambda t: self.preview_box((1 + math.cos(t * math.tau)) / 2), ease=lambda t: t
        )
