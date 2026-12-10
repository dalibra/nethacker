"""Retrace squares actually crossed on the way to an observed upstairs."""
from collections import defaultdict, deque

import numpy as np
from nle import nethack as nh
from scipy.ndimage import uniform_filter

from .endgame import inventory, position, text
from .artifact_loot import ArtifactLoot
from .tower_route import DIRECTIONS, distance


class FloorRemedy(ArtifactLoot):
    def _wanted(self, raw, bag, gold, level):
        s=raw.lower()
        return any(t in s for t in ('potion','scroll','wand')) and 'unpaid' not in s


class HomeTrail:
    def __init__(self, all_levels=False):
        self.all_levels = all_levels
        self.paths = defaultdict(lambda: defaultdict(set))
        self.stairs = defaultdict(set)
        self.terrain = {}
        self.visits = defaultdict(int)
        self.previous = None
        self.down = None
        self.observed_open = set()
        self.locked = set()
        self.blocked = {}
        self.no_diagonal = set()
        self.attempt = None
        self.prompts = []
        self.same = 0
        self.snapshot = None
        self.motionless = 0
        self.imported = set()
        self.charted = {}
        self.destination = {}
        self.discard = {}
        self.last_step=None
        self.false_stairs=set()
        self.loot=FloorRemedy()
        self.remedies={}
        self.inspected={}

    def screen(self, obs, returning):
        level,pos=position(obs)
        marker=(level,pos,int(obs['blstats'][20]))
        self.motionless=self.motionless+1 if self.snapshot==marker else 0
        self.snapshot=marker
        message=text(obs['message']).lower()
        if any(w in message for w in ("can't go up here",'cannot go up here','no stairs up here','no staircase up here')):
            self.false_stairs.add((level,pos))
            self.stairs[level].discard(pos)
            returning.bad_stairs.add((level,pos))
            if level in self.terrain:
                self.terrain[level][pos]=nh.GLYPH_CMAP_OFF+19
            if level in returning.motion.mem:
                returning.motion.mem[level][pos]=nh.GLYPH_CMAP_OFF+19
        if self.last_step and any(w in message for w in ("it's solid stone",'cannot move diagonally',"can't move diagonally",'you bump into a wall')):
            on,origin,dest=self.last_step
            if on==level and origin==pos:
                self.blocked[level,pos,dest]=int(obs['blstats'][20])+35
                returning.tmp_block.setdefault(level,{})[dest]=int(obs['blstats'][20])+35
                self.destination.pop(level,None)
                if "solid stone" in message or 'bump into a wall' in message:
                    if level in self.terrain:
                        self.terrain[level][dest]=nh.GLYPH_CMAP_OFF+1
                    if level in returning.motion.mem:
                        returning.motion.mem[level][dest]=nh.GLYPH_CMAP_OFF+1
                if 'diagonally' in message:
                    self.no_diagonal.add((level,pos if 'out of' in message else dest))
        if level not in self.imported and level in self.terrain:
            remembered=self.terrain[level]
            memory=returning.motion.mem.setdefault(level,np.zeros_like(remembered))
            known=remembered!=0
            memory[known]=remembered[known]
            self.imported.add(level)
        if 'sense your surroundings' in message:
            g=obs['glyphs']
            known=(g>nh.GLYPH_CMAP_OFF)&(g<nh.GLYPH_CMAP_OFF+65)
            terrain=returning.motion.mem.setdefault(level,np.zeros_like(g))
            terrain[known]=g[known]
            self.stairs[level].update(tuple(map(int,p)) for p in np.argwhere(g==nh.GLYPH_CMAP_OFF+23))
            chart=self.charted.setdefault(level,np.zeros_like(g,dtype=bool))
            y,x=pos
            chart[max(0,y-5):y+7,max(1,x-9):x+11]=True
            self.destination.pop(level,None)
            return 27
        if self.motionless>30 and self.motionless%31==0:
            return 27
        return None

    def observe(self, obs):
        level, pos = position(obs)
        now = int(obs['blstats'][20])
        if self.previous is not None:
            old, start = self.previous
            if old != level:
                if self.down is not None and self.down[0] == old and self.down[1] == start and now-self.down[2] <= 2:
                    self.stairs[level].add(pos)
                self.down = None
            elif pos != start and distance(start,pos) == 1:
                network = self.paths[level]
                network[start].add(pos)
                network[pos].add(start)
        if self.previous != (level,pos):
            self.visits[level,pos] += 1
            g=obs['glyphs']
            visible=(g>nh.GLYPH_CMAP_OFF)&(g<nh.GLYPH_CMAP_OFF+65)
            terrain=self.terrain.setdefault(level,np.zeros_like(g))
            terrain[visible]=g[visible]
            self.stairs[level].update(tuple(map(int,p)) for p in np.argwhere(g==nh.GLYPH_CMAP_OFF+23))
        self.previous = level, pos

    def after(self, obs, key):
        code=int(nh.ACTIONS[key])
        level,pos=position(obs)
        for (dy,dx),label in DIRECTIONS.items():
            if code==ord(label):
                self.last_step=level,pos,(pos[0]+dy,pos[1]+dx)
                break
        if code==ord('>'):
            self.down = level,pos,int(obs['blstats'][20])

    def queue(self, key, *prompts):
        self.prompts=list(prompts)
        return int(key)

    def key(self, obs, tower):
        level,pos=position(obs)
        if level!=tower.sanctum and (not self.all_levels or level[0] not in (0,1)):
            return None
        msg=text(obs['message']).lower()
        now=int(obs['blstats'][20])
        if self.attempt is not None:
            origin, start, dest = self.attempt
            if origin==level and pos==start:
                if any(w in msg for w in ('already open','cannot lock an open door','door opens','crashes open', 'doorway has no door','door splinters','breaks open')):
                    self.observed_open.add((level,dest))
                    self.locked.discard((level,dest))
                if 'door is locked' in msg or 'door resists' in msg:
                    self.locked.add((level,dest))
                if 'diagonally' in msg and 'doorway' in msg:
                    self.no_diagonal.add((level,pos if 'out of' in msg else dest))
                if 'really attack' in msg:
                    self.blocked[level,start,dest]=now+15
                    return ord('n')
        if self.prompts:
            if obs['misc'][2]:
                return 32
            expect, answer=self.prompts.pop(0)
            if any(w in msg for w in expect):
                return answer
            self.prompts.clear()
        if any(obs['misc']):
            return None
        goals={p for p in self.stairs[level] if (level,p) not in self.false_stairs}
        if level==tower.sanctum:
            layout=tower.layouts.get(level)
            if layout:
                top,left=layout[1]
                goals={(top+15,left+63)}
            elif level in tower.landing:
                goals={tower.landing[level]}
        elif level[0]==0 and level[1]==1 and not goals:
            return None
        if pos in goals:
            return ord('<')
        graph=self.paths[level]
        if not goals or pos not in graph:
            return None
        air=bool(int(obs['blstats'][25])&(nh.BL_MASK_LEV|nh.BL_MASK_FLY))
        dry=air or any('being worn' in s and ('water walking' in s or 'named vlad shoes' in s)
                       for _,s in inventory(obs))
        terrain=self.terrain.get(level)
        seen={q:None for q in goals}
        pending=deque(goals)
        while pending and pos not in seen:
            q=pending.popleft()
            for n in sorted(graph.get(q,())):
                if n in seen or self.blocked.get((level,n,q),-1)>now:
                    continue
                if q[0]!=n[0] and q[1]!=n[1] and any((level,p) in self.no_diagonal for p in (q,n)):
                    continue
                if terrain is not None and not dry and int(terrain[q])-nh.GLYPH_CMAP_OFF in (32,41):
                    continue
                seen[n]=q
                pending.append(n)
        dest=seen.get(pos)
        if dest is None:
            return None
        directed=(level,pos,dest)
        self.same=self.same+1 if self.attempt==directed else 0
        if self.same>12:
            self.blocked[directed]=now+8
            self.same=0
            self.attempt=None
            return None
        self.attempt=directed
        direction=ord(DIRECTIONS[dest[0]-pos[0],dest[1]-pos[1]])
        glyph=int(obs['glyphs'][dest])-nh.GLYPH_CMAP_OFF
        if glyph in (15,16) and (level,dest) not in self.observed_open:
            action=nh.Command.KICK if (level,dest) in self.locked else nh.Command.OPEN
            return self.queue(action,(('direction','which door'),direction))
        return direction

    def survey(self, obs, route, tower, strategy):
        level,pos=position(obs)
        if level[0]!=1 or level==tower.sanctum or any(obs['misc']):
            return None
        if route.motion.held_keys or route.terrain_view.stage or route.tele_target is not None or route.cursor_mode:
            return None
        terrain=route.motion.mem.get(level)
        if terrain is None:
            return None
        glyph=obs['glyphs']
        visible=(glyph>nh.GLYPH_CMAP_OFF)&(glyph<nh.GLYPH_CMAP_OFF+65)
        terrain[visible]=glyph[visible]
        if any((level,tuple(p)) not in self.false_stairs for p in np.argwhere(terrain==nh.GLYPH_CMAP_OFF+23)):
            return None
        bag=inventory(obs)
        walking,diagonal,dis=route._field(obs,level,pos,terrain,bag)
        visits=route.visits.setdefault(level,np.zeros_like(glyph,dtype=np.uint16))
        chart=self.charted.setdefault(level,np.zeros_like(glyph,dtype=bool))
        now=int(obs['blstats'][20]);y,x=pos
        carve=strategy in ('dig','wide')
        chart[max(0,y-1):y+2,max(1,x-1):x+2]=True
        previous=self.destination.get(level)
        if previous and (pos==previous[0] or now-previous[1]>22):
            self.discard[level,previous[0]]=now+36
            self.destination.pop(level,None)
            previous=None
        if previous:
            target=previous[0]
        else:
            gain=uniform_filter((~chart).astype(float), size=(11,17),mode='constant')
            eligible=(dis>=0)&walking
            eligible[pos]=False
            for (which,p),until in self.discard.items():
                if which==level and until>now:
                    eligible[p]=False
            score=60*gain-0.72*np.maximum(dis,0)-2*np.minimum(visits,10)
            score[~eligible]=-999
            target=tuple(map(int,np.unravel_index(score.argmax(),score.shape)))
            remote=[]
            if strategy=='wide':
                for yy in range(4,glyph.shape[0]-1,9):
                    for xx in range(8,glyph.shape[1]-1,15):
                        p=yy,xx
                        nearby=(abs(p[0]-y)<=2 and abs(p[1]-x)<=2)
                        if nearby or gain[p]<.35 or self.discard.get((level,p),-1)>=now:continue
                        remote.append((90*gain[p]-1.3*distance(pos,p),p))
            if remote and (gain[target]<.55 or dis[target]<=3):
                target=max(remote)[1]
            elif score[target]<4 or gain[target]<.25:
                if not carve:
                    return None
                ys,xs=np.indices(glyph.shape)
                distance_map=np.maximum(np.abs(y-ys),np.abs(x-xs))
                frontier=60*gain-1.0*distance_map
                frontier[(distance_map<3)|(terrain!=0)]=-999
                frontier[:2,:]=frontier[-2:,:]=frontier[:,:2]=frontier[:,-2:]=-999
                for (which,p),until in self.discard.items():
                    if which==level and until>now:
                        frontier[p]=-999
                target=tuple(map(int,np.unravel_index(frontier.argmax(),frontier.shape)))
                if frontier[target]<1:
                    return None
            self.destination[level]=(target,now)
        if dis[target]>=0:
            key=route._step(obs,level,pos,terrain,bag,target,walking,diagonal,dis)
        elif carve:
            key=route._through_walls(obs,level,pos,[target],terrain,bag,walking)
        else:
            key=None
        if key is None:
            self.discard[level,target]=now+22
            self.destination.pop(level,None)
        return key

    def forage(self,obs,field):
        level,pos=position(obs)
        if level[0]!=1 or field.tower.sanctum is None or level[1]>=field.tower.sanctum[1]-1:
            return None
        if self.loot.phase:
            return self.loot.key(obs)
        if any(obs['misc']):
            return None
        b=obs['blstats'];now=int(b[20]);g=obs['glyphs'];route=field.return_trip
        important={glyph for glyph,o in field.known.items() if o.name in ('healing','extra healing','full healing','gain level','teleportation','magic mapping','charging','death')}
        if important:
            for p in np.argwhere(np.isin(g,tuple(important))):
                point=tuple(map(int,p));self.remedies[level,point]=now
        choices=[p for (lev,p),turn in self.remedies.items() if lev==level and now-turn<35 and distance(pos,p)<=5
                 and now>=self.inspected.get((level,p),-1)]
        if not choices:
            return None
        target=min(choices,key=lambda p:distance(pos,p))
        if target==pos:
            self.loot.tile=(level,pos);self.loot.floor[level,pos]='remedy'
            self.loot.phase='look';self.loot.remaining_keys=16;self.loot.inspected=[]
            self.inspected[level,pos]=now+50
            return int(nh.Command.LOOK)
        terrain=route.motion.mem.get(level)
        if terrain is None:
            return None
        bag=inventory(obs)
        walk,diagonal,dis=route._field(obs,level,pos,terrain,bag)
        route.visits.setdefault(level,np.zeros_like(g,dtype=np.uint16))
        if dis[target]<0 or dis[target]>8:
            return None
        return route._step(obs,level,pos,terrain,bag,target,walk,diagonal,dis)

    def fallback(self, obs, returning):
        msg=text(obs['message']).lower()
        if obs['misc'][2]:
            return 32
        if obs['misc'][0] or obs['misc'][1]:
            if 'still climb' in msg or 'leave the dungeon' in msg:
                return ord('y')
            if 'really attack' in msg:
                return ord('n')
            if msg.startswith('call ') or 'what do you want to name' in msg:
                return 13
            return 27
        level,pos=position(obs)
        g=obs['glyphs']
        terrain=returning.motion.mem.get(level)
        ways=[]
        for (dy,dx),label in DIRECTIONS.items():
            p=pos[0]+dy,pos[1]+dx
            if not (0<=p[0]<g.shape[0] and 0<p[1]<g.shape[1]):
                continue
            if dy and dx and any((level,s) in self.no_diagonal for s in (pos,p)):
                continue
            code=int(g[p])-nh.GLYPH_CMAP_OFF
            if terrain is not None and not 0<code<65:
                code=int(terrain[p])-nh.GLYPH_CMAP_OFF
            if code not in (12,13,14,19,20,21,22,23,24,25,26,27,28,33):
                continue
            if (dy and dx and code in (13,14)) or self.blocked.get((level,pos,p),-1)>int(obs['blstats'][20]):
                continue
            ways.append((self.visits[level,p],distance(p,min(self.stairs[level],key=lambda t: distance(pos,t))) if self.stairs[level] else 0,label))
        if ways:
            return ord(min(ways)[2])
        return ord('s')
