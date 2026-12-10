"""Leave bear traps diagonally and use controlled teleport to find the next upstairs."""
import numpy as np
from nle import nethack as nh
from scipy.ndimage import uniform_filter
from .endgame import inventory,kind,position,text
from .tower_route import DIRECTIONS,distance


class MazeCarrier:
    def __init__(self, survey):
        self.survey=survey;self.caught=None;self.tries=0;self.seen={};self.visits={};self.entry={};self.next_tp={}
        self.cursor=None;self.prior=None;self.bad={};self.attempt=None;self.stairs={};self.targets={};self.disabled=False

    def key(self,obs,tower):
        level,pos=position(obs);b=obs['blstats'];now=int(b[20]);msg=text(obs['message']).lower();g=obs['glyphs']
        if tower.sanctum is None or level[0]!=1 or not 0<level[1]<tower.sanctum[1] or not any(kind(s)=='amulet' for _,s in inventory(obs)):return None
        known=self.seen.setdefault(level,np.zeros_like(g,dtype=bool));known|=(g>nh.GLYPH_CMAP_OFF)&(g<nh.GLYPH_CMAP_OFF+65)
        known[pos]=True;self.visits.setdefault(level,set()).add(pos);self.entry.setdefault(level,now)
        for point in np.argwhere((g==nh.GLYPH_CMAP_OFF+23)|(obs['chars']==ord('<'))):self.stairs[level]=tuple(map(int,point))
        if 'bear trap closes on' in msg or 'caught in a bear trap' in msg:
            if self.caught!=(level,pos):self.caught=level,pos;self.tries=0
        if self.caught and (self.caught!=(level,pos) or 'wriggle free' in msg):self.caught=None
        if self.survey and ('where do you want to be teleported' in msg or 'desired position' in msg):
            target=self.stairs.get(level) or self.targets.get(level)
            if target is None:target=self._new_area(level,pos,known,g)
            self.cursor=target;self.attempt=level,target,now
        if self.cursor is not None:
            y,x=map(int,obs['tty_cursor']);dy=self.cursor[0]-y+1;dx=self.cursor[1]-x
            if not dy and not dx:self.cursor=None;return ord('.')
            return ord(DIRECTIONS[int(np.sign(dy)),int(np.sign(dx))])
        if self.attempt:
            old,dest,when=self.attempt
            if 'sorry' in msg:self.bad.setdefault(old,set()).add(dest)
            if now>when+3 or pos==dest:self.attempt=None
        if any(obs['misc']):return None
        if self.caught and self.tries<15:
            free=[]
            for delta in ((-1,-1),(-1,1),(1,-1),(1,1)):
                p=pos[0]+delta[0],pos[1]+delta[1]
                if not(0<=p[0]<g.shape[0] and 0<p[1]<g.shape[1]):continue
                free.append((int(g[p])>=nh.NUMMONS,int(g[p])>=nh.GLYPH_CMAP_OFF+12,delta))
            if free:
                self.tries+=1
                return ord(DIRECTIONS[max(free)[2]])
        if not self.survey or self.disabled:return None
        if self.prior and now-self.prior<=3 and ('in your current form' in msg or "don't know that spell" in msg or 'does not seem to know' in msg):self.disabled=True;return None
        if int(b[25])&(nh.BL_MASK_STUN|nh.BL_MASK_CONF|nh.BL_MASK_HALLU) or int(b[14])<16 or int(b[21])>=2 or int(b[18])<12:return None
        stairs=self.stairs.get(level);since=now-self.entry[level]
        if stairs and pos==stairs:return ord('<')
        dangerous=any(nh.permonst(int(g[y,x])).mname in ('Wizard of Yendor','master mind flayer','mind flayer','purple worm') for y,x in np.argwhere(g<nh.NUMMONS) if (y,x)!=pos and max(abs(y-pos[0]),abs(x-pos[1]))<=2)
        if now>=self.next_tp.get(level,-1) and (stairs and distance(pos,stairs)>5 or dangerous or since>=10):
            self.next_tp[level]=now+(18 if stairs else 55);self.prior=now
            self.targets[level]=stairs or self._new_area(level,pos,known,g)
            return int(nh.Command.TELEPORT)
        return None

    def _new_area(self,level,pos,known,g):
        coverage=uniform_filter(known.astype(float),size=7,mode='constant',cval=1.)
        candidates=[(y,x) for y in range(3,g.shape[0]-2) for x in range(4,g.shape[1]-4)
                    if distance(pos,(y,x))>=10 and (y,x) not in self.bad.get(level,set())]
        if not candidates:return pos
        yy,xx=np.indices(g.shape)
        open_floor=(g>=nh.GLYPH_CMAP_OFF+19)&(g<=nh.GLYPH_CMAP_OFF+22)
        patterns={(p,q):int(np.count_nonzero(open_floor & (yy%2==p) & (xx%2==q))) for p in (0,1) for q in (0,1)}
        return min(candidates,key=lambda p:(coverage[p],-patterns[p[0]%2,p[1]%2],abs(p[0]-g.shape[0]//2)+abs(p[1]-g.shape[1]//2)))
