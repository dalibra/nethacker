"""Freeze the water beneath visible eels and krakens along the Wizard's moats."""
import re

from nle import nethack as nh
import numpy as np

from .endgame import inventory, position, text
from .tower_route import DIRECTIONS


WRAPPERS = {i: nh.permonst(i).mname for i in range(nh.NUMMONS)
            if nh.permonst(i).mname in {"giant eel", "electric eel", "kraken"}}


class MoatGuard:
    def __init__(self, reach=4, conserve=False, rings=False):
        self.reach = reach
        self.conserve = conserve
        self.rings = rings
        self.prompts = []
        self.shot = None
        self.frozen = {}
        self.last_wrap = ""
        self.wrap_turn = -100
        self.seen = {}
        self.empty = set()
        self.tried = {}
        self.charged = set()
        self.next_outer = -1
        self.ring_steps = 0
        self.next_ring = -1

    def prepare(self, bag, turn, hunger, nearby):
        if self.conserve and not nearby and turn >= self.next_outer:
            armored = any("greased" in s and "dragon scale mail" in s and "being worn" in s for _, s in bag)
            cloak = next((l for l, s in bag if "leather cloak" in s and "being worn" in s and
                          not any(word in s.split() for word in ("greased", "cursed"))), None)
            if armored and cloak:
                self.next_outer = turn + 70
                self.prompts = [("what do you want", cloak)]
                return int(nh.Command.TAKEOFF)
        if self.rings and not nearby and turn >= self.next_ring and hunger < 2 and self.ring_steps < 5:
            worn = [(l, s) for l, s in bag if "on left hand" in s or "on right hand" in s]
            candidates = {}
            for letter, raw in bag:
                if "ring" not in raw or "named" in raw or "cursed" in raw.split():
                    continue
                name = re.sub(r"^(?:(?:an?|the|\d+|uncursed|blessed) )+", "", raw.split(" (")[0])
                if "uncursed" in raw.split() or "blessed" in raw.split() or "ring of conflict" in raw:
                    candidates.setdefault(name, []).append((letter, raw))
            pool = next((items for name, items in candidates.items() if "ring of conflict" in name), None)
            if pool is None:
                pool = next((items for name, items in candidates.items() if len(items) > 1 and "ring of " not in name), None)
            if pool and not any(item in worn for item in pool):
                if len(worn) == 2:
                    slot = next((l for l, s in worn if "#sustenance" in s or "slow digestion" in s), None)
                    if slot is None:
                        return None
                    cmd = nh.Command.REMOVE
                else:
                    slot = pool[0][0]
                    cmd = nh.Command.PUTON
                self.ring_steps += 1
                self.next_ring = turn + 3
                self.prompts = [("what do you want", slot)]
                return int(cmd)
        return None

    def key(self, obs):
        level, pos = position(obs)
        b = obs["blstats"]
        turn = int(b[nh.NLE_BL_TIME])
        msg = text(obs["message"]).lower()
        if self.shot is not None:
            start, letter, target, name = self.shot
            if turn > start + 3:
                self.shot = None
            elif "nothing happens" in msg:
                self.empty.add(letter)
                self.tried.pop((level, target), None)
                self.shot = None
            elif name == "cold" and any(s in msg for s in (
                    "bridged with ice", "water freezes", "moat freezes", "crackling sound", "bolt of cold hits")):
                self.frozen[level, target] = turn
                self.shot = None
        if self.prompts:
            if obs["misc"][2]:
                return 32
            question, answer = self.prompts.pop(0)
            if question in msg:
                return answer
            self.prompts.clear()
        for name in WRAPPERS.values():
            if name + " swings itself around you" in msg or "cannot escape from the " + name in msg:
                self.last_wrap, self.wrap_turn = name, turn
        if any(obs["misc"]) or level[0] != 1 or int(b[nh.NLE_BL_CONDITION]) & (nh.BL_MASK_CONF | nh.BL_MASK_HALLU):
            return None
        y, x = pos
        glyphs = obs["glyphs"]
        y0, x0 = max(0, y-self.reach), max(0, x-self.reach)
        view = glyphs[y0:y+self.reach+1, x0:x+self.reach+1]
        monsters = {(y0 + int(dy), x0 + int(dx)): WRAPPERS[int(view[dy, dx])]
                    for dy, dx in np.argwhere(np.isin(view, tuple(WRAPPERS)))}
        self.seen.update({(level, tile): (name, turn) for tile, name in monsters.items()})
        if 0 <= turn - self.wrap_turn <= 5:
            for (loc, tile), (name, last) in self.seen.items():
                if (loc == level and name == self.last_wrap and turn - last <= 5
                        and max(abs(y-tile[0]), abs(x-tile[1])) <= 1):
                    monsters.setdefault(tile, name)
        bag = inventory(obs)
        nearby = any(max(abs(tile[0]-y), abs(tile[1]-x)) <= 1 for tile in monsters)
        outfit = self.prepare(bag, turn, int(b[nh.NLE_BL_HUNGER]), nearby)
        if outfit is not None or not monsters:
            return outfit
        guarded = any(("shield of reflection" in raw or "gray dragon scale mail" in raw)
                      and "being worn" in raw for _, raw in bag)
        wands = {}
        dry_cold = []
        for letter, raw in bag:
            match = re.search(r"wand of (cold|death|sleep|teleportation|lightning)", raw)
            if not match:
                continue
            if letter in self.empty or re.search(r"\(\d+:0\)", raw):
                if match[1] == "cold" and letter not in self.charged:
                    dry_cold.append(letter)
                continue
            wands.setdefault(match[1], letter)
        def priority(item):
            tile, name = item
            return (name != self.last_wrap or turn - self.wrap_turn > 5,
                    max(abs(tile[0]-y), abs(tile[1]-x)), name != "kraken")
        for target, _ in sorted(monsters.items(), key=priority):
            dy, dx = target[0] - y, target[1] - x
            dist = max(abs(dy), abs(dx))
            if not dist or not (dy == 0 or dx == 0 or abs(dy) == abs(dx)):
                continue
            dy, dx = int(np.sign(dy)), int(np.sign(dx))
            if any(int(glyphs[y+n*dy, x+n*dx]) < nh.GLYPH_OBJ_OFF or
                   nh.GLYPH_CMAP_OFF <= int(glyphs[y+n*dy, x+n*dx]) <= nh.GLYPH_CMAP_OFF+11
                   for n in range(1, dist)):
                continue
            ice = turn - self.frozen.get((level, target), -1000) < 50
            tried = turn - self.tried.get((level, target), -1000) < 12
            suppress = self.conserve and (turn - self.wrap_turn > 4 or dist > 1)
            choices = () if ice or tried or suppress else (
                "cold", "death", "sleep", "teleportation", "lightning")
            for name in choices:
                if name not in wands or name in {"death", "lightning"} and not guarded:
                    continue
                self.shot = turn, wands[name], target, name
                self.tried[level, target] = turn
                self.prompts = [("what do you want", wands[name]), ("direction", ord(DIRECTIONS[dy, dx]))]
                return int(nh.Command.ZAP)
            if dist == 1:
                blade = next(((letter, raw) for letter, raw in bag if "excalibur" in raw), None)
                if blade and "weapon in hand" not in blade[1]:
                    self.prompts = [("what do you want", blade[0])]
                    return int(nh.Command.WIELD)
                return ord(DIRECTIONS[dy, dx])
        if "cold" not in wands and dry_cold and not int(b[nh.NLE_BL_CONDITION]) & nh.BL_MASK_BLIND:
            scroll = next((l for l, raw in bag if "scroll of charging" in raw and "cursed" not in raw.split()), None)
            if scroll:
                letter = dry_cold[0]
                self.charged.add(letter)
                self.empty.discard(letter)
                self.prompts = [("what do you want to read", scroll), ("what do you want to charge", letter)]
                return int(nh.Command.READ)
        return None
