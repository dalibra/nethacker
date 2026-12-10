"""Recover a freshly observed petrifying corpse and use it against vulnerable opponents."""
import numpy as np
from nle import nethack as nh
from .endgame import inventory, position, text
from .stone_field import BIRDS, CORPSES, STONE_PROOF, StoneLoot, petrifier
from .tower_route import DIRECTIONS, distance


NAMES = {i:nh.permonst(i).mname.lower() for i in range(nh.NUMMONS)}
PRINCES = {i for i,s in NAMES.items() if s in ("orcus","yeenoghu","demogorgon","baalzebub","geryon","asmodeus",
                                                 "wizard of yendor","minotaur","master mind flayer","titan","balrog")}


class AscentPetrifier:
    def __init__(self,mode):
        self.mode=mode
        self.live={}
        self.meat={}
        self.ignore={}
        self.loot=StoneLoot()
        self.replies=[]
        self.attacked=None
        self.gate={}
        self.welded=False

    def command(self,key,*replies):
        self.replies=list(replies)
        return int(key)

    def key(self,obs,field):
        level,pos=position(obs)
        if level[0] not in (0,1,6) or field.tower.sanctum is None:
            return None
        b=obs["blstats"]; now=int(b[20]); msg=text(obs["message"]).lower();g=obs["glyphs"]
        gear=inventory(obs)
        if not any("amulet of yendor" in s for _,s in gear):
            return None
        if self.attacked is not None and "really attack" in msg:
            self.ignore[level,self.attacked]=now+80
            self.attacked=None
            return ord("n")
        if "welded" in msg or "welds itself" in msg:
            self.welded=True
        if self.replies:
            if obs["misc"][2]:return 32
            word,reply=self.replies.pop(0)
            if word in msg:return reply
            self.replies.clear()
        if self.loot.phase:
            reply=self.loot.key(obs)
            if reply is not None:return reply
        if int(b[25])&(nh.BL_MASK_BLIND|nh.BL_MASK_HALLU|nh.BL_MASK_CONF|nh.BL_MASK_STUN|nh.BL_MASK_SLIME|nh.BL_MASK_STONE):
            return None
        birds=[tuple(map(int,p)) for p in np.argwhere(np.isin(g,tuple(BIRDS))) if distance(pos,p)<=8]
        for p in birds:
            self.live[level,p]=now
        if "cockatrice" in msg or "chickatrice" in msg:
            if any(w in msg for w in ("you kill","is killed"," dies")):
                for (floor,q),t in self.live.items():
                    if floor==level and now-t<=2:self.meat[level,q]=now
            if petrifier(msg) and "here" in msg:self.meat[level,pos]=now
        for p in np.argwhere(np.isin(g,CORPSES)):
            self.meat[level,tuple(map(int,p))]=now
        if any(obs["misc"]):return None
        self.gate.setdefault(level,(pos,now))
        blade=next(((l,s) for l,s in gear if petrifier(s)),None)
        gloves=next(((l,s) for l,s in gear if "gloves" in s or "gauntlets" in s),None)
        wield=next((s for _,s in gear if "weapon in hand" in s),"")
        self.welded|="cursed" in wield.split()
        if not gloves or self.welded:return None
        near=[p for (lv,p),t in self.meat.items() if lv==level and now-t<=38 and self.ignore.get((lv,p),-1)<=now and distance(pos,p)<=10]
        if "being worn" not in gloves[1]:
            if (blade or birds or near) and self.ignore.get((level,"gloves"),-1)<=now:
                self.ignore[level,"gloves"]=now+8
                return self.command(nh.Command.WEAR,("what do you want",gloves[0]))
            return None
        threats=[]
        y,x=pos
        for (dy,dx),ch in DIRECTIONS.items():
            q=y+dy,x+dx
            if 0<=q[0]<g.shape[0] and 1<=q[1]<g.shape[1] and self.ignore.get((level,q),-1)<=now:
                who=int(g[q])
                if who in NAMES and who not in STONE_PROOF or who==nh.GLYPH_INVIS_OFF and "invisible" in msg:
                    threats.append((who not in PRINCES,who in BIRDS,q,ch))
        if blade and threats:
            if "weapon in hand" not in blade[1]:return self.command(nh.Command.WIELD,("what do you want",blade[0]))
            _,_,q,ch=min(threats)
            self.attacked=q
            return ord(ch)
        route=field.return_trip
        terrain=field.trail.terrain.get(level)
        if not blade and near:
            target=min(near,key=lambda p:distance(pos,p))
            if pos==target:
                self.loot.tile=level,pos
                self.loot.floor[level,pos]="stone"
                self.loot.phase="look"
                self.loot.remaining_keys=16
                self.loot.inspected=[]
                self.ignore[level,pos]=now+28
                return int(nh.Command.LOOK)
        elif not blade and birds and int(b[10])*3>int(b[11]):
            target=min(birds,key=lambda p:distance(pos,p))
            sword=next(((l,s) for l,s in gear if "excalibur" in s),None)
            if sword and "weapon in hand" not in sword[1] and distance(pos,target)<=3:
                return self.command(nh.Command.WIELD,("what do you want",sword[0]))
            if distance(pos,target)==1:
                return ord(DIRECTIONS[target[0]-y,target[1]-x])
        else:
            if "rest" in self.mode and level[0]==6 and not blade and now-self.gate[level][1]<110 and not threats and int(b[10])*3>int(b[11])*2:
                return ord(".")
            return None
        if terrain is None or route is None:return None
        walk,diag,dis=route._field(obs,level,pos,terrain,gear)
        if dis[target]<=0:return None
        route.visits.setdefault(level,np.zeros_like(g,dtype=np.uint16))
        return route._step(obs,level,pos,terrain,gear,target,walk,diag,dis)
