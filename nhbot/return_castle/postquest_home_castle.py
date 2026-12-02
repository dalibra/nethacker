"""Walk the outside moat back to the western Castle maze with water-walking boots."""
from heapq import heappop,heappush

import numpy as np
from nle import nethack as nh

from .. import castle_logic as castle
from .endgame import inventory,position,text
from .tower_route import DIRECTIONS,distance


O=nh.GLYPH_CMAP_OFF
NAMES={i:nh.permonst(i).mname.lower() for i in range(nh.NUMMONS)}
SEA={m for m,n in NAMES.items() if any(w in n for w in ('shark','eel','kraken','piranha'))}
STRONG={m for m,n in NAMES.items() if any(w in n for w in ('minotaur','wizard','lich','flayer','captain','titan','jabberwock','balrog'))}
OUTSIDE={castle.to_bot(*p) for p in castle.OUTSIDE}
DESIGN=np.array([list(row) for row in castle.CASTLE_MAP])


class HomeCastle:
    def __init__(self,style):
        self.style=style
        self.level=None;self.pending=[];self.boots=None
        self.visits={};self.last=None;self.blocked={};self.charted={}
        self.front=None;self.music=-100;self.prayed=-1000
        self.waiting_for_tin=None;self.tin_finished=-100
        self.eating=None;self.patrol=None;self.empty=set();self.used_wand=None

    def queue(self,key,*answers):
        self.pending=list(answers)
        return int(key)

    def key(self,obs,field):
        level,pos=position(obs)
        if level[0]!=0 or not 25<=level[1]<=29 or not hasattr(field,'observed_trail'):return None
        trail=field.observed_trail;g=obs['glyphs'];b=obs['blstats'];now=int(b[20]);msg=text(obs['message']).lower()
        if self.level is None:
            memo=trail.terrain.get(level)
            if memo is None:return None
            scene=memo[castle.ROW0:castle.ROW0+castle.MAP_H,castle.COL0:castle.COL0+castle.MAP_W]
            walls=(scene>O)&(scene<=O+11)
            design=(DESIGN=='|')|(DESIGN=='-')|(DESIGN=='S')
            if np.count_nonzero(walls&design)<12 or np.count_nonzero(walls&~design)>np.count_nonzero(walls&design)*.12:return None
            self.level=level
        if self.level!=level:return None
        if self.used_wand is not None and 'nothing happens' in msg:
            self.empty.add(self.used_wand);self.used_wand=None
        if self.last:
            start,q=self.last
            if start==pos and any(w in msg for w in ("it's solid stone","can't move diagonally",'cannot move diagonally','bump into a wall','cannot move the boulder','boulder in vain','really attack')):
                self.blocked[q]=now+60
                if 'really attack' in msg:return ord('n')
        if self.pending:
            if obs['misc'][2]:return 32
            want,answer=self.pending.pop(0)
            if any(w in msg for w in want):return answer
            self.pending.clear()
        if self.eating is not None:
            if obs['misc'][2]:return 32
            if 'eat' in msg and '[yn' in msg:return ord('n')
            if 'what do you want to eat' in msg:
                letter=self.eating;self.eating=None;return letter
            self.eating=None
        if self.waiting_for_tin is not None:
            if 'eat' in msg and '[yn' in msg:
                self.waiting_for_tin=None;self.tin_finished=now
                return ord('n' if any(w in msg for w in ('green slime','chickatrice','cockatrice','Medusa')) else 'y')
            if now-self.waiting_for_tin>20:self.waiting_for_tin=None
        if any(obs['misc']):return None
        bag=inventory(obs)
        if not any('amulet of yendor' in s for _,s in bag):return None
        if np.any((g>=nh.GLYPH_SWALLOW_OFF)&(g<nh.GLYPH_WARNING_OFF)):return None
        if self.style in ('prayer','guard') and now-self.prayed>700 and (int(b[10])<=30 or int(b[21])>=3):
            self.prayed=now
            return self.queue(nh.Command.PRAY,(('pray','sure'),ord('y')))
        shoes=next(((l,s) for l,s in bag if 'water walking' in s or 'named vlad shoes' in s),None)
        floating=int(b[25])&(nh.BL_MASK_FLY|nh.BL_MASK_LEV)
        if not floating and shoes and 'being worn' not in shoes[1]:
            current=next(((l,s) for l,s in bag if 'being worn' in s and ('boots' in s or 'shoes' in s)),None)
            if current and 'cursed' not in current[1].split():return self.queue(nh.Command.TAKEOFF,(('what do you want',),current[0]))
            if not current:return self.queue(nh.Command.WEAR,(('what do you want',),shoes[0]))
        if not floating and not (shoes and 'being worn' in shoes[1]):return None
        visible=[]
        for p in np.argwhere((g<nh.NUMMONS)|(g==nh.GLYPH_INVIS_OFF)|((g>=nh.GLYPH_WARNING_OFF+2)&(g<nh.GLYPH_WARNING_OFF+6))):
            p=tuple(map(int,p))
            if p!=pos and distance(pos,p)<=8:visible.append((p,int(g[p])))
        if int(b[21])>=2 and all(distance(p,pos)>3 for p,_ in visible):
            food=next((l for l,s in bag if any(w in s for w in ('food ration','k-ration','c-ration','lembas','tripe ration'))),None)
            if food:
                self.eating=food;return int(nh.Command.EAT)
            tin=next((l for l,s in bag if ' tin' in s and 'opener' not in s),None)
            if tin and now-self.tin_finished>20:
                self.eating=tin;self.waiting_for_tin=now;return int(nh.Command.EAT)
        if self.style in ('guard','brass') and now-self.music>(8 if self.style=='brass' else 14) and any(distance(pos,p)<=2 and m in STRONG for p,m in visible):
            horn=next((l for l,s in bag if 'bugle' in s),None)
            if horn:
                self.music=now
                return self.queue(nh.Command.APPLY,(('what do you want',),horn),(('improvise',),ord('y')))
        memo=trail.terrain[level]
        known=(g>O)&(g<O+65);memo[known]=g[known]
        self.visits[pos]=self.visits.get(pos,0)+1
        y,x=pos
        stairs={p for p in trail.stairs[level] if p[1]<=castle.COL0+1 and (level,p) not in trail.false_stairs}
        stairs.update(tuple(map(int,p)) for p in np.argwhere(memo==O+23))
        if pos in stairs:return ord('<')
        # The fortress is enclosed by a navigable moat and a strip of dry ground.
        floor=(memo>O+11)&(memo<O+65)&~np.isin(memo,[O+15,O+16,O+17,O+18,O+34,O+53,O+54,O+55,O+57])
        costs=np.full(g.shape,2,dtype=np.int16)
        for p in OUTSIDE:floor[p]=True
        for xx in list(range(1,castle.COL0))+list(range(castle.COL0+castle.MAP_W,g.shape[1])):
            for yy in range(1,g.shape[0]-1):
                if memo[yy,xx]==0:
                    floor[yy,xx]=True;costs[yy,xx]+=5
        for p,t in self.blocked.items():
            if t>now:floor[p]=False
        floor[g==nh.GLYPH_OBJ_OFF+447]=False
        for p,mark in visible:
            costs[p]+=45
            radius=3 if mark in SEA or mark in STRONG else 1
            for yy in range(max(0,p[0]-radius),min(g.shape[0],p[0]+radius+1)):
                for xx in range(max(1,p[1]-radius),min(g.shape[1],p[1]+radius+1)):
                    d=distance((yy,xx),p)
                    costs[yy,xx]+=(radius+1-d)*(4 if mark in SEA else 3)
        if self.style=='south':
            costs[castle.ROW0:castle.ROW0+6,castle.COL0:castle.COL0+castle.MAP_W]+=3
        elif self.style in ('north','brass'):
            costs[castle.ROW0+11:castle.ROW0+castle.MAP_H,castle.COL0:castle.COL0+castle.MAP_W]+=3
        for p,v in self.visits.items():costs[p]+=min(9,v//2)
        floor[pos]=True
        if stairs:goals=stairs
        elif x>castle.COL0+1:goals={castle.to_bot(0,my) for my in range(6,11)}
        else:
            # The west edge is a random maze, and the real stair can be under an item.
            goals={(yy,xx) for yy in range(1,g.shape[0]-1) for xx in range(1,castle.COL0+1)
                   if floor[yy,xx] and memo[yy,xx]==0 and not self.visits.get((yy,xx),0)}
            if not goals:
                goals={(yy,xx) for yy in range(1,g.shape[0]-1) for xx in range(1,castle.COL0+1)
                       if floor[yy,xx] and not self.visits.get((yy,xx),0)}
        goals.discard(pos)
        heap=[(0,pos)];best={pos:0};previous={pos:None}
        while heap:
            cost,p=heappop(heap)
            if best[p]!=cost:continue
            if p in goals:
                while previous[p]!=pos:p=previous[p]
                self.last=pos,p
                return ord(DIRECTIONS[p[0]-y,p[1]-x])
            for dy,dx in DIRECTIONS:
                q=p[0]+dy,p[1]+dx
                if not(0<=q[0]<g.shape[0] and 0<q[1]<g.shape[1]) or not floor[q]:continue
                if dy and dx and not(floor[p[0],q[1]] or floor[q[0],p[1]]):continue
                c=cost+int(costs[q])
                if c>=best.get(q,100000):continue
                best[q]=c;previous[q]=p;heappush(heap,(c,q))
        return None
