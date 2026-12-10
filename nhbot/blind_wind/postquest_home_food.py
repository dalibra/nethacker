"""Conserve remaining rations and eat meat from a creature witnessed alive moments earlier."""
import numpy as np
from nle import nethack as nh

from .endgame import inventory, position, text
from .tower_route import distance


FOOD=('food ration','k-ration','c-ration','lembas','royal jelly','pancake','cream pie','apple','orange','carrot','melon')
GAME={i for i in range(nh.NUMMONS) if any(name in nh.permonst(i).mname.lower() for name in (
    'minotaur','baluchitherium','titanothere','mastodon','mumak','leocrotta','owlbear','jabberwock','zruty',
    'hill giant','fire giant','frost giant','storm giant','stone giant','hill orc','ogre','umber hulk','floating eye',
    'red dragon','blue dragon','white dragon','silver dragon','black dragon','gray dragon','xorn','warg','wolf','ettin'))}


class HomeFood:
    def __init__(self,rations):
        self.rations=rations
        self.dinner=None
        self.on_ground=False
        self.steps=[]
        self.wear_after=-1
        self.recent={}
        self.food={}
        self.tin_until=-1
        self.tin_after=-1
        self.meat_name=''
        self.last_harm=-100

    def key(self,obs,field):
        level,pos=position(obs)
        if level[0] not in (0,1) or field.tower.sanctum is None or level==field.tower.sanctum:
            return None
        b=obs['blstats'];now=int(b[20]);hunger=int(b[21]);g=obs['glyphs'];msg=text(obs['message']).lower()
        if any(w in msg for w in (' hits!',' bites!',' touches you!',' kicks!',' casts a spell at you',' thrusts ','faint from lack of food')):
            self.last_harm=now
        if 'stop opening the tin' in msg:
            self.tin_after=now+15
        if self.dinner is not None:
            if obs['misc'][2]:
                return 32
            if 'eat' in msg and '[yn' in msg:
                answer=ord('y') if self.on_ground and self.meat_name+' corpse' in msg else ord('n')
                if answer==ord('y'):
                    self.food.pop((level,pos),None)
                    self.dinner=None
                return answer
            if 'what do you want' in msg:
                if self.on_ground:
                    self.food.pop((level,pos),None)
                result=self.dinner;self.dinner=None
                return result
            self.dinner=None
        if 'eat' in msg and '[yn' in msg and now<=self.tin_until:
            bad=any(k in msg for k in ('cockatrice','chickatrice','green slime','human','doppelganger','rotten','poison'))
            return ord('n' if bad else 'y')
        if self.steps:
            if obs['misc'][2]:
                return 32
            expect,value=self.steps.pop(0)
            if expect in msg:
                return value
            self.steps.clear()
        if any(w in msg for w in ("anything to eat","nothing here to eat")):
            self.food.pop((level,pos),None)
        previous=dict(self.recent)
        if not int(b[25])&(nh.BL_MASK_HALLU|nh.BL_MASK_BLIND):
            for p in np.argwhere(np.isin(g,tuple(GAME))):
                q=tuple(map(int,p));self.recent[level,q]=now,int(g[q])
            for p in np.argwhere((g>=nh.GLYPH_BODY_OFF)&(g<nh.GLYPH_BODY_OFF+nh.NUMMONS)):
                q=tuple(map(int,p));species=int(g[q])-nh.GLYPH_BODY_OFF
                live=previous.get((level,q))
                if species in GAME and live and live[1]==species and now-live[0]<=3:
                    self.food[level,q]=now,nh.permonst(species).mname.lower()
        if any(obs['misc']):
            return None
        bag=inventory(obs)
        normal=[(l,s) for l,s in bag if any(f in s for f in FOOD)]
        amount=sum(int(s.split()[0]) if s.split()[0].isdigit() else 1 for _,s in normal)
        slow=next(((l,s) for l,s in bag if 'slow digestion' in s or '#sustenance' in s),None)
        available=any('scroll' in s and 'teleportation' in s and 'cursed' not in s.split() for _,s in bag)
        if slow and not any(word in slow[1] for word in ('on left','on right')) and amount<=self.rations and now>=self.wear_after:
            if level!=(field.tower.sanctum[0],field.tower.sanctum[1]-1) or not available:
                worn=[(l,s) for l,s in bag if 'on left' in s or 'on right' in s]
                self.wear_after=now+3
                if len(worn)<2:
                    hand=ord('r') if any('on left' in s for _,s in worn) else ord('l')
                    self.steps=[('what do you want',slow[0]),('ring-finger',hand)]
                    return int(nh.Command.PUTON)
                remove=next((l for l,s in worn if 'teleport control' in s or '#questcompass' in s),None)
                if remove:
                    self.steps=[('what do you want',remove)]
                    return int(nh.Command.REMOVE)
        if hunger<1:
            return None
        meat=self.food.get((level,pos))
        if meat and meat[0]+30>=now and hunger<4 and (hunger>=2 or amount<=2):
            self.on_ground=True;self.meat_name=meat[1];self.dinner=27
            return int(nh.Command.EAT)
        if amount<=1 and (hunger>=2 or now-self.last_harm>3):
            choices=[p for (which,p),(t,_) in self.food.items() if which==level and now-t<=24 and distance(pos,p)<=4]
            route=field.return_trip;terrain=route.motion.mem.get(level)
            if choices and terrain is not None:
                target=min(choices,key=lambda p:distance(p,pos));walk,diag,dis=route._field(obs,level,pos,terrain,bag)
                route.visits.setdefault(level,np.zeros_like(g,dtype=np.uint16))
                if 0<dis[target]<=6:
                    return route._step(obs,level,pos,terrain,bag,target,walk,diag,dis)
        if hunger<2:
            return None
        if normal:
            choice=normal[0][0]
        else:
            td=next(((l,s) for l,s in bag if 'tripe ration' in s or 'wolfsbane' in s),None)
            if td is None and now>=self.tin_after and now-self.last_harm>3:
                td=next(((l,s) for l,s in bag if ' tin' in ' '+s and 'tin opener' not in s),None)
            if td is None:return None
            choice,s=td
            if 'tin' in s:
                self.tin_until=now+55
        self.on_ground=False;self.dinner=choice
        return int(nh.Command.EAT)
