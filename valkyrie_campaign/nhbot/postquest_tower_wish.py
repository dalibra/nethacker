"""Keep the Castle wand until the second or top floor of Vlad's Tower."""
import numpy as np
from nle import nethack as nh

from .endgame import inventory, kind, position, text
from .vlad_tools import EGGS, POTIONS


class TowerWish:
    def __init__(self, choice):
        self.request = EGGS if choice == "eggs" else POTIONS
        self.letter = None
        self.characters = None
        self.asked = False
        self.attempts = 0
        self.on_square = {}

    def key(self, obs):
        level, pos = position(obs)
        message = text(obs["message"]).lower()
        wish_prompt = "for what do you wish" in message or "what do you want to wish for" in message
        if self.letter is not None:
            if obs["misc"][2]:
                return 32
            letter, self.letter = self.letter, None
            if "what do you want to zap" in message:
                return letter
        if self.attempts and not self.asked and wish_prompt:
            if self.characters is None:
                self.characters = list(map(ord, self.request))
            if self.characters:
                return self.characters.pop(0)
            self.asked = True
            return 13
        if (self.asked or self.attempts >= 400 or level not in ((6, 1), (6, 2))
                or any(obs["misc"]) or self.on_square.get((level, pos), 0) >= 160):
            return None
        b = obs["blstats"]
        if (int(b[nh.NLE_BL_HUNGER]) >= 2 or int(b[nh.NLE_BL_HP]) < .70 * int(b[nh.NLE_BL_HPMAX])
                or int(b[nh.NLE_BL_CONDITION]) & (nh.BL_MASK_CONF | nh.BL_MASK_STUN | nh.BL_MASK_HALLU)):
            return None
        bag = inventory(obs)
        if any(kind(s) == "holder" for _, s in bag):
            return None
        wand = next((l for l, s in bag if "wand of wishing" in s), None)
        if wand is None:
            return None
        y, x = pos
        nearby = obs["glyphs"][max(0, y - 2):y + 3, max(0, x - 2):x + 3]
        if np.count_nonzero((nearby >= nh.GLYPH_MON_OFF) & (nearby < nh.NUMMONS)) > 1:
            return None
        self.letter = wand
        self.attempts += 1
        self.on_square[level, pos] = self.on_square.get((level, pos), 0) + 1
        return int(nh.Command.ZAP)
