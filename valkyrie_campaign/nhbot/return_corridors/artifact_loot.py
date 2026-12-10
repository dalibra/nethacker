"""Pick up visible invocation equipment and purchase candles through the game's ordinary menus."""

import re

import numpy as np
from nle import nethack as nh

if __package__:
    from .endgame import inventory, kind, position, text
else:
    from endgame import inventory, kind, position, text


# The two candle types share a public appearance, as do the real and imitation Amulets.
# No shuffled object appearance is interpreted through its internal object index.
OBJECTS = {
    nh.GLYPH_OBJ_OFF + i: name
    for i, name in {
        187: "amulet",
        188: "amulet",
        199: "candles",
        200: "candles",
        237: "holder",
        382: "book",
    }.items()
}
OBJECT_CODES = tuple(OBJECTS)
GLYPH_LOOT = np.zeros(nh.MAX_GLYPH + 1, dtype=bool)
GLYPH_LOOT[list(OBJECTS)] = True
MENU_ITEM = re.compile(r"^\s*([a-zA-Z])\s+[-+]\s+(.+)")
PRICE = re.compile(r"(?:for sale,\s*)?(\d+) zorkmids?")


def candle_count(bag):
    total = 0
    for _, raw in bag:
        item = kind(raw)
        if item == "holder":
            match = re.search(r"\((\d+) candles?(?: attached|, lit)\)", raw)
            total += int(match[1]) if match else 0
        if item == "candles" and "unpaid" not in raw:
            count = re.match(r"^(\d+) ", raw)
            total += int(count[1]) if count else 1
    return total


class ArtifactLoot:
    def __init__(self):
        self.floor = {}
        self.ignore = {}
        self.last = None
        self.phase = None
        self.tile = None
        self.inspected = []
        self.remaining_keys = 0
        self.landing_letter = None
        self.witnessed_amulets = set()
        self.required_amulet_mark = False

    def _wanted(self, raw, bag, gold, level):
        raw = raw.lower()
        item = kind(raw.rstrip("."))
        if (
            item is None
            and self.tile in self.witnessed_amulets
            and re.match(
                r"^(?:an? |the )?(?:blessed |uncursed |cursed )?amulet(?:[. ]*$)", raw
            )
        ):
            # Blind touch can leave the exact appearance unknown on a witnessed high priest's death pile.
            item = "amulet"
        if item not in {"book", "holder", "amulet", "candles"}:
            return False
        if item == "candles" and candle_count(bag) >= 7:
            return False
        if item == "amulet" and self.required_amulet_mark:
            if any("named sanctum" in s and kind(s) == "amulet" for _, s in bag):
                return False
            if "named sanctum" not in raw:
                return False
        elif item != "candles" and any(kind(s) == item for _, s in bag):
            return False
        if "for sale" in raw or "zorkmid" in raw:
            prices = PRICE.findall(raw)
            if not prices or int(prices[0]) > gold:
                return False
        return (
            item == "candles"
            or level[0] in (1, 6)
            or item == "amulet"
            and self.tile in self.witnessed_amulets
        )

    def key(self, obs):
        level, pos = position(obs)
        loc = level, pos
        b = obs["blstats"]
        if (
            int(b[nh.NLE_BL_HPMAX]) <= 0
            or level[0] not in getattr(self, 'pickup_branches', (1, 2, 6))
            and loc not in self.witnessed_amulets
        ):
            self.phase = None
            return None
        turn = int(b[nh.NLE_BL_TIME])
        msg = text(obs["message"]).lower()
        bag = None

        if self.phase:
            self.remaining_keys -= 1
            if loc != self.tile or self.remaining_keys <= 0:
                self.phase = None
                return None
            original_rows = [
                bytes(row).split(b"\0", 1)[0].decode("latin1").rstrip()
                for row in obs["tty_chars"]
            ]
            for title in ("things that are here:", "pick up what?"):
                start = next(
                    (
                        (i, line.lower().index(title))
                        for i, line in enumerate(original_rows)
                        if title in line.lower()
                    ),
                    None,
                )
                if start is not None:
                    first, col = start
                    original_rows = [
                        line[col:].strip() for line in original_rows[first:]
                    ]
                    break
            rows = [row.strip().lower() for row in original_rows]
            if self.phase == "look":
                self.inspected.extend([msg, *rows])
                if obs["misc"][2]:
                    return ord(" ")
                floor_descriptions = []
                for line in self.inspected:
                    if "you feel here " in line:
                        line = line.replace("you feel here ", "you see here ")
                    if "you see here " in line:
                        floor_descriptions.append(
                            line.split("you see here ", 1)[1]
                            .split("--more--")[0]
                            .strip()
                        )
                    else:
                        floor_descriptions.append(line)
                bag = inventory(obs)
                if any(
                    self._wanted(raw, bag, int(b[nh.NLE_BL_GOLD]), level)
                    for raw in floor_descriptions
                ):
                    source = next(
                        (
                            (l, s)
                            for l, s in bag
                            if "levitation" in s
                            and ("on left" in s or "on right" in s or "being worn" in s)
                        ),
                        None,
                    )
                    if source:
                        self.landing_letter, item = source
                        self.phase = "land"
                        return int(
                            nh.Command.REMOVE if "ring" in item else nh.Command.TAKEOFF
                        )
                    self.phase = "pick"
                    return int(nh.Command.PICKUP)
                self.phase = None
                self.floor.pop(loc, None)
                return None
            if self.phase == "land":
                if obs["misc"][2]:
                    return ord(" ")
                if "what do you want to" in msg:
                    self.phase = "after landing"
                    return self.landing_letter
                self.phase = None
                return None
            if self.phase == "after landing":
                if obs["misc"][2]:
                    return ord(" ")
                if any(
                    "levitation" in s
                    and ("on left" in s or "on right" in s or "being worn" in s)
                    for _, s in inventory(obs)
                ):
                    self.phase = None
                    return None
                self.phase = "pick"
                return int(nh.Command.PICKUP)
            if self.phase == "pick":
                if "pick up what" in msg or any("pick up what" in row for row in rows):
                    bag = inventory(obs)
                    for row in original_rows:
                        m = MENU_ITEM.match(row)
                        if m and self._wanted(m[2], bag, int(b[nh.NLE_BL_GOLD]), level):
                            self.phase = "confirm pick"
                            return ord(m[1])
                    if any("(end)" in r for r in rows):
                        self.phase = None
                        return 27
                    if any(re.search(r"\(\d+ of \d+\)", r) for r in rows):
                        return ord(" ")
                if "continue?" in msg:
                    self.phase = None
                    return ord("n")
                if obs["misc"][2]:
                    return ord(" ")
                self.phase = "pay if needed"
            if self.phase == "confirm pick":
                self.phase = "pay if needed"
                return 13
            if self.phase == "pay if needed":
                if obs["misc"][2]:
                    return ord(" ")
                bag = inventory(obs)
                unpaid = [l for l, s in bag if kind(s) == "candles" and "unpaid" in s]
                if unpaid:
                    self.phase = "pay"
                    return int(nh.Command.PAY)
                self.floor.pop(loc, None)
                self.phase = None
                return None
            if self.phase == "pay":
                if obs["misc"][2]:
                    return ord(" ")
                if ("pay" in msg or "itemized billing" in msg) and "[yn" in msg:
                    return ord("y")
                unpaid = [
                    l
                    for l, s in inventory(obs)
                    if kind(s) == "candles" and "unpaid" in s
                ]
                self.phase = "drop" if unpaid else None
                self.floor.pop(loc, None)
                if unpaid:
                    return int(nh.Command.DROP)
                return None
            if self.phase == "drop":
                self.phase = None
                if "what do you want to drop" in msg:
                    return next(
                        (
                            l
                            for l, s in inventory(obs)
                            if kind(s) == "candles" and "unpaid" in s
                        ),
                        27,
                    )
                return None
        if any(obs["misc"]) or self.ignore.get(loc, -1) > turn:
            return None
        changed = (loc, turn) != self.last
        self.last = (loc, turn)
        if changed:
            glyphs = obs["glyphs"]
            for y, x in zip(*np.where(GLYPH_LOOT[glyphs])):
                y, x = int(y), int(x)
                self.floor[level, (y, x)] = OBJECTS[int(glyphs[y, x])]
        on_floor = self.floor.get(loc)
        sees = re.search(r"you (?:see|feel) here (.+)", msg)
        if sees and kind(sees[1]):
            on_floor = kind(sees[1])
        if on_floor is None:
            return None
        bag = inventory(obs)
        if (on_floor == "candles" and candle_count(bag) >= 7) or (
            on_floor != "candles" and any(kind(s) == on_floor for _, s in bag)
        ):
            return None
        self.ignore[loc] = turn + 40
        self.phase = "look"
        self.tile = loc
        self.remaining_keys = 45
        self.inspected = []
        return ord(":")
