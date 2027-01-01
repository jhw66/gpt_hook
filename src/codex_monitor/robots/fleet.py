"""Task-bound actors. Wall time owns retirement, monotonic time owns animation."""

from dataclasses import dataclass
from random import Random

from codex_monitor.robots.activities import TRAVEL, Group, choose
from codex_monitor.robots.duos import TOGETHER, Duo
from codex_monitor.robots.sprites import SKINS

ACTIVE_RATES = {'jump': 20, 'portal': 5, 'greet': 15, 'edge': 15, 'social': 35}
IDLE_RATES = {'jump': 5, 'portal': 0, 'greet': 10, 'edge': 5, 'social': 60}
IDLE_CHANCES = {'walk': 15, 'look': 10, 'wave': 5, 'read': 3, 'tea': 3, 'stretch': 3}
IDLE_TIMES = {
    'sleep': (6, 12),
    'walk': (3, 5),
    'look': (2, 3),
    'wave': (1, 2),
    'read': (4, 7),
    'tea': (2.5, 4),
    'stretch': (1.8, 2.4),
}


# Distances are measured in robot widths. The launch gap leaves room for
# two walking robots to approach one another during a slow (100 ms) frame.
GAP = 1.04
APPROACH = 1.41
JUMP_SECONDS = 0.94
JUMP_HEIGHT = 1.32


def smooth(p):
    p = min(1, max(0, p))
    return p * p * (3 - 2 * p)


def vault(p):
    # Compress for 9% of the stride and cushion the landing for the last 9%.
    # Clear the other robot vertically before passing it horizontally.
    height = JUMP_HEIGHT * max(0, 1 - ((p - 0.5) / 0.41) ** 2)
    return smooth((p - 0.275) / 0.45), height


@dataclass(eq=False)
class Bot:
    x: float
    pinned: bool = False
    number: int = 0
    skin: str = ''
    outfit: str = ''
    row: object = None
    direction: int = 1
    ended: float | None = None
    leave: float | None = None
    walk_until: float = 0
    pause: float = 0
    wave: float = 0
    heart: float = 0
    duck: float = 0
    idle_since: float = 0
    stride: float = 0
    duet: str = ''
    group_index: int = 0
    group_size: int = 0
    phase: float = 0
    side: int = 1
    social_after: float = 0
    portal: float = 0
    action: str = ''
    start: float = 0
    duration: float = 0
    origin: float = 0
    target: float = 0
    moving: bool = False
    idle_pose: str = 'sleep'
    idle_until: float = 0

    @property
    def idle(self):
        return self.row is None or self.ended is not None

    def assign(self, row, t):
        if self.action == 'merge':
            self.x = self.origin
        self.row = row
        self.ended = self.leave = None
        self.idle_pose = 'sleep'
        self.walk_until = self.pause = self.wave = self.heart = 0
        if self.action not in ('split', 'jump', 'portal'):
            self.animate('wake', t, self.x, 0.4)

    @property
    def key(self):
        if self.row:
            return self.row.notice.thread, self.row.notice.turn

    def animate(self, action, t, target, duration):
        self.action, self.start, self.duration = action, t, duration
        self.origin, self.target = self.x, target

    def progress(self, t):
        return min(1, max(0, (t - self.start) / self.duration)) if self.action else 0

    def occupied(self):
        if self.action in ('jump', 'portal'):
            return (self.origin, self.target)
        if self.action == 'split':
            return (self.target,)
        if self.action == 'merge':
            return (self.origin,)
        return (self.x,)

    def face(self, now):
        if not self.row:
            return 'idle'
        face = self.row.notice.face
        if self.ended is not None and now - self.ended >= (6 if face in ('offline', 'failed') else 2):
            return 'idle'
        return face


class Fleet:
    def __init__(self, config, width, size, rng=None):
        self.cfg = config
        self.random = rng or Random()
        self.width, self.size = width, size
        pin = config.get('robot_home')
        saved = config.get('robot_homes') or [pin]
        self.bots = []
        self.wardrobe = Random()
        numbers = config.get('robot_slots', [])
        for i in range(self.minimum):
            pos = saved[i] if isinstance(saved, list) and i < len(saved) else None
            fixed = isinstance(pos, (float, int)) and 0 <= pos <= 1
            x = self.clamp(width * (pos if fixed else (i + 1) / (self.minimum + 1)))
            if not fixed and not self.vacant(x):
                x = max(
                    (self.clamp(width * k / 12) for k in range(1, 12)),
                    key=lambda x: min(abs(x - b.x) for b in self.bots),
                )
            number = numbers[i] if isinstance(numbers, list) and i < len(numbers) else None
            self.add(Bot(x, fixed, direction=1 if i % 2 == 0 else -1), number)
        self.last = None
        self.contacts = set()
        self.pairs = []
        self.groups = []
        self.next_group = None
        self.next_social = None

    def add(self, b, number=None):
        used = {a.number for a in self.bots}
        if type(number) is not int or number < 1 or number in used:
            number = next(i for i in range(1, len(used) + 2) if i not in used)
        b.number = number
        self.bots.append(b)
        self.dress(b)

    def dress(self, b, reroll=False):
        default = 'random' if self.cfg.get('robot_shuffle') else self.cfg.get('robot_skin', 'pearl')
        choice = self.cfg.get('robot_outfits', {}).get(str(b.number), default)
        if choice == b.outfit and not reroll:
            return
        b.outfit = choice
        if choice == 'random':
            # Draw from the least represented looks so small groups stay varied.
            candidates = [k for k in SKINS if k != b.skin]
            counts = {k: sum(a.skin == k for a in self.bots if a is not b) for k in candidates}
            b.skin = self.wardrobe.choice([k for k in candidates if counts[k] == min(counts.values())])
        else:
            b.skin = choice if choice in SKINS else 'pearl'

    def shuffle_outfits(self):
        group = [b for b in self.bots if b.outfit == 'random']
        if len(group) == 1:
            self.dress(group[0], reroll=True)
            return
        for b in group:
            b.skin = ''
        self.wardrobe.shuffle(group)
        for b in group:
            self.dress(b, reroll=True)

    def set_outfit(self, b, choice):
        if b not in self.bots:
            return
        outfits = self.cfg.setdefault('robot_outfits', {})
        if choice == 'default':
            outfits.pop(str(b.number), None)
        else:
            outfits[str(b.number)] = choice
        self.dress(b, reroll=choice == 'random')

    def clamp(self, x):
        return min(self.width - self.size / 2, max(self.size / 2, x))

    def resize(self, width, size):
        for activity in self.pairs + self.groups:
            self.finish_activity(activity, self.last or 0)
        ratio = width / self.width
        self.width, self.size = width, size
        for b in self.bots:
            b.x = self.clamp(b.x * ratio)
            b.action = ''
        for b in sorted(self.bots, key=lambda b: b.pinned):
            b.x = self.free_position(b.x, b)

    def home(self):
        keep = [b for b in self.bots if b.leave is None]
        if len(keep) == 1:
            b = keep[0]
            return round(b.x / self.width, 6) if b.pinned else None
        if len(keep) <= self.minimum:
            return None
        return self.cfg.get('robot_home')

    def vacant(self, x, exclude=None):
        return all(
            abs(slot - x) >= self.size * GAP - 1e-6
            for b in self.bots
            if b is not exclude
            for slot in b.occupied()
        )

    def free_position(self, x, bot):
        x = self.clamp(x)
        if self.vacant(x, bot):
            return x
        candidates = [
            self.clamp(slot + sign * self.size * GAP)
            for b in self.bots
            if b is not bot
            for slot in b.occupied()
            for sign in (-1, 1)
        ]
        return min((v for v in candidates if self.vacant(v, bot)), key=lambda v: abs(v - x), default=x)

    def spawn(self, t):
        # Extend a group from a free shoulder, never fly through its middle.
        # New siblings can grow out of an earlier split's destination.
        slots = [(x, b) for b in self.bots for x in b.occupied()]
        self.random.shuffle(slots)
        for origin, parent in slots:
            for sign in (-parent.direction, parent.direction):
                dest = self.clamp(origin + sign * self.size * 1.16)
                if not self.vacant(dest):
                    continue
                b = Bot(origin, direction=sign)
                b.animate('split', t, dest, 0.46)
                self.add(b)
                return b
        # When the edge is saturated, retain every chat and use the widest gap.
        positions = sorted(x for x, _ in slots)
        gaps = [(right - left, (left + right) / 2) for left, right in zip(positions, positions[1:])]
        b = Bot(max(gaps, default=(0, self.width / 2))[1])
        b.animate('split', t, b.x, 0.46)
        self.add(b)
        return b

    def merge(self, b, t):
        # A faraway companion should not pull a departing robot across other
        # tasks or a pointer. Fold into place if no immediate neighbor is free.
        peers = [a for a in self.bots if a is not b]
        peer = min(peers, key=lambda a: abs(a.x - b.x), default=None)
        x = b.x
        if peer and not peer.action and peer.leave is None and abs(peer.x - x) < 1.65 * self.size:
            x = peer.x
        b.animate('merge', t, x, 0.55)

    @property
    def minimum(self):
        count = self.cfg.get('robot_minimum', 1)
        return min(6, max(1, count)) if type(count) is int else 1

    def homes(self):
        residents = [b for b in self.bots if b.leave is None]
        if len(residents) > self.minimum:
            # Split actors are temporary. Do not overwrite the last saved layout.
            return self.cfg.get('robot_homes', [])
        return [round(b.x / self.width, 6) if b.pinned else None for b in residents]

    def sync(self, rows, now, t):
        live = {(r.notice.thread, r.notice.turn): r for r in rows if not r.finished}
        results = {(r.notice.thread, r.notice.turn): r for r in rows if r.finished}
        before = sum(b.outfit == 'random' for b in self.bots)
        for b in self.bots:
            self.dress(b)
            if b.key in live:
                row = live.pop(b.key)
                if b.idle:
                    b.assign(row, t)
                else:
                    b.row = row
            elif not b.idle:
                result = results.get(b.key)
                b.row = result
                b.ended = result.end if result and result.end else now
                if b.action not in ('jump', 'portal'):
                    b.action = ''
                b.idle_pose = 'sleep'
                b.idle_until = 0
                b.wave = 0

        if sum(b.outfit == 'random' for b in self.bots) > before + 1:
            self.shuffle_outfits()

        # Keep bindings stable, then reuse unassigned actors, including those
        # resting before a farewell. Only split when the entire pool is busy.
        pool = sorted((b for b in self.bots if b.idle), key=lambda b: (b.leave is not None, b.ended or 0))
        for row in live.values():
            b = pool.pop(0) if pool else self.spawn(t)
            b.assign(row, t)

        # Reserve only the shortfall after counting working and waiting tasks.
        # Prefer existing residents over actors already counting down to leave.
        needed = max(0, self.minimum - (len(self.bots) - len(pool)))
        pool.sort(key=lambda b: (b.leave is None, b.ended or 0, b.pinned), reverse=True)
        for i, b in enumerate(pool):
            if i < needed:
                if b.leave is not None:
                    b.leave = None
                    if b.action == 'merge':
                        b.x = b.origin
                    if b.action not in ('jump', 'portal'):
                        b.action = ''
                    b.wave = 0
            elif b.leave is None:
                if b.ended is None:
                    b.leave = now
                else:
                    delay = 120 if b.pinned else 6 if b.face(now) in ('failed', 'offline') else 2
                    b.leave = max(now, b.ended + delay)
                if b.action not in ('jump', 'portal'):
                    b.action = ''
                b.idle_pose = 'sleep'
        for _ in range(needed - len(pool)):
            self.spawn(t)

    def idle_step(self, b, t, dt):
        if t >= b.idle_until:
            b.idle_since = t
            roll = self.random.random() * 100
            b.idle_pose = 'sleep'
            for pose, default in IDLE_CHANCES.items():
                roll -= self.cfg.get('robot_idle_' + pose, default)
                if roll < 0:
                    if pose != 'walk' or not b.pinned:
                        b.idle_pose = pose
                    break
            b.idle_until = t + self.random.uniform(*IDLE_TIMES[b.idle_pose])
        if b.idle_pose == 'walk' and not b.pinned:
            self.walk(b, t, dt * 0.4)

    def rate(self, b, key):
        if b.idle:
            return self.cfg.get('robot_idle_' + key, IDLE_RATES[key])
        return self.cfg.get('robot_' + key, ACTIVE_RATES[key])

    def chance(self, b, key):
        return self.random.random() * 100 < self.rate(b, key)

    def teleport(self, b, t, x):
        b.animate('portal', t, x, 0.75)
        b.portal = t + self.cfg.get('robot_cooldown', 30)

    def walk(self, b, t, dt):
        if t < b.pause:
            return
        if t >= b.walk_until:
            if b.walk_until:
                b.pause = t + self.random.uniform(1, 3) * self.cfg.get('robot_pause', 1)
            b.walk_until = max(t, b.pause) + self.random.uniform(4, 8)
            if t < b.pause:
                return
        x = b.x + b.direction * self.size * self.cfg.get('robot_speed', 0.5) * dt
        if self.clamp(x) != x:
            dest = self.width - self.clamp(x)
            if t >= b.portal and self.vacant(dest, b) and self.chance(b, 'edge'):
                self.teleport(b, t, dest)
            else:
                b.direction *= -1
        elif self.vacant(x, b):
            b.stride = (b.stride + abs(x - b.x) / self.size * 2) % 1
            b.x = x
            b.moving = True
        else:
            # A third robot may approach a reserved landing spot mid-flight.
            b.direction *= -1
            b.pause = t + 0.24

    def available(self, bot, t):
        return (
            not bot.pinned
            and not bot.action
            and not bot.duet
            and bot.leave is None
            and t >= max(bot.social_after, bot.duck, bot.pause, bot.heart, bot.wave)
            and bot.idle
        )

    def clear_stage(self, actors, t):
        if any(not self.available(bot, t) for bot in actors):
            return False
        lo, hi = actors[0].x, actors[-1].x
        gap = self.size * GAP - 1e-6
        if any(b.x - a.x < gap for a, b in zip(actors, actors[1:])):
            return False
        for bot in self.bots:
            if bot in actors:
                continue
            if (
                bot.action == 'jump'
                and min(bot.origin, bot.target) <= hi
                and max(bot.origin, bot.target) >= lo
            ):
                return False
            if any(lo - gap < x < hi + gap for x in bot.occupied()):
                return False
        return True

    def start_group(self, bots, t, kind):
        actors = tuple(sorted(bots, key=lambda b: b.x))
        if not 3 <= len(actors) <= 6 or not self.clear_stage(actors, t):
            return False
        direction = self.random.choice((-1, 1))
        if kind == 'parade':
            slots = [slot for b in self.bots if b not in actors for slot in b.occupied()]

            def room(sign):
                leader = actors[-1] if sign == 1 else actors[0]
                end = leader.x + sign * TRAVEL * self.size
                return self.clamp(end) == end and all(
                    (x - end) * sign >= GAP * self.size for x in slots if (x - leader.x) * sign > 0
                )

            if not room(direction):
                direction = -direction
            if not room(direction):
                return False
        self.groups.append(
            Group(
                actors, kind, t, direction, tuple(b.x for b in actors), tuple((b.key, b.idle) for b in actors)
            )
        )
        for i, bot in enumerate(actors):
            bot.group_index = i
            bot.group_size = len(actors)
            bot.duet = kind
            bot.phase = 0
            bot.direction = direction
            bot.moving = False
        return True

    def gather(self, ordered, now, t, held):
        # Never bridge a pinned, waiting, held, or otherwise occupied robot.
        runs = []
        run = []
        for b in ordered:
            if b is held or not self.available(b, t) or b.face(now) != 'idle':
                run = []
                continue
            if not run:
                run = []
                runs.append(run)
            run.append(b)
        eligible = [r for r in runs if len(r) >= 3]
        if not eligible:
            return
        run = self.random.choice(eligible)
        kind = choose(self.cfg, 'group', self.random)
        if kind:
            length = self.random.randint(3, min(6, len(run)))
            start = self.random.randint(0, len(run) - length)
            self.start_group(run[start : start + length], t, kind)

    def start_duo(self, a, b, t, kind):
        left, right = sorted((a, b), key=lambda bot: bot.x)
        actors = (left, right)
        if not self.clear_stage(actors, t):
            return False
        width = right.x - left.x
        others = [slot for bot in self.bots if bot not in actors for slot in bot.occupied()]
        direction = self.random.choice((-1, 1))
        if kind == 'chase':
            space = {
                -1: left.x - max([self.size * 0.5] + [x + GAP * self.size for x in others if x < left.x]),
                1: min([self.width - self.size * 0.5] + [x - GAP * self.size for x in others if x > right.x])
                - right.x,
            }
            if space[direction] < 2.5 * self.size:
                direction = -direction
            if space[direction] < 2.5 * self.size:
                return False
        speed = self.cfg.get('robot_speed', 0.5)
        approach = max(0.26, abs(width / self.size - TOGETHER) * 0.6 / speed)
        pair = Duo(
            left,
            right,
            kind,
            direction,
            t,
            approach,
            left.x,
            right.x,
            tuple((bot.key, bot.idle) for bot in actors),
        )
        self.pairs.append(pair)
        for bot, side in zip(actors, (-1, 1)):
            bot.duet = 'approach'
            bot.side = side
            bot.moving = False
            bot.direction = -side
        return True

    def finish_activity(self, pair, t):
        if isinstance(pair, Group):
            self.groups.remove(pair)
        else:
            self.pairs.remove(pair)
        for bot in pair.actors:
            bot.duet = ''
            if not bot.group_size:
                bot.direction = bot.side
            bot.group_size = 0
            bot.social_after = t + 12
            bot.pause = max(bot.pause, t + 0.25)
            bot.idle_until = 0

    def advance_activities(self, now, t, held):
        for pair in self.pairs + self.groups:
            actors = pair.actors
            if any(
                bot is held
                or bot.pinned
                or bot.action
                or bot.leave is not None
                or bot.face(now) != 'idle'
                or (bot.key, bot.idle) != binding
                for bot, binding in zip(actors, pair.bindings)
            ):
                self.finish_activity(pair, t)
                continue
            approach, p, xs = pair.positions(t, self.size)
            # Test the full swept interval, even on a late frame. The entire
            # formation stops together if any part of its path is blocked.
            lo = min(actors[0].x, xs[0])
            hi = max(actors[-1].x, xs[-1])
            gap = self.size * GAP - 1e-6
            blocked = any(
                lo - gap < slot < hi + gap
                for bot in self.bots
                if bot not in actors
                for slot in bot.occupied()
            )
            if blocked or lo < self.size / 2 or hi > self.width - self.size / 2:
                self.finish_activity(pair, t)
                continue
            for bot, x in zip(actors, xs):
                bot.stride = (bot.stride + abs(bot.x - x) / self.size * 2) % 1
                bot.x = x
                bot.duet = pair.kind if approach >= 1 else 'approach'
                if bot.duet == 'chase':
                    bot.direction = pair.direction
                bot.phase = p
            if p >= 1:
                self.finish_activity(pair, t)

    def socialize(self, a, b, t):
        kind = choose(self.cfg, 'pair', self.random)
        return bool(kind and self.start_duo(a, b, t, kind))

    def meet(self, a, b, t):
        if not a.moving and not b.moving:
            return
        if not a.moving:
            a, b = b, a
        direction = 1 if a.x <= b.x else -1
        if a.direction != direction and (not b.moving or b.direction == direction):
            return
        dest = self.clamp(b.x + direction * self.size * 1.32)
        roll = self.random.random() * 100
        jump = self.rate(a, 'jump')
        if self.vacant(dest, a):
            if roll < jump and abs(a.x - b.x) >= self.size * 1.2 and abs(dest - b.x) >= self.size * 1.2:
                a.animate('jump', t, dest, JUMP_SECONDS)
                b.pause = max(b.pause, t + JUMP_SECONDS + 0.12)
                if b.moving:
                    b.duck = t + JUMP_SECONDS * 0.82
                a.direction = direction
                return
            if jump <= roll < jump + self.rate(a, 'portal') and t >= a.portal:
                self.teleport(a, t, dest)
                a.direction = direction
                return
        if b.moving and self.socialize(a, b, t):
            return
        greeting = choose(self.cfg, 'greet', self.random) if b.moving else None
        if greeting:
            a.pause = b.pause = t + 1.15
            if greeting == 'love':
                a.heart = b.heart = a.pause
            else:
                a.wave = b.wave = a.pause
        a.direction = -direction
        if b.moving:
            b.direction = direction

    def tick(self, now, t, held=None):
        dt = 0 if self.last is None else min(0.1, t - self.last)
        self.last = t
        self.advance_activities(now, t, held)
        if self.next_social is None:
            self.next_social = t + 8
        gathering = t >= self.next_social
        if gathering:
            self.next_social = t + self.random.uniform(12, 22)
        for b in self.bots[:]:
            b.moving = False
            if b.duet:
                continue
            if b is held and b.action not in ('jump', 'portal'):
                continue
            if b.leave is not None and now >= b.leave:
                if now >= b.leave + 1.2:
                    self.bots.remove(b)
                    continue
                b.wave = t + 0.2
                if now >= b.leave + 0.65 and not b.action:
                    if b.pinned:
                        b.animate('merge', t, b.x, 0.55)
                    else:
                        self.merge(b, t)
            if b.action:
                p = b.progress(t)
                if b.action == 'jump':
                    f = vault(p)[0]
                elif b.action == 'portal':
                    f = float(p >= 0.5)
                else:
                    f = smooth(p)
                b.x = self.clamp(b.origin + (b.target - b.origin) * f)
                if p >= 1:
                    b.action = ''
            elif b.idle and b.leave is None and b.face(now) == 'idle':
                self.idle_step(b, t, dt)
        ordered = sorted(self.bots, key=lambda b: b.x)
        if self.next_group is None:
            self.next_group = t + 5
        if t >= self.next_group:
            self.next_group = t + self.random.uniform(24, 38)
            self.gather(ordered, now, t, held)
        contacts = set()
        for a, b in zip(ordered, ordered[1:]):
            if a.action or b.action or a.duet or b.duet:
                continue
            pair = frozenset((a, b))
            if b.x - a.x < self.size * (1.72 if pair in self.contacts else APPROACH):
                if pair not in self.contacts:
                    self.meet(a, b, t)
                if pair in self.contacts or a.moving or b.moving:
                    contacts.add(pair)
                if pair in self.contacts and b.x - a.x < self.size * 1.13:
                    # A boundary or third actor may turn a robot back into a
                    # recent encounter. Separate without rerolling effects.
                    if a.moving:
                        a.direction = -1
                    if b.moving:
                        b.direction = 1
        self.contacts = contacts
        if gathering:
            # Choose a neighboring idle pair fairly. Widely spaced residents
            # may walk in to meet without waiting for a chance collision.
            candidates = [
                (a, b)
                for a, b in zip(ordered, ordered[1:])
                if held not in (a, b)
                and a.idle
                and b.idle
                and a.face(now) == b.face(now) == 'idle'
                and not (a.pinned or b.pinned or a.duet or b.duet)
                and max(a.social_after, b.social_after) <= t
            ]
            if candidates:
                self.socialize(*self.random.choice(candidates), t)
