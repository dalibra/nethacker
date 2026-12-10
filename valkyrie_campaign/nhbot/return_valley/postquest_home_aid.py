"""Use carried remedies for fatal conditions and spare ritual candles to see in Gehennom."""
import re

import numpy as np
from nle import nethack as nh

from .endgame import inventory,position,text


class HomeAid:
    def __init__(self,lighting):
        self.lighting=lighting
        self.prompts=[]
        self.retry={}
        self.last=-100
        self.trial={}
        self.using_horn=False

    def queue(self,key,*answers):
        self.prompts=list(answers)
        return int(key)

    def key(self,obs,field):
        level,pos=position(obs)
        if level[0]!=1 or level==field.tower.sanctum:return None
        msg=text(obs['message']).lower();now=int(obs['blstats'][20]);condition=int(obs['blstats'][25])
        if self.prompts:
            if obs['misc'][2]:return 32
            needed,answer=self.prompts.pop(0)
            if any(part in msg for part in needed):return answer
            self.prompts.clear()
        if any(obs['misc']):return None
        gear=inventory(obs)
        if self.using_horn:
            if 'nothing happens' in msg:self.trial[level]=3
            self.using_horn=False
        if condition&(nh.BL_MASK_FOODPOIS|nh.BL_MASK_TERMILL):
            leaf=next((l for l,s in gear if 'eucalyptus leaf' in s and 'cursed' not in s.split()),None)
            if leaf:return self.queue(nh.Command.EAT,(('what do you want',),leaf))
            heal=next((l for l,s in gear if 'potion' in s and ('full healing' in s or 'extra healing' in s) and 'cursed' not in s.split()),None)
            if heal:return self.queue(nh.Command.QUAFF,(('what do you want',),heal))
            horn=next((l for l,s in gear if 'unicorn horn' in s and 'cursed' not in s.split()),None)
            if horn:return self.queue(nh.Command.APPLY,(('what do you want',),horn))
        if self.lighting in ('restore','tonic'):
            horn=next((l for l,s in gear if 'unicorn horn' in s and 'cursed' not in s.split()),None)
            if horn and self.last<now and condition&(nh.BL_MASK_CONF|nh.BL_MASK_STUN|nh.BL_MASK_BLIND|nh.BL_MASK_HALLU):
                self.last=now
                return self.queue(nh.Command.APPLY,(('what do you want',),horn))
            if horn and self.lighting=='tonic' and self.trial.get(level,0)<3 and int(obs['blstats'][3])<18:
                y,x=pos;near=obs['glyphs'][max(0,y-2):y+3,max(1,x-2):x+3]
                if np.count_nonzero((near<nh.NUMMONS)|(near==nh.GLYPH_INVIS_OFF))<=1:
                    self.using_horn=True;self.trial[level]=self.trial.get(level,0)+1
                    return self.queue(nh.Command.APPLY,(('what do you want',),horn))
            return None
        if not self.lighting or condition&(nh.BL_MASK_CONF|nh.BL_MASK_HALLU|nh.BL_MASK_BLIND):return None
        if self.retry.get(level,0)>now:return None
        if any('(lit)' in s or re.search(r'candles? attached, lit',s) for _,s in gear):return None
        if self.lighting=='stairs':
            if not hasattr(field,'observed_trail') or pos not in field.observed_trail.stairs[level]:return None
        elif self.lighting=='calm':
            g=obs['glyphs'];y,x=pos
            seen=g[max(0,y-2):y+3,max(1,x-2):x+3]
            if np.count_nonzero((seen<nh.NUMMONS)|(seen==nh.GLYPH_INVIS_OFF))>1:return None
        if any(w in msg for w in ('flicker for a moment','flickers for a moment','no elbow room')):
            self.retry[level]=now+65;return None
        holder=next(((l,s) for l,s in gear if 'candelabrum' in s and 'cursed' not in s.split()),None)
        candle=next((l for l,s in gear if 'candle' in s and 'candelabrum' not in s and 'cursed' not in s.split()),None)
        if not holder and not candle:return None
        count=0
        if holder:
            match=re.search(r'(\d+) candles? attached',holder[1])
            if match:count=int(match[1])
        if holder and (count>=4 or count and not candle):
            self.retry[level]=now+30
            return self.queue(nh.Command.APPLY,(('what do you want',),holder[0]))
        if candle:
            self.retry[level]=now+1
            return self.queue(nh.Command.APPLY,(('what do you want',),candle),(('attach',),ord('y' if holder else 'n')))
        return None
