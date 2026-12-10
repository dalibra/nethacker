"""Use a carried, still-fresh petrifier while defending the invocation and Sanctum."""
import numpy as np
from nle import nethack as nh
from .endgame import inventory,position,text
from .tower_route import DIRECTIONS


SUSCEPTIBLE = {i:nh.permonst(i) for i in range(nh.NUMMONS) if not nh.permonst(i).mresists & 0x80}


class PostbookPetrifier:
    def __init__(self, sanctum_only=False):
        self.letter = None
        self.sanctum_only = sanctum_only
        self.declined = {}
        self.attacking = None
        self.force = None
        self.probes = {}

    def key(self,obs):
        level,pos = position(obs)
        msg = text(obs['message']).lower()
        if self.force is not None:
            if obs['misc'][2]:
                return 32
            force,self.force = self.force,None
            return force
        if self.letter is not None:
            if obs['misc'][2]:
                return 32
            choice,self.letter = self.letter,None
            if 'what do you want to wield' in msg:
                return choice
        if self.attacking is not None and 'really attack' in msg:
            loc=self.attacking
            self.attacking=None
            if 'high priest of moloch' in msg:
                return ord('y')
            self.declined[loc]=int(obs['blstats'][20])+50
            return ord('n')
        if level[0]!=1 or any(obs['misc']) or int(obs['blstats'][25]) & (nh.BL_MASK_HALLU|nh.BL_MASK_BLIND):
            return None
        bag=inventory(obs)
        if not any('gloves' in s and 'being worn' in s for _,s in bag):
            return None
        body=next(((l,s) for l,s in bag if 'cockatrice corpse' in s or 'chickatrice corpse' in s),None)
        if not body:
            return None
        if self.sanctum_only and not any('candelabrum' in s and ', lit' in s for _,s in bag):
            return None
        g=obs['glyphs']
        targets=[]
        now=int(obs['blstats'][20])
        for (dy,dx),key in DIRECTIONS.items():
            p=(pos[0]+dy,pos[1]+dx)
            if not 0<=p[0]<g.shape[0] or not 0<p[1]<g.shape[1] or self.declined.get((level,p),-1)>=now:
                continue
            symbol=int(g[p])
            warning=nh.GLYPH_WARNING_OFF<=symbol<nh.GLYPH_STATUE_OFF
            if ((warning and symbol-nh.GLYPH_WARNING_OFF>=4) or symbol==nh.GLYPH_INVISIBLE):
                if self.probes.get((level,p),-1)!=now:
                    targets.append(((False,True,40),p,key))
                continue
            mon=SUSCEPTIBLE.get(int(g[p]))
            if mon is None or mon.mname in ('shopkeeper','watchman','watch captain'):
                continue
            targets.append(((mon.mname in ('high priest','high priestess','Wizard of Yendor'),
                             mon.mname.endswith('mind flayer'),mon.difficulty),p,key))
        if not targets:
            return None
        if 'weapon in hand' not in body[1]:
            self.letter=body[0]
            return int(nh.Command.WIELD)
        _,p,key=max(targets)
        if not 0<=int(g[p])<nh.NUMMONS:
            self.force=ord(key)
            self.probes[level,p]=now
            return ord('F')
        self.attacking=level,p
        return ord(key)
