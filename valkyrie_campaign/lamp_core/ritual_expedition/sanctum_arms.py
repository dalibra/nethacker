"""Select a weapon and complete the corresponding attack, even when a light is extinguished."""
import numpy as np
from nle import nethack as nh
from .endgame import inventory,kind,position,text
from .tower_route import DIRECTIONS


class SanctumArms:
    def __init__(self):
        self.letter=None
        self.last=None
        self.declined={}
        self.invisible=None
        self.probed={}

    def key(self,obs,tower):
        level,pos=position(obs);b=obs['blstats'];now=int(b[20]);msg=text(obs['message']).lower()
        if level!=tower.sanctum:return None
        if self.letter is not None:
            if obs['misc'][2]:return 32
            letter=self.letter;self.letter=None
            if 'what do you want to wield' in msg:return letter
        if self.last and 'really attack' in msg:
            if 'high priest of moloch' in msg and tower.priest_angry:return ord('y')
            self.declined[self.last]=now+20
            return ord('n')
        if self.invisible is not None:
            if obs['misc'][2]:return 32
            k,self.invisible=self.invisible,None
            if 'direction' in msg:return k
        if self.last and 'high priest' in msg and any(w in msg for w in ('turns to stone','you kill','dies')):
            tower.drop_goals[level]=self.last;tower.book_loot.witnessed_amulets.add((level,self.last));tower.book_loot.floor[level,self.last]='amulet'
        if any(obs['misc']) or int(b[25])&(nh.BL_MASK_HALLU|nh.BL_MASK_STONE):return None
        gear=inventory(obs)
        if any(kind(s)=='amulet' for l,s in gear):return None
        glove=any('being worn' in s and ('gloves' in s or 'gauntlets' in s) for _,s in gear)
        stone=next(((l,s) for l,s in gear if 'cockatrice corpse' in s or 'chickatrice corpse' in s),None)
        sword=next(((l,s) for l,s in gear if 'excalibur' in s or 'grayswandir' in s),None)
        if not glove or not stone or not sword:return None
        g=obs['glyphs'];target=None;choices=[]
        swallow=g[(g>=nh.GLYPH_SWALLOW_OFF)&(g<nh.GLYPH_WARNING_OFF)]
        if swallow.size:
            mon=nh.permonst((int(swallow[0])-nh.GLYPH_SWALLOW_OFF)//8)
            target=((not bool(mon.mresists&0x80)),ord('h'),None,False)
        for (dy,dx),key in DIRECTIONS.items():
            p=(pos[0]+dy,pos[1]+dx)
            if not (0<=p[0]<g.shape[0] and 0<p[1]<g.shape[1]) or self.declined.get(p,-1)>=now:continue
            val=int(g[p]);hidden=val==nh.GLYPH_INVISIBLE or nh.GLYPH_WARNING_OFF+4<=val<nh.GLYPH_STATUE_OFF
            if hidden:
                if self.probed.get(p,-1)>=now:continue
                choices.append(((1,0,1),True,ord(key),p,True))
            elif 0<=val<nh.NUMMONS:
                mon=nh.permonst(val);name=mon.mname
                if name in ('shopkeeper','watchman','watch captain') or name.startswith(('high priest','high priestess')) and not tower.priest_angry:continue
                vulnerable=not bool(mon.mresists&0x80)
                if not vulnerable and name in ('wraith','ghost'):
                    continue
                priority=(3 if name in ('high priest','high priestess','Wizard of Yendor') else 2 if vulnerable else 0,
                          int(name.endswith(('mind flayer','naga'))),mon.difficulty)
                choices.append((priority,vulnerable,ord(key),p,False))
        if target is None and choices:
            _,*target=max(choices,key=lambda item:item[0])
        desired=(stone if target and target[0] else sword)
        if 'weapon in hand' not in desired[1]:
            self.letter=desired[0]
            return int(nh.Command.WIELD)
        if target:
            _,key,self.last,hidden=target
            if hidden:
                self.probed[self.last]=now;self.invisible=key
                return ord('F')
            return key
        return None
