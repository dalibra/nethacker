"""Use carried equipment against engulfment and prevent known cursed horns from compounding illness."""
import numpy as np
from nle import nethack as nh
from .endgame import inventory, position, text
from .tower_route import DIRECTIONS

JUIBLEX = next(i for i in range(nh.NUMMONS) if nh.permonst(i).mname.lower() == "juiblex")
SICK = nh.BL_MASK_TERMILL | nh.BL_MASK_FOODPOIS
HARM = ("cloud of darkness", "feel clumsy", "feel deathly sick", "world seems to tilt",
        "you stagger", "oh wow", "a little bit dizzy", "seem slightly confused", "you feel foolish")


class SwampEscape:
    def __init__(self, style):
        self.style = style.split("-")
        self.replies = []
        self.bad_horns = set()
        self.empty = set()
        self.horn_attempts = {}
        self.using = None
        self.began = None
        self.juiblex_seen = -999
        self.struck = 0
        self.checked_spells = False
        self.expelled = -500

    def command(self, command, *replies):
        self.replies = list(replies)
        return int(command)

    def key(self, obs, field):
        floor, pos = position(obs)
        b = obs["blstats"]
        turn = int(b[20])
        msg = text(obs["message"]).lower()
        g = obs["glyphs"]
        sick = int(b[25]) & SICK
        gear = inventory(obs)
        if "expelled" in msg:
            self.expelled = turn
        if self.using:
            kind, letter, when = self.using
            if turn - when <= 2:
                if kind == "horn" and any(w in msg for w in HARM):
                    self.bad_horns.add(letter)
                if kind != "horn" and "nothing happens" in msg:
                    self.empty.add(letter)
            else:
                self.using = None
        if self.replies:
            if obs["misc"][2]:return 32
            part, value = self.replies.pop(0)
            if part in msg:return value
            self.replies.clear()
        if any(obs["misc"]) or not any("amulet of yendor" in v for _,v in gear):return None
        def item(w):
            return next((l for l,v in gear if w in v and l not in self.empty and ":0)" not in v),None)
        if "juiblex" in msg or np.any(g == JUIBLEX):
            self.juiblex_seen = turn
        engulfed = bool(np.any((g >= nh.GLYPH_SWALLOW_OFF) & (g < nh.GLYPH_WARNING_OFF)))
        if engulfed and (self.juiblex_seen >= turn-18 or sick):
            if self.began is None:self.began = turn
            at_stair = pos in field.trail.stairs[floor]
            if at_stair or "first" in self.style or ("second" in self.style and self.struck>=2):
                for word in (("wand of digging","wand of opening","bell of opening","wand of teleportation") if "wand" in self.style
                             else ("wand of digging","bell of opening","wand of opening","wand of teleportation")):
                    l = item(word)
                    if l is None:continue
                    self.using = "opener", l, turn
                    if word.startswith("bell"):
                        return self.command(nh.Command.APPLY,("what do you want",l))
                    return self.command(nh.Command.ZAP,("what do you want",l),("direction",ord("h")))
            self.struck += 1
            return ord("h")
        self.began = None
        self.struck = 0
        if self.expelled >= turn-4 and pos in field.trail.stairs[floor]:
            return ord("<")
        if not sick:
            return None
        for l,v in gear:
            if "cursed" in v.split():continue
            if ("extra healing" in v or "full healing" in v or "holy water" in v or
                    "water" in v and "blessed" in v or "potion of healing" in v and "blessed" in v):
                return self.command(nh.Command.QUAFF,("what do you want",l))
            if "eucalyptus" in v:
                return self.command(nh.Command.EAT,("what do you want",l))
        if "supply" in self.style:
            plenty = item("horn of plenty")
            if plenty:
                self.using = "plenty", plenty, turn
                return self.command(nh.Command.APPLY,("what do you want",plenty))
        if "spell" in self.style and not self.checked_spells:
            self.checked_spells = True
            return int(nh.Command.CAST)
        horns = [(l,v) for l,v in gear if "unicorn horn" in v and "cursed" not in v.split() and l not in self.bad_horns]
        if horns and ("cure" in self.style or any("blessed" in v or "uncursed" in v for _,v in horns)):
            l,v = min(horns, key=lambda lv:("blessed" not in lv[1],"uncursed" not in lv[1],self.horn_attempts.get(lv[0],0),lv[0]))
            self.using = "horn", l, turn
            self.horn_attempts[l] = self.horn_attempts.get(l,0)+1
            return self.command(nh.Command.APPLY,("what do you want",l))
        return None
