import math
import unittest
from random import Random

from PIL import Image, ImageChops

from codex_monitor.robots.fleet import GAP, JUMP_HEIGHT, JUMP_SECONDS, Fleet, vault
from codex_monitor.robots.poses import pose_frame
from codex_monitor.robots.sprites import SKINS, sprite
from codex_monitor.ui.pages.robot_preview import SAMPLES

from .test_fleet import row


class MotionTests(unittest.TestCase):
    def pair(self, side=1):
        fleet = Fleet({'robot_minimum': 2, 'robot_jump': 100}, 800, 32, Random(3))
        fleet.sync([row('a'), row('b')], 0, 0)
        a, b = fleet.bots
        a.action = b.action = ''
        a.x, b.x = 400 - side * 32 * 1.21, 400
        a.moving = b.moving = True
        a.direction, b.direction = side, -side
        fleet.meet(a, b, 1)
        self.assertEqual(a.action, 'jump')
        return fleet, a, b

    def test_jump_masks_clear_the_other_sprite_and_window_edges(self):
        for skin in SKINS:
            for inverted in (False, True):
                for size in (26, 32, 42, 63):

                    def mask(pose):
                        im = sprite(skin, size, 'busy', pose, 2, False, inverted)
                        return im.getchannel('A').point(lambda v: 255 if v >= 115 else 0)

                    other = mask('walk')
                    poses = {pose: mask(pose) for pose in ('leap', 'crouch')}
                    band = math.ceil((1 + JUMP_HEIGHT) * size)
                    for i in range(101):
                        p = i / 100
                        f, height = vault(p)
                        dx = round((2 * f - 1) * 1.2 * size)
                        dy = round(height * size)
                        self.assertLessEqual(dy + size, band)
                        tmp = Image.new('L', other.size)
                        tmp.paste(
                            poses['leap' if 0.1 <= p <= 0.9 else 'crouch'], (dx, dy if inverted else -dy)
                        )
                        self.assertIsNone(
                            ImageChops.multiply(tmp, other).getbbox(), (skin, inverted, size, p)
                        )

    def test_jump_reserves_both_ends_and_survives_completion(self):
        for side in (-1, 1):
            f, a, b = self.pair(side)
            self.assertFalse(f.vacant(a.origin))
            self.assertFalse(f.vacant(a.target))
            for i in range(101):
                t = 1 + i * JUMP_SECONDS / 100
                if i == 40:
                    f.sync([row('a', t), row('b')], t, t)
                    self.assertEqual(a.action, 'jump')
                f.tick(t, t)
                self.assertEqual(b.x, 400)
                if abs(a.x - b.x) < f.size:
                    self.assertGreater(vault(a.progress(t))[1], 1)
            self.assertGreater((a.x - b.x) * side, 32)

    def test_exit_blocked_and_drop_snaps_to_free_ground(self):
        f, a, b = self.pair()
        a.action = ''
        b.x = 760
        a.x = b.x - 42
        f.meet(a, b, 2)
        self.assertFalse(a.action)
        self.assertEqual(a.direction, -1)
        self.assertGreaterEqual(abs(f.free_position(b.x, a) - b.x), f.size * GAP - 1e-5)

    def test_gestures_and_idle_props(self):
        f, a, b = self.pair()
        self.assertEqual(pose_frame(b, 'busy', 1.2, 1.2)[0], 'crouch')
        self.assertEqual(pose_frame(a, 'busy', 1.4, 1.4)[0], 'leap')
        a.action = ''
        a.moving = False
        a.pinned = True
        self.assertEqual(pose_frame(a, 'busy', 3, 3)[0], 'type')
        self.assertEqual(pose_frame(a, 'approval', 3, 3)[0], 'think')
        a.heart = 3.6
        self.assertEqual(pose_frame(a, 'busy', 3, 3, True)[0], 'heart')
        self.assertEqual(pose_frame(a, 'busy', 3, 3, True, True)[0], 'grab')
        a.ended = 4
        self.assertEqual(pose_frame(a, 'done', 4.2, 4.2)[0], 'cheer')
        self.assertEqual(pose_frame(a, 'done', 5, 5)[2], 0)
        for pose in ('tea', 'stretch', 'read'):
            a.idle_pose = pose
            a.idle_since, a.idle_until = 7, 10
            self.assertEqual(pose_frame(a, 'idle', 8, 8)[0], pose)
        for skin in SKINS:
            for pose in SAMPLES.keys() - {'jump'}:
                frames = {sprite(skin, 32, 'busy', pose, i).tobytes() for i in range(8)}
                self.assertGreater(len(frames), 1, (skin, pose))

    def test_splits_and_merges_use_local_space_only(self):
        f = Fleet({}, 1600, 32, Random(72))
        f.sync([row(str(i)) for i in range(24)], 1, 1)
        for b in f.bots:
            self.assertLessEqual(abs(b.target - b.origin), 1.16 * f.size + 0.001)
        f.tick(2, 2)
        ordered = sorted(f.bots, key=lambda a: a.x)
        for left, right in zip(ordered, ordered[1:]):
            self.assertGreaterEqual(right.x - left.x, f.size * GAP - 0.001)
        a, b, c = ordered[:3]
        f.bots = [a, b, c]
        f.merge(a, 3)
        self.assertEqual(a.target, b.x)
        a.action = ''
        b.leave = 4
        f.merge(a, 4)
        self.assertEqual(a.target, a.x)
        a.action = ''
        f.bots = [a, c]
        f.merge(a, 5)
        self.assertEqual(a.target, a.x)

    def test_dense_traffic_never_shares_a_landing_spot(self):
        f = Fleet(
            dict(
                robot_minimum=6,
                robot_speed=0.85,
                robot_idle_jump=70,
                robot_idle_portal=20,
                robot_idle_walk=100,
                robot_idle_social=0,
                robot_idle_rates_group=dict(ripple=0, relay=0, dance=0, parade=0),
            ),
            400,
            32,
            Random(22),
        )
        seen = set()
        for i in range(2500):
            t = i * 0.04
            f.tick(t, t)
            slots = sorted(x for b in f.bots for x in b.occupied())
            self.assertGreaterEqual(min(b - a for a, b in zip(slots, slots[1:])), 32 * GAP - 1e-5)
            seen.update(b.action for b in f.bots)
        self.assertTrue({'jump', 'portal'} <= seen)
