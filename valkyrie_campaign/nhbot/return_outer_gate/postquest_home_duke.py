"""Traverse the observed Asmodeus fortress and pay a demon's quoted price when possible."""
from heapq import heappop,heappush
import re

import numpy as np
from nle import nethack as nh

from .endgame import inventory,position,text
from .tower_route import DIRECTIONS,distance


DESIGN=np.array([list(s) for s in (
"---------------------","|.............|.....|","|.............S.....|",
"|---+------------...|","|.....|.........|-+--","|..---|.........|....",
"|..|..S.........|....","|..|..|.........|....","|..|..|.........|-+--",
"|..|..-----------...|","|..S..........|.....|","---------------------")])
O=nh.GLYPH_CMAP_OFF
ASMO=next(i for i in range(nh.NUMMONS) if nh.permonst(i).mname=='Asmodeus')


class HomeDuke:
    def __init__(self,style):
        self.style=style;self.anchor={};self.paid=set();self.price={};self.gold=[]
        self.prompts=[];self.attempt=None;self.open=set();self.locked=set()
        self.east=set();self.outside=set();self.recent=-100;self.tries={};self.music=-100
        self.east_gate={}
        self.lane={}

    def queue(self,key,*answers):
        self.prompts=list(answers)
        return int(key)

    def detect(self,g,prior,pos,msg):
        y,x=pos
        scene=prior.copy() if prior is not None else np.zeros_like(g)
        v=(g>O)&(g<O+65);scene[v]=g[v]
        downstairs=[tuple(map(int,p)) for p in np.argwhere(scene==O+24) if 12<p[1]<43]
        if not downstairs and not 12<x<43:return None
        candidates=downstairs or [pos]
        for yy,xx in candidates:
            top,left=yy-7,xx-13
            if not (0<=top and top+12<=g.shape[0] and 0<left and left+21<g.shape[1]):continue
            part=scene[top:top+12,left:left+21];wall=(part>O)&(part<=O+11)
            expected=(DESIGN=='|')|(DESIGN=='-')|(DESIGN=='S')
            if np.any(g==ASMO) or 'asmodeus' in msg or (np.count_nonzero(wall&expected)>=7 and
                    np.count_nonzero(wall&~expected)<=1 and np.count_nonzero(wall[9,6:17])+np.count_nonzero(wall[3,6:17])>=5):
                return top,left
        return None

    def key(self,obs,field):
        level,pos=position(obs)
        if level[0]!=1 or not hasattr(field,'observed_trail'):return None
        trail=field.observed_trail;g=obs['glyphs'];b=obs['blstats'];now=int(b[20]);msg=text(obs['message']).lower()
        if level not in self.anchor:
            zone=self.detect(g,trail.terrain.get(level),pos,msg)
            if zone is None:return None
            self.anchor[level]=zone
        top,left=self.anchor[level]
        match=re.search(r'demands\s+(\d+)',msg)
        if match:self.price[level]=int(match[1])
        if self.gold:
            if obs['misc'][2]:return 32
            return self.gold.pop(0)
        if 'how much will you offer' in msg:
            purse=int(b[13]);price=min(purse,self.price.get(level,purse))
            self.gold=list(map(ord,str(price)))+[13]
            return self.gold.pop(0)
        if self.attempt:
            if 'lock it?' in msg and 'unlock it?' not in msg:
                self.locked.discard(self.attempt);self.prompts.clear();return ord('n')
            if 'door is locked' in msg:self.locked.add(self.attempt)
            if any(w in msg for w in ('already open','door opens','crashes open','open doorway','doorway has no door','door is broken')):
                self.open.add(self.attempt);self.locked.discard(self.attempt)
        if self.prompts:
            if obs['misc'][2]:return 32
            want,key=self.prompts.pop(0)
            if any(w in msg for w in want):return key
            self.prompts.clear()
        if any(obs['misc']):return None
        if ('asmodeus' in msg and any(w in msg for w in ('vanishes','hits!','looks very angry','covers you','cold'))) or 'vanishes, laughing' in msg:
            self.paid.add(level)
        bag=inventory(obs);y,x=pos
        sword=next(((l,s) for l,s in bag if 'excalibur' in s),None)
        near=g[max(0,y-1):y+2,max(1,x-1):x+2]
        enemy=np.count_nonzero((near<nh.NUMMONS)|(near==nh.GLYPH_INVIS_OFF))>1
        pick=any(('pick-axe' in s or 'mattock' in s) and 'weapon in hand' in s for _,s in bag)
        new=self.style in ('lower','stride','drill')
        if self.style not in ('sword','corridor','maze','sound','outer','lower','stride','drill') and level not in self.paid and int(b[13])>0 and top<=y<=top+11 and left<=x<=left+20:
            dagger=next((l for l,s in bag if 'elven dagger' in s),None)
            if sword and dagger and 'weapon in hand' in sword[1]:
                return self.queue(nh.Command.WIELD,(('what do you want',),dagger))
        elif sword and 'weapon in hand' not in sword[1] and (not new or not pick or enemy) and not any('weapon in hand' in s and 'cursed' in s.split() for _,s in bag):
            return self.queue(nh.Command.WIELD,(('what do you want',),sword[0]))
        if self.style in ('music','sound','lower','drill') and now-self.music>=(9 if self.style=='drill' else 5):
            square=g[max(0,y-2):y+3,max(1,x-2):x+3]
            if np.count_nonzero((square<nh.NUMMONS)|(square==nh.GLYPH_INVIS_OFF))>=(2 if self.style in ('sound','lower') else 4):
                bugle=next((l for l,s in bag if 'bugle' in s),None)
                if bugle:
                    self.music=now
                    return self.queue(nh.Command.APPLY,(('what do you want',),bugle),(('improvise',),ord('y')))
        route=field.return_trip
        if route.motion.held_keys:return route.motion._next_prompt(obs)
        if route.terrain_view.stage or route.cursor_mode or route.tele_target is not None:return None
        terrain=route.motion.mem.get(level)
        if terrain is None:return None
        v=(g>O)&(g<O+65);terrain[v]=g[v]
        if x>=left+20:self.east.add(level)
        if level in self.east:
            yp=top+6
            for xx in range(left+25,g.shape[1]-2):
                if (O+12<=int(terrain[yp,xx])<=O+16 and 0<int(terrain[yp-1,xx])-O<=11 and
                        0<int(terrain[yp+1,xx])-O<=11 and np.count_nonzero((terrain[yp,xx-5:xx]>O+11)&(terrain[yp,xx-5:xx]<=O+26))>=3):
                    self.east_gate[level]=xx
                    break
            gate=self.east_gate.get(level)
            if (gate is not None and x>gate) or (x>left+27 and 0<int(terrain[y,min(x+1,g.shape[1]-1)])-O<=11 and abs(y-yp)<=1):
                self.outside.add(level)
                if gate is not None:
                    route.tmp_block.setdefault(level,{})[yp,gate]=now+100
            if (x>left+24 and not top+4<y<top+8) or x<left:self.outside.add(level)
            walk,diag,dis=route._field(obs,level,pos,terrain,bag)
            route.visits.setdefault(level,np.zeros_like(g,dtype=np.uint16))
            if self.style in ('corridor','maze','sound','outer','lower','stride','drill'):
                if level not in self.outside:
                    # The three-row passage is enclosed by undiggable walls.
                    # Walking straight across it reaches the real gate at its far end.
                    yp=top+6
                    if x>g.shape[1]-10:
                        candidates=[(y-1,x),(y+1,x),(y-1,x+1),(y+1,x+1),(y,x+1)]
                    else:
                        candidates=[(y,x+1),(y+1,x+1),(y-1,x+1),(y+1,x),(y-1,x)]
                    seen=[]
                    for q in candidates:
                        if not(0<q[0]<g.shape[0]-1 and 0<q[1]<g.shape[1]-1):continue
                        mark=int(terrain[q])-O
                        if q[1]<g.shape[1]-9 and not yp-1<=q[0]<=yp+1:continue
                        if mark in (15,16):
                            if q[0]!=y and q[1]!=x:continue
                            if self.attempt==(level,q) and (level,q) in self.locked:
                                door=next((l for l,s in bag if re.search(r'\bkey\b|lock pick',s)),None)
                                if door:return self.queue(nh.Command.APPLY,(('what do you want',),door),(('direction',),ord(DIRECTIONS[q[0]-y,q[1]-x])),(('unlock','pick its lock'),ord('y')))
                            self.attempt=level,q
                            return self.queue(nh.Command.OPEN,(('direction','which door'),ord(DIRECTIONS[q[0]-y,q[1]-x])))
                        if mark in (52,53,54,55,57) or int(g[q])==nh.GLYPH_OBJ_OFF+447:continue
                        if not walk[q] and not (int(g[q])==O and q[1]>=x and abs(q[0]-yp)<=1):continue
                        occupied=int(g[q])<nh.NUMMONS or int(g[q])==nh.GLYPH_INVIS_OFF
                        seen.append((5*(q[1]-x)-3*int(occupied)-abs(q[0]-yp)-.5*min(12,trail.visits[level,q]),q))
                    if seen:
                        _,q=max(seen)
                        return ord(DIRECTIONS[q[0]-y,q[1]-x])
                else:
                    # Both wings of the fortress have indestructible solid walls.
                    immovable=route.hard.setdefault(level,set())
                    immovable.update((top+dy,left+dx) for dy,dx in np.argwhere((DESIGN=='|')|(DESIGN=='-')))
                    for p in np.argwhere(np.isin(terrain,[O+52,O+53,O+54,O+55,O+57])):
                        route.tmp_block.setdefault(level,{})[tuple(map(int,p))]=now+6
                    if new:
                        h=route.tmp_block.setdefault(level,{})
                        for py in range(top,top+12):
                            for px in range(left,left+21):h[py,px]=now+50
                        if gate is not None:
                            for py in range(yp-1,yp+2):
                                for px in range(left+21,gate+1):h[py,px]=now+50
                        walk,diag,dis=route._field(obs,level,pos,terrain,bag)
            actual=trail.terrain.get(level)
            stairs=[p for p in trail.stairs[level] if p[1]<12 and (self.style not in ('corridor','maze','sound','outer','lower','stride','drill') or
                    actual is not None and int(actual[p])==O+23)]
            if stairs:goals=stairs
            elif level in self.outside:
                if x<8:return None
                if new and x>left:
                    if level not in self.lane:
                        self.lane[level]=min((max(2,top-2),min(g.shape[0]-2,top+13)),key=lambda py:abs(py-y))
                    goals=[(self.lane[level],max(2,left-2))]
                elif self.style in ('corridor','maze','sound','outer') and x>left and top<=y<=top+11:
                    goals=[(max(2,top-2),x),(min(g.shape[0]-2,top+13),x)]
                else:goals=[(yp,4) for yp in range(3,g.shape[0]-1,2)]
            else:
                if x>=g.shape[1]-10:
                    goals=[(top+2,g.shape[1]-7),(top+10,g.shape[1]-7)]
                else:goals=[(top+6,g.shape[1]-7)]
            target=min(goals,key=lambda q:int(dis[q]) if dis[q]>=0 else 100+distance(q,pos))
            if target==pos:return ord('<') if stairs else None
            if dis[target]>=0:return route._step(obs,level,pos,terrain,bag,target,walk,diag,dis)
            return route._through_walls(obs,level,pos,[target],terrain,bag,walk)
        costs=np.full(g.shape,225,dtype=np.int16)
        part=costs[top:top+12,left:left+21]
        if part.shape!=DESIGN.shape:return None
        part[DESIGN=='.']=2
        gates={(top+yp,left+xp) for yp,xp in np.argwhere((DESIGN=='+')|(DESIGN=='S'))}
        for p in gates:costs[p]=4
        occupied=(g<nh.NUMMONS)|(g==nh.GLYPH_INVIS_OFF)|((g>=nh.GLYPH_WARNING_OFF+2)&(g<nh.GLYPH_WARNING_OFF+6))
        occupied[pos]=False;costs+=occupied*(18 if self.style=='race' else 9)
        goals={(top+5,left+20),(top+6,left+20),(top+7,left+20)}
        prev={pos:None};heap=[(0,pos)];best={pos:0};dest=None
        while heap:
            c,p=heappop(heap)
            if c!=best[p]:continue
            if p in goals:
                while prev[p] is not None and prev[p]!=pos:p=prev[p]
                dest=p;break
            for dy,dx in DIRECTIONS:
                q=p[0]+dy,p[1]+dx
                if not (0<=q[0]<g.shape[0] and 0<q[1]<g.shape[1]) or costs[q]>=225:continue
                if dy and dx and (p in gates or q in gates or costs[p[0],q[1]]>=225 and costs[q[0],p[1]]>=225):continue
                nc=c+int(costs[q])
                if nc<best.get(q,100000):
                    best[q]=nc;prev[q]=p;heappush(heap,(nc,q))
        if dest is None or dest==pos:return None
        key=ord(DIRECTIONS[dest[0]-y,dest[1]-x])
        if dest in gates and (level,dest) not in self.open and not occupied[dest]:
            mark=int(terrain[dest])-O
            if mark in (15,16):
                self.attempt=level,dest
                if (level,dest) in self.locked:
                    tool=next((l for l,s in bag if re.search(r'\bkey\b|lock pick',s)),None)
                    if tool:return self.queue(nh.Command.APPLY,(('what do you want',),tool),(('direction',),key),(('unlock','pick its lock'),ord('y')))
                    return self.queue(nh.Command.KICK,(('direction',),key))
                return self.queue(nh.Command.OPEN,(('direction','which door'),key))
            if mark not in (12,13,14,19,20,21,22) and int(g[dest])>=O:
                self.attempt=level,dest
                self.tries[level,dest]=self.tries.get((level,dest),0)+1
                if self.style=='race' and self.tries[level,dest]%3==0:return self.queue(nh.Command.KICK,(('direction',),key))
                return int(nh.Command.SEARCH)
        return key
