"""Open the observed chests on Vlad II and wear a medically identified life-saving amulet."""
import numpy as np
from nle import nethack as nh
from .endgame import inventory,position,text
from .tower_route import TowerRoute,LANDMARKS,O,DIRECTIONS,distance
from .travel_pack import TravelPack

CHESTS=tuple(nh.GLYPH_OBJ_OFF+i for i in range(nh.NUM_OBJECTS) if nh.OBJ_NAME(nh.objclass(i)) in ("chest","large box"))


class VladMedicine:
    def __init__(self,style):
        self.style=style.split("-")
        self.movement=TowerRoute()
        self.loot=TravelPack()
        self.checked=set()
        self.spotted=set()
        self.tries={}
        self.tile=None
        self.last=None
        self.replies=[]
        self.started=False
        self.done=False
        self.arm=None
        self.prayed=False
        self.uncurse_tried=False
        self.pause={}
        self.at=-1

    def command(self,key,*replies):
        self.replies=list(replies);return int(key)

    def key(self,obs,field):
        if self.done:return None
        level,pos=position(obs);b=obs["blstats"];now=int(b[20]);msg=text(obs["message"]).lower()
        gear=inventory(obs);g=obs['glyphs']
        if self.replies:
            if obs["misc"][2]:return 32
            word,value=self.replies.pop(0)
            if word in msg:return value
            self.replies.clear()
        if self.loot.phase:
            key=self.loot.key(obs)
            if key is not None:return key
        if self.movement.held_keys:
            key=self.movement._next_prompt(obs)
            if key is not None:return key
        if self.started and level[0]!=6 and self.arm:
            self.done=True;return None
        life=next(((l,v)for l,v in gear if "amulet of life saving" in v),None)
        if life:
            self.arm=life[0]
            if "being worn" not in life[1] and not any(obs["misc"]):
                worn=next(((l,s) for l,s in gear if "amulet" in s and "being worn" in s),None)
                if worn:return self.command(nh.Command.REMOVE,("what do you want",worn[0]))
                return self.command(nh.Command.PUTON,("what do you want",self.arm))
        if any(obs["misc"]):return None
        if level[0]!=6:
            if self.started or self.arm or not hasattr(field,"side_stairs") or not any("amulet of yendor" in s for _,s in gear):return None
            for lev,target in field.side_stairs.rejected:
                if lev!=level or level[0]!=1 or not any(key[0]==6 for key in field.trail.terrain):continue
                if pos==target:return ord("<")
                if distance(pos,target)>32 and "detour" not in self.style:return None
                route=field.return_trip;seen=field.trail.terrain.get(lev)
                if route is None or seen is None:return None
                route.visits.setdefault(lev,np.zeros_like(g,dtype=np.uint16))
                walk,diag,dist=route._field(obs,lev,pos,seen,gear)
                if dist[target]>=0:return route._step(obs,lev,pos,seen,gear,target,walk,diag,dist)
            return None
        self.started=True
        tr=self.movement
        if level!=self.last:
            tr.landing.setdefault(level,pos)
            if level in field.trail.terrain:
                tr.mem[level]=field.trail.terrain[level].copy()
            tr.last=self.last
            self.last=level
        seen=tr._update(obs,level,pos);layout=tr._layout(level,pos,seen)
        if layout is None:return None
        if "pray" in self.style and not self.prayed and (int(b[10])*2<int(b[11]) or int(b[25])&(nh.BL_MASK_TERMILL|nh.BL_MASK_FOODPOIS)):
            self.prayed=True
            return self.command(nh.Command.PRAY,("pray",ord("y")))
        if self.tile is not None:
            if self.loot.result=="checked":
                self.checked.add(self.tile);self.tile=None;self.loot.result=None
            elif self.loot.result=="locked" and pos==self.tile:
                self.loot.result=None
                key=tr._item(gear,["skeleton key","lock pick"])
                if key and self.tries.get(("unlock",pos),0)<3:
                    self.tries["unlock",pos]=self.tries.get(("unlock",pos),0)+1
                    return tr.queue(nh.Command.APPLY,(("what do you want",),key),(("direction",),ord(".")),(("unlock","pick its lock"),ord("y")))
                self.checked.add(pos);self.tile=None
        if "duel" in self.style and int(b[10])*4>int(b[11]) and not int(b[25])&(nh.BL_MASK_HALLU|nh.BL_MASK_BLIND):
            from .stone_field import petrifier,STONE_PROOF
            armed=next((s for l,s in gear if "weapon in hand" in s),"")
            x,y=pos[1],pos[0]
            for (dy,dx),ch in DIRECTIONS.items():
                cell=y+dy,x+dx
                if not(0<=cell[0]<g.shape[0] and 1<=cell[1]<g.shape[1]):continue
                who=int(g[cell])
                if who<nh.NUMMONS and ("excalibur" in armed or petrifier(armed) and who not in STONE_PROOF):
                    if any(s in nh.permonst(who).mname.lower() for s in ("dog","kitten","pony","unicorn")):continue
                    return ord(ch)
        name,(top,left),grid=layout
        if level[1]==2 and not self.arm:
            for q in np.argwhere(np.isin(g,CHESTS)):self.spotted.add(tuple(map(int,q)))
            if "chest" in msg and "here" in msg:self.spotted.add(pos)
            if "chest" in msg and "locked" in msg:self.spotted.add(pos)
            niches={(top+y,left+x) for y,x in ((1,3),(1,7),(1,11),(3,1),(3,13),(7,1),(7,13),(9,3),(9,7),(9,11))}
            goals=[q for q in niches if q not in self.checked and self.pause.get(q,-1)<=now]
            goals.sort(key=lambda q:(q not in self.spotted,distance(pos,q),q))
            for q in goals:
                if q==pos:
                    if self.tries.get(q,0)>=4:self.checked.add(q);continue
                    self.tile=q;self.tries[q]=self.tries.get(q,0)+1
                    key=self.loot.loot_candles();self.loot.word="amulet"
                    return key
                step=tr._move(obs,seen,level,pos,q,gear)
                if step is not None:return step
                self.pause[q]=now+1
            if goals:return None
        feat=25 if level[1]==3 and not self.arm else (24 if level[1]==3 else 26)
        if feat not in LANDMARKS[name]:return None
        lx,ly=LANDMARKS[name][feat];target=top+ly,left+lx
        if pos==target:return ord("<" if feat==25 else ">")
        return tr._move(obs,seen,level,pos,target,gear)
