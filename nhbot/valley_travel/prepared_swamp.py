"""Retrieve a proven curative from a protected sack and use it during an engulfing attack."""
import numpy as np
from nle import nethack as nh
from .endgame import inventory,position,text
from .travel_pack import TravelPack
from .tower_route import O
from .swamp_escape import JUIBLEX

SICK=nh.BL_MASK_TERMILL|nh.BL_MASK_FOODPOIS


class PreparedSwamp:
    def __init__(self,style):
        self.style=style.split("-")
        self.pack=TravelPack()
        self.replies=[]
        self.opened=False
        self.last_open=-900
        self.failed=set()
        self.used=None
        self.seen=-900
        self.count=0
        self.cures=0
        self.expelled=-900
        self.treated_floor=None
        self.marked=False

    def command(self,cmd,*answers):
        self.replies=list(answers);return int(cmd)

    def key(self,obs,field):
        floor,pos=position(obs);b=obs["blstats"];turn=int(b[20]);g=obs["glyphs"]
        msg=text(obs["message"]).lower();gear=inventory(obs)
        if "you get expelled" in msg or "you survived that attempt on your life" in msg:self.expelled=turn
        if self.used and 'nothing happens' in msg:self.failed.add(self.used)
        if "juiblex" in msg or np.any(g==JUIBLEX):self.seen=turn
        if self.pack.phase:
            reply=self.pack.key(obs)
            if reply is not None:return reply
        if self.replies:
            if obs["misc"][2]:return 32
            snippet,value=self.replies.pop(0)
            if snippet in msg:return value
            self.replies.clear()
        if "sense your surroundings" in msg and "instructions type" in msg:return 27
        if any(obs["misc"]) or not any("amulet of yendor" in v for _,v in gear):return None
        sick=bool(int(b[25])&SICK)
        good=next((l for l,v in gear if "unicorn horn" in v and ("uncursed" in v or "blessed" in v)),None)
        bag=next((l for l,v in gear if "bag named #" in v and "empty" not in v and "cursed" not in v.split()),None)
        water=field.trail.terrain.get(floor)
        swamp=floor[0]==1 and field.tower.sanctum and floor[1]<=field.tower.sanctum[1]//2 and water is not None and np.count_nonzero(water==O+32)>=12
        lower=field.trail.terrain.get((floor[0],floor[1]-1))
        soon=floor[0]==1 and lower is not None and np.count_nonzero(lower==O+32)>=12 and "ahead" in self.style
        if bag and good is None and (sick or swamp or soon or turn-self.seen<20) and turn-self.last_open>=4:
            self.last_open=turn
            self.pack.result=None;self.pack.bag=bag;self.pack.word="uncursed unicorn horn";self.pack.phase="apply"
            self.pack.remaining=30
            return int(nh.Command.APPLY)
        swallowed=np.any((g>=nh.GLYPH_SWALLOW_OFF)&(g<nh.GLYPH_WARNING_OFF))
        at_stair=pos in field.trail.stairs[floor]
        if swallowed and (sick or turn-self.seen<25):
            self.count+=1
            if sick and good and ('inside' in self.style and (self.cures==0 or self.count%3==0)):
                self.cures+=1
                return self.command(nh.Command.APPLY,("what do you want",good))
            if at_stair or "release" in self.style and self.count>=2:
                for word in ('wand of digging','wand of opening','bell of opening','wand of teleportation'):
                    l=next((l for l,v in gear if word in v and ':0)' not in v and l not in self.failed),None)
                    if l:
                        self.used=l
                        if word.startswith('bell'):return self.command(nh.Command.APPLY,("what do you want",l))
                        return self.command(nh.Command.ZAP,("what do you want",l),("direction",ord("h")))
            return ord("h")
        self.count=0;self.cures=0
        if at_stair and 0<=turn-self.expelled<6 and (not sick or "stairs" in self.style):
            return ord("<")
        if sick and good:
            self.treated_floor=floor
            return self.command(nh.Command.APPLY,("what do you want",good))
        if at_stair and swamp and (turn-self.seen<30 or self.treated_floor==floor):
            return ord("<")
        return None
