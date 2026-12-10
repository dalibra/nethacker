"""Search a different part of an unexplored floor through direct, horizontal or vertical passages."""
from collections import defaultdict
import numpy as np
from nle import nethack as nh
from .endgame import inventory,position,text
from .tower_route import DIRECTIONS,O,distance


class CrossFloor:
    def __init__(self,style):
        self.style=style
        self.waypoints={}
        self.origin={}
        self.blocked={}
        self.fails=defaultdict(int)
        self.last=None
        self.awaiting=[]
        self.spent={}
        self.leg={}

    def key(self,obs,field):
        level,pos=position(obs)
        if field.tower.sanctum is None or level[0] not in (0,1) or level==field.tower.sanctum:return None
        if level[0]==1 and level[1]==field.tower.sanctum[1]-1 and level not in field.moat.done:return None
        b=obs["blstats"];g=obs["glyphs"];now=int(b[20]);msg=text(obs["message"]).lower();bag=inventory(obs)
        if self.awaiting:
            if obs["misc"][2]:return 32
            want,reply=self.awaiting.pop(0)
            if want in msg:return reply
            self.awaiting.clear()
        if "sense your surroundings" in msg:
            field.trail.screen(obs,field.return_trip)
            return 27
        if any(obs["misc"]) or int(b[25])&(nh.BL_MASK_SLIME|nh.BL_MASK_STONE|nh.BL_MASK_FOODPOIS|nh.BL_MASK_TERMILL|nh.BL_MASK_HALLU):return None
        if np.any((g>=nh.GLYPH_SWALLOW_OFF)&(g<nh.GLYPH_WARNING_OFF)):return None
        route=field.return_trip
        if route.motion.held_keys:return route.motion._next_prompt(obs)
        if route.cursor_mode or route.terrain_view.stage:return None
        memory=field.trail.terrain.setdefault(level,np.zeros_like(g))
        visible=(g>O)&(g<O+65)
        memory[visible]=g[visible]
        known=set(map(tuple,np.argwhere(memory==O+23))) | field.trail.stairs[level]
        if any((level,q) not in field.trail.false_stairs for q in known):return None
        if self.last:
            lv,old,dest,t=self.last
            if lv==level and old==pos and (t==now or any(z in msg for z in ("too hard","can't move diagonally","in vain","too much to get through"))):
                self.fails[lv,old,dest]+=1
                if self.fails[lv,old,dest]>=3 or "too hard" in msg:self.blocked[lv,old,dest]=now+70
            self.last=None
        y,x=pos;h,w=g.shape
        if level not in self.origin:
            self.origin[level]=pos
            far_y=3 if y>=h//2 else h-3
            near_y=h-4 if y>=h//2 else 4
            far_x=w-5 if x<w//2 else 4
            near_x=4 if x<w//2 else w-5
            if self.style.startswith("side"):
                points=[(far_y,x),(far_y,far_x),(near_y,far_x),(near_y,near_x)]
            elif self.style.startswith("cut"):
                points=[(y,far_x),(far_y,far_x),(far_y,near_x),(near_y,near_x)]
            else:
                points=[(far_y,int((x+far_x)*.5)),(near_y,far_x),(far_y,far_x),(near_y,near_x)]
            self.waypoints[level]=points
            self.leg[level]=0
            self.spent[level]=now
        leg=self.leg[level];goal=self.waypoints[level][leg]
        if distance(pos,goal)<=2 or now-self.spent[level]>150:
            self.leg[level]=(leg+1)%4;self.spent[level]=now
            goal=self.waypoints[level][self.leg[level]]
        walk,diag,dis=route._field(obs,level,pos,memory,bag)
        dy,dx=goal[0]-y,goal[1]-x
        picks=sorted([(-abs(dy),(int(np.sign(dy)),0)),(-abs(dx),(0,int(np.sign(dx))))])
        if self.style=="side-walk":
            dest=[(distance(tuple(p),goal),int(dis[tuple(p)]),tuple(p)) for p in np.argwhere((dis>0)&walk) if distance(tuple(p),goal)<distance(pos,goal)]
            if dest:
                route.visits.setdefault(level,np.zeros_like(g,dtype=np.uint16))
                return route._step(obs,level,pos,memory,bag,min(dest)[2],walk,diag,dis)
        for _,delta in picks:
            if delta==(0,0):continue
            q=y+delta[0],x+delta[1]
            if not(1<=q[0]<h-1 and 1<=q[1]<w-1) or self.blocked.get((level,pos,q),-1)>now:continue
            if int(memory[q]) in (O+32,O+34,O+41,O+54,O+55,O+57):continue
            if int(dis[q])==1:
                self.last=level,pos,q,now
                return ord(DIRECTIONS[delta])
            tool=next((l for l,s in bag if ("pick-axe" in s or "mattock" in s) and ("cursed" not in s.split() or "weapon in hand" in s)),None)
            if tool and q not in route.hard.get(level,set()):
                self.last=level,pos,q,now
                self.awaiting=[("what do you want",tool),("direction",ord(DIRECTIONS[delta]))]
                return int(nh.Command.APPLY)
        return None
