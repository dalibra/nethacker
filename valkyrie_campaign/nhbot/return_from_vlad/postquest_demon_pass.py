"""Recognize Baalzebub's gatehouse and search for the actual secret doors along its fixed corridors."""
from heapq import heappop,heappush
import re

import numpy as np
from nle import nethack as nh

from .endgame import inventory,position,text
from .postquest_sanctum import BIRDS,petrifier
from .tower_route import DIRECTIONS,distance


PLAN=(
"-------------------------------------------------",
"|                   ----               ----      ",
"|          ----     |     -----------  |         ",
"| ------      |  ---------|.........|--P         ",
"| F....|  -------|...........--------------      ",
"---....|--|..................S............|----  ",
"+...--....S..----------------|............S...|  ",
"---....|--|..................S............|----  ",
"| F....|  -------|...........-----S--------      ",
"| ------      |  ---------|.........|--P         ",
"|          ----     |     -----------  |         ",
"|                   ----               ----      ",
"-------------------------------------------------")
O=nh.GLYPH_CMAP_OFF
MAP=np.array([list(row) for row in PLAN])
PRINCE=next(i for i in range(nh.NUMMONS) if nh.permonst(i).mname=='Baalzebub')
YEE=next(i for i in range(nh.NUMMONS) if nh.permonst(i).mname=='Yeenoghu')


class DemonPass:
    def __init__(self,style):
        self.style=style
        self.known={}
        self.angered=set()
        self.prompts=[]
        self.gold=[]
        self.tries={}
        self.attempt=None
        self.last_trial={}
        self.open=set()
        self.locked=set()
        self.refresh={}
        self.chased={}
        self.music=-100
        self.price={}

    def queue(self,cmd,*answers):
        self.prompts=list(answers)
        return int(cmd)

    def placement(self,g,pos):
        y,x=pos
        if x<g.shape[1]*.68:return None
        for yy in range(y-1,y+2):
            for xx in range(x-3,x+2):
                if not(2<=yy<g.shape[0]-2 and 1<=xx<g.shape[1]-5):continue
                wall=(g[[yy-1,yy+1],xx:xx+5]>O)&(g[[yy-1,yy+1],xx:xx+5]<=O+11)
                if np.count_nonzero(wall)>=9 and (yy==y and xx<x<xx+4):
                    return yy-6,xx-42
        return None

    def key(self,obs,field):
        level,pos=position(obs)
        if level[0]!=1:return None
        g=obs['glyphs'];b=obs['blstats'];now=int(b[20]);msg=text(obs['message']).lower()
        if level not in self.known:
            place=self.placement(g,pos)
            if place is None and hasattr(field,'observed_trail'):
                prior=field.observed_trail.terrain.get(level)
                if prior is not None:
                    for p in np.argwhere(prior==O+24):
                        yy,xx=map(int,p)
                        if 2<=yy<g.shape[0]-2 and g.shape[1]*.72<xx<g.shape[1]-3:
                            sides=prior[[yy-1,yy+1],xx-2:xx+3]
                            if np.count_nonzero((sides>O)&(sides<=O+11))>=8:
                                place=yy-6,xx-44;break
            if place is None:return None
            self.known[level]=place
        top,left=self.known[level]
        demand=re.search(r'demands\s+(\d+)\s+',msg)
        if demand:self.price[level]=int(demand[1])
        if self.gold:
            if obs['misc'][2]:return 32
            return self.gold.pop(0)
        if 'how much will you offer' in msg or 'how much money do you offer' in msg:
            purse=int(b[13])
            price=(self.price.get(level,max(1,(purse*3+4)//5)) if self.style=='purse-fair' else purse)
            self.gold=list(map(ord,str(min(purse,price))))+[13]
            return self.gold.pop(0)
        if self.attempt and 'lock it?' in msg and 'unlock it?' not in msg:
            self.locked.discard(self.attempt)
            self.prompts.clear()
            return ord('n')
        if self.prompts:
            if obs['misc'][2]:return 32
            want,answer=self.prompts.pop(0)
            if any(w in msg for w in want):return answer
            self.prompts.clear()
        if self.attempt:
            lev,p=self.attempt
            if lev==level:
                if any(w in msg for w in ('already open','door opens','crashes open','doorway has no door','splinters','breaks open','open door')):
                    self.open.add((lev,p))
                if 'you succeed in unlocking' in msg or 'is unlocked' in msg:
                    self.locked.discard((lev,p))
                elif 'door is locked' in msg or 'seems to be locked' in msg:
                    self.locked.add((lev,p))
        if any(obs['misc']):return None
        if 'baalzebub' in msg and any(w in msg for w in ('bites','attacks','hits','looks very angry')):self.angered.add(level)
        if any(w in msg for w in ('vanishes, laughing','vanishes, satisfied','vanishes with','lets you pass')):self.angered.add(level)
        bag=inventory(obs)
        if self.style.startswith('purse') and level not in self.angered and pos[1]>left+27 and int(b[13])>0:
            excal=next(((l,s) for l,s in bag if 'excalibur' in s),None)
            other=next((l for l,s in bag if 'elven dagger' in s),None)
            if excal and other and 'weapon in hand' in excal[1]:
                return self.queue(nh.Command.WIELD,(('what do you want',),other))
        elif not any(('excalibur' in s or petrifier(s)) and 'weapon in hand' in s for _,s in bag):
            sword=next((l for l,s in bag if 'excalibur' in s),None)
            if sword and not any('weapon in hand' in s and 'cursed' in s.split() for _,s in bag):
                return self.queue(nh.Command.WIELD,(('what do you want',),sword))
        route=field.return_trip
        if self.style in ('purse-bird','purse-music') and (level in self.angered or not int(b[13]) or pos[1]<left+29):
            if hasattr(field,'home_stone'):
                answer=field.home_stone.key(obs,field)
                if answer is not None:return answer
            if self.style=='purse-bird' and not any(petrifier(s) for _,s in bag):
                live=[tuple(map(int,p)) for p in np.argwhere(np.isin(g,tuple(BIRDS)))]
                gloves=any(('gloves' in s or 'gauntlets' in s) and 'being worn' in s for _,s in bag)
                if gloves and live:
                    p=min(live,key=lambda q:distance(q,pos))
                    if distance(p,pos)<=1:return ord(DIRECTIONS[p[0]-pos[0],p[1]-pos[1]])
                    terra=route.motion.mem.get(level)
                    if terra is not None and distance(p,pos)<=4:
                        walk,diag,d=route._field(obs,level,pos,terra,bag)
                        route.visits.setdefault(level,np.zeros_like(g,dtype=np.uint16))
                        if 0<d[p]<=6:return route._step(obs,level,pos,terra,bag,p,walk,diag,d)
            if self.style=='purse-music' and now-self.music>=5:
                y,x=pos;h=g[max(0,y-3):y+4,max(1,x-3):x+4]
                if np.count_nonzero((h<nh.NUMMONS)|(h==nh.GLYPH_INVIS_OFF))>=3:
                    bugle=next((l for l,s in bag if 'bugle' in s or 'tooled horn' in s),None)
                    if bugle:
                        self.music=now
                        return self.queue(nh.Command.APPLY,(('what do you want',),bugle),(('improvise',),ord('y')))
        if route.motion.held_keys:return route.motion._next_prompt(obs)
        if route.terrain_view.stage or route.cursor_mode or route.tele_target is not None:return None
        terrain=route.motion.mem.get(level)
        if terrain is None:return None
        visible=(g>O)&(g<O+65);terrain[visible]=g[visible]
        y,x=pos
        if x<left:
            available=[tuple(map(int,p)) for p in np.argwhere(terrain==O+23) if p[1]<left]
            if available:
                goals=available
            elif x>13:
                goals=[(yy,7) for yy in range(3,g.shape[0]-1,2)]
            else:return None
            walk,diag,dis=route._field(obs,level,pos,terrain,bag);route.visits.setdefault(level,np.zeros_like(g,dtype=np.uint16))
            dest=min(goals,key=lambda p:int(dis[p]) if dis[p]>=0 else 90+distance(p,pos))
            if pos==dest:return ord('<') if available else None
            if dis[dest]>=0:return route._step(obs,level,pos,terrain,bag,dest,walk,diag,dis)
            return route._through_walls(obs,level,pos,[dest],terrain,bag,walk)
        gates={(top+i,left+j) for i,j in ((6,42),(5,29),(7,29),(6,10),(6,0))}
        inside=np.full(g.shape,250,dtype=np.int16)
        part=inside[top:top+MAP.shape[0],left:left+MAP.shape[1]]
        if part.shape!=MAP.shape:return None
        part[MAP=='.']=2
        for gate in gates:inside[gate]=3
        inside[top+6,left-1]=2
        known_walls=(terrain>O)&(terrain<=O+11)
        for yp,xp in np.argwhere(known_walls):
            p=int(yp),int(xp)
            if p not in gates:inside[p]=250
        inside[(terrain>=O+12)&(terrain<=O+26)&(inside<250)]=2
        # Give the two possible central gates equal initial consideration.
        for gate in ((top+5,left+29),(top+7,left+29)):
            if self.tries.get((level,gate),0)>=5 and now-self.last_trial.get((level,gate),-100)<15:
                inside[gate]+=26
        occupied=(g<nh.NUMMONS)|(g==nh.GLYPH_INVIS_OFF)|((g>=nh.GLYPH_WARNING_OFF+2)&(g<nh.GLYPH_WARNING_OFF+6))
        occupied[pos]=False;inside+=occupied*(20 if self.style=='dash' else 10)
        heap=[(0,pos)];prev={pos:None};best={pos:0};goal=top+6,left-1
        dest=None
        while heap:
            cost,p=heappop(heap)
            if cost!=best[p]:continue
            if p==goal:
                while prev[p] is not None and prev[p]!=pos:p=prev[p]
                dest=p;break
            for dy,dx in DIRECTIONS:
                q=p[0]+dy,p[1]+dx
                if not(0<=q[0]<g.shape[0] and 0<q[1]<g.shape[1]):continue
                if inside[q]>=250:continue
                if dy and dx and (p in gates or q in gates or
                                 inside[q[0],p[1]]>=250 and inside[p[0],q[1]]>=250):continue
                new=cost+int(inside[q])
                if new<best.get(q,100000):
                    best[q]=new;prev[q]=p;heappush(heap,(new,q))
        if dest is None or dest==pos:return None
        delta=dest[0]-y,dest[1]-x
        key=ord(DIRECTIONS[delta])
        if dest in gates and not occupied[dest] and (level,dest) not in self.open:
            mark=int(terrain[dest])-O
            if mark in (15,16):
                self.attempt=level,dest
                if (level,dest) in self.locked:
                    opener=next((l for l,s in bag if re.search(r'\bkey\b|lock pick',s)),None)
                    if opener:
                        return self.queue(nh.Command.APPLY,(('what do you want',),opener),(('direction','which door'),key),(('unlock','pick its lock'),ord('y')))
                    return self.queue(nh.Command.KICK,(('direction','which door'),key))
                return self.queue(nh.Command.OPEN,(('direction','which door'),key))
            if mark not in (12,13,14,19,20,21,22) and int(g[dest])>=O:
                self.attempt=level,dest;self.tries[level,dest]=self.tries.get((level,dest),0)+1;self.last_trial[level,dest]=now
                if self.style=='bash' and self.tries[level,dest]%3==0:
                    return self.queue(nh.Command.KICK,(('direction',),key))
                return int(nh.Command.SEARCH)
        return key
