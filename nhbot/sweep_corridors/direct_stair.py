"""Approach a seen staircase directly if a detour through the visible maze is disproportionate."""
from collections import defaultdict
import numpy as np
from nle import nethack as nh

from .endgame import inventory,position,text
from .tower_route import O,DIRECTIONS,distance


class DirectStair:
    def __init__(self,mode):
        self.mode = mode
        self.pending=[]
        self.last=None
        self.blocked={}
        self.count=defaultdict(int)

    def key(self,obs,field):
        level,pos=position(obs)
        if field.tower.sanctum is None or level[0] not in (0,1) or level==field.tower.sanctum:
            return None
        g=obs["glyphs"]
        now=int(obs["blstats"][20])
        msg=text(obs["message"]).lower()
        if self.last and self.last[0]==level and self.last[1]==pos:
            if any(s in msg for s in ("wall is too hard","rock is too hard","in vain","too much to get through","can't move diagonally")):
                self.blocked[self.last]=now+24
        if self.pending:
            if obs["misc"][2]:
                return 32
            want,answer=self.pending.pop(0)
            if want in msg:
                return answer
            self.pending.clear()
        if "sense your surroundings" in msg:
            field.trail.screen(obs,field.return_trip)
            return 27
        if any(obs["misc"]) or int(obs["blstats"][25]) & nh.BL_MASK_HALLU:
            return None
        route=field.return_trip
        if route.motion.held_keys:
            return route.motion._next_prompt(obs)
        if route.cursor_mode or route.terrain_view.stage:
            return None
        memory=field.trail.terrain.setdefault(level,np.zeros_like(g))
        mask=(g>O)&(g<O+65)
        memory[mask]=g[mask]
        known=set(map(tuple,np.argwhere(memory==O+23))) | field.trail.stairs[level]
        known.difference_update(p for f,p in field.trail.false_stairs if f==level)
        if not known:
            return None
        target=min(known,key=lambda q:distance(q,pos))
        if pos==target:
            return ord("<")
        if distance(pos,target)> (30 if self.mode=="long" else 13):
            return None
        bag=inventory(obs)
        walking,diag,dis=route._field(obs,level,pos,memory,bag)
        walklen=int(dis[target])
        distance0=distance(pos,target)
        if self.mode=="path" and 0<walklen<=distance0*1.5:
            route.visits.setdefault(level,np.zeros_like(g,dtype=np.uint16))
            return route._step(obs,level,pos,memory,bag,target,walking,diag,dis)
        choices=[]
        for (dy,dx),char in DIRECTIONS.items():
            p=pos[0]+dy,pos[1]+dx
            if not (0<=p[0]<g.shape[0] and 0<p[1]<g.shape[1]) or self.blocked.get((level,pos,p),-1)>now:
                continue
            remain=abs(target[0]-p[0])+abs(target[1]-p[1])
            if remain>=abs(target[0]-pos[0])+abs(target[1]-pos[1]):
                continue
            solid = not walking[p] or dis[p]!=1
            if solid and dy and dx or p in route.hard.get(level,set()) or int(memory[p]) in (O+32,O+34,O+41):
                continue
            enemy = 0<=int(g[p])<nh.NUMMONS
            avoid = int(enemy)* (0 if self.mode=="rush" else 3)
            choices.append((remain+int(solid)*.35 + avoid + self.count[level,pos,p]*.16,solid,char,p))
        if not choices:
            return None
        cost,solid,char,p=min(choices)
        self.last=level,pos,p
        self.count[self.last]+=1
        if self.count[self.last]%21==0:
            self.blocked[self.last]=now+6
        if not solid:
            return ord(char)
        tool=next((l for l,s in bag if ("pick-axe" in s or "mattock" in s) and ("cursed" not in s.split() or "weapon in hand" in s)),None)
        if not tool:
            return None
        self.pending=[("what do you want",tool),("direction",ord(char))]
        return int(nh.Command.APPLY)
