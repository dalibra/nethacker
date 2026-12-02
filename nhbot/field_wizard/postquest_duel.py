"""Prepare the ray before opening the Wizard's room and remember where he vanished."""
import re
import numpy as np
from nle import nethack as nh

from .endgame import inventory, position, text
from .tower_route import DIRECTIONS, WIZ


HOSTILES = {i: nh.permonst(i).mname.lower() for i in range(nh.NUMMONS)
            if any(word in nh.permonst(i).mname.lower() for word in
                   ("vampire", "dragon", "troll", "golem", "hell hound", "naga",
                    "zruty", "minotaur", "xorn", "xan", "vrock", "olog-hai", "disenchanter",
                    "umber hulk", "jabberwock", "winged gargoyle", "demon", "devil",
                    "mastodon", "baluchitherium", "titanothere", "mumak", "ettin", "captain",
                    "purple worm", "kraken", "giant eel", "electric eel", "tiger", "master lich",
                    "arch-lich", "fire giant", "lurker above", "trapper"))}


class DuelKit:
    def __init__(self, beam, favor_sword, clear=False, pressure=False, plan="", mend=False, patrol=False):
        self.beam = beam
        self.favor_sword = favor_sword
        self.clear = clear
        self.pressure = pressure
        self.plan = plan
        self.mend = mend
        self.patrol = patrol
        self.next_horn = -1
        self.ready_on = set()
        self.retreated = False
        self.shattered = set()
        self.planned_charge = None
        self.prompts = []
        self.prepared = False
        self.last = None
        self.last_seen = -100
        self.unseen_strike = -100
        self.invisible_until = -1
        self.resting = 0

    def deploy(self, obs, pos, bag, target):
        distance = max(abs(target[0] - pos[0]), abs(target[1] - pos[1]))
        if self.plan in ("shore", "shelter") and not self.retreated and distance > 1:
            self.retreated = True
            b = obs["glyphs"]
            local = [(int(y), int(x)) for y,x in np.argwhere((b >= 0) & (b < nh.NUMMONS))
                     if (int(y), int(x)) != pos and max(abs(int(y)-pos[0]), abs(int(x)-pos[1])) <= 5]
            candidates = []
            for (dy, dx), command in DIRECTIONS.items():
                p = pos[0]+dy, pos[1]+dx
                if not (0 <= p[0] < b.shape[0] and 0 <= p[1] < b.shape[1]):
                    continue
                tile = int(b[p]) - nh.GLYPH_CMAP_OFF
                if tile not in (12, 13, 14, 19, 20, 21, 22, 23, 24, 33):
                    continue
                distances = [max(abs(y-p[0]), abs(x-p[1])) for y,x in local]
                cover = sum(nh.GLYPH_CMAP_OFF <= int(b[p[0]+yy, p[1]+xx]) < nh.GLYPH_CMAP_OFF+12 for yy,xx in DIRECTIONS
                            if 0 <= p[0]+yy < b.shape[0] and 0 <= p[1]+xx < b.shape[1])
                candidates.append((min(distances, default=0), sum(distances), cover,
                                   dx if self.plan == "shore" else -dx, command))
            if candidates:
                return ord(max(candidates)[-1])
        if self.plan == "frost":
            # The Orb belongs to the Valkyrie, whose natural cold resistance
            # protects her when she breaks a charged wand of cold.
            spare = next(((l,s) for l,s in bag if "wand of cold" in s and l not in self.shattered
                          and not re.search(r"\(\d+:0\)", s)), None)
            if self.planned_charge:
                spare = next(((l,s) for l,s in bag if l == self.planned_charge and l not in self.shattered), spare)
            if spare:
                scroll = next((l for l,s in bag if "scroll of charging" in s and "cursed" not in s.split()), None)
                if not self.planned_charge and scroll and distance > 1:
                    self.planned_charge = spare[0]
                    self.prompts = [("what do you want to read", scroll), ("what do you want to charge", spare[0])]
                    return int(nh.Command.READ)
                if distance <= 1:
                    self.shattered.add(spare[0])
                    self.prompts = [("what do you want", spare[0]), ("sure you want to break", ord("y"))]
                    return int(nh.Command.APPLY)
        if self.plan in ("ready", "frost", "shelter", "shore") and distance <= 6:
            sword = next(((l,s) for l,s in bag if "excalibur" in s or "grayswandir" in s), None)
            if sword and "weapon in hand" not in sword[1]:
                self.prompts = [("what do you want", sword[0])]
                return int(nh.Command.WIELD)
        return None

    def repel(self, obs, pos, bag):
        b, glyphs = obs["blstats"], obs["glyphs"]
        if not any(("gray dragon scale" in raw or "shield of reflection" in raw)
                   and "being worn" in raw for _, raw in bag):
            return None
        wand = next((l for l, raw in bag if ("wand of death" in raw or "#rodney" in raw)
                     and not re.search(r"\(\d+:0\)", raw)), None)
        if wand is None:
            return None
        y, x = pos
        candidates = []
        adjacent = 0
        for (dy, dx), key in DIRECTIONS.items():
            line = 0
            for step in range(1, 6):
                yy, xx = y + step*dy, x + step*dx
                if not (0 <= yy < glyphs.shape[0] and 0 <= xx < glyphs.shape[1]):
                    break
                tile = int(glyphs[yy, xx])
                if nh.GLYPH_CMAP_OFF <= tile <= nh.GLYPH_CMAP_OFF + 11:
                    break
                if tile in HOSTILES:
                    name = HOSTILES[tile]
                    if step == 1:
                        adjacent += 1
                    if any(v in name for v in ("dragon", "minotaur", "zruty", "hell hound", "jabberwock", "olog-hai",
                                               "xorn", "mastodon", "baluchitherium", "titanothere", "mumak", "ettin", "captain",
                                               "purple worm", "kraken", "giant eel", "electric eel", "tiger", "fire giant", "lurker above", "trapper")):
                        if name not in ("silver dragon", "gray dragon") and not name.startswith("baby silver"):
                            line += 6 - step
                    elif "vampire" in name or "devil" in name:
                        continue
                elif 0 <= tile < nh.NUMMONS:
                    break
            if line:
                candidates.append((line, key))
        if candidates and (adjacent >= 2 or max(candidates)[0] >= 3 and int(b[10]) < .72 * int(b[11])):
            self.prompts = [("what do you want", wand), ("direction", ord(max(candidates)[1]))]
            return int(nh.Command.ZAP)
        return None

    def secure_approach(self, obs, bag, pos):
        y, x = pos
        glyphs = obs["glyphs"]
        threats = []
        for (dy, dx), key in DIRECTIONS.items():
            ty, tx = y + dy, x + dx
            if 0 <= ty < glyphs.shape[0] and 0 <= tx < glyphs.shape[1] and int(glyphs[ty, tx]) in HOSTILES:
                name = HOSTILES[int(glyphs[ty, tx])]
                threats.append((name not in ("minotaur", "vampire lord", "zruty"), key))
        if threats:
            sword = next(((l, s) for l, s in bag if "excalibur" in s), None)
            if sword and "weapon in hand" not in sword[1]:
                self.prompts = [("what do you want", sword[0])]
                return int(nh.Command.WIELD)
            if sword:
                return ord(min(threats)[1])
        b = obs["blstats"]
        if int(b[10]) < .90 * int(b[11]) and int(b[21]) < 2 and self.resting < 180:
            nearby = glyphs[max(0,y-4):y+5, max(0,x-4):x+5]
            if np.count_nonzero((nearby >= nh.GLYPH_MON_OFF) & (nearby < nh.NUMMONS)) <= 1:
                self.resting += 1
                return ord(".")
        return None

    def key(self, obs, route, loot, inside):
        level, pos = position(obs)
        stats = obs["blstats"]
        now = int(stats[nh.NLE_BL_TIME])
        message = text(obs["message"]).lower()
        if self.prompts:
            if obs["misc"][2]:
                return 32
            prompt, key = self.prompts.pop(0)
            if prompt in message:
                return key
            self.prompts.clear()
        if level[0] != 1:
            return None
        if self.last and self.last[0] == level:
            if any(fragment in message for fragment in ("it hits!", "something casts a spell", "the vampire lord misses it")):
                self.unseen_strike = now
            if "wizard of yendor suddenly disappears" in message:
                self.invisible_until = now + 5
            if "kill the wizard of yendor" in message or "wizard of yendor turns to stone" in message:
                route.drop_goals[level] = self.last[1]
                loot.floor[level, self.last[1]] = "book"
        if any(obs["misc"]):
            return None
        bag = inventory(obs)
        if self.mend and int(stats[25]) & (nh.BL_MASK_CONF | nh.BL_MASK_BLIND | nh.BL_MASK_HALLU | nh.BL_MASK_STUN) and now >= self.next_horn:
            horn = next((l for l,s in bag if "unicorn horn" in s and "cursed" not in s.split()), None)
            if horn:
                self.next_horn = now + 2
                self.prompts = [("what do you want", horn)]
                return int(nh.Command.APPLY)
        if int(stats[25]) & (nh.BL_MASK_CONF | nh.BL_MASK_HALLU | nh.BL_MASK_STUN):
            return None
        glyphs = obs["glyphs"]
        sights = [tuple(map(int, p)) for p in np.argwhere(glyphs == WIZ)]
        if sights:
            tile = min(sights, key=lambda p: max(abs(p[0]-pos[0]), abs(p[1]-pos[1])))
            self.last = level, tile
            self.last_seen = now
            route.last_boss[level] = tile
        elif (self.plan == "frost" and self.last and self.last[0] == level
              and now - self.last_seen <= 12 and now - self.unseen_strike <= 3):
            tile = pos
        elif self.last and self.last[0] == level and now <= self.invisible_until:
            tile = self.last[1]
        else:
            tile = None
        if tile is not None and self.plan:
            key = self.deploy(obs, pos, bag, tile)
            if key is not None:
                return key
        if self.pressure and tile is None:
            ray = self.repel(obs, pos, bag)
            if ray is not None:
                return ray
        if self.patrol and tile is None:
            if level not in self.ready_on:
                self.ready_on.add(level)
                blade = next((l for l,s in bag if "excalibur" in s and "weapon in hand" not in s), None)
                if blade:
                    self.prompts = [("what do you want", blade)]
                    return int(nh.Command.WIELD)
            y,x = pos
            near = glyphs[max(0,y-1):y+2,max(0,x-1):x+2]
            if np.isin(near, tuple(HOSTILES)).any():
                return self.secure_approach(obs, bag, pos)
        if not self.prepared and (inside or sights) and self.beam:
            candidate = None
            for kind in ("death", self.beam):
                candidate = next((letter for letter, raw in bag if ("wand of " + kind in raw or
                                  kind == "death" and "#rodney" in raw) and
                                  not re.search(r"\([1-9]\d*:\d+\)", raw)), None)
                if candidate is not None:
                    break
            scroll = next((letter for letter, raw in bag if "of charging" in raw and "scroll" in raw
                           and "cursed" not in raw.split()), None)
            if candidate is not None and scroll is not None:
                self.prepared = True
                self.prompts = [("what do you want to read", scroll), ("what do you want to charge", candidate)]
                return int(nh.Command.READ)
        if tile is None and self.clear and inside and self.last is None:
            return self.secure_approach(obs, bag, pos)
        if tile is None or (not self.favor_sword and sights):
            return None
        direction = tile[0]-pos[0], tile[1]-pos[1]
        if direction not in DIRECTIONS:
            return None
        blade = next(((l, s) for l, s in bag if "excalibur" in s or "grayswandir" in s), None)
        if blade is None:
            return None
        if "weapon in hand" not in blade[1]:
            self.prompts = [("what do you want", blade[0])]
            return int(nh.Command.WIELD)
        key = ord(DIRECTIONS[direction])
        if sights:
            return key
        self.prompts = [("direction", key)]
        return int(nh.Command.FIGHT)
