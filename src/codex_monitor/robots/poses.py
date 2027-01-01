"""Select a pose from one actor's state without advancing the simulation."""

import math

from codex_monitor.robots.activities import group_pose
from codex_monitor.robots.duos import duo_pose
from codex_monitor.robots.fleet import vault


def jump_pose(p):
    return ('crouch' if p < 0.10 or p > 0.90 else 'leap'), vault(p)[1]


def cheer_pose(age):
    if age < 0.9:
        return 'cheer', int(age * 9) % 8, 0.28 * abs(math.sin(age * 7)) * (1 - age / 0.9)
    return 'stand', 0, 0


def pose_frame(bot, face, t, now, focus=False, grab=False):
    """Return sprite pose, animation frame and lift in body lengths."""
    p = bot.progress(t)
    action = bot.action
    if action == 'jump':
        pose, height = jump_pose(p)
        return pose, int(p * 7), height
    if grab:
        return 'grab', int(t * 6) % 8, 0
    if bot.group_size:
        return group_pose(bot.duet, bot.phase, bot.group_index, bot.group_size, bot.direction)
    if bot.duet == 'approach':
        return 'walk', int(bot.stride * 8) % 8, 0
    if bot.duet:
        return duo_pose(bot.duet, bot.phase, bot.side, bot.direction)
    if t < bot.heart:
        return 'heart', int(t * 6) % 8, 0
    if focus or t < bot.wave:
        return 'wave', int(t * 7) % 8, 0
    if bot.leave is None and t < bot.duck:
        return 'crouch', 0, 0
    if action in ('wake', 'drop'):
        return ('stretch' if action == 'wake' else 'crouch'), int(p * 7), 0.22 * math.sin(math.pi * p)
    if face == 'done':
        # A quick cheer with a smaller settling hop, followed by a quiet smile.
        return cheer_pose(max(0, now - bot.ended))
    if bot.moving:
        return 'walk', int(bot.stride * 8) % 8, 0
    if face == 'idle':
        pose = bot.idle_pose if bot.leave is None else 'sleep'
        elapsed = t - bot.idle_since
        if pose == 'stretch':
            length = max(0.01, bot.idle_until - bot.idle_since)
            return pose, min(7, int(elapsed / length * 8)), 0
        if pose in ('look', 'wave', 'read', 'tea'):
            rate = {'look': 4, 'wave': 6, 'read': 3, 'tea': 2.5}[pose]
            return pose, int(elapsed * rate) % 8, 0
        return 'stand', int(elapsed * 2) % 8, 0
    if face == 'busy':
        return 'type', int(t * 6) % 8, 0
    if face in ('question', 'approval'):
        return 'think', int(t * 3) % 8, 0
    return 'stand', int(t * 8) % 8 if face in ('retry', 'offline') else 0, 0
