"""Ride visible air bubbles and track a portal that can travel one cell each turn."""
import re

import numpy as np
from scipy.ndimage import maximum_filter, convolve
from nle import nethack as nh

from air_navigation import DIRECTIONS


O = nh.GLYPH_CMAP_OFF
TEMPLE_APPROACH = {'pilgrim':('current','early'), 'quiet':('bubble','early'),
                   'guide':('reef','halfway'), 'shore':('fish','warm'),
                   'escort':('foam','early'), 'vigil':('tide','near'),
                   'solace':('fish','early'), 'chant':('current','early'),
                   'shrine':('reef','early'), 'relief':('bubble','early'),
                   'keeper':('tide','early'), 'hallow':('shell','early')}
STYLES = ('bubble','current','fish','tide','shell','foam','ripple','reef',*TEMPLE_APPROACH)
FISH = {'shark','giant eel','electric eel','piranha','kraken','lizard','newt'}
KERNEL = np.array([[1,2,1],[2,8,2],[1,2,1]],float)/20


class WaterBubbles:
    def __init__(self,style):
        self.blessing=style if style in ('solace','chant','shrine','relief','keeper','hallow') else None
        self.style,self.approach=TEMPLE_APPROACH.get(style,(style,None))
        self.mass=None
        self.last_turn=None
        self.last_reading=None
        self.last_portal=None
        self.music=-100
        self.prayer=-2000
        self.eaten={}
        self.samples=0
        self.contact=-100
        self.lifetime={}
        self.target=None
        self.prev=None
        self.shift=None
        self.ring_tried={}
        self.armed=False
        self.gloves_blocked=None
        self.asked_blessing=False

    def observe(self,obs,msg):
        b,g=obs['blstats'],obs['glyphs']
        y,x,now=int(b[1]),int(b[0]),int(b[20])
        if self.mass is None:
            self.yy,self.xx=np.indices(g.shape)
            self.area=(self.xx>=2)&(self.xx<=78)&(self.yy>=1)&(self.yy<=19)
            self.mass=(np.where(self.xx>=50 if x<40 else self.xx<=29,1.,.015)*self.area)
            self.visits=np.zeros(g.shape,dtype=np.float32)
            self.start_x=x
        if now!=self.last_turn:
            dt=0 if self.last_turn is None else min(30,max(0,now-self.last_turn))
            for _ in range(dt):
                self.mass=convolve(self.mass,KERNEL,mode='constant')*self.area
            self.visits*=.96
            self.visits[y,x]+=1.
            self.last_turn=now
            self.mass[y,x]*=.025
        reading = re.search(rb'amulet of yendor[^.!?]*? feels? (hot|very warm|warm)[.!]',msg)
        if reading and (now,y,x,reading[1])!=self.last_reading:
            self.last_reading=now,y,x,reading[1]
            low,high={b'hot':(0,9),b'very warm':(9,64),b'warm':(64,144)}[reading[1]]
            d2=(self.yy-y)**2+(self.xx-x)**2
            band=(d2>low)&(d2<=high)&self.area
            self.mass=(self.mass+1.e-12)*band
            self.samples+=1
        if self.mass.max()>0:
            self.mass/=self.mass.max()
        if int(b[25])&nh.BL_MASK_HALLU:
            return
        portals=np.argwhere(g==O+58)
        if len(portals):
            py,px=map(int,portals[0])
            self.last_portal=(now,py,px)
            self.mass.fill(0.)
            self.mass[py,px]=1.
        if b'wrap' in msg and (b'around you' in msg or b'swings itself' in msg):
            self.contact=now
        if b'gloves' in msg and b'remove the ring' in msg and self.gloves_blocked is None:
            self.gloves_blocked=now
        if b'gloves' in msg and b'amber' in msg:
            self.ring_tried.clear()
        if b'corpse' in msg and b'there is' in msg and any(s.encode()+b' corpse' in msg for s in FISH):
            self.lifetime.setdefault((y,x),now)

    def ration(self,obs,gear,command):
        b=obs['blstats']
        now,hunger,hp,cap=map(int,(b[20],b[21],b[10],b[11]))
        food=next((l for w in (b'food ration',b'cram ration',b'k-ration',b'c-ration',b'lembas',
                               b'royal jelly',b'cream pie',b'orange',b'apple') for l,s in gear if w in s),None)
        if hunger>=1 and food and self.eaten.get(food,-100)<now:
            self.eaten[food]=now+4
            return command(nh.Command.EAT,((b'what do you want to eat',),food))
        if hunger>=2 and self.style in ('fish','shell','reef') and now-self.prayer>900:
            lizard=next((l for l,s in gear if b'lizard corpse' in s),None)
            if lizard and self.eaten.get(lizard,-100)<now:
                self.eaten[lizard]=now+12
                return command(nh.Command.EAT,((b'what do you want to eat',),lizard))
        if (hunger>=2 or hp*7<=cap) and now-self.prayer>=900:
            self.prayer=now
            return command(nh.Command.PRAY,((b'sure you want to pray',),ord('y')))
        if hunger>=2:
            lizard=next((l for l,s in gear if b'lizard corpse' in s),None)
            if lizard and self.eaten.get(lizard,-100)<now:
                self.eaten[lizard]=now+12
                return command(nh.Command.EAT,((b'what do you want to eat',),lizard))
        return None

    def key(self,obs,gear,command):
        b,g=obs['blstats'],obs['glyphs']
        y,x,now=int(b[1]),int(b[0]),int(b[20])
        danger=((g>=0)&(g<nh.NUMMONS)) | (g==nh.GLYPH_INVISIBLE)
        danger[y,x]=False
        instrument=next((l for l,s in gear if b'bugle' in s or b'tooled horn' in s),None)
        def play():
            self.music=now
            return command(nh.Command.APPLY,((b'what do you want',),instrument),
                           ((b'improvise',),ord('y')))
        if now-self.contact<2 and instrument and now!=self.music:
            return play()
        feed=self.ration(obs,gear,command)
        if feed is not None:
            return feed
        if self.blessing and self.gloves_blocked is not None and not self.asked_blessing and now-self.prayer>850:
            wait={'solace':0,'chant':2,'shrine':6,'relief':1,'keeper':9,'hallow':3}[self.blessing]
            if now-self.gloves_blocked>=wait and int(b[21])<2:
                self.asked_blessing=True
                self.prayer=now
                self.ring_tried.clear()
                return command(nh.Command.PRAY,((b'sure you want to pray',),ord('y')))
        if int(b[10])*2<int(b[11]):
            potion=next((l for l,s in gear if b'potion' in s and b'healing' in s),None)
            if potion:
                return command(nh.Command.QUAFF,((b'what do you want',),potion))
        if self.approach:
            ready=(self.approach=='early' or self.last_portal is not None or
                   self.approach=='halfway' and abs(x-self.start_x)>=24 or
                   self.samples and (self.approach=='warm' or self.last_reading[-1] in (b'hot',b'very warm')))
            if ready:
                # An unidentified worn ring may be producing conflict. The high
                # temple grants a guardian only if the hero arrives without it.
                saved=(b'sustenance',b'slow digestion',b'levitation',b'protection',b'free action',b'resistance')
                for l,s in gear:
                    if (b'on left hand' in s or b'on right hand' in s) and not any(w in s for w in saved):
                        if b'cursed' not in s.split() and self.ring_tried.get(l,-100)<now:
                            self.ring_tried[l]=now+50
                            return command(nh.Command.REMOVE,((b'what do you want',),l))
                if not self.armed:
                    blade=next(((l,s) for l,s in gear if b'excalibur' in s or b'grayswandir' in s),None)
                    self.armed=True
                    if blade and b'weapon in hand' not in blade[1]:
                        return command(nh.Command.WIELD,((b'what do you want',),blade[0]))
        threshold={'bubble':4,'current':5,'fish':4,'tide':6,'shell':2,'foam':3,'ripple':3,'reef':5}[self.style]
        r=4 if self.style in ('tide','reef','ripple') else 3
        near=danger[max(0,y-r):y+r+1,max(0,x-r):x+r+1].any()
        if instrument and near and now-self.music>=threshold:
            return play()
        worn=any(b'amulet of yendor' in s and b'being worn' in s for l,s in gear)
        if not worn:
            return None
        air=(g==O+39)|(g==O+19)|(g==O+58)
        pos=(y,x)
        air[pos]=True
        if self.last_portal and now-self.last_portal[0]<=2:
            ty,tx=self.last_portal[1:]
            if (ty,tx)==pos:
                return ord('>')
        elif self.samples:
            score=self.mass/(1.+.10*np.maximum(abs(self.yy-y),abs(self.xx-x)))
            if self.style in ('tide','fish','foam'):
                ty,tx=np.unravel_index(np.argmax(score),score.shape)
            else:
                weights=score**2
                total=max(weights.sum(),1.e-10)
                ty,tx=(weights*self.yy).sum()/total,(weights*self.xx).sum()/total
        else:
            total=max(self.mass.sum(),1.e-10)
            ty,tx=(self.mass*self.yy).sum()/total,(self.mass*self.xx).sum()/total
        # A newly killed fish is food for the return journey. On this plane
        # the fish usually stay submerged, so approach only within actual air.
        for py,px in np.argwhere((g>=nh.GLYPH_BODY_OFF)&(g<nh.GLYPH_BODY_OFF+nh.NUMMONS)):
            if nh.permonst(int(g[py,px])-nh.GLYPH_BODY_OFF).mname in FISH:
                self.lifetime.setdefault((int(py),int(px)),now)
                if not danger[py,px]:
                    air[py,px]=True
        fresh=[p for p,t in self.lifetime.items() if now-t<32 and max(abs(p[0]-y),abs(p[1]-x))<=3]
        if int(b[21])>=1 and fresh:
            dest=min(fresh,key=lambda p:max(abs(p[0]-y),abs(p[1]-x)))
            if dest==pos:
                self.lifetime.pop(dest)
                return command(nh.Command.EAT,((b'eat ',b'eat it'),ord('y')))
            ty,tx=dest
        adjacent=maximum_filter(danger,size=3)
        choices=[]
        for dy,dx,key in (*DIRECTIONS,(0,0,'.')):
            ny,nx=y+dy,x+dx
            if not(0<=ny<g.shape[0] and 1<=nx<g.shape[1]) or not air[ny,nx]:
                continue
            dist=np.hypot(ny-ty,nx-tx)
            risk=(.85 if self.style in ('current','tide','reef') else 1.6)*adjacent[ny,nx]
            revisits=(.16 if self.style in ('bubble','fish','foam') else .07)*self.visits[ny,nx]
            choices.append((dist+risk+revisits+.18*(key=='.'),key))
        return ord(min(choices)[1])
