"""Fly to a publicly detected exit, using recoil from heavy equipment or adjacent opponents."""
import sys
import numpy as np
from nle import nethack as nh
from sky_search import SkySearch
from gale_escape import GaleEscape
from air_navigation import OPPOSITE,DIRECTIONS


class PortalFlight:
    def __init__(self,style):
        target,mode,act,way=style.split(':');self.sky=SkySearch(style);self.gale=GaleEscape('coin-south-rush-cure');self.act=act;self.mode=mode;self.way=way;self.target=target;self.known=None;self.bell=False;self.pending=[];self.last=None;self.tries=0;self.delay=0;self.first=None;self.look=0;self.before=0

    def issue(self,key,*replies):self.pending=list(replies);return int(key)

    def key(self,o,field):
        b=o['blstats'];depth=int(b[12]);now=int(b[20]);y,x=int(b[1]),int(b[0]);f=int(b[25]);g=o['glyphs'];msg=bytes(o['message']).split(b'\0',1)[0].lower()
        if depth!=-2 or b'amulet of yendor' not in o['inv_strs'].tobytes().lower():return None
        if self.first is None:self.first=now
        if not self.known:self.known=getattr(field,'witnessed_portals',{}).get((7,4))
        if not f&nh.BL_MASK_HALLU:
            marks=np.argwhere(g==nh.GLYPH_CMAP_OFF+58)
            if len(marks):
                point=tuple(map(int,marks[0]));
                if point!=self.known:print('The hero saw the Air portal at',point,'at turn',now,file=sys.stderr,flush=True)
                self.known=point
        if self.known:self.sky.air.portal=self.known;self.gale.air.portal=self.known
        if b'feel entrapped' in msg or self.known and b'for instructions type' in msg:return 27
        if self.pending:
            if o['misc'][2]:return 32
            hint,ans=self.pending.pop(0)
            if hint in msg:return ans
            self.pending.clear()
        if self.sky.pending:return self.sky.key(o)
        if self.gale.pending:return self.gale.key(o)
        if any(o['misc']):return None
        pack=[(int(l),bytes(s).split(b'\0',1)[0].lower())for l,s in zip(o['inv_letters'],o['inv_strs']) if l]
        sw=((g>=nh.GLYPH_SWALLOW_OFF)&(g<nh.GLYPH_WARNING_OFF)).any()
        if x>=58 and not self.known and not self.bell and not sw and (self.target in ('center','west') or x>=68 or self.sky.air.heat and self.sky.air.heat.samples):
            bell=next((k for k,s in pack if b'bell of opening' in s and b':0)' not in s),None)
            if bell:self.bell=True;return self.issue(nh.Command.APPLY,(b'what do you want',bell))
        if not self.known and x>=56 and 'search' in self.way and self.look<7:
            if now>=self.before and not sw:
                self.look+=1;self.before=now+3;return ord('s')
        if self.known and not sw:
            gy,gx=self.known;dy=(gy>y)-(gy<y);dx=(gx>x)-(gx<x);reach=max(abs(gy-y),abs(gx-x))
            if reach==0:return ord('>')
            if reach==1 and f&(nh.BL_MASK_LEV|nh.BL_MASK_FLY):return next(ord(k) for sy,sx,k in DIRECTIONS if (sy,sx)==(dy,dx))
            if 'sling' in self.way and reach>4 and self.tries<3:
                key=next(k for sy,sx,k in DIRECTIONS if (sy,sx)==(dy,dx));yy,xx=y+dy,x+dx
                if 0<=yy<g.shape[0] and 0<xx<g.shape[1] and int(g[yy,xx])>=nh.NUMMONS:
                    pick=next((l for l,s in pack if b'pick-axe' in s and b'weapon in hand' not in s),None)
                    if pick:self.tries+=1;return self.issue(nh.Command.THROW,(b'what do you want to throw',pick),(b'direction',ord(OPPOSITE[key])))
            if 'kick' in self.way and self.delay!=now:
                for sy,sx,ch in DIRECTIONS:
                    other=y-sy,x-sx;dest=y+sy,x+sx
                    if not(0<=other[0]<g.shape[0] and 0<other[1]<g.shape[1] and 0<=dest[0]<g.shape[0] and 0<dest[1]<g.shape[1]):continue
                    if abs(gy-dest[0])+abs(gx-dest[1])>=abs(gy-y)+abs(gx-x) or not 0<=int(g[other])<nh.NUMMONS or int(g[dest])<nh.NUMMONS:continue
                    self.delay=now;return self.issue(nh.Command.KICK,(b'direction',ord(OPPOSITE[ch])))
        if 'nav' in self.way:return self.gale.key(o)
        return self.sky.key(o)
