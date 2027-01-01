import json
from datetime import date
from unittest.mock import patch

from codex_monitor.platform import windows

from .window_case import WindowCase


class AppearanceTests(WindowCase):
    def test_theme_coverage_on_all_drawer_pages(self):
        from codex_monitor.network.meter import TrafficMeter
        from codex_monitor.ui.appearance import THEMES
        from codex_monitor.ui.style import INK, NIGHT
        from codex_monitor.usage.account import FIVE, WEEK, Account

        d, m = self.d, self.m
        m.motion = False
        m.network.meter = TrafficMeter()
        m.network.captured = None
        m.network.process_usage.return_value = [('Example', 1, 0, 250, 120)]
        a = m.account = d.account = Account(m.root_path)
        day = str(date.today())
        a.values = {
            'usage': {'daily': {day: 10}, 'summary': {'lifetimeTokens': 10}},
            'week': {'start': day, 'end': day, 'rows': [dict(day=day, values={'work_web': 14}, activity=[])]},
            'rank': {
                k: {
                    FIVE: 2,
                    WEEK: 1,
                    'children': 0,
                    'groups': [],
                    'usage_source': 'unknown',
                    'data_status': 'partial',
                }
                for k in self.threads
            },
        }
        a.publish()
        d.results['routes'] = (False, {})
        d.finished['routes'] = '12:34:56'
        d.current_record = self.calls[0]
        d.refresh(True)
        for theme in THEMES:
            d.preference('theme', theme)
            for page, key in [
                ('summary', None),
                ('overview', None),
                ('analysis', None),
                ('directory', None),
                ('health', None),
                ('detail', '0'),
                ('home', None),
                ('records', None),
                ('task', ('0', None)),
                ('record', None),
                ('settings', None),
                ('network', None),
            ]:
                d.navigate(page, key)
                tabs = {
                    'analysis': ('analysis_mode', range(3)),
                    'settings': ('settings_tab', (0, 1, 3, 4)),
                    'network': ('net_tab', (0, 1, 2, 3, 4, 6, 7)),
                    'task': ('section', d.task_sections()),
                }
                field, values = tabs.get(page, (None, [None]))
                for v in values:
                    with self.subTest(theme=theme, page=page, tab=v):
                        if field:
                            d.choose(**{field: v})
                        self.pump()
                        self.assertEqual(d.c['bg'], d.colors[NIGHT])
                        self.assertIn(
                            d.colors[INK],
                            {d.c.itemcget(i, 'fill') for i in d.c.find_all() if d.c.type(i) == 'text'},
                        )
                        bands = d.c.find_withtag('backdrop')
                        self.assertEqual(d.c.find_all()[: len(bands)], bands)
                        if theme in ('glass', 'journal'):
                            self.assertGreaterEqual(d.c.bbox('backdrop')[3], d.content_height)
                            d.c.yview_moveto(1)
                            self.pump()
                            self.assertGreaterEqual(d.c.bbox('backdrop')[3], d.c.canvasy(d.h) - 1)

    def test_appearance_controls_fit_across_themes_and_scales(self):
        from codex_monitor.ui.appearance import THEMES

        d, m = self.d, self.m
        m.motion = False
        d.settings()
        d.choose(settings_tab=0)
        with patch.object(windows, 'work_area', return_value=(0, 0, 1440, 912)):
            m.dpi_scale = 1
            for zoom in (75, 100, 125, 150, 175):
                m.zoom = zoom
                d.geometry()
                for theme in THEMES:
                    with self.subTest(zoom=zoom, theme=theme):
                        d.preference('theme', theme)
                        d.draw()
                        labels = {
                            d.c.itemcget(i, 'text'): d.c.bbox(i)
                            for i in d.c.find_all()
                            if d.c.type(i) == 'text'
                        }
                        self.assertEqual(d.content_height, d.h)
                        self.assertLess(labels['上传'][3], d.h)
                        self.assertLess(labels['配色预览'][2], labels['恢复默认配色'][0])
                        row = ['界面大小', '75%', '100%', '125%', '150%', '175%']
                        for left, right in zip(row, row[1:]):
                            self.assertLess(labels[left][2], labels[right][0])

    def test_settings_theme_network_and_back(self):
        from codex_monitor.network.meter import TrafficMeter
        from codex_monitor.ui.appearance import ACCENTS, THEMES
        from codex_monitor.ui.style import MINT, NIGHT

        d = self.d
        m = self.m
        m.motion = False
        m.network.meter = TrafficMeter()
        m.network.captured = (2404, 3425)
        for i in range(3):
            m.network.meter.sample({'Wi-Fi': (1024 * i, 512 * i)}, i, date.today())
        d.settings()
        for key in THEMES:
            d.preference('theme', key)
            self.assertEqual(d.c['bg'], d.colors[NIGHT])
        for key in ACCENTS:
            d.preference('accent', key)
            self.assertEqual(d.search['insertbackground'], d.colors[MINT])
        self.assertEqual(json.loads(m.config_path.read_text(encoding='utf-8'))['accent'], 'honey')
        for index in (1, 2, 0):
            d.choose(settings_tab=index)
        d.reset_colors()
        self.assertEqual(d.colors[MINT], MINT)
        d.open_network()
        d.cycle_adapter(1)
        self.assertEqual(d.adapter, 'Wi-Fi')
        m.network.process_usage.return_value = [('example', 2, 0, 500, 100)]
        d.network_tab(2)
        d.select_day(date.today())
        self.assertEqual(d.net_tab, 3)
        d.choose(process_mode=True, app_filter='example')
        m.network.process_usage.assert_called_with(date.today(), True, 'example')
        self.pump()
        d.network_tab(1)
        self.pump()
        d.target_entry.insert(0, 'example.org')
        with patch.object(d, 'start_checks') as start:
            d.edit_sites()
            start.assert_called_once_with(['example.org'])
        self.assertEqual(d.custom_sites, ['example.org'])
        d.edit_sites('example.org')
        self.assertFalse(d.custom_sites)
        d.back()
        self.assertEqual(d.net_tab, 7)
        d.back()
        self.assertEqual(d.page, 'settings')
        self.pump()
