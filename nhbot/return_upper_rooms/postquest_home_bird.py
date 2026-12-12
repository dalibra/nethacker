"""Put the gloves back on before collecting any fresh petrifying corpse encountered on the return."""
import numpy as np
from nle import nethack as nh

from .endgame import inventory,position,text
from .postquest_home_stone import HomeStone
from .postquest_sanctum import BIRDS,CORPSES,petrifier
from .tower_route import distance


class HomeBird:
    def __init__(self,reach):
        self.stone=HomeStone(reach)
        self.stone.loot.pickup_branches=(0,1,2,6)
        self.glove=None;self.last={};self.prayed=-1000;self.answer_prayer=False

    def key(self,obs,field):
        level,pos=position(obs)
        if level[0]!=0:return None
        gear=inventory(obs);now=int(obs['blstats'][20])
        if not any('amulet of yendor' in s for _,s in gear):return None
        msg=text(obs['message']).lower();g=obs['glyphs']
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
