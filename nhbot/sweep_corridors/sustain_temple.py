"""Use visible food and travel rings while carrying a petrifier near the temple."""
import re

import numpy as np
from nle import nethack as nh

from .endgame import inventory, position, text
from .stone_field import petrifier


SAFE_MEAT = {"wraith","yeti","leocrotta","red naga","forest centaur","hill giant","stone giant",
             "fire giant","frost giant","ettin","titan","titanothere","baluchitherium","minotaur",
             "horse","warhorse","unicorn","ogre","ogre lord","ogre king","owlbear","carnivorous ape",
             "rock troll","troll","Olog-hai","baby red dragon","red dragon","gray dragon",
             "silver dragon","blue dragon","purple worm","long worm","balrog","jabberwock","ettin mummy",
             "giant beetle","killer bee","fire ant","soldier ant","giant ant","guardian naga"}
FORAGE = {nh.GLYPH_BODY_OFF+i:nh.permonst(i).mname.lower() for i in range(nh.NUMMONS)
          if nh.permonst(i).mname in SAFE_MEAT}
FOOD = ("ration","lembas wafer","apple","orange","melon","pancake","royal jelly","cream pie")
RATIONS = {nh.GLYPH_OBJ_OFF+i for i in range(nh.NUM_OBJECTS)
           if (nh.objdescr.from_idx(i).oc_name or "").lower() in {"food ration","cram ration","fortune cookie","orange","melon","pancake","lump of royal jelly","candy bar"}}


class Sustain:
    def __init__(self, plan):
        self.plan = plan
        self.prompts=[]
        self.ring_attempt=-1
        self.used_ring=False
        self.horn_attempt=-1
        self.floor={}
        self.missed={}
        self.selecting=False
        self.last_food=-999
        self.tracing=False

    def keys(self, action, *answers):
        self.prompts=list(answers)
        return int(action)

    def key(self, obs, tower, active):
        level,pos=position(obs)
        if level!=tower.sanctum:
            return None
        bag=inventory(obs)
        b=obs["blstats"]
        now=int(b[20])
        glyphs=obs["glyphs"]
        msg=text(obs["message"]).lower()
        if not active:
            return None
        if not self.tracing:
            self.tracing=True
            for y,x in np.argwhere((glyphs>=nh.GLYPH_BODY_OFF)&(glyphs<nh.GLYPH_BODY_OFF+nh.NUMMONS)):
                if max(abs(y-pos[0]),abs(x-pos[1])) < 15:
                    print("Seen corpse",tuple(map(int,(y,x))),nh.permonst(int(glyphs[y,x])-nh.GLYPH_BODY_OFF).mname,file=__import__('sys').stderr)
            print("Visible supplies", [(chr(k),s) for k,s in bag if "horn" in s or "ring" in s],file=__import__('sys').stderr)
        if self.prompts:
            if obs["misc"][2]:
                return ord(' ')
            kind,key=self.prompts.pop(0)
            if kind in msg:
                return key
            self.prompts.clear()
        if self.selecting:
            if obs["misc"][2]:
                return ord(' ')
            if "eat it?" in msg or "eat one?" in msg:
                return ord('y') if ("corpse" not in msg or any(x.lower()+" corpse" in msg for x in SAFE_MEAT)) else ord('n')
            if "what do you want to eat" in msg:
                self.selecting=False
                item=next((l for l,s in bag if any(w in s for w in FOOD)),None)
                return item or 27
            self.selecting=False
        if any(obs["misc"]):
            return None
        sustained=next(((l,s) for l,s in bag if "slow digestion" in s or "#sustenance" in s),None)
        if self.plan in ("ring-control","ring-conflict","horn-ring","forage-ring","drop-conflict") and now>self.ring_attempt and not self.used_ring:
            if sustained and not ("on left" in sustained[1] or "on right" in sustained[1]):
                worn=[(l,s) for l,s in bag if "on left" in s or "on right" in s]
                if len(worn)==2:
                    word="conflict" if self.plan in ("ring-conflict","drop-conflict") else "questcompass"
                    old=next(((l,s) for l,s in worn if word in s or word=="questcompass" and "teleport control" in s),None)
                    if not old:
                        old=next((it for it in worn if ("on right" if word=="conflict" else "on left") in it[1]),None)
                    if old and "cursed" not in old[1].split():
                        self.ring_attempt=now+1
                        return self.keys(nh.Command.REMOVE,("what do you want",old[0]))
                else:
                    hand=ord('r' if any("on left" in s for _,s in worn) else 'l')
                    self.used_ring=True
                    return self.keys(nh.Command.PUTON,("what do you want",sustained[0]),("ring-finger",hand))
        if self.plan in ("horn","horn-ring","horn-forage") and self.horn_attempt<0:
            horn=next((l for l,s in bag if ("horn of plenty" in s or re.search(r"(?:^a|^an|uncursed|blessed) horn(?:$| \()",s))
                       and not re.search(r"\(\d+:0\)",s)),None)
            if horn:
                self.horn_attempt=now
                return self.keys(nh.Command.APPLY,("what do you want",horn))
        if self.plan in ("horn","horn-forage","forage","forage-ring","horn-ring") and int(b[21])>=2:
            for y,x in np.argwhere(np.isin(glyphs,tuple(FORAGE)+tuple(RATIONS))):
                self.floor[int(y),int(x)] = now
            if any(w in msg for w in ("food spills out","something falls out","some food",
                                     "you see here a food","you see here an orange")):
                self.floor[pos]=now
            if pos in self.floor and now>=self.missed.get(pos, -1):
                self.missed[pos]=now+40
                self.selecting=True
                return int(nh.Command.EAT)
            near=[p for p,t in self.floor.items() if now-t<45 and now>=self.missed.get(p,-1)
                  and max(abs(p[0]-pos[0]),abs(p[1]-pos[1]))<=6]
            if near:
                p=min(near,key=lambda q:max(abs(q[0]-pos[0]),abs(q[1]-pos[1])))
                terrain=tower._update(obs,level,pos)
                return tower._move(obs,terrain,level,pos,p,bag)
        return None
