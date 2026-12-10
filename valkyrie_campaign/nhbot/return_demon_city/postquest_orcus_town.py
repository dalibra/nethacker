"""Cross the recognized ghost town using its public layout and current monster positions."""
from heapq import heappop,heappush

import numpy as np
from nle import nethack as nh
from scipy.ndimage import convolve

from .tower_route import DIRECTIONS,distance


TOWN=(
".|....|....|....|..............|....|........",
".|....|....|....|..............|....|........",
".|....|....|....|--...-+-------|.............",
".|....|....|....|..............+.............",
".|.........|....|..............|....|........",
".--+-...-+----+--....-------...--------.-+---",
".....................|.....|.................",
".....................|.....|.................",
".--+----....-+---....|.....|...----------+---",
".|....|....|....|....---+---...|......|......",
".|.........|....|..............|......|......",
".----...---------.....-----....+......|......",
".|........................|....|......|......",
".----------+-...--+--|....|....----------+---",
".|....|..............|....+....|.............",
".|....+.......|......|....|....|.............",
".|....|.......|......|....|....|.............")
WALL=np.array([[c in '|-' for c in row] for row in TOWN])
DOOR=np.array([[c=='+' for c in row] for row in TOWN])
O=nh.GLYPH_CMAP_OFF


class OrcusTown:
    def __init__(self,method):
        self.method=method
        self.placement=None
        self.last=None
        self.fail={}
        self.sight={}
        self.scan={}

    def align(self,terrain,pos):
        if self.placement is not None:return self.placement
        h,w=WALL.shape
        lower=[tuple(map(int,p)) for p in np.argwhere(terrain==O+24) if p[1]>20]
        observed=(terrain>O)&(terrain<=O+11)
        public=(terrain>O)&(terrain<O+45)
        choices=[]
        for flip in (False,True):
            target=WALL[::-1] if flip else WALL
            for top in range(1,terrain.shape[0]-h+1):
                for left in range(max(1,terrain.shape[1]-w-7),terrain.shape[1]-w):
                    y=top+(1 if flip else h-2);x=left+33
                    known=public[top:top+h,left:left+w]
                    walls=observed[top:top+h,left:left+w]
                    if known.shape!=target.shape:continue
                    score=2*np.count_nonzero(walls&target)-3*np.count_nonzero(known&(walls!=target))
                    if lower:score-=15*min(distance((y,x),p) for p in lower)
                    # The town in gehennom.des is right-aligned and vertically centred.
                    score-=.4*(abs(x-(terrain.shape[1]-14))+abs(top-3))
                    choices.append((score,not flip,top,left))
        _,normal,top,left=max(choices)
        known_count=np.count_nonzero(observed[top:top+h,left:left+w])
        if lower or known_count>9:self.placement=(top,left,not normal)
        return top,left,not normal

    def key(self,obs,route,level,pos,terrain,bag,trail,sword_action):
        g=obs['glyphs'];b=obs['blstats'];now=int(b[20])
        if route.motion.held_keys:return route.motion._next_prompt(obs)
        vis=(g>O)&(g<O+65)
        terrain[vis]=g[vis]
        top,left,flip=self.align(terrain,pos)
        y0=top+(10 if flip else 6)
        stairs=[p for p in trail.stairs[level] if (level,p) not in trail.false_stairs and p[1]<left]
        stairs+= [tuple(map(int,p)) for p in np.argwhere(terrain==O+23) if p[1]<left and (level,tuple(p)) not in route.bad_stairs]
        if pos in stairs:return ord('<')
        if stairs:goals=set(stairs)
        elif pos[1]>left-2:goals={(y0,left-2)}
        elif pos[1]>13:goals={(yp,8) for yp in range(2,g.shape[0]-1)}
        else:return None
        y,x=pos
        if self.last:
            previous,p,t=self.last
            if previous==pos and now-t>0 and now-t<4 and self.method!='charge':
                self.fail[p]=self.fail.get(p,0)+1
            elif previous!=pos:self.fail.clear()
            self.last=None
        modeled=np.zeros_like(g,dtype=np.int8)
        wall=WALL[::-1] if flip else WALL;door=DOOR[::-1] if flip else DOOR
        modeled[top:top+wall.shape[0],left:left+wall.shape[1]]=np.where(wall,1,np.where(door,3,2))
        costs=np.full(g.shape,5,dtype=np.int32)
        costs[modeled==2]=2
        costs[modeled==3]=6
        costs[modeled==1]=19
        valid=(terrain>=O+12)&(terrain<O+65)
        costs[valid]=2
        costs[(terrain>O)&(terrain<=O+11)]=19
        costs[np.isin(terrain,[O+13,O+14,O+15,O+16])]=5
        costs[np.isin(terrain,[O+32,O+34,O+38,O+41,O+52,O+53,O+54,O+55])]=140
        costs[g==nh.GLYPH_OBJ_OFF+447]=30
        occupied=(g<nh.NUMMONS)|(g==nh.GLYPH_INVIS_OFF)|((g>=nh.GLYPH_WARNING_OFF+2)&(g<nh.GLYPH_WARNING_OFF+6))
        occupied[pos]=False
        costs+=occupied*(45 if self.method=='lanes' else 22)
        if self.method!='charge':
            costs+=convolve(occupied.astype(np.int32),np.ones((3,3),dtype=np.int32),mode='constant')
        for p,count in self.fail.items():costs[p]+=min(70,count*8)
        for p in route.hard.get(level,()):costs[p]=900
        for p,until in route.tmp_block.get(level,{}).items():
            if now<until:costs[p]=800
        costs[:2,:]=costs[-1:,:]=costs[:,:1]=costs[:,-1:]=900
        heap=[(0,pos)];prev={pos:None};best={pos:0}
        step=None
        while heap:
            c,p=heappop(heap)
            if c!=best[p]:continue
            if p in goals:
                while prev[p] is not None and prev[p]!=pos:p=prev[p]
                if p!=pos:step=p
                break
            for dy,dx in DIRECTIONS:
                nxt=p[0]+dy,p[1]+dx
                if not (0<nxt[0]<g.shape[0]-1 and 0<nxt[1]<g.shape[1]-1):continue
                price=int(costs[nxt])
                if price>=800:continue
                if dy and dx and (price>=16 or int(costs[p])>=16 or
                        terrain[p] in (O+13,O+14,O+15,O+16) or terrain[nxt] in (O+13,O+14,O+15,O+16) or
                        costs[p[0],nxt[1]]>=16 and costs[nxt[0],p[1]]>=16):continue
                new=c+price
                if new<best.get(nxt,100000):
                    prev[nxt]=p;best[nxt]=new;heappush(heap,(new,nxt))
        if step is None:return None
        dy,dx=step[0]-y,step[1]-x
        raw=int(g[step]);remembered=int(terrain[step])
        self.last=pos,step,now
        near=occupied[max(0,y-1):y+2,max(1,x-1):x+2].any()
        if near and any(('pick-axe' in s or 'mattock' in s) and 'weapon in hand' in s for _,s in bag):
            action=sword_action()
            if action is not None:return action
        if (raw==nh.GLYPH_OBJ_OFF+447 or 0<remembered-O<=11 or (raw==O and remembered==0 and modeled[step]==1)) and not (dy and dx):
            return route._dig_toward(obs,level,pos,step,terrain,bag)
        if remembered in (O+15,O+16):return route.motion._move(obs,terrain,level,pos,step,bag)
        return ord(DIRECTIONS[dy,dx])
