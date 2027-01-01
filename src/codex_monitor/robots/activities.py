"""Mutually exclusive rolls and compact, ordered group choreography."""

import math
from dataclasses import dataclass

PAIRS = {'five': '击掌', 'chase': '追逐', 'book': '一起看书', 'toast': '碰杯', 'gift': '送礼物'}
GROUPS = {'ripple': '波浪欢呼', 'relay': '星光接力', 'dance': '荧光棒舞', 'parade': '小队巡游'}
GREETINGS = {'hello': '挥手问好', 'love': '相互比心'}
TIMES = {'ripple': 3.3, 'relay': 3.8, 'dance': 3.6, 'parade': 3.2}
TRAVEL = 1.45


def defaults(cfg, category):
    # Retain the frequency of earlier releases' shared social/greeting controls.
    prefix = 'robot_idle_'
    if category == 'group':
        return dict(zip(GROUPS, (15, 15, 10, 10)))
    if category == 'greet':
        total = cfg.get(prefix + 'greet', 10)
        return {'hello': total - round(total * 0.35), 'love': round(total * 0.35)}
    total = cfg.get(prefix + 'social', 60)
    keys = list(PAIRS)
    return {k: total // len(keys) + (i < total % len(keys)) for i, k in enumerate(keys)}


def rate_key(category):
    return 'robot_idle_rates_' + category


def rates(cfg, category):
    result = defaults(cfg, category)
    saved = cfg.get(rate_key(category), {})
    remaining = 100
    for key, value in result.items():
        n = saved.get(key, value) if isinstance(saved, dict) else value
        result[key] = max(0, min(remaining, n if type(n) is int else value))
        remaining -= result[key]
    return result


def choose(cfg, category, rng):
    roll = rng.random() * 100
    for key, value in rates(cfg, category).items():
        roll -= value
        if roll < 0:
            return key
    return None


def group_pose(kind, p, index, count, direction):
    # Use normalized time so delayed frames do not accumulate phase error.
    order = index if direction > 0 else count - 1 - index
    if kind == 'ripple':
        beat = p * 2 % 1
        q = (beat - 0.60 * order / (count - 1)) / 0.40
        if 0 < q < 1:
            pulse = math.sin(math.pi * q)
            return 'cheer', int(7 * q + 0.5), 0.20 * pulse
        return 'crouch', 0, 0
    if kind == 'relay':
        q = p * (count + 1) - order
        if 0 < q < 2:
            return 'star', min(7, int(q * 4)), 0.06 * math.sin(math.pi * q / 2)
        return 'look', 2 if q < 0 else 6, 0
    if kind == 'dance':
        beat = (p * 4 + index * 0.5) % 1
        return 'glow', int(beat * 8), 0.07 * abs(math.sin(beat * math.tau))
    return 'march', int(p * 24) % 8, 0.055 * abs(math.sin(p * math.pi * 6))


def march_offset(p):
    return TRAVEL * p * p * (3 - 2 * p)


@dataclass
class Group:
    actors: tuple
    kind: str
    start: float
    direction: int
    origins: tuple
    bindings: tuple

    def positions(self, t, size):
        p = max(0, min(1, (t - self.start) / TIMES[self.kind]))
        offset = self.direction * size * march_offset(p) if self.kind == 'parade' else 0
        return 1, p, [x + offset for x in self.origins]
