"""A terminal offering has priority over the movement engine, including during its startup menus."""

import re

from nle import nethack as nh

from .endgame import ALIGNMENT, inventory, kind, position, text


class AstralOffering:
    def __init__(self):
        self.examined = set()
        self.wrong = set()
        self.probing = None
        self.verified = None
        self.waiting = None
        self.finishing = False
        self.last_try = -1

    def key(self, obs, route=None):
        stats = obs["blstats"]
        if not self.finishing and int(stats[nh.NLE_BL_DEPTH]) != -5:
            return None
        message = text(obs["message"]).lower()
        if self.finishing:
            if obs["misc"][2]:
                return ord(" ")
            if obs["misc"][0]:
                return ord("n")
            return ord(" ")
        if int(stats[nh.NLE_BL_CONDITION]) & nh.BL_MASK_BLIND and self.waiting is None:
            self.probing = None
            return None
        level, pos = position(obs)
        place = (level, pos)
        if self.waiting:
            if obs["misc"][2]:
                return ord(" ")
            if re.search(r"\bsacrifice (?:it|one)\?", message):
                return ord("n")
            if "what do you want to sacrifice" in message:
                letter = self.waiting
                self.waiting = None
                return letter
            self.waiting = None
        if "you offer the amulet of yendor to " in message:
            self.finishing = True
            return ord(" ")
        if self.probing is not None:
            match = re.search(
                r"\bhigh altar (?:to|dedicated to) [^()]+ \((lawful|neutral|chaotic)\) here",
                message,
            )
            if (
                match
                and self.probing == place
                and match[1] == ALIGNMENT.get(int(stats[nh.NLE_BL_ALIGN]))
            ):
                self.verified = place
            if match and self.probing == place and self.verified != place:
                self.wrong.add(pos)
                if route is not None:
                    route.altar_bad.add(pos)
            if obs["misc"][2]:
                return ord(" ")
            self.probing = None
        if any(obs["misc"]):
            return None
        # Leave ongoing direction/inventory dialogs to their owner. The free look is issued at most once per square.
        if "?" in message and message.endswith(("?", "]", ")")):
            return None
        if self.verified != place and place in self.examined:
            return None
        items = [
            (letter, raw) for letter, raw in inventory(obs) if kind(raw) == "amulet"
        ]
        if route is not None and route.amulet_marked:
            items = [(letter, raw) for letter, raw in items if "named sanctum" in raw]
        if not items:
            return None
        if self.verified == place:
            turn = int(stats[nh.NLE_BL_TIME])
            if self.last_try == turn:
                return None
            self.waiting = items[0][0]
            self.last_try = turn
            return int(nh.Command.OFFER)
        if (
            route is not None
            and route.astral_targets
            and pos not in route.astral_targets
            and "altar" not in message
        ):
            return None
        self.examined.add(place)
        self.probing = place
        return int(nh.Command.LOOK)
