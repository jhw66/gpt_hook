import unittest
from random import Random
from unittest.mock import Mock

from codex_monitor.robots.activities import GROUPS, TIMES, TRAVEL, choose, rates
from codex_monitor.robots.fleet import GAP, Fleet
from codex_monitor.robots.poses import pose_frame
from codex_monitor.robots.sprites import SKINS, shared_prop, sprite

from .test_fleet import row


class ActivityTests(unittest.TestCase):
    def fleet(self, count=6):
        return Fleet(dict(robot_minimum=count, robot_idle_social=0, robot_idle_walk=0), 900, 32, Random(4))

    def test_separate_rates_legacy_totals_and_unassigned_chance(self):
        cfg = dict(robot_social=35, robot_idle_social=60, robot_greet=40)
        self.assertEqual(sum(rates(cfg, 'pair').values()), 60)
        self.assertEqual(sum(rates(cfg, 'greet').values()), 10)
        cfg['robot_idle_rates_group'] = dict(ripple=10, relay=0, dance=25, parade=15)
        rng = Mock()
        for roll, result in [(0, 'ripple'), (0.10, 'dance'), (0.35, 'parade'), (0.50, None), (0.99, None)]:
            rng.random.return_value = roll
            self.assertEqual(choose(cfg, 'group', rng), result)
        cfg['robot_idle_rates_group'] = dict(ripple=-5, relay=120, dance=0, parade=0)
        self.assertEqual(choose(cfg, 'group', rng), 'relay')

    def test_gather_only_on_eligible_attempts(self):
        for kind in GROUPS:
            f = self.fleet()
            f.cfg['robot_idle_rates_group'] = {k: 100 if k == kind else 0 for k in GROUPS}
            f.tick(0, 0)
            f.tick(5, 5)
            self.assertEqual(f.groups[0].kind, kind)
            self.assertIn(len(f.groups[0].actors), range(3, 7))
            f.tick(10, 10)
            self.assertFalse(f.groups)
        f = self.fleet(3)
        f.cfg['robot_idle_rates_group'] = dict.fromkeys(GROUPS, 0)
        f.gather(f.bots, 1, 1, None)
        self.assertFalse(f.groups)
        f.cfg['robot_idle_rates_group'] = dict.fromkeys(GROUPS, 0) | {'relay': 100}
        f.sync([row(str(i)) for i in range(3)], 1, 1)
        f.tick(2, 2)
        f.gather(f.bots, 2, 2, None)
        self.assertFalse(f.groups)
        starts = [b.x for b in f.bots]
        f.cfg['robot_idle_social'] = 100
        for t in range(3, 120):
            f.tick(t, t)
            self.assertFalse(f.groups or f.pairs)
            self.assertEqual([b.x for b in f.bots], starts)
            self.assertTrue(all(pose_frame(b, 'busy', t, t)[0] == 'type' for b in f.bots))

    def test_compact_formation_both_edges(self):
        for kind in GROUPS:
            for count in range(3, 7):
                f = self.fleet(count)
                for i, b in enumerate(f.bots):
                    b.x = 200 + i * GAP * f.size
                origin = [b.x for b in f.bots]
                self.assertTrue(f.start_group(f.bots, 0, kind))
                for i in range(50):
                    t = TIMES[kind] * i / 50
                    f.tick(t, t)
                    for j, b in enumerate(f.bots):
                        pose, frame, lift = pose_frame(b, 'idle', t, t)
                        self.assertLessEqual(lift, 0.2)
                        self.assertGreaterEqual(lift, 0)
                        self.assertLessEqual(abs(b.x - origin[j]), TRAVEL * f.size if kind == 'parade' else 0)
                        if j:
                            self.assertGreaterEqual(b.x - f.bots[j - 1].x, GAP * f.size - 1e-6)
                        for inverted in (True, False):
                            skin = list(SKINS)[j % 3]
                            self.assertTrue(sprite(skin, 32, 'idle', pose, frame, False, inverted).getbbox())
                f.tick(4, 4)
                self.assertFalse(f.groups)
                self.assertFalse(f.start_group(f.bots, 5, kind))

    def test_held_pinned_reassigned_or_resized(self):
        for event in ('pin', 'hover', 'task', 'resize'):
            f = self.fleet()
            self.assertTrue(f.start_group(f.bots, 0, 'relay'))
            if event == 'pin':
                f.bots[-1].pinned = True
            if event == 'task':
                f.sync([row('new')], 1, 1)
            if event == 'resize':
                f.resize(700, 42)
            f.tick(1, 1, f.bots[2] if event == 'hover' else None)
            self.assertFalse(f.groups)
            self.assertFalse(any(b.duet or b.group_size for b in f.bots))

    def test_parade_never_sweeps_through_late_obstacles(self):
        for direction in (-1, 1):
            f = self.fleet()
            self.assertTrue(f.start_group(f.bots, 0, 'parade'))
            f.groups[0].direction = direction
            lead = f.bots[-1 if direction > 0 else 0]
            before = lead.x
            obstacle = f.spawn(0.1)
            obstacle.action = ''
            obstacle.pinned = True
            obstacle.x = before + direction * f.size * 1.5
            f.tick(3, 3)
            self.assertFalse(f.groups)
            self.assertEqual(lead.x, before)
        f = self.fleet()
        f.bots[0].x, f.bots[-1].x = 16, 884
        self.assertFalse(f.start_group(f.bots, 0, 'parade'))
        self.assertFalse(f.start_group(f.bots[:2], 0, 'dance'))
        self.assertFalse(f.start_group(f.bots[::2], 0, 'dance'))
        f.bots[1].pinned = True
        self.assertFalse(f.start_group(f.bots, 0, 'relay'))

    def test_distinct_animated_props(self):
        for kind in ('toast', 'gift'):
            frames = {shared_prop(kind, i, 32, False).tobytes() for i in range(8)}
            self.assertGreaterEqual(len(frames), 4)
            self.assertNotIn(shared_prop('five', 3, 32, False).tobytes(), frames)
