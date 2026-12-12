"""Withdraw one identified, needed consumable from a carried sack through ordinary menus."""

import re
from nle import nethack as nh

if __package__:
    from .endgame import inventory, text
else:
    from endgame import inventory, text


class TravelPack:
    def __init__(self):
        self.phase = None
        self.bag = None
        self.word = None
        self.letter = None
        self.cooldown = {}
        self.remaining = 0
        self.result = None

    def open(self, obs, word):
        turn = int(obs["blstats"][nh.NLE_BL_TIME])
        candidates = [
            letter
            for letter, raw in inventory(obs)
            if any(name in raw for name in ("sack", "bag of holding"))
            and "empty" not in raw
            and "cursed" not in raw.split()
            and self.cooldown.get((letter, word), -1) < turn
        ]
        if not candidates:
            return None
        self.result = None
        self.bag = candidates[0]
        self.word = word
        self.phase = "apply"
        self.remaining = 24
        self.cooldown[self.bag, word] = turn + 100
        return int(nh.Command.APPLY)

    def loot_candles(self):
        self.phase = "ground"
        self.word = "candle"
        self.bag = None
        self.result = None
        self.remaining = 30
        return int(nh.Command.LOOT)

    def key(self, obs):
        if not self.phase:
            return None
        self.remaining -= 1
        if self.remaining <= 0:
            self.phase = None
            return 27
        msg = text(obs["message"]).lower()
        rows = [bytes(row).decode("latin1").rstrip() for row in obs["tty_chars"]]
        if self.phase == "after":
            if "continue?" in msg and ("removing" in msg or "lifting" in msg):
                return ord("y")
            if obs["misc"][2] and any("--more--" in s.lower() for s in rows):
                return ord(" ")
            self.phase = None
            return None
        if self.phase == "ground":
            if "loot it?" in msg:
                return ord("y")
            if "locked" in msg:
                self.result = "locked"
                self.phase = None
                return None
            if "nothing" in msg or "empty" in msg:
                self.result = "checked"
                self.phase = None
                return None
            if "in what direction" in msg:
                self.result = "checked"
                self.phase = None
                return 27
        if self.phase == "apply" and "what do you want" in msg:
            self.phase = "bag menu"
            return self.bag
        if self.phase in ("ground", "bag menu") and any(
            "do what with" in s.lower() for s in rows
        ):
            self.phase = "class"
            return ord("o")
        if self.phase == "class" and any(
            "what type of objects" in s.lower() for s in rows
        ):
            self.phase = "class confirm"
            return ord("a")
        if self.phase == "class confirm":
            self.phase = "select"
            return 13
        if self.phase in ("class", "select"):
            header = next(
                (
                    (i, s.lower().index("take out what?"))
                    for i, s in enumerate(rows)
                    if "take out what?" in s.lower()
                ),
                None,
            )
            if header:
                first, col = header
                for s in rows[first + 1 :]:
                    m = re.match(r"\s*([a-zA-Z])\s+-\s+(.+)", s[col:])
                    if not m or self.word not in m[2].lower():
                        continue
                    raw = m[2].lower()
                    if self.word == "of gain level" and "cursed" not in raw.split():
                        continue
                    if self.word == "of gold detection" and "cursed" not in raw.split():
                        continue
                    if (
                        self.word not in ("of gain level", "of gold detection", "of genocide")
                        and "cursed" in raw.split()
                    ):
                        continue
                    self.letter = ord(m[1])
                    if self.bag is None:
                        self.phase = "confirm"
                        return self.letter
                    self.phase = "letter"
                    return ord("1")
                if any(re.search(r"\((\d+) of (\d+)\)", s) for s in rows) and not any(
                    "(end)" in s for s in rows
                ):
                    return ord(" ")
                self.phase = None
                self.result = "checked"
                return 27
        if self.phase == "letter":
            self.phase = "confirm"
            return self.letter
        if self.phase == "confirm":
            self.phase = "after"
            self.result = "checked"
            if self.bag is not None:
                self.cooldown[self.bag, self.word] = (
                    int(obs["blstats"][nh.NLE_BL_TIME]) + 3
                )
            return 13
        if obs["misc"][2] and any("--more--" in s.lower() for s in rows):
            return ord(" ")
        self.phase = None
        return None
