"""Fly over hidden shafts on the ascent with a ring actually carried out of the dungeon."""
from nle import nethack as nh

from .endgame import inventory, position, text


class HoverReturn:
    def __init__(self,mode):
        self.mode=mode
        self.steps=[]
        self.failed=set()
        self.chosen=None
        self.last=-200
        self.probed=False

    def key(self,obs,field):
        level,pos=position(obs)
        if level[0] not in (0,1) or field.tower.sanctum is None or level[0]==1 and level[1]>=field.tower.sanctum[1]-1:
            return None
        b=obs["blstats"];msg=text(obs["message"]).lower();bag=inventory(obs);now=int(b[20])
        if self.chosen is not None and any(w in msg for w in ("seems to be cursed","it is cursed","it is stuck","can't remove","cannot remove","can't. it is cursed","you can't. it is cursed")):
            self.failed.add(self.chosen);self.chosen=None
        if self.steps:
            if obs["misc"][2]:return 32
            word,reply=self.steps.pop(0)
            if word in msg:return reply
            self.steps.clear()
        if any(obs["misc"]):return None
        field.return_trip.avoid_falls=True
        if self.mode=="trail" or int(b[25])&(nh.BL_MASK_LEV|nh.BL_MASK_FLY):return None
        lev=next(((l,s) for l,s in bag if "ring of levitation" in s),None)
        if not lev or lev[0] in self.failed or now-self.last<1:return None
        if "on right" in lev[1] or "on left" in lev[1]:return None
        occupied=[(l,s) for l,s in bag if "on left" in s or "on right" in s]
        if len(occupied)==2:
            wishes=("sustenance","slow digestion","teleport control","conflict") if self.mode=="battle" else ("conflict","teleport control","sustenance","slow digestion")
            select=next((l for wanted in wishes for l,s in occupied if wanted in s and l not in self.failed and "cursed" not in s.split()),None)
            if select is None:return None
            if self.chosen==select and now-self.last<4:
                self.failed.add(select)
                return None
            self.chosen=select;self.last=now;self.steps=[("what do you want",select)]
            return int(nh.Command.REMOVE)
        self.last=now
        self.steps=[("what do you want",lev[0]),("ring-finger",ord("r") if any("on left" in s for _,s in occupied) else ord("l"))]
        return int(nh.Command.PUTON)
