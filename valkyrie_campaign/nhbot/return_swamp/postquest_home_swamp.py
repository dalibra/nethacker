"""Use the water-walking boots from Vlad's tower to cross the observed swamp of Juiblex."""
from collections import defaultdict

import numpy as np
from nle import nethack as nh

from .endgame import inventory,position,text
from .tower_route import DIRECTIONS,distance


O=nh.GLYPH_CMAP_OFF
NAMES={i:nh.permonst(i).mname.lower() for i in range(nh.NUMMONS)}
EELS={i for i,n in NAMES.items() if any(s in n for s in ('eel','kraken','piranha'))}
PRESSING={i for i,n in NAMES.items() if any(s in n for s in ('minotaur','slime','flayer','wizard','lich','jabberwock','marilith','pit fiend','vortex','worm'))}
JU=next(i for i,n in NAMES.items() if n=='juiblex')


class HomeSwamp:
    def __init__(self,style):
        self.style=style;self.recognized=set();self.pending=[]
        self.last=None;self.obstructed={};self.visits=defaultdict(int)
        self.chart={};self.music=-100;self.target={};self.watched={}

    def queue(self,key,*answers):
        self.pending=list(answers)
        return int(key)

    def key(self,obs,field):
        level,pos=position(obs)
        if level[0]!=1 or level==field.tower.sanctum or not hasattr(field,'observed_trail'):return None
        g=obs['glyphs'];b=obs['blstats'];msg=text(obs['message']).lower();now=int(b[20]);y,x=pos
        trail=field.observed_trail;memo=trail.terrain.get(level)
        if level not in self.recognized:
            origin=memo if memo is not None else g
            water=np.isin(origin,[O+32,O+41])
            if not np.any(g==JU) and ('juiblex' not in msg) and (np.count_nonzero(water)<20 or
                    np.count_nonzero(water)<.28*np.count_nonzero((origin>O)&(origin<O+65))):return None
            self.recognized.add(level)
        if self.pending:
            if obs['misc'][2]:return 32
            words,k=self.pending.pop(0)
            if any(w in msg for w in words):return k
            self.pending.clear()
        if self.last:
            previous,nxt,when=self.last
            if previous==pos and now-when<=2 and any(w in msg for w in ("it's solid stone",'cannot move diagonally','cannot move the boulder','boulder in vain','bump into a wall','really attack')):
                self.obstructed[level,nxt]=now+45
                if 'really attack' in msg:return ord('n')
        if any(obs['misc']):return None
        if not any('amulet of yendor' in s for _,s in inventory(obs)):return None
        if np.any((g>=nh.GLYPH_SWALLOW_OFF)&(g<nh.GLYPH_WARNING_OFF)):return None
        bag=inventory(obs)
        water_boot=next(((l,s) for l,s in bag if 'water walking' in s or 'named vlad shoes' in s),None)
        air=bool(int(b[25])&(nh.BL_MASK_FLY|nh.BL_MASK_LEV))
        safe=air or water_boot and 'being worn' in water_boot[1]
        if not safe and water_boot:
            worn=next(((l,s) for l,s in bag if 'being worn' in s and ('boots' in s or 'shoes' in s)),None)
            if worn and 'cursed' not in worn[1].split():
                return self.queue(nh.Command.TAKEOFF,(('what do you want',),worn[0]))
            if not worn:return self.queue(nh.Command.WEAR,(('what do you want',),water_boot[0]))
        if not safe:return None
        if memo is None:memo=np.zeros_like(g)
        known=(g>O)&(g<O+65);memo[known]=g[known]
        stairs=[p for p in trail.stairs[level] if (level,p) not in trail.false_stairs and int(memo[p])==O+23]
        stairs.extend(tuple(map(int,p)) for p in np.argwhere(g==O+23))
        if pos in stairs:return ord('<')
        hostile=[]
        for p in np.argwhere((g<nh.NUMMONS)|(g==nh.GLYPH_INVIS_OFF)|((g>=nh.GLYPH_WARNING_OFF+2)&(g<nh.GLYPH_WARNING_OFF+6))):
            p=tuple(map(int,p));m=int(g[p])
            if p!=pos and distance(p,pos)<=7:
                hostile.append((p,m))
        if self.style in ('sound','shore') and now-self.music>=(7 if self.style=='sound' else 12) and any(distance(p,pos)<=2 and (m in PRESSING or m in EELS) for p,m in hostile):
            bugle=next((l for l,s in bag if 'bugle' in s or 'tooled horn' in s),None)
            if bugle:
                self.music=now
                return self.queue(nh.Command.APPLY,(('what do you want',),bugle),(('improvise',),ord('y')))
        for p in list(self.watched):
            if self.watched[p]<now:self.watched.pop(p,None)
        self.visits[level,pos]+=1
        goal=None
        if int(b[25])&nh.BL_MASK_SLIME:
            fires=[tuple(map(int,p)) for p in np.argwhere(memo==O+51)]
            if fires:goal=min(fires,key=lambda p:distance(p,pos))
        if goal is None and stairs:goal=min(stairs,key=lambda p:distance(p,pos))
        if goal is None:
            # The fixed entry in the western swamp is opposite the eastern stair-placement region.
            if x<g.shape[1]-12:
                gy=4 if self.style=='shore' else 15 if self.style=='low' else 10
                goal=gy,g.shape[1]-6
            else:
                old=self.target.get(level)
                if old is None or distance(pos,old)<=2 or self.watched.get((level,old),-1)>now:
                    if old is not None:self.watched[level,old]=now+50
                    prospects=[(gy,gx) for gy in (3,8,13,18) for gx in (g.shape[1]-9,g.shape[1]-4)
                               if self.watched.get((level,(gy,gx)),-1)<=now]
                    if not prospects:prospects=[(3,g.shape[1]-6),(17,g.shape[1]-6)]
                    def exposure(p):
                        yy,xx=p
                        area=memo[max(0,yy-5):yy+7,max(1,xx-9):xx+11]
                        return np.count_nonzero(area==0)/(area.size or 1)*35-0.5*distance(pos,p)
                    old=max(prospects,key=exposure);self.target[level]=old
                goal=old
        choices=[]
        def risk(q):
            score=0
            for p,m in hostile:
                d=distance(q,p)
                if d==0:score+=40
                elif m in EELS:score+=7*max(0,4-d)
                elif m in PRESSING or m==nh.GLYPH_INVIS_OFF:score+=3*max(0,3-d)
                else:score+=max(0,2-d)
            return score
        r=risk(pos)
        for (dy,dx),label in DIRECTIONS.items():
            p=y+dy,x+dx
            if not (1<=p[0]<g.shape[0]-1 and 0<p[1]<g.shape[1]-1) or self.obstructed.get((level,p),-1)>now:continue
            code=int(memo[p])-O
            if code in (1,2,3,4,5,6,7,8,9,10,11,15,16,17,18,34,53,54,55,57) or int(g[p])==nh.GLYPH_OBJ_OFF+447:continue
            movement=2.5*(abs(y-goal[0])+abs(x-goal[1])-abs(p[0]-goal[0])-abs(p[1]-goal[1]))
            if x<g.shape[1]-12:movement+=3*dx
            score=movement+(r-risk(p))*(.6 if self.style=='speed' else 1.2)-.65*min(12,self.visits[level,p])
            if code in (32,41) and self.style=='shore':score-=1
            if p==goal:score+=25
            choices.append((score,label,p))
        if choices:
            _,label,p=max(choices);self.last=pos,p,now
            return ord(label)
        return None
