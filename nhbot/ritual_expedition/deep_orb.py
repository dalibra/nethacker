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
        self.retry_armor={}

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
        glyphs=obs['glyphs']
        y,x=pos
        hero=int(glyphs[pos])
        human=(0<=hero<nh.NUMMONS and nh.permonst(hero).mname.lower() in
               ('valkyrie','dwarf','dwarf lord','dwarf king','human','cavewoman','warrior'))
        near=glyphs[max(0,y-2):y+3,max(0,x-2):x+3]
        if human and np.count_nonzero((near>=0)&(near<nh.NUMMONS))<=1 and int(b[10])>.65*int(b[11]):
            for words in (('gray dragon scale mail','silver dragon scale mail'),('shield of reflection','polished silver shield'),
                          ('speed boots',),('helm of brilliance','orcish helm')):
                armor=next(((l,s) for l,s in bag if any(w in s for w in words)),None)
                if armor and 'being worn' not in armor[1] and now>=self.retry_armor.get(armor[0],0):
                    self.retry_armor[armor[0]]=now+30
                    if 'scale mail' in armor[1]:
                        over=next((l for l,s in bag if ('cloak' in s or 'wrapping' in s) and 'being worn' in s),None)
                        if over:
                            self.retry_armor[armor[0]]=now+1
                            return self.queue(nh.Command.TAKEOFF,('what do you want',over))
                    return self.queue(nh.Command.WEAR,('what do you want',armor[0]))
        orb=next((l for l,s in bag if 'orb of fate' in s),None)
        ring=next(((l,s) for l,s in bag if 'ring' in s and ('#questcompass' in s or 'teleport control' in s)),None)
        if orb is None or ring is None:
            return None
        if self.stage is not None and level[1]==self.stage:
            self.reached.add(self.stage)
            self.stage=None
        if level[1]>=15 or self.reached:
            if level[1]>=15:
                self.reached.add(level[1])
            conflict=next(((l,s) for l,s in bag if 'ring' in s and ('#questconflict' in s or 'ring of conflict' in s)),None)
            self.want_control=conflict is not None and int(b[nh.NLE_BL_HUNGER])<3
            if self.want_control and 'on left hand' not in conflict[1] and 'on right hand' not in conflict[1] and now>=self.next_equip:
                worn=[(l,s) for l,s in bag if 'on left hand' in s or 'on right hand' in s]
                self.next_equip=now+3
                if len(worn)<2:
                    return self.queue(nh.Command.PUTON,('what do you want',conflict[0]))
                spare=next((l for l,s in worn if ('sustenance' in s or 'slow digestion' in s)
                            and 'cursed' not in s.split()),None)
                if spare is not None:
                    return self.queue(nh.Command.REMOVE,('what do you want',spare))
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
