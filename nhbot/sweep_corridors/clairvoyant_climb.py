"""Walk into unmapped quarters and read the terrain the real Amulet periodically reveals."""
import sys

import numpy as np
from nle import nethack as nh
from scipy.ndimage import uniform_filter

from .endgame import inventory, position, text
from .known_terrain import KnownTerrain
from .tower_route import O, distance


class ClairvoyantClimb:
    def __init__(self, emphasis):
        self.emphasis = emphasis
        self.view = KnownTerrain()
        self.searched = {}
        self.views = {}
        self.occupation = {}
        self.next_map = {}
        self.goal = {}
        self.blacklist = {}
        self.previous = None
        self.entry = {}
        self.last_draw = {}
        self.turns_here = {}

    def note(self, obs, field):
        level,pos = position(obs)
        b = obs["blstats"]
        if level[0] not in (0,1) or level == field.tower.sanctum:
            return
        g = obs["glyphs"]
        message = text(obs["message"]).lower()
        memo = field.trail.terrain.setdefault(level,np.zeros_like(g))
        visible = (g>O)&(g<O+65)
        count = np.count_nonzero(visible&(memo==0))
        memo[visible]=g[visible]
        if memo[pos]==0:
            memo[pos]=O+19
        field.trail.stairs[level].update(tuple(map(int,p)) for p in np.argwhere(memo==O+23))
        y,x=pos
        self.entry.setdefault(level,pos)
        chart = self.searched.setdefault(level,np.zeros_like(g,dtype=bool))
        if "sense your surroundings" in message or count>=16:
            chart[max(0,y-5):y+7,max(1,x-9):x+11] = True
        strong=int(b[25]) & (nh.BL_MASK_BLIND|nh.BL_MASK_HALLU)
        if not strong:
            chart[max(0,y-1):y+2,max(1,x-1):x+2]=True
        visit = self.occupation.setdefault(level,np.zeros_like(g,dtype=np.int16))
        now = int(b[20])
        if self.previous != (level,pos,now):
            visit[pos] += 1
            if self.previous and self.previous[:2] == (level,pos):
                self.turns_here[level,pos]=self.turns_here.get((level,pos),0)+1
        self.previous = level,pos,now
        if now >= self.last_draw.get(level,now-1)+160 or level not in self.last_draw:
            self.last_draw[level]=now
            print("Observed map on",level,"turn",now,"entry",self.entry[level],"upstairs",field.trail.stairs[level],file=sys.stderr)
            for yy in range(1,g.shape[0]):
                row=[]
                for xx in range(1,g.shape[1]):
                    v=int(memo[yy,xx])-O
                    p=yy,xx
                    row.append("@" if p==pos else "<" if p in field.trail.stairs[level] else
                               "#" if 0<v<12 else ">" if v==24 else "~" if v in (32,34,41) else
                               "+" if visit[p] else "." if 11<v<43 else "," if chart[p] else " ")
                print("".join(row),file=sys.stderr)

    def key(self,obs,field):
        level,pos=position(obs)
        if level[0] not in (0,1) or level == field.tower.sanctum:
            return None
        route=field.return_trip
        memo=field.trail.terrain[level]
        b=obs["blstats"]
        now=int(b[20])
        if self.view.stage:
            return self.view.key(obs,memo)
        if any(obs["misc"]) or route.motion.held_keys or route.terrain_view.stage or route.naming or route.cursor_mode:
            return None
        if level==(field.tower.sanctum[0],field.tower.sanctum[1]-1) and level not in field.moat.done:
            return None
        terrain=route.motion.mem.setdefault(level,np.zeros_like(memo))
        terrain[memo!=0]=memo[memo!=0]
        bag=inventory(obs)
        stairs=set(map(tuple,np.argwhere(terrain==O+23))) | field.trail.stairs[level]
        stairs={p for p in stairs if (level,p) not in field.trail.false_stairs}
        if pos in stairs:
            return ord("<")
        walking,diagonal,dis=route._field(obs,level,pos,terrain,bag)
        route.visits.setdefault(level,np.zeros_like(memo,dtype=np.uint16))
        up=[q for q in stairs if dis[q]>=0]
        if up:
            goal=min(up,key=lambda q:dis[q])
            return route._step(obs,level,pos,terrain,bag,goal,walking,diagonal,dis)
        if now>=self.next_map.get(level,-1):
            self.next_map[level]=now+29
            action=self.view.start(level,now,interval=1)
            if action is not None:
                return action
        y,x=pos
        chart=self.searched[level].copy()
        chart[:2,:]=chart[-1:,:]=chart[:,:2]=chart[:,-2:]=True
        ys,xs=np.indices(memo.shape)
        source=self.entry[level]
        possible=~chart
        if level==(field.tower.sanctum[0],field.tower.sanctum[1]-1):
            # NetHack places the invocation square over eleven squares from the upstairs,
            # and rejects direct horizontal, vertical or diagonal alignment with it.
            sy,sx=source
            possible &= np.maximum(abs(ys-sy),abs(xs-sx))>11
            possible &= (ys!=sy)&(xs!=sx)&(abs(ys-sy)!=abs(xs-sx))
        benefit=uniform_filter(possible.astype(float),size=(11,19),mode="constant")
        frontage=uniform_filter((memo==0).astype(float),size=5,mode="constant")
        reachable=(dis>=1)&walking & (memo>O+11)&(memo<O+65)
        reachable &= ~np.isin(memo,[O+32,O+34,O+41,O+54,O+55,O+57])
        behind=self.blacklist.setdefault(level,{})
        for p,t in behind.items():
            if t>=now:
                reachable[p]=False
        if not reachable.any():
            return None
        previous=self.goal.get(level)
        if previous:
            target,selected=previous
            if pos==target or now-selected>26 or not reachable[target]:
                behind[target]=now+56
                self.goal.pop(level,None)
                previous=None
        if not previous:
            farness=np.maximum(abs(ys-source[0]),abs(xs-source[1]))
            visits=self.occupation[level]
            score=120*benefit + frontage*12 + 10*(visits==0) - 1.05*dis - 7*np.minimum(visits,8)
            if self.emphasis in ("distant","break"):
                score += .95*farness
            if self.emphasis=="long":
                score += 1.45*farness - .15*dis
            score[~reachable]=-1e7
            target=tuple(map(int,np.unravel_index(score.argmax(),score.shape)))
            self.goal[level]=target,now
        if self.emphasis=="break" and self.turns_here.get((level,pos),0)>10:
            best=np.unravel_index(benefit.argmax(),benefit.shape)
            if distance(pos,best)>=9:
                dig=route._through_walls(obs,level,pos,[best],terrain,bag,walking)
                if dig is not None:
                    return dig
        return route._step(obs,level,pos,terrain,bag,target,walking,diagonal,dis)
