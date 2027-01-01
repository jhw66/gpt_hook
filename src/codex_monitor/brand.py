"""Shared artwork for the Windows executable, Tk windows and tray."""

from math import cos, radians, sin

from PIL import Image, ImageDraw

APP_NAME = '刻度 · Codex'


def emblem(size=64):
    # Supersample the same silhouette for the desktop and the small tray icon.
    side = 512
    image = Image.new('RGBA', (side, side))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((12, 12, 500, 500), 117, fill='#141f40', outline='#49588c', width=8)

    def point(angle, radius):
        a = radians(angle)
        return (256 + radius * cos(a), 256 + radius * sin(a))

    def disc(center, r, fill):
        x, y = center
        draw.ellipse((x - r, y - r, x + r, y + r), fill)

    # A broken C-shaped dial, with a single amber marker at full scale.
    for degree in range(46, 298):
        t = (degree - 46) / 251
        color = tuple(round(a + (b - a) * t) for a, b in zip((135, 125, 255), (65, 248, 207)))
        disc(point(degree, 158), 31, color)
    for angle in (90, 135, 180, 225, 270):
        draw.line((point(angle, 133), point(angle, 158)), fill='#141f40', width=12)
    disc(point(328, 158), 30, '#ffbf63')
    draw.polygon((point(328, 108), point(58, 36), point(148, 28), point(238, 36)), fill='#f6faff')
    disc((256, 256), 37, '#f6faff')
    disc((256, 256), 13, '#141f40')
    return image.resize((size, size), Image.Resampling.LANCZOS)
