"""Inspect the centers of the possible fake Wizard levels on the way through Gehennom."""
from heapq import heappop, heappush
import re

import numpy as np
from nle import nethack as nh

from .endgame import inventory, kind, position, text
from .tower_route import DIRECTIONS, O, distance, find_moat

# Both fakewiz levels use GEOMETRY:center,center with a nine by eight room.
# Walls and moats are confirmed on the hero's visible map before attempting entry.
CENTER = (11,39)
PASSABLE = frozenset((12,13,14,19,20,21,22,23,24,25,26,27,28,29,30,31,33,35,36))
WATER = frozenset((32,41))
PETRIFIERS = {i for i in range(nh.NUMMONS) if nh.permonst(i).mname in ('chickatrice','cockatrice')}
HARD = ('too hard to dig', 'seems undiggable', 'seems too hard to dig', 'cannot dig here', 'too hard to cut')
CARDINAL = [(dy,dx,key) for (dy,dx),key in DIRECTIONS.items() if not (dy and dx)]


class WizardApproach:
    def __init__(self):
        self.examined=set()
        self.began={}
        self.blocked={}
        self.last=None
        self.hard_floor=set()
        self.retries={}
        self.prompts=[]
        self.last_bolt=-99
        self.last_refresh={}
        self.last_vertical=None

    def queue(self, key, *answers):
        self.prompts=list(answers)
        return int(key)

    def _first_step(self, terrain, glyphs, level, pos, goal, turn, pick):
        height,width=terrain.shape
        frontier=[(0,pos)]
        first={pos:None}
        costs={pos:0}
        while frontier:
            cost,point=heappop(frontier)
            if cost!=costs[point]:
                continue
            if point==goal:
                return first[point]
            for dy,dx,key in CARDINAL:
                nxt=(point[0]+dy,point[1]+dx)
                if not (0 < nxt[0] < height-1 and 1 < nxt[1] < width-1):
                    continue
                if self.blocked.get((level,nxt),-1)>turn:
                    continue
                tile=int(terrain[nxt])-O
                g=int(glyphs[nxt])
                if tile in WATER or tile in (17,18,34):
                    continue
                if tile in PASSABLE:
                    price=1
                elif tile in (15,16):
                    price=3
                elif g==nh.GLYPH_OBJ_OFF+447:
                    price=9 if pick else 1000
                elif tile<0 or tile==0:
                    price=3 if g < nh.GLYPH_CMAP_OFF else (8 if pick else 24)
                elif 1<=tile<=11 and pick:
                    price=12
                elif 42<=tile<=64:
                    price=4
                else:
                    continue
                total=cost+price
                if total < costs.get(nxt,1<<30):
                    costs[nxt]=total
                    first[nxt]=(nxt,key) if point==pos else first[point]
                    heappush(frontier,(total,nxt))
        return None

    def key(self, obs, route):
        level,pos=position(obs)
        if level[0]!=1 or level in route.tower_levels or level==route.sanctum:
            self.prompts=[]
            return None
        bl=obs['blstats']; now=int(bl[nh.NLE_BL_TIME])
        msg=text(obs['message']).lower()
        if self.prompts:
            if obs['misc'][2]:
                return 32
            words,key=self.prompts[0]
            if any(w in msg for w in words):
                self.prompts.pop(0)
                return key
            self.prompts=[]
        if self.last is not None and self.last[0]==level and any(s in msg for s in HARD):
            self.blocked[level,self.last[1]]=now+200
        if self.last_vertical==level and any(s in msg for s in HARD):
            self.hard_floor.add(level)
        if any(obs['misc']):
            return None
        bag=inventory(obs)
        if (level[1]<9 or any(kind(s) in ('book','amulet') for _,s in bag)
                or not any(kind(s)=='holder' for _,s in bag)):
            return None
        cond=int(bl[nh.NLE_BL_CONDITION])
        if cond & (nh.BL_MASK_BLIND|nh.BL_MASK_HALLU|nh.BL_MASK_CONF|nh.BL_MASK_STUN|nh.BL_MASK_STONE):
            return None
        glyphs=obs['glyphs']
        monsters=[tuple(map(int,p)) for p in np.argwhere((glyphs>=0)&(glyphs<nh.NUMMONS)) if tuple(p)!=pos]
        # A cold ray removes the threat before it can start a stoning countdown.
        for p in monsters:
            if int(glyphs[p]) not in PETRIFIERS or now<self.last_bolt+2:
                continue
            dy,dx=p[0]-pos[0],p[1]-pos[1]
            if distance(pos,p)>5 or not (dy==0 or dx==0 or abs(dx)==abs(dy)):
                continue
            dy,dx=int(np.sign(dy)),int(np.sign(dx))
            wand=route._item(bag,['wand of cold','wand of fire','wand of lightning','wand of striking'])
            if not wand or any(int(glyphs[pos[0]+j*dy,pos[1]+j*dx])<nh.GLYPH_OBJ_OFF for j in range(1,distance(pos,p))):
                continue
            self.last_bolt=now
            return self.queue(nh.Command.ZAP,(('what do you want',),wand),(('direction',),ord(DIRECTIONS[dy,dx])))
        if any(distance(pos,p)<=2 for p in monsters) or int(bl[10])*2<int(bl[11]):
            return None
        terrain=route._update(obs,level,pos)
        pick=route._item(bag,['pick-axe','dwarvish mattock'])
        begin=self.began.setdefault(level,now)
        if level not in self.examined and 15<=level[1]<=22:
            moat=find_moat(terrain,centered=True)
            if moat is not None and distance(pos,moat)<=1:
                self.examined.add(level)
            elif moat is not None:
                return route._move(obs,terrain,level,pos,moat,bag,center=moat)
            elif distance(pos,CENTER)<=1 or now-begin>=150:
                self.examined.add(level)
            else:
                step=self._first_step(terrain,glyphs,level,pos,CENTER,now,pick)
                if step:
                    nxt,key=step
                    loc=level,nxt
                    attempts=self.retries.get(loc,0)+1
                    self.retries[loc]=attempts
                    if attempts>10:
                        self.blocked[loc]=now+160
                        self.retries[loc]=0
                        return None
                    tile=int(terrain[nxt])-O
                    self.last=loc
                    self.last_vertical=None
                    if pick and (1<=tile<=11 or int(glyphs[nxt])==nh.GLYPH_OBJ_OFF+447 or tile<=0 and attempts>=2):
                        return self.queue(nh.Command.APPLY,(('what do you want',),pick),(('direction','dig'),ord(key)))
                    return ord(key)
        if (level[1]>=23 or level in route.moats and level not in self.examined
                or level[1]>=15 and level not in self.examined):
            return None
        if int(terrain[pos])==O+24:
            return ord('>')
        if level in self.hard_floor or level in getattr(route,'tower_levels',{}):
            return None
        if (not pick or int(bl[nh.NLE_BL_HUNGER])>=3 or cond & nh.BL_MASK_LEV
                or self.last_refresh.get(level,-99)+5>now):
            return None
        self.last_refresh[level]=now
        self.last=None
        self.last_vertical=level
        return self.queue(nh.Command.APPLY,(('what do you want',),pick),(('direction','dig'),ord('>')))
