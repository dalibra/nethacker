"""Use an instrument against engulfment and recoil to travel through thin air."""
import re
import numpy as np
from nle import nethack as nh


MOVES=((-1,0,'k'),(0,-1,'h'),(0,1,'l'),(1,0,'j'),(-1,-1,'y'),(-1,1,'u'),(1,-1,'b'),(1,1,'n'))


class AirCrossing:
    def __init__(self,style):
        self.style=style
        self.heat=None
        self.portal=None
        self.last_bugle=-1000
        self.visits={}
        self.tick=None

    def key(self,obs,gear,command):
        from nhbot.field_wizard.portal_search import PortalSearch
        b=obs['blstats']; g=obs['glyphs']; now=int(b[20]);y,x=int(b[1]),int(b[0]);pos=y,x
        message=bytes(obs['message']).split(b'\0',1)[0].decode('latin1').lower()
        if self.heat is None:
            self.heat=PortalSearch(-2,g.shape)
        self.heat.visit(pos,now,message)
        if self.tick!=(now,pos):
            self.visits[pos]=self.visits.get(pos,0)+1
            self.tick=now,pos
        pts=np.argwhere(g==nh.GLYPH_CMAP_OFF+58)
        if len(pts) and not int(b[25])&nh.BL_MASK_HALLU:
            self.portal=tuple(map(int,pts[0]))
        swallowed=((g>=nh.GLYPH_SWALLOW_OFF)&(g<nh.GLYPH_WARNING_OFF)).any()
        nearby=g[max(0,y-3):y+4,max(0,x-3):x+4].copy()
        nearby[min(3,y),min(3,x)]=nh.GLYPH_CMAP_OFF
        threat=((nearby>=0)&(nearby<nh.NUMMONS)).any()
        music=next((l for l,s in gear if b'bugle' in s or b'tooled horn' in s),None)
        if music and (swallowed or threat and now-self.last_bugle>=(3 if self.style=='wind' else 5)):
            self.last_bugle=now
            return command(nh.Command.APPLY,((b'what do you want',),music),((b'improvise',),ord('y')))
        if swallowed:
            return ord('h')
        worn=any(b'amulet of yendor' in s and b'being worn' in s for _,s in gear)
        if not worn:
            return None
        if self.portal:
            ty,tx=self.portal
        else:
            possible=np.argwhere(self.heat.possible)
            if not len(possible):
                return None
            center=np.mean(possible, axis=0)
            ty,tx=min((tuple(map(int,p)) for p in possible),key=lambda q:(
                max(abs(y-q[0]),abs(x-q[1]))+.25*(abs(q[0]-center[0])+abs(q[1]-center[1]))+
                7*self.visits.get(q,0),q))
        if (y,x)==(ty,tx):
            return ord('>')
        choices=[]
        for dy,dx,key in MOVES:
            yy,xx=y+dy,x+dx
            if 1<=xx<=78 and 0<=yy<21:
                glyph=int(g[yy,xx]);monster=0<=glyph<nh.NUMMONS or glyph==nh.GLYPH_INVISIBLE
                risk=6*monster+3*self.visits.get((yy,xx),0)
                dist=max(abs(ty-yy),abs(tx-xx))+.25*(abs(ty-yy)+abs(tx-xx))
                choices.append((risk+dist,dy,dx,key))
        _,dy,dx,key=min(choices)
        airborne=int(b[25])&(nh.BL_MASK_LEV|nh.BL_MASK_FLY)
        if not airborne and self.style in ('drift','wind','sail'):
            ballast=next((l for w in (b'elven dagger',b'worm tooth',b'knife',b'whistle',b'candelabrum',b'crystal wand',b'pearl ring',b'gold piece')
                          for l,s in gear if w in s and b'weapon in hand' not in s and b'hand)' not in s),None)
            if ballast:
                opposite=next(ch for oy,ox,ch in MOVES if (oy,ox)==(-dy,-dx))
                return command(nh.Command.THROW,((b'what do you want to throw',),ballast),((b'direction',),ord(opposite)))
        return ord(key)
