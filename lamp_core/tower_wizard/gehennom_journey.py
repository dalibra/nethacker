"""Handle the observable hazards on a quest-complete Valkyrie's journey through Gehennom."""

import re
import numpy as np
from nle import nethack as nh
from .endgame import inventory, kind, position, text
from .tower_route import DIRECTIONS, O, TowerRoute
from .ascent_route import AscentRoute
from .known_terrain import KnownTerrain
from ..nhmodel.prayer import critically_low_hp
from scipy.ndimage import maximum_filter


def hold_vlad_descent(agent):
    bl = getattr(agent, "blstats", None)
    if bl is None or bl.dungeon_number != 1 or bl.level_number < 9:
        return False
    bag = inventory(agent._observation)
    held = {kind(s) for _, s in bag}
    return (
        any("orb of fate" in s for _, s in bag)
        and "bell" in held
        and "amulet" not in held
        and ("holder" not in held or ("book" not in held and bl.level_number >= 15))
    )


def reserve_early_charge(agent, item):
    bl = agent.blstats
    if (
        bl.dungeon_number != 1
        or not 1 <= bl.level_number <= 7
        or bl.hitpoints * 2 <= bl.max_hitpoints
    ):
        return False
    raw = item.text or ""
    if re.search(r"\(\d+:(?:[2-9]|[1-9]\d+)\)", raw):
        return False
    return b"Orb of Fate" in agent._observation["inv_strs"].tobytes() and any(
        "pick-axe" in (other.text or "") or "mattock" in (other.text or "")
        for other in agent.inventory.items
    )


# Familiar, nutritious corpses with no hazardous eating effects for a lawful dwarf.
MEALS = frozenset(
    (
        "wolf",
        "winter wolf",
        "winter wolf cub",
        "warg",
        "yeti",
        "ape",
        "monkey",
        "owlbear",
        "gargoyle",
        "winged gargoyle",
        "pyrolisk",
        "tiger",
        "minotaur",
        "ettin",
        "umber hulk",
        "zruty",
        "purple worm",
        "long worm",
        "baby purple worm",
        "baby long worm",
        "python",
        "raven",
        "hell hound",
        "hell hound pup",
        "fire ant",
        "giant eel",
        "electric eel",
        "jaguar",
        "lynx",
        "panther",
        "mountain centaur",
        "plains centaur",
        "forest centaur",
        "mumak",
        "wumpus",
        "titanothere",
        "baluchitherium",
        "mastodon",
        "fire giant",
        "frost giant",
        "hill giant",
        "stone giant",
        "giant",
        "rock troll",
        "troll",
        "ice troll",
        "Olog-hai",
        "water troll",
        "crocodile",
        "baby crocodile",
        "red dragon",
        "black dragon",
        "orange dragon",
        "blue dragon",
        "white dragon",
        "gray dragon",
        "silver dragon",
        "lizard",
        "lichen",
        "iron piercer",
        "rock piercer",
        "glass piercer",
        "floating eye",
        "rothe",
        "leocrotta",
    )
)
MEAL_NAMES = {
    nh.permonst(i).mname.lower(): i
    for i in range(nh.NUMMONS)
    if nh.permonst(i).mname in MEALS
}
MEAL_IDS = {idx: name for name, idx in MEAL_NAMES.items()}


RATION_NAMES = {
    nh.GLYPH_OBJ_OFF + i: name
    for i in range(nh.NUM_OBJECTS)
    if (name := (nh.objdescr.from_idx(i).oc_name or "").lower())
    in {
        "food ration",
        "cram ration",
        "c-ration",
        "k-ration",
        "lembas wafer",
        "pancake",
        "fortune cookie",
        "melon",
        "apple",
        "carrot",
        "banana",
        "orange",
        "pear",
        "cream pie",
        "clove of garlic",
        "lump of royal jelly",
    }
}
JUIBLEX = next(i for i in range(nh.NUMMONS) if nh.permonst(i).mname == "Juiblex")
ORCUS = next(i for i in range(nh.NUMMONS) if nh.permonst(i).mname == "Orcus")
GREEN_SLIME = next(
    i for i in range(nh.NUMMONS) if nh.permonst(i).mname == "green slime"
)


class GehennomJourney:
    def __init__(self):
        self.dialogue = TowerRoute()
        self.tower = None
        self.last_escape = -100
        self.weakened = None
        self.attempt = -1
        self.mapper = None
        self.search_count = {}
        self.magic_mapped = set()
        self.orcus_level = None
        self.upward_probe = None
        self.incorrect = set()
        self.falls = {}
        self.swept = set()
        self.pass_cutoff = {}
        self.cursor_depth = None
        self.floor_horns = {}
        self.asked_lizard = -1
        self.normal_descent = None
        self.last_branch = None
        self.tower_door = None
        self.wizard_dig = None
        self.wizard_hardfloor = set()
        self.backtrack = None
        self.recent_step = None
        self.food = {}
        self.provisions = {}
        self.scry = {}
        self.horn_attempt = None
        self.empty_horns = {}
        self.next_meal = -1
        self.fire_target = False
        self.fire_traps = {}
        self.repelled_slime = {}
        self.sleep_targets = {}
        self.sleep_until = {}
        self.eating = None
        self.food_attempt = {}
        self.last_rivals = {}
        self.rival_turn = {}
        self.last_forage = None
        self.terrain_view = KnownTerrain()
        self.orb_prompt = None
        self.sick_escape = False
        self.next_orb = -1
        self.prayed = -1
        self.last_tower_prayer = -1000
        self.tower_jump = None

    def _forage(self, obs, level, pos, bag):
        glyphs = obs["glyphs"]
        bl = obs["blstats"]
        now = int(bl[nh.NLE_BL_TIME])
        msg = text(obs["message"]).lower()
        for p in np.argwhere(np.isin(glyphs, list(RATION_NAMES))):
            tile = tuple(map(int, p))
            self.provisions[level, tile] = RATION_NAMES[int(glyphs[tile])]
        if self.last_forage is not None and self.mapper is not None:
            previous_level, start, dest, target, when = self.last_forage
            self.last_forage = None
            if level == previous_level and pos == start and now == when:
                self.mapper.tmp_block.setdefault(level, {})[dest] = now + 14
                self.food_attempt[level, target] = now + 3
        if self.eating:
            target, name = self.eating
            if (
                "eat" in msg
                and "[ynq]" in msg
                and (" here" in msg or " at your feet" in msg)
            ):
                wanted = name + " corpse" if name in MEAL_NAMES else name
                if wanted in msg and not re.search(r"\b[2-9]\d* ", msg):
                    self.eating = None
                    return ord("y")
                return ord("n")
            if "what do you want to eat" in msg:
                self.eating = None
                self.food.pop(target, None)
                self.provisions.pop(target, None)
                return 27
            if obs["misc"][2]:
                return ord(" ")
            self.eating = None
        for name in re.findall(r"\byou kill (?:the |an? )?([^!.,]+)[!.,]", msg):
            if name not in MEAL_NAMES:
                continue
            i = MEAL_NAMES[name]
            candidates = [
                tuple(map(int, point))
                for point in np.argwhere(glyphs == nh.GLYPH_BODY_OFF + i)
                if max(abs(int(point[0]) - pos[0]), abs(int(point[1]) - pos[1])) <= 2
            ]
            if not candidates:
                candidates = [
                    point
                    for point, monster in self.last_rivals.get(level, {}).items()
                    if monster == i
                    and max(abs(point[0] - pos[0]), abs(point[1] - pos[1])) <= 1
                ]
            if len(candidates) == 1:
                self.food[level, candidates[0]] = (name, now)
        around = {}
        for dy, dx in DIRECTIONS:
            p = pos[0] + dy, pos[1] + dx
            if 0 <= p[0] < glyphs.shape[0] and 0 < p[1] < glyphs.shape[1]:
                mon = int(glyphs[p])
                if 0 <= mon < nh.NUMMONS:
                    around[p] = mon
        # A conflicted monster can kill a meal without the hero getting the kill message.
        # Require a visible, matching corpse exactly where that creature stood last turn.
        if now - self.rival_turn.get(level, -10) <= 2:
            for tile, mon in self.last_rivals.get(level, {}).items():
                if (
                    mon in MEAL_IDS
                    and glyphs[tile] == nh.GLYPH_BODY_OFF + mon
                    and mon not in around.values()
                ):
                    self.food[level, tile] = MEAL_IDS[mon], now
        self.last_rivals[level] = around
        self.rival_turn[level] = now
        if self.horn_attempt is not None and not any(obs["misc"]):
            letter, desc = self.horn_attempt
            if "nothing happens" in msg:
                self.empty_horns[letter] = desc
            self.horn_attempt = None
        hunger = int(bl[nh.NLE_BL_HUNGER])
        if (
            not any(obs["misc"])
            and hunger >= 2
            and now >= self.next_meal
            and (not around or hunger >= 3 and int(bl[nh.NLE_BL_HP]) > 45)
        ):
            easy = next(
                (
                    l
                    for l, s in bag
                    if "unpaid" not in s
                    and any(
                        food in s
                        for food in (
                            "food ration",
                            "cram ration",
                            "lembas wafer",
                            "k-ration",
                            "c-ration",
                            "pancake",
                            "melon",
                            "lump of royal jelly",
                            "apple",
                            "orange",
                            "carrot",
                            "banana",
                            "pear",
                            "cream pie",
                            "fortune cookie",
                            "lichen corpse",
                        )
                    )
                ),
                None,
            )
            horn = next(
                (
                    l
                    for l, s in bag
                    if "horn of plenty" in s
                    and "unpaid" not in s
                    and not re.search(r"\(\d+:0\)", s)
                    and self.empty_horns.get(l) != s
                ),
                None,
            )
            if easy is not None:
                self.next_meal = now + 3
                return self.dialogue.queue(
                    nh.Command.EAT, (("what do you want",), easy)
                )
            if horn is not None:
                self.horn_attempt = horn, dict(bag)[horn]
                self.next_meal = now + 1
                return self.dialogue.queue(
                    nh.Command.APPLY, (("what do you want",), horn)
                )
            if hunger >= 3:
                empty = next(
                    (
                        l
                        for l, s in bag
                        if "horn of plenty" in s
                        and "unpaid" not in s
                        and (re.search(r"\(\d+:0\)", s) or self.empty_horns.get(l) == s)
                    ),
                    None,
                )
                recharge = next(
                    (
                        l
                        for l, s in bag
                        if "of charging" in s
                        and "cursed" not in s.split()
                        and "unpaid" not in s
                        and "scroll" in s
                    ),
                    None,
                )
                if (
                    empty
                    and recharge
                    and not int(bl[nh.NLE_BL_CONDITION])
                    & (nh.BL_MASK_BLIND | nh.BL_MASK_CONF)
                ):
                    self.empty_horns.pop(empty, None)
                    self.next_meal = now
                    return self.dialogue.queue(
                        nh.Command.READ,
                        (("what do you want",), recharge),
                        (("what do you want to charge",), empty),
                    )
                emergency = next(
                    (
                        l
                        for l, s in bag
                        if "unpaid" not in s
                        and ("tripe ration" in s or s.endswith((" egg", " eggs")))
                    ),
                    None,
                )
                if emergency is not None:
                    self.next_meal = now + 5
                    return self.dialogue.queue(
                        nh.Command.EAT, (("what do you want",), emergency)
                    )
        if any(obs["misc"]) or around or hunger < 1:
            return None
        if any(s in msg for s in ("you finish eating", "meal is finished")):
            self.food.pop((level, pos), None)
            self.provisions.pop((level, pos), None)
        choices = []
        for (loc, p), (name, seen) in self.food.items():
            if loc != level or (name not in ("lizard", "lichen") and now - seen >= 26):
                continue
            distance = max(abs(p[0] - pos[0]), abs(p[1] - pos[1]))
            if (
                distance <= 6
                and self.food_attempt.get((level, p), -1) < now
                and (p == pos or glyphs[p] == nh.GLYPH_BODY_OFF + MEAL_NAMES[name])
            ):
                choices.append((distance, p, name))
        hungry = int(bl[nh.NLE_BL_HUNGER]) >= 2
        for (loc, point), name in self.provisions.items():
            if loc != level or self.food_attempt.get((level, point), -1) >= now:
                continue
            distance = max(abs(point[0] - pos[0]), abs(point[1] - pos[1]))
            if distance <= 6 or hungry:
                choices.append((distance, point, name))
        if not choices:
            if (
                not hungry
                or self.scry.get(level, -100) >= now
                or int(bl[nh.NLE_BL_CONDITION]) != 0
                or any(name in raw for _, raw in bag for name in RATION_NAMES.values())
            ):
                return None
            detector = self.dialogue._item(
                bag, ["of food detection", "of object detection"]
            )
            if detector is not None:
                self.scry[level] = now + 60
                return self.dialogue.queue(
                    nh.Command.QUAFF, (("what do you want",), detector)
                )
            return None
        _, point, name = min(choices)
        if point == pos:
            self.eating = (level, point), name
            self.food_attempt[level, point] = now + 5
            return int(nh.Command.EAT)
        if self.mapper is None:
            self.mapper = AscentRoute()
        terrain = self.dialogue._update(obs, level, pos)
        self.mapper.visits.setdefault(level, np.zeros(glyphs.shape, dtype=np.uint16))
        walking, diag, dis = self.mapper._field(obs, level, pos, terrain, bag)
        action = None
        if 0 < dis[point] and (dis[point] <= 8 or hungry):
            action = self.mapper._step(
                obs, level, pos, terrain, bag, point, walking, diag, dis
            )
        elif hungry and (level, point) in self.provisions:
            action = self.mapper._through_walls(
                obs, level, pos, [point], terrain, bag, walking
            )
        if self.mapper.motion.held_keys:
            self.dialogue.held_keys = self.mapper.motion.held_keys
        if action is not None:
            for (dy, dx), direction in DIRECTIONS.items():
                if action == ord(direction):
                    self.last_forage = (
                        level,
                        pos,
                        (pos[0] + dy, pos[1] + dx),
                        point,
                        now,
                    )
                    break
        return action

    def _leave_for_prayer(self, obs, level, bag):
        b = obs["blstats"]
        now = int(b[nh.NLE_BL_TIME])
        if level[0] == 6:
            if now - self.last_tower_prayer < 600:
                return None
            self.last_tower_prayer = now
            return self.dialogue.queue(
                nh.Command.PRAY, (("sure you want to pray",), ord("y"))
            )
        orb = self.dialogue._item(bag, ["orb of fate"])
        if orb is None or now < self.next_orb:
            return None
        # The main dungeon admits divine healing. Without visibly worn control the only destination request is random.
        controlled = any(
            "ring of teleport control" in s and ("on right" in s or "on left" in s)
            for _, s in bag
        )
        castle = max(1, int(b[nh.NLE_BL_DEPTH]) - level[1])
        self.orb_prompt = [ord(ch) for ch in (str(castle) if controlled else "*")] + [
            13
        ]
        self.sick_escape = True
        if self.tower is not None and level in self.tower.tower_levels:
            self.tower_jump = level, self.tower.tower_levels[level]
        self.next_orb = now + 100
        return self.dialogue.queue(
            nh.Command.INVOKE, (("what do you want to invoke",), orb)
        )

    def skip_legacy_descent(self, obs, key):
        level, pos = position(obs)
        bag = inventory(obs)
        held = {kind(raw) for _, raw in bag}
        if (
            key in (ord("<"), ord(">"))
            and self.tower is not None
            and level in self.tower.tower_levels
            and "book" not in held
            and "amulet" not in held
        ):
            return True
        if key == ord("<") and "holder" in held and "amulet" not in held:
            if level[0] == 6:
                from .artifact_loot import candle_count

                return candle_count(bag) >= 7
            if (level, pos) == self.tower_door:
                return True
        if key != ord(">") or level[0] != 1 or level[1] < 9:
            return False
        return (
            any("orb of fate" in raw for _, raw in bag)
            and "bell" in held
            and "amulet" not in held
            and ("holder" not in held or ("book" not in held and level[1] >= 15))
        )

    def key(self, obs):
        level, pos = position(obs)
        msg = text(obs["message"]).lower()
        self.dialogue.observe_probe(level, msg)
        b = obs["blstats"]
        now = int(b[nh.NLE_BL_TIME])
        if self.tower_jump and level != self.tower_jump[0]:
            origin, stage = self.tower_jump
            self.tower_jump = None
            dest_stage = stage + level[1] - origin[1]
            if self.tower is not None and level[0] == 1 and 1 <= dest_stage <= 3:
                self.tower.tower_levels[level] = dest_stage
                self.tower.teleported_inside.add(level)
                self.tower.layouts.pop(level, None)
        if self.last_branch == 6 and level[0] == 1:
            self.tower_door = level, pos
        self.last_branch = level[0]
        if (
            self.wizard_dig
            and self.wizard_dig[0] == level
            and any(word in msg for word in ("floor", "ground", "surface"))
            and any(
                part in msg
                for part in (
                    "too hard to dig",
                    "too hard to tunnel",
                    "here is too hard",
                )
            )
        ):
            self.wizard_hardfloor.add(level)
        if self.orb_prompt is not None:
            if self.dialogue.held_keys:
                answer = self.dialogue._next_prompt(obs)
                if answer is not None:
                    return answer
            if "to what level" in msg or self.orb_prompt and self.orb_prompt[0] == 13:
                if self.orb_prompt:
                    return self.orb_prompt.pop(0)
            if obs["misc"][2]:
                return ord(" ")
            self.orb_prompt = None
        if level[0] not in (1, 6):
            if self.sick_escape:
                if self.dialogue.held_keys:
                    answer = self.dialogue._next_prompt(obs)
                    if answer is not None:
                        return answer
                if (
                    now >= self.prayed
                    and not any(obs["misc"])
                    and (
                        int(b[nh.NLE_BL_CONDITION])
                        & (
                            nh.BL_MASK_TERMILL
                            | nh.BL_MASK_FOODPOIS
                            | nh.BL_MASK_SLIME
                            | nh.BL_MASK_STONE
                        )
                        or int(b[nh.NLE_BL_HUNGER]) >= 3
                        or critically_low_hp(
                            int(b[nh.NLE_BL_HP]),
                            int(b[nh.NLE_BL_HPMAX]),
                            int(b[nh.NLE_BL_XP]),
                        )
                    )
                ):
                    self.prayed = now + 200
                    return self.dialogue.queue(
                        nh.Command.PRAY, (("sure you want to pray",), ord("y"))
                    )
                if not any(obs["misc"]):
                    self.sick_escape = False
            return None
        if self.terrain_view.stage is not None:
            return self.terrain_view.key(obs, self.dialogue.mem[level])
        if level[1] >= 9 and msg.startswith("showing known terrain"):
            return 27
        if self.dialogue.held_keys:
            answer = self.dialogue._next_prompt(obs)
            if answer is not None:
                return answer
        if self.tower is not None and (
            self.tower.held_keys
            or self.tower.boots_name
            or self.tower.boots_pickup
            or self.tower.pack.phase
            or self.tower.ritual_keys.pending is not None
        ):
            return None
        if msg.startswith("unknown direction:"):
            return 27
        bag = inventory(obs)
        if not any("orb of fate" in v for _, v in bag) or not any(
            kind(v) == "bell" for _, v in bag
        ):
            return None
        held = {kind(v) for _, v in bag}
        complete = {"book", "holder"} <= held
        if (
            "amulet" in held
            or complete
            and not int(b[nh.NLE_BL_CONDITION])
            & (
                nh.BL_MASK_SLIME
                | nh.BL_MASK_STONE
                | nh.BL_MASK_TERMILL
                | nh.BL_MASK_FOODPOIS
            )
            and (
                self.tower is None
                or "strange vibration" in msg
                or "vibrating square here" in msg
                or self.tower is not None
                and (
                    self.tower.sanctum is not None
                    or self.tower.ritual_keys.ritual.squares.get(level) == pos
                    or self.tower.invocation_search is not None
                    and (
                        self.tower.invocation_search.scrying
                        or self.tower.invocation_search.orb_input
                    )
                )
            )
        ):
            return None
        stage = None if self.tower is None else self.tower.tower_levels.get(level)
        if (
            not complete
            and stage in (2, 3)
            and not any(obs["misc"])
            and now >= self.next_orb
            and not int(b[nh.NLE_BL_CONDITION]) & (nh.BL_MASK_STUN | nh.BL_MASK_CONF)
        ):
            control = self.dialogue._item(bag, ["ring of teleport control"])
            orb = self.dialogue._item(bag, ["orb of fate"])
            if control and orb:
                rings = [
                    item for _, item in bag if "on left" in item or "on right" in item
                ]
                if dict(bag)[control] in rings:
                    self.orb_prompt = [
                        *map(ord, str(int(b[nh.NLE_BL_DEPTH]) - stage + 1)),
                        13,
                    ]
                    self.tower_jump = level, stage
                    self.next_orb = now + 100
                    return self.dialogue.queue(
                        nh.Command.INVOKE, (("what do you want to invoke",), orb)
                    )
                if len(rings) < 2:
                    hand = "r" if any("on left" in s for s in rings) else "l"
                    return self.dialogue.queue(
                        nh.Command.PUTON,
                        (("what do you want",), control),
                        (("ring-finger", "which hand"), ord(hand)),
                    )
        if (
            self.orcus_level is None
            and not int(b[nh.NLE_BL_CONDITION]) & nh.BL_MASK_HALLU
            and np.any(obs["glyphs"] == ORCUS)
        ):
            self.orcus_level = level
        if self.fire_target:
            if "center the explosion" in msg or "desired position" in msg:
                self.fire_target = False
                return ord(".")
            if not any(obs["misc"]):
                self.fire_target = False
        condition = int(b[nh.NLE_BL_CONDITION])
        if "you begin praying" in msg:
            self.last_tower_prayer = now
        if (
            level[0] == 6
            and not any(obs["misc"])
            and now - self.last_tower_prayer >= 600
            and critically_low_hp(
                int(b[nh.NLE_BL_HP]), int(b[nh.NLE_BL_HPMAX]), int(b[nh.NLE_BL_XP])
            )
        ):
            # Vlad's Tower is a separate, non-hellish branch where a lawful prayer can restore critical hit points.
            self.last_tower_prayer = now
            return self.dialogue.queue(
                nh.Command.PRAY, (("sure you want to pray",), ord("y"))
            )
        lizard = self.dialogue._item(bag, ["lizard corpse", "lizard corpses"])
        if not any(obs["misc"]) and condition & nh.BL_MASK_STONE and lizard:
            return self.dialogue.queue(nh.Command.EAT, (("what do you want",), lizard))
        if not any(obs["misc"]) and condition & nh.BL_MASK_STONE:
            acid = self.dialogue._item(bag, ["potion of acid", "potions of acid"])
            if acid:
                return self.dialogue.queue(
                    nh.Command.QUAFF, (("what do you want",), acid)
                )
            if level[0] == 1:
                rescue = self._leave_for_prayer(obs, level, bag)
                if rescue is not None:
                    return rescue
        if (
            level[0] == 1
            and "holder" in held
            and level[1] >= 9
            and not any(obs["misc"])
            and int(b[nh.NLE_BL_HP]) * 5 < int(b[nh.NLE_BL_HPMAX])
        ):
            remedy = self.dialogue._item(bag, ["of full healing", "of extra healing"])
            if remedy:
                return self.dialogue.queue(
                    nh.Command.QUAFF, (("what do you want",), remedy)
                )
            y, x = pos
            nearby = obs["glyphs"][max(0, y - 2) : y + 3, max(0, x - 2) : x + 3].copy()
            nearby[y - max(0, y - 2), x - max(0, x - 2)] = O
            if np.any((nearby >= 0) & (nearby < nh.NUMMONS)):
                rescue = self._leave_for_prayer(obs, level, bag)
                if rescue is not None:
                    return rescue
        if (
            not lizard
            and self.asked_lizard < now
            and not any(obs["misc"])
            and re.search(r"you (?:see|feel) here (?:an? |one )lizard corpse[.!]", msg)
        ):
            self.asked_lizard = now + 5
            return int(nh.Command.PICKUP)
        if (
            level[0] == 6
            and not any(obs["misc"])
            and condition
            & (nh.BL_MASK_HALLU | nh.BL_MASK_CONF | nh.BL_MASK_STUN | nh.BL_MASK_BLIND)
        ):
            horn = self.dialogue._item(bag, ["unicorn horn"])
            if horn and self.floor_horns.get(level, -1) < now:
                self.floor_horns[level] = now
                return self.dialogue.queue(
                    nh.Command.APPLY, (("what do you want",), horn)
                )
        fire = self.fire_traps.setdefault(level, set())
        if not condition & nh.BL_MASK_HALLU:
            fire.update(
                tuple(map(int, p)) for p in np.argwhere(obs["glyphs"] == O + 51)
            )
            if (
                "tower of flame erupts from the floor" in msg
                or "there is a fire trap here" in msg
            ):
                fire.add(pos)
        if not any(obs["misc"]) and condition & nh.BL_MASK_SLIME:
            wand = self.dialogue._item(bag, ["wand of fire"])
            horn = self.dialogue._item(bag, ["fire horn"])
            if wand or horn:
                return self.dialogue.queue(
                    nh.Command.ZAP if wand else nh.Command.APPLY,
                    (("what do you want",), wand or horn),
                    (("direction",), ord(".")),
                )
            if not condition & (nh.BL_MASK_CONF | nh.BL_MASK_BLIND):
                scroll = next(
                    (
                        l
                        for l, s in bag
                        if "of fire" in s and "scroll" in s and "unpaid" not in s
                    ),
                    None,
                )
                if scroll:
                    self.fire_target = "blessed" in dict(bag)[scroll]
                    return self.dialogue.queue(
                        nh.Command.READ, (("what do you want",), scroll)
                    )
            if fire and not condition & nh.BL_MASK_LEV:
                if pos in fire:
                    return int(nh.Command.SIT)
                if self.mapper is None:
                    self.mapper = AscentRoute()
                terrain = self.dialogue._update(obs, level, pos)
                for point in fire:
                    terrain[point] = O + 51
                self.mapper.visits.setdefault(
                    level, np.zeros(terrain.shape, dtype=np.uint16)
                )
                walking, diagonal, dis = self.mapper._field(
                    obs, level, pos, terrain, bag
                )
                close = [p for p in fire if 0 < dis[p] <= 10]
                if close:
                    target = min(close, key=lambda p: int(dis[p]))
                    action = self.mapper._step(
                        obs, level, pos, terrain, bag, target, walking, diagonal, dis
                    )
                    if self.mapper.motion.held_keys:
                        self.dialogue.held_keys = self.mapper.motion.held_keys
                    if action is not None:
                        return action
            retreat = self._leave_for_prayer(obs, level, bag)
            if retreat is not None:
                return retreat
        urgent = bool(
            condition
            & (
                nh.BL_MASK_SLIME
                | nh.BL_MASK_TERMILL
                | nh.BL_MASK_FOODPOIS
                | nh.BL_MASK_STONE
                | nh.BL_MASK_STRNGL
            )
        )
        if (
            not urgent
            and not any(obs["misc"])
            and "holder" in held
            and any(
                ("pick-axe" in s or "mattock" in s) and "weapon in hand" in s
                for _, s in bag
            )
        ):
            glyphs = obs["glyphs"]
            if any(
                0 <= pos[0] + dy < glyphs.shape[0]
                and 0 < pos[1] + dx < glyphs.shape[1]
                and 0 <= int(glyphs[pos[0] + dy, pos[1] + dx]) < nh.NUMMONS
                for dy, dx in DIRECTIONS
            ):
                sword = self.dialogue._item(bag, ["excalibur", "grayswandir"])
                if sword:
                    return self.dialogue.queue(
                        nh.Command.WIELD, (("what do you want",), sword)
                    )
        if not urgent and 4 <= level[1] <= 7 and not any(obs["misc"]):
            b = obs["blstats"]
            now = int(b[nh.NLE_BL_TIME])
            glyphs = obs["glyphs"]
            wet = int((glyphs == O + 32).sum())
            if now > self.last_escape + 2 and (
                wet >= 4 or "mosquitoes" in msg or "marsh gas" in msg or "muddy" in msg
            ):
                digging = self.dialogue._item(bag, ["wand of digging"])
                if digging:
                    self.last_escape = now
                    return self.dialogue.queue(
                        nh.Command.ZAP,
                        (("what do you want",), digging),
                        (("direction",), ord(">")),
                    )
        if (
            not urgent
            and not any(obs["misc"])
            and not int(b[nh.NLE_BL_CONDITION])
            & (nh.BL_MASK_HALLU | nh.BL_MASK_STUN | nh.BL_MASK_CONF)
        ):
            threat = {
                p: int(obs["glyphs"][p])
                for dy, dx in DIRECTIONS
                if 0 <= (p := (pos[0] + dy, pos[1] + dx))[0] < obs["glyphs"].shape[0]
                and 0 < p[1] < obs["glyphs"].shape[1]
            }
            for p, mon in threat.items():
                if mon == GREEN_SLIME and self.repelled_slime.get((level, p), -1) < now:
                    repel = self.dialogue._item(
                        bag,
                        [
                            "wand of cancellation",
                            "wand of teleportation",
                            "wand of death",
                            "wand of sleep",
                        ],
                    )
                    if repel:
                        self.repelled_slime[level, p] = now + 8
                        delta = p[0] - pos[0], p[1] - pos[1]
                        return self.dialogue.queue(
                            nh.Command.ZAP,
                            (("what do you want",), repel),
                            (("direction",), ord(DIRECTIONS[delta])),
                        )
                if not 0 <= mon < nh.NUMMONS or nh.permonst(mon).mname not in (
                    "air elemental",
                    "mastodon",
                    "mumak",
                    "minotaur",
                    "purple worm",
                    "baluchitherium",
                    "carnivorous ape",
                ):
                    continue
                if (
                    self.sleep_targets.get((level, p), -1) >= now
                    or self.sleep_until.get(level, -1) >= now
                ):
                    continue
                sleep = self.dialogue._item(bag, ["wand of sleep"])
                if sleep:
                    self.sleep_targets[level, p] = now + 45
                    self.sleep_until[level] = now + 8
                    delta = p[0] - pos[0], p[1] - pos[1]
                    return self.dialogue.queue(
                        nh.Command.ZAP,
                        (("what do you want",), sleep),
                        (("direction",), ord(DIRECTIONS[delta])),
                    )
        swallowed = (obs["glyphs"] >= nh.GLYPH_SWALLOW_OFF) & (
            obs["glyphs"] < nh.GLYPH_WARNING_OFF
        )
        if not swallowed.any() and not urgent:
            meal = self._forage(obs, level, pos, bag)
            if meal is not None:
                return meal
        if any(obs["misc"]):
            return None
        b = obs["blstats"]
        now = int(b[nh.NLE_BL_TIME])
        swallowed = (obs["glyphs"] >= nh.GLYPH_SWALLOW_OFF) & (
            obs["glyphs"] < nh.GLYPH_WARNING_OFF
        )
        visible = np.argwhere(swallowed)
        if len(visible):
            swallow_glyph = int(obs["glyphs"][tuple(visible[0])])
            creature = nh.permonst(
                (swallow_glyph - nh.GLYPH_SWALLOW_OFF) // 8
            ).mname.lower()
            if creature == "energy vortex":
                beam = self.dialogue._item(
                    bag, ["wand of cold", "wand of fire", "wand of death"]
                )
                if beam:
                    return self.dialogue.queue(
                        nh.Command.ZAP,
                        (("what do you want",), beam),
                        (("direction",), ord("h")),
                    )
            dig = self.dialogue._item(bag, ["wand of digging"])
            if (
                dig is not None
                and self.attempt < now
                and creature
                in ("juiblex", "purple worm", "trapper", "lurker above", "ochre jelly")
            ):
                self.attempt = now
                self.weakened = level, now
                return self.dialogue.queue(
                    nh.Command.ZAP,
                    (("what do you want",), dig),
                    (("direction",), ord("h")),
                )
            # Every directional melee attack strikes the captor while the hero is engulfed.
            return ord("h")
        if not len(visible) and now > self.last_escape + 2 and self.weakened is None:
            rivals = np.argwhere(obs["glyphs"] == JUIBLEX)
            if (
                len(rivals)
                and min(
                    max(abs(int(y) - pos[0]), abs(int(x) - pos[1])) for y, x in rivals
                )
                <= 4
            ):
                digging = self.dialogue._item(bag, ["wand of digging"])
                if digging is not None:
                    self.last_escape = now
                    return self.dialogue.queue(
                        nh.Command.ZAP,
                        (("what do you want",), digging),
                        (("direction",), ord(">")),
                    )
        if int(b[nh.NLE_BL_CONDITION]) & (nh.BL_MASK_TERMILL | nh.BL_MASK_FOODPOIS):
            cure = self.dialogue._item(
                bag,
                [
                    "potion of holy water",
                    "potions of holy water",
                    "of full healing",
                    "of extra healing",
                ],
            )
            if cure is not None:
                return self.dialogue.queue(
                    nh.Command.QUAFF, (("what do you want",), cure)
                )
            horn = self.dialogue._item(bag, ["unicorn horn"])
            if horn is not None:
                return self.dialogue.queue(
                    nh.Command.APPLY, (("what do you want",), horn)
                )
            leaf = self.dialogue._item(bag, ["eucalyptus leaf", "eucalyptus leaves"])
            if leaf is not None:
                return self.dialogue.queue(
                    nh.Command.EAT, (("what do you want",), leaf)
                )
            retreat = self._leave_for_prayer(obs, level, bag)
            if retreat is not None:
                return retreat
        if int(b[nh.NLE_BL_HUNGER]) >= 4 and not len(visible) and not urgent:
            retreat = self._leave_for_prayer(obs, level, bag)
            if retreat is not None:
                return retreat
        if (
            self.weakened is not None
            and level == self.weakened[0]
            and now < self.weakened[1] + 8
        ):
            for delta, key in DIRECTIONS.items():
                p = pos[0] + delta[0], pos[1] + delta[1]
                if not (
                    0 <= p[0] < obs["glyphs"].shape[0]
                    and 0 < p[1] < obs["glyphs"].shape[1]
                ):
                    continue
                mon = int(obs["glyphs"][p])
                if 0 <= mon < nh.NUMMONS and nh.permonst(mon).mname == "Juiblex":
                    return ord(key)
        if complete:
            return None
        if self.upward_probe is not None and level != self.upward_probe[0]:
            source, tile = self.upward_probe
            self.upward_probe = None
            if level == (1, source[1] - 1):
                self.incorrect.add((source, tile))
                self.backtrack = level, pos
        if self.backtrack is not None:
            if self.backtrack == (level, pos):
                return ord(">")
            self.backtrack = None
        if self.tower is not None and (
            level in self.tower.tower_levels
            or (self.tower.pending is not None and self.tower.pending[0] != level)
        ):
            return None
        if (
            level[0] == 1
            and any(kind(raw) == "holder" for _, raw in bag)
            and 9 <= level[1] < 15
            and not urgent
            and not len(visible)
        ):
            terrain = self.dialogue._update(obs, level, pos)
            g = obs["glyphs"]
            neighbours = [
                (dy, dx, k)
                for (dy, dx), k in DIRECTIONS.items()
                if 0 <= pos[0] + dy < g.shape[0] and 0 < pos[1] + dx < g.shape[1]
            ]
            if (level, pos) == self.tower_door:
                for dy, dx, key in neighbours:
                    n = pos[0] + dy, pos[1] + dx
                    if (
                        int(terrain[n]) - O in (19, 20, 21, 22)
                        and int(g[n]) >= nh.NUMMONS
                    ):
                        return ord(key)
            if terrain[pos] == O + 24:
                return ord(">")
            if level in self.wizard_hardfloor:
                read_map = self.terrain_view.start(level, now)
                if read_map is not None:
                    return read_map
                mapping = self.dialogue._item(
                    bag, ["scroll of magic mapping", "scrolls of magic mapping"]
                )
                if (
                    mapping
                    and level not in self.magic_mapped
                    and not np.any(terrain == O + 24)
                ):
                    self.magic_mapped.add(level)
                    return self.dialogue.queue(
                        nh.Command.READ, (("what do you want",), mapping)
                    )
                return self.dialogue._survey_tower(
                    obs, level, pos, terrain, bag, descend_only=True
                )
            if (
                level not in self.wizard_hardfloor
                and (
                    self.wizard_dig is None
                    or self.wizard_dig[0] != level
                    or now > self.wizard_dig[1] + 2
                )
                and not any(
                    0 <= int(g[pos[0] + dy, pos[1] + dx]) < nh.NUMMONS
                    for dy, dx, k in neighbours
                )
                and not int(b[nh.NLE_BL_CONDITION])
                & (nh.BL_MASK_LEV | nh.BL_MASK_CONF | nh.BL_MASK_STUN)
            ):
                tool = self.dialogue._item(
                    bag, ["pick-axe", "dwarvish mattock"]
                ) or self.dialogue._item(bag, ["wand of digging"])
                if tool:
                    self.wizard_dig = level, now
                    return self.dialogue.queue(
                        (
                            nh.Command.ZAP
                            if "wand" in dict(bag)[tool]
                            else nh.Command.APPLY
                        ),
                        (("what do you want",), tool),
                        (("direction", "dig"), ord(">")),
                    )
        if (
            level[0] == 1
            and level[1] >= 9
            and not any(kind(raw) == "holder" for _, raw in bag)
        ):
            return self._find_vlad_stairs(obs, level, pos, bag)
        return None

    def _find_vlad_stairs(self, obs, level, pos, bag):
        b = obs["blstats"]
        now = int(b[nh.NLE_BL_TIME])
        if self.normal_descent is not None and level != self.normal_descent:
            if level == (1, self.normal_descent[1] + 1):
                self.incorrect.add((level, pos))
                self.dialogue._update(obs, level, pos)[pos] = O + 23
            self.normal_descent = None
        status = int(b[nh.NLE_BL_CONDITION])
        confused = (
            nh.BL_MASK_CONF | nh.BL_MASK_STUN | nh.BL_MASK_HALLU | nh.BL_MASK_BLIND
        )
        if status & confused:
            horn = self.dialogue._item(bag, ["unicorn horn"])
            if horn and self.floor_horns.get(level, -1) < now:
                self.floor_horns[level] = now
                return self.dialogue.queue(
                    nh.Command.APPLY, (("what do you want",), horn)
                )
            return None
        if (
            int(b[nh.NLE_BL_HP]) * 2 < int(b[nh.NLE_BL_HPMAX])
            or int(b[nh.NLE_BL_HUNGER]) >= 3
            or status
            & (
                nh.BL_MASK_STONE
                | nh.BL_MASK_SLIME
                | nh.BL_MASK_TERMILL
                | nh.BL_MASK_FOODPOIS
                | nh.BL_MASK_STRNGL
            )
        ):
            return None
        if self.mapper is None:
            self.mapper = AscentRoute()
        route = self.mapper
        route.avoid_falls = True
        terrain = self.dialogue._update(obs, level, pos)
        glyphs = obs["glyphs"]
        traps = self.falls.setdefault(level, {})
        for tile in np.argwhere(np.isin(glyphs, [O + 54, O + 55, O + 57])):
            p = tuple(map(int, tile))
            traps[p] = int(glyphs[p])
        for p, symbol in traps.items():
            terrain[p] = symbol
        visits = route.visits.setdefault(level, np.zeros(glyphs.shape, dtype=np.uint16))
        visits[pos] = min(60000, int(visits[pos]) + 1)
        if self.recent_step:
            src, start, dest = self.recent_step
            if src == level and start == pos and visits[pos] % 3 == 0:
                route.tmp_block.setdefault(level, {})[dest] = now + 8
            self.recent_step = None
        for dy, dx in DIRECTIONS:
            y, x = pos[0] + dy, pos[1] + dx
            if (
                0 <= y < glyphs.shape[0]
                and 0 < x < glyphs.shape[1]
                and 0 <= int(glyphs[y, x]) < nh.NUMMONS
            ):
                if any("pick-axe" in s and "weapon in hand" in s for _, s in bag):
                    blade = self.dialogue._item(bag, ["excalibur", "grayswandir"])
                    if blade:
                        return self.dialogue.queue(
                            nh.Command.WIELD, (("what do you want",), blade)
                        )
                return None
        up = [tuple(map(int, p)) for p in np.argwhere(terrain == O + 23)]
        down = [tuple(map(int, p)) for p in np.argwhere(terrain == O + 24)]
        untried = [p for p in up if (level, p) not in self.incorrect]
        depth = level[1]
        if depth > 13:
            self.cursor_depth = 13
        if depth == self.cursor_depth:
            self.cursor_depth = None
            self.pass_cutoff[level] = self.search_count.get(level, 0) + 220
        seek_back = self.cursor_depth is not None and self.cursor_depth < depth
        count = self.search_count.get(level, 0)
        tested_up = any((level, p) in self.incorrect for p in up)
        cutoff = self.pass_cutoff.get(level, 240)
        walking, diagonal, dis = route._field(obs, level, pos, terrain, bag)
        fresh = (dis > 0) & (visits == 0)
        frontiers = maximum_filter(terrain == 0, size=3) & fresh
        pool = np.argwhere(frontiers if frontiers.any() else fresh)
        if (
            not untried
            and tested_up
            and not seek_back
            and (count >= cutoff or not len(pool))
        ):
            self.swept.add(depth)
            if depth == 13:
                self.cursor_depth = min(
                    range(9, 13),
                    key=lambda d: (
                        d in self.swept,
                        self.search_count.get((1, d), 0),
                        -d,
                    ),
                )
                seek_back = True
        seek_down = depth in self.swept and not seek_back and depth < 13
        verify = not seek_back and bool(untried)
        heading = "<" if verify or seek_back else ">"
        targets = untried if verify else up if seek_back else down if seek_down else []
        if pos in targets:
            if verify:
                self.upward_probe = level, pos
            elif heading == ">":
                self.normal_descent = level
            return ord(heading)
        mapping = self.dialogue._item(
            bag, ["scroll of magic mapping", "scrolls of magic mapping"]
        )
        if mapping and level not in self.magic_mapped and not targets:
            self.magic_mapped.add(level)
            return self.dialogue.queue(
                nh.Command.READ, (("what do you want",), mapping)
            )
        read_map = self.terrain_view.start(level, now)
        if read_map is not None:
            return read_map
        reachable = [p for p in targets if dis[p] > 0]
        if reachable:
            target = min(reachable, key=lambda p: int(dis[p]))
            step = route._step(
                obs, level, pos, terrain, bag, target, walking, diagonal, dis
            )
        elif targets:
            step = route._through_walls(obs, level, pos, targets, terrain, bag, walking)
        elif len(pool):
            self.search_count[level] = count + 1
            # Orcus's real town has its entrance and its potential branch in the western maze.
            target = min(
                (tuple(map(int, p)) for p in pool),
                key=lambda p: (
                    int(dis[p])
                    + (3 * max(0, p[1] - 12) if self.orcus_level == level else 0),
                    p,
                ),
            )
            step = route._step(
                obs, level, pos, terrain, bag, target, walking, diagonal, dis
            )
        else:
            # Dark mazes can have disconnected passages separated by an unexplored rock wall.
            unknown = [
                (y, x)
                for y in range(1, 20, 2)
                for x in range(3, 78, 2)
                if terrain[y, x] == 0
                and glyphs[y, x] == O
                and (y, x) not in route.hard.get(level, ())
            ]
            if self.orcus_level == level and not seek_down:
                western = [p for p in unknown if p[1] <= 12]
                unknown = western or unknown
            step = (
                route._through_walls(obs, level, pos, unknown, terrain, bag, walking)
                if unknown
                else None
            )
            self.search_count[level] = count + 1
        if route.last_action:
            self.recent_step = route.last_action
        if route.motion.held_keys:
            self.dialogue.held_keys = route.motion.held_keys
        return step
