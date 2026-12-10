"""Carry portable rations out of combat and finish interrupted meals in safety."""
import re
from nle import nethack as nh
import numpy as np
from .carrier_meals import FOOD_GLYPHS, PACKAGED, EDIBLE
from .endgame import inventory, kind, position, text
from .tower_route import DIRECTIONS, distance


class CarrierProvisions:
    def __init__(self, delay, fight, reserve):
        self.delay=delay;self.fight=fight;self.reserve=reserve
        self.cache=None;self.food={};self.visited={};self.phase=None;self.selected=False
        self.meal=None;self.next_meal=-1;self.snacks={};self.threat={}

    def key(self, obs, tower, relics):
        level,pos=position(obs)
        if level[0]!=1 or not relics.dropped:
            return None
        if self.cache is None:
            self.cache=level[1]
        if self.cache-level[1] < self.delay:
            return None
        b=obs['blstats'];now=int(b[20]);g=obs['glyphs'];msg=text(obs['message']).lower()
        bag=inventory(obs)
        if not any(kind(s)=='amulet' for _,s in bag):
            return None
        sighted=not int(b[25])&(nh.BL_MASK_HALLU|nh.BL_MASK_BLIND)
        if sighted:
            for p in np.argwhere(np.isin(g,tuple(FOOD_GLYPHS))):
                self.food[level,tuple(map(int,p))]=now
            if ('you see here' in msg or 'you feel here' in msg) and any(s in msg for s in PACKAGED):
                self.food[level,pos]=now
        if self.phase=='pickup':
            rows=[text(r).lower() for r in obs['tty_chars']]
            if any('pick up what' in r for r in rows) or 'pick up what' in msg:
                for row in rows:
                    hit=re.search(r'\b([a-z$])\s+[-+]\s+(.*)',row)
                    if hit and any(w in hit[2] for w in PACKAGED) and not self.selected:
                        self.selected=True
                        return ord(hit[1])
                self.phase=None
                return 13 if self.selected else 27
            if obs['misc'][2]:
                return 32
            self.phase=None
        if self.phase=='eat':
            if obs['misc'][2]:
                return 32
            if 'stop eating' in msg and '[yn' in msg:
                self.phase=None
                return ord('y' if 'choke' in msg else 'n')
            if 'eat it' in msg or 'eat one' in msg:
                safe=any(s in msg for s in PACKAGED) or any(s+' corpse' in msg for s in EDIBLE)
                return ord('y' if safe else 'n')
            if 'what do you want to eat' in msg:
                self.phase=None
                return self.meal or 27
            self.phase=None
        if ('you stop eating' in msg or 'you stop devouring' in msg) and ('corpse' in msg or any(s in msg for s in PACKAGED)):
            self.next_meal=now+1
            if 'corpse' in msg and any(s+' corpse' in msg for s in EDIBLE):
                self.snacks[level,pos]=now
        if 'you finish eating' in msg:
            self.snacks.pop((level,pos),None)
            self.next_meal=now+20
        if any(obs['misc']) or int(b[25])&nh.BL_MASK_STONE:
            return None
        if tuple(map(int,obs['tty_cursor']))!=(pos[0]+1,pos[1]):
            return None
        nearby={}
        if sighted:
            for p in np.argwhere(g<nh.NUMMONS):
                p=tuple(map(int,p))
                if p!=pos and distance(pos,p)<=2:
                    nearby[p]=nh.permonst(int(g[p])).mname.lower()
        if nearby:
            for p,name in nearby.items():
                if distance(pos,p)==1 and any(name+' '+w in msg for w in ('bites','kicks','hits','misses','butts','claws','touches')):
                    self.threat[level,p]=now
        portable=[(l,s) for l,s in bag if any(w in s for w in PACKAGED)]
        hunger=int(b[21])
        if self.fight and (portable or (level,pos) in self.food) and int(b[10])*2>int(b[11]):
            for p,nm in nearby.items():
                if distance(pos,p)==1 and now-self.threat.get((level,p),-1000)<3 and nm in ('horse','warhorse','warg','hell hound pup','hell hound','wolf','winter wolf','pony'):
                    return ord(DIRECTIONS[p[0]-pos[0],p[1]-pos[1]])
        if now-self.food.get((level,pos),-1000)<200 and now>=self.visited.get((level,pos),-1):
            self.visited[level,pos]=now+30;self.phase='pickup';self.selected=False
            return int(nh.Command.PICKUP)
        if portable and now>=self.next_meal and hunger>=(2 if self.reserve else 1):
            if not nearby or hunger>=3:
                self.meal=portable[0][0];self.phase='eat';self.next_meal=now+8
                return int(nh.Command.EAT)
        if (level,pos) in self.snacks and now-self.snacks[level,pos]<35 and now>=self.next_meal and hunger>=2 and not nearby:
            self.meal=None;self.next_meal=now+10;self.phase='eat'
            return int(nh.Command.EAT)
        items=[p for (lv,p),when in self.food.items() if lv==level and distance(pos,p)<=12 and now-when<100 and now>=self.visited.get((level,p),-1)]
        if items and not nearby:
            target=min(items,key=lambda p:distance(pos,p))
            if distance(pos,target)==1:
                return ord(DIRECTIONS[target[0]-pos[0],target[1]-pos[1]])
            return tower._move(obs,tower._update(obs,level,pos),level,pos,target,bag)
        return None
