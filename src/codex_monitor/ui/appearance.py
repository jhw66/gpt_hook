"""Drawer palettes. Existing drawing colors serve as semantic color keys."""

import tkinter as tk

from PIL import Image, ImageColor, ImageDraw

from codex_monitor.ui.style import AMBER, INK, LINE, MINT, NIGHT, SOFT, TRACK, VIOLET

THEMES = {
    'midnight': ('深海', NIGHT, INK, SOFT, TRACK, LINE, '#101a2e'),
    'glass': ('雾玻璃', '#191d3b', '#ffffff', '#e1e6ff', '#384469', '#7482ad', '#25264b'),
    'paper': ('白昼', '#f7f9fe', '#152540', '#526482', '#e2eaf5', '#c5d1e4', '#edf2fa'),
    'journal': ('手账', '#fff5df', '#3a251c', '#75533c', '#eadbc1', '#d7bfa0', '#f0dfbd'),
}
ACCENTS = {
    'jade': ('薄荷', MINT, '#007660'),
    'blue': ('海蓝', '#73bdff', '#145dc7'),
    'violet': ('紫藤', '#c5a6ff', '#7040bd'),
    'rose': ('蔷薇', '#ff94b8', '#b92460'),
    'honey': ('琥珀', '#ffca69', '#945200'),
}


def blend(a, b, portion):
    return '#%02x%02x%02x' % tuple(
        round(x + (y - x) * portion) for x, y in zip(ImageColor.getrgb(a), ImageColor.getrgb(b))
    )


def accent_color(theme, accent):
    if theme == 'glass':
        # The purple and blue gradients need brighter foreground colors.
        return {'blue': '#a6dbff', 'violet': '#e2c4ff', 'rose': '#ffbad5'}.get(
            accent, ACCENTS.get(accent, ACCENTS['jade'])[1]
        )
    return ACCENTS.get(accent, ACCENTS['jade'])[2 if theme in ('paper', 'journal') else 1]


def palette(theme, accent):
    _, base, fg, muted, track, line, rail = THEMES.get(theme, THEMES['midnight'])
    light = theme in ('paper', 'journal')
    primary = accent_color(theme, accent)
    secondary = (
        ('#007b85' if light else '#54e7de') if accent == 'violet' else ('#7345c5' if light else VIOLET)
    )
    if theme == 'journal':
        secondary = '#126562' if accent in ('rose', 'honey') else '#994133'
    if theme == 'glass':
        secondary = '#a2f4ff' if accent in ('rose', 'violet') else '#ffd4f4'
    colors = {
        NIGHT: base,
        INK: fg,
        SOFT: muted,
        LINE: line,
        TRACK: track,
        MINT: primary,
        VIOLET: secondary,
        '#101a2e': rail,
        '#18263e': rail,
        '#1a3446': blend(rail, primary, 0.13),
        '#60718e': blend(base, muted, 0.76),
        AMBER: '#974b16' if light else AMBER,
        '#ff787c': '#ba3344' if light else '#ff787c',
        '#69b3ff': '#2465a1' if light else '#69b3ff',
        '#ff925c': '#a13d0a' if light else '#ff925c',
        '#53e5a3': '#007347' if light else '#53e5a3',
    }
    if accent == 'honey':
        colors[AMBER] = '#a43546' if light else '#ffa59b'
    for key, fraction in (
        ('#102936', 0.10),
        ('#13404a', 0.24),
        ('#234758', 0.28),
        ('#237770', 0.49),
        ('#28a391', 0.74),
    ):
        colors[key] = blend(base, primary, fraction)
    return colors


class PaletteCanvas(tk.Canvas):
    # Keep the ttkbootstrap theme walk from replacing custom paint and color keys.
    _tb_no_autostyle = True

    def __init__(self, parent, palette, **kwargs):
        self.palette = palette
        super().__init__(parent, **kwargs)

    def _create(self, itemType, args, kw):
        for key in ('fill', 'outline'):
            if key in kw:
                kw[key] = self.palette.get(kw[key], kw[key])
        return super()._create(itemType, args, kw)


def background(colors, width, height, theme=None):
    if theme == 'glass':
        # A cached frosted surface keeps text opaque and never captures the desktop.
        image = Image.new('RGB', (210, 560), colors[NIGHT])
        for color, x, y, r in (
            ('#087697', 12, 24, 155),
            ('#8246ad', 189, 82, 164),
            ('#3835a0', 25, 226, 185),
            ('#146c88', 202, 335, 174),
            ('#853672', 5, 422, 130),
        ):
            halo = Image.radial_gradient('L').resize((2 * r, 2 * r))
            image.paste(
                color,
                (x - r, y - r, x + r, y + r),
                halo.point(lambda p: int(185 * max(0, 1 - p / 178) ** 1.35)),
            )
        image = image.resize((width, height), Image.Resampling.BILINEAR)
        draw = ImageDraw.Draw(image, 'RGBA')
        # Extend the tint to the navigation rail and the desktop edge.
        draw.rectangle((0, 0, width - 1, height - 1), fill=(101, 112, 168, 42))
        return image
    if theme == 'journal':
        image = Image.new('RGB', (width, height), colors[NIGHT])
        draw = ImageDraw.Draw(image)
        s = width / 420
        for y in range(13, 240, 24):
            draw.line((0, y * s, width, y * s), fill='#f3e7cd')
        draw.line((11 * s, 0, 11 * s, height), fill='#dfb09c')
        for y in range(32, 240, 48):
            draw.ellipse((2 * s, y * s, 7 * s, (y + 5) * s), fill='#d9ba8f')
        return image
    # Two low-resolution radial gradients, expanded once per theme/size.
    base = colors[NIGHT]
    image = Image.new('RGB', (105, 77), base)
    for color, x, y in ((colors[MINT], 12, 30), (colors[VIOLET], 92, 4)):
        halo = Image.radial_gradient('L').resize((88, 56))
        image.paste(
            color, (x - 44, y - 28, x + 44, y + 28), halo.point(lambda p: int(30 * (1 - p / 255) ** 2))
        )
    return image.resize((width, height), Image.Resampling.BILINEAR)


class Appearance:
    def apply_colors(self):
        config = self.m.config
        legacy = {'graphite': 'glass', 'forest': 'journal'}
        if config.get('theme') in legacy:
            config['theme'] = legacy[config['theme']]
        self.m.style.theme_use(
            "bootstrap-light" if config.get("theme") in ("paper", "journal") else "bootstrap-dark"
        )
        p = self.colors
        p.clear()
        p.update(palette(self.m.config.get('theme'), self.m.config.get('accent')))
        self.panel.tk.call("ttk::style", "configure", ".", "-focuscolor", p[MINT])
        for widget in (self.panel, self.body, self.frame, self.c):
            widget.configure(bg=p[NIGHT])
        self.rail.configure(bg=p['#101a2e'])
        self.thumb.configure(bg=p[LINE])
        for field in (self.search, self.dir_entry):
            field._tb_no_autostyle = True
            field.configure(
                bd=0,
                highlightthickness=0,
                bg=p[TRACK],
                fg=p[INK],
                insertbackground=p[MINT],
                selectbackground=p[MINT],
                selectforeground=p[NIGHT],
            )
        self.background_scale = self.ring_key = self.rail_layout = self.handle_layout = None
        if hasattr(self, 'scale'):
            self.panel.after_idle(self.warm_ring)

    def preference(self, key, value):
        if self.m.config.get(key) == value:
            return
        self.m.config[key] = value
        if key in ('theme', 'accent'):
            self.apply_colors()
        if key.startswith('robot_') or key in ('top_status', 'theme', 'accent'):
            self.m.top_bar.refresh()
        self.m.save()
        self.draw()

    def choices(self, y, label, key, values, default):
        self.field(y, label, values, self.m.config.get(key, default), lambda k: self.preference(key, k), 140)

    def appearance_settings(self):
        self.text(20, 129, '界面主题', 14, INK, True)
        self.text(400, 129, '自动保存', 11, SOFT, False, 'e')
        theme = self.m.config.get('theme', 'midnight')
        accent = self.m.config.get('accent', 'jade')
        s = self.scale
        for i, (name, values) in enumerate(THEMES.items()):
            x = 20 + i * 97
            p = palette(name, accent)

            def rect(a, b, r, t, color, border=''):
                item = self.c.create_rectangle(a * s, b * s, r * s, t * s, width=max(1, s), outline='')
                self.c.itemconfigure(item, fill=color, outline=border)

            rect(x, 154, x + 86, 213, p[NIGHT], self.colors[MINT if theme == name else LINE])
            if name == 'glass':
                rect(x + 3, 157, x + 83, 209, '#383863', '#8b90c7')
                rect(x + 22, 174, x + 80, 205, '#31466b', '#798ac3')
            if name == 'journal':
                for y in range(162, 209, 7):
                    rect(x + 4, y, x + 81, y + 1, p[LINE])
            rect(x + 5, 159, x + 19, 208, p[TRACK])
            rect(x + 25, 165, x + 68, 169, p[INK])
            for j, h in enumerate((10, 20, 14, 26, 17)):
                rect(x + 26 + j * 10, 203 - h, x + 32 + j * 10, 203, p[MINT if j != 3 else VIOLET])
            self.text(x + 43, 231, values[0], 12, MINT if theme == name else SOFT, True, 'center')
            if theme == name:
                self.line(x + 28, 245, x + 58, MINT, 3)
            self.action(x, 149, 86, 98, lambda n=name: self.preference('theme', n))
        compact = self.h / s < 640
        swatch = 276 if compact else 309
        self.text(20, swatch if compact else 273, '强调色', 14, INK, True)
        for i, (key, colors) in enumerate(ACCENTS.items()):
            x = 128 + 62 * i if compact else 48 + 81 * i
            dot = self.c.create_oval(
                (x - 13) * s, (swatch - 13) * s, (x + 13) * s, (swatch + 13) * s, outline=''
            )
            self.c.itemconfigure(dot, fill=accent_color(theme, key))
            if key == accent:
                self.text(x, swatch, '✓', 13, NIGHT, True, 'center')
            self.text(x, swatch + 28, colors[0], 11, INK if key == accent else SOFT, key == accent, 'center')
            self.action(x - 29, swatch - 20, 58, 60, lambda k=key: self.preference('accent', k))

        zoom_y = 343 if compact else 397
        if not compact:
            self.line(20, 369, 400)
        self.field(
            zoom_y,
            '界面大小',
            {v: f'{v}%' for v in (75, 100, 125, 150, 175)},
            self.m.zoom,
            lambda v: self.zoom(v - self.m.zoom) if v != self.m.zoom else None,
            x=108,
        )
        self.field(
            zoom_y + (43 if compact else 50),
            '启动页',
            {'summary': '首页', 'overview': '概览', 'home': '本机', 'network': '网络'},
            self.m.config.get('start_page', 'summary'),
            lambda v: self.preference('start_page', v),
            x=108,
        )
        preview = 432 if compact else 510
        if not compact:
            self.line(20, 478, 400)
        self.text(20, preview, '配色预览', 14, INK, True)
        self.button(
            252, preview, 148, '恢复默认配色', lambda: self.confirm('恢复默认配色', self.reset_colors), True
        )
        for j, (label, fill, w) in enumerate([('下载', MINT, 254), ('上传', VIOLET, 157)]):
            y = preview + (34 + 26 * j if compact else 42 + 32 * j)
            self.text(20, y, label, 12, fill, True)
            self.line(74, y, 395, TRACK, 7)
            self.line(74, y, 74 + w, fill, 7)
        return y + 9

    def reset_colors(self):
        self.m.config.update(theme='midnight', accent='jade')
        self.apply_colors()
        self.m.save()
        self.draw()
