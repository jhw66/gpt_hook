import unittest
from random import Random

from codex_monitor.robots.fleet import Fleet
from codex_monitor.robots.sprites import SKINS, sprite
from codex_monitor.ui.companion import Notice
from codex_monitor.ui.topbar import Activity


def row(key, end=None):
    return Activity(Notice(key, key, key, 'done' if end else 'busy', ''), '', '', not end, bool(end), end)


class FleetTests(unittest.TestCase):
    def setUp(self):
        self.f = Fleet({}, 1000, 32, Random(1))
        self.f.sync([row('a'), row('b')], 0, 0)
        self.a, self.b = self.f.bots

    def test_split_identity_and_retirement(self):
        a, b = self.a, self.b
        self.assertEqual((b.x, b.action), (a.x, 'split'))
        self.f.sync([row('b'), row('a')], 1, 1)
        self.assertEqual(a.key, ('a', 'a'))
        a.pinned = b.pinned = True
        b.x = 730
        self.f.sync([row('a', 10), row('b')], 11, 11)
        self.f.sync([row('b', 70)], 71, 71)
        self.f.tick(129, 129)
        self.assertEqual(len(self.f.bots), 2)
        self.f.tick(130, 130)
        self.assertGreater(a.wave, 130)
        self.f.tick(132, 132)
        self.assertEqual(self.f.bots, [b])
        self.assertEqual(b.face(132), 'idle')
        home = Fleet({'robot_home': self.f.home()}, 2000, 32).bots[0]
        self.assertTrue(home.pinned)
        self.assertEqual(home.x, 1460)

    def test_resume_and_hover(self):
        self.f.sync([row('a', 1), row('b')], 1, 1)
        self.f.sync([row('a'), row('b')], 2, 2)
        for i in range(100):
            self.f.tick(i, i, self.a)
        self.assertEqual(self.a.x, 500)
        self.assertIsNone(self.a.leave)
        self.assertEqual(len(self.f.bots), 2)

    def test_resume_after_last_finish_leaves_only_one_sleeper(self):
        self.a.pinned = self.b.pinned = True
        self.f.sync([row('a', 5), row('b')], 6, 6)
        self.f.sync([row('b', 15)], 16, 16)
        self.f.sync([row('a')], 20, 20)
        self.assertIsNone(self.a.leave)
        self.assertEqual(self.b.leave, 135)
        self.f.sync([row('a', 45)], 46, 46)
        self.f.tick(140, 140)
        self.assertEqual(self.f.bots, [self.a])

    def test_crossing_and_boundary(self):
        a, b = self.a, self.b
        a.action = b.action = ''
        a.moving = True
        b.x = 542
        b.pinned = True
        for jump, portal, action in [(0, 0, ''), (100, 0, 'jump'), (0, 100, 'portal')]:
            self.f.cfg.update(robot_jump=jump, robot_portal=portal)
            a.direction = 1
            self.f.meet(a, b, 10)
            self.assertEqual(a.action, action)
        self.f.tick(11, 11)
        self.assertGreater(a.x, b.x)
        self.f.cfg.update(robot_edge=100)
        a.x = 984
        self.f.walk(a, 15, 0.1)
        self.assertEqual(a.direction, -1)
        a.walk_until = 50
        a.direction = 1
        self.f.walk(a, 41, 0.1)
        self.assertEqual(a.action, 'portal')

    def test_many_tasks_stay_in_bounds(self):
        self.f.sync([row(str(i)) for i in range(24)], 1, 1)
        for i in range(900):
            self.f.tick(i / 10, i / 10)
            for b in self.f.bots:
                self.assertTrue(16 <= b.x <= 984)
        self.assertEqual(len(self.f.bots), 24)

    def test_floor_and_overflow(self):
        for floor in range(1, 7):
            f = Fleet({'robot_minimum': floor}, 1000, 32, Random(1))
            original = set(f.bots)
            self.assertEqual(len(original), floor)
            for n in range(1, floor + 1):
                f.sync([row(str(i)) for i in range(n)], n, n)
                self.assertEqual(set(f.bots), original)
                self.assertEqual(sum(not b.idle for b in f.bots), n)
            f.sync([row(str(i)) for i in range(9)], 9, 9)
            self.assertEqual(len(f.bots), 9)
            self.assertTrue(all(b.action == 'split' for b in set(f.bots) - original))
            for n in reversed(range(9)):
                now = 60 - 5 * n
                f.sync([row(str(i)) for i in range(n)] + [row(str(n), now)], now, now)
                f.tick(now + 4, now + 4)
                self.assertEqual(len(f.bots), max(floor, n))
            self.assertTrue(all(b.idle for b in f.bots))

    def test_reassign_resting_before_split_and_keep_pending(self):
        self.a.pinned = True
        waiting = Activity(Notice('b', 'b', 'b', 'approval', ''), '', '', False, False)
        self.f.sync([row('a', 5), waiting], 6, 6)
        self.assertEqual(self.a.leave, 125)
        self.f.sync([waiting, row('c')], 10, 10)
        self.assertEqual(self.a.key, ('c', 'c'))
        self.assertIsNone(self.a.leave)
        self.assertIs(self.b.row, waiting)
        self.f.tick(140, 140)
        self.assertEqual(len(self.f.bots), 2)

    def test_floor_change_cancels_farewell_and_preserves_pins(self):
        f = self.f
        self.a.pinned = True
        f.sync([row('a', 2), row('b')], 2, 2)
        f.cfg['robot_minimum'] = 8
        f.sync([row('b')], 3, 3)
        self.assertEqual(len(f.bots), 6)
        self.assertIsNone(self.a.leave)
        f.sync([row('b', 4)], 4, 4)
        f.tick(200, 200)
        self.assertEqual(len(f.bots), 6)
        self.assertEqual(Fleet(dict(f.cfg, robot_homes=f.homes()), 2000, 32).bots[0].x, 1000)
        f.cfg['robot_minimum'] = 0
        f.sync([], 201, 201)
        f.tick(205, 205)
        self.assertEqual(len(f.bots), 1)

    def test_resting_poses_are_distinct_on_both_edges(self):
        for skin in SKINS:
            for inverted in (True, False):
                frames = {
                    sprite(skin, 32, 'idle', pose, 2, False, inverted).tobytes()
                    for pose in ('stand', 'walk', 'look', 'wave')
                }
                self.assertEqual(len(frames), 4)

    def test_outfits_are_independent_and_stable(self):
        f = Fleet({'robot_minimum': 3, 'robot_shuffle': True}, 960, 32)
        self.assertEqual({b.skin for b in f.bots}, set(SKINS))
        a, b, c = f.bots
        f.set_outfit(b, 'mint')
        f.set_outfit(c, 'random')
        original = [bot.skin for bot in f.bots]
        for t in range(20):
            f.sync([row(str(i)) for i in range(7)], t, t)
            self.assertEqual([bot.skin for bot in f.bots[:3]], original)
            self.assertEqual(len({bot.number for bot in f.bots}), 7)
        f.set_outfit(f.bots[-1], 'sun')
        f.cfg['robot_shuffle'] = False
        f.sync([row(str(i)) for i in reversed(range(7))], 21, 21)
        self.assertEqual([a.skin, b.skin, c.skin, f.bots[-1].skin], ['pearl', 'mint', original[2], 'sun'])
        f.set_outfit(c, 'random')
        self.assertNotEqual(c.skin, original[2])

    def test_idle_distribution_speed_and_pin(self):
        f = Fleet({}, 1000, 32, Random(10))
        b = f.bots[0]
        b.walk_until = 10000
        counts = {}
        for i in range(5000):
            b.idle_until = 0
            f.idle_step(b, i, 0)
            counts[b.idle_pose] = counts.get(b.idle_pose, 0) + 1
        for pose, rate in [
            ('sleep', 61),
            ('walk', 15),
            ('look', 10),
            ('wave', 5),
            ('read', 3),
            ('tea', 3),
            ('stretch', 3),
        ]:
            self.assertAlmostEqual(counts[pose] / 50, rate, delta=2)
        f.cfg.update(robot_idle_walk=100, robot_idle_jump=0, robot_jump=35)
        b.idle_until = 0
        f.idle_step(b, 5001, 0.1)
        self.assertAlmostEqual(b.x - 500, 0.64)
        self.assertEqual(f.rate(b, 'jump'), 0)
        b.pinned = True
        x = b.x
        f.idle_step(b, 5010, 0.1)
        self.assertEqual(b.x, x)
        self.assertEqual(b.idle_pose, 'sleep')
        f.sync([row('b')], 5011, 5011)
        self.assertEqual(f.rate(b, 'jump'), 35)
