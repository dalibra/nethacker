"""Use freshly defeated monsters and visible rations to feed the carrier in Gehennom."""
import re

import numpy as np
from nle import nethack as nh

from .endgame import inventory, kind, position, text
from .tower_route import DIRECTIONS, distance


PACKAGED = ('food ration','cram ration','k-ration','c-ration','lembas wafer',
            'pancake','cream pie','candy bar','fortune cookie','apple','banana',
            'carrot','melon','pear','orange','eucalyptus leaf','clove of garlic')
FOOD_GLYPHS = {nh.GLYPH_OBJ_OFF+i for i in range(nh.NUM_OBJECTS) if nh.objdescr.from_idx(i).oc_name in PACKAGED}
EXCEPTIONS = {'chickatrice','cockatrice','Medusa','green slime','gray ooze','black pudding','brown pudding',
              'ochre jelly','doppelganger','chameleon','sandestin','quantum mechanic','stalker','yellow mold',
              'bat','giant bat','violet fungus','kitten','housecat','large cat','little dog','dog','large dog',
              'floating eye','mimic','nurse','Death','Pestilence','Famine'}
# Only fresh corpses that are nutritious, nonpoisonous, nonacidic, outside the
# hero's race, and not undead/lycanthropes enter the meal tracker.
EDIBLE = {}
for i in range(nh.NUMMONS):
    creature=nh.permonst(i)
    if (creature.cnutrit >= 30 and not creature.geno&0x10 and
        not creature.mflags1&0x18000000 and not creature.mflags2&0x26 and
        creature.mname not in EXCEPTIONS and not creature.mname.endswith('mimic')):
        EDIBLE[creature.mname.lower()]=i


class CarrierMeals:
    def __init__(self, delay, early):
        self.delay=delay
        self.early=early
        self.cache_floor=None
        self.food={}
        self.pending=None
        self.last_seen={}
        self.last_kill=None
        self.blocked={}
        self.last_meal=-1000

    def key(self, obs, tower, relics):
        level,pos=position(obs)
        if level[0]!=1 or not relics.dropped:
            return None
        if self.cache_floor is None:
            self.cache_floor=level[1]
        if self.cache_floor-level[1] < self.delay:
            return None
        bag=inventory(obs)
        if not any(kind(s)=='amulet' for _,s in bag):
            return None
        b=obs['blstats'];now=int(b[20]);g=obs['glyphs'];msg=text(obs['message']).lower()
        current={}
        body={}
        if not int(b[25])&nh.BL_MASK_HALLU:
            for p in np.argwhere(g<nh.NUMMONS):
                point=tuple(map(int,p))
                if point!=pos and distance(pos,point)<=4:
                    current[point]=nh.permonst(int(g[point])).mname.lower()
            for p in np.argwhere((g>=nh.GLYPH_BODY_OFF)&(g<nh.GLYPH_RIDDEN_OFF)):
                point=tuple(map(int,p))
                name=nh.permonst(int(g[point])-nh.GLYPH_BODY_OFF).mname.lower()
                if name in EDIBLE:
                    body[point]=name
        match = re.search(r'you (?:kill|destroy) (?:the |an? )?([^!.]+)',msg)
        if match and match[1] in EDIBLE:
            name=match[1]
            self.last_kill=level,name,now
            points = [p for p,(nm,t) in self.last_seen.get(level,{}).items()
                      if nm==name and now-t<=2 and distance(p,pos)<=2]
            points += [p for p,nm in body.items() if nm==name and distance(pos,p)<=2]
            for p in points:
                self.food[level,p]=now,name
        if self.last_kill and self.last_kill[0]==level and now-self.last_kill[2]<=3:
            for p,name in body.items():
                if name==self.last_kill[1] and distance(p,pos)<=3:
                    self.food[level,p]=self.last_kill[2],name
        lookup=self.last_seen.setdefault(level,{})
        for point,name in current.items():
            lookup[point]=name,now
        if not int(b[25])&nh.BL_MASK_HALLU:
            for p in np.argwhere(np.isin(g,tuple(FOOD_GLYPHS))):
                self.food[level,tuple(map(int,p))]=now,'ration'
        if self.pending:
            if obs['misc'][2]:
                return 32
            if 'stop eating' in msg:
                self.pending=None
                return ord('y') if 'choke' in msg or 'all of it down' in msg else ord('n')
            if re.search(r'eat (?:it|one|one of)',msg) or ('here' in msg and 'eat' in msg and '[yn' in msg):
                if 'corpse' in msg:
                    safe=any(name+' corpse' in msg for name in EDIBLE)
                else:
                    safe=any(word in msg for word in PACKAGED)
                if safe:
                    self.last_meal=now
                return ord('y' if safe else 'n')
            if 'what do you want to eat' in msg:
                fallback=next((l for l,s in bag if any(w in s for w in PACKAGED)),None)
                self.pending=None
                if fallback is not None:
                    self.last_meal=now
                return fallback or 27
            self.pending=None
        if any(obs['misc']) or int(b[25])&(nh.BL_MASK_HALLU|nh.BL_MASK_STONE):
            return None
        hunger=int(b[21])
        if hunger<1 or hunger==1 and (not self.early or now-self.last_meal<120):
            return None
        if 'you finish eating' in msg:
            self.last_meal=now
        portable=next((l for l,s in bag if any(w in s for w in PACKAGED)),None)
        candidates=[]
        for (lv,p),(when,name) in self.food.items():
            if lv!=level or now<self.blocked.get((level,p),-1) or distance(pos,p)>10:
                continue
            if name!='ration' and now-when>40:
                continue
            if p!=pos and p in current:
                continue
            candidates.append((distance(pos,p),p))
        if candidates:
            _,p=min(candidates)
            if p==pos:
                self.blocked[level,p]=now+42
                self.pending=True
                return int(nh.Command.EAT)
            if not any(distance(pos,en)<=1 for en in current) or hunger>=3:
                if distance(pos,p)==1:
                    return ord(DIRECTIONS[p[0]-pos[0],p[1]-pos[1]])
                return tower._move(obs,tower._update(obs,level,pos),level,pos,p,bag)
        if portable and hunger>=2 and now-self.last_meal>12:
            self.pending=True
            return int(nh.Command.EAT)
        return None
