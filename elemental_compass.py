"""Use heat to prospect across the caves, keeping the crystal ball's last charge for open sky."""
import re,sys
import numpy as np
from nle import nethack as nh
from earth_excavation import EarthExcavation
from sky_search import SkySearch


class ElementalCompass:
    def __init__(self,style):
        self.parts=style.split(':');self.digger=EarthExcavation('early-stand');self.sky=SkySearch('center:coin:bell:evade');self.start=None;self.steps={};self.visits={};self.waypoint=None;self.portal=None;self.last_heat=None;self.rings={};self.known=None;self.pending=[];self.scry=False;self.air=None;self.phase=0;self.second=None;self.sounded=False

    def issue(self,key,*replies):self.pending=list(replies);return int(key)

    def key(self,o):
        b=o['blstats'];depth=int(b[12]);g=o['glyphs'];now=int(b[20]);y,x=int(b[1]),int(b[0]);pos=y,x;flags=int(b[25]);msg=bytes(o['message']).split(b'\0',1)[0].lower()
        if depth not in (-1,-2) or b'amulet of yendor' not in o['inv_strs'].tobytes().lower():return None
        if self.pending:
            if o['misc'][2]:return 32
            hint,ans=self.pending.pop(0)
            if hint in msg:return ans
            self.pending.clear()
        if depth==-2:
            if self.air is None:self.air=now
            if not flags&nh.BL_MASK_HALLU:
                visible=np.argwhere(g==nh.GLYPH_CMAP_OFF+58)
                if len(visible):
                    was=self.second;self.second=tuple(map(int,visible[0]));self.sky.air.portal=self.second
                    if was is None:print('The crystal ball showed the Air portal at',self.second,'on',now,file=sys.stderr,flush=True)
            if b'feel entrapped' in msg or self.second and b'for instructions type' in msg:return 27
            if self.second and self.sky.pending:return self.sky.key(o)
            if any(o['misc']):return None
            close=((g[max(0,y-1):y+2,max(0,x-1):x+2]<nh.NUMMONS).sum()-1)
            if not self.scry and not self.second and not flags&(nh.BL_MASK_BLIND|nh.BL_MASK_HALLU) and (self.parts[2]=='now' or now-self.air>=3 and (close<1 or now-self.air>15)):
                crystal=next((int(k)for k,s in zip(o['inv_letters'],o['inv_strs'])if k and b'orb of fate' in bytes(s).lower() and b':0)' not in bytes(s)),None)
                if crystal:
                    self.scry=True;return self.issue(nh.Command.APPLY,(b'what do you want',crystal),(b'what do you look for',ord('^')))
            if self.second:return self.sky.key(o)
            return None
        if self.start is None:self.start=(y,x),now
        if not flags&nh.BL_MASK_HALLU:
            seen=np.argwhere(g==nh.GLYPH_CMAP_OFF+58)
            if len(seen):self.portal=tuple(map(int,seen[0]))
        if self.known is None:
            yy,xx=np.indices(g.shape);self.known=(xx>=2)&(xx<78)&(yy>=1)&(yy<20)&((xx<self.start[0][1]-5)|(yy<self.start[0][0]-5))
        heat=re.search(rb'amulet of yendor[^.!?]*? feels? (hot|very warm|warm)[.!]',msg)
        if heat and (now,pos,heat[1])!=self.last_heat:
            self.last_heat=now,pos,heat[1];lo,hi={'hot':(0,9),'very warm':(9,64),'warm':(64,144)}[heat[1].decode()];yy,xx=np.indices(g.shape);d2=(yy-y)**2+(xx-x)**2;new=self.known&(d2>lo)&(d2<=hi)
            if new.any():self.known=new
            self.rings[pos]=lo,hi;self.waypoint=None
        self.visits[pos]=self.visits.get(pos,0)+1
        if not self.portal and self.rings and not self.sounded and not any(o['misc']):
            mode=self.parts[3] if len(self.parts)>3 else 'none'
            if any(hi<=(64 if mode=='warm' else 9 if mode=='hot' else 0) for _,hi in self.rings.values()):
                bell=next((int(k)for k,s in zip(o['inv_letters'],o['inv_strs'])if k and b'bell of opening' in bytes(s).lower() and b':0)' not in bytes(s)),None)
                if bell:
                    self.sounded=True;return self.issue(nh.Command.APPLY,(b'what do you want',bell))
        if self.portal:
            self.waypoint=self.portal
            dy,dx=self.portal[0]-y,self.portal[1]-x
            if max(abs(dy),abs(dx))==1 and not any(o['misc']):
                return next(ord(k) for sy,sx,k in __import__('plane_equipment').MOVES if (sy,sx)==(dy,dx))
        elif self.rings:
            area=self.known.copy()
            for q in self.visits:area[q]=False
            pts=np.argwhere(area)
            if len(pts):
                cy,cx=pts.mean(axis=0);score=.68*(abs(pts[:,0]-cy)+abs(pts[:,1]-cx)) + .38*(abs(pts[:,0]-y)+abs(pts[:,1]-x))
                self.waypoint=tuple(map(int,pts[int(score.argmin())]))
        elif self.waypoint is None or pos==self.waypoint:
            floor_y={'south':15,'landing':self.start[0][0],'middle':10,'north':5}[self.parts[0]]
            width=g.shape[1];height=g.shape[0];west_range=[int(width*f) for f in (.35,.18,.07,.29,.52,.70,.87)];other_y=[floor_y,4,15,7,10,14,4]
            index=min(self.phase,len(west_range)-1);self.waypoint=other_y[index],west_range[index];self.phase+=1
        if self.waypoint is None:return None
        self.digger.portal=self.waypoint
        if self.parts[1]=='diag':self.digger.options.add('diag')
        if self.parts[1]=='path':self.digger.options.add('path');self.digger.tunnels.known_portal=self.waypoint
        return self.digger.key(o,None)
