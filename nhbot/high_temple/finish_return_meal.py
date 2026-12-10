"""Resume a just-interrupted fresh meal in the Sanctuary before committing to the climb."""
import numpy as np
from nle import nethack as nh

from .endgame import inventory, position, text
from .sustain_temple import FORAGE
from .tower_route import DIRECTIONS, distance


class FinishMeal:
    def __init__(self,mode):
        self.mode=mode
        self.meat=None
        self.served=False
        self.end=-1
        self.no_more={}
        self.prompts=[]
        self.request=False
        self.just_fought=-1
        self.moved=False

    def key(self,obs,field):
        level,pos=position(obs)
        if level!=field.tower.sanctum:return None
        b=obs["blstats"];now=int(b[20]);hunger=int(b[21]);bag=inventory(obs)
        msg=text(obs["message"]).lower()
        if "stop eating the" in msg and "corpse" in msg and self.end<0 and self.no_more.get(pos,-1)<=now:
            species=next((name for name in FORAGE.values() if name+" corpse" in msg),None)
            if species:
                self.meat=pos,species
                self.end=now+24
        if self.meat and ("finish eating" in msg or "you have a hard time" in msg or "that meat was tainted" in msg or hunger==0):
            self.no_more[self.meat[0]]=now+120
            self.meat=None;self.end=-1;self.served=True
        if self.prompts:
            if obs["misc"][2]:return 32
            word,answer=self.prompts.pop(0)
            if word in msg:return answer
            self.prompts.clear()
        if self.request:
            if obs["misc"][2]:return 32
            if "eat" in msg and "[yn" in msg:
                good=self.meat and self.meat[1]+" corpse" in msg
                if good:self.request=False
                return ord("y" if good else "n")
            if "what do you want to eat" in msg:
                self.request=False
                return next((l for l,s in bag if self.meat and self.meat[1]+" corpse" in s),27)
            self.request=False
        if any(obs["misc"]) or self.meat is None or self.served:return None
        if now>self.end:
            self.no_more[self.meat[0]]=now+55
            self.meat=None;self.end=-1
            return None
        if self.mode in ("conflict","conflict-fight") and not self.moved:
            conflict=next(((l,s) for l,s in bag if "ring of conflict" in s),None)
            if conflict and not ("on left" in conflict[1] or "on right" in conflict[1]):
                worn=[(l,s) for l,s in bag if "on left" in s or "on right" in s]
                if len(worn)==2:
                    old=next((l for l,s in worn if "#questcompass" in s or "teleport control" in s),None)
                    if old:
                        self.prompts=[("what do you want",old)]
                        return int(nh.Command.REMOVE)
                else:
                    self.prompts=[("what do you want",conflict[0]),("ring-finger",ord("l") if any("on right" in s for _,s in worn) else ord("r"))]
                    self.moved=True
                    return int(nh.Command.PUTON)
        loc,species=self.meat
        if loc!=pos:
            route=field.return_trip;mem=field.trail.terrain[level]
            walk,diag,dis=route._field(obs,level,pos,mem,bag)
            route.visits.setdefault(level,np.zeros_like(mem,dtype=np.uint16))
            if 0<dis[loc]<=5:return route._step(obs,level,pos,mem,bag,loc,walk,diag,dis)
            return None
        if self.mode in ("fight","conflict-fight") and self.just_fought<now-1:
            g=obs["glyphs"]
            for (dy,dx),char in DIRECTIONS.items():
                q=pos[0]+dy,pos[1]+dx
                if 0<=q[0]<g.shape[0] and 1<=q[1]<g.shape[1] and 0<=g[q]<nh.NUMMONS:
                    if nh.permonst(int(g[q])).mname.lower() in ("gremlin","chickatrice","pyrolisk","wraith"):
                        self.just_fought=now
                        return ord(char)
        self.request=True
        return int(nh.Command.EAT)
