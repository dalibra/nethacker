"""Track a second petrifier on the invocation floor using ordinary telepathy and sight."""
import numpy as np
from nle import nethack as nh
from .artifact_loot import ArtifactLoot
from .ascent_route import AscentRoute
from .endgame import inventory, position, text
from .tower_route import DIRECTIONS, distance


SPECIES = {i for i in range(nh.NUMMONS) if nh.permonst(i).mname in ('cockatrice', 'chickatrice')}
LIVE = SPECIES | {nh.GLYPH_DETECT_OFF + i for i in SPECIES}
DEAD = {nh.GLYPH_BODY_OFF + i for i in SPECIES}


def body(s):
    return 'cockatrice corpse' in s or 'chickatrice corpse' in s


class FreshCorpse(ArtifactLoot):
    def _wanted(self, raw, bag, gold, level):
        return body(raw)


class RitualPetrifier:
    def __init__(self, lure=False):
        self.walk = AscentRoute()
        self.loot = FreshCorpse()
        self.seen = {}
        self.start = None
        self.limit = None
        self.pos = None
        self.level = None
        self.target = None
        self.hit = None
        self.fallen = None
        self.inspected = set()
        self.ignored = set()
        self.before = set()
        self.asked = None
        self.sighted = -100
        self.phase = None
        self.done = False
        self.stalled = {}
        self.cursor = None
        self.lure = lure

    def _track(self, obs, level, pos):
        g=obs['glyphs']
        birds=[tuple(map(int,p)) for p in np.argwhere(np.isin(g,list(LIVE)))]
        if birds:
            self.seen[level]=sorted(birds,key=lambda p:distance(pos,p))
        if self.start is not None and birds:
            best=next((p for p in self.seen[level] if p not in self.ignored),None)
            if best and distance(pos,best)<=16:self.target=best

    def _move(self, obs, route, level, pos, target, bag):
        if pos==target:return None
        terrain=route._update(obs,level,pos)
        self.walk.visits.setdefault(level,np.zeros(terrain.shape,dtype=np.uint16))
        walk,diag,dis=self.walk._field(obs,level,pos,terrain,bag)
        key=(self.walk._step(obs,level,pos,terrain,bag,target,walk,diag,dis) if dis[target]>0 else
             self.walk._through_walls(obs,level,pos,[target],terrain,bag,walk))
        if self.walk.motion.held_keys:route.held_keys=self.walk.motion.held_keys
        if key is None:key=route._move(obs,terrain,level,pos,target,bag)
        return key

    def key(self, obs, route):
        level,pos=position(obs);b=obs['blstats'];now=int(b[20]);msg=text(obs['message']).lower()
        if self.done or level[0]!=1:return None
        if not int(b[25]) & nh.BL_MASK_HALLU:self._track(obs,level,pos)
        bag=inventory(obs)
        if self.start is None:
            if 'strange vibration' not in msg or not any('gloves' in s and 'being worn' in s for l,s in bag):return None
            self.start=now;self.limit=now+125;self.level=level;self.pos=pos
            self.before={l for l,s in bag if body(s)}
            route.ritual_keys.ritual.observe(obs)
        if level!=self.level:self.done=True;return None
        if self.phase=='invoke':
            if not any(obs['misc']) and int(b[25]) & (nh.BL_MASK_CONF|nh.BL_MASK_STUN|nh.BL_MASK_HALLU):return ord('.')
            return route.key(obs)
        if 'where do you want to be teleported' in msg or 'desired position' in msg:
            if self.phase=='return' or self.target is None or self.lure:
                self.cursor=self.pos
            else:
                terrain=route._update(obs,level,pos);g=obs['glyphs'];t=self.target
                walkable=(terrain>=nh.GLYPH_CMAP_OFF+19)&(terrain<=nh.GLYPH_CMAP_OFF+22)
                legal=[tuple(map(int,p)) for p in np.argwhere(walkable & (g>=nh.NUMMONS))]
                legal.append(self.pos)
                self.cursor=min(legal,key=lambda p:(distance(t,p),distance(pos,p)))
        if self.cursor is not None:
            y,x=map(int,obs['tty_cursor']);dy=self.cursor[0]-(y-1);dx=self.cursor[1]-x
            if not dy and not dx:self.cursor=None;return ord('.')
            return ord(DIRECTIONS[int(np.sign(dy)),int(np.sign(dx))])
        if 'for instructions type' in msg or 'showing known terrain' in msg or msg.startswith('#'):
            return 27
        if not msg and not any(obs['misc']) and tuple(map(int,obs['tty_cursor']))!=(pos[0]+1,pos[1]):return 27
        if self.asked:
            if obs['misc'][2]:return 32
            word,letter=self.asked;self.asked=None
            if word in msg:return letter
        if self.loot.phase:
            key=self.loot.key(obs)
            if key is not None:return key
        if route.held_keys:
            key=route._next_prompt(obs)
            if key is not None:return key
        if self.hit and ('you kill the cockatrice' in msg or 'you kill the chickatrice' in msg):
            self.fallen=self.hit
        for p in np.argwhere(np.isin(obs['glyphs'],list(DEAD))):
            q=tuple(map(int,p))
            if q not in self.inspected and distance(pos,q)<=12:self.fallen=q;break
        if any(obs['misc']):return 32 if obs['misc'][2] else 27
        if ({l for l,s in bag if body(s)}-self.before or any(body(s) and s[0].isdigit() for _,s in bag)
                or now>self.limit or int(b[10])*100< int(b[11])*48 or int(b[25]) & nh.BL_MASK_STONE):
            self.phase='return'
        if self.phase=='return':
            blind=next((l for l,s in bag if 'blindfold' in s and 'being worn' in s),None)
            if blind:
                self.asked='what do you want to use',blind
                return int(nh.Command.APPLY)
            if pos==self.pos:
                self.phase='invoke'
                return route.key(obs)
            return self._move(obs,route,level,pos,self.pos,bag) or ord('.')
        blind=next(((l,s) for l,s in bag if 'blindfold' in s),None)
        if blind and 'being worn' in blind[1]:
            self.asked='what do you want to use',blind[0]
            return int(nh.Command.APPLY)
        if self.fallen:
            if pos==self.fallen:
                self.inspected.add(pos);self.ignored.add(pos);self.fallen=None;self.hit=None;self.target=None
                self.loot.floor[level,pos]='petrifier'
                return self.loot.key(obs)
            return self._move(obs,route,level,pos,self.fallen,bag) or ord('.')
        g=obs['glyphs'];visible=[tuple(map(int,p)) for p in np.argwhere(np.isin(g,list(LIVE)))]
        if self.target and self.target not in visible and now-self.sighted>=(14 if self.lure else 6) and blind and not int(b[25])&nh.BL_MASK_BLIND:
            self.sighted=now; self.asked='what do you want to use',blind[0]
            return int(nh.Command.APPLY)
        if self.target is None:
            targets=[p for p in self.seen.get(level,()) if p not in self.ignored]
            if targets and distance(pos,targets[0])<=18:self.target=targets[0]
            elif blind and now-self.sighted>=6:
                self.sighted=now;self.asked='what do you want to use',blind[0]
                return int(nh.Command.APPLY)
            else:self.phase='return';return None
        if self.target in visible and distance(pos,self.target)<=1:
            sword=next(((l,s) for l,s in bag if 'excalibur' in s),None)
            if sword and 'weapon in hand' not in sword[1]:
                self.asked='what do you want to wield',sword[0]
                return int(nh.Command.WIELD)
            self.hit=self.target
            return ord(DIRECTIONS[self.target[0]-pos[0],self.target[1]-pos[1]])
        if self.lure and now-self.start<=65:
            dangers=[(int(g[pos[0]+dy,pos[1]+dx]),key) for (dy,dx),key in DIRECTIONS.items()
                     if 0<=pos[0]+dy<g.shape[0] and 0<pos[1]+dx<g.shape[1] and g[pos[0]+dy,pos[1]+dx]<nh.NUMMONS]
            if dangers:
                monster,key=max(dangers,key=lambda pair:nh.permonst(pair[0]).difficulty)
                petrifier=next(((l,s) for l,s in bag if body(s)),None)
                sword=next(((l,s) for l,s in bag if 'excalibur' in s),None)
                arm=petrifier if petrifier and not nh.permonst(monster).mresists&0x80 else sword
                if arm and 'weapon in hand' not in arm[1]:
                    self.asked='what do you want to wield',arm[0];return int(nh.Command.WIELD)
                return ord(key)
            return ord('.')
        if self.target==pos:
            self.ignored.add(pos);self.target=None
            return ord('.')
        return self._move(obs,route,level,pos,self.target,bag) or ord('.')
