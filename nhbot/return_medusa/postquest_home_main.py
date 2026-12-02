"""Restore armor removed by seduction and cross the recognized Medusa islands on the ascent."""
from heapq import heappop,heappush
import re

import numpy as np
from nle import nethack as nh

from .. import medusa_maps as islands
from .endgame import inventory,position,text
from .tower_route import DIRECTIONS,distance


O=nh.GLYPH_CMAP_OFF
NAMES={i:nh.permonst(i).mname.lower() for i in range(nh.NUMMONS)}
SEA={m for m,n in NAMES.items() if any(w in n for w in ('shark','eel','kraken','piranha'))}
HEAVY={m for m,n in NAMES.items() if any(w in n for w in ('wizard of yendor','minotaur','owlbear','balrog','giant','jabberwock','pit fiend','lich','flayer'))}


class HomeMain:
    def __init__(self,style):
        self.style=style
        self.variants={};self.checked={};self.pending=[];self.opened=set();self.locked=set()
        self.last=None;self.door=None;self.blocked={};self.visits={};self.fail={}
        self.prayed=-1000;self.music=-100;self.last_armor=None;self.attack=None
        self.meal=None;self.tin=None;self.last_tin=-100;self.fast=False

    def queue(self,key,*answers):
        self.pending=list(answers)
        return int(key)

    def detect(self,level,memo,pos):
        if not 20<=level[1]<=29 or memo is None:return None
        water=[tuple(map(int,p)) for p in np.argwhere(np.isin(memo,[O+32,O+41]))]
        walls=[tuple(map(int,p)) for p in np.argwhere((memo>O)&(memo<=O+11))]
        stairs=[tuple(map(int,p)) for p in np.argwhere(memo==O+24)]
        if len(walls)+len(water)<12:return None
        # The first two layouts have a fixed downstairs in the building with Medusa.
        fixed={'medusa-1':(11,38),'medusa-2':(11,70)}
        best=None
        for name in islands.MAPS:
            sampled=0;errors=0
            for q in water:
                sampled+=1;errors+=islands.char_at(name,*q)!='}'
            for q in walls:
                sampled+=1;errors+=islands.char_at(name,*q) not in '-|STF'
            anchor=fixed.get(name)
            if anchor and (pos==anchor or anchor in stairs):
                sampled+=18
            elif anchor and stairs:
                errors+=12
            if best is None or errors/max(1,sampled)<best[0]:best=(errors/max(1,sampled),name)
        if best[0]<.10 and (len(water)>=4 or any(q in stairs or q==pos for q in fixed.values())):return best[1]
        return None

    def key(self,obs,field):
        level,pos=position(obs)
        if level[0]!=0 or int(obs['blstats'][12])<=0 or not hasattr(field,'observed_trail'):return None
        b=obs['blstats'];g=obs['glyphs'];msg=text(obs['message']).lower();now=int(b[20])
        if self.last:
            lev,start,q=self.last
            if lev==level and pos==start:
                if 'really attack' in msg:
                    self.blocked[level,q]=now+15;return ord('n')
                if any(w in msg for w in ("it's solid stone","can't move diagonally",'cannot move diagonally','boulder in vain','bump into a wall')):
                    self.blocked[level,q]=now+35
        if self.door:
            if 'door is locked' in msg:self.locked.add(self.door)
            if 'lock it?' in msg and 'unlock it?' not in msg:
                self.locked.discard(self.door);self.pending.clear();return ord('n')
            if 'succeed in unlocking' in msg:self.locked.discard(self.door)
            if any(w in msg for w in ('already open','door opens','crashes open','break through a secret door','break through the door','doorway has no door','cannot lock an open door','door is broken','door splinters','through thin air')):
                self.opened.add(self.door)
        if self.pending:
            if obs['misc'][2]:return 32
            want,key=self.pending.pop(0)
            if any(w in msg for w in want):return key
            self.pending.clear()
        if self.meal is not None:
            if obs['misc'][2]:return 32
            if 'eat' in msg and '[yn' in msg:return ord('n')
            if 'what do you want to eat' in msg:
                l=self.meal;self.meal=None;return l
            self.meal=None
        if self.tin is not None:
            if 'eat' in msg and '[yn' in msg:
                self.tin=None;self.last_tin=now
                return ord('n' if any(w in msg for w in ('green slime','cockatrice','chickatrice','medusa','yellow mold')) else 'y')
            if 'stop opening the tin' in msg or now-self.tin>40:self.tin=None;self.last_tin=now
        if self.last_armor and any(w in msg for w in ('cannot wear',"can't wear",'already wearing','are wearing a cloak','is in the way','cannot free')):
            self.fail[self.last_armor]=now+20;self.last_armor=None
        if any(obs['misc']):return None
        bag=inventory(obs)
        if not any('amulet of yendor' in s for _,s in bag):return None
        swallowed=np.any((g>=nh.GLYPH_SWALLOW_OFF)&(g<nh.GLYPH_WARNING_OFF))
        if swallowed:return None
        enemies=[]
        for p in np.argwhere((g<nh.NUMMONS)|(g==nh.GLYPH_INVIS_OFF)|((g>=nh.GLYPH_WARNING_OFF+2)&(g<nh.GLYPH_WARNING_OFF+6))):
            p=tuple(map(int,p))
            if p!=pos and distance(pos,p)<=7:enemies.append((p,int(g[p])))
        near=[(p,m) for p,m in enemies if distance(pos,p)<=1]
        if now-self.prayed>750 and (int(b[10])<=max(18,int(b[11])//4) or int(b[21])>=3 or int(b[25])&(nh.BL_MASK_FOODPOIS|nh.BL_MASK_TERMILL|nh.BL_MASK_STONE|nh.BL_MASK_SLIME)):
            self.prayed=now;return self.queue(nh.Command.PRAY,(('pray','sure'),ord('y')))
        if self.style not in ('rush','probe'):
            for labels in (('gray dragon scale','silver dragon scale'),('shield of reflection',),('helm',),('gloves','gauntlet'),('cloak',)):
                item=next(((l,s) for l,s in bag if any(k in s for k in labels)),None)
                if item and 'being worn' not in item[1] and self.fail.get(item[0],-1)<now:
                    if near and self.style=='patrol' and any(m in HEAVY for _,m in near):break
                    self.last_armor=item[0]
                    return self.queue(nh.Command.WEAR,(('what do you want',),item[0]))
        if self.style in ('horn','patrol') and now-self.music>=(8 if self.style=='horn' else 13) and any(m in HEAVY for _,m in near):
            bugle=next((l for l,s in bag if 'bugle' in s),None)
            if bugle:
                self.music=now
                return self.queue(nh.Command.APPLY,(('what do you want',),bugle),(('improvise',),ord('y')))
        if int(b[21])>=2 and all(distance(pos,p)>3 for p,_ in enemies):
            food=next((l for l,s in bag if any(w in s for w in ('food ration','k-ration','c-ration','lembas','tripe ration'))),None)
            tin=next((l for l,s in bag if ' tin' in s and 'opener' not in s),None)
            if food:
                self.meal=food;return int(nh.Command.EAT)
            if tin and now-self.last_tin>8:
                self.tin=now;self.meal=tin;return int(nh.Command.EAT)
        trail=field.observed_trail;memo=trail.terrain.get(level)
        if level not in self.variants:
            if now-self.checked.get(level,-100)<8:return None
            self.checked[level]=now
            name=self.detect(level,memo,pos)
            if name:self.variants[level]=name
            else:return None
        name=self.variants[level];yoff,rows=islands.MAPS[name];y,x=pos
        shoes=next(((l,s) for l,s in bag if 'named vlad shoes' in s or 'water walking' in s),None)
        if not (int(b[25])&(nh.BL_MASK_FLY|nh.BL_MASK_LEV) or shoes and 'being worn' in shoes[1]):
            worn=next(((l,s) for l,s in bag if 'being worn' in s and ('boots' in s or 'shoes' in s)),None)
            if shoes and worn and 'cursed' not in worn[1].split():return self.queue(nh.Command.TAKEOFF,(('what do you want',),worn[0]))
            if shoes and not worn:return self.queue(nh.Command.WEAR,(('what do you want',),shoes[0]))
            return None
        mapview=np.full(g.shape,' ',dtype='U1')
        for a,row in enumerate(rows):mapview[yoff+a,islands.XOFF:islands.XOFF+len(row)]=list(row)
        marks=np.isin(mapview,['+','S'])
        floor=np.isin(mapview,['.','}','{','S','+'])
        current=(g>O)&(g<O+65);memo[current]=g[current]
        actual=(memo>=O+12)&(memo<O+65)&~np.isin(memo,[O+15,O+16,O+17,O+18,O+34,O+53,O+54,O+55,O+57])
        floor|=actual
        for (which,q),until in self.blocked.items():
            if which==level and until>now:floor[q]=False
        floor[pos]=True
        stairs={tuple(map(int,p)) for p in np.argwhere(memo==O+23)}
        if not stairs:
            if name in ('medusa-1','medusa-2'):stairs={(15,7) if name=='medusa-1' else (10,6)}
            else:
                box=(32,1,39,7) if name=='medusa-3' else (67,1,74,20)
                stairs={(yoff+my,islands.XOFF+mx) for my in range(box[1],min(len(rows),box[3]+1)) for mx in range(box[0],box[2]+1)
                        if rows[my][mx]=='.' and not self.visits.get((level,(yoff+my,islands.XOFF+mx)),0)}
        if pos in stairs:return ord('<')
        self.visits[level,pos]=self.visits.get((level,pos),0)+1
        costs=np.where(marks,5,2)
        for (which,p),n in self.visits.items():
            if level==which:costs[p]+=min(12,n//2)
        for p,m in enemies:
            costs[p]+=26
            spread=3 if m in HEAVY or m in SEA else 1
            for yy in range(max(0,p[0]-spread),min(g.shape[0],p[0]+spread+1)):
                for xx in range(max(1,p[1]-spread),min(g.shape[1],p[1]+spread+1)):
                    costs[yy,xx]+=(spread+1-distance(p,(yy,xx)))*(3 if m in SEA else 2)
        heap=[(0,pos)];best={pos:0};previous={pos:None}
        while heap:
            c,p=heappop(heap)
            if best[p]!=c:continue
            if p in stairs:
                while previous[p]!=pos:p=previous[p]
                self.last=level,pos,p
                label=ord(DIRECTIONS[p[0]-y,p[1]-x]);self.door=(level,p) if marks[p] else None
                if self.door and self.door not in self.opened and not actual[p]:
                    code=int(memo[p])-O
                    if any(q==p for q,_ in near):return label
                    if code not in (15,16):
                        if self.style in ('dig','rush'):
                            pick=next((l for l,s in bag if 'pick-axe' in s or 'mattock' in s),None)
                            if pick:return self.queue(nh.Command.APPLY,(('what do you want',),pick),(('direction',),label))
                        return int(nh.Command.SEARCH)
                    if self.door in self.locked:
                        key=next((l for l,s in bag if re.search(r'\bkey\b|lock pick',s)),None)
                        if key:return self.queue(nh.Command.APPLY,(('what do you want',),key),(('direction',),label),(('unlock','pick its lock'),ord('y')))
                        return self.queue(nh.Command.KICK,(('direction',),label))
                    return self.queue(nh.Command.OPEN,(('direction','which door'),label))
                sword=next(((l,s) for l,s in bag if 'excalibur' in s),None)
                if sword and 'weapon in hand' not in sword[1] and (near or not self.door):
                    return self.queue(nh.Command.WIELD,(('what do you want',),sword[0]))
                return label
            for dy,dx in DIRECTIONS:
                q=p[0]+dy,p[1]+dx
                if not(0<=q[0]<g.shape[0] and 0<q[1]<g.shape[1]) or not floor[q]:continue
                if dy and dx and (marks[p] or marks[q] or not (floor[q[0],p[1]] or floor[p[0],q[1]])):continue
                nc=c+int(costs[q])
                if nc>=best.get(q,100000):continue
                best[q]=nc;previous[q]=p;heappush(heap,(nc,q))
        return None
