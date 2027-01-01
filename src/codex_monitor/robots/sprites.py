"""Small original robot sprites. Draw on a 64-unit grid before resampling."""

import math
from functools import lru_cache

from PIL import Image, ImageDraw

SKINS = {'pearl': '月白', 'mint': '薄荷像素', 'sun': '芽芽'}
OUTFITS = {'default': '跟随', 'pearl': '月白', 'mint': '薄荷', 'sun': '芽芽', 'random': '随机'}


@lru_cache(maxsize=384)
def sprite(skin, size, face='busy', pose='stand', frame=0, pinned=False, inverted=False):
    pixel = skin == 'mint'
    sun = skin == 'sun'
    ink, shell, shade, light, glass, eye, trim = {
        'mint': ('#152643', '#74f4c1', '#239599', '#cffff0', '#172740', '#caffe6', '#f9c54f'),
        'sun': ('#633926', '#ffcc42', '#ec8029', '#fff497', '#542e21', '#fff8be', '#ff8847'),
        'pearl': ('#333a69', '#ecefff', '#979bdb', '#ffffff', '#141934', '#53edff', '#ad80ff'),
    }.get(skin, ('#333a69', '#ecefff', '#979bdb', '#ffffff', '#141934', '#53edff', '#ad80ff'))
    unit = 1 if pixel else 3
    im = Image.new('RGBA', (64 * unit, 64 * unit))
    d = ImageDraw.Draw(im)

    def xy(*args):
        return tuple(2 * round(x / 2) if pixel else round(x * unit) for x in args)

    def box(x, y, r, b, rad, color, outline=None, width=2):
        d.rounded_rectangle(xy(x, y, r, b), 0 if pixel else round(rad * unit), color, outline, width * unit)

    def dot(x, y, r, c, border=None):
        box(x - r, y - r, x + r, y + r, r, c, border)

    def stroke(points, c, w=3):
        d.line(xy(*points), c, w * unit, joint='curve')

    step = math.sin(frame * math.pi / 4)
    reach = math.sin(frame * math.pi / 7)
    sleeping = face == 'idle' and pose == 'stand'
    sad = face in ('offline', 'failed', 'stopped')
    running = pose.startswith('run-')
    reading = pose.startswith('reader-')
    clapping = pose.startswith('clap-')
    inward = 1 if pose.endswith('-left') else -1
    stride = step * 7 if running else step * 5 if pose in ('walk', 'march') else 0
    lift = 4 if pose == 'grab' else 0
    for x, v in ((22, stride), (42, -stride)):
        if pose == 'leap':
            v = -4 if x < 32 else 4
        y = 50 + lift - max(0, v * 0.75) - (4 if pose == 'leap' else 0)
        box(x - 8 + v, y, x + 7 + v, y + 9, 5, trim if sun else shade, ink)
        box(x - 5 + v, y + 2, x + 4 + v, y + 4, 1, light if not sun else shell)
    box(17, 33, 47, 50 if pose == 'leap' else 55, 10, shade, ink)
    box(20, 35, 44, 51, 7, shell)
    box(28, 46, 36, 50, 2, trim)
    for sign in (-1, 1):
        if (reading or clapping) and sign == inward:
            continue
        if pose in ('star', 'glow') or (pose == 'march' and sign == 1):
            continue
        x = 32 + sign * 21
        y = 44 + sign * stride
        if pose == 'wave' and sign == 1:
            y = 25 + step * 5
            x = 57
        if pose == 'grab':
            y = 49 + sign * step * 3
        if pose in ('type', 'tea', 'heart', 'read', 'think'):
            x = 32 + sign * 17
        if pose in ('stretch', 'cheer'):
            x = 32 + sign * 24
            y = 42 - reach * 23
        if pose == 'leap':
            x = 32 + sign * 26
            y = 26
        if pose == 'crouch':
            y = 49
        stroke((32 + sign * 13, 43, x, y), ink, 6)
        box(x - 5, y - 7, x + 5, y + 6, 5, shell, ink)
    body = im
    im = Image.new('RGBA', body.size)
    d = ImageDraw.Draw(im)
    dy = 9 + step * 1.6 if sleeping else 4 if sad else -abs(stride) * 0.5
    if pose == 'crouch':
        dy = 7
    if pose == 'leap':
        dy = -1
    if pose in ('type', 'read') or reading:
        dy = 2 + step
    if clapping:
        dy = -reach * 2
    if pose == 'stretch':
        dy = 4 - reach * 5
    if pose == 'think':
        dy = step * 2
    y = round(12 + dy)
    if face != 'stopped':
        x = 32 + step * (5 if face == 'retry' else 2)
        stroke((32, y + 2, x, y - 6), ink, 3)
        if sun:
            box(x - 9, y - 10, x, y - 3, 4, '#67db7b', ink)
            box(x, y - 11, x + 10, y - 4, 4, '#a0ef62', ink)
        else:
            dot(x, y - 6, 5, trim, ink)
            dot(x - 1, y - 7, 1.5, light)
    box(2, y + 10, 62, y + 27, 6, shade, ink)
    box(7, y, 57, y + 34, 15, shade, ink)
    box(10, y + 2, 54, y + 29, 13, shell)
    box(17, y + 3, 41, y + 5, 2, light)
    box(12, y + 7, 52, y + 29, 10, glass, ink)
    box(17, y + 9, 45, y + 11, 1, '#80534a' if sun else '#343959')
    gaze = round(4 * step) if pose in ('look', 'read', 'think') else 0
    if reading:
        gaze = inward * 4 + step
    if running:
        gaze = -inward * 4
    for x in (23 + gaze, 41 + gaze):
        h = y + 18
        if pose in ('read', 'type') or reading:
            h += 2
        if pose == 'think':
            h -= 2
        if sleeping:
            box(x - 4, h, x + 4, h + 2, 1, eye)
        elif sad:
            stroke((x - 4, h + (2 if x < 32 else -2), x + 4, h + (-2 if x < 32 else 2)), '#ff9677', 3)
        elif pose == 'crouch' or (pose == 'stretch' and reach > 0.6):
            stroke((x - 4, h, x + 4, h), eye, 3)
        elif (
            pose in ('leap', 'wave', 'heart', 'tea', 'cheer', 'star', 'glow', 'march')
            or face == 'done'
            or clapping
        ):
            stroke((x - 4, h + 2, x, h - 3, x + 4, h + 2), eye, 3)
        else:
            box(x - 3, h - 5, x + 3, h + 5, 3, eye)
            dot(x - 1, h - 3, 1, light)
        if sun or pose == 'wave':
            box(x - 3, h + 6, x + 3, h + 8, 1, '#ff839c')
    if pose == 'stretch':
        dot(32, y + 22, 2 + reach, eye)
    elif not sleeping and not sad:
        stroke((29, y + 21, 32, y + 23, 35, y + 21), eye, 2)
    if not pixel and pose in ('wave', 'grab', 'walk', 'look'):
        im = im.rotate(-7 if pose == 'wave' else step * 4, resample=Image.Resampling.BICUBIC)
    if not pixel and (reading or running):
        im = im.rotate(-inward * 6 if reading else inward * 7, resample=Image.Resampling.BICUBIC)
    body.alpha_composite(im)
    # Hands raised above shoulder level must be in front of the helmet.
    d = ImageDraw.Draw(body)
    if pose in ('wave', 'leap', 'stretch', 'cheer'):
        for sign in (1,) if pose == 'wave' else (-1, 1):
            x = 32 + sign * 25
            y = 26 + step * 5 if pose == 'wave' else 26
            if pose in ('stretch', 'cheer'):
                y = 42 - reach * 23
            stroke((32 + sign * 21, 43, x, y), ink, 7)
            stroke((32 + sign * 21, 42, x, y), shade, 3)
            box(x - 5, y - 7, x + 5, y + 6, 5, shell, ink)
            box(x - 2, y - 4, x + 2, y, 2, light)
    if pose in ('read', 'type', 'tea', 'heart', 'think'):
        # Draw objects above the torso, then the fingers around them.
        if pose == 'read':
            book = '#4766cc'
            for x in (12, 32):
                box(x, 39, x + 20, 55, 3, book, ink)
                box(x + 2, 38, x + 18, 51, 2, '#fff4d5', ink)
                for h in (42, 46):
                    stroke((x + 5, h, x + 14, h), '#c29578', 1)
            fold = round(13 * math.cos(frame * math.pi / 7))
            d.polygon(xy(32, 39, 32 + fold, 35, 32 + fold, 48, 32, 52), '#fffdf0', ink)
            hands = [(13, 48), (51, 48)]
        elif pose == 'type':
            box(12, 36, 52, 55, 4, '#323964', ink)
            box(16, 39, 48, 51, 2, '#101831')
            stroke((19, 42, 23, 45, 19, 48), '#71fff3', 2)
            stroke((27, 47, 30 + frame * 2, 47), '#94f6ff', 2)
            box(10, 52, 54, 56, 2, '#9fa8ec', ink)
            hands = [(11, 44 + step * 3), (53, 44 - step * 3)]
        elif pose == 'tea':
            h = 44 - round(6 * reach)
            box(36, h + 1, 48, h + 10, 4, '#ffb768', ink)
            box(21, h, 42, h + 13, 4, '#ffac60', ink)
            box(22, h, 41, h + 3, 1, '#fff0d6')
            for x in (27, 35):
                stroke((x, h - 2, x + step * 2, h - 6, x - step, h - 10), '#fff3d8', 2)
            hands = [(19, h + 7), (46, h + 7)]
        elif pose == 'heart':
            h = 43 + step * 2
            d.polygon(
                xy(
                    32,
                    h + 11,
                    19,
                    h,
                    19,
                    h - 6,
                    26,
                    h - 9,
                    32,
                    h - 5,
                    38,
                    h - 9,
                    45,
                    h - 6,
                    45,
                    h,
                    32,
                    h + 11,
                ),
                '#ff5485',
                ink,
            )
            dot(25, h - 4, 2, '#ffcedb')
            hands = [(18, h + 3), (46, h + 3)]
        else:
            hands = [(38 + step * 2, 39)]
        for x, h in hands:
            dot(x, h, 5, shell, ink)
            dot(x - 1, h - 1, 1.5, light)
    if pose == 'star':
        radius = 7 + 6 * reach
        points = []
        for i in range(10):
            a = math.pi * (i / 5 - 0.5)
            r = radius if i % 2 == 0 else radius * 0.52
            points.extend((32 + r * math.cos(a), 45 + r * math.sin(a)))
        d.polygon(xy(*points), '#ffcf39', ink, unit)
        dot(30, 43, 2, '#fff8c4')
        for sign in (-1, 1):
            dot(32 + sign * (radius + 3), 48, 5, shell, ink)
            dot(32 + sign * 21, 35 - 6 * reach, 2, '#ffca45', ink)
    if pose == 'glow':
        for sign, color in ((-1, '#ff58a6'), (1, '#2cf3ff')):
            x = 32 + sign * 21
            h = 41 + sign * step * 6
            tip = x + step * 6
            for c, w in ((ink, 8), (color, 5), ('#fff8ec', 1)):
                stroke((x, h, tip, h - 20), c, w)
            dot(x, h + 3, 5, shell, ink)
    if pose == 'march':
        h = 20 + step * 3
        stroke((53, 47, 54, h - 3), ink, 4)
        d.polygon(xy(54, h - 4, 37, h + 2, 54, h + 9), '#fc6379', ink, unit)
        dot(54, 43, 5, shell, ink)
    if pose == 'cheer':
        for x, y in ((6, 17), (56, 35), (12, 38)):
            h = y - frame
            stroke((x - 4, h, x + 4, h), '#ffcf4d', 2)
            stroke((x, h - 4, x, h + 4), '#fff7bc', 2)
    # Keep the supporting foot on the work-area boundary. Badges remain readable.
    grounded = Image.new('RGBA', body.size)
    grounded.alpha_composite(body, (0, 0 if lift else 4 * unit))
    body = grounded.transpose(Image.Transpose.FLIP_TOP_BOTTOM) if inverted else grounded
    overlay = Image.new('RGBA', body.size)
    d = ImageDraw.Draw(overlay)
    if pinned:
        dot(9, 53, 7, ink, light)
        stroke((6, 51, 12, 51, 9, 51, 9, 57), light, 2)
    if sleeping:
        for x, y in ((40, 11), (50, 3)):
            for c, w in ((ink, 5), (light, 2)):
                stroke((x, y, x + 8, y, x, y + 8, x + 8, y + 8), c, w)
    elif face not in ('busy', 'idle'):
        color = {
            'done': '#0a975e',
            'failed': '#d83750',
            'stopped': '#626883',
            'offline': '#da5127',
            'retry': '#267de1',
        }.get(face, '#d68000')
        dot(52, 12, 11, color, 'white')
        if face == 'question':
            stroke((48, 10, 49, 7, 55, 7, 56, 11, 52, 14), 'white')
            dot(52, 18, 1.6, 'white')
        elif face == 'approval':
            box(48, 5, 56, 15, 4, color, 'white')
            box(46, 11, 58, 18, 2, 'white')
        elif face == 'offline':
            stroke((45, 10, 52, 7, 59, 10), 'white')
            stroke((49, 14, 52, 12, 55, 14), 'white')
            dot(52, 18, 1.5, 'white')
            stroke((46, 6, 58, 18), 'white', 2)
        elif face == 'retry':
            a = frame * 45
            d.arc(xy(46, 6, 58, 18), a, a + 270, 'white', 3 * unit)
        elif face == 'done':
            stroke((46, 12, 51, 16, 58, 8), 'white')
        elif face == 'stopped':
            box(47, 7, 57, 17, 1, 'white')
        else:
            box(50, 5, 54, 14, 2, 'white')
            dot(52, 18, 1.7, 'white')
    if inverted:
        badges = Image.new('RGBA', body.size)
        badges.paste(overlay.crop((0, 0, 64 * unit, 24 * unit)), (0, 40 * unit))
        badges.paste(overlay.crop((0, 43 * unit, 20 * unit, 64 * unit)), (0, 0))
        overlay = badges
    body.alpha_composite(overlay)
    return body.resize((size, size), Image.Resampling.NEAREST if pixel else Image.Resampling.LANCZOS)


@lru_cache(maxsize=160)
def shared_prop(kind, frame, size, inverted):
    """One shared layer between two helmets, including only the inner hands."""
    unit = 3
    img = Image.new('RGBA', (64 * unit, 64 * unit))
    d = ImageDraw.Draw(img)
    ink = '#172748'

    def xy(*values):
        return tuple(round(v * unit) for v in values)

    def line(points, color, w=2):
        d.line(xy(*points), color, w * unit, joint='curve')

    def rect(bounds, r, color):
        d.rounded_rectangle(xy(*bounds), r * unit, color, ink, 2 * unit)

    if kind == 'book':
        for x in (9, 32):
            rect((x, 41, x + 23, 61), 4, '#5a83ea')
            rect((x + 1, 39, x + 22, 57), 3, '#fff1c7')
            for y in (43, 48, 53):
                line((x + 4, y, x + 18, y), '#b78359', 1)
        fold = round(18 * math.cos(frame * math.pi / 7))
        d.polygon(xy(32, 40, 32 + fold, 36, 32 + fold, 52, 32, 57), '#fffdf1', ink, unit)
        for x in (9, 55):
            rect((x - 5, 46, x + 5, 58), 5, '#def4ff')
    elif kind == 'toast':
        reach = min(1, 1.05 * math.sin(frame * math.pi / 7))
        h = 40 - 13 * reach
        for sign, color in ((-1, '#ffba4d'), (1, '#58e0ce')):
            x = 32 + sign * (16 - 8 * reach)
            rect((x - 8, h, x + 8, h + 16), 4, color)
            line((x - 5, h + 3, x + 5, h + 3), '#fff9d6', 4)
            hand = x + sign * 9
            rect((hand - 5, h + 6, hand + 5, h + 16), 5, '#e9faff')
        if frame in (3, 4):
            for x in (21, 32, 43):
                line((32 + (x - 32) * 0.6, 22, x, 13), '#ffbf42', 3)
    elif kind == 'gift':
        x = 20 + 24 * (1 - math.cos(frame * math.pi / 7)) / 2
        h = 41 - 8 * math.sin(frame * math.pi / 7)
        for sign in (-1, 1):
            hand = x + sign * 12
            for color, w in ((ink, 7), ('#94b5ff', 4)):
                line((32 + sign * 22, 49, hand, h + 11), color, w)
            rect((hand - 5, h + 6, hand + 5, h + 16), 5, '#e9faff')
            rect((x + sign * 5 - 5, h - 7, x + sign * 5 + 5, h + 2), 4, '#ffce5a')
        rect((x - 10, h, x + 10, h + 18), 3, '#e74d86')
        rect((x - 12, h, x + 12, h + 6), 2, '#ff89ae')
        line((x, h + 1, x, h + 16), '#ffe57d', 4)
    else:
        reach = min(1, math.sin(frame * math.pi / 7) * 1.12)
        h = 47 - 24 * reach
        for sign in (-1, 1):
            x = 32 + sign * (20 - 14.5 * reach)
            line((32 + sign * 18, 47, x, h), ink, 8)
            line((32 + sign * 18, 47, x, h), '#74adff', 4)
            rect((x - 5.5, h - 8, x + 5.5, h + 7), 5, '#e9faff')
            line((x - 2, h - 4, x + 2, h - 4), '#77aeea')
        if frame in (3, 4):
            for x, y in ((19, 10), (32, 4), (45, 10)):
                line((32 + (x - 32) * 0.6, 14, x, y), '#ffca5c', 3)
            line((29, 36, 35, 36), '#fff195')
            line((32, 33, 32, 39), '#fff195')
    if inverted:
        img = img.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    return img.resize((size, size), Image.Resampling.LANCZOS)
