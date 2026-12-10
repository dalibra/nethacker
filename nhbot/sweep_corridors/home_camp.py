"""Look for ordinary food and keep a hungry Amulet carrier from falling onto a wielded petrifier."""
import re
import sys

from nle import nethack as nh

from .endgame import inventory, position, text
from .sustain_temple import Sustain
from .travel_pack import TravelPack


class HomeCamp:
    def __init__(self, choice):
        self.choice = choice
        self.food = Sustain("forage")
        self.pack = TravelPack()
        self.inspected = set()
        self.prompts = []
        self.welded = False
        self.used = set()
        self.notice = None

    def key(self, obs, field):
        level, pos = position(obs)
        bag = inventory(obs)
        msg = text(obs["message"]).lower()
        stats = obs["blstats"]
        hunger = int(stats[21])
        if "is welded to your hand" in msg or "welds itself to your hand" in msg:
            self.welded = True
        if self.prompts:
            if obs["misc"][2]:
                return ord(" ")
            expect, answer = self.prompts.pop(0)
            if expect in msg:
                return answer
            self.prompts.clear()
        if self.pack.phase:
            rows = tuple(bytes(row).decode("latin1").rstrip() for row in obs["tty_chars"])
            if any("take out what" in row.lower() or "do what with" in row.lower() for row in rows) and rows != self.notice:
                self.notice = rows
                print("Carried container menu", rows, file=sys.stderr)
            response = self.pack.key(obs)
            if response is not None:
                return response
        if any(obs["misc"]) and not self.food.selecting:
            return None
        if hunger >= 3 and self.choice != "direct" and not self.welded and not any(obs["misc"]):
            weapon = next((s for _, s in bag if "weapon in hand" in s), "")
            if "corpse" in weapon and not int(stats[25]) & nh.BL_MASK_LEV:
                sword = next((l for l, s in bag if "excalibur" in s), None)
                if sword:
                    self.prompts = [("what do you want", sword)]
                    return int(nh.Command.WIELD)
        if level != field.tower.sanctum:
            return None
        if self.choice in ("sack","sack-food","tricks") and not any(obs["misc"]):
            for item, label in bag:
                raw = label.split(" [",1)[0]
                if (item not in self.inspected and "bag" in raw and "empty" not in raw
                        and not re.search(r"\(\d+:\d+\)", raw) and hunger >= 2):
                    self.inspected.add(item)
                    self.pack.bag = item
                    self.pack.word = "ration"
                    self.pack.phase = "apply"
                    self.pack.remaining = 40
                    return int(nh.Command.APPLY)
        if self.choice == "tricks" and not any(obs["misc"]) and hunger >= 3:
            for item,label in bag:
                if item not in self.used and "bag" in label and re.search(r"\(\d+:[1-9]\d*\)",label):
                    self.used.add(item)
                    self.prompts = [("what do you want",item)]
                    return int(nh.Command.APPLY)
        if self.choice in ("food","sack-food","tricks") and hunger >= 2:
            return self.food.key(obs, field.tower, True)
        return None
