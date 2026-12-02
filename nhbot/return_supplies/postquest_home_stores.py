"""Collect observed consumables and open visible boxes on the final ascent."""
from collections import defaultdict
import re

import numpy as np
from nle import nethack as nh

from nhbot import objects
from .artifact_loot import ArtifactLoot
from .endgame import inventory,position,text
from .postquest_sanctum import petrifier
from .tower_route import distance
from .travel_pack import TravelPack


DESIRABLE=('wand of death','wand of digging','wand of teleportation','potion of full healing',
           'potion of extra healing','potion of healing','wand','scroll','potion','unicorn horn',
           'lembas','food ration','k-ration','c-ration','royal jelly','tripe ration','tinning kit')


class Supplies(ArtifactLoot):
    def _wanted(self,raw,bag,gold,level):
        name=raw.lower()
        return not any(s in name for s in ('for sale','zorkmid','unpaid')) and any(s in name for s in DESIRABLE)


class BoxContents(TravelPack):
    def key(self,obs):
        if self.phase in ('class','select'):
            rows=[bytes(row).decode('latin1').strip().lower() for row in obs['tty_chars']]
            choices=[row for row in rows if re.search(r'\b[a-z] - ',row)]
            self.word=next((w for w in DESIRABLE if any(w in row for row in choices)),self.word)
        return super().key(obs)


class HomeStores:
    def __init__(self,style):
        self.style=style
        self.loot=Supplies()
        self.loot.pickup_branches=(0,4)
        self.box=BoxContents()
        self.points={}
        self.checked=defaultdict(int)
        self.box_tile=None
        self.needs_key=None
        self.dialog=[]
        self.attempts=defaultdict(int)
        self.tried_wands=set()
        self.last_wand=None
        self.last_call=-100
        self.names={}

    def queue(self,command,*answers):
        self.dialog=list(answers)
        return int(command)

    def object_name(self,field,glyph):
        manager=field.driver._agent.inventory.item_manager
        obj=manager.glyph_to_object.get(glyph)
        if obj is not None:return obj.name
        if glyph not in self.names:
            possibilities=objects.possibilities_from_glyph(glyph)
            self.names[glyph]=possibilities[0].name if len(possibilities)==1 else ''
        return self.names[glyph]

    def key(self,obs,field):
        level,pos=position(obs)
        b=obs['blstats']
        if level[0] not in (0,4) or level[0]==0 and level[1]>(3 if self.style=='late' else 7):
            return None
        now=int(b[20])
        msg=text(obs['message']).lower()
        gear=inventory(obs)
        if not any('amulet of yendor' in s for _,s in gear):return None
        if self.last_wand and any(s in msg for s in ('nothing happens','turns to dust')):
            self.tried_wands.add(self.last_wand)
            self.last_wand=None
        if self.dialog:
            if obs['misc'][2]:return 32
            want,key=self.dialog.pop(0)
            if any(w in msg for w in want):return key
            self.dialog.clear()
        if self.box.phase:
            result=self.box.key(obs)
            if result is not None:return result
            if self.box.result=='locked' and self.box_tile==(level,pos):self.needs_key=(level,pos)
            self.box.result=None
        if self.loot.phase:
            result=self.loot.key(obs)
            if result is not None:return result
        if any(obs['misc']) or int(b[25])&(nh.BL_MASK_BLIND|nh.BL_MASK_HALLU|nh.BL_MASK_STUN|nh.BL_MASK_CONF):
            return None
        glyphs=obs['glyphs']
        if np.any((glyphs>=nh.GLYPH_SWALLOW_OFF)&(glyphs<nh.GLYPH_WARNING_OFF)):return None
        if self.needs_key==(level,pos):
            self.needs_key=None
            key=next((l for l,s in gear if re.search(r'\b(key|lock pick)\b',s)),None)
            if key and self.attempts[level,pos]<2:
                self.attempts[level,pos]+=1;self.checked[level,pos]=now+2
                return self.queue(nh.Command.APPLY,(('what do you want',),key),(('direction',),ord('.')),(('unlock','pick its lock'),ord('y')))
        if len(gear)>=51 or int(b[22])>=3:return None
        for yy,xx in np.argwhere(np.isin(obs['chars'],tuple(map(ord,'/!?%(')))):
            p=int(yy),int(xx)
            glyph=int(glyphs[p])
            if distance(pos,p)>9 or not nh.GLYPH_OBJ_OFF<=glyph<nh.GLYPH_CMAP_OFF:continue
            mark=chr(obs['chars'][p])
            name=self.object_name(field,glyph)
            box=name in ('large box','chest','ice box')
            if box and (self.style in ('flasks','school') or level[0]==0 and level[1]>4):continue
            if self.style=='chests' and not box:continue
            if mark in '%(' and not (box or any(w in name for w in DESIRABLE)):continue
            self.points[level,p]=(name if box else mark,now)
        if any(w in msg for w in ('see here','feel here')):
            if any(w in msg for w in DESIRABLE):self.points[level,pos]=('item',now)
            elif self.style not in ('flasks','school') and ('large box' in msg or 'chest' in msg):
                self.points[level,pos]=('chest',now)
        y,x=pos
        nearby=glyphs[max(0,y-1):y+2,max(0,x-1):x+2]
        danger=np.count_nonzero((nearby<nh.NUMMONS)|(nearby==nh.GLYPH_INVIS_OFF))>1
        hp,cap=int(b[10]),int(b[11])
        if danger and hp*2<cap or int(b[21])>=3:return None
        terrain=field.observed_trail.terrain.get(level)
        if terrain is None:return None
        route=field.return_trip
        walk,diag,dis=route._field(obs,level,pos,terrain,gear)
        route.visits.setdefault(level,np.zeros_like(glyphs,dtype=np.uint16))
        choices=[]
        for (which,p),(item,when) in self.points.items():
            if which!=level or now-when>38 or self.checked[which,p]>now or dis[p]<0:continue
            if danger and dis[p]>2 or dis[p]>(5 if any(petrifier(s) for _,s in gear) else 13):continue
            rank=(0 if item in ('/','!','item') else 1 if item in ('chest','large box') else 2)
            choices.append((int(dis[p])+rank,p,item))
        if choices:
            _,p,item=min(choices)
            if p!=pos:return route._step(obs,level,pos,terrain,gear,p,walk,diag,dis)
            if item in ('large box','chest','ice box'):
                self.checked[level,pos]=now+90;self.box_tile=(level,pos)
                action=self.box.loot_candles();self.box.word='wand'
                return action
            self.checked[level,pos]=now+80;self.loot.tile=level,pos;self.loot.phase='look'
            self.loot.inspected=[];self.loot.remaining_keys=26;self.loot.floor[level,pos]='supplies'
            return int(nh.Command.LOOK)
        if self.style=='school' and level==(0,1) and not danger and hp==cap and int(b[21])<2 and now-self.last_call>10 and not any(petrifier(s) for _,s in gear) and self.attempts[level,'spawn']<5:
            wand=next((l for (l,s),g in zip(gear,obs['inv_glyphs']) if 'wand' in s and
                       ('wand of create monster' in s or self.object_name(field,int(g))=='create monster') and l not in self.tried_wands),None)
            if wand:
                self.attempts[level,'spawn']+=1;self.last_wand=wand;self.last_call=now
                return self.queue(nh.Command.ZAP,(('what do you want',),wand))
        return None
