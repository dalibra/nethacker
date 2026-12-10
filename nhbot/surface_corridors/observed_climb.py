"""Use a known map scroll or a real crystal-ball survey, and test an ambiguous floor square for stairs."""
import re
import sys

import numpy as np
from nle import nethack as nh

from .artifact_loot import ArtifactLoot
from .endgame import inventory, position, text
from .tower_route import O, distance


class ScrollPile(ArtifactLoot):
    def _wanted(self, raw, bag, gold, level):
        return "scroll" in raw.lower() and "unpaid" not in raw.lower()


class ObservedClimb:
    def __init__(self, mode):
        self.mode=mode
        self.survey_used=False
        self.scanning=-1
        self.prompts=[]
        self.tested=set()
        self.known={}
        self.checked={}
        self.loot=ScrollPile()
        self.ring_after=-1
        self.tried_ring=False
        self.replayed=set()

    def queue(self, cmd, *steps):
        self.prompts=list(steps)
        return int(cmd)

    def key(self,obs,field):
        level,pos=position(obs)
        if level[0] not in (0,1) or level==field.tower.sanctum:
            return None
        b=obs["blstats"]
        now=int(b[20])
        bag=inventory(obs)
        g=obs["glyphs"]
        msg=text(obs["message"]).lower()
        route=field.return_trip
        if self.loot.phase:
            key=self.loot.key(obs)
            if key is not None:return key
        if self.prompts:
            if obs["misc"][2]:return 32
            expected,answer=self.prompts.pop(0)
            if expected in msg:return answer
            self.prompts.clear()
        if now<=self.scanning or ("sense the presence of" in msg and "scroll" in msg):
            visible=[]
            for glyph in field.known:
                obj=field.known[glyph]
                if obj.name in ("magic mapping","charging","gain level","teleportation","genocide"):
                    for q in np.argwhere(g==glyph):
                        p=tuple(map(int,q));self.known[level,p]=obj.name
                        visible.append((p,obj.name))
            if visible:
                print("Recognized supplies in ordinary sight",visible,file=sys.stderr)
            if "for instructions type" in msg:
                return 27
        memory=field.trail.terrain.get(level)
        if memory is not None and level not in self.replayed and level in field.seer.searched:
            self.replayed.add(level)
            chart=field.seer.searched[level]
            chart[memory!=0]=True
            for p in field.trail.paths[level]:
                y,x=p
                chart[max(0,y-1):y+2,max(0,x-1):x+2]=True
            down=np.argwhere(memory==O+24)
            if len(down)==1:field.seer.entry[level]=tuple(map(int,down[0]))
        if any(obs["misc"]) or route.motion.held_keys or route.cursor_mode or route.terrain_view.stage or field.seer.view.stage:
            return None
        if not int(b[25]) & (nh.BL_MASK_BLIND|nh.BL_MASK_HALLU):
            mapping=next((l for l,s in bag if "scroll" in s and "magic mapping" in s),None)
            if mapping and not field.trail.stairs[level] and not int(b[25]) & nh.BL_MASK_CONF:
                return self.queue(nh.Command.READ,("what do you want",mapping))
        if self.mode in ("scry","scry-late","lev-scry") and not self.survey_used and not int(b[25]) & (nh.BL_MASK_CONF|nh.BL_MASK_BLIND|nh.BL_MASK_HALLU):
            orb=next((l for l,s in bag if "orb of fate" in s and ":0)" not in s),None)
            enough=self.mode!="scry-late" or field.moat.center is not None and distance(pos,field.moat.center)>=14
            if orb and enough:
                self.survey_used=True;self.scanning=now+16
                return self.queue(nh.Command.APPLY,("what do you want",orb),("what do you look for",ord("?")))
        if self.mode.startswith("lev") and now>=self.ring_after and not self.tried_ring:
            lev=next(((l,s) for l,s in bag if "ring of levitation" in s),None)
            if lev and not any(w in lev[1] for w in ("on left","on right")):
                worn=[(l,s) for l,s in bag if "on left" in s or "on right" in s]
                if len(worn)==2:
                    former=next((l for l,s in worn if "teleport control" in s or "ring of conflict" in s),None)
                    self.ring_after=now+1
                    if former:return self.queue(nh.Command.REMOVE,("what do you want",former))
                else:
                    self.tried_ring=True
                    hand=ord("r" if any("on left" in s for _,s in worn) else "l")
                    return self.queue(nh.Command.PUTON,("what do you want",lev[0]),("ring-finger",hand))
        if memory is not None:
            known=[p for (which,p),name in self.known.items() if which==level and name=="magic mapping" and now>self.checked.get((level,p),-1)]
            if known:
                target=min(known,key=lambda p:distance(p,pos))
                if pos==target:
                    self.checked[level,pos]=now+100
                    self.loot.tile=level,pos
                    self.loot.floor[level,pos]="scroll"
                    self.loot.phase="look";self.loot.remaining_keys=20;self.loot.inspected=[]
                    return int(nh.Command.LOOK)
                walk,diag,dis=route._field(obs,level,pos,memory,bag)
                route.visits.setdefault(level,np.zeros_like(g,dtype=np.uint16))
                if dis[target]>=1:
                    return route._step(obs,level,pos,memory,bag,target,walk,diag,dis)
        if (level,pos) not in self.tested and memory is not None and not np.any(g==nh.GLYPH_SWALLOW_OFF) and int(memory[pos]) not in (O+24,O+54,O+55):
            self.tested.add((level,pos))
            return ord("<")
        return None
