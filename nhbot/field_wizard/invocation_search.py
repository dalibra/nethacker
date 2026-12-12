"""Locate the invocation square using normal trap detection and the hero's explored maze."""

import re
import numpy as np
from nle import nethack as nh

from .ascent_route import AscentRoute
from .endgame import VIBRATING, inventory, kind, position, text
from .tower_route import DIRECTIONS, O, distance


class InvocationSearch:
    def __init__(self):
        self.route = AscentRoute()
        self.route.avoid_falls = True
        self.orb_input = None
        self.next_jump = -1
        self.scry = {}
        self.scrying = None
        self.hardfloors = set()
        self.dug = None
        self.previous = None

    def _walk(
        self, obs, tower, level, pos, terrain, bag, points, walking, diagonal, dis
    ):
        if pos in points or not points:
            return None
        reachable = [p for p in points if dis[p] > 0]
        if reachable:
            target = min(reachable, key=lambda p: (int(dis[p]), p))
            step = self.route._step(
                obs, level, pos, terrain, bag, target, walking, diagonal, dis
            )
        else:
            step = self.route._through_walls(
                obs, level, pos, points, terrain, bag, walking
            )
        if self.route.motion.held_keys:
            tower.held_keys = self.route.motion.held_keys
        if self.route.last_action and step is not None:
            self.previous = (
                *self.route.last_action,
                int(obs["blstats"][nh.NLE_BL_TIME]),
            )
        return step

    def key(self, obs, tower):
        level, pos = position(obs)
        msg = text(obs["message"]).lower()
        bl = obs["blstats"]
        now = int(bl[nh.NLE_BL_TIME])
        if level[0] != 1 or level == tower.sanctum or tower.ritual_keys.ritual.opened:
            return None
        glyphs = obs["glyphs"]
        bag = inventory(obs)
        held = {kind(raw) for _, raw in bag}
        if "amulet" in held or not {"holder", "book", "bell"} <= held:
            return None
        squares = tower.ritual_keys.ritual.squares
        spots = np.argwhere(glyphs == VIBRATING)
        if len(spots) and not int(bl[nh.NLE_BL_CONDITION]) & nh.BL_MASK_HALLU:
            squares[level] = tuple(map(int, spots[0]))
        if pos == squares.get(level) or (level, pos) in tower.ritual_keys.ritual.opened:
            return None
        if self.orb_input is not None:
            if "to what level" in msg and self.orb_input:
                key = self.orb_input.pop(0)
                if not self.orb_input:
                    self.orb_input = None
                return key
            if any(obs["misc"]):
                return ord(" ") if obs["misc"][2] else None
            self.orb_input = None
        if self.scrying:
            if level != self.scrying:
                self.scrying = None
            elif "what do you look for" in msg or "what do you want to look for" in msg:
                return ord("^")
            elif "trap of interest" in msg or "for instructions type" in msg:
                self.scrying = None
                return 27
            elif obs["misc"][2]:
                return ord(" ")
            elif not any(obs["misc"]):
                self.scrying = None
        if any(obs["misc"]):
            return None
        stage = tower.tower_levels.get(level)
        terrain = tower._update(obs, level, pos)
        visits = self.route.visits.setdefault(
            level, np.zeros(terrain.shape, dtype=np.uint16)
        )
        visits[pos] = min(int(visits[pos]) + 1, 60000)
        if self.previous:
            old, start, dest, when = self.previous
            if old == level and start == pos:
                if "too hard" in msg:
                    self.route.hard.setdefault(level, set()).add(dest)
                elif when == now:
                    self.route.tmp_block.setdefault(level, {})[dest] = now + 8
            self.previous = None
        if (
            self.dug == level
            and "too hard" in msg
            and any(w in msg for w in ("floor", "ground", "surface"))
        ):
            self.hardfloors.add(level)
        if int(bl[nh.NLE_BL_HP]) * 2 < int(bl[nh.NLE_BL_HPMAX]):
            return None
        if any(
            0 <= pos[0] + dy < glyphs.shape[0]
            and 0 < pos[1] + dx < glyphs.shape[1]
            and 0 <= int(glyphs[pos[0] + dy, pos[1] + dx]) < nh.NUMMONS
            for dy, dx in DIRECTIONS
        ):
            return None
        walking, diagonal, dis = self.route._field(obs, level, pos, terrain, bag)
        known = squares.get(level)
        if known is not None:
            return self._walk(
                obs, tower, level, pos, terrain, bag, [known], walking, diagonal, dis
            )
        if stage is not None or level[1] < 19:
            orb = tower._item(bag, ["orb of fate"])
            control = tower._item(bag, ["ring of teleport control"])
            if (
                orb
                and control
                and now >= self.next_jump
                and not int(bl[nh.NLE_BL_CONDITION])
                & (nh.BL_MASK_STUN | nh.BL_MASK_CONF)
            ):
                rings = [raw for _, raw in bag if "on left" in raw or "on right" in raw]
                if dict(bag)[control] in rings:
                    # Every ordinary Gehennom is at least twenty floors deep. Nineteen is always legal before invocation.
                    relative19 = int(bl[nh.NLE_BL_DEPTH]) - level[1] + 19
                    self.orb_input = [*map(ord, str(relative19)), 13]
                    self.next_jump = now + 120
                    return tower.queue(
                        nh.Command.INVOKE, (("what do you want to invoke",), orb)
                    )
                if len(rings) < 2:
                    hand = "r" if any("on left" in raw for raw in rings) else "l"
                    return tower.queue(
                        nh.Command.PUTON,
                        (("what do you want",), control),
                        (("ring-finger", "which hand"), ord(hand)),
                    )
            if stage is not None:
                layout = tower._layout(level, pos, terrain)
                if layout is None:
                    return None
                top, left = layout[1]
                x, y = {1: (6, 5), 2: (14, 11), 3: (25, 11)}[stage]
                target = top + y, left + x
                if pos == target:
                    if stage < 3:
                        tower.pending = level, stage + 1
                    return ord(">")
                return tower._move(obs, terrain, level, pos, target, bag)
            if level not in self.hardfloors and terrain[pos] not in (
                O + 23,
                O + 24,
                O + 32,
                O + 41,
            ):
                pick = tower._item(bag, ["pick-axe", "mattock"])
                if pick:
                    self.dug = level
                    return tower.queue(
                        nh.Command.APPLY,
                        (("what do you want",), pick),
                        (("direction", "dig"), ord(">")),
                    )
            return tower._survey_tower(obs, level, pos, terrain, bag, descend_only=True)
        down = [tuple(map(int, p)) for p in np.argwhere(terrain == O + 24)]
        if pos in down:
            return ord(">")
        if down:
            return self._walk(
                obs, tower, level, pos, terrain, bag, down, walking, diagonal, dis
            )
        if now >= self.scry.get(level, -1):
            orb = next(
                (
                    letter
                    for letter, raw in bag
                    if "orb of fate" in raw
                    and not re.search(r"\(\d+:0\)|\bcursed\b", raw)
                ),
                None,
            )
            if orb and not int(bl[nh.NLE_BL_CONDITION]) & (
                nh.BL_MASK_HALLU | nh.BL_MASK_BLIND | nh.BL_MASK_CONF
            ):
                self.scrying = level
                self.scry[level] = now + 70
                return tower.queue(nh.Command.APPLY, (("what do you want",), orb))
        # mkmaze.c chooses an unoccupied room/corridor away from the upstairs, outside its line, column and diagonals.
        eligible = np.zeros(terrain.shape, dtype=bool)
        eligible[6:17, 6:73] = True
        up = np.argwhere(terrain == O + 23)
        if len(up):
            y, x = map(int, up[0])
            iy, ix = np.indices(terrain.shape)
            dy, dx = abs(iy - y), abs(ix - x)
            eligible &= (np.maximum(dy, dx) > 11) & (dy != 0) & (dx != 0) & (dy != dx)
        targets = [
            tuple(map(int, p))
            for p in np.argwhere(eligible & (dis > 0) & (visits == 0))
        ]
        if not targets:
            targets = [
                tuple(map(int, p)) for p in np.argwhere((dis > 0) & (visits == 0))
            ]
        if not targets:
            targets = [
                tuple(map(int, p))
                for p in np.argwhere(eligible & (terrain == 0))
                if tuple(map(int, p)) not in self.route.hard.get(level, ())
            ]
        return self._walk(
            obs, tower, level, pos, terrain, bag, targets, walking, diagonal, dis
        )
