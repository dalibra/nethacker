"""Protect a spare digging tool inside a genuine carried container in the high temple."""
import re

from nle import nethack as nh
from .endgame import inventory, position, text


class ShelterPick:
    def __init__(self, when):
        self.when = when
        self.stored = when == "withdraw"
        self.finished = False
        self.phase = None
        self.bag = self.tool = None
        self.tries = 0
        self.next = 0
        self.trigger = False

    def key(self, obs, field):
        if self.finished or field.tower.sanctum is None:
            return None
        level, pos = position(obs)
        bag = inventory(obs)
        msg = text(obs["message"]).lower()
        now = int(obs["blstats"][20])
        triggers = {"door":"the door opens", "secret":"hidden door", "aura":"malignant aura",
                    "floor":"scroll labeled", "combat":"you kill", "fire":"tower of flame"}
        if self.when in triggers and triggers[self.when] in msg:
            self.trigger = True
        item = next(((l, s) for l, s in bag if "pick-axe" in s or "dwarvish mattock" in s), None)
        if self.phase:
            rows = [bytes(r).decode("latin1").rstrip() for r in obs["tty_chars"]]
            if self.phase == "apply" and "what do you want to use or apply" in msg:
                self.phase = "menu"
                return self.bag
            if self.phase == "menu" and any("do what with" in s.lower() for s in rows):
                self.phase = "take" if self.stored else "stash"
                return ord("o" if self.stored else "s")
            if self.phase == "stash" and "want to stash" in msg:
                self.phase = "stashed"
                return self.tool
            if self.phase == "stashed" and item is None:
                self.stored, self.phase, self.tries = True, None, 0
                return None
            if self.phase == "take" and any("what type of objects" in s.lower() for s in rows):
                self.phase = "classes"
                return ord("a")
            if self.phase == "classes":
                self.phase = "take"
                return 13
            if self.phase == "take":
                header = next(((i, s.lower().index("take out what?")) for i, s in enumerate(rows) if "take out what?" in s.lower()), None)
                if header:
                    i, col = header
                    for line in rows[i+1:]:
                        match = re.match(r"\s*([a-zA-Z])\s+-\s+(.+)", line[col:])
                        if match and any(word in match[2].lower() for word in ("pick-axe", "mattock")):
                            self.phase = "confirm"
                            return ord(match[1])
            if self.phase == "confirm":
                self.phase = "taken"
                return 13
            if self.phase == "taken" and item:
                self.phase, self.finished = None, True
                return None
            if obs["misc"][2] and any("--more--" in s.lower() for s in rows):
                return 32
            self.phase = None
            self.next = now + 5
            return 27 if any(obs["misc"]) else None
        if any(obs["misc"]) or now < self.next or self.tries >= 4:
            return None
        if self.stored:
            if self.when == "retain":
                return None
            if level == field.tower.sanctum or not any("amulet of yendor" in s for _, s in bag):
                return None
            if self.when == "maze" and not any(w in msg for w in ("boulder", "solid stone", "rock", "wall", "hear a sound")):
                return None
        else:
            stash_on_return = self.when == "retain"
            if (level == field.tower.sanctum) == stash_on_return or not item or "weapon in hand" in item[1]:
                return None
            if self.when in triggers and not self.trigger:
                return None
            if not any("excalibur" in s and "weapon in hand" in s for _, s in bag):
                return None
            self.tool = item[0]
        container = next((l for l, s in bag if "bag of tricks" not in s and "(0:" not in s and "cursed" not in s.split()
                          and ("sack" in s or "bag of holding" in s or "bag named #" in s)), None)
        if not container:
            return None
        self.bag = container
        self.phase = "apply"
        self.tries += 1
        return int(nh.Command.APPLY)
