"""Use the Book and an actual crystal ball to find Orcus and his death wand."""
from collections import deque
import re
import numpy as np
from nle import nethack as nh
from .artifact_loot import ArtifactLoot
from .ascent_route import AscentRoute
from .endgame import inventory,kind,position,text
from .tower_route import DIRECTIONS,TowerRoute,distance


ORCUS=next(i for i in range(nh.NUMMONS) if nh.permonst(i).mname=='Orcus')
SIGNS=(nh.GLYPH_MON_OFF+ORCUS,nh.GLYPH_DETECT_OFF+ORCUS)


class OrcusLoot(ArtifactLoot):
    def _wanted(self,raw,bag,gold,level):
        return 'wand' in raw and 'unpaid' not in raw


class OrcusSupplies:
    def __init__(self):
        self.route=TowerRoute()
        self.walk=AscentRoute()
        self.loot=OrcusLoot()
        self.schedule=[]
        self.origin=None
        self.start=0
        self.orb=None
        self.number=None
        self.phase=None
        self.next_jump=-1
        self.scry={}
        self.negative=set()
        self.seen={}
        self.dead={}
        self.done=False
        self.wield=None

    def _move(self,obs,level,pos,bag,target):
        terrain=self.route._update(obs,level,pos)
        self.walk.visits.setdefault(level,np.zeros(terrain.shape,dtype=np.uint16))
        walking,diagonal,dis=self.walk._field(obs,level,pos,terrain,bag)
        key=(self.walk._step(obs,level,pos,terrain,bag,target,walking,diagonal,dis) if dis[target]>0
             else self.walk._through_walls(obs,level,pos,[target],terrain,bag,walking))
        if self.walk.motion.held_keys:self.route.held_keys=self.walk.motion.held_keys
        return key

    def key(self,obs):
        level,pos=position(obs);b=obs['blstats'];now=int(b[20]);msg=text(obs['message']).lower();bag=inventory(obs)
        if self.done or level[0]!=1 or not any(kind(s)=='book' for _,s in bag):return None
        if any('wand of death' in s or kind(s)=='amulet' for _,s in bag):
            self.done=True
            return None
        if self.origin is None:
            self.origin=level;self.start=now
            self.schedule=sorted((i for i in range(10,16) if i not in range(level[1],level[1]+3)),
                                 key=lambda i:(abs(i-level[1]),i))
        if now-self.start>1000:self.done=True;return None
        if self.wield is not None:
            if obs['misc'][2]:return 32
            letter,self.wield=self.wield,None
            if 'what do you want to wield' in msg:return letter
        if self.loot.phase:
            key=self.loot.key(obs)
            if key is not None:return key
        if self.route.held_keys:
            key=self.route._next_prompt(obs)
            if key is not None:return key
        visible=[tuple(map(int,p)) for p in np.argwhere(np.isin(obs['glyphs'],SIGNS))]
        if visible and not int(b[25]) & nh.BL_MASK_HALLU:
            self.seen[level]=min(visible,key=lambda p:distance(p,pos))
        if self.phase=='jump':
            if obs['misc'][2]:return 32
            if 'what do you want to invoke' in msg:return self.orb
            if 'to what level' in msg:
                if self.number:return self.number.popleft()
                self.phase=None
                return 13
            self.phase=None
        if self.phase=='scry':
            if 'what do you want to use' in msg:return self.orb
            if 'what do you look for' in msg or 'what do you want to look for' in msg:return ord('&')
            if any(t in msg for t in ('sense the presence of monsters','monster of interest','vision is unclear')) and level not in self.seen:
                self.negative.add(level)
            if 'monster of interest' in msg or 'for instructions type' in msg:
                self.phase=None
                return 27
            if obs['misc'][2]:return 32
            self.phase=None
        if level in self.seen and 'orcus' in msg and any(t in msg for t in ('turns to stone','kill orcus','orcus dies')):
            self.dead[level]=self.seen[level]
        if any(obs['misc']) or int(b[25])&(nh.BL_MASK_STONE|nh.BL_MASK_CONF|nh.BL_MASK_STUN|nh.BL_MASK_HALLU):return None
        if level in self.dead:
            target=self.dead[level]
            if distance(pos,target)==1 and obs['glyphs'][target]==nh.GLYPH_STATUE_OFF+ORCUS:
                pick=next((l for l,s in bag if 'pick-axe' in s or 'mattock' in s),None)
                if pick:return self.route.queue(nh.Command.APPLY,(('what do you want',),pick),
                        (('direction','dig'),ord(DIRECTIONS[target[0]-pos[0],target[1]-pos[1]])))
            if pos==target:
                self.loot.floor[level,pos]='death wand'
                return self.loot.key(obs)
            return self._move(obs,level,pos,bag,target)
        if level in self.seen:
            target=self.seen[level]
            body=next(((l,s) for l,s in bag if 'cockatrice corpse' in s or 'chickatrice corpse' in s),None)
            weapon=body or next(((l,s) for l,s in bag if 'excalibur' in s),None)
            if weapon and distance(pos,target)<=6 and 'weapon in hand' not in weapon[1]:
                self.wield=weapon[0]
                return int(nh.Command.WIELD)
            if visible and distance(pos,target)==1:return ord(DIRECTIONS[target[0]-pos[0],target[1]-pos[1]])
            return self._move(obs,level,pos,bag,target)
        candidates=[i for i in self.schedule if (1,i) not in self.negative]
        if not candidates:self.done=True;return None
        goal=candidates[0];self.orb=next((l for l,s in bag if 'orb of fate' in s),None)
        if not self.orb:self.done=True;return None
        if level[1]!=goal:
            control=any('teleport control' in s and ('on right' in s or 'on left' in s) for _,s in bag)
            if control and now>=self.next_jump:
                self.next_jump=now+115;self.phase='jump';self.number=deque(map(ord,str(int(b[12])-level[1]+goal)))
                return int(nh.Command.INVOKE)
        elif not int(b[25]) & nh.BL_MASK_BLIND and now>=self.scry.get(level,-1):
            if any('orb of fate' in s and not re.search(r'\(\d+:0\)',s) for _,s in bag):
                self.scry[level]=now+35;self.phase='scry'
                return int(nh.Command.APPLY)
        return None
