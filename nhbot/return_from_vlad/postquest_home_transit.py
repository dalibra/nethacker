"""Use observed stairs, Amulet clairvoyance, and ordinary controlled teleportation."""
import numpy as np
from nle import nethack as nh

from .endgame import inventory,position,text
from .tower_route import DIRECTIONS,distance


class HomeTransit:
    def __init__(self,style):
        self.style=style
        self.started={}
        self.pending=[]
        self.dst=None
        self.wait_cursor=False
        self.ability=None
        self.last={}
        self.unsafe={}

    def queue(self,cmd,*steps):
        self.pending=list(steps)
        return int(cmd)

    def key(self,obs,field):
        level,pos=position(obs)
        if level[0] not in (0,1) or level==field.tower.sanctum:return None
        msg=text(obs['message']).lower();b=obs['blstats'];now=int(b[20]);g=obs['glyphs']
        if self.pending:
            if obs['misc'][2]:return 32
            want,key=self.pending.pop(0)
            if any(s in msg for s in want):return key
            self.pending.clear()
        if self.dst is not None:
            if any(w in msg for w in ('not able to teleport','can\'t teleport at will','unable to teleport','lack the energy','cannot teleport at will','don\'t have the ability')):
                self.ability=False;self.dst=None;self.wait_cursor=False
            elif any(w in msg for w in ('disoriented','wrenching sensation','mysterious force prevents','cannot teleport here')):
                self.dst=None;self.wait_cursor=False;self.last[level]=now+80
            elif 'where do you want to be teleported' in msg or 'desired position' in msg:
                self.wait_cursor=True
            if self.wait_cursor and self.dst is not None:
                if obs['misc'][2] and b'--More--' in obs['tty_chars'].tobytes():return 32
                y,x=map(int,obs['tty_cursor']);dy=self.dst[0]-(y-1);dx=self.dst[1]-x
                if not (dy or dx):
                    self.dst=None;self.wait_cursor=False;return ord('.')
                return ord(DIRECTIONS[int(np.sign(dy)),int(np.sign(dx))])
            if self.dst is not None:
                if not any(obs['misc']) and pos==self.dst:self.dst=None
                elif now>self.last.get(level,0)+2:self.dst=None
        if any(w in msg for w in (' hits!',' bites!','stings!','casts a spell at you','misses!',' touches you','swing at you')):
            self.unsafe[level]=now
        if any(obs['misc']) or int(b[25])&(nh.BL_MASK_CONF|nh.BL_MASK_HALLU|nh.BL_MASK_STUN):return None
        if not hasattr(field,'observed_trail'):return None
        trail=field.observed_trail
        candidates=trail.stairs[level] | {tuple(map(int,p)) for p in np.argwhere(g==nh.GLYPH_CMAP_OFF+23)}
        choices=[p for p in candidates if (level,p) not in trail.false_stairs and (level,p) not in trail.side_exits]
        if pos in choices:return ord('<')
        near=[];y,x=pos
        for row,col in np.argwhere((g<nh.NUMMONS)|(g==nh.GLYPH_INVIS_OFF)|((g>=nh.GLYPH_WARNING_OFF+2)&(g<nh.GLYPH_WARNING_OFF+6))):
            q=int(row),int(col)
            if q!=pos and distance(pos,q)<=3:near.append(q)
        start=self.started.setdefault(level,(now,pos))
        if not choices:
            if (self.style in ('scan','steady') and now-start[0]<38 and distance(start[1],pos)<=2 and
                    not near and now-self.unsafe.get(level,-100)>4 and int(b[21])<2):
                return int(nh.Command.SEARCH)
            return None
        target=min(choices,key=lambda q:distance(q,pos))
        far=distance(pos,target)
        if far<=2 or self.style=='scan' or self.last.get(level,-1)>now:return None
        gear=inventory(obs)
        scroll=next((l for l,s in gear if 'scroll of teleportation' in s and 'cursed' not in s.split()),None)
        if not scroll:return None
        if not near and far<(7 if self.style=='steady' else 5):return None
        if self.dst is not None:return None
        if level[0]==1 and trail.wizard_top and trail.wizard_top[1]<=level[1]<=trail.wizard_top[1]+2:return None
        control=next(((l,s) for l,s in gear if ('teleport control' in s or '#questcompass' in s) and 'cursed' not in s.split()),None)
        if not control:return None
        if 'on left' not in control[1] and 'on right' not in control[1]:
            occupied=[(l,s) for l,s in gear if 'on left hand' in s or 'on right hand' in s]
            if len(occupied)>=2:
                removable=next((l for l,s in occupied if 'cursed' not in s.split() and ('slow digestion' in s or '#sustenance' in s)),None)
                if not removable:return None
                return self.queue(nh.Command.REMOVE,(('what do you want',),removable))
            return self.queue(nh.Command.PUTON,(('what do you want',),control[0]),(('ring-finger','ring finger'),ord('l')))
        self.dst=target;self.last[level]=now
        if self.style=='innate' and self.ability is not False:
            self.ability=False
            return int(nh.Command.TELEPORT)
        return self.queue(nh.Command.READ,(('what do you want',),scroll))
