"""On-demand animation samples, isolated from real chat state."""

import time

from PIL import ImageTk

from codex_monitor.robots.activities import TIMES, TRAVEL, group_pose, march_offset
from codex_monitor.robots.duos import DURATIONS, TOGETHER, chase_offset, duo_pose
from codex_monitor.robots.fleet import JUMP_SECONDS, vault
from codex_monitor.robots.poses import cheer_pose, jump_pose
from codex_monitor.robots.sprites import SKINS, shared_prop, sprite
from codex_monitor.ui.style import INK, LINE, MINT, SOFT

SAMPLES = {
    'ripple': ('波浪欢呼', '从队伍一端依次蹲下、举手，传递两轮欢呼。'),
    'relay': ('星光接力', '依次捧起星星，让星光从一端传到另一端。'),
    'dance': ('荧光棒舞', '原地交错挥舞荧光棒，跟着节拍轻轻摇摆。'),
    'parade': ('小队巡游', '队伍保持间距，举旗走一小段，前方受阻就停下。'),
    'toast': ('碰杯', '两只机器人举起饮料，轻轻碰杯。'),
    'gift': ('送礼物', '两只机器人靠近，把蝴蝶结礼盒递给同伴。'),
    'five': ('击掌', '靠近、举手、击掌，再各自出发。'),
    'book': ('一起看书', '空闲时坐在一起，共读一本书。'),
    'chase': ('追逐', '前方有空位时才起跑，追上后保持间距。'),
    'jump': ('跳过同伴', '先腾空，再越过同伴。落点被占时转身避让。'),
    'heart': ('比心', '轻点机器人，它会回你一颗爱心。'),
    'wave': ('挥手', '悬停时挥手，移到聊天卡片上可以查看任务。'),
    'read': ('翻书', '空闲时，偶尔停下来读几页书。'),
    'tea': ('热饮', '捧起一杯热饮，休息片刻。'),
    'stretch': ('伸懒腰', '睡醒时伸展双臂，空闲时也会伸懒腰。'),
    'type': ('敲键盘', '接到任务后，原地打开小电脑工作。'),
    'think': ('待回答', '遇到问题时托腮思考，等待你的回答。'),
    'cheer': ('庆祝', '任务完成后跳起来庆祝，然后慢慢落稳。'),
}


GROUPS = {
    '日常': ('wave', 'heart', 'read', 'tea', 'stretch'),
    '双人': ('jump', 'five', 'chase', 'toast', 'gift', 'book'),
    '集体': ('ripple', 'relay', 'dance', 'parade'),
    '任务': ('type', 'think', 'cheer'),
}


def show_sample(drawer):
    d = drawer
    key = d.robot_sample
    skin = d.m.config.get('robot_skin', 'pearl')
    inverted = d.m.config.get('robot_side', 'top') == 'top'
    s = d.scale
    d.text(20, 182, SAMPLES[key][0], 16, INK, True)
    d.text(400, 182, '上边缘' if inverted else '下边缘', 12, MINT, False, 'e')
    y = 215 if inverted else 400
    d.line(28, y, 392, LINE, 2)
    d.text(210, 434, SAMPLES[key][1], 12, SOFT, False, 'center')

    def select(pose):
        d.sample_start = time.monotonic()
        d.choose(robot_sample=pose)

    category = next(name for name, poses in GROUPS.items() if key in poses)
    d.segments(
        20,
        482,
        380,
        {name: name for name in GROUPS},
        category,
        lambda name: select(key if name == category else GROUPS[name][0]),
    )
    for i, pose in enumerate(GROUPS[category]):
        x, row = 20 + i % 3 * 129, 534 + i // 3 * 45
        d.button(x, row, 122, SAMPLES[pose][0], lambda k=pose: select(k), pose == key)

    photos = {}

    def draw_actor(x, height, face, pose, frame=0, look=skin, size=72):
        token = (look, face, pose, frame, size)
        if token not in photos:
            if pose in ('five', 'book', 'gift', 'toast'):
                img = shared_prop(pose, frame, round(size * s), inverted)
            else:
                img = sprite(look, round(size * s), face, pose, frame, inverted=inverted)
            photos[token] = ImageTk.PhotoImage(img, master=d.c)
        cy = y + (1 if inverted else -1) * (1 + size * (0.5 + height))
        d.c.create_image(x * s, cy * s, image=photos[token], tags='robot-demo')

    def update():
        d.sample_timer = None
        if d.mode != 'panel' or not d.m.running:
            return
        t = time.monotonic() - d.sample_start
        d.c.delete('robot-demo')
        if key in TIMES:
            turn = t / TIMES[key]
            p = turn % 1
            direction = -1 if int(turn) % 2 else 1
            offset = direction * (march_offset(p) - TRAVEL / 2) * 48 if key == 'parade' else 0
            skins = [skin] + [k for k in SKINS if k != skin]
            for i in range(5):
                pose, frame, lift = group_pose(key, p, i, 5, direction)
                draw_actor(210 + (i - 2) * 55 + offset, lift, 'idle', pose, frame, skins[i % 3], 48)
        elif key in DURATIONS:
            turn = t / DURATIONS[key]
            p = turn % 1
            direction = -1 if int(turn) % 2 else 1
            other = next(k for k in SKINS if k != skin)
            for side in (-1, 1):
                pose, frame, lift = duo_pose(key, p, side, direction)
                x = 210 + side * 36 * TOGETHER
                if key == 'chase':
                    x += direction * 72 * (chase_offset(p, side == direction) - 1.225)
                draw_actor(x, lift, 'busy', pose, frame, skin if side == -1 else other)
            if key != 'chase':
                draw_actor(210, lift, 'busy', key, frame)
        elif key == 'jump':
            p = min(1, max(0, (t % 2.2 - 0.5) / JUMP_SECONDS))
            pose, height = jump_pose(p)
            draw_actor(210, 0, 'busy', 'crouch' if 0.1 < p < 0.85 else 'stand')
            draw_actor(
                210 + (vault(p)[0] - 0.5) * 192, height, 'busy', pose if 0 < p < 1 else 'stand', int(p * 7)
            )
        elif key == 'cheer':
            pose, frame, height = cheer_pose(t % 2)
            draw_actor(210, height, 'done', pose, frame)
        else:
            rate = {'read': 3, 'tea': 2.5, 'think': 3, 'stretch': 4}.get(key, 6)
            face = {'think': 'question', 'cheer': 'done'}.get(key, 'busy')
            draw_actor(210, 0, face, key, int(t * rate) % 8)
        d.sample_timer = d.panel.after(
            33 if key == 'jump' or key in DURATIONS or key in TIMES else 90, update
        )

    update()
    return 606
