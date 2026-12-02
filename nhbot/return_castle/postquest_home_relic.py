"""Recover a lost quest artifact from the floor using the public inventory and look messages."""
import numpy as np
from nle import nethack as nh

from .artifact_loot import ArtifactLoot
from .endgame import inventory,position,text
from .tower_route import distance


class RelicLoot(ArtifactLoot):
    def _wanted(self,raw,bag,gold,level):
        return 'orb of fate' in raw.lower() or 'crystal ball' in raw.lower()


class HomeRelic:
    def __init__(self,range_limit=0):
        self.range=range_limit
        self.loot=RelicLoot()
        self.seen={}
        self.checked={}
        self.stolen=False
        self.glyph=None

    def key(self,obs,field):
        level,pos=position(obs)
        now=int(obs['blstats'][20])
        if self.loot.phase:
            answer=self.loot.key(obs)
            if answer is not None:return answer
        bag=inventory(obs)
        held=next((l for l,s in bag if 'orb of fate' in s),None)
        if held:
            self.glyph=next((int(g) for l,g in zip(obs['inv_letters'],obs['inv_glyphs']) if int(l)==held),None)
            self.stolen=False;self.seen.clear()
            return None
        msg=text(obs['message']).lower()
        if 'orb of fate' in msg and any(w in msg for w in ('steal','stole','snatch','see here','feel here','lying here')):
            self.stolen=True
        if not self.stolen:return None
        if 'orb of fate' in msg and any(w in msg for w in ('see here','feel here','lying here')):
            self.seen[level,pos]=now
        if self.range and self.glyph is not None:
            for q in np.argwhere(obs['glyphs']==self.glyph):
                self.seen[level,tuple(map(int,q))]=now
        if any(obs['misc']):return None
        choices=[p for (lev,p),turn in self.seen.items() if lev==level and now-turn<100 and distance(pos,p)<=self.range and self.checked.get((level,p),-1)<=now]
        if not choices:return None
        p=min(choices,key=lambda q:distance(q,pos))
        if p==pos:
            self.loot.tile=level,pos;self.loot.floor[level,pos]='orb';self.loot.phase='look'
            self.loot.remaining_keys=24;self.loot.inspected=[];self.checked[level,pos]=now+15
            return int(nh.Command.LOOK)
        route=field.return_trip
        terrain=route.motion.mem.get(level)
        if terrain is None:return None
        walk,diag,dis=route._field(obs,level,pos,terrain,bag)
        route.visits.setdefault(level,np.zeros_like(obs['glyphs'],dtype=np.uint16))
        if 0<dis[p]<=self.range+7:return route._step(obs,level,pos,terrain,bag,p,walk,diag,dis)
        return None
