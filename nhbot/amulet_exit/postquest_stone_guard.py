"""Choose a safe weapon against a stone-resistant enemy and clear the high temple exit."""
import numpy as np
from nle import nethack as nh

from .endgame import inventory, position, text
from .stone_field import MONSTERS, STONE_PROOF, petrifier
from .tower_route import DIRECTIONS


class StoneGuard:
    def __init__(self, tactic):
        self.tactic = tactic
        self.prompts = []
        self.horns = {}
        self.used = None
        self.unknown = -50
        self.horn_check = -50
        self.next_ring = -50

    def command(self, action, *answers):
        self.prompts = list(answers)
        return int(action)

    def key(self, obs, field):
        level, pos = position(obs)
        if level != field.tower.sanctum:
            return None
        b = obs["blstats"]
        now = int(b[20])
        msg = text(obs["message"]).lower()
        bag = inventory(obs)
        if self.used and any(s in msg for s in ("feel deathly sick","feel much worse","slightly confused","world seems to tilt","you feel a little strange")):
            self.horns[self.used] = False
            self.used = None
        if "you hit" in msg and (("ghost" in msg or "golem" in msg or "vortex" in msg) and "corpse" in msg or "ghost with the" in msg):
            self.unknown = now + 4
        if self.prompts:
            if obs["misc"][2]:
                return 32
            word, key = self.prompts.pop(0)
            if word in msg:
                return key
            self.prompts.clear()
        if any(obs["misc"]):
            return None
        if "ring" in self.tactic:
            conflict = next(((l,s) for l,s in bag if "ring of conflict" in s), None)
            if conflict and "on left" not in conflict[1] and "on right" not in conflict[1] and now >= self.next_ring:
                worn = [(l,s) for l,s in bag if "on left" in s or "on right" in s]
                old = next((l for l,s in worn if "questcompass" in s or "teleport control" in s), None)
                self.next_ring = now
                if len(worn) == 2 and old:
                    return self.command(nh.Command.REMOVE,("what do you want",old))
                if len(worn)<2:
                    self.next_ring = now+3
                    return self.command(nh.Command.PUTON,("what do you want",conflict[0]),
                                        ("ring-finger",ord("l") if any("on right" in s for _,s in worn) else ord("r")))
        if "sight" in self.tactic and int(b[25]) & nh.BL_MASK_BLIND and now >= self.horn_check:
            horns = [(l,s) for l,s in bag if "unicorn horn" in s and "cursed" not in s.split() and self.horns.get(l,True)]
            if horns:
                letter = horns[-1 if self.tactic.endswith("last") else 0][0]
                self.horn_check, self.used = now+6, letter
                return self.command(nh.Command.APPLY,("what do you want",letter))
        source = next(((l,s) for l,s in bag if petrifier(s)), None)
        sword = next(((l,s) for l,s in bag if "excalibur" in s), None)
        gloves = any("gloves" in s and "being worn" in s for _,s in bag)
        if not sword or not source or not gloves or int(b[25]) & nh.BL_MASK_HALLU:
            return None
        y,x = pos
        g = obs["glyphs"]
        can_stone, resistant = [], []
        for (dy,dx), key in DIRECTIONS.items():
            yy,xx=y+dy,x+dx
            if not (0<=yy<g.shape[0] and 0<xx<g.shape[1]):
                continue
            who=int(g[yy,xx])
            if who not in MONSTERS:
                continue
            name=MONSTERS[who]
            risk=10 if name in ("marilith","balrog","minotaur","master mind flayer","giant zombie","master lich","wizard of yendor","energy vortex") else 5 if ("dragon" in name or "priest" in name or "ettin" in name) else 1
            (resistant if who in STONE_PROOF else can_stone).append((risk,key))
        if self.tactic.startswith("steel") or self.unknown>=now or resistant and not can_stone:
            if "weapon in hand" not in sword[1]:
                return self.command(nh.Command.WIELD,("what do you want",sword[0]))
            return None
        if not can_stone or int(b[21])>=3 or int(b[25])&nh.BL_MASK_STUN:
            return None
        if "weapon in hand" not in source[1]:
            return self.command(nh.Command.WIELD,("what do you want",source[0]))
        return ord(max(can_stone)[1])
