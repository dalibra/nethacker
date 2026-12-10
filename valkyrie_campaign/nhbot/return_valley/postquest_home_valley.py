"""Return through the three Valley doors to the Castle branch stair."""
from heapq import heappop, heappush
import re

import numpy as np
from nle import nethack as nh

from .. import valley
from .endgame import inventory,position,text
from .tower_route import DIRECTIONS,distance


O=nh.GLYPH_CMAP_OFF
DOORS={d for d,_ in valley.DOORS}


class HomeValley:
    def __init__(self,style):
        self.style=style
        self.prompts=[]
        self.attempt=None
        self.opened=set()
        self.locked=set()
        self.blocked={}
        self.visited={}
        self.wand_used=set()
        self.last_music=-100
        self.last=None
        self.empiric_enemies={}
        self.searches={}
        self.eating=None
        self.horn_on_entry=False
        self.empty=set()
        self.last_wand=None

    def queue(self,key,*answers):
        self.prompts=list(answers)
        return int(key)

    def key(self,obs,field):
        level,pos=position(obs)
        if level!=(1,1) or not hasattr(field,'observed_trail'):return None
        g=obs['glyphs'];b=obs['blstats'];now=int(b[20]);msg=text(obs['message']).lower()
        active=self.style in ('blade','hammer','quiet','scout','lance','shade')
        if self.last_wand and 'nothing happens' in msg:
            self.empty.add(self.last_wand)
            self.last_wand=None
        if self.attempt:
            if self.last and pos==self.last[0] and ('bashing monsters' in msg or 'you miss ' in msg and 'ghost' in msg):
                self.empiric_enemies[self.last[1]]=now+3
            if 'door is locked' in msg:self.locked.add(self.attempt)
            if 'unlock it?' not in msg and 'lock it?' in msg:
                self.locked.discard(self.attempt);self.prompts.clear();return ord('n')
            if 'succeed in unlocking' in msg:self.locked.discard(self.attempt)
            if any(w in msg for w in ('already open','door opens','doorway has no door','cannot lock an open','crashes open','break through a secret door','break through the door','door splinters','door is broken')):
                self.opened.add(self.attempt)
        if self.last:
            start,q=self.last
            if pos==start and 'really attack' in msg:
                self.blocked[q]=now+12;return ord('n')
            if pos==start and any(w in msg for w in ('cannot move diagonally',"can't move diagonally","it's solid stone","bump into a wall",'boulder in vain','cannot move the boulder')):
                self.blocked[q]=now+18
        if self.prompts:
            if obs['misc'][2]:return 32
            want,key=self.prompts.pop(0)
            if any(w in msg for w in want):return key
            self.prompts.clear()
        if self.eating is not None:
            if obs['misc'][2]:return 32
            if 'eat' in msg and '[yn' in msg:return ord('n')
            if 'what do you want to eat' in msg:
                letter=self.eating;self.eating=None;return letter
            self.eating=None
        if any(obs['misc']):return None
        bag=inventory(obs)
        if not any('amulet of yendor' in s for _,s in bag):return None
        if active and int(b[21])>=2:
            ration=next((l for l,s in bag if any(w in s for w in ('k-ration','food ration','c-ration','lembas','tripe ration'))),None)
            if ration:self.eating=ration;return int(nh.Command.EAT)
        if np.any((g>=nh.GLYPH_SWALLOW_OFF)&(g<nh.GLYPH_WARNING_OFF)):return None
        if pos==valley.UP_STAIRS:return ord('<')
        self.visited[pos]=self.visited.get(pos,0)+1
        floor=valley.floor_mask(g.shape)
        memo=field.observed_trail.terrain.get(level)
        if memo is None:memo=np.zeros_like(g)
        known=(g>O)&(g<O+65);memo[known]=g[known]
        floor[(memo>O)&(memo<=O+11)]=False
        for q in DOORS:floor[q]=True
        floor[pos]=True
        for q,t in self.blocked.items():
            if t>now:floor[q]=False
        near=[]
        for dy,dx in DIRECTIONS:
            y,x=pos[0]+dy,pos[1]+dx
            if 0<=y<g.shape[0] and 0<=x<g.shape[1]:
                m=int(g[y,x])
                if m<nh.NUMMONS or m==nh.GLYPH_INVIS_OFF:near.append((y,x))
        if self.style=='scout' and not self.horn_on_entry and near:
            self.horn_on_entry=True
            horn=next((l for l,s in bag if 'bugle' in s),None)
            if horn:self.last_music=now;return self.queue(nh.Command.APPLY,(('what do you want',),horn),(('improvise',),ord('y')))
        if self.style in ('horn','swift','scout','shade') and len(near)>=2 and now-self.last_music>=(9 if self.style in ('horn','scout') else 22):
            horn=next((l for l,s in bag if 'bugle' in s or 'tooled horn' in s),None)
            if horn:
                self.last_music=now
                return self.queue(nh.Command.APPLY,(('what do you want',),horn),(('improvise',),ord('y')))
        squad=(g<nh.NUMMONS)|(g==nh.GLYPH_INVIS_OFF)|((g>=nh.GLYPH_WARNING_OFF+2)&(g<nh.GLYPH_WARNING_OFF+6))
        crowd_weight=10 if self.style=='swift' else 6 if self.style=='horn' else 3
        costs=np.where(squad,2+crowd_weight,2)
        for q,count in self.visited.items():costs[q]+=min(8,count//3)
        costs[np.isin(memo,[O+52,O+53,O+55,O+57])]+=14
        heap=[(0,pos)];previous={pos:None};best={pos:0};goal=valley.UP_STAIRS
        target=None
        while heap:
            c,p=heappop(heap)
            if c!=best[p]:continue
            if p==goal:
                while previous[p]!=pos:p=previous[p]
                target=p;break
            for dy,dx in DIRECTIONS:
                q=(p[0]+dy,p[1]+dx)
                if not(0<=q[0]<g.shape[0] and 0<q[1]<g.shape[1]) or not floor[q]:continue
                if dy and dx and (p in DOORS or q in DOORS or not floor[p[0],q[1]] and not floor[q[0],p[1]]):continue
                n=c+int(costs[q])
                if n>=best.get(q,100000):continue
                best[q]=n;previous[q]=p;heappush(heap,(n,q))
        if target is None:
            return None
        dy,dx=target[0]-pos[0],target[1]-pos[1];label=ord(DIRECTIONS[dy,dx])
        self.last=pos,target
        sword=next(((l,s) for l,s in bag if 'excalibur' in s),None)
        if active and sword and 'weapon in hand' not in sword[1]:
            return self.queue(nh.Command.WIELD,(('what do you want',),sword[0]))
        if active and (target in near or self.empiric_enemies.get(target,-1)>=now):
            return label
        if target in DOORS and target not in self.opened:
            self.attempt=target
            code=int(memo[target])-O
            if code in (12,13,14,19,20,21,22):
                self.opened.add(target)
            else:
                if active:
                    if code not in (15,16):
                        attempts=self.searches.get(target,0)
                        self.searches[target]=attempts+1
                        if attempts<20 or self.style!='lance':
                            return int(nh.Command.SEARCH)
                    if self.style in ('hammer','lance','shade') and code in (15,16):
                        return self.queue(nh.Command.KICK,(('direction',),label))
                digging=next((l for l,s in bag if 'wand of digging' in s and '(0:0)' not in s),None)
                pick=next((l for l,s in bag if ('pick-axe' in s or 'mattock' in s)),None)
                if self.style=='swift' and digging and target not in self.wand_used:
                    self.wand_used.add(target)
                    return self.queue(nh.Command.ZAP,(('what do you want',),digging),(('direction',),label))
                if (code not in (15,16) or self.style=='pick') and pick:
                    return self.queue(nh.Command.APPLY,(('what do you want',),pick),(('direction',),label))
                if code not in (15,16):return int(nh.Command.SEARCH)
                if target in self.locked:
                    tool=next((l for l,s in bag if re.search(r'\bkey\b|lock pick',s)),None)
                    if tool:
                        return self.queue(nh.Command.APPLY,(('what do you want',),tool),(('direction',),label),(('unlock','pick its lock'),ord('y')))
                    return self.queue(nh.Command.KICK,(('direction',),label))
                return self.queue(nh.Command.OPEN,(('direction','which door'),label))
        sword=next(((l,s) for l,s in bag if 'excalibur' in s),None)
        if sword and 'weapon in hand' not in sword[1] and (near or not any(distance(pos,q)<=3 for q in DOORS if q not in self.opened)):
            return self.queue(nh.Command.WIELD,(('what do you want',),sword[0]))
        return label
