"""Find a real Wizard portal on the public trap map produced by a crystal ball."""
import re
import numpy as np
from nle import nethack as nh
from .endgame import PORTAL,inventory,kind,position,text
from .tower_route import O,distance


class WizardScry:
    def __init__(self):
        self.phase=None
        self.letter=None
        self.negative=set()
        self.positive={}
        self.retry={}
        self.tries={}
        self.last_dig={}
        self.hard=set()
        self.rejump=-1
        self.number=None
        self.digkey=None
        self.last_positive_floor=None
        self.portal_from=None
        self.wizard_bottom=None
        self.inside_retry=-1
        self.inside_numbers=None
        self.inside_orb=None
        self.inside_attempt=False

    def key(self,obs,route):
        level,pos=position(obs)
        msg=text(obs['message']).lower()
        b=obs['blstats'];now=int(b[nh.NLE_BL_TIME])
        if 'activated a magic portal' in msg and self.last_positive_floor is not None:
            self.portal_from=self.last_positive_floor
        if self.portal_from is not None and level!=self.portal_from and level[0]==1:
            self.wizard_bottom=level
            route.tower_levels[level]=3
            route.pending=None
            self.portal_from=None
            self.last_positive_floor=None
        if self.wizard_bottom is not None:
            if self.inside_attempt and level==(1,self.wizard_bottom[1]-2):
                route.tower_levels[level]=1
                route.teleported_inside.add(level)
                route.layouts.pop(level,None)
                self.inside_attempt=False
            if any(kind(raw) in ('book','amulet') for _,raw in inventory(obs)):
                return None
            if self.inside_orb is not None:
                if obs['misc'][2]:
                    return 32
                letter=self.inside_orb
                self.inside_orb=None
                if 'what do you want to invoke' in msg:
                    return letter
            if self.inside_numbers is not None:
                if 'to what level' in msg:
                    if self.inside_numbers:
                        return self.inside_numbers.pop(0)
                    self.inside_numbers=None
                    self.inside_attempt=True
                    return 13
                if obs['misc'][2]:
                    return 32
                if not any(obs['misc']):
                    self.inside_numbers=None
            if level==self.wizard_bottom and now>=self.inside_retry and not any(obs['misc']) and not int(b[25])&(nh.BL_MASK_CONF|nh.BL_MASK_STUN):
                pack=inventory(obs)
                orb=next((l for l,s in pack if 'orb of fate' in s),None)
                control=any(('teleport control' in s or '#questcompass' in s) and
                            ('on left hand' in s or 'on right hand' in s) for _,s in pack)
                if control and orb:
                    self.inside_retry=now+170
                    self.inside_orb=orb
                    self.inside_numbers=list(map(ord,str(int(b[12])-2)))
                    return int(nh.Command.INVOKE)
        if level[0]!=1 or not 15<=level[1]<=23 or level in route.tower_levels:
            self.phase=None
            return None
        g=obs['glyphs'];bag=inventory(obs)
        if not any(kind(s)=='holder' for _,s in bag) or any(kind(s) in ('book','amulet') for _,s in bag):
            return None
        condition=int(b[nh.NLE_BL_CONDITION])
        seen=np.argwhere(g==PORTAL) if not condition&nh.BL_MASK_HALLU else []
        if len(seen):
            self.positive[level]=tuple(map(int,seen[0]))
            self.negative.discard(level)
        if self.phase in ('tool','symbol','view'):
            if self.phase=='tool' and 'what do you want to use' in msg:
                self.phase='symbol'
                return self.letter
            if 'what do you look for' in msg or 'what do you want to look for' in msg:
                self.phase='view'
                return ord('^')
            if self.phase=='view' and ('feel entrapped' in msg or 'trap of interest' in msg):
                if level not in self.positive:
                    self.negative.add(level)
                if 'trap of interest' in msg:
                    self.phase=None
                    return 27
            if self.phase=='view' and 'for instructions type' in msg:
                self.phase=None
                return 27
            if obs['misc'][2]:
                return 32
            self.phase=None
        if self.phase in ('dig','vertical','orb','level'):
            if self.phase=='dig' and ('what do you want to use' in msg or 'what do you want to zap' in msg):
                self.phase='vertical'
                return self.digkey
            if self.phase=='vertical' and ('direction' in msg or 'dig?' in msg):
                self.phase=None
                return ord('>')
            if self.phase=='orb' and 'what do you want to invoke' in msg:
                self.phase='level'
                return self.letter
            if self.phase=='level' and 'to what level' in msg:
                if self.number:return self.number.pop(0)
                self.phase=None
                return 13
            if obs['misc'][2]:return 32
            self.phase=None
        if 'too hard to dig' in msg and ('floor' in msg or 'ground' in msg):
            self.hard.add(level)
        if any(obs['misc']) or condition&(nh.BL_MASK_HALLU|nh.BL_MASK_CONF|nh.BL_MASK_BLIND|nh.BL_MASK_STUN|nh.BL_MASK_STONE):
            return None
        near=g[max(0,pos[0]-2):pos[0]+3,max(0,pos[1]-2):pos[1]+3]
        if int(b[10])<.65*int(b[11]) or np.count_nonzero((near>=0)&(near<nh.NUMMONS))>1:
            return None
        if level in self.positive:
            self.last_positive_floor=level
            target=self.positive[level]
            route.moats[level]=target
            if distance(pos,target)<=1:route.pending=(level,3)
            if pos==target:return ord('>')
            terrain=route._update(obs,level,pos)
            return route._move(obs,terrain,level,pos,target,bag,center=target)
        if level not in self.negative and now>=self.retry.get(level,-1) and self.tries.get(level,0)<3:
            orb=next((l for l,s in bag if 'orb of fate' in s and not re.search(r'\(\d+:0\)|\bcursed\b',s)),None)
            if orb:
                self.phase='tool'
                self.letter=orb
                self.retry[level]=now+75
                self.tries[level]=self.tries.get(level,0)+1
                return int(nh.Command.APPLY)
        if level not in self.negative and self.tries.get(level, 0) < 3:
            return None
        unknown=[z for z in (19,20,17,21,16,22,15,18) if (1,z) != level and (1,z) not in self.negative and self.tries.get((1,z),0) < 3]
        if not unknown:return None
        if level[1]+1 in unknown and level[1]<22:
            if now>=self.last_dig.get(level,-1) and level not in self.hard:
                if int(route._update(obs,level,pos)[pos])==O+24:return ord('>')
                dig=route._item(bag,['wand of digging'])
                pick=route._item(bag,['pick-axe','dwarvish mattock'])
                if pick or dig:
                    self.digkey=pick or dig
                    self.phase='dig'
                    self.last_dig[level]=now+6
                    return int(nh.Command.APPLY if pick else nh.Command.ZAP)
            if level in self.hard and hasattr(route,'_survey_tower'):
                terrain=route._update(obs,level,pos)
                down=route._survey_tower(obs,level,pos,terrain,bag,descend_only=True)
                if down is not None:
                    return down
        controlled=any(('teleport control' in s or '#questcompass' in s) and ('on left hand' in s or 'on right hand' in s) for _,s in bag)
        orb=next((l for l,s in bag if 'orb of fate' in s),None)
        if controlled and orb and now>=self.rejump:
            target=unknown[0]
            self.number=list(map(ord,str(int(b[12])-level[1]+target)))
            self.rejump=now+240
            self.phase='orb'
            self.letter=orb
            return int(nh.Command.INVOKE)
        return None
