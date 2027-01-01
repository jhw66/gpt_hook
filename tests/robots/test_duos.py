import unittest
from random import Random

from PIL import Image, ImageChops

from codex_monitor.robots.duos import DURATIONS, TOGETHER, duo_pose
from codex_monitor.robots.fleet import GAP, Fleet
from codex_monitor.robots.poses import pose_frame
from codex_monitor.robots.sprites import SKINS, shared_prop, sprite

from .test_fleet import row


class DuoTests(unittest.TestCase):
    def setUp(self):
        self.f = Fleet(dict(robot_minimum=2, robot_idle_social=100), 800, 32, Random(1))
        self.a, self.b = self.f.bots
        self.a.x, self.b.x = 350, 403

    def test_natural_encounters_and_breaks(self):
        self.f.tick(0, 0)
        self.f.tick(8, 8)
        self.assertEqual(len(self.f.pairs), 1)
        pair = self.f.pairs[0]
        self.f.tick(10, 10)
        self.assertEqual(self.a.duet, pair.kind)
        self.assertEqual(self.b.duet, pair.kind)
        self.f.tick(15, 15)
        self.assertFalse(self.f.pairs)
        self.assertFalse(self.f.start_duo(self.a, self.b, 16, 'book'))

    def test_no_pair_when_disabled_or_pinned(self):
        self.f.cfg['robot_idle_social'] = 0
        self.assertFalse(self.f.socialize(self.a, self.b, 1))
        self.a.pinned = True
        for kind in DURATIONS:
            self.assertFalse(self.f.start_duo(self.a, self.b, 4, kind))

    def test_interruption_and_cooldown(self):
        f = self.f
        self.assertTrue(f.start_duo(self.a, self.b, 0, 'book'))
        f.tick(0.6, 0.6)
        x = self.a.x
        f.tick(0.7, 0.7, self.a)
        self.assertFalse(f.pairs)
        self.assertEqual(self.a.x, x)
        self.assertFalse(self.b.duet)
        self.assertTrue(f.start_duo(self.a, self.b, 14, 'five'))
        f.sync([row('new')], 14.2, 14.2)
        f.tick(14.3, 14.3)
        self.assertFalse(f.pairs)
        self.assertEqual(self.a.key, ('new', 'new'))
        self.assertFalse(self.a.duet or self.b.duet)

    def test_chase_brakes_for_new_obstacle_and_boundaries(self):
        f = self.f
        self.assertTrue(f.start_duo(self.a, self.b, 1, 'chase'))
        direction = f.pairs[0].direction
        f.tick(1.7, 1.7)
        obstacle = f.spawn(1.7)
        obstacle.action = ''
        obstacle.pinned = True
        lead = self.b if direction == 1 else self.a
        obstacle.x = lead.x + direction * f.size * 1.4
        f.tick(3.5, 3.5)
        self.assertFalse(f.pairs)
        self.assertGreaterEqual(abs(obstacle.x - lead.x), GAP * f.size)
        f = Fleet({'robot_minimum': 2}, 135, 32, Random(3))
        self.assertFalse(f.start_duo(*f.bots, 0, 'chase'))

    def test_shared_timeline_and_separation(self):
        for kind, duration in DURATIONS.items():
            for seed in range(6):
                f = Fleet({'robot_minimum': 2}, 640, 32, Random(seed))
                a, b = f.bots
                self.assertTrue(f.start_duo(b, a, 1, kind))
                start = 1 + f.pairs[0].approach
                for i in range(101):
                    t = start + i * 0.0099 * duration
                    f.tick(t, t)
                    self.assertGreaterEqual(b.x - a.x, GAP * f.size)
                    self.assertGreaterEqual(a.x, 16)
                    self.assertLessEqual(b.x, 624)
                    self.assertEqual(a.phase, b.phase)
                    if kind != 'chase':
                        self.assertAlmostEqual(b.x - a.x, TOGETHER * f.size)
                        self.assertEqual(pose_frame(a, 'idle', t, t)[1:], pose_frame(b, 'idle', t, t)[1:])
                f.tick(start + duration + 0.01, start + duration + 0.01)
                self.assertFalse(f.pairs)

    def test_mixed_skin_masks_and_shared_objects(self):
        for kind in DURATIONS:
            for size in (26, 32, 42, 63):
                for upside in (True, False):
                    for frame in range(8):
                        masks = []
                        for side in (-1, 1):
                            pose, idx, _ = duo_pose(kind, frame / 8, side)
                            base = Image.new('L', (4 * size, size))
                            for skin in SKINS:
                                im = sprite(skin, size, 'busy', pose, idx, False, upside)
                                x = round((1.5 + side * TOGETHER / 2) * size)
                                temp = Image.new('L', base.size)
                                temp.paste(im.getchannel('A'), (x, 0))
                                base = ImageChops.lighter(base, temp)
                            masks.append(base)
                        self.assertIsNone(ImageChops.multiply(*masks).getbbox())
                        if kind != 'chase':
                            prop = shared_prop(kind, frame, size, upside).getchannel('A')
                            self.assertTrue(prop.getbbox())
                            self.assertEqual(prop.size, (size, size))

    def test_random_allocation_on_existing_bots(self):
        f = Fleet({'robot_minimum': 6}, 900, 32)
        f.cfg['robot_shuffle'] = True
        f.sync([], 1, 1)
        for i in range(10):
            counts = [sum(b.skin == k for b in f.bots) for k in SKINS]
            self.assertEqual(counts, [2, 2, 2])
            f.shuffle_outfits()
