"""Survey several distinct regions through the Amulet's ordinary clairvoyant pulses."""
import numpy as np
from nle import nethack as nh
from scipy.ndimage import uniform_filter

from .endgame import inventory, position, text
from .tower_route import O, distance


class SurveyRest:
    def __init__(self,style):
        self.style=style
        self.chart={}
        self.memo={}
        self.waypoint={}
        self.exhausted={}
        self.visits={}
        self.latest={}
        self.rejected=set()
        self.previous=None

    def key(self,obs,field):
        level,pos=position(obs)
        if level[0] not in (0,1) or field.tower.sanctum is None or level[0]==1 and level[1]>=field.tower.sanctum[1]-1:return None
        g=obs["glyphs"];b=obs["blstats"];now=int(b[20]);msg=text(obs["message"]).lower()
        if int(b[25])&nh.BL_MASK_HALLU:return None
        route=field.return_trip;bag=inventory(obs)
        memory=field.trail.terrain.setdefault(level,np.zeros_like(g))
        valid=(g>O)&(g<O+65)
        prior=self.memo.setdefault(level,np.zeros_like(g))
        differences=np.count_nonzero((prior==0)&valid)
        prior[valid]=g[valid]
        memory[valid]=g[valid]
        chart=self.chart.setdefault(level,np.zeros_like(g,dtype=bool))
        y,x=pos
        if "sense your surroundings" in msg or differences>15 and self.previous:
            chart[max(0,y-5):y+7,max(1,x-9):x+11]=True
        chart[memory>O]=True
        if not int(b[25])&nh.BL_MASK_BLIND:
            chart[max(0,y-1):y+2,max(1,x-1):x+2]=True
        if self.previous!=(level,pos):
            self.visits[level,pos]=self.visits.get((level,pos),0)+1
            self.previous=level,pos
        if "can't go up here" in msg or "cannot go up here" in msg:
            self.rejected.add((level,pos))
        if any(obs["misc"]) or route.motion.held_keys or route.naming or route.cursor_mode or route.terrain_view.stage or field.seer.view.stage:return None
        if int(b[25])&(nh.BL_MASK_SLIME|nh.BL_MASK_FOODPOIS|nh.BL_MASK_TERMILL|nh.BL_MASK_STONE):
            return route.key(obs)
        terrain=route.motion.mem.setdefault(level,np.zeros_like(g));terrain[memory!=0]=memory[memory!=0]
        walk,diag,dis=route._field(obs,level,pos,terrain,bag)
        route.visits.setdefault(level,np.zeros_like(g,dtype=np.uint16))
        stairs={p for p in (set(map(tuple,np.argwhere(terrain==O+23)))|field.trail.stairs[level]) if (level,p) not in self.rejected}
        if pos in stairs:return ord("<")
        known=[p for p in stairs if dis[p]>0]
        if known:
            target=min(known,key=lambda q:dis[q])
            return route._step(obs,level,pos,terrain,bag,target,walk,diag,dis)
        ygrid,xgrid=np.indices(g.shape)
        space=(ygrid>=2)&(ygrid<=g.shape[0]-2)&(xgrid>=2)&(xgrid<=g.shape[1]-3)
        frac=uniform_filter((space & ~chart).astype(float),size=(11,19),mode="constant")
        domain=uniform_filter(space.astype(float),size=(11,19),mode="constant")
        frac/=np.maximum(.05,domain)
        here=self.waypoint.get(level)
        if here:
            target,start=here
            if frac[target]<.12 or now-start>=90:
                self.exhausted[level,target]=now+90
                self.waypoint.pop(level,None);here=None
        if not here:
            bets=[]
            for yy in (5,10,16):
                for xx in range(7,g.shape[1]-2,10):
                    q=yy,xx
                    if self.exhausted.get((level,q),-1)>now:continue
                    dist=distance(pos,q)
                    worth=frac[q]
                    if worth<.08:continue
                    score=52*worth-(.72 if self.style!="wide" else .28)*dist
                    bets.append((score,q))
            if not bets:return None
            _,target=max(bets);self.waypoint[level]=target,now
            print("Surveying an unobserved region",level,pos,"area",target,"remaining",round(float(frac[target]),2),file=__import__('sys').stderr)
        if distance(pos,target)<=3 and self.style!="walk":
            neighbors=g[max(0,y-3):y+4,max(1,x-3):x+4]
            if np.count_nonzero((neighbors>=0)&(neighbors<nh.NUMMONS))<=1:
                return ord(".")
        if dis[target]>=1:
            return route._step(obs,level,pos,terrain,bag,target,walk,diag,dis)
        if self.style in ("dig","wide"):
            key=route._through_walls(obs,level,pos,[target],terrain,bag,walk)
            if key is not None:return key
        choices=(dis>=1)&walk & (terrain>O+11)
        score=-5*np.maximum(abs(ygrid-target[0]),abs(xgrid-target[1]))-.4*dis+4*frac
        score[~choices]=-1e7
        if choices.any():
            best=tuple(map(int,np.unravel_index(score.argmax(),score.shape)))
            return route._step(obs,level,pos,terrain,bag,best,walk,diag,dis)
        return None
