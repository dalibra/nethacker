"""Use the true Orb and an equipped control ring to reach the possible Wizard portals in Gehennom."""
import re
import numpy as np
from nle import nethack as nh

from .endgame import inventory, kind, position, text

class DeepOrb:
    def __init__(self):
        self.prompts=[]
        self.digits=None
        self.attempted={}
        self.reached=set()
        self.next_equip=-1
        self.want_control=False
        self.stage=None

    def queue(self,action,*prompts):
        self.prompts=list(prompts)
        return int(action)

    def key(self,obs):
        level,pos=position(obs)
        if level[0]!=1:
            self.want_control=False
            return None
        b=obs['blstats']; now=int(b[nh.NLE_BL_TIME])
        msg=text(obs['message']).lower()
        if self.prompts:
            if obs['misc'][2]:return 32
            word,key=self.prompts.pop(0)
            if word in msg:return key
            self.prompts=[]
        if self.digits is not None:
            if 'to what level' in msg:
                if self.digits:
                    return self.digits.pop(0)
                self.digits=None
                return 13
            if obs['misc'][2]:return 32
            if not any(obs['misc']):self.digits=None
        bag=inventory(obs)
        if (not any(kind(s)=='holder' and '7 candles' in s for _,s in bag)
                or any(kind(s) in ('book','amulet') for _,s in bag)):
            self.want_control=False
            return None
        if any(obs['misc']):
            return None
        conditions=int(b[nh.NLE_BL_CONDITION])
        if conditions & (nh.BL_MASK_CONF|nh.BL_MASK_STUN|nh.BL_MASK_HALLU):
            return None
        orb=next((l for l,s in bag if 'orb of fate' in s),None)
        ring=next(((l,s) for l,s in bag if 'ring' in s and ('#questcompass' in s or 'teleport control' in s)),None)
        if orb is None or ring is None:
            return None
        if self.stage is not None and level[1]==self.stage:
            self.reached.add(self.stage)
            self.stage=None
        if level[1]>=15 or self.reached:
            self.want_control=False
            return None
        self.want_control=True
        if not ('on left hand' in ring[1] or 'on right hand' in ring[1]):
            if now<self.next_equip:return None
            on=[(l,s) for l,s in bag if 'on left hand' in s or 'on right hand' in s]
            self.next_equip=now+2
            if len(on)>=2:
                replace=next((l for l,s in on if ('sustenance' in s or 'slow digestion' in s) and 'cursed' not in s.split()),None)
                if replace:
                    return self.queue(nh.Command.REMOVE,('what do you want',replace))
                return None
            return self.queue(nh.Command.PUTON,('what do you want',ring[0]))
        if self.attempted.get('travel',-1000)+240>now:
            return None
        # fakewiz1 and fakewiz2 occupy two of the last six normal levels. Start near the center of this range.
        self.stage=18
        depth=int(b[nh.NLE_BL_DEPTH])-level[1]+self.stage
        self.digits=[ord(c) for c in str(depth)]
        self.attempted['travel']=now
        return self.queue(nh.Command.INVOKE,('what do you want',orb))
