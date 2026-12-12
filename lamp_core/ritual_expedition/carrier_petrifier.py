"""Recover a genuine petrifier encountered on the way back and use it with gloves."""
import re
import numpy as np
from nle import nethack as nh
from .endgame import inventory,kind,position,text
from .postbook_petrifier import PostbookPetrifier
from .ritual_petrifier import LIVE,DEAD,body
from .tower_route import DIRECTIONS,distance


class CarrierPetrifier:
    def __init__(self,hunt,ray):
        self.hunt=hunt;self.ray=ray;self.live={};self.fallen={};self.tested={}
        self.phase=None;self.item=None;self.direction=None;self.empty=set();self.tried=-1
        self.combat=PostbookPetrifier(False);self.selected=False
        self.bodies=set();self.acquired=-1;self.staging={};self.replacements=False

    def key(self,obs,tower,relics):
        level,pos=position(obs);b=obs['blstats'];now=int(b[20]);g=obs['glyphs'];msg=text(obs['message']).lower()
        if level[0]!=1 or not relics.dropped:return None
        bag=inventory(obs)
        if not any(kind(s)=='amulet' for _,s in bag) or not any('gloves' in s and 'being worn' in s for _,s in bag):return None
        reliable=not int(b[25])&nh.BL_MASK_HALLU
        birds=[]
        if reliable:
            birds=[tuple(map(int,p)) for p in np.argwhere(np.isin(g,tuple(LIVE)))]
            for p in birds:self.live[level,p]=now
            for p in np.argwhere(np.isin(g,tuple(DEAD))):
                p=tuple(map(int,p));self.fallen[level,p]=now
        if reliable and any(z in msg for z in ('cockatrice','chickatrice')):
            if 'corpse here' in msg or 'see here' in msg and 'corpse' in msg:self.fallen[level,pos]=now
            if any(z in msg for z in ('you kill','is killed','dies','is destroyed')):
                candidates=[(now-age,distance(pos,p),p) for (lv,p),age in self.live.items() if lv==level and 0<=now-age<=3 and distance(pos,p)<=8]
                if candidates:
                    p=min(candidates)[-1];self.fallen[level,p]=now
        if self.phase=='pick':
            rows=[text(row) for row in obs['tty_chars']]
            if any('pick up what' in r.lower() for r in rows):
                if not self.selected:
                    for row in rows:
                        m=re.search(r'\b([a-zA-Z])\s+-\s+(.*)',row)
                        if m and body(m[2].lower()):
                            self.selected=True
                            return ord(m[1])
                self.phase=None
                return 13 if self.selected else 27
            if obs['misc'][2]:return 32
            self.phase=None
        if self.phase in ('sword','ray','direction'):
            if obs['misc'][2]:return 32
            phase=self.phase;self.phase=None
            if phase=='sword' and 'what do you want to wield' in msg:return self.item
            if phase=='ray' and 'what do you want to zap' in msg:
                self.phase='direction';return self.item
            if phase=='direction' and 'direction' in msg:return self.direction
        if self.item and now-self.tried<=2 and 'nothing happens' in msg:self.empty.add(self.item)
        stone=next(((l,s) for l,s in bag if body(s)),None)
        bodies={l for l,s in bag if body(s)}
        if bodies-self.bodies:
            self.replacements=bool(self.bodies);self.acquired=now
        self.bodies=bodies
        fresh_floor=any(lv==level and now-age<=30 and (lv,p) not in self.tested and distance(pos,p)<=8 for (lv,p),age in self.fallen.items())
        renew=stone and self.acquired>=0 and now-self.acquired>=105 and (fresh_floor or any(distance(pos,p)<=8 for p in birds))
        if stone and not renew:
            combat=self.combat.key(obs)
            if combat is not None:return combat
            sword=next((l for l,s in bag if 'excalibur' in s or 'grayswandir' in s),None)
            if sword and 'weapon in hand' in stone[1] and not any(obs['misc']):
                self.phase='sword';self.item=sword
                return int(nh.Command.WIELD)
            return None
        if any(obs['misc']) or not reliable or int(b[25])&nh.BL_MASK_STONE:return None
        goals=[p for (lv,p),age in self.fallen.items() if lv==level and now-age<=50 and (level,p) not in self.tested and distance(pos,p)<=10]
        if goals:
            p=min(goals,key=lambda target:distance(pos,target))
            if p==pos:
                self.tested[level,p]=now;self.phase='pick';self.selected=False
                return int(nh.Command.PICKUP)
            if distance(pos,p)==1:return ord(DIRECTIONS[p[0]-pos[0],p[1]-pos[1]])
            return tower._move(obs,tower._update(obs,level,pos),level,pos,p,bag)
        if not self.hunt and not self.ray or not birds or int(b[25])&(nh.BL_MASK_CONF|nh.BL_MASK_STUN):return None
        target=min(birds,key=lambda q:distance(pos,q));d=distance(pos,target)
        if d>8:return None
        dy,dx=target[0]-pos[0],target[1]-pos[1]
        if renew and d<=2 and 'weapon in hand' in stone[1]:
            sword=next((l for l,s in bag if 'excalibur' in s or 'grayswandir' in s),None)
            if sword:
                self.phase='sword';self.item=sword;return int(nh.Command.WIELD)
        if self.ray and d>1 and (not dx or not dy or abs(dx)==abs(dy)) and now-self.tried>=3:
            for spell in ('wand of cold','wand of striking','wand of lightning','wand of magic missile'):
                ray=next((l for l,s in bag if spell in s and l not in self.empty and '(0:0)' not in s),None)
                if ray is not None:
                    self.phase='ray';self.item=ray;self.direction=ord(DIRECTIONS[int(np.sign(dy)),int(np.sign(dx))]);self.tried=now
                    return int(nh.Command.ZAP)
        if self.hunt:
            if d==1:return ord(DIRECTIONS[dy,dx])
            if int(b[10])>.4*int(b[11]):
                return tower._move(obs,tower._update(obs,level,pos),level,pos,target,bag)
        return None
