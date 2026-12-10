"""Sheathe Excalibur before an upward crossing when a demon can accept the carried gold."""
from nle import nethack as nh

from .endgame import inventory,position,text


class HomeGateArm:
    def __init__(self,material):
        self.material=material;self.next=None;self.cross=None;self.arrived=set()

    def key(self,obs,field):
        level,pos=position(obs)
        if level[0]!=1 or not hasattr(field,'observed_trail'):return None
        msg=text(obs['message']).lower();now=int(obs['blstats'][20])
        if self.next is not None:
            if obs['misc'][2]:return 32
            if 'what do you want' in msg:
                ans=self.next;self.next=None;return ans
            self.next=None
        if self.cross:
            where,source,t=self.cross
            if where==level and source==pos and now-t<=3 and not any(obs['misc']):
                return ord('<')
            if where!=level:self.arrived.add(level)
            self.cross=None
        if any(obs['misc']) or int(obs['blstats'][13])<=0:return None
        trail=field.observed_trail
        if pos not in trail.stairs[level] or (level,pos) in trail.side_exits or (level,pos) in trail.false_stairs:return None
        bag=inventory(obs)
        if not any('excalibur' in s and 'weapon in hand' in s for _,s in bag):return None
        names=('bell of opening','silver saber','elven dagger') if self.material=='silver' else ('elven dagger','bell of opening')
        for name in names:
            alternative=next((l for l,s in bag if name in s),None)
            if alternative:
                self.next=alternative;self.cross=level,pos,now
                return int(nh.Command.WIELD)
        return None
