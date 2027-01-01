"""Coordinated two-robot gestures. Positions are measured in body widths."""

import math
from dataclasses import dataclass

DURATIONS = {'five': 1.35, 'book': 4.2, 'chase': 3.1, 'toast': 2.1, 'gift': 2.65}
TOGETHER = 1.12


def ease(p):
    p = max(0, min(1, p))
    return p * p * (3 - 2 * p)


def chase_offset(p, leader):
    # The follower starts later and catches up, but can never overtake.
    return 2.45 * ease((p - (0 if leader else 0.15)) / 0.85)


def duo_pose(kind, p, side, direction=1):
    if kind == 'chase':
        lead = side == direction
        distance = chase_offset(p, lead)
        if p < 0.1 and not lead:
            return 'crouch', 0, 0
        if p > 0.87 and lead:
            return 'wave', int(16 * p) % 8, 0
        pose = 'run-right' if direction == 1 else 'run-left'
        return pose, int(distance * 14) % 8, 0
    if kind in ('toast', 'gift'):
        return ('clap-left' if side == -1 else 'clap-right'), min(7, int(p * 8)), 0
    if kind == 'five':
        return (
            ('clap-left' if side == -1 else 'clap-right'),
            min(7, int(p * 8)),
            0.11 * math.sin(math.pi * p) ** 4,
        )
    return ('reader-left' if side == -1 else 'reader-right'), int(p * 16) % 8, 0


@dataclass
class Duo:
    left: object
    right: object
    kind: str
    direction: int
    start: float
    approach: float
    origin: float
    end: float
    bindings: tuple

    @property
    def actors(self):
        return self.left, self.right

    def positions(self, t, size):
        mid = (self.origin + self.end) / 2
        gap = (self.end - self.origin - size * TOGETHER) * 0.5
        fraction = ease((t - self.start) / self.approach)
        p = max(0, min(1, (t - self.start - self.approach) / DURATIONS[self.kind]))
        xs = []
        for side in (-1, 1):
            x = mid + side * (size * TOGETHER / 2 + gap * (1 - fraction))
            if self.kind == 'chase':
                x += self.direction * size * chase_offset(p, side == self.direction)
            xs.append(x)
        return fraction, p, xs
