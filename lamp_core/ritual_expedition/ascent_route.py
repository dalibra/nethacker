"""Carry the Amulet back through the known dungeon and locate the Elemental portals."""

from heapq import heappop, heappush

import numpy as np
import re
from nle import nethack as nh
from scipy.ndimage import maximum_filter

from .artifact_loot import ArtifactLoot
from .endgame import ALTAR, PORTAL, inventory, kind, position, text
from .portal_search import PortalSearch
from .travel_pack import TravelPack
from .known_terrain import KnownTerrain
from .tower_route import DIRECTIONS, O, WIZ, TowerRoute, distance
from .tower_layout import LAYOUT
from .utils import bfs

DANGEROUS = tuple(
    i
    for i in range(nh.NUMMONS)
    if nh.permonst(i).mname
    in (
        "Wizard of Yendor",
        "mind flayer",
        "master mind flayer",
        "Yeenoghu",
        "Demogorgon",
    )
)


class AscentRoute:
    def __init__(self, explored_levels=None):
        self.motion = TowerRoute()
        self.pack = TravelPack()
        self.terrain_view = KnownTerrain()
        self.recovery_loot = ArtifactLoot()
        self.had_amulet = False
        self.amulet_marked = False
        self.unknown_after_theft = False
        self.naming = None
        self.next_naming = -1
        self.amulet_carrier = {}
        self.false_drops = set()
        self.recovering = False
        self.rodney = {}
        self.amulet_drops = {}
        # Reuse terrain learned during the normal descent, including stairs currently covered by monsters or loot.
        for key, previous in (explored_levels or {}).items():
            objects = previous.objects
            terrain = np.where((objects > O) & (objects < O + 65), objects, 0).astype(
                np.int16
            )
            terrain[(terrain == 0) & previous.walkable] = O + 19
            for point, destination in previous.stair_destination.items():
                if (
                    destination
                    and key[0] == destination[0][0]
                    and key[1] == destination[0][1] + 1
                ):
                    terrain[point] = O + 23
            self.motion.mem[key] = terrain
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
        self.dug = None
        self.avoid_falls = False
        self.hard = {}
        self.targets_seen = {}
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
        elif depth > 0 and any(("water walking" in s or "named vlad shoes" in s) and "being worn" in s for _,s in bag):
            walking |= np.isin(terrain, [O + 32, O + 41])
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
        if depth == -3 and airborne:
            walking[:, 1:] |= terrain[:, 1:] == 0
        breathing = any(
            "of magical breathing" in s and "being worn" in s for _, s in bag
        )
        if depth == -4 and breathing:
            walking[:, 1:] = True
        elif depth == -4:
            walking = (terrain > O + 11) & ~np.isin(terrain, [O + 32, O + 41])
            walking |= occupied & ~np.isin(terrain, [O + 32, O + 41])
            # pooleffects drowns only when water walking is absent. The boots
            # are put back on above; this is what lets her step to the portal.
            if any(
                ("water walking" in s or "named vlad shoes" in s) and "being worn" in s
                for _, s in bag
            ):
                walking[:, 1:] = True
        for point, timeout in list(self.tmp_block.get(level, {}).items()):
            if now < timeout:
                walking[point] = False
        if self.avoid_falls:
            walking &= ~np.isin(terrain, [O + 54, O + 55, O + 57])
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

    def _recover(self, obs, bag, level, pos, now, msg):
        glyphs = obs["glyphs"]
        enemies = [tuple(map(int, p)) for p in np.argwhere(glyphs == WIZ)]
        if enemies:
            self.rodney[level] = min(enemies, key=lambda p: distance(pos, p))
        if (
            level in self.rodney
            and "wizard of yendor" in msg
            and ("you kill" in msg or "dies" in msg)
        ):
            self.amulet_drops[level] = self.rodney[level]
        pickup = re.search(
            r"(?:the )?(?:invisible )?([^.!]+?) picks up the amulet of yendor named sanctum",
            msg,
        )
        if pickup:
            species = pickup[1].strip()
            ids = [
                i for i in range(nh.NUMMONS) if nh.permonst(i).mname.lower() == species
            ]
            if ids:
                self.amulet_carrier[level] = ids[0]
        if level in self.amulet_carrier:
            carrying = [
                tuple(map(int, p))
                for p in np.argwhere(glyphs == self.amulet_carrier[level])
            ]
            if len(carrying) == 1:
                self.amulet_drops[level] = carrying[0]
                enemies = carrying + [e for e in enemies if e not in carrying]
        floor = [
            tuple(map(int, p))
            for p in np.argwhere(
                np.isin(glyphs, [nh.GLYPH_OBJ_OFF + 187, nh.GLYPH_OBJ_OFF + 188])
            )
        ]
        floor = [p for p in floor if (level, p) not in self.false_drops]
        if floor and level not in self.amulet_carrier:
            self.amulet_drops[level] = min(floor, key=lambda p: distance(p, pos))
        target = self.amulet_drops.get(level)
        if target == pos or self.recovery_loot.phase:
            self.recovery_loot.required_amulet_mark = self.amulet_marked
            self.recovery_loot.witnessed_amulets.add((level, pos))
            self.recovery_loot.floor[level, pos] = "amulet"
            action = self.recovery_loot.key(obs)
            if action is not None:
                return action
            if self.amulet_marked and any(
                kind(raw) == "amulet" and "named sanctum" not in raw for _, raw in bag
            ):
                self.false_drops.add((level, pos))
                self.amulet_drops.pop(level, None)
                target = None
        if self.motion.held_keys:
            answered = self.motion._next_prompt(obs)
            if answered is not None:
                return answered
        if obs["misc"][2]:
            return ord(" ")
        if any(obs["misc"]):
            return None
        self.visits.setdefault(level, np.zeros(glyphs.shape, dtype=np.uint16))
        terrain = self.motion._update(obs, level, pos)
        stats = obs["blstats"]
        if int(stats[nh.NLE_BL_HP]) * 2 < int(stats[nh.NLE_BL_HPMAX]):
            healing = self._ability(bag, "of full healing") or self._ability(
                bag, "of extra healing"
            )
            if healing is not None:
                return self.motion.queue(
                    nh.Command.QUAFF, (("what do you want",), healing)
                )
            action = self.pack.open(obs, "of full healing")
            if action is not None:
                return action
        if enemies:
            p = min(enemies, key=lambda p: distance(pos, p))
            dy, dx = p[0] - pos[0], p[1] - pos[1]
            if (dy == 0 or dx == 0 or abs(dy) == abs(dx)) and 0 < distance(pos, p) <= 8:
                delta = int(np.sign(dy)), int(np.sign(dx))
                ray = self._ability(bag, "wand of death")
                if (
                    ray is not None
                    and self.motion._ray_safe(bag)
                    and self.tried.get((level, "recover ray"), -1) < now
                ):
                    self.tried[level, "recover ray"] = now
                    self.amulet_drops[level] = p
                    return self.motion.queue(
                        nh.Command.ZAP,
                        (("what do you want",), ray),
                        (("direction",), ord(DIRECTIONS[delta])),
                    )
                if distance(pos, p) == 1:
                    return ord(DIRECTIONS[delta])
        targets = ([target] if target is not None and target != pos else []) + enemies
        targets += [
            tuple(map(int, p)) for p in np.argwhere(np.isin(terrain, [O + 23, O + 25]))
        ]
        walking, diagonal, distances = self._field(obs, level, pos, terrain, bag)
        for p in targets:
            if p != pos and distances[p] >= 0:
                return self._step(
                    obs, level, pos, terrain, bag, p, walking, diagonal, distances
                )
        if level in self.rodney:
            return ord("s")
        return None

    def key(self, obs):
        level, pos = position(obs)
        b = obs["blstats"]
        depth = int(b[nh.NLE_BL_DEPTH])
        now = int(b[nh.NLE_BL_TIME])
        if not int(b[nh.NLE_BL_HPMAX]):
            return None
        msg = text(obs["message"]).lower()
        if self.terrain_view.stage is not None:
            return self.terrain_view.key(obs, self.motion.mem[level])
        if self.stair_source == (level, pos) and (
            "can't go up here" in msg or "can't go down here" in msg
        ):
            self.bad_stairs.add(self.stair_source)
            self.stair_source = None
        if self.pack.phase:
            action = self.pack.key(obs)
            if action is not None:
                return action
        if self.dug is not None and "through thin air" in msg:
            last_level, point = self.dug
            self.motion.mem[last_level][point] = O + 19
            self.dug = None
        if self.dug is not None and any(
            word in msg
            for word in (
                "too hard to dig",
                "wall glows then fades",
                "wall is undiggable",
            )
        ):
            hard_level, point = self.dug
            self.hard.setdefault(hard_level, set()).add(point)
            self.dug = None
        if self.tele_target is not None:
            if "override?" in msg:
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
        amulets = [(l, s) for l, s in bag if kind(s) == "amulet"]
        marked = next(((l, s) for l, s in amulets if "named sanctum" in s), None)
        if marked:
            self.amulet_marked = True
        amulet = marked or (amulets[0] if amulets and not self.amulet_marked else None)
        if self.naming is not None:
            stage, letter, remaining = self.naming
            if (
                stage == "menu"
                and b"What do you want to name?" in obs["tty_chars"].tobytes()
            ):
                self.naming = ("inventory", letter, remaining)
                return ord("i")
            if stage == "inventory" and "what do you want to name?" in msg:
                self.naming = ("text", letter, remaining)
                return letter
            if stage == "text" and "what do you want to name" in msg:
                k = remaining.pop(0)
                if not remaining:
                    self.naming = None
                return k
            self.naming = None
            if any(obs["misc"]):
                return 27
        if (
            amulet
            and not self.amulet_marked
            and not self.unknown_after_theft
            and now >= self.next_naming
            and not any(obs["misc"])
        ):
            # Mark the actual high priest's prize through the ordinary naming menu before any theft.
            # Wizard clones can carry indistinguishable imitations; the individual name follows the real object.
            self.naming = ("menu", amulet[0], [*map(ord, "sanctum"), 13])
            self.next_naming = now + 5
            return int(nh.Command.CALL)
        if not amulet:
            if self.had_amulet and not self.amulet_marked:
                self.unknown_after_theft = True
            if self.had_amulet:
                self.recovering = True
                return self._recover(obs, bag, level, pos, now, msg)
            return None
        self.had_amulet = True
        self.recovering = False
        if depth == -5 and ("altar to" in msg or "altar dedicated to" in msg):
            m = re.search(r"\((lawful|neutral|chaotic|unaligned)\) here", msg)
            expected = {1: "lawful", 0: "neutral", -1: "chaotic"}.get(
                int(b[nh.NLE_BL_ALIGN])
            )
            if m and m[1] != expected:
                self.altar_bad.add(pos)
            elif m and m[1] == expected and not any(obs["misc"]):
                # dosacrifice offers whatever floorfood returns. A corpse on the
                # altar asks first; refuse it, then give the Amulet.
                if "sacrifice" in msg and "?" in msg:
                    return ord("n")
                prize = next((l for l, s in bag if "amulet of yendor" in s), None)
                if prize is not None:
                    return self.motion.queue(
                        nh.Command.OFFER,
                        (("what do you want", "sacrifice"), prize),
                    )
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
        trouble = int(b[nh.NLE_BL_CONDITION])
        if depth == -5 and not any(
            "amulet of life saving" in raw and "being worn" in raw for _, raw in bag
        ):
            life = self._ability(bag, "amulet of life saving")
            current_amulet = next(
                (l for l, raw in bag if "amulet" in raw and "being worn" in raw), None
            )
            if life is not None:
                if current_amulet is not None:
                    return self.motion.queue(
                        nh.Command.REMOVE, (("what do you want",), current_amulet)
                    )
                return self.motion.queue(
                    nh.Command.PUTON, (("what do you want",), life)
                )
        if depth < -1 and any(
            ("pick-axe" in raw or "mattock" in raw) and "weapon in hand" in raw
            for _, raw in bag
        ):
            blade = next(
                (
                    self._ability(bag, name)
                    for name in (
                        "grayswandir",
                        "excalibur",
                        "frost brand",
                        "fire brand",
                        "silver saber",
                        "long sword",
                        "katana",
                        "two-handed sword",
                        "spear",
                    )
                    if self._ability(bag, name) is not None
                ),
                None,
            )
            if blade is not None:
                return self.motion.queue(
                    nh.Command.WIELD, (("what do you want",), blade)
                )
        if (
            dangerous_illness
            or depth < 0
            and trouble & (nh.BL_MASK_BLIND | nh.BL_MASK_CONF | nh.BL_MASK_STUN)
        ):
            horn = self._ability(bag, "unicorn horn")
            if horn and self.tried.get((level, "horn"), -1) <= now:
                self.tried[level, "horn"] = now + 1
                return self.motion.queue(
                    nh.Command.APPLY, (("what do you want",), horn)
                )
        if (
            hp < (maximum * 2 // 3 if depth == -5 else maximum // 3)
            or dangerous_illness
        ):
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
        if depth > 0 and self.tried.get((level, "intercept"), -1) < now:
            for y, x in sorted(
                np.argwhere(np.isin(glyphs, DANGEROUS)), key=lambda p: distance(pos, p)
            ):
                dy, dx = int(y) - pos[0], int(x) - pos[1]
                length = max(abs(dy), abs(dx))
                if not 0 < length <= 6 or not (
                    dy == 0 or dx == 0 or abs(dy) == abs(dx)
                ):
                    continue
                delta = int(np.sign(dy)), int(np.sign(dx))
                if any(
                    0
                    <= int(glyphs[pos[0] + k * delta[0], pos[1] + k * delta[1]])
                    < nh.NUMMONS
                    for k in range(1, length)
                ):
                    continue
                which = (
                    self._ability(bag, "wand of death")
                    if self.motion._ray_safe(bag)
                    else None
                )
                which = which or self._ability(bag, "wand of teleportation")
                if which:
                    self.tried[level, "intercept"] = now + 1
                    if int(glyphs[y, x]) == WIZ:
                        self.rodney[level] = int(y), int(x)
                    return self.motion.queue(
                        nh.Command.ZAP,
                        (("what do you want",), which),
                        (("direction",), ord(DIRECTIONS[delta])),
                    )
        if not any("of full healing" in raw for _, raw in bag):
            action = self.pack.open(obs, "of full healing")
            if action is not None:
                return action
        if depth > 0 and self.tried.get((level, "danger"), -1) < now:
            hazard = self._ability(bag, "wand of teleportation")
            if hazard is not None:
                for delta, key in DIRECTIONS.items():
                    y, x = pos[0] + delta[0], pos[1] + delta[1]
                    if 0 <= y < glyphs.shape[0] and 0 < x < glyphs.shape[1]:
                        mon = int(glyphs[y, x])
                        if 0 <= mon < nh.NUMMONS and nh.permonst(mon).mname in (
                            "mind flayer",
                            "master mind flayer",
                            "Yeenoghu",
                            "Demogorgon",
                        ):
                            self.tried[level, "danger"] = now
                            return self.motion.queue(
                                nh.Command.ZAP,
                                (("what do you want",), hazard),
                                (("direction",), ord(key)),
                            )
        if np.any((glyphs >= nh.GLYPH_SWALLOW_OFF) & (glyphs < nh.GLYPH_WARNING_OFF)):
            displacement = self._ability(bag, "wand of teleportation")
            if displacement:
                return self.motion.queue(
                    nh.Command.ZAP,
                    (("what do you want",), displacement),
                    (("direction",), ord("h")),
                )
            return ord("h")
        if -5 <= depth <= -1:
            # A non-wishing wand's first recharge is safe. Teleportation opens a path through Astral crowds.
            # Recharging a repeatedly recharged wand can make it explode.
            names = (
                ("wand of teleportation", "wand of death")
                if depth == -5
                else ("wand of death", "wand of teleportation")
            )
            for which in names:
                empty = next(
                    (
                        l
                        for l, raw in bag
                        if which in raw
                        and any(charge in raw for charge in ("(0:0)", "(1:0)"))
                        and "unpaid" not in raw
                    ),
                    None,
                )
                if empty is None or self.tried.get((level, "charge", empty), -1) >= now:
                    continue
                charging = self._ability(bag, "of charging")
                if charging:
                    self.tried[level, "charge", empty] = now + 8
                    return self.motion.queue(
                        nh.Command.READ,
                        (("what do you want",), charging),
                        (("what do you want to charge",), empty),
                    )
                action = self.pack.open(obs, "of charging")
                if action is not None:
                    return action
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
            if gold is None:
                action = self.pack.open(obs, "of gold detection")
                if action is not None:
                    return action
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
        # Plane of Fire destroys worn organic boots. Water walking does nothing
        # on lava, and the same boots are how she crosses the Plane of Water.
        if depth == -3 and not airborne:
            resistant = any(
                ("fire resistance" in raw or "red dragon" in raw)
                and ("being worn" in raw or "on left" in raw or "on right" in raw)
                for _, raw in bag
            )
            if not resistant:
                burnable = next(
                    (
                        letter
                        for letter, raw in bag
                        if "being worn" in raw
                        and "cursed" not in raw.split()
                        and ("boot" in raw or "shoe" in raw)
                    ),
                    None,
                )
                if burnable is not None and self.tried.get((level, "fireboots"), -1) < now:
                    self.tried[level, "fireboots"] = now + 2
                    return self.motion.queue(
                        nh.Command.TAKEOFF, (("what do you want",), burnable)
                    )
        if depth == -4 and not airborne:
            wearing_water = any(
                ("water walking" in raw or "named vlad shoes" in raw) and "being worn" in raw
                for _, raw in bag
            )
            if not wearing_water:
                spare = next(
                    (
                        letter
                        for letter, raw in bag
                        if ("water walking" in raw or "named vlad shoes" in raw)
                        and "being worn" not in raw
                        and "cursed" not in raw.split()
                    ),
                    None,
                )
                if spare is not None and self.tried.get((level, "waterboots"), -1) < now:
                    self.tried[level, "waterboots"] = now + 2
                    return self.motion.queue(
                        nh.Command.WEAR, (("what do you want",), spare)
                    )
        if (
            (
                depth in (-2, -3)
                or depth > 0
                and level[0] == 1
                and np.isin(
                    terrain[
                        max(0, pos[0] - 1) : pos[0] + 2, max(0, pos[1] - 1) : pos[1] + 2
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
        if depth > 0 and level == (1, 1):
            # Up stairs here return to the castle. The magic portal is the Plane of Earth.
            observed = [tuple(int(v) for v in p) for p in np.argwhere(glyphs == PORTAL)]
            direction = ">"
            if pos in observed:
                return ord(">")
            targets = observed
            if not targets:
                view = self.terrain_view.start(level, now)
                if view is not None:
                    return view
        elif depth > 0:
            direction = ">" if level[0] in (4, 6) else "<"
            staircodes = (O + 24, O + 26) if direction == ">" else (O + 23, O + 25)
            targets = [
                tuple(map(int, p))
                for p in np.argwhere(np.isin(terrain, staircodes))
                if (level, tuple(p)) not in self.bad_stairs
            ]
            if level[0] == 1 and any(terrain[p] == O + 23 for p in targets):
                # The inner Wizard's Tower ladders share a dungeon number with the outside maze.
                targets = [p for p in targets if terrain[p] == O + 23]
            if not targets:
                view = self.terrain_view.start(level, now)
                if view is not None:
                    return view
            if pos in targets:
                if direction == ">" and int(b[nh.NLE_BL_CONDITION]) & nh.BL_MASK_LEV:
                    levitator = next(
                        (
                            (l, raw)
                            for l, raw in bag
                            if "levitation" in raw
                            and (
                                "on left" in raw
                                or "on right" in raw
                                or "being worn" in raw
                            )
                        ),
                        None,
                    )
                    if levitator:
                        return self.motion.queue(
                            (
                                nh.Command.REMOVE
                                if "ring" in levitator[1]
                                else nh.Command.TAKEOFF
                            ),
                            (("what do you want",), levitator[0]),
                        )
                    return ord(".")
                self.stair_source = (level, pos)
                return ord(direction)
            if depth >= 16 and not any(
                "of gain level" in raw and "cursed" in raw.split() for _, raw in bag
            ):
                action = self.pack.open(obs, "of gain level")
                if action is not None:
                    return action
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
        if (
            depth > 0
            and level[0] == 1
            and level != (1, 1)
            and 1 <= level[1] <= 18
            and self.tried.get((level, "rise"), -1) < now
        ):
            lift = next(
                (
                    l
                    for l, raw in bag
                    if "of gain level" in raw and "cursed" in raw.split()
                ),
                None,
            )
            if lift is not None and not any(0 <= dis[p] <= 9 for p in targets):
                self.tried[level, "rise"] = now + 13
                return self.motion.queue(
                    nh.Command.QUAFF, (("what do you want",), lift)
                )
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
                if wand is not None:
                    raw = dict(bag)[wand]
                    known_charges = re.search(r"\(\d+:(\d+)\)", raw)
                    if known_charges and int(known_charges[1]) <= 4:
                        wand = None
                control_ring = self._ability(bag, "ring of teleport control")
                worn = [
                    (letter, raw)
                    for letter, raw in bag
                    if "on left" in raw or "on right" in raw
                ]
                if wand and not control and control_ring:
                    if len(worn) < 2:
                        return self.motion.queue(
                            nh.Command.PUTON,
                            (("what do you want",), control_ring),
                            (
                                ("ring-finger", "which hand"),
                                ord(
                                    "l"
                                    if not any("on left" in raw for _, raw in worn)
                                    else "r"
                                ),
                            ),
                        )
                    replaceable = next(
                        (
                            letter
                            for letter, raw in worn
                            if "free action" in raw and "cursed" not in raw.split()
                        ),
                        None,
                    )
                    if replaceable:
                        return self.motion.queue(
                            nh.Command.REMOVE, (("what do you want",), replaceable)
                        )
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
            if (
                lift
                and level[1] > 1
                and self.tried.get((level, "rise"), -1) < now
            ):
                self.tried[level, "rise"] = now + 25
                return self.motion.queue(
                    nh.Command.QUAFF, (("what do you want",), lift)
                )
        if (depth == -1 or depth > 0) and targets:
            # A known upstairs may be across a closed door, boulder, or a diggable wall.
            # Choose a complete route around hard walls before spending a limited digging charge.
            if depth > 0:
                step = self._through_walls(
                    obs, level, pos, targets, terrain, bag, walking
                )
                if step is not None:
                    return step
            attempts = self.targets_seen.setdefault(level, {})
            for dest in sorted(
                targets, key=lambda p: (attempts.get(p, 0) // 15, distance(pos, p))
            ):
                step = self._dig_toward(obs, level, pos, dest, terrain, bag)
                attempts[dest] = attempts.get(dest, 0) + 1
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

    def _through_walls(self, obs, level, pos, targets, terrain, bag, walking):
        can_dig = (
            self._ability(bag, "wand of digging")
            or self._ability(bag, "pick-axe")
            or self._ability(bag, "dwarvish mattock")
        )
        if not can_dig:
            return None
        costs = np.full(terrain.shape, 9999, np.int16)
        costs[(terrain >= O + 1) & (terrain <= O + 11)] = 10
        costs[(terrain == 0) & (obs["glyphs"] == O)] = 12
        costs[walking] = 1
        costs[np.isin(terrain, [O + 15, O + 16])] = 3
        costs[obs["glyphs"] == nh.GLYPH_OBJ_OFF + 447] = 8
        for point in self.hard.get(level, ()):
            costs[point] = 9999
        costs[:, 0] = costs[:, -1] = 9999
        costs[0, :] = costs[-1, :] = 9999
        for point, timeout in self.tmp_block.get(level, {}).items():
            if timeout > int(obs["blstats"][nh.NLE_BL_TIME]):
                costs[point] = 9999
        goals = set(targets)
        prev = {pos: None}
        best = {pos: 0}
        heap = [(0, pos)]
        while heap:
            cost, here = heappop(heap)
            if cost != best[here]:
                continue
            if here in goals:
                while prev[here] is not None and prev[here] != pos:
                    here = prev[here]
                if here != pos:
                    if costs[here] == 3:
                        return self.motion._move(obs, terrain, level, pos, here, bag)
                    return self._dig_toward(obs, level, pos, here, terrain, bag)
                return None
            for dy, dx in ((-1, 0), (0, -1), (0, 1), (1, 0)):
                ny, nx = here[0] + dy, here[1] + dx
                if not (0 <= ny < costs.shape[0] and 0 < nx < costs.shape[1]):
                    continue
                adj = ny, nx
                price = int(costs[adj])
                if price >= 9999:
                    continue
                nc = cost + price
                if nc < best.get(adj, 100000):
                    best[adj] = nc
                    prev[adj] = here
                    heappush(heap, (nc, adj))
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
            if tile in self.hard.get(level, set()):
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
        boulder = int(obs["glyphs"][tile]) == nh.GLYPH_OBJ_OFF + 447
        if boulder:
            striking = self._ability(bag, "wand of striking")
            if striking is not None:
                return self.motion.queue(
                    nh.Command.ZAP,
                    (("what do you want",), striking),
                    (("direction",), key),
                )
        if (
            boulder
            or 0 < int(terrain[tile]) - O <= 11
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
                if empty and not scroll:
                    action = self.pack.open(obs, "of charging")
                    if action is not None:
                        return action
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
                    if 0 <= mon < nh.NUMMONS and self.tmp_block.get(level, {}).get(
                        n, -1
                    ) < int(obs["blstats"][nh.NLE_BL_TIME]):
                        self.last_action = (level, pos, n)
                        self.moving_against_enemy = True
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
                self.dug = (level, tile)
                return self.motion.queue(
                    nh.Command.ZAP if dig else nh.Command.APPLY,
                    (("what do you want",), dig or pick),
                    (("direction", "dig"), key),
                )
            return None
        return key
