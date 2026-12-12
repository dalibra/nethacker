"""Put the gloves back on before collecting any fresh petrifying corpse encountered on the return."""
import numpy as np
from nle import nethack as nh

from .endgame import inventory,position,text
from .postquest_home_stone import HomeStone
from .postquest_sanctum import BIRDS,CORPSES,petrifier
from .tower_route import DIRECTIONS,distance


class HomeBird:
    def __init__(self,reach,hunt=None):
        self.stone=HomeStone(reach)
        self.stone.loot.pickup_branches=(0,1,2,6)
        self.glove=None;self.last={};self.prayed=-1000;self.answer_prayer=False
        self.hunt=hunt
        self.answers=[]
        self.last_prey={}
        self.lizard_time=-100

    def queue(self,command,*answers):
        self.answers=list(answers)
        return int(command)

    def hunt_prey(self,obs,field,level,pos,gear,now,msg):
        glyphs=obs['glyphs']
        status=int(obs['blstats'][25])
        if status & (nh.BL_MASK_BLIND|nh.BL_MASK_HALLU|nh.BL_MASK_STONE):
            return None
        sight=[tuple(map(int,p)) for p in np.argwhere(np.isin(glyphs,tuple(BIRDS))) if distance(pos,p)<=6]
        if sight:
            self.last_prey[level]=min(sight,key=lambda p:distance(pos,p)),now
        elif level not in self.last_prey:
            return None
        last,when=self.last_prey[level]
        if now-when>3:
            return None
        if not sight and any(w in msg for w in ('kill the cockatrice','kill the chickatrice','cockatrice is killed','chickatrice is killed')):
            self.stone.confirmed[level,last]=now
        gloves=next(((l,s) for l,s in gear if 'gloves' in s or 'gauntlets' in s),None)
        if not gloves or any(petrifier(s) for _,s in gear):
            return None
        if 'being worn' not in gloves[1]:
            return self.queue(nh.Command.WEAR,(('what do you want',),gloves[0]))
        if self.stone.loot.phase or any(k[0]==level and k[1]==pos and now-t<5 for k,t in self.stone.confirmed.items()):
            return None
        if not sight:
            return None
        if self.hunt=='lizard' and status&(nh.BL_MASK_CONF|nh.BL_MASK_STUN) and now-self.lizard_time>40:
            cure=next((l for l,s in gear if 'lizard corpse' in s),None)
            if cure:
                self.lizard_time=now
                self.stone.needed=cure
                return int(nh.Command.EAT)
        sword=next(((l,s) for l,s in gear if 'excalibur' in s),None)
        if sword and 'weapon in hand' not in sword[1]:
            return self.queue(nh.Command.WIELD,(('what do you want',),sword[0]))
        dy,dx=last[0]-pos[0],last[1]-pos[1]
        direction=ord(DIRECTIONS[int(np.sign(dy)),int(np.sign(dx))])
        dist=distance(pos,last)
        if dist==1:return direction
        if self.hunt=='throw' and (not dy or not dx or abs(dy)==abs(dx)):
            dagger=next((l for l,s in gear if 'dagger' in s and 'wielded' not in s and 'weapon in hand' not in s),None)
            if dagger:return self.queue(nh.Command.THROW,(('what do you want',),dagger),(('direction',),direction))
        route=field.return_trip
        terrain=field.observed_trail.terrain.get(level)
        if terrain is not None:
            walk,diag,dis=route._field(obs,level,pos,terrain,gear)
            route.visits.setdefault(level,np.zeros_like(glyphs,dtype=np.uint16))
            if 0<dis[last]<=8:return route._step(obs,level,pos,terrain,gear,last,walk,diag,dis)
        return None

    def key(self,obs,field):
        level,pos=position(obs)
        if level[0]!=0:return None
        gear=inventory(obs);now=int(obs['blstats'][20])
        if not any('amulet of yendor' in s for _,s in gear):return None
        msg=text(obs['message']).lower();g=obs['glyphs']
        if self.answers:
            if obs['misc'][2]:return 32
            prompts,letter=self.answers.pop(0)
            if any(prompt in msg for prompt in prompts):return letter
            self.answers.clear()
        if petrifier(msg) and any(w in msg for w in ('see here','feel here','lying here')):
            self.last[level,pos]=now
            self.stone.confirmed[level,pos]=now
        if self.answer_prayer:
            if obs['misc'][2]:return 32
            self.answer_prayer=False
            if 'pray' in msg:return ord('y')
        if self.glove is not None:
            if obs['misc'][2]:return 32
            if 'what do you want' in msg:
                l=self.glove;self.glove=None;return l
            self.glove=None
        if (not any(obs['misc']) and int(obs['blstats'][21])>=3 and
            (petrifier(msg) or any(petrifier(s) for _,s in gear) or any(which==level and now-t<15 for (which,q),t in self.last.items()))):
            if now-self.prayed>700:
                self.prayed=now;self.answer_prayer=True;return int(nh.Command.PRAY)
            return None
        if (self.hunt and not any(obs['misc']) and self.stone.needed is None and
            self.stone.pending_weapon is None and self.stone.swing is None):
            action=self.hunt_prey(obs,field,level,pos,gear,now,msg)
            if action is not None:return action
        if self.hunt in ('recover','swift') and not any(obs['misc']) and int(obs['blstats'][25])&(nh.BL_MASK_CONF|nh.BL_MASK_STUN):
            gloves=any(('gloves' in s or 'gauntlets' in s) and 'being worn' in s for _,s in gear)
            if gloves and not int(obs['blstats'][25])&(nh.BL_MASK_HALLU|nh.BL_MASK_STONE):
                if (level,pos) in self.stone.confirmed and self.stone.confirmed[level,pos]>now-15 and self.stone.checked.get((level,pos),-1)<=now and not self.stone.loot.phase and not any(petrifier(s) for _,s in gear):
                    self.stone.loot.tile=(level,pos)
                    self.stone.loot.floor[level,pos]='stone'
                    self.stone.loot.phase='look'
                    self.stone.loot.remaining_keys=16
                    self.stone.loot.inspected=[]
                    self.stone.checked[level,pos]=now+15
                    return int(nh.Command.LOOK)
        action=self.stone.key(obs,field)
        if action is not None:return action
        for q in np.argwhere(np.isin(g,tuple(CORPSES)+tuple(BIRDS))):
            p=tuple(map(int,q))
            if distance(pos,p)<=5:self.last[level,p]=now
        if any(obs['misc']):return None
        gloves=next(((l,s) for l,s in gear if 'gloves' in s or 'gauntlets' in s),None)
        if gloves and 'being worn' not in gloves[1] and any(lev==level and now-t<=25 and distance(pos,p)<=5 for (lev,p),t in self.last.items()):
            self.glove=gloves[0];return int(nh.Command.WEAR)
        return None
