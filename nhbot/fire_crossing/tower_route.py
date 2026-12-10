"""Recognize and approach Vlad's ladders and the Wizard's distinctive moated towers."""

from collections import deque
from heapq import heappop, heappush
import re

import numpy as np
from nle import nethack as nh
from scipy.ndimage import correlate, maximum_filter

if __package__:
    from .ritual_keys import RitualKeys
    from .artifact_loot import ArtifactLoot, candle_count
    from .travel_pack import TravelPack
    from .tower_layout import LANDMARKS, LAYOUT
    from .endgame import inventory, kind, position, text
else:
    from ritual_keys import RitualKeys
    from artifact_loot import ArtifactLoot, candle_count
    from travel_pack import TravelPack
    from tower_layout import LANDMARKS, LAYOUT
    from endgame import inventory, kind, position, text


O = nh.GLYPH_CMAP_OFF
PORTAL = O + 58
VLAD, WIZ = (
    next(i for i in range(nh.NUMMONS) if nh.permonst(i).mname == s)
    for s in ("Vlad the Impaler", "Wizard of Yendor")
)
HIGH_PRIEST = next(
    i for i in range(nh.NUMMONS) if nh.permonst(i).mname == "high priest"
)
ALIGNED_PRIEST = next(
    i for i in range(nh.NUMMONS) if nh.permonst(i).mname == "aligned priest"
)
FLAYERS = {i for i in range(nh.NUMMONS) if nh.permonst(i).mname in ("mind flayer", "master mind flayer")}
STEPS = [(-1, 0, "k"), (0, -1, "h"), (0, 1, "l"), (1, 0, "j")]
DIRECTIONS = {
    (dy, dx): key
    for dy, dx, key in [*STEPS, (-1, -1, "y"), (-1, 1, "u"), (1, -1, "b"), (1, 1, "n")]
}
WATER_RING = np.array(
    [
        [1, 1, 1, 1, 1, 1, 1],
        [1, 1, 0, 0, 0, 1, 1],
        [1, 0, 0, 0, 0, 0, 1],
        [1, 0, 0, 0, 0, 0, 1],
        [1, 0, 0, 0, 0, 0, 1],
        [1, 1, 0, 0, 0, 1, 1],
        [1, 1, 1, 1, 1, 1, 1],
    ],
    dtype=np.int16,
)
BOOT_TYPES = (
    "speed boots",
    "water walking boots",
    "jumping boots",
    "elven boots",
    "kicking boots",
    "fumble boots",
    "levitation boots",
)
NICHE_BOOTS = [
    nh.GLYPH_OBJ_OFF + i
    for i in range(nh.NUM_OBJECTS)
    if nh.objdescr.from_idx(i).oc_name in BOOT_TYPES
]


def distance(a, b):
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))


class SanctumSupplies(ArtifactLoot):
    """Inspect nearby drops using their on-screen descriptions and pickup menu."""

    food = ("ration", "lembas wafer", "food ration", "orange", "apple", "pancake", "carrot",
            "lump of royal jelly", "melon", "pear", "fortune cookie", "candy bar", "cream pie")
    edible = ("yeti", "leocrotta", "carnivorous ape", "ogre lord", "ogre", "rothe", "troll",
              "hill giant", "stone giant", "titanothere", "baluchitherium", "zruty", "wraith",
              "panther", "jaguar", "black unicorn", "warhorse", "mordor orc", "orc-captain",
              "priest", "priestess", "disenchanter", "owlbear", "mastodon", "mumak")

    def __init__(self):
        super().__init__()
        self.kills = {}
        self.hungry = False
        self.now = 0

    def food_on_floor(self, raw):
        if any(t in raw for t in ("potion", "wand", "scroll", "ring", "amulet", "spellbook")):
            return False
        if any(re.search(r"\b" + re.escape(item) + r"s?\b", raw) for item in self.food) or "lizard corpse" in raw:
            return True
        return any(name + " corpse" in raw and self.now < self.kills.get(name, -100) + 40
                   for name in self.edible)

    def _wanted(self, raw, bag, gold, level):
        raw = raw.lower()
        if "unpaid" in raw or "for sale" in raw or "cursed" in raw.split():
            return False
        return ((self.hungry and self.food_on_floor(raw))
                or any(t in raw for t in ("of charging", "of healing", "of extra healing",
                                          "of full healing", "of scare monster"))
                or re.search(r"\bwands?\b", raw) is not None and "of create monster" not in raw)

    def check(self, obs, level, pos):
        msg = text(obs["message"]).lower()
        loc = level, pos
        self.now = int(obs["blstats"][nh.NLE_BL_TIME])
        self.hungry = int(obs["blstats"][nh.NLE_BL_HUNGER]) >= 2
        for name in self.edible:
            if "you kill the " + name in msg or "the " + name + " is killed" in msg:
                self.kills[name] = self.now
        if "several objects here" in msg or "many objects here" in msg or (
            "you see here" in msg and self._wanted(msg, (), 0, level)
        ) or "food spills out" in msg:
            self.floor[loc] = "supplies"
        if self.floor.get(loc) == "supplies" or self.phase:
            return self.key(obs)
        return None


def find_moat(terrain, *, centered):
    water = np.isin(terrain, [O + 32, O + 41])
    if water.sum() < 7:
        return None
    matching = correlate(water.astype(np.int16), WATER_RING, mode="constant")
    # Pools filling the inner cross describe a lake, not the tower's walled island.
    mismatch = correlate(water.astype(np.int16), 1 - WATER_RING, mode="constant")
    score = matching - mismatch * 3
    if centered:
        # The fake towers are centered horizontally; the real towers' moats may be off-center.
        xs = np.arange(terrain.shape[1])
        score[:, np.abs(xs - terrain.shape[1] // 2) > 4] = -100
    score[:3] = score[-3:] = -100
    score[:, :3] = score[:, -3:] = -100
    y, x = np.unravel_index(int(score.argmax()), score.shape)
    if score[y, x] < 7:
        return None
    ring = water[y - 3 : y + 4, x - 3 : x + 4]
    # A single straight shoreline does not locate a center; two independent axes do.
    if not (ring[[0, 6], 1:6].any() and ring[1:6, [0, 6]].any()):
        return None
    return int(y), int(x)


class TowerRoute:
    def __init__(self):
        self.ritual_keys = RitualKeys()
        self.book_loot = ArtifactLoot()
        self.sanctum_supplies = SanctumSupplies()
        self.pack = TravelPack()
        self.cache_checked = set()
        self.cache_attempts = {}
        self.cache_tile = None
        self.last_boss = {}
        self.drop_goals = {}
        self.frozen_drops = {}
        self.sanctum = None
        self.priest_angry = False
        self.priest_rays = 0
        self.priest_last_ray = -100
        self.priest_resisted_death = False
        self.sanctum_approach_ray = -100
        self.sanctum_sleep_turn = -100
        self.sanctum_sleep_uses = 0
        self.priest_withdraw_until = -1
        self.priest_withdraw_after = -1
        self.cold_attempt = None
        self.cold_empty = None
        self.sanctum_threat_turn = -100
        self.last_death_wrest = -1
        self.sanctum_retreat_until = -1
        self.sanctum_retreat_after = -1
        self.amulet_carrier = HIGH_PRIEST
        self.horn_turn = -100
        self.food_horn_turn = -100
        self.amulet_search_turn = -100
        self.tried_conflict = False
        self.sanctum_boot_change = -100
        self.tried_rise = False
        self.bell_regions = set()
        self.banished_liches = False
        self.issued_here = None
        self.idle_count = 0
        self.mem = {}
        self.layouts = {}
        self.branch_level = None
        self.landing = {}
        self.last = None
        self.was_vlad = False
        self.vlad_depth = None
        self.vlad_bolt_turn = -100
        self.paralysis_turn = -100
        self.ladder_wait = 0
        self.moats = {}
        self.survey = None
        self.inspected_towers = set()
        self.last_probe = None
        self.stone_floor = set()
        self.boots_checked = set()
        self.boots_seen = set()
        self.boots_started = None
        self.boots_pickup = None
        self.boots_name = None
        self.visited = set()
        self.searched = {}
        self.temple_probe = None
        self.temple_stone = set()
        self.temple_corners = set()
        self.temple_regroup_until = None
        self.push_attempts = {}
        self.close_attempts = {}
        self.mapped = set()
        self.detected = {}
        self.held_keys = deque()
        self.pending = None
        self.tower_levels = {}
        self.invocation_search = None
        self.teleported_inside = set()
        self.actions = 0
        self.blocked = {}
        self.prev_attempt = None
        self.stuck = 0
        self.obstruction = {}

    def queue(self, first, *steps):
        self.held_keys = deque(steps)
        return int(first)

    def _next_prompt(self, obs):
        msg = text(obs["message"]).lower()
        if obs["misc"][2] and (
            b"--More--" in obs["tty_chars"].tobytes()
            or not obs["misc"][0]
            and not obs["misc"][1]
        ):
            return ord(" ")
        if "here" in msg and "eat" in msg and "[ynq]" in msg and self.held_keys:
            # Eating starts with any corpse or food underfoot before it opens the inventory.
            return ord("n")
        prompt, key = self.held_keys.popleft()
        if any(part in msg for part in prompt):
            return key
        self.held_keys.clear()
        return 27 if obs["misc"][0] or obs["misc"][1] else None

    def _update(self, obs, level, pos):
        g = obs["glyphs"]
        terrain = self.mem.setdefault(level, np.zeros(g.shape, dtype=np.int16))
        visible = (g > O) & (g < O + 65)
        terrain[visible] = g[visible]
        if terrain[pos] == 0:
            terrain[pos] = O + 19
        self.visited.add((level, pos))
        if self.branch_level != level:
            if self.pending:
                origin, stage = self.pending
                if origin == self.branch_level and level[0] == 1:
                    self.tower_levels[level] = stage
            self.pending = None
            self.last = self.branch_level
            self.branch_level = level
            self.landing[level] = pos
        if self.prev_attempt:
            lastloc, dest = self.prev_attempt
            response = text(obs["message"]).lower()
            if lastloc[0] == level and any(
                phrase in response
                for phrase in (
                    "already open",
                    "door opens",
                    "door crashes open",
                    "doorway has no door",
                )
            ):
                terrain[dest] = O + 13
            if lastloc == (level, pos):
                self.stuck += 1
                if self.stuck >= 4:
                    self.blocked[level, dest] = int(obs["blstats"][nh.NLE_BL_TIME]) + 15
                    self.stuck = 0
            else:
                self.stuck = 0
            self.prev_attempt = None
        return terrain

    def _layout(self, level, pos, terrain):
        stage = level[1] if level[0] == 6 else self.tower_levels.get(level)
        if level == self.sanctum:
            name = "sanctum"
        elif stage is None:
            return None
        else:
            name = ("tower" if level[0] == 6 else "wizard") + str(stage)
        if level in self.layouts:
            return self.layouts[level]
        for glyph, (dx, dy) in LANDMARKS[name].items():
            hits = np.argwhere(terrain == O + glyph)
            if len(hits) == 1:
                y, x = map(int, hits[0])
                top, left = y - dy, x - dx
                break
        else:
            # The destination of a real inside-tower transition is its reciprocal ladder/portal.
            if name == "sanctum":
                anchor = (63, 15)
            elif level in self.teleported_inside:
                # All three room maps use GEOMETRY:center,center and the same 29x13 footprint.
                top, left = 5, 24
                anchor = None
            elif level[0] == 1:
                anchor = {1: (6, 5), 2: (14, 11), 3: (25, 11)}[stage]
            elif level[0] == 6 and self.last is not None and self.last != level:
                old = self.last
                anchor = (
                    {1: (11, 5), 2: (3, 7), 3: (2, 5)}
                    if old[0] != 6 or old[1] > stage
                    else {2: (11, 5), 3: (5, 7)}
                )[stage]
            else:
                return None
            if anchor is not None:
                y, x = self.landing[level]
                top, left = y - anchor[1], x - anchor[0]
        grid = {}
        for dy, line in enumerate(LAYOUT[name]):
            for dx, c in enumerate(line):
                if (
                    c in ".S+}\\"
                    or name in ("wizard1", "wizard3")
                    and c in "|-"
                    and distance((dy, dx), (5, 16) if name == "wizard1" else (7, 11))
                    <= 2
                ):
                    grid[top + dy, left + dx] = c
        if name == "wizard1":
            # mkmaze.c places one secret door on the west, east or south wall of the central morgue.
            for dy in range(1, 10):
                for dx in (11, 21):
                    grid[top + dy, left + dx] = "?"
            for dx in range(12, 21):
                grid[top + 10, left + dx] = "?"
        if name == "wizard3":
            # One secret door is placed somewhere on one of two walls of the arrival chamber.
            for dx in range(20, 27):
                grid[top + 5, left + dx] = "?"
            for dy in range(6, 12):
                grid[top + dy, left + 19] = "?"
        if name == "sanctum":
            for dx in range(15, 22):
                for dy in (6, 11):
                    grid[top + dy, left + dx] = "?"
            for dy in range(7, 11):
                for dx in (14, 22):
                    grid[top + dy, left + dx] = "?"
        self.layouts[level] = (name, (top, left), grid)
        return self.layouts[level]

    @staticmethod
    def _item(bag, names):
        return next(
            (
                letter
                for letter, raw in bag
                if any(w in raw for w in names)
                and "unpaid" not in raw
                and "cursed " not in raw.replace("uncursed", "")
                and not re.search(r"\(\d+:0\)", raw)
            ),
            None,
        )

    def _move(self, obs, terrain, level, pos, target, bag, center=None, outside_temple=False):
        if pos == target:
            return None
        ring = self._item(bag, ["ring of levitation"])
        boot = self._item(
            bag,
            [
                "boots of levitation",
                "levitation boots",
                "water walking boots",
                "named vlad shoes",
            ],
        )
        flying = bool(
            int(obs["blstats"][nh.NLE_BL_CONDITION]) & (nh.BL_MASK_LEV | nh.BL_MASK_FLY)
        ) or any(
            ("ring of levitation" in s and ("on left" in s or "on right" in s))
            or (
                "being worn" in s
                and (
                    "boots of levitation" in s
                    or "levitation boots" in s
                    or "water walking" in s
                    or "named vlad shoes" in s
                )
            )
            for _, s in bag
        )
        pick = self._item(bag, ["pick-axe", "dwarvish mattock"])
        digging = self._item(bag, ["wand of digging"])
        cold = self._item(bag, ["wand of cold"])
        layout = self._layout(level, pos, terrain)
        hint = {} if layout is None else layout[2]
        sanctum = level == self.sanctum and layout is not None
        if sanctum:
            top, left = layout[1]
            monsters = (obs["glyphs"] < nh.NUMMONS).astype(np.int16)
            monsters[pos] = 0
            nearby_monsters = correlate(monsters, np.ones((3, 3), dtype=np.int16), mode="constant")
        Y, X = terrain.shape
        q = [(0, pos)]
        first, costs = {pos: None}, {pos: 0}
        turn = int(obs["blstats"][nh.NLE_BL_TIME])
        steps = (
            STEPS
            if level != self.sanctum
            else [(dy, dx, key) for (dy, dx), key in DIRECTIONS.items()]
        )
        while q:
            cost, p = heappop(q)
            if cost != costs[p]:
                continue
            if p == target:
                break
            for dy, dx, key in steps:
                n = (p[0] + dy, p[1] + dx)
                if (
                    not (0 <= n[0] < Y and 1 <= n[1] < X)
                    or self.blocked.get((level, n), -1) > turn
                    or (level, n) in self.temple_stone
                ):
                    continue
                glyph = int(terrain[n])
                raw = int(obs["glyphs"][n])
                tile = hint.get(n)
                if outside_temple and tile == "?":
                    continue
                if dy and dx:
                    if any(
                        hint.get(q) in ("+", "S", "?")
                        or terrain[q] in (O + 13, O + 14, O + 15, O + 16)
                        for q in (p, n)
                    ):
                        continue
                    sides = ((p[0] + dy, p[1]), (p[0], p[1] + dx))
                    if all(
                        hint.get(side) not in (".", "\\")
                        and not (O + 11 < terrain[side] < O + 32)
                        for side in sides
                    ):
                        continue
                if glyph == 0 and tile in ("}", "|", "-"):
                    glyph = O + (32 if tile == "}" else 1)
                if O + 1 <= glyph <= O + 11 and tile in ("S", "?"):
                    d = 4 if tile == "S" else 9
                    if tile == "?":
                        probes = self.searched.get((level, n), 0)
                        d += min(100, 12 * (probes // 4) if sanctum else 3 * probes)
                elif O + 1 <= glyph <= O + 11:
                    if (
                        center is None
                        or distance(n, center) > 2
                        or (digging is None and pick is None)
                    ):
                        continue
                    d = 12
                elif glyph in {O + 32, O + 41}:
                    if not flying and all(x is None for x in (ring, boot, cold)):
                        continue
                    d = 2 if flying else 5
                elif glyph in {O + 15, O + 16}:
                    d = 3
                elif glyph in {O + 17, O + 18, O + 34}:
                    continue
                elif glyph == 0 and tile is not None:
                    d = 4 if tile in ("S", "+", "?") else 2
                elif glyph == 0:
                    if (
                        raw < nh.GLYPH_CMAP_OFF and raw != nh.GLYPH_INVISIBLE
                    ):  # a visible monster or object stands there
                        d = 2
                    elif center is not None and distance(n, center) <= 2:
                        d = 5
                    else:
                        continue
                else:
                    d = 1
                if raw == nh.GLYPH_OBJ_OFF + 447:
                    d = max(d, 8)
                if level == self.sanctum and n != target and 0 <= raw < nh.NUMMONS:
                    d += 6
                if sanctum:
                    d += 2 * int(nearby_monsters[n])
                    # Fire traps form a continuous ring around the temple. A
                    # crossing is necessary, walking along the ring is avoidable.
                    row, col = n[0] - top, n[1] - left
                    if (row in (5, 12) and 13 <= col <= 23) or (col in (13, 23) and 5 <= row <= 12):
                        d += 14
                score = cost + d
                if score >= costs.get(n, 1 << 30):
                    continue
                costs[n] = score
                first[n] = (n, key) if p == pos else first[p]
                heappush(q, (score, n))
        if target not in first:
            return None
        nxt, key = first[target]
        glyph = int(terrain[nxt])
        self.prev_attempt = ((level, pos), nxt)
        visible_glyph = int(obs["glyphs"][nxt])
        if visible_glyph == nh.GLYPH_OBJ_OFF + 447:
            dy, dx = nxt[0] - pos[0], nxt[1] - pos[1]
            beyond = nxt[0] + dy, nxt[1] + dx
            direction = level, pos, nxt
            if (not flying and 0 <= beyond[0] < Y and 0 < beyond[1] < X
                and (O + 17 < terrain[beyond] < O + 32 or hint.get(beyond) == ".")
                and self.push_attempts.get(direction, -10) + 7 < turn):
                self.push_attempts[direction] = turn
                return ord(key)
            wand = self._item(bag, ["wand of striking"]) or self._item(bag, ["wand of teleportation"])
            if wand or pick:
                return self.queue(
                    nh.Command.ZAP if wand else nh.Command.APPLY,
                    (("what do you want",), wand or pick),
                    (("direction", "dig"), ord(key)),
                )
            self.blocked[level, nxt] = turn + 10
            return None
        if 0 <= visible_glyph < nh.NUMMONS and (
            flying or glyph not in {O + 32, O + 34, O + 41}
        ):
            if (
                level == self.sanctum
                and self.drop_goals.get(level) is None
                and visible_glyph not in (HIGH_PRIEST, WIZ)
            ):
                blocked = (level, pos, nxt)
                attempts = self.obstruction.get(blocked, 0) + 1
                self.obstruction[blocked] = attempts
                if attempts >= 3:
                    teleport = self._item(bag, ["wand of teleportation"])
                    if teleport is not None:
                        self.obstruction[blocked] = 0
                        return self.queue(
                            nh.Command.ZAP,
                            (("what do you want",), teleport),
                            (("direction",), ord(key)),
                        )
                    monster = nh.permonst(visible_glyph)
                    if monster.mlet in "@hHDTC" and self._ray_safe(bag):
                        death = self._item(bag, ["wand of death"])
                        charges = death and re.search(r"\(\d+:(\d+)\)", dict(bag)[death])
                        if charges and int(charges[1]) >= 2:
                            # Clear a living blocker in the narrow approach while
                            # keeping a charge for the high priest in his temple.
                            self.obstruction[blocked] = 0
                            return self.queue(
                                nh.Command.ZAP,
                                (("what do you want",), death),
                                (("direction",), ord(key)),
                            )
            # An occupant obscures the old map feature; bumping attacks or asks before attacking a peaceful one.
            self.stuck = 0
            return ord(key)
        hinted = hint.get(nxt)
        if O + 1 <= glyph <= O + 11 and hinted in ("S", "?"):
            self.prev_attempt = None
            detect = self._item(bag, ["wand of secret door detection"])
            if detect and all(
                distance(pos, p) > 6 for (lev, p) in self.detected if lev == level
            ):
                self.detected[level, pos] = True
                return self.queue(nh.Command.ZAP, (("what do you want",), detect))
            if level == self.sanctum and layout is not None:
                top, left = layout[1]
                bell = next(
                    (
                        letter
                        for letter, raw in bag
                        if kind(raw) == "bell"
                        and "cursed " not in raw.replace("uncursed", "")
                        and "(0:0)" not in raw
                    ),
                    None,
                )
                if (
                    bell
                    and distance(pos, (top + 8, left + 18)) <= 6
                    and level not in self.bell_regions
                ):
                    self.bell_regions.add(level)
                    return self.queue(nh.Command.APPLY, (("what do you want",), bell))
            if (
                layout is not None
                and layout[0] == "wizard1"
                and hinted == "?"
                and level not in self.bell_regions
            ):
                bell = next(
                    (
                        letter
                        for letter, raw in bag
                        if kind(raw) == "bell"
                        and not re.search(r"\bcursed\b|\(\d+:[01]\)", raw)
                    ),
                    None,
                )
                if bell:
                    self.bell_regions.add(level)
                    return self.queue(nh.Command.APPLY, (("what do you want",), bell))
            if (level == self.sanctum and hinted == "?" and pick
                and ("uncursed" in dict(bag)[pick].split() or "blessed" in dict(bag)[pick].split())):
                # Sanctum stone cannot be dug. A secret door in the same wall
                # can be excavated, and a negative result rules out the tile.
                self.temple_probe = (level, pos, nxt, turn)
                return self.queue(nh.Command.APPLY, (("what do you want",), pick),
                                  (("direction",), ord(key)))
            # One explicit search examines all eight neighbors. In the randomized
            # morgue and temple, look along the rest of the perimeter before
            # returning to a wall which has repeatedly looked solid.
            for dy, dx in DIRECTIONS:
                adjacent = (pos[0] + dy, pos[1] + dx)
                if hint.get(adjacent) in ("?", "S"):
                    at = level, adjacent
                    self.searched[at] = self.searched.get(at, 0) + 1
            n = self.searched.get((level, nxt), 0)
            if n % 10 == 0:
                self.blocked[level, nxt] = turn + (70 if hinted == "?" else 8)
            return ord("s")
        if glyph in (O + 15, O + 16):
            at = (level, nxt)
            attempts = self.close_attempts.get(at, 0)
            self.close_attempts[at] = attempts + 1
            prompt = (("direction",), ord(key))
            if attempts % 2 == 0:
                return self.queue(nh.Command.OPEN, prompt)
            lock = self._item(bag, ["skeleton key", "lock pick", "credit card"])
            if lock:
                return self.queue(
                    nh.Command.APPLY,
                    (("what do you want",), lock),
                    prompt,
                    (("unlock", "pick its lock"), ord("y")),
                )
            if flying:
                # Levitation prevents kicking an ordinary door. Temporarily remove its source on dry land.
                source = next(
                    (
                        (l, s)
                        for l, s in bag
                        if "levitation" in s
                        and ("on left" in s or "on right" in s or "being worn" in s)
                    ),
                    None,
                )
                if source and terrain[pos] not in {O + 32, O + 34, O + 41}:
                    l, s = source
                    return self.queue(
                        nh.Command.REMOVE if "ring" in s else nh.Command.TAKEOFF,
                        (("what do you want",), l),
                    )
            return self.queue(nh.Command.KICK, prompt)
        if O + 1 <= glyph <= O + 11:
            letter = digging if digging else pick
            return self.queue(
                nh.Command.ZAP if digging else nh.Command.APPLY,
                (("what do you want",), letter),
                (("direction", "dig"), ord(key)),
            )
        if glyph in (O + 32, O + 41) and not flying:
            if (
                ring is not None
                and sum("on left" in s or "on right" in s for _, s in bag) < 2
            ):
                hand = "l" if not any("on left" in s for _, s in bag) else "r"
                return self.queue(
                    nh.Command.PUTON,
                    (("what do you want",), ring),
                    (("which ring-finger", "which hand", "ring-finger"), ord(hand)),
                )
            if boot is not None:
                worn = next(
                    (
                        letter
                        for letter, s in bag
                        if letter != boot
                        and ("boots" in s or "shoes" in s)
                        and "being worn" in s
                    ),
                    None,
                )
                if worn:
                    return self.queue(nh.Command.TAKEOFF, (("what do you want",), worn))
                return self.queue(nh.Command.WEAR, (("what do you want",), boot))
            if cold is not None:
                return self.queue(
                    nh.Command.ZAP,
                    (("what do you want",), cold),
                    (("direction",), ord(key)),
                )
            return None
        return ord(key)

    def observe_probe(self, level, message):
        if (
            self.last_probe is None
            or self.last_probe[0] != level
            or "too hard" not in message
        ):
            return
        _, _, dest, _ = self.last_probe
        if dest is None and any(
            word in message for word in ("floor", "ground", "surface")
        ):
            self.stone_floor.add(level)
        elif dest is not None and self.survey is not None:
            self.survey.hard.setdefault(level, set()).add(dest)

    def key(self, obs):
        level, pos = position(obs)
        message = text(obs["message"]).lower()
        if level == self.sanctum:
            supplies = self.sanctum_supplies.check(obs, level, pos)
            if supplies is not None:
                return supplies
        if self.cold_attempt is not None:
            letter, tried = self.cold_attempt
            if int(obs["blstats"][nh.NLE_BL_TIME]) > tried + 2:
                self.cold_attempt = None
            elif "nothing happens" in message:
                self.cold_empty = letter
                self.cold_attempt = None
        if level == self.sanctum and "death ray hits the high priest" in message:
            self.priest_resisted_death = True
        if self.temple_probe:
            origin, source, target, started = self.temple_probe
            if origin != level or source != pos or int(obs["blstats"][nh.NLE_BL_TIME]) > started + 5:
                self.temple_probe = None
            elif "too hard" in message and ("wall" in message or "rock" in message):
                self.temple_stone.add((level, target))
                self.temple_probe = None
            elif "opening in" in message or "break through" in message:
                self.mem[level][target] = O + 13
                self.temple_probe = None
        self.observe_probe(level, message)
        if self.boots_name or self.boots_pickup:
            answer = self._finish_boots(obs, level, pos, message)
            if answer is not None:
                return answer
        if level == (6, 1) and "opulent throne here" in message and not self.was_vlad:
            self.was_vlad = True
            self.vlad_depth = 1
        if level[0] == 6 and "vlad the impaler escapes" in message:
            if "down the ladder" in message or "downstairs" in message:
                self.vlad_depth = min(3, level[1] + 1)
            elif "up the ladder" in message or "upstairs" in message:
                self.vlad_depth = max(1, level[1] - 1)
        if self.pack.phase:
            action = self.pack.key(obs)
            if action is not None:
                return action
        if (
            self.banished_liches
            and "what class of monsters do you wish to genocide?" in message
        ):
            self.held_keys.clear()
            return 13 if message.rstrip().endswith(" l") else ord("L")
        if level[0] == 1 and "top of a stairwell leading down" in message:
            self.sanctum = (1, level[1] + 1)
        if level[0] == 1 and (
            level in self.ritual_keys.ritual.squares
            or "you feel a strange vibration" in message
            or "there is a vibrating square here" in message
        ):
            if (
                self.ritual_keys.ritual.cursed_objects
                and self.ritual_keys.ritual.squares.get(level) == pos
                and self.ritual_keys.pending is None
                and not any(obs["misc"])
                and not any(
                    kind(raw) in ("holy water", "remove curse")
                    and "cursed" not in raw.split()
                    for _, raw in inventory(obs)
                )
            ):
                for remedy in ("holy water", "of remove curse"):
                    action = self.pack.open(obs, remedy)
                    if action is not None:
                        return action
            ritual = self.ritual_keys.key(obs)
            if ritual is not None:
                return ritual
        if level[0] == 1 and (
            "you have entered moloch's sanctum" in message
            or "you desecrate this place by your presence" in message
        ):
            self.priest_angry = True
        if level in self.last_boss and (
            "you kill the wizard of yendor" in message
            or "you destroy vlad the impaler" in message
            or "vlad the impaler turns to stone" in message
            or "vlad the impaler is killed" in message
            or "vlad the impaler dies" in message
            or (
                level == self.sanctum
                and (
                    "you kill the high priest" in message
                    or "high priest" in message
                    and any(w in message for w in ("is killed", "dies!"))
                    or int(obs["blstats"][nh.NLE_BL_TIME]) - self.priest_last_ray <= 2
                    and "you kill it" in message
                )
            )
        ):
            self.drop_goals[level] = self.last_boss[level]
        if (
            level == self.sanctum
            and ("picks up" in message or "steals" in message)
            and "amulet of yendor" in message
        ):
            carrier = next(
                (
                    i
                    for i in range(nh.NUMMONS)
                    if any(
                        nh.permonst(i).mname.lower() + verb in message
                        for verb in (" picks up", " steals")
                    )
                ),
                None,
            )
            if carrier is not None:
                self.amulet_carrier = carrier
                self.drop_goals.pop(level, None)
                self.priest_rays = 0
        if (
            level == self.sanctum
            and self.priest_angry
            and "detect the presence" in message
        ):
            locations = np.argwhere(
                np.isin(obs["glyphs"], [nh.GLYPH_OBJ_OFF + 187, nh.GLYPH_OBJ_OFF + 188])
            )
            if len(locations):
                self.drop_goals[level] = min(
                    (tuple(map(int, p)) for p in locations),
                    key=lambda p: distance(pos, p),
                )
        if level == self.sanctum and "for instructions type a '?'" in message:
            return 27
        at_drop = self.drop_goals.get(level) == pos
        layout = self.layouts.get(level)
        if at_drop or layout is not None and layout[0] == "wizard1":
            if at_drop and level == self.sanctum:
                self.book_loot.witnessed_amulets.add((level, pos))
            if at_drop:
                self.book_loot.floor[level, pos] = (
                    "amulet"
                    if level == self.sanctum
                    else "holder" if level[0] == 6 else "book"
                )
            elif layout is not None:
                top, left = layout[1]
                if pos == (top + 5, left + 16):
                    self.book_loot.floor[level, pos] = "book"
            key = self.book_loot.key(obs)
            if key is not None:
                return key
            if (
                at_drop
                and self.book_loot.ignore.get((level, pos), -1)
                > int(obs["blstats"][nh.NLE_BL_TIME])
                and not self.book_loot.phase
            ):
                self.drop_goals.pop(level, None)
        if self.held_keys:
            reply = self._next_prompt(obs)
            if reply is not None:
                return reply
        if self.issued_here is not None and obs["misc"][2]:
            return ord(" ")
        if (
            self.issued_here is not None
            and obs["misc"][1]
            and text(obs["message"]).lower().startswith("call ")
        ):
            return 13
        if (
            level[0] == 1
            and level != self.sanctum
            and not self.ritual_keys.ritual.opened
        ):
            items = obs["inv_strs"].tobytes().lower()
            if (
                self.invocation_search is not None
                or b"papyrus spellbook" in items
                or b"book of the dead" in items
            ):
                if self.invocation_search is None:
                    from .invocation_search import InvocationSearch

                    self.invocation_search = InvocationSearch()
                seek = self.invocation_search.key(obs, self)
                if seek is not None:
                    return seek
        key = self._decision(obs)
        if (
            key is None
            and not any(obs["misc"])
            and (
                level in self.tower_levels
                or level in self.moats
                and level not in self.inspected_towers
                or level == self.sanctum
            )
        ):
            current = inventory(obs)
            done = (
                any(kind(raw) == "book" for _, raw in current)
                if level != self.sanctum
                else False
            )
            y, x = pos
            near = obs["glyphs"][max(0, y - 2) : y + 3, max(0, x - 2) : x + 3].copy()
            near[y - max(0, y - 2), x - max(0, x - 2)] = O
            if (
                not done
                and (
                    level == self.sanctum
                    or not np.any((near >= 0) & (near < nh.NUMMONS))
                )
                and self.idle_count < 56
                and int(obs["blstats"][nh.NLE_BL_HP]) > 0
            ):
                self.idle_count += 1
                key = ord(".")
        elif key is not None:
            self.idle_count = 0
        self.issued_here = level if key is not None else None
        return key

    @staticmethod
    def _ray_safe(bag):
        return any(
            ("being worn" in s or "weapon in hand" in s)
            and any(
                t in s
                for t in (
                    "gray dragon scale",
                    "silver dragon scale",
                    "of reflection",
                    "magic resistance",
                    "magicbane",
                )
            )
            for _, s in bag
        )

    def _sanctum_action(self, obs, terrain, layout, level, pos, bag, held):
        if layout is None:
            return None
        top, left = layout[1]
        altar = (top + 8, left + 18)
        now = int(obs["blstats"][nh.NLE_BL_TIME])
        glyphs = obs["glyphs"]
        if now > self.sanctum_threat_turn and self._ray_safe(bag):
            danger = []
            for (dy, dx), key in DIRECTIONS.items():
                for span in range(1, 5):
                    y, x = pos[0] + span * dy, pos[1] + span * dx
                    if not (0 <= y < glyphs.shape[0] and 0 < x < glyphs.shape[1]):
                        break
                    symbol = int(glyphs[y, x])
                    if symbol == WIZ or symbol in FLAYERS:
                        danger.append((int(symbol not in FLAYERS), span, key))
                        break
                    if symbol < nh.GLYPH_OBJ_OFF or symbol == O or O < symbol <= O + 11 or symbol in (O + 15, O + 16):
                        break
            if danger:
                wand = self._item(bag, ["wand of death"]) or self._item(bag, ["wand of teleportation"])
                if wand:
                    self.sanctum_threat_turn = now + 1
                    return self.queue(nh.Command.ZAP, (("what do you want",), wand),
                                      (("direction",), ord(min(danger)[2])))
        sword = self._item(bag, ["excalibur", "grayswandir"])
        if not self.temple_probe and sword and "weapon in hand" not in dict(bag)[sword] and not any("corpse" in raw and "weapon in hand" in raw and ("cockatrice" in raw or "chickatrice" in raw) for _,raw in bag) and not any(
            "weapon in hand" in raw and "cursed" in raw.split() for _, raw in bag
        ):
            return self.queue(nh.Command.WIELD, (("what do you want",), sword))
        if now >= self.sanctum_boot_change and distance(pos, (top + 15, left + 63)) <= 3:
            speed = self._item(bag, ["speed boots", "boots of speed"])
            if speed and "being worn" not in dict(bag)[speed]:
                water = next((l for l, s in bag if "being worn" in s and
                              ("named vlad shoes" in s or "water walking" in s)), None)
                other_boots = any("being worn" in s and ("boots" in s or "shoes" in s)
                                  for _, s in bag)
                if water is not None:
                    self.sanctum_boot_change = now + 3
                    return self.queue(nh.Command.TAKEOFF, (("what do you want",), water))
                if not other_boots:
                    self.sanctum_boot_change = now + 5
                    return self.queue(nh.Command.WEAR, (("what do you want",), speed))
            displaced = self._item(bag, ["cloak of displacement"])
            if displaced and "being worn" not in dict(bag)[displaced]:
                cloak = next(((l, s) for l, s in bag if "being worn" in s and
                             any(t in s for t in ("cloak", "mummy wrapping", "robe"))), None)
                if cloak is None:
                    return self.queue(nh.Command.WEAR, (("what do you want",), displaced))
                if "cursed" not in cloak[1].split() and (
                    "magic resistance" not in cloak[1] or any("gray dragon scale" in s and
                    "being worn" in s for _, s in bag)
                ):
                    self.sanctum_boot_change = now + 2
                    return self.queue(nh.Command.TAKEOFF, (("what do you want",), cloak[0]))
            fire_ring = self._item(bag, ["ring of fire resistance"])
            worn_rings = [(l, s) for l, s in bag if "on left" in s or "on right" in s]
            if fire_ring and all(l != fire_ring for l, _ in worn_rings):
                if len(worn_rings) < 2:
                    hand = ord("r") if any("on left" in s for _, s in worn_rings) else ord("l")
                    return self.queue(nh.Command.PUTON, (("what do you want",), fire_ring),
                                      (("ring-finger", "which hand"), hand))
                control = next((l for l, s in worn_rings if "teleport control" in s
                                and "cursed" not in s.split()), None)
                if control:
                    self.sanctum_boot_change = now + 2
                    return self.queue(nh.Command.REMOVE, (("what do you want",), control))
        pos_plausible = (
            top + 7 <= pos[0] <= top + 10 and left + 15 <= pos[1] <= left + 21
        )
        self.priest_angry |= pos_plausible
        if "amulet" in held:
            # A cursed potion of gain level carries the hero and the Amulet through the Sanctum ceiling.
            rise = next(
                (
                    l
                    for l, s in bag
                    if "cursed" in s.split()
                    and "of gain level" in s
                    and "unpaid" not in s
                ),
                None,
            )
            if rise is None and not self.tried_rise:
                action = self.pack.open(obs, "of gain level")
                if action is not None:
                    return action
            if rise is not None and not self.tried_rise:
                self.tried_rise = True
                return self.queue(nh.Command.QUAFF, (("what do you want",), rise))
            landing = (top + 15, left + 63)
            if pos == landing:
                return ord("<")
            return self._move(obs, terrain, level, pos, landing, bag)
        if not self.tried_conflict:
            conflict = self._item(bag, ["ring of conflict"])
            worn = [s for _, s in bag if "on left" in s or "on right" in s]
            if (
                conflict
                and len(worn) < 2
                and not any("ring of conflict" in s for s in worn)
            ):
                self.tried_conflict = True
                hand = "l" if not any("on left" in s for s in worn) else "r"
                return self.queue(
                    nh.Command.PUTON,
                    (("what do you want",), conflict),
                    (("ring-finger", "which hand"), ord(hand)),
                )
        b = obs["blstats"]
        if int(b[nh.NLE_BL_HP]) * 3 < int(b[nh.NLE_BL_HPMAX]) * 2:
            heal = self._item(
                bag,
                [
                    "potion of full healing",
                    "potions of full healing",
                    "potion of extra healing",
                    "potions of extra healing",
                    "potion of healing",
                    "potions of healing",
                ],
            )
            if heal:
                return self.queue(nh.Command.QUAFF, (("what do you want",), heal))
            action = self.pack.open(obs, "of full healing")
            if action is not None:
                return action
        priests = [
            tuple(map(int, p)) for p in np.argwhere(glyphs == self.amulet_carrier)
        ]
        charging = self._item(bag, ["of charging"])
        empty_death = next((l for l, s in bag if "wand of death" in s and "(0:0)" in s), None)
        if charging and empty_death:
            return self.queue(nh.Command.READ, (("what do you want",), charging),
                              (("what do you want to charge",), empty_death))
        if False and self.priest_angry and priests and not self._item(bag, ["wand of death"]):
            priest = min(priests, key=lambda p: distance(pos, p))
            if (now > self.priest_withdraw_after and distance(pos, priest) <= 3
                and int(b[nh.NLE_BL_HP]) * 4 < int(b[nh.NLE_BL_HPMAX]) * 3):
                self.priest_withdraw_until = now + 32
                self.priest_withdraw_after = now + 45
            if now <= self.priest_withdraw_until:
                doors = [p for p, char in layout[2].items() if char == "?" and
                         terrain[p] in (O+12, O+13, O+14, O+15, O+16, O+19, O+20)]
                if doors:
                    door = min(doors, key=lambda p: distance(pos, p))
                    y, x = door
                    if x in (left+14, left+22):
                        dx = -1 if x < altar[1] else 1
                        hold = y, x + (3 if distance(pos, priest) < 2 else 2) * dx
                    else:
                        dy = -1 if y < altar[0] else 1
                        hold = y + (3 if distance(pos, priest) < 2 else 2) * dy, x
                    if pos != hold:
                        action = self._move(obs, terrain, level, pos, hold, bag)
                        if action is not None:
                            return action
                    if distance(pos, priest) > 1:
                        return ord(".")
        if priests and self._ray_safe(bag):
            ranged = min(priests, key=lambda p: distance(pos, p))
            dy, dx = ranged[0] - pos[0], ranged[1] - pos[1]
            span = distance(pos, ranged)
            if 0 < span <= 7 and (not dx or not dy or abs(dx) == abs(dy)):
                unit = int(np.sign(dy)), int(np.sign(dx))
                line = [int(glyphs[pos[0] + i*unit[0], pos[1] + i*unit[1]]) for i in range(1, span)]
                if not any((O <= g <= O+11 or g in (O+15, O+16) or
                            nh.GLYPH_PET_OFF <= g < nh.GLYPH_INVIS_OFF) for g in line):
                    charged = self._item(bag, ["wand of death"])
                    if charged and not self.priest_resisted_death:
                        self.drop_goals[level] = ranged
                        self.priest_last_ray = now
                        self.priest_rays += 1
                        return self.queue(nh.Command.ZAP, (("what do you want",), charged),
                                          (("direction",), ord(DIRECTIONS[unit])))
                    if empty_death and not self.priest_resisted_death and now > self.last_death_wrest:
                        # An exhausted wand has one last charge that can be wrested with repeated zaps.
                        if span > 1 or int(b[nh.NLE_BL_HP]) * 3 < int(b[nh.NLE_BL_HPMAX]):
                            self.last_death_wrest = now
                            self.drop_goals[level] = ranged
                            return self.queue(nh.Command.ZAP, (("what do you want",), empty_death),
                                              (("direction",), ord(DIRECTIONS[unit])))
        if self.priest_angry and priests:
            priest = min(priests, key=lambda p: distance(p, pos))
            self.last_boss[level] = priest
            dy, dx = priest[0] - pos[0], priest[1] - pos[1]
            aligned = (dy == 0 or dx == 0 or abs(dx) == abs(dy)) and 0 < distance(
                priest, pos
            ) <= 6
            if aligned and self.priest_rays < 4 and self._ray_safe(bag):
                delta = (int(np.sign(dy)), int(np.sign(dx)))
                between = [
                    int(glyphs[pos[0] + i * delta[0], pos[1] + i * delta[1]])
                    for i in range(1, distance(priest, pos))
                ]
                death = None if self.priest_resisted_death else self._item(bag, ["wand of death"])
                cold = self._item(bag, ["wand of cold"])
                sleep = self._item(bag, ["wand of sleep"]) if now > self.sanctum_sleep_turn + 3 else None
                wand = death or (cold if cold != self.cold_empty else None) or sleep
                if wand and not any(
                    nh.GLYPH_PET_OFF <= g < nh.GLYPH_INVIS_OFF or O + 1 <= g <= O + 11
                    for g in between
                ):
                    self.priest_rays += 1
                    self.priest_last_ray = int(b[nh.NLE_BL_TIME])
                    self.drop_goals[level] = priest
                    if wand == cold:
                        self.cold_attempt = (cold, now)
                    if wand == sleep:
                        self.sanctum_sleep_turn = now
                    return self.queue(
                        nh.Command.ZAP,
                        (("what do you want",), wand),
                        (("direction",), ord(DIRECTIONS[delta])),
                    )
            if (dy, dx) in DIRECTIONS:
                return ord(DIRECTIONS[dy, dx])
        if not self.priest_angry and now > self.sanctum_approach_ray + 1 and self._ray_safe(bag):
            death = self._item(bag, ["wand of death"])
            charges = death and re.search(r"\(\d+:(\d+)\)", dict(bag)[death])
            cold = self._item(bag, ["wand of cold"])
            spare = death if charges and int(charges[1]) >= 2 else None
            sleep = self._item(bag, ["wand of sleep"]) if self.sanctum_sleep_uses < 99 and now >= self.sanctum_sleep_turn + 2 else None
            wand = spare or sleep or (cold if cold != self.cold_empty else None)
            if wand:
                lanes = []
                for (dy, dx), key in DIRECTIONS.items():
                    hits = []
                    for steps in range(1, 7):
                        p = pos[0] + steps * dy, pos[1] + steps * dx
                        if not (0 <= p[0] < glyphs.shape[0] and 0 < p[1] < glyphs.shape[1]):
                            break
                        symbol = int(glyphs[p])
                        if symbol == O or O + 1 <= terrain[p] <= O + 11 or terrain[p] in (O + 15, O + 16):
                            break
                        if nh.GLYPH_PET_OFF <= symbol < nh.GLYPH_INVIS_OFF:
                            hits.clear()
                            break
                        vampire = 0 <= symbol < nh.NUMMONS and nh.permonst(symbol).mlet == "V"
                        if symbol == ALIGNED_PRIEST or (not spare and vampire):
                            hits.append(steps)
                    if hits:
                        lanes.append((len(hits), -hits[0], key))
                if lanes:
                    self.sanctum_approach_ray = now
                    if wand == cold:
                        self.cold_attempt = (cold, now)
                    if wand == sleep:
                        self.sanctum_sleep_turn = now
                        self.sanctum_sleep_uses += 1
                    return self.queue(nh.Command.ZAP, (("what do you want",), wand),
                                      (("direction",), ord(max(lanes)[2])))
        if not self.priest_angry:
            screen = self._sanctum_retreat(obs, terrain, layout, level, pos, bag)
            if screen is not None:
                return screen
            if pos[1] < left + 30:
                hp, cap = map(int, (b[nh.NLE_BL_HP], b[nh.NLE_BL_HPMAX]))
                if self.temple_regroup_until is None and hp * 4 < cap * 3:
                    self.temple_regroup_until = now + 90
                if self.temple_regroup_until and now < self.temple_regroup_until:
                    if hp * 10 >= cap * 10:
                        self.temple_regroup_until = 0
                    else:
                        enemies = np.argwhere(glyphs < nh.NUMMONS)
                        enemies = enemies[(enemies != pos).any(axis=1)]
                        def separation(p):
                            if not len(enemies):
                                return (8, 0)
                            distances = np.max(np.abs(enemies - p), axis=1)
                            return min(int(distances.min()), 8), -int(np.count_nonzero(distances <= 3))
                        room = {pos: ord(".")}
                        for (dy, dx), key in DIRECTIONS.items():
                            p = pos[0] + dy, pos[1] + dx
                            if (0 <= p[0] < glyphs.shape[0] and 0 < p[1] < glyphs.shape[1]
                                and layout[2].get(p) == "." and terrain[p] in (0, O+19, O+20, O+21)
                                and int(glyphs[p]) >= nh.NUMMONS):
                                room[p] = ord(key)
                        safest = max(room, key=lambda p: (separation(p), p == pos,
                                     -distance(p, (top + 4, left + 11))))
                        if safest != pos or separation(pos)[0] >= 2:
                            return room[safest]
            walls = [p for p, char in layout[2].items() if char == "?"]
            opened = [p for p in walls if terrain[p] in (O + 12, O + 13, O + 14, O + 15, O + 16,
                                                        O + 19, O + 20)]
            if opened:
                door = min(opened, key=lambda p: distance(pos, p))
                self.temple_stone.update((level, p) for p in walls if p != door)
            elif pos[1] < left + 30:
                bell = next((l for l, raw in bag if kind(raw) == "bell" and
                             "cursed" not in raw.split() and not re.search(r"\(\d+:0\)", raw)), None)
                corners = [(top + 5, left + 23), (top + 12, left + 13)]
                corner = next((p for p in corners if p not in self.temple_corners), None)
                if corner and bell:
                    if pos == corner:
                        self.temple_corners.add(corner)
                        self.bell_regions.add(level)
                        return self.queue(nh.Command.APPLY, (("what do you want",), bell))
                    move = self._move(obs, terrain, level, pos, corner, bag, outside_temple=True)
                    if move is not None:
                        return move
        grounds = [
            tuple(map(int, p))
            for p in np.argwhere(
                np.isin(glyphs, [nh.GLYPH_OBJ_OFF + 187, nh.GLYPH_OBJ_OFF + 188])
            )
        ]
        if (
            not grounds
            and self.priest_angry
            and self.priest_rays
            and not priests
            and level not in self.drop_goals
        ):
            turn = int(b[nh.NLE_BL_TIME])
            if turn > self.amulet_search_turn + 15 and not int(
                b[nh.NLE_BL_CONDITION]
            ) & (nh.BL_MASK_CONF | nh.BL_MASK_HALLU | nh.BL_MASK_BLIND):
                orb = self._item(bag, ["orb of fate", "crystal ball"])
                if orb is not None:
                    self.amulet_search_turn = turn
                    return self.queue(
                        nh.Command.APPLY,
                        (("what do you want",), orb),
                        (("what do you look",), ord('"')),
                    )
        if level in self.drop_goals:
            grounds.append(self.drop_goals[level])
        targets = sorted(set(grounds), key=lambda p: distance(p, pos))
        if self.priest_angry:
            targets.extend(sorted(priests, key=lambda p: distance(pos, p)))
        targets.append(altar)
        for target in targets:
            step = self._move(obs, terrain, level, pos, target, bag)
            if step is not None:
                return step
        return None

    def _sanctum_retreat(self, obs, terrain, layout, level, pos, bag):
        """Draw ordinary priests through the narrow corridor outside their hall."""
        top, left = layout[1]
        b = obs["blstats"]
        now, hp, cap = (int(b[i]) for i in (nh.NLE_BL_TIME, nh.NLE_BL_HP, nh.NLE_BL_HPMAX))
        nearby = [
            tuple(map(int, p)) for p in np.argwhere(obs["glyphs"] == ALIGNED_PRIEST)
            if distance(p, pos) <= 5
        ]
        adjacent = [p for p in nearby if distance(p, pos) <= 1]
        if (now > self.sanctum_retreat_after and pos[1] <= left + 38
            and nearby and (len(nearby) >= 2 or hp * 5 < cap * 4)):
            self.sanctum_retreat_until = now + 18
            self.sanctum_retreat_after = now + 25
        if now > self.sanctum_retreat_until:
            return None
        in_corridor = pos[0] == top + 6 and left + 35 <= pos[1] <= left + 39
        if in_corridor and len(adjacent) == 1 and hp * 3 >= cap * 2:
            dy, dx = adjacent[0][0] - pos[0], adjacent[0][1] - pos[1]
            return ord(DIRECTIONS[dy, dx])
        hold = (top + 6, left + (39 if adjacent or hp * 3 < cap * 2 else 37))
        if pos != hold:
            return self._move(obs, terrain, level, pos, hold, bag)
        return ord(".")

    def _vlad_candles(self, obs, level, pos, bag):
        terrain = self._update(obs, level, pos)
        layout = self._layout(level, pos, terrain)
        if layout is None:
            return None
        top, left = layout[1]
        niches = [(top + y, left + x) for y in (1, 9) for x in (3, 7, 11)]
        if self.cache_tile is not None and self.pack.result == "checked":
            self.cache_checked.add(self.cache_tile)
            self.cache_tile = None
            self.pack.result = None
        if pos == self.cache_tile and self.pack.result == "locked":
            key = self._item(bag, ["skeleton key", "lock pick"])
            self.pack.result = None
            if key:
                return self.queue(
                    nh.Command.APPLY,
                    (("what do you want",), key),
                    (("in what direction",), ord(".")),
                    (("unlock", "pick its lock"), ord("y")),
                )
            self.cache_checked.add(pos)
        for target in sorted(
            (p for p in niches if p not in self.cache_checked),
            key=lambda p: (distance(pos, p), p),
        ):
            if pos == target:
                n = self.cache_attempts.get(pos, 0)
                if n >= 4:
                    self.cache_checked.add(pos)
                    continue
                lev = next(
                    (
                        (l, raw)
                        for l, raw in bag
                        if "levitation" in raw
                        and (
                            "on left" in raw or "on right" in raw or "being worn" in raw
                        )
                    ),
                    None,
                )
                if lev:
                    return self.queue(
                        nh.Command.REMOVE if "ring" in lev[1] else nh.Command.TAKEOFF,
                        (("what do you want",), lev[0]),
                    )
                self.cache_tile = pos
                self.cache_attempts[pos] = n + 1
                return self.pack.loot_candles()
            step = self._move(obs, terrain, level, pos, target, bag)
            if step is not None:
                return step
        return None

    def _finish_boots(self, obs, level, pos, message):
        if self.boots_name:
            stage, letter, remaining = self.boots_name
            if (
                stage == "menu"
                and b"What do you want to name?" in obs["tty_chars"].tobytes()
            ):
                self.boots_name = "inventory", letter, remaining
                return ord("i")
            if stage == "inventory" and "what do you want to name?" in message:
                self.boots_name = "name", letter, remaining
                return letter
            if stage == "name" and "what do you want to name" in message:
                key = remaining.pop(0)
                if not remaining:
                    self.boots_name = None
                return key
            self.boots_name = None
            return 27 if any(obs["misc"]) else None
        origin, before, stage = self.boots_pickup
        if level != (6, 2) or pos != origin:
            self.boots_pickup = None
            return None
        bag = inventory(obs)
        acquired = next(
            (letter for letter, raw in bag if letter not in before and "boots" in raw),
            None,
        )
        if acquired is not None:
            if any(obs["misc"]):
                return ord(" ") if obs["misc"][2] else 27
            self.boots_pickup = None
            self.boots_name = "menu", acquired, [*map(ord, "vlad shoes"), 13]
            return int(nh.Command.CALL)
        if stage == "selected":
            self.boots_pickup = origin, before, "collect"
            return 13
        for row in obs["tty_chars"]:
            line = text(row).strip()
            match = re.search(
                r"(?:^|\s)([a-zA-Z])\s+[-+]\s+.*\bboots\b", line, flags=re.I
            )
            if match and b"Pick up what?" in obs["tty_chars"].tobytes():
                self.boots_pickup = origin, before, "selected"
                return ord(match[1])
        if obs["misc"][2]:
            return ord(" ")
        self.boots_pickup = None
        self.boots_checked.add(pos)
        return 27 if any(obs["misc"]) else None

    def _vlad_boots(self, obs, level, pos, bag, terrain, layout):
        if layout is None or self._item(
            bag,
            [
                "ring of levitation",
                "levitation boots",
                "water walking boots",
                "named vlad shoes",
            ],
        ):
            return None
        now = int(obs["blstats"][nh.NLE_BL_TIME])
        if self.boots_started is None:
            self.boots_started = now
        if now > self.boots_started + 180 or int(
            obs["blstats"][nh.NLE_BL_HP]
        ) * 2 < int(obs["blstats"][nh.NLE_BL_HPMAX]):
            return None
        top, left = layout[1]
        # One of these ten occupied/empty niches has the placed water walking boots, independent of shuffled appearance.
        niches = {(top + y, left + x) for y in (1, 9) for x in (3, 7, 11)} | {
            (top + y, left + x) for y in (3, 7) for x in (1, 13)
        }
        self.boots_seen.update(
            tuple(map(int, p))
            for p in np.argwhere(np.isin(obs["glyphs"], NICHE_BOOTS))
            if tuple(map(int, p)) in niches
        )
        if pos in niches:
            if pos in self.boots_seen or "boots" in text(obs["message"]).lower():
                if pos not in self.boots_checked:
                    self.boots_checked.add(pos)
                    self.boots_pickup = pos, {letter for letter, _ in bag}, "collect"
                    return int(nh.Command.PICKUP)
            self.boots_checked.add(pos)
        for dest in sorted(
            niches - self.boots_checked,
            key=lambda p: (p not in self.boots_seen, distance(pos, p), p),
        ):
            step = self._move(obs, terrain, level, pos, dest, bag)
            if step is not None:
                return step
        return None

    def _survey_tower(self, obs, level, pos, terrain, bag, *, descend_only=False):
        """Walk to the published central site, inspect the actual moat, then change levels."""
        if self.survey is None:
            from .ascent_route import AscentRoute

            self.survey = AscentRoute()
            self.survey.avoid_falls = True
        route = self.survey
        now = int(obs["blstats"][nh.NLE_BL_TIME])
        if self.last_probe and self.last_probe[0] == level:
            _, oldpos, dest, when = self.last_probe
            if dest is not None and oldpos == pos and now == when:
                route.tmp_block.setdefault(level, {})[dest] = now + 6
        self.last_probe = None
        route.visits.setdefault(level, np.zeros(terrain.shape, dtype=np.int32))[
            pos
        ] += 1
        walking, diagonal, dis = route._field(obs, level, pos, terrain, bag)
        # NetHack aligns both 9x8 false towers to the center of the maze; the NLE map omits column zero.
        cy, cx = terrain.shape[0] // 2 + 1, terrain.shape[1] // 2 - 1
        central = (cy, cx)
        patch = terrain[cy - 3 : cy + 4, cx - 3 : cx + 4]
        ring = patch[WATER_RING.astype(bool)]
        water = np.isin(ring, [O + 32, O + 41])
        if descend_only:
            self.stone_floor.add(level)
        elif np.count_nonzero(water) >= 3:
            self.moats[level] = central
        elif np.count_nonzero((ring > O) & ~water) >= 4:
            self.inspected_towers.add(level)
        up = level[1] > 22
        if (
            level in self.moats
            and level not in self.inspected_towers
            and not up
            and not descend_only
        ):
            return None
        finished = descend_only or level in self.inspected_towers or up
        if finished:
            feature = O + (23 if up else 24)
            targets = [tuple(map(int, p)) for p in np.argwhere(terrain == feature)]
            if pos in targets:
                return ord("<" if up else ">")
            if not up and level not in self.stone_floor:
                tool = self._item(bag, ["pick-axe", "mattock"]) or self._item(
                    bag, ["wand of digging"]
                )
                if tool and terrain[pos] not in (O + 23, O + 24, O + 32, O + 41):
                    self.last_probe = level, pos, None, now
                    return self.queue(
                        (
                            nh.Command.ZAP
                            if "wand" in dict(bag)[tool]
                            else nh.Command.APPLY
                        ),
                        (("what do you want",), tool),
                        (("direction", "dig"), ord(">")),
                    )
            if not targets:
                candidates = (dis > 0) & (route.visits[level] == 0)
                frontiers = candidates & maximum_filter(terrain == 0, size=3)
                targets = [
                    tuple(map(int, p))
                    for p in np.argwhere(frontiers if frontiers.any() else candidates)
                ]
                if not targets:
                    targets = [
                        (y, x)
                        for y in range(1, 20, 2)
                        for x in range(3, 78, 2)
                        if terrain[y, x] == 0
                        and obs["glyphs"][y, x] == O
                        and (y, x) not in route.hard.get(level, ())
                    ]
        else:
            reach = np.argwhere((dis >= 0) & (route.visits[level] == 0))
            targets = [central]
            if len(reach):
                closest = min(
                    (tuple(map(int, p)) for p in reach),
                    key=lambda p: (distance(p, central), int(dis[p])),
                )
                if distance(closest, central) <= max(2, distance(pos, central) - 2):
                    targets = [closest]
        if not targets:
            return None
        target = min(
            targets,
            key=lambda p: (
                dis[p] < 0,
                int(dis[p]) if dis[p] >= 0 else distance(p, pos),
            ),
        )
        if dis[target] >= 0:
            step = route._step(
                obs, level, pos, terrain, bag, target, walking, diagonal, dis
            )
        else:
            step = route._through_walls(
                obs, level, pos, [target], terrain, bag, walking
            )
        if route.motion.held_keys:
            self.held_keys = route.motion.held_keys
        if step is not None and route.last_action is not None:
            self.last_probe = level, pos, route.last_action[2], now
        return step

    def _decision(self, obs):
        level, pos = position(obs)
        if self.prev_attempt and "really attack" in text(obs["message"]).lower():
            _, dst = self.prev_attempt
            self.blocked[level, dst] = int(obs["blstats"][nh.NLE_BL_TIME]) + 12
            self.prev_attempt = None
            return ord("n")
        if level[0] not in (1, 6) or any(obs["misc"]):
            return None
        b = obs["blstats"]
        if int(b[nh.NLE_BL_HPMAX]) <= 0 or int(b[nh.NLE_BL_HP]) <= 0:
            return None
        if level[0] == 1 and level[1] < 9:
            return None
        condition = int(b[nh.NLE_BL_CONDITION])
        bag = inventory(obs)
        if level == self.sanctum and np.any(
            (obs["glyphs"] >= nh.GLYPH_SWALLOW_OFF)
            & (obs["glyphs"] < nh.GLYPH_WARNING_OFF)
        ):
            displacement = self._item(bag, ["wand of teleportation"])
            if displacement:
                return self.queue(
                    nh.Command.ZAP,
                    (("what do you want",), displacement),
                    (("direction",), ord("h")),
                )
            return ord("h")
        if level == self.sanctum and condition & nh.BL_MASK_STONE:
            lizard = self._item(bag, ["lizard corpse"])
            if lizard is not None:
                return self.queue(nh.Command.EAT, (("what do you want",), lizard))
        if level == self.sanctum and int(b[nh.NLE_BL_HUNGER]) >= 2:
            meal = next((letter for letter, item in bag if self.sanctum_supplies.food_on_floor(item)
                         and "lizard corpse" not in item and "unpaid" not in item), None)
            meal = meal or self._item(bag, ["lizard corpse"])
            if meal is not None:
                return self.queue(nh.Command.EAT, (("what do you want",), meal))
            now = int(b[nh.NLE_BL_TIME])
            plenty = self._item(bag, ["horn of plenty"])
            if plenty and now > self.food_horn_turn + 40:
                self.food_horn_turn = now
                return self.queue(nh.Command.APPLY, (("what do you want",), plenty))
        if level == self.sanctum and condition & (
            nh.BL_MASK_BLIND
            | nh.BL_MASK_CONF
            | nh.BL_MASK_TERMILL
            | nh.BL_MASK_FOODPOIS
        ):
            horn = self._item(bag, ["unicorn horn"])
            turn = int(b[nh.NLE_BL_TIME])
            cure_blindness = not (condition & nh.BL_MASK_BLIND and not condition &
                (nh.BL_MASK_CONF | nh.BL_MASK_TERMILL | nh.BL_MASK_FOODPOIS)
                and np.any(obs["glyphs"][max(0, pos[0]-1):pos[0]+2, max(0, pos[1]-1):pos[1]+2] == ALIGNED_PRIEST))
            if horn is not None and cure_blindness and turn > self.horn_turn + 1:
                self.horn_turn = turn
                return self.queue(nh.Command.APPLY, (("what do you want",), horn))
            if condition & (nh.BL_MASK_TERMILL | nh.BL_MASK_FOODPOIS):
                heal = self._item(bag, ["of full healing"])
                if heal is not None:
                    return self.queue(nh.Command.QUAFF, (("what do you want",), heal))
        if condition & (
            nh.BL_MASK_STONE
            | nh.BL_MASK_SLIME
            | nh.BL_MASK_STRNGL
            | nh.BL_MASK_FOODPOIS
            | nh.BL_MASK_TERMILL
        ):
            return None
        held = {kind(s) for _, s in bag}
        if (
            level == self.sanctum
            and not self.banished_liches
            and not int(b[nh.NLE_BL_CONDITION]) & (nh.BL_MASK_CONF | nh.BL_MASK_HALLU)
        ):
            scroll = next(
                (
                    l
                    for l, s in bag
                    if "blessed" in s and "of genocide" in s and "unpaid" not in s
                ),
                None,
            )
            own_glyph = int(obs["glyphs"][pos])
            is_lich = 0 <= own_glyph < nh.NUMMONS and nh.permonst(own_glyph).mlet == "L"
            if scroll and not is_lich:
                self.banished_liches = True
                return self.queue(
                    nh.Command.READ,
                    (("what do you want",), scroll),
                    (("what class of monsters",), ord("L")),
                    (("what class of monsters",), 13),
                )
        if level == self.sanctum:
            terrain = self._update(obs, level, pos)
            layout = self._layout(level, pos, terrain)
            return self._sanctum_action(obs, terrain, layout, level, pos, bag, held)
        if level == (6, 1) and "holder" in held and candle_count(bag) < 7:
            return self._vlad_candles(obs, level, pos, bag)
        if level[0] == 6 and "holder" in held:
            terrain = self._update(obs, level, pos)
            layout = self._layout(level, pos, terrain)
            need_candles = candle_count(bag) < 7
            if level == (6, 2) and not need_candles:
                equipment = self._vlad_boots(obs, level, pos, bag, terrain, layout)
                if equipment is not None:
                    return equipment
            feature = 25 if need_candles else 24 if level[1] == 3 else 26
            exits = [tuple(map(int, p)) for p in np.argwhere(terrain == O + feature)]
            if not exits and layout is not None:
                name, (y0, x0), _ = layout
                if feature in LANDMARKS[name]:
                    lx, ly = LANDMARKS[name][feature]
                    exits = [(y0 + ly, x0 + lx)]
            if pos in exits:
                return ord("<" if need_candles else ">")
            for exit_tile in exits:
                action = self._move(obs, terrain, level, pos, exit_tile, bag)
                if action is not None:
                    return action
            return None
        if "amulet" in held or (level[0] == 1 and "book" in held):
            return None
        terrain = self._update(obs, level, pos)
        layout = self._layout(level, pos, terrain)
        glyphs = obs["glyphs"]
        boss = VLAD if level[0] == 6 else WIZ
        bosses = [tuple(map(int, p)) for p in np.argwhere(glyphs == boss)]
        if bosses:
            self.last_boss[level] = min(bosses, key=lambda p: distance(pos, p))
        if (
            bosses
            and boss == VLAD
            and "vlad the impaler escapes" not in text(obs["message"]).lower()
        ):
            self.was_vlad = True
            self.vlad_depth = level[1]
        if level[0] == 6:
            sword = self._item(bag, ["excalibur", "grayswandir"])
            if sword and not any(
                "weapon in hand" in raw and ("excalibur" in raw or "grayswandir" in raw)
                for _, raw in bag
            ):
                return self.queue(nh.Command.WIELD, (("what do you want",), sword))
        if (
            level == (6, 1)
            and self.was_vlad
            and self.vlad_depth == 1
            and layout is not None
        ):
            # An uninjured Vlad follows the hero. Injure him only after occupying
            # his escape ladder, where he cannot instantly migrate to heal.
            name, (y0, x0), _ = layout
            lx, ly = LANDMARKS[name][26]
            ladder = (y0 + ly, x0 + lx)
            if pos != ladder:
                retreat = self._move(obs, terrain, level, pos, ladder, bag)
                if retreat is not None:
                    return retreat
        if int(b[nh.NLE_BL_HP]) * 2 < int(b[nh.NLE_BL_HPMAX]):
            healing = self._item(
                bag,
                [
                    "potion of full healing",
                    "potions of full healing",
                    "potion of extra healing",
                    "potions of extra healing",
                ],
            )
            if healing:
                return self.queue(nh.Command.QUAFF, (("what do you want",), healing))
            return None
        for p in bosses:
            dy, dx = p[0] - pos[0], p[1] - pos[1]
            if (
                boss == VLAD
                and max(abs(dy), abs(dx)) <= 4
                and (dy == 0 or dx == 0 or abs(dy) == abs(dx))
                and self._ray_safe(bag)
            ):
                bolt = self._item(bag, ["wand of lightning"])
                if bolt and self.vlad_bolt_turn + 2 < int(b[nh.NLE_BL_TIME]):
                    self.vlad_bolt_turn = int(b[nh.NLE_BL_TIME])
                    delta = int(np.sign(dy)), int(np.sign(dx))
                    return self.queue(
                        nh.Command.ZAP,
                        (("what do you want",), bolt),
                        (("direction",), ord(DIRECTIONS[delta])),
                    )
            if (
                boss == VLAD
                and max(abs(dy), abs(dx)) <= 3
                and (dy == 0 or dx == 0 or abs(dx) == abs(dy))
            ):
                delta = (int(np.sign(dy)), int(np.sign(dx)))
                separated = distance(pos, p) > 1
                safe = separated or any(
                    "ring of free action" in s and ("on left" in s or "on right" in s)
                    for _, s in bag
                )
                potion = self._item(
                    bag, ["potion of paralysis", "potions of paralysis"]
                )
                now = int(b[nh.NLE_BL_TIME])
                if safe and potion and now - self.paralysis_turn >= 8:
                    if all(
                        int(glyphs[pos[0] + step * delta[0], pos[1] + step * delta[1]])
                        >= nh.GLYPH_OBJ_OFF
                        for step in range(1, distance(pos, p))
                    ):
                        self.paralysis_turn = now
                        return self.queue(
                            nh.Command.THROW,
                            (("what do you want",), potion),
                            (("direction",), ord(DIRECTIONS[delta])),
                        )
            if (dy, dx) in DIRECTIONS:
                if boss == WIZ and self._ray_safe(bag):
                    wand = self._item(bag, ["wand of death"])
                    if wand:
                        return self.queue(
                            nh.Command.ZAP,
                            (("what do you want",), wand),
                            (("direction",), ord(DIRECTIONS[dy, dx])),
                        )
                return ord(DIRECTIONS[dy, dx])
        candidates = [
            tuple(map(int, p))
            for p in np.argwhere(
                glyphs == (nh.GLYPH_OBJ_OFF + (237 if level[0] == 6 else 382))
            )
        ]
        if level in self.drop_goals:
            candidates.append(self.drop_goals[level])
        for p in sorted(candidates, key=lambda p: distance(pos, p)):
            if p == self.drop_goals.get(level) and distance(p, pos) == 1:
                feature = int(terrain[p])
                moat = layout is not None and layout[2].get(p) == "}"
                on_water = feature in (O + 32, O + 41) or moat and feature != O + 33
                now = int(b[nh.NLE_BL_TIME])
                cold = self._item(bag, ["wand of cold"])
                if on_water and cold and now > self.frozen_drops.get((level, p), -10) + 2:
                    # Water-walking boots cannot reach the bottom. Invocation
                    # items resist burial, so freezing the pool exposes the Book.
                    self.frozen_drops[level, p] = now
                    delta = p[0] - pos[0], p[1] - pos[1]
                    return self.queue(
                        nh.Command.ZAP,
                        (("what do you want",), cold),
                        (("direction",), ord(DIRECTIONS[delta])),
                    )
            action = self._move(obs, terrain, level, pos, p, bag)
            if action is not None:
                return action
        if level not in self.mapped and (
            level in self.tower_levels or level[0] == 6 and not bosses
        ):
            mapping = next(
                (
                    letter
                    for letter, s in bag
                    if "blessed" in s and "of magic mapping" in s and "unpaid" not in s
                ),
                None,
            )
            if mapping is not None:
                self.mapped.add(level)
                return self.queue(nh.Command.READ, (("what do you want",), mapping))
        if level[0] == 6:
            if self.was_vlad:
                here = level[1]
                pursue = self.vlad_depth or here
                # A wounded covetous vampire heals on the downstairs. A reported
                # escape names the next floor; stay there instead of climbing back.
                descend = here <= pursue
                feature = (24 if here == 3 else 26) if descend else 25
                goals = [
                    tuple(map(int, p)) for p in np.argwhere(terrain == O + feature)
                ]
                if not goals and layout is not None and feature in LANDMARKS[layout[0]]:
                    name, (y0, x0), grid = layout
                    lx, ly = LANDMARKS[name][feature]
                    goals = [(y0 + ly, x0 + lx)]
                if here != pursue and pos in goals:
                    return ord(">" if descend else "<")
                if here == pursue and pos in goals:
                    for (dy, dx), char in DIRECTIONS.items():
                        y, x = pos[0] + dy, pos[1] + dx
                        if (
                            0 <= y < glyphs.shape[0]
                            and 0 < x < glyphs.shape[1]
                            and 0 <= int(glyphs[y, x]) < nh.NUMMONS
                        ):
                            return ord(char)
                    return ord(".")
                for aim in goals:
                    step = self._move(obs, terrain, level, pos, aim, bag)
                    if step is not None:
                        return step
            if level[1] == 1:
                goals = [
                    tuple(map(int, p))
                    for p in np.argwhere(
                        terrain == (O + 26 if self.was_vlad else O + 29)
                    )
                ]
                if not goals and layout is not None:
                    _name, (y0, x0), _grid = layout
                    lx, ly = LANDMARKS[_name][26 if self.was_vlad else 29]
                    goals = [(y0 + ly, x0 + lx)]
                if self.was_vlad and pos in goals:
                    if any(distance(pos, p) <= 2 for p in bosses):
                        return None  # the main combat policy handles an adjacent shapechanged vampire
                    self.ladder_wait += 1
                    if self.ladder_wait <= 10:
                        return ord(".")
                    self.ladder_wait = 0
                    return ord(">")
                goals = bosses + goals
            else:
                goals = [tuple(map(int, p)) for p in np.argwhere(terrain == O + 25)]
                if not goals and layout is not None:
                    _name, (y0, x0), _grid = layout
                    lx, ly = LANDMARKS[_name][25]
                    goals = [(y0 + ly, x0 + lx)]
                if pos in goals:
                    return ord("<")
            for p in goals:
                step = self._move(obs, terrain, level, pos, p, bag)
                if step is not None:
                    return step
            return None
        stage = self.tower_levels.get(level)
        if stage == 2:
            centers = [tuple(map(int, p)) for p in np.argwhere(terrain == O + 25)]
        else:
            # Levels 15..22 can hold a fake tower in an ordinary 20..24-level Gehennom.
            if stage is None and level[1] < 15:
                return None
            center = self.moats.get(level)
            if center is None:
                center = find_moat(terrain, centered=stage is None)
                if center:
                    self.moats[level] = center
            if (
                stage is None
                and "holder" in held
                and (center is None or level in self.inspected_towers or level[1] > 22)
            ):
                survey = self._survey_tower(obs, level, pos, terrain, bag)
                if (
                    survey is not None
                    or level in self.inspected_towers
                    or level[1] > 22
                ):
                    return survey
                center = self.moats.get(level)
            centers = [center] if center is not None else []
            if stage == 3 and (terrain == O + 25).any():
                centers = [tuple(map(int, p)) for p in np.argwhere(terrain == O + 25)]
        if not centers and stage in (1, 2, 3) and layout is not None:
            _name, (y0, x0), _grid = layout
            lx, ly = (16, 5) if stage == 1 else LANDMARKS[_name][25]
            centers = [(y0 + ly, x0 + lx)]
        for center in centers:
            if pos == center:
                if stage in (2, 3):
                    self.pending = (level, stage - 1)
                    return ord("<")
                if stage is None and terrain[pos] == PORTAL:
                    self.pending = (level, 3)
                    return ord(">")
                if stage is None and "holder" in held:
                    self.inspected_towers.add(level)
                    self.pending = None
                    return self._survey_tower(obs, level, pos, terrain, bag)
                return None
            if stage is None and (level, center) in self.visited:
                continue
            step = self._move(
                obs,
                terrain,
                level,
                pos,
                center,
                bag,
                center=center if stage != 2 else None,
            )
            if step is not None:
                if distance(pos, center) <= 1 and stage is None:
                    self.pending = (level, 3)
                return step
        return None
