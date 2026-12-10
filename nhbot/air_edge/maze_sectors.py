"""Keep an unvisited search area until its terrain is actually seen."""
import numpy as np
from nle import nethack as nh
from scipy.ndimage import uniform_filter

from .clairvoyant_climb import ClairvoyantClimb
from .endgame import inventory, position
from .tower_route import O, distance


class SectorSearch(ClairvoyantClimb):
    def __init__(self, strategy):
        super().__init__(strategy)
        self.destination = {}
        self.resurvey = {}
        self.delay = {}
        self.stalled = {}
        self.closest = {}
        self.implement = {}

    def key(self,obs,field):
        level,pos=position(obs)
        if level not in self.searched or level[0] not in (0,1) or level==field.tower.sanctum:
            return None
        route=field.return_trip
        if self.view.stage:
            return self.view.key(obs,field.trail.terrain[level])
        if (any(obs["misc"]) or route.motion.held_keys or route.terrain_view.stage or route.naming or
                route.cursor_mode or level==(field.tower.sanctum[0],field.tower.sanctum[1]-1) and level not in field.moat.done):
            return None
        b=obs["blstats"]
        now=int(b[20])
        bag=inventory(obs)
        remembered=field.trail.terrain[level]
        native_down = np.argwhere(remembered==O+24)
        if len(native_down)==1 and level==(field.tower.sanctum[0],field.tower.sanctum[1]-1):
            self.entry[level]=tuple(map(int,native_down[0]))
        terrain=route.motion.mem.setdefault(level,np.zeros_like(remembered))
        terrain[remembered!=0]=remembered[remembered!=0]
        goals=(set(map(tuple,np.argwhere(terrain==O+23)))|field.trail.stairs[level])
        goals={p for p in goals if (level,p) not in field.trail.false_stairs}
        walk,diag,dis=route._field(obs,level,pos,terrain,bag)
        route.visits.setdefault(level,np.zeros_like(terrain,dtype=np.uint16))
        if pos in goals:
            return ord("<")
        near=[q for q in goals if dis[q]>=0]
        if near:
            return route._step(obs,level,pos,terrain,bag,min(near,key=lambda q:dis[q]),walk,diag,dis)
        if now>=self.next_map.get(level,-1):
            self.next_map[level]=now+25
            key=self.view.start(level,now,interval=1)
            if key is not None:return key
        chart=self.searched[level].copy()
        height,width=chart.shape
        chart[:2,:]=chart[-1:,:]=chart[:,:2]=chart[:,-2:]=True
        ys,xs=np.indices(chart.shape)
        sy,sx=self.entry[level]
        unknown=~chart
        if level==(field.tower.sanctum[0],field.tower.sanctum[1]-1):
            unknown &= (np.maximum(abs(ys-sy),abs(xs-sx))>11)&(ys!=sy)&(xs!=sx)&(abs(ys-sy)!=abs(xs-sx))
        valid=(ys>=2)&(ys<height-1)&(xs>=2)&(xs<width-2)
        domain=uniform_filter(valid.astype(float),size=(11,19),mode="constant")
        gain=uniform_filter(unknown.astype(float),size=(11,19),mode="constant")/np.maximum(domain,.1)
        # Skills and movement come from seen cells. The provisional search sector is a plan, not a claimed stair.
        def new_sector():
            sectors=[]
            for y in (4,10,16):
                for x in range(5,width-3,9):
                    p=y,x
                    if self.delay.get((level,p),-1)>now:continue
                    worth=float(gain[p])
                    if worth<.04:continue
                    rating=70*worth+.50*distance(self.entry[level],p)-.1*distance(pos,p)
                    if self.emphasis=="parallel":
                        rating+=.55*abs(x-sx)
                    if self.emphasis=="bore" or self.emphasis.startswith("edge"):
                        rating+=.8*abs(x-sx)
                    sectors.append((rating,p))
            return max(sectors)[1] if sectors else None
        selected=self.destination.get(level)
        if selected:
            target,t=selected
            if gain[target]<.05 or now-t>145:
                self.delay[level,target]=now+100
                self.destination.pop(level,None)
                selected=None
        if not selected:
            target=new_sector()
            if target is None:
                return super().key(obs,field)
            self.destination[level]=target,now
            print('Next survey sector',level,pos,'goal',target,'center',self.entry[level],file=__import__('sys').stderr)
            self.closest[level]=999,now
        else:
            target=selected[0]
        dist=distance(pos,target)
        best,change=self.closest[level]
        if dist<best:
            self.closest[level]=dist,now
        if (self.emphasis.startswith("straight") or self.emphasis.startswith("edge")) and dist>=3:
            difference=(target[0]-pos[0],target[1]-pos[1])
            pairs=sorted(enumerate(difference),key=lambda d:-abs(d[1]))
            for axis,amount in pairs:
                if not amount:continue
                move=int(np.sign(amount))
                point=(pos[0]+move,pos[1]) if axis==0 else (pos[0],pos[1]+move)
                if not(1<point[1]<width-2 and 1<point[0]<height-1):continue
                if point in route.hard.get(level,set()):continue
                if int(terrain[point]) in (O+32,O+34,O+41,O+54,O+55,O+57):continue
                if int(dis[point])==1:
                    return route._step(obs,level,pos,terrain,bag,point,walk,diag,dis)
                if self.emphasis in ("straight","edge") or now-change>=8:
                    result=route._dig_toward(obs,level,pos,point,terrain,bag)
                    if result is not None:
                        return result
        if (self.emphasis in ("bore","parallel") or self.emphasis=="bridge" and now-change>=14):
            if (dist>=6 and (now-change>=13 or self.emphasis=="bore" or goals)) or goals:
                dig=route._through_walls(obs,level,pos,list(goals) if goals else [target],terrain,bag,walk)
                if dig is not None:
                    return dig
        reach=(dis>=1)&walk & (terrain>O+11) & ~np.isin(terrain,[O+32,O+34,O+41,O+54,O+55,O+57])
        if not reach.any():return None
        visits=self.occupation[level]
        delta=np.maximum(abs(ys-target[0]),abs(xs-target[1]))
        # Choose the closest reachable landing. Its path can briefly head away from this sector.
        score=-5*delta-.32*dis+4*gain-2.5*np.minimum(visits,6)
        score[~reach]=-1e7
        location=tuple(map(int,np.unravel_index(score.argmax(),score.shape)))
        if dist<=5 and now-change>=7:
            nearby=uniform_filter((visits==0).astype(float),size=3,mode="constant")
            score += 7*nearby - 1.5*np.minimum(visits,18)
            location=tuple(map(int,np.unravel_index(score.argmax(),score.shape)))
        return route._step(obs,level,pos,terrain,bag,location,walk,diag,dis)
