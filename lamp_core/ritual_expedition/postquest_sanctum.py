"""Use the Sanctum's corridors, carried instruments and visible petrifying corpses."""
import re

import numpy as np
from nle import nethack as nh

from .artifact_loot import ArtifactLoot
from .endgame import inventory, kind, position, text
from .tower_route import DIRECTIONS, distance


MONSTERS = {i: nh.permonst(i).mname.lower() for i in range(nh.NUMMONS)}
BIRDS = {i for i, n in MONSTERS.items() if n in ("cockatrice", "chickatrice")}
CORPSES = tuple(nh.GLYPH_BODY_OFF + i for i in BIRDS)
FRIGHT = {i for i, name in MONSTERS.items() if any(w in name for w in (
    "lich", "green slime", "vampire", "minotaur", "ettin", "giant", "dragon", "xorn",
    "disenchanter", "worm", "mind flayer", "umber hulk", "vortex", "zruty", "vrock"))}
SLIME = next(i for i, n in MONSTERS.items() if n == "green slime")
PRIEST = next(i for i, n in MONSTERS.items() if n == "high priest")
WIZARD = next(i for i, n in MONSTERS.items() if n == "wizard of yendor")
STONE_PROOF = {i for i in MONSTERS if nh.permonst(i).mresists & 0x80}


def petrifier(raw):
    return "corpse" in raw and ("chickatrice" in raw or "cockatrice" in raw)


class StoneLoot(ArtifactLoot):
    def _wanted(self, raw, bag, gold, level):
        return petrifier(raw.lower()) and not any(petrifier(s) for _,s in bag)


class Sanctuary:
    def __init__(self, bugle, collect, lead, focus="", track_probes=False, finish_probes=False, local_gate=False):
        self.bugle = bugle
        self.collect = collect
        self.lead = lead
        self.focus = focus
        self.last_music = -100
        self.prompts = []
        self.bird = {}
        self.corpses = {}
        self.checked = {}
        self.loot = StoneLoot()
        self.ray_at = -100
        self.recent_wizard = -100
        self.last_royal = None
        self.avoid = {}
        self.last_attack = None
        self.track_probes = track_probes
        self.finish_probes = finish_probes
        self.local_gate = local_gate
        self.vantage = {}

    def search_gate(self, obs, tower, level, pos, gear):
        layout = tower.layouts.get(level)
        if not layout or tower.priest_angry:
            return None
        top, left = layout[1]
        altar = (top+8, left+18)
        if (distance(pos, altar) > 13 or
                top+7 <= pos[0] <= top+10 and left+15 <= pos[1] <= left+21):
            return None
        terrain = tower._update(obs,level,pos)
        walls = [p for p, mark in layout[2].items() if mark == '?']
        doors = [p for p in walls if 12 <= int(terrain[p])-nh.GLYPH_CMAP_OFF <= 16]
        if doors:
            door = min(doors, key=lambda p: distance(pos,p))
            if pos != door:
                return tower._move(obs,terrain,level,pos,door,gear)
            return tower._move(obs,terrain,level,pos,altar,gear)
        bell = next((l for l,s in gear if kind(s)=='bell' and 'cursed' not in s.split() and ':0)' not in s), None)
        if not bell or level in tower.bell_regions:
            return None
        if level not in self.vantage:
            sides = [(top+8,left+24),(top+8,left+12),(top+4,left+18),(top+13,left+18)]
            self.vantage[level] = min(sides, key=lambda p: distance(pos,p))
        vantage = self.vantage[level]
        if pos == vantage:
            tower.bell_regions.add(level)
            return self.keys(nh.Command.APPLY, ('what do you want',bell))
        return tower._move(obs,terrain,level,pos,vantage,gear)

    def keys(self, action, *questions):
        self.prompts = list(questions)
        return int(action)

    def target(self, obs, pos, tower, blade, gear):
        glyphs=obs["glyphs"]
        now=int(obs["blstats"][20])
        candidates=[]
        resistant=[]
        dy0,dx0=pos
        for (dy,dx),key in DIRECTIONS.items():
            yy,xx=dy0+dy,dx0+dx
            if not(0<=yy<glyphs.shape[0] and 0<=xx<glyphs.shape[1]) or self.avoid.get((yy,xx),-1)>now:
                continue
            monster=int(glyphs[yy,xx])
            shadow=monster==nh.GLYPH_INVIS_OFF and now-self.recent_wizard<=8
            if (not shadow and monster not in MONSTERS) or (monster==PRIEST and not tower.priest_angry):
                continue
            if monster in STONE_PROOF:
                resistant.append(key)
                continue
            rank=0 if monster==PRIEST else 1 if monster==WIZARD else 2 if shadow else 3 if monster in FRIGHT else 4
            if rank==4 and self.focus=="royal":
                continue
            candidates.append((rank,key,yy,xx,monster))
        if candidates:
            rank,key,yy,xx,who=min(candidates)
            if who==PRIEST:
                self.last_royal=(yy,xx)
                tower.last_boss[tower.sanctum]=(yy,xx)
            if "weapon in hand" not in blade[1]:
                return self.keys(nh.Command.WIELD,("what do you want",blade[0]))
            self.last_attack=(yy,xx)
            return ord(key)
        sword=next(((l,s) for l,s in gear if "excalibur" in s),None)
        if resistant and sword:
            if "weapon in hand" not in sword[1]:
                return self.keys(nh.Command.WIELD,("what do you want",sword[0]))
            return None
        if "weapon in hand" in blade[1] and sword:
            return self.keys(nh.Command.WIELD,("what do you want",sword[0]))
        return None

    def key(self, obs, tower):
        level, pos = position(obs)
        if level != tower.sanctum:
            return None
        msg = text(obs["message"]).lower()
        b = obs["blstats"]
        now = int(b[20])
        if self.track_probes and tower.temple_probe:
            origin,source,target,started=tower.temple_probe
            if origin==level and source==pos:
                if "too hard" in msg and ("wall" in msg or "rock" in msg):
                    tower.temple_stone.add((level,target))
                    tower.temple_probe=None
                elif "opening in" in msg or "break through" in msg:
                    terrain=tower.mem.get(level)
                    if terrain is not None:
                        terrain[target]=nh.GLYPH_CMAP_OFF+13
                    tower.temple_probe=None
        if self.last_attack and "really attack" in msg:
            self.avoid[self.last_attack]=now+18
            return ord("n")
        if self.last_royal and "high priest" in msg and any(w in msg for w in ("turns to stone","is killed"," dies")):
            tower.drop_goals[level]=self.last_royal
            tower.book_loot.witnessed_amulets.add((level,self.last_royal))
            tower.book_loot.floor[level,self.last_royal]="amulet"
        if self.prompts:
            if obs["misc"][2]:
                return 32
            want, answer = self.prompts.pop(0)
            if want in msg:
                return answer
            self.prompts.clear()
        gear = inventory(obs)
        if any(kind(s) == "amulet" for _,s in gear):
            return None
        glyphs = obs["glyphs"]
        if "wizard of yendor" in msg or (glyphs==WIZARD).any():
            self.recent_wizard=now
        if self.collect:
            if not int(b[25]) & (nh.BL_MASK_BLIND | nh.BL_MASK_HALLU):
                for y,x in np.argwhere(np.isin(glyphs, tuple(BIRDS))):
                    self.bird[int(y),int(x)] = now
                if re.search(r"(?:kill the |the )(?:chickatrice|cockatrice)(?:!| is killed| dies)",msg):
                    for p, seen in self.bird.items():
                        if now - seen < 2:
                            self.corpses[p] = now
                self.corpses.update({tuple(map(int,p)): now for p in np.argwhere(np.isin(glyphs, CORPSES))})
                if petrifier(msg) and ("you see here" in msg or "you feel here" in msg):
                    self.corpses[pos] = now
            if self.loot.phase:
                key = self.loot.key(obs)
                if key is not None:
                    return key
        if any(obs["misc"]) or int(b[25]) & (nh.BL_MASK_CONF | nh.BL_MASK_HALLU | nh.BL_MASK_STUN):
            return None
        if tower.held_keys:
            return None
        y,x = pos
        close = glyphs[max(0,y-3):y+4,max(0,x-3):x+4]
        if self.finish_probes and tower.temple_probe:
            adjacent = glyphs[max(0,y-1):y+2, max(0,x-1):x+2]
            if not np.isin(adjacent, (WIZARD, PRIEST)).any():
                return tower.key(obs)
        blade = next(((l,s) for l,s in gear if petrifier(s)),None)
        gloves = any(("gloves" in s or "gauntlets" in s) and "being worn" in s for _,s in gear)
        if self.focus and blade and gloves:
            key=self.target(obs,pos,tower,blade,gear)
            if key is not None:
                return key
        if self.bugle and now >= self.last_music + self.bugle:
            danger = np.isin(close, tuple(FRIGHT))
            bugle = next((l for l,s in gear if "bugle" in s or "tooled horn" in s),None)
            if bugle and (danger.sum() >= 2 or (close == SLIME).any()):
                self.last_music = now
                return self.keys(nh.Command.APPLY, ("what do you want",bugle), ("improvise",ord("y")))
        if self.local_gate:
            step=self.search_gate(obs,tower,level,pos,gear)
            if step is not None:
                return step
        if self.collect and gloves:
            if blade and not self.focus:
                if "weapon in hand" not in blade[1]:
                    return self.keys(nh.Command.WIELD, ("what do you want",blade[0]))
                for (dy,dx),label in DIRECTIONS.items():
                    yy,xx = y+dy,x+dx
                    if 0<=yy<glyphs.shape[0] and 0<=xx<glyphs.shape[1] and int(glyphs[yy,xx])==PRIEST and tower.priest_angry:
                        return ord(label)
            elif not blade:
                spots = [p for p,t in self.corpses.items() if now-t < 26 and now >= self.checked.get(p,-1)
                         and distance(pos,p) <= 5]
                if spots:
                    target = min(spots,key=lambda p:(distance(pos,p),p))
                    if target == pos:
                        self.loot.tile = level,pos
                        self.loot.floor[level,pos] = "stone"
                        self.loot.phase = "look"
                        self.loot.remaining_keys = 16
                        self.loot.inspected = []
                        self.checked[pos] = now + 30
                        return int(nh.Command.LOOK)
                    terrain=tower._update(obs,level,pos)
                    key=tower._move(obs,terrain,level,pos,target,gear)
                    if key is not None:
                        return key
        if self.lead and not int(b[25]) & (nh.BL_MASK_SLIME | nh.BL_MASK_STONE | nh.BL_MASK_TERMILL | nh.BL_MASK_FOODPOIS):
            return tower.key(obs)
        return None
