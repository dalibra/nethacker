"""Follow solid ground past lava, mobile vortices and temporary poisonous fumes."""
from heapq import heappop, heappush

import numpy as np
from scipy.ndimage import maximum_filter
from nle import nethack as nh

from air_navigation import DIRECTIONS


STYLES = ('ridge', 'cinder', 'coast', 'valley', 'scout', 'sweep', 'ember', 'vent')
O = nh.GLYPH_CMAP_OFF


class FireTrail:
    def __init__(self, style):
        self.style = style
        self.heat = None
        self.portal = None
        self.tick = None
        self.last_music = -100
        self.prayed = -2000
        self.step = None
        self.block = {}
        self.stuck = None

    def observe(self, obs, msg):
        from nhbot.return_rooms.portal_search import PortalSearch
        b,g = obs['blstats'],obs['glyphs']
        pos = int(b[1]),int(b[0])
        now = int(b[20])
        if self.heat is None:
            self.heat = PortalSearch(-3, g.shape)
            self.ground = np.zeros(g.shape,dtype=bool)
            self.lava = np.zeros(g.shape,dtype=bool)
            self.traps = np.zeros(g.shape,dtype=bool)
            self.gas = np.full(g.shape,-100,dtype=np.int32)
            self.exposure = np.zeros(g.shape,dtype=np.float32)
            self.start = pos
        self.heat.visit(pos, now, msg.decode('latin1'))
        if self.tick != now:
            dy,dx = self.heat.yy-pos[0],self.heat.xx-pos[1]
            self.exposure += dy*dy+dx*dx <= 144
            self.tick = now
        if self.step and b'really attack' in msg:
            self.block[self.step] = now+18
        if b'burning your lungs' in msg or b'spit blood' in msg:
            self.gas[pos]=now
        if int(b[25]) & nh.BL_MASK_HALLU:
            return
        self.lava[g == O+34] = True
        dry = ((g >= O+19) & (g <= O+31)) | ((g >= O+42) & (g <= O+64)) | (g == O+33)
        self.ground[dry] = True
        self.lava[dry] = False
        self.ground[g == O+34] = False
        self.traps[g == O+51] = True
        self.gas[g == O+77] = now
        self.gas[dry] = -100
        if not self.swallowed(g) and not int(b[25]) & (nh.BL_MASK_LEV | nh.BL_MASK_FLY):
            self.ground[pos] = True
        visible = np.argwhere(g == O+58)
        if len(visible):
            self.portal = tuple(map(int,visible[0]))

    @staticmethod
    def swallowed(g):
        return ((g >= nh.GLYPH_SWALLOW_OFF) & (g < nh.GLYPH_WARNING_OFF)).any()

    def route(self, obs, enemies):
        b,g = obs['blstats'],obs['glyphs']
        pos = int(b[1]),int(b[0])
        y,x = pos
        now = int(b[20])
        flying = int(b[25]) & (nh.BL_MASK_LEV | nh.BL_MASK_FLY)
        reachable = self.ground.copy()
        if flying:
            reachable |= self.lava
        reachable[pos]=True
        for p,limit in self.block.items():
            if limit >= now:
                reachable[p]=False
        counts = np.minimum(self.heat.visits,8)
        shore = maximum_filter(self.lava, size=3)
        threat = maximum_filter(enemies, size=3)
        smoke = now - self.gas < 6
        cost = 1. + .7*counts + 4.*self.traps + 18.*smoke + 7.*enemies + 1.8*threat
        if self.style in ('ridge','coast','valley','vent'):
            cost += 2.2*shore
        if self.style in ('coast','valley','vent'):
            cost += 1.3*maximum_filter(smoke,size=3)
        if self.style in ('scout','ember'):
            cost += 1.6*threat
        poss = self.heat.possible.copy()
        if self.portal:
            poss[:] = False
            poss[self.portal] = True
        yy,xx = self.heat.yy,self.heat.xx
        considered = poss & ~self.lava & (xx>=1) & (xx<=78)
        if not considered.any():
            considered = poss
        cy,cx = np.mean(np.argwhere(considered),axis=0) if considered.any() else (10,40)
        # Even before a positive reading, each turn spent inside sensing distance
        # makes an untested portal elsewhere a little more likely.
        if self.heat.samples:
            priority = .18*(abs(yy-cy)+abs(xx-cx))
        else:
            priority = .23*(abs(yy-10)+abs(xx-40)) + .65*np.minimum(self.exposure,90)
        if self.portal:
            priority = np.zeros_like(priority)
        distance=np.full(g.shape,np.inf)
        distance[pos]=0.
        fringe=[(0.,pos,'')]
        best,action=float('inf'),None
        fallback,fallback_key=float('inf'),None
        while fringe:
            d,(ty,tx),first=heappop(fringe)
            if d!=distance[ty,tx]:
                continue
            if first:
                target=(ty,tx)
                value = .48*d + priority[target] + 6*counts[target]
                if considered[target] and value < best:
                    best,action=value,first
                frontier_distance=abs(ty-cy)+abs(tx-cx)
                alternative=.35*d+.8*frontier_distance+3*counts[target]+.15*self.exposure[target]
                if alternative<fallback:
                    fallback,fallback_key=alternative,first
            for dy,dx,key in DIRECTIONS:
                ny,nx=ty+dy,tx+dx
                if not (0<=ny<g.shape[0] and 1<=nx<g.shape[1] and reachable[ny,nx]):
                    continue
                step=d+cost[ny,nx]+.025*(dy!=0 and dx!=0)
                if step<distance[ny,nx]:
                    distance[ny,nx]=step
                    heappush(fringe,(step,(ny,nx),first or key))
        return action or fallback_key

    def key(self, obs, gear, command):
        b,g = obs['blstats'],obs['glyphs']
        y,x = int(b[1]),int(b[0])
        now,hp,cap=int(b[20]),int(b[10]),int(b[11])
        instrument=next((l for l,s in gear if b'bugle' in s or b'tooled horn' in s),None)
        def play():
            self.last_music=now
            return command(nh.Command.APPLY, ((b'what do you want',),instrument),
                           ((b'improvise',),ord('y')))
        if self.swallowed(g):
            if self.lava[y,x] and not int(b[25]) & (nh.BL_MASK_LEV | nh.BL_MASK_FLY):
                return ord('.')
            return play() if instrument else ord('h')
        if hp*2<cap:
            potion=next((l for l,s in gear if b'potion' in s and b'healing' in s),None)
            if potion:
                return command(nh.Command.QUAFF, ((b'what do you want',),potion))
        if hp*7<=cap and now-self.prayed>=900:
            self.prayed=now
            return command(nh.Command.PRAY, ((b'sure you want to pray',),ord('y')))
        enemies=((g>=0)&(g<nh.NUMMONS)) | (g==nh.GLYPH_INVISIBLE)
        enemies[y,x]=False
        r=5 if self.style in ('coast','ember','vent') else 3
        nearby=enemies[max(0,y-r):y+r+1,max(0,x-r):x+r+1].any()
        interval={'ridge':4,'cinder':6,'coast':3,'valley':5,'scout':4,'sweep':7,'ember':2,'vent':4}[self.style]
        if nearby and instrument and now-self.last_music>=interval and not (now-self.gas[y,x]<3):
            return play()
        if not any(b'amulet of yendor' in s and b'being worn' in s for _,s in gear):
            return None
        if self.portal==(y,x):
            return ord('>')
        key=self.route(obs,enemies)
        if key:
            dy,dx=next((dy,dx) for dy,dx,k in DIRECTIONS if k==key)
            self.step=y+dy,x+dx
            attempt=(now,(y,x),self.step)
            if self.stuck==attempt:
                self.block[self.step]=now+6
                self.stuck=None
                return ord('s')
            self.stuck=attempt
            return ord(key)
        return ord('.')
