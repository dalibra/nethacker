"""Carry the Amulet back through the known dungeon and locate the Elemental portals."""

from collections import deque

import numpy as np
from nle import nethack as nh
from scipy.ndimage import maximum_filter

from .endgame import ALTAR, PORTAL, inventory, kind, position, text
from .portal_search import PortalSearch
from .tower_route import DIRECTIONS, O, WIZ, TowerRoute, distance
from .tower_layout import LAYOUT
from .utils import bfs


class AscentRoute:
    def __init__(self):
        self.motion = TowerRoute()
        self.level = None
        self.entered = {}
        self.visits = {}
        self.portals = {}
        self.possible_traps = {}
        self.thermal = {}
        self.tried = {}
        self.tmp_block = {}
        self.last_action = None
        self.moving_against_enemy = False
        self.block_count = 0
        self.bad_stairs = set()
        self.stair_source = None
        self.active = False
        self.altar_bad = set()
        self.tele_target = None
        self.cursor_mode = False
        self.searched = {}
        self.astral_targets = ()

    def _ability(self, bag, word):
        return next(
            (
                letter
                for letter, raw in bag
                if word in raw
                and "(0:0)" not in raw
                and "unpaid" not in raw
                and "cursed" not in raw.split()
            ),
            None,
        )

    def _field(self, obs, level, pos, terrain, bag):
        glyph = obs["glyphs"]
        b = obs["blstats"]
        depth = int(b[nh.NLE_BL_DEPTH])
        now = int(b[nh.NLE_BL_TIME])
        walking = (terrain >= O + 12) & (terrain < O + 65)
        walking &= ~np.isin(
            terrain,
            [O + 17, O + 18, O + 32, O + 34, O + 37, O + 38, O + 41, O + 53, O + 54],
        )
        airborne = bool(int(b[nh.NLE_BL_CONDITION]) & (nh.BL_MASK_FLY | nh.BL_MASK_LEV))
        if airborne:
            walking |= np.isin(terrain, [O + 32, O + 34, O + 41])
        occupied = (glyph >= 0) & (glyph < O)
        walking |= occupied & (
            (terrain == 0)
            | (
                (terrain > O + 11)
                & (terrain != O + 34)
                & (terrain != O + 32)
                & (terrain != O + 41)
            )
        )
        # A real boulder blocks an ordinary route. Let the detailed policy handle moving it if essential.
        walking &= glyph != nh.GLYPH_OBJ_OFF + 447
        if depth == -2 and airborne:
            walking[:, 1:] = True
        breathing = any(
            "of magical breathing" in s and "being worn" in s for _, s in bag
        )
        if depth == -4 and breathing:
            walking[:, 1:] = True
        elif depth == -4:
            walking = (terrain > O + 11) & ~np.isin(terrain, [O + 32, O + 41])
            walking |= occupied & ~np.isin(terrain, [O + 32, O + 41])
        for point, timeout in list(self.tmp_block.get(level, {}).items()):
            if now < timeout:
                walking[point] = False
        walking[pos] = True
        diagonal = walking & ~np.isin(terrain, [O + 13, O + 14, O + 15, O + 16])
        return (
            walking,
            diagonal,
            bfs(
                *pos, walkable=walking, walkable_diagonally=diagonal, can_squeeze=False
            ),
        )

    def _step(self, obs, level, pos, terrain, bag, target, walking, diagonal, dis):
        if pos == target or dis[target] < 0:
            return None
        back = bfs(
            *target, walkable=walking, walkable_diagonally=diagonal, can_squeeze=False
        )
        choices = []
        for (dy, dx), key in DIRECTIONS.items():
            n = pos[0] + dy, pos[1] + dx
            if (
                not (0 <= n[0] < walking.shape[0] and 0 < n[1] < walking.shape[1])
                or dis[n] != 1
                or back[n] < 0
            ):
                continue
            choices.append((int(back[n]), int(self.visits[level][n]), key, n))
        if not choices:
            return None
        _, _, key, p = min(choices)
        self.last_action = (level, pos, p)
        actual = int(obs["glyphs"][p])
        self.moving_against_enemy = (
            0 <= actual < nh.NUMMONS or actual == nh.GLYPH_INVISIBLE
        )
        if self.moving_against_enemy and int(obs["blstats"][nh.NLE_BL_DEPTH]) < 0:
            teleport = self._ability(bag, "wand of teleportation")
            riders = {"Death", "Famine", "Pestilence"}
            creature = nh.permonst(actual).mname if 0 <= actual < nh.NUMMONS else ""
            if teleport and creature not in riders:
                return self.motion.queue(
                    nh.Command.ZAP,
                    (("what do you want",), teleport),
                    (("direction",), ord(key)),
                )
        # Opening and unlocking doors need ordinary prompts; the shared movement helper handles both.
        if terrain[p] in (O + 15, O + 16):
            return self.motion._move(obs, terrain, level, pos, p, bag)
        return ord(key)

    def key(self, obs):
        level, pos = position(obs)
        b = obs["blstats"]
        depth = int(b[nh.NLE_BL_DEPTH])
        now = int(b[nh.NLE_BL_TIME])
        if not int(b[nh.NLE_BL_HPMAX]):
            return None
        msg = text(obs["message"]).lower()
        if self.tele_target is not None:
            if (
                "override?" in msg
            ):  # Only a checkpoint build can present this prompt; always accept the ordinary failure.
                self.tele_target = None
                self.cursor_mode = False
                return ord("n")
            if "where do you want to be teleported" in msg or "desired position" in msg:
                self.cursor_mode = True
            if self.cursor_mode:
                if obs["misc"][2] and b"--More--" in obs["tty_chars"].tobytes():
                    return ord(" ")
                y, x = map(int, obs["tty_cursor"])
                dy = self.tele_target[0] - (y - 1)
                dx = self.tele_target[1] - x
                if not (dx or dy):
                    self.cursor_mode = False
                    self.tele_target = None
                    return ord(".")
                return ord(DIRECTIONS[int(np.sign(dy)), int(np.sign(dx))])
            if any(
                w in msg
                for w in (
                    "prevents you from teleporting",
                    "disoriented for a moment",
                    "wrenching sensation",
                )
            ):
                self.tele_target = None
        bag = inventory(obs)
        amulet = next(((l, s) for l, s in bag if kind(s) == "amulet"), None)
        if not amulet:
            return None
        if depth == -5 and ("altar to" in msg or "altar dedicated to" in msg):
            import re

            m = re.search(r"\((lawful|neutral|chaotic|unaligned)\) here", msg)
            if m and m[1] != {1: "lawful", 0: "neutral", -1: "chaotic"}.get(
                int(b[nh.NLE_BL_ALIGN])
            ):
                self.altar_bad.add(pos)
        if self.level != level:
            if (
                self.stair_source is not None
                and self.level is not None
                and self.level[0] in (0, 1)
                and level[0] not in (0, 1)
                and depth > 0
            ):
                self.bad_stairs.add(self.stair_source)
            self.stair_source = None
            self.level = level
            self.entered[level] = pos
            self.last_action = None
            self.block_count = 0
        glyphs = obs["glyphs"]
        terrain = self.motion.mem.setdefault(
            level, np.zeros(glyphs.shape, dtype=np.int16)
        )
        terrain[(glyphs > O) & (glyphs < O + 65)] = glyphs[
            (glyphs > O) & (glyphs < O + 65)
        ]
        if depth == -5 and not self.astral_targets:
            y, x = self.entered[level]
            top = y - 15
            left = x - (29 if x < glyphs.shape[1] // 2 else 45)
            if (
                0 <= top
                and 0 <= left
                and left + 74 < glyphs.shape[1]
                and top + 19 < glyphs.shape[0]
            ):
                for dy, row in enumerate(LAYOUT["astral"]):
                    for dx, value in enumerate(row):
                        p = top + dy, left + dx
                        if terrain[p] == 0 and value in ".+":
                            terrain[p] = O + (15 if value == "+" else 19)
                self.astral_targets = [
                    (top + 9, left + 7),
                    (top + 5, left + 37),
                    (top + 9, left + 67),
                ]
        if terrain[pos] == 0:
            terrain[pos] = O + 19
        visits = self.visits.setdefault(level, np.zeros(glyphs.shape, dtype=np.uint16))
        if -4 <= depth <= -1:
            heat = (
                self.thermal.setdefault(level, PortalSearch(depth, glyphs.shape))
                if level not in self.thermal
                else self.thermal[level]
            )
            heat.visit(pos, now, msg)
            observed = np.argwhere(glyphs == PORTAL)
            if len(observed):
                self.portals[level] = (tuple(map(int, observed[0])), now)
            if "very greedy" in msg:
                markers = {
                    tuple(map(int, p))
                    for p in np.argwhere(glyphs == nh.GLYPH_OBJ_OFF + 410)
                }
                self.possible_traps[level] = markers
                if len(markers) == 1:
                    self.portals[level] = (next(iter(markers)), now)
        if self.motion.held_keys:
            answer = self.motion._next_prompt(obs)
            if answer is not None:
                return answer
        if "still climb?" in msg and level == (0, 1):
            return ord("y")
        if "really attack" in msg and "[yn" in msg:
            if self.last_action:
                self.tmp_block.setdefault(level, {})[self.last_action[-1]] = now + 14
            return ord("n")
        if self.active and obs["misc"][2]:
            return ord(" ")
        if "for instructions type a '?'" in msg:
            return 27
        if self.active and obs["misc"][1] and msg.startswith("call "):
            return 13
        if any(obs["misc"]):
            return None
        self.active = True
        if self.last_action is not None:
            lev, from_pos, to = self.last_action
            if level == lev and pos == from_pos and not self.moving_against_enemy:
                self.block_count += 1
                if self.block_count >= 5:
                    self.tmp_block.setdefault(level, {})[to] = now + 9
                    self.block_count = 0
            else:
                self.block_count = 0
            self.last_action = None
        visits[pos] = min(60000, int(visits[pos]) + 1)
        hp, maximum = map(int, (b[nh.NLE_BL_HP], b[nh.NLE_BL_HPMAX]))
        dangerous_illness = bool(
            int(b[nh.NLE_BL_CONDITION]) & (nh.BL_MASK_TERMILL | nh.BL_MASK_FOODPOIS)
        )
        if dangerous_illness:
            horn = self._ability(bag, "unicorn horn")
            if horn and self.tried.get((level, "horn"), -1) < now:
                self.tried[level, "horn"] = now + 2
                return self.motion.queue(
                    nh.Command.APPLY, (("what do you want",), horn)
                )
        if hp < maximum // 3 or dangerous_illness:
            heal = self._ability(bag, "of full healing") or self._ability(
                bag, "of extra healing"
            )
            if heal:
                return self.motion.queue(
                    nh.Command.QUAFF, (("what do you want",), heal)
                )
        if int(b[nh.NLE_BL_HUNGER]) >= 3 and self.tried.get((level, "food"), -1) < now:
            ration = (
                self._ability(bag, "food ration")
                or self._ability(bag, "cram ration")
                or self._ability(bag, "lembas wafer")
            )
            if ration:
                self.tried[level, "food"] = now + 40
                return self.motion.queue(
                    nh.Command.EAT, (("what do you want",), ration)
                )
        if depth == -5 and self.motion._ray_safe(bag):
            death = self._ability(bag, "wand of death")
            riders = [
                i
                for i in range(nh.NUMMONS)
                if nh.permonst(i).mname in ("Famine", "Pestilence")
            ]
            for y, x in np.argwhere(np.isin(glyphs, riders)) if death else ():
                dy, dx = int(y) - pos[0], int(x) - pos[1]
                if (dy, dx) in DIRECTIONS and self.tried.get(
                    (level, "rider"), -1
                ) < now:
                    self.tried[level, "rider"] = now + 1
                    return self.motion.queue(
                        nh.Command.ZAP,
                        (("what do you want",), death),
                        (("direction",), ord(DIRECTIONS[dy, dx])),
                    )
        if depth == -5 and self.tried.get((level, "conflict"), -1) < now:
            conflict = self._ability(bag, "ring of conflict")
            worn = [s for _, s in bag if "on left" in s or "on right" in s]
            if conflict and not any("ring of conflict" in s for s in worn):
                removable = next(
                    (
                        l
                        for l, s in bag
                        if ("on left" in s or "on right" in s)
                        and "levitation" in s
                        and "cursed" not in s.split()
                    ),
                    None,
                )
                if len(worn) == 2 and removable:
                    return self.motion.queue(
                        nh.Command.REMOVE, (("what do you want",), removable)
                    )
                if len(worn) < 2:
                    self.tried[level, "conflict"] = now + 18
                    return self.motion.queue(
                        nh.Command.PUTON,
                        (("what do you want",), conflict),
                        (
                            ("ring-finger", "which hand"),
                            ord("l" if not any("on left" in s for s in worn) else "r"),
                        ),
                    )
        if depth == -4 and self.tried.get((level, "breathing"), -1) < now:
            breathing = self._ability(bag, "amulet of magical breathing")
            if breathing and not any(
                "magical breathing" in s and "being worn" in s for _, s in bag
            ):
                neck = next(
                    (l for l, s in bag if "amulet" in s and "being worn" in s), None
                )
                if neck:
                    return self.motion.queue(
                        nh.Command.REMOVE, (("what do you want",), neck)
                    )
                self.tried[level, "breathing"] = now + 20
                return self.motion.queue(
                    nh.Command.PUTON, (("what do you want",), breathing)
                )
        wizard = [tuple(map(int, p)) for p in np.argwhere(glyphs == WIZ)]
        if (
            wizard
            and self.motion._ray_safe(bag)
            and self.tried.get((level, "wizard"), -1) < now
        ):
            p = min(wizard, key=lambda p: distance(p, pos))
            delta = (p[0] - pos[0], p[1] - pos[1])
            death = self._ability(bag, "wand of death")
            if death and delta in DIRECTIONS:
                self.tried[level, "wizard"] = now + 2
                return self.motion.queue(
                    nh.Command.ZAP,
                    (("what do you want",), death),
                    (("direction",), ord(DIRECTIONS[delta])),
                )
        if -4 <= depth <= -1 and level not in self.portals:
            conflict = any("amulet" in s and "being worn" in s for _, s in bag)
            if (
                not conflict
                and "being worn" not in amulet[1]
                and self.tried.get((level, "wear"), -1) < now
            ):
                self.tried[level, "wear"] = now + 30
                return self.motion.queue(
                    nh.Command.PUTON, (("what do you want",), amulet[0])
                )
            gold = next(
                (
                    l
                    for l, s in bag
                    if "of gold detection" in s
                    and (
                        int(b[nh.NLE_BL_CONDITION]) & nh.BL_MASK_CONF
                        or "cursed" in s.split()
                    )
                ),
                None,
            )
            orb = self._ability(bag, "orb of fate") or self._ability(
                bag, "crystal ball"
            )
            known = self.tried.get((level, "detect"), -1)
            if now > known:
                if gold:
                    self.tried[level, "detect"] = now + 28
                    return self.motion.queue(
                        nh.Command.READ, (("what do you want",), gold)
                    )
                if orb and not int(b[nh.NLE_BL_CONDITION]) & (
                    nh.BL_MASK_BLIND | nh.BL_MASK_HALLU
                ):
                    self.tried[level, "detect"] = now + 20
                    return self.motion.queue(
                        nh.Command.APPLY,
                        (("what do you want",), orb),
                        (("look for", "symbol do you", "what do you look"), ord("^")),
                    )
        airborne = bool(int(b[nh.NLE_BL_CONDITION]) & (nh.BL_MASK_FLY | nh.BL_MASK_LEV))
        if (
            (
                depth in (-2, -3)
                or depth > 0
                and level[0] == 1
                and np.isin(
                    terrain[
                        max(0, pos[0] - 5) : pos[0] + 6, max(0, pos[1] - 5) : pos[1] + 6
                    ],
                    [O + 32, O + 34, O + 41],
                ).any()
            )
            and not airborne
            and self.tried.get((level, "lev"), -1) < now
        ):
            ring = self._ability(bag, "ring of levitation")
            worn = [s for _, s in bag if "on left" in s or "on right" in s]
            if ring and len(worn) == 2:
                removable = next(
                    (
                        l
                        for l, s in bag
                        if ("on left" in s or "on right" in s)
                        and "free action" in s
                        and "cursed" not in s.split()
                    ),
                    None,
                )
                if removable:
                    return self.motion.queue(
                        nh.Command.REMOVE, (("what do you want",), removable)
                    )
            if ring and len(worn) < 2:
                self.tried[level, "lev"] = now + 18
                return self.motion.queue(
                    nh.Command.PUTON,
                    (("what do you want",), ring),
                    (
                        ("ring-finger", "which hand"),
                        ord("l" if not any("on left" in s for s in worn) else "r"),
                    ),
                )
            boots = self._ability(bag, "boots of levitation")
            if boots:
                worn_boots = next(
                    (l for l, s in bag if "boots" in s and "being worn" in s), None
                )
                if worn_boots:
                    return self.motion.queue(
                        nh.Command.TAKEOFF, (("what do you want",), worn_boots)
                    )
                self.tried[level, "lev"] = now + 5
                return self.motion.queue(
                    nh.Command.WEAR, (("what do you want",), boots)
                )
            lev = next(
                (
                    l
                    for l, s in bag
                    if ("potion of levitation" in s or "potions of levitation" in s)
                    and "cursed" not in s.split()
                ),
                None,
            )
            if lev:
                self.tried[level, "lev"] = now + 5
                return self.motion.queue(nh.Command.QUAFF, (("what do you want",), lev))
        if depth > 0:
            direction = ">" if level[0] in (4, 6) else "<"
            staircodes = (O + 24, O + 26) if direction == ">" else (O + 23, O + 25)
            targets = [
                tuple(map(int, p))
                for p in np.argwhere(np.isin(terrain, staircodes))
                if (level, tuple(p)) not in self.bad_stairs
            ]
            if pos in targets:
                self.stair_source = (level, pos)
                return ord(direction)
            if not targets and (level, "map") not in self.tried:
                mapping = self._ability(bag, "of magic mapping")
                if mapping:
                    self.tried[level, "map"] = now
                    return self.motion.queue(
                        nh.Command.READ, (("what do you want",), mapping)
                    )
        elif depth == -5:
            targets = [p for p in self.astral_targets if p not in self.altar_bad] + [
                tuple(map(int, p))
                for p in np.argwhere(terrain == ALTAR)
                if tuple(p) not in self.altar_bad
            ]
        else:
            targets = []
            if level in self.portals:
                p, when = self.portals[level]
                if depth != -4 or now - when <= 12:
                    if p == pos:
                        # The actual portal normally fires on entry. An attempted activation on the tile is harmless.
                        return ord(">")
                    targets = [p]
        walking, diagonal, dis = self._field(obs, level, pos, terrain, bag)
        reachable = [p for p in targets if dis[p] >= 0 and p != pos]
        if reachable:
            p = min(reachable, key=lambda p: dis[p])
            # Ordinary upper main-dungeon levels allow controlled, within-level teleportation while carrying the Amulet.
            # An Amulet disruption consumes the attempt. Repeatedly zapping cannot jump dungeon levels.
            if (
                level[0] == 0
                and 1 <= depth <= 15
                and int(dis[p]) >= 20
                and self.tried.get((level, "tele"), -1) < now
            ):
                control = any(
                    "ring of teleport control" in s
                    and ("on left" in s or "on right" in s)
                    for _, s in bag
                )
                wand = self._ability(bag, "wand of teleportation")
                if (
                    control
                    and wand
                    and not int(b[nh.NLE_BL_CONDITION])
                    & (nh.BL_MASK_STUN | nh.BL_MASK_CONF)
                ):
                    self.tele_target = p
                    self.tried[level, "tele"] = now + 15
                    return self.motion.queue(
                        nh.Command.ZAP,
                        (("what do you want",), wand),
                        (("direction",), ord(".")),
                    )
            return self._step(obs, level, pos, terrain, bag, p, walking, diagonal, dis)
        if depth > 0 and level[0] in (0, 1) and not reachable:
            lift = next(
                (
                    l
                    for l, s in bag
                    if "cursed" in s.split()
                    and "of gain level" in s
                    and "unpaid" not in s
                ),
                None,
            )
            if lift and level[1] > 1 and self.tried.get((level, "rise"), -1) < now:
                self.tried[level, "rise"] = now + 25
                return self.motion.queue(
                    nh.Command.QUAFF, (("what do you want",), lift)
                )
        if (depth == -1 or depth > 0) and targets:
            # The Earth portal may lie in a separate cavern. Dig toward the known target.
            dest = targets[0]
            step = self._dig_toward(obs, level, pos, dest, terrain, bag)
            if step is not None:
                return step
        if -4 <= depth <= -1:
            t = self.thermal[level].target(dis, pos)
            if t is not None:
                return self._step(
                    obs, level, pos, terrain, bag, t, walking, diagonal, dis
                )
        unknown = (terrain == 0) & ((glyphs == O) | (glyphs > O))
        frontier = maximum_filter(unknown, size=3) & (dis > 0) & (visits == 0)
        available = np.argwhere(
            frontier if frontier.any() else (dis > 0) & (visits == 0)
        )
        if len(available):
            point = min(
                (tuple(map(int, p)) for p in available), key=lambda p: (int(dis[p]), p)
            )
            return self._step(
                obs, level, pos, terrain, bag, point, walking, diagonal, dis
            )
        if depth > 0:
            # Search a corridor end or a suspicious room wall before handing off to the broader exploration policy.
            untried = np.argwhere(
                (dis >= 0) & maximum_filter((terrain > O) & (terrain < O + 12), size=3)
            )
            if len(untried):
                dest = min(
                    (tuple(map(int, p)) for p in untried),
                    key=lambda p: (
                        self.searched.get((level, p), 0) // 3,
                        int(dis[p]),
                        p,
                    ),
                )
                if self.searched.get((level, dest), 0) < 12:
                    if pos == dest:
                        self.searched[level, pos] = (
                            self.searched.get((level, pos), 0) + 1
                        )
                        return ord("s")
                    return self._step(
                        obs, level, pos, terrain, bag, dest, walking, diagonal, dis
                    )
        return None

    def _dig_toward(self, obs, level, pos, dest, terrain, bag):
        dy, dx = np.sign(dest[0] - pos[0]), np.sign(dest[1] - pos[1])
        choices = []
        # Heavy ascension equipment makes diagonally drilled one-square tunnels impassable.
        # An orthogonal beam creates a corridor the hero can actually walk.
        for yy, xx in ((0, dx), (dy, 0)):
            if not (yy or xx):
                continue
            tile = (pos[0] + yy, pos[1] + xx)
            if not (0 < tile[1] < terrain.shape[1] and 0 <= tile[0] < terrain.shape[0]):
                continue
            if self.tmp_block.get(level, {}).get(tile, -1) > int(
                obs["blstats"][nh.NLE_BL_TIME]
            ):
                continue
            choices.append(
                (
                    abs(tile[0] - dest[0]) + abs(tile[1] - dest[1]),
                    abs(tile[1] - dest[1]),
                    tile,
                    ord(DIRECTIONS[int(yy), int(xx)]),
                )
            )
        if not choices:
            return None
        _, _, tile, key = min(choices)
        self.last_action = (level, pos, tile)
        if (
            0 < int(terrain[tile]) - O <= 11
            or terrain[tile] == 0
            and int(obs["glyphs"][tile]) == O
        ):
            dig = self._ability(bag, "wand of digging")
            pick = self._ability(bag, "pick-axe") or self._ability(
                bag, "dwarvish mattock"
            )
            if not dig:
                empty = next(
                    (l for l, s in bag if "wand of digging" in s and "(0:0)" in s), None
                )
                scroll = self._ability(bag, "of charging")
                if empty and scroll:
                    return self.motion.queue(
                        nh.Command.READ,
                        (("what do you want",), scroll),
                        (("what do you want to charge",), empty),
                    )
                # An adjacent attacker interrupts every digging occupation. Clear it before resuming.
                for delta, char in DIRECTIONS.items():
                    n = pos[0] + delta[0], pos[1] + delta[1]
                    if not (
                        0 <= n[0] < terrain.shape[0] and 0 < n[1] < terrain.shape[1]
                    ):
                        continue
                    mon = int(obs["glyphs"][n])
                    if 0 <= mon < nh.NUMMONS:
                        held_weapon = next(
                            (s for _, s in bag if "weapon in hand" in s), ""
                        )
                        blade = next(
                            (
                                l
                                for l, s in bag
                                if "grayswandir" in s or "excalibur" in s
                            ),
                            None,
                        )
                        if blade and (
                            "pick-axe" in held_weapon or "mattock" in held_weapon
                        ):
                            return self.motion.queue(
                                nh.Command.WIELD, (("what do you want",), blade)
                            )
                        return ord(char)
            if dig or pick:
                return self.motion.queue(
                    nh.Command.ZAP if dig else nh.Command.APPLY,
                    (("what do you want",), dig or pick),
                    (("direction", "dig"), key),
                )
            return None
        return key
