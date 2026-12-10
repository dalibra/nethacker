"""Preserve the Valkyrie's armor and respond to visible threats during the tower expedition."""
from nle import nethack as nh
import numpy as np

from .endgame import inventory, position, text
from .tower_route import DIRECTIONS


FLAYERS = {"master mind flayer", "mind flayer"}
DEMONS = {"Yeenoghu", "Demogorgon", "Orcus"}
MONSTERS = {nh.GLYPH_MON_OFF + i: nh.permonst(i).mname for i in range(nh.NUMMONS)}
TARGETS = tuple(g for g, name in MONSTERS.items() if name in FLAYERS | DEMONS)


class TowerGuard:
    def __init__(self):
        self.prompts = []
        self.next_escape = -1
        self.next_armor = {}
        self.last_zap = None
        self.empty = set()
        self.destination = None

    def queue(self, command, *prompts):
        self.prompts = list(prompts)
        return int(command)

    def key(self, obs):
        level, (cy, cx) = position(obs)
        bl = obs["blstats"]
        now = int(bl[nh.NLE_BL_TIME])
        message = text(obs["message"]).lower()
        if self.last_zap:
            letter, started = self.last_zap
            if now > started + 2:
                self.last_zap = None
            elif "nothing happens" in message:
                self.empty.add(letter)
                self.last_zap = None
        if self.prompts:
            if obs["misc"][2]:
                return 32
            expected, key = self.prompts.pop(0)
            if expected in message:
                return key
            self.prompts.clear()
        if self.destination is not None:
            if "to what level" in message:
                if self.destination:
                    return self.destination.pop(0)
                self.destination = None
                return 13
            if obs["misc"][2]:
                return 32
            self.destination = None
        if any(obs["misc"]) or level[0] not in (1, 6):
            return None
        conditions = int(bl[nh.NLE_BL_CONDITION])
        if conditions & (nh.BL_MASK_BLIND | nh.BL_MASK_HALLU | nh.BL_MASK_STUN | nh.BL_MASK_CONF):
            return None
        bag = inventory(obs)
        worn = [s for _, s in bag if "being worn" in s]
        reflected = any("shield of reflection" in s or "silver dragon scale" in s for s in worn)
        magic_safe = any("gray dragon scale" in s or "cloak of magic resistance" in s for s in worn)
        glyphs = obs["glyphs"]
        local = glyphs[max(0, cy - 7):cy + 8, max(0, cx - 7):cx + 8]
        near = []
        for row, col in np.argwhere(np.isin(local, TARGETS)):
            y, x = int(row) + max(cy - 7, 0), int(col) + max(cx - 7, 0)
            near.append((max(abs(y - cy), abs(x - cx)), y, x, MONSTERS[int(glyphs[y, x])]))
        for distance, y, x, name in sorted(near):
            dy, dx = y - cy, x - cx
            if not distance or not (dy == 0 or dx == 0 or abs(dy) == abs(dx)):
                continue
            dy, dx = int(np.sign(dy)), int(np.sign(dx))
            if any(int(glyphs[cy + j * dy, cx + j * dx]) < nh.GLYPH_OBJ_OFF for j in range(1, distance)):
                continue
            if name in FLAYERS and (reflected or magic_safe):
                wand = next(((l, s) for l, s in bag if l not in self.empty and
                             ("wand of death" in s or "#rodney" in s) and ":0)" not in s), None)
                if wand:
                    self.last_zap = wand[0], now
                    return self.queue(nh.Command.ZAP, ("what do you want", wand[0]),
                                      ("direction", ord(DIRECTIONS[dy, dx])))
        urgent = any(d <= 3 and name in DEMONS or d <= 2 and name in FLAYERS for d, _, _, name in near)
        if urgent and now >= self.next_escape:
            orb = next((l for l, s in bag if "orb of fate" in s), None)
            controlled = any(("#questcompass" in s or "teleport control" in s) and
                             ("on left hand" in s or "on right hand" in s) for _, s in bag)
            if orb and controlled:
                self.next_escape = now + 140
                # Returning to a traversed floor gives time to recover before another approach.
                self.destination = list(map(ord, str(max(1, int(bl[nh.NLE_BL_DEPTH]) - 1))))
                return self.queue(nh.Command.INVOKE, ("what do you want", orb))
        if near or int(bl[nh.NLE_BL_HP]) * 2 < int(bl[nh.NLE_BL_HPMAX]):
            return None
        around = glyphs[max(0, cy - 2):cy + 3, max(0, cx - 2):cx + 3].copy()
        around[min(cy, 2), min(cx, 2)] = nh.GLYPH_OBJ_OFF
        if np.any(around < nh.GLYPH_OBJ_OFF):
            return None
        for slot in ("gray dragon scale mail", "shield of reflection", "speed boots", "iron helm"):
            if self.next_armor.get(slot, -1) > now or any(slot in s for s in worn):
                continue
            item = next((l for l, s in bag if slot in s and "unpaid" not in s), None)
            if item is not None:
                self.next_armor[slot] = now + 25
                return self.queue(nh.Command.WEAR, ("what do you want", item))
        return None
