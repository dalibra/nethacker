"""Use a genuinely found petrifier, with gloves, against the Wizard."""
from collections import deque
import numpy as np
from nle import nethack as nh

from .artifact_loot import ArtifactLoot
from .endgame import inventory, kind, position, text
from .tower_route import DIRECTIONS, WIZ, distance
from .travel_pack import TravelPack


SPECIES = {i for i in range(nh.NUMMONS) if nh.permonst(i).mname in ('cockatrice', 'chickatrice')}
CORPSES = {nh.GLYPH_BODY_OFF+i for i in SPECIES}
THREATS = {i:nh.permonst(i).difficulty for i in range(nh.NUMMONS)
           if not nh.permonst(i).mresists & 0x80 and nh.permonst(i).mname not in ('watchman','watch captain','shopkeeper','aligned priest')}


def petrifier(raw):
    return 'cockatrice corpse' in raw or 'chickatrice corpse' in raw


class KitLoot(ArtifactLoot):
    def _wanted(self, raw, bag, gold, level):
        if petrifier(raw):
            return not any(petrifier(s) for _,s in bag)
        return super()._wanted(raw, bag, gold, level)


class Petrification:
    def __init__(self):
        self.loot = KitLoot()
        self.pack = TravelPack()
        self.looked_bags = set()
        self.confirm = None
        self.answer = None
        self.tried = set()
        self.fallen = {}
        self.hits = {}
        self.wizard = {}
        self.defeated = {}
        self.inspected = set()
        self.hold = {}

    def _wield(self, letter):
        self.confirm = ('what do you want to wield', letter)
        return int(nh.Command.WIELD)

    def key(self, obs, route):
        level,pos = position(obs)
        if level[0] != 1:
            return None
        b = obs['blstats']
        now = int(b[20])
        msg = text(obs['message']).lower()
        bag = inventory(obs)
        if self.pack.phase:
            key = self.pack.key(obs)
            if key is not None:
                return key
        if self.confirm is not None:
            question,letter = self.confirm
            if obs['misc'][2]:
                return 32
            self.confirm = None
            if question in msg:
                return letter
        if self.answer is not None:
            if 'what monster do you want to genocide' in msg:
                if self.answer:
                    return self.answer.popleft()
                self.answer = None
                return 13
            if obs['misc'][2]:
                return 32
            if 'what do you want to read' not in msg:
                self.answer = None
        if self.loot.phase:
            step = self.loot.key(obs)
            if step is not None:
                return step
        if any(kind(s) in ('book','amulet') for _,s in bag) or not any(kind(s)=='holder' for _,s in bag):
            return None
        if int(b[25]) & (nh.BL_MASK_HALLU | nh.BL_MASK_BLIND | nh.BL_MASK_STONE):
            return None
        upper = route.tower_levels.get(level) == 1
        if not upper and level[1] < 15 and not np.any(obs['glyphs']==WIZ) and not any(petrifier(s) for _,s in bag):
            return None
        g = obs['glyphs']
        foes = [tuple(map(int,p)) for p in np.argwhere(g==WIZ)]
        if foes:
            self.wizard[level] = min(foes,key=lambda p:distance(pos,p))
        if 'wizard of yendor' in msg and any(k in msg for k in ('turns to stone','turns to rock','kill the wizard')):
            if level in self.wizard:
                self.defeated[level] = self.wizard[level]
        if any(obs['misc']) or 'for instructions type' in msg or 'showing known terrain' in msg:
            return None
        gloves = any('gloves' in s and 'being worn' in s for _,s in bag)
        if not gloves:
            return None
        carry = next(((l,s) for l,s in bag if petrifier(s)),None)
        if level in self.defeated:
            target = self.defeated[level]
            if pos == target:
                self.loot.floor[level,pos] = 'book'
                return self.loot.key(obs)
            return route._move(obs,route._update(obs,level,pos),level,pos,target,bag)
        if carry:
            monsters = [(tuple(map(int,p)),int(g[tuple(p)])) for p in np.argwhere(g<nh.NUMMONS)
                        if tuple(map(int,p))!=pos and int(g[tuple(p)]) in THREATS and distance(pos,p)<=2]
            if foes or monsters:
                nearby = (min(foes,key=lambda p:distance(pos,p)) if foes else
                          min(monsters,key=lambda item:(distance(pos,item[0]),-THREATS[item[1]]))[0])
                if 'weapon in hand' not in carry[1]:
                    return self._wield(carry[0])
                if distance(pos,nearby)==1:
                    return ord(DIRECTIONS[nearby[0]-pos[0],nearby[1]-pos[1]])
                if foes and distance(pos,nearby)<=7:
                    return ord('.')
                # Finish a closing melee foe before unreadying the corpse for a pick.
                # An adjacent horned devil can disarm a digger with its bullwhip.
                marker = level,pos,nearby
                if now-self.hold.setdefault(marker,now)<4:
                    return ord('.')
            return None
        if 'you kill the cockatrice' in msg or 'you kill the chickatrice' in msg:
            target = self.hits.get(level)
            if target is not None and (level,target) not in self.inspected:
                self.fallen[level] = target
        bodies = [tuple(map(int,p)) for p in np.argwhere(np.isin(g,list(CORPSES)))]
        for target in sorted(bodies,key=lambda p:distance(p,pos)):
            if (level,target) not in self.inspected:
                self.fallen[level] = target
                break
        if level in self.fallen:
            target = self.fallen[level]
            if pos == target:
                self.inspected.add((level,pos))
                self.fallen.pop(level)
                self.loot.floor[level,pos] = 'petrifier'
                return self.loot.key(obs)
            if distance(pos,target)<=10:
                step = route._move(obs,route._update(obs,level,pos),level,pos,target,bag)
                if step is not None:
                    return step
        animals = [tuple(map(int,p)) for p in np.argwhere(np.isin(g,list(SPECIES)))]
        sword = next(((l,s) for l,s in bag if 'excalibur' in s),None)
        for target in sorted(animals,key=lambda p:distance(p,pos)):
            dist = distance(pos,target)
            if dist>5 or sword is None or 'you are slowing down' in msg:
                continue
            if 'weapon in hand' not in sword[1]:
                return self._wield(sword[0])
            if dist==1:
                self.hits[level] = target
                return ord(DIRECTIONS[target[0]-pos[0],target[1]-pos[1]])
            if not foes:
                return ord('.')
        if not upper or foes or int(b[10])*4 < int(b[11])*3 or int(b[21])>=2:
            return None
        around = g[max(0,pos[0]-3):pos[0]+4,max(0,pos[1]-3):pos[1]+4]
        if np.count_nonzero(around<nh.NUMMONS)>1:
            return None
        scroll = next((l for l,s in bag if 'genocide' in s and ('cursed' in s.split() or
                       '#questxp' in s and not {'uncursed','blessed'}.intersection(s.split()))),None)
        if scroll:
            if level not in self.tried and not int(b[25]) & (nh.BL_MASK_CONF|nh.BL_MASK_STUN):
                self.tried.add(level)
                self.confirm = ('what do you want to read',scroll)
                self.answer = deque(map(ord,'cockatrice'))
                return int(nh.Command.READ)
        else:
            for l,s in bag:
                if not ('sack' in s or 'bag' in s) or 'empty' in s or 'cursed' in s.split() or (level,l) in self.looked_bags:
                    continue
                self.looked_bags.add((level,l))
                self.pack.phase = 'apply'
                self.pack.bag = l
                self.pack.word = 'of genocide'
                self.pack.remaining = 40
                return int(nh.Command.APPLY)
        return None
