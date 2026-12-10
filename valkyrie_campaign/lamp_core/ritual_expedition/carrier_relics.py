"""After the invocation, leave the Book away from liches hunting the Amulet carrier."""
from nle import nethack as nh
from .endgame import inventory, kind, position, text


class CarrierRelics:
    def __init__(self, stage):
        self.stage=stage
        self.offering=None
        self.dropped=False
        self.retry=-1

    def key(self, obs, tower):
        if self.dropped or tower.sanctum is None or not self.stage:
            return None
        level,pos=position(obs)
        difference=tower.sanctum[1]-level[1]
        if level[0]!=1 or difference<({'ascent':0,'approach':1,'maze':3}[self.stage]):
            return None
        bag=inventory(obs)
        b=obs['blstats'];now=int(b[20]);msg=text(obs['message']).lower()
        if not any(kind(s)=='amulet' for _,s in bag):
            return None
        book=next((letter for letter,raw in bag if kind(raw)=='book'),None)
        if book is None:
            self.dropped=True
            return None
        if self.offering is not None:
            if obs['misc'][2]:
                return 32
            self.offering=None
            if 'what do you want to drop' in msg:
                return book
        if any(obs['misc']) or now<self.retry or int(b[25]) & (nh.BL_MASK_CONF|nh.BL_MASK_STUN):
            return None
        self.offering=book
        self.retry=now+12
        return int(nh.Command.DROP)
