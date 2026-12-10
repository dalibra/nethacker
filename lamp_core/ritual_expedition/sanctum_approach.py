"""Clear the square ahead and move through the Sanctum's dogleg to the temple wall."""
import numpy as np
from nle import nethack as nh
from .endgame import inventory,kind,position,text
from .tower_route import DIRECTIONS


class SanctumApproach:
    def __init__(self):
        self.asked=[]
        self.goal=None
        self.locked=set()
        self.search={}
        self.advance={}
        self.handled=set()
        self.tried=None

    def key(self, obs, tower):
        level,pos=position(obs);b=obs['blstats'];now=int(b[20]);msg=text(obs['message']).lower()
        layout=tower.layouts.get(level)
        if level!=tower.sanctum or not layout or tower.priest_angry:return None
        if self.asked:
            if obs['misc'][2]:return 32
            words,key=self.asked.pop(0)
            if any(w in msg for w in words):return key
            self.asked=[]
        if self.tried and 'door is locked' in msg:self.locked.add(self.tried)
        if 'really attack' in msg:return ord('n')
        if any(obs['misc']) or int(b[25]) & (nh.BL_MASK_STONE|nh.BL_MASK_CONF|nh.BL_MASK_STUN|nh.BL_MASK_HALLU):return None
        bag=inventory(obs)
        if any(kind(s)=='amulet' for l,s in bag):return None
        stone=next(((l,s) for l,s in bag if 'cockatrice corpse' in s or 'chickatrice corpse' in s),None)
        sword=next(((l,s) for l,s in bag if 'excalibur' in s or 'grayswandir' in s),None)
        if not stone or not sword or not any(('gloves' in s or 'gauntlets' in s) and 'being worn' in s for l,s in bag):return None
        top,left=layout[1];y,x=pos[0]-top,pos[1]-left
        if level in self.handled:return None
        if y==6 and 35<=x<=41:delta=(1,0) if x==35 else (0,-1)
        elif y==7 and x==35:delta=(1,0)
        elif y==8 and 31<=x<=35:delta=(0,-1)
        elif 23<=x<=33 and 3<=y<=14:
            if pos==(top+8,left+24):self.handled.add(level);return None
            ny=int(np.sign(8-y));nx=int(np.sign(24-x));delta=ny,nx
        else:return None
        if delta==(0,0):return None
        dest=pos[0]+delta[0],pos[1]+delta[1];g=obs['glyphs'];raw=int(g[dest]);c=int(obs['chars'][dest]);k=ord(DIRECTIONS[delta]);mark=level,dest
        if raw==nh.GLYPH_INVISIBLE or nh.GLYPH_WARNING_OFF+4<=raw<nh.GLYPH_STATUE_OFF:
            self.asked=[(('direction',),k)];return ord('F')
        if 0<=raw<nh.NUMMONS:
            mon=nh.permonst(raw);weapon=sword if mon.mresists&0x80 else stone
            if 'weapon in hand' not in weapon[1]:
                self.asked=[(('what do you want to wield',),weapon[0])];return int(nh.Command.WIELD)
            return k
        if nh.GLYPH_CMAP_OFF<raw<=nh.GLYPH_CMAP_OFF+11 or c==ord(' ') and layout[2].get(dest) in ('S','?'):
            self.search[mark]=self.search.get(mark,0)+1
            return ord('s')
        if raw in (nh.GLYPH_CMAP_OFF+15,nh.GLYPH_CMAP_OFF+16) or c==ord('+'):
            self.tried=mark;self.asked=[(('direction',),k)]
            return int(nh.Command.KICK if mark in self.locked else nh.Command.OPEN)
        if 'weapon in hand' in stone[1]:
            self.asked=[(('what do you want to wield',),sword[0])];return int(nh.Command.WIELD)
        return k
