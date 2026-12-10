"""Recover a digging implement in the ordinary Mines before opening the Wizard's island."""
from collections import defaultdict, deque
import re

import numpy as np
from nle import nethack as nh
from scipy.ndimage import maximum_filter

from .ascent_route import AscentRoute
from .endgame import inventory, kind, position, text
from .known_terrain import KnownTerrain
from .tower_route import DIRECTIONS, O, TowerRoute, distance


TOOLS = {nh.GLYPH_OBJ_OFF+i for i in range(nh.NUM_OBJECTS)
         if nh.objdescr.from_idx(i).oc_name in ('pick-axe', 'dwarvish mattock')}
MINERS = {i:nh.permonst(i).mname.lower() for i in range(nh.NUMMONS)
          if nh.permonst(i).mname in ('dwarf', 'dwarf lord', 'dwarf king', 'Elvenking', 'Elvenqueen')}
TOOL_NAMES = ('pick-axe','broad pick','mattock','wand of digging')


class MineMemory:
    def __init__(self):
        self.last = None
        self.entry = None

    def observe(self, obs):
        level, pos = position(obs)
        if level[0] == 2 and self.last is not None and self.last[0][0] == 0:
            self.entry = self.last
        self.last = level, pos


class MiningProvisions:
    def __init__(self):
        self.memory = MineMemory()
        self.journey = None
        self.phase = 'seek'
        self.levelport = None
        self.next_orb = -1
        self.observed = defaultdict(set)
        self.route = TowerRoute()
        self.map = AscentRoute()
        self.terrain = KnownTerrain()
        self.previous = None
        self.wrong = set()
        self.probe = None
        self.backtrack = None
        self.pending_loot = 0
        self.loot_stage = None
        self.loot_lines = []
        self.inspected = set()
        self.last_miners = {}
        self.melee_at = None
        self.cursor = None
        self.destination = None
        self.first_mine = None
        self.moves = 0
        self.last_search = {}
        self.in_shop = False
        self.attack = False

    def _orb(self, obs, bag, depth):
        now = int(obs['blstats'][20])
        if any(obs['misc']) or now < self.next_orb or int(obs['blstats'][25]) & (nh.BL_MASK_CONF|nh.BL_MASK_STUN):
            return None
        orb = next((k for k,s in bag if 'orb of fate' in s), None)
        control = any('teleport control' in s and ('on right hand' in s or 'on left hand' in s) for _,s in bag)
        if orb is None or not control:
            return None
        self.next_orb = now + 140
        self.levelport = orb, deque(map(ord,str(depth)))
        return int(nh.Command.INVOKE)

    def _dialogs(self, obs, msg):
        if self.levelport is not None:
            letter, digits = self.levelport
            if obs['misc'][2]:
                return 32
            if 'what do you want to invoke' in msg:
                return letter
            if 'to what level' in msg:
                if digits:
                    return digits.popleft()
                self.levelport = None
                return 13
            self.levelport = None
        if self.attack and 'really attack' in msg and 'dwarf' in msg:
            self.attack = False
            return ord('y')
        if self.cursor is not None:
            if not msg or any(s in msg for s in ('where do you want to be teleported','desired position','for instructions type')):
                if obs['misc'][2] and b'--More--' in obs['tty_chars'].tobytes():
                    return 32
                y,x = map(int,obs['tty_cursor']); dy,dx=self.cursor[0]-y+1,self.cursor[1]-x
                if not (dy or dx):
                    self.cursor = None
                    return ord('.')
                return ord(DIRECTIONS[int(np.sign(dy)),int(np.sign(dx))])
            self.cursor = None
        if self.loot_stage is not None:
            rows = [text(row) for row in obs['tty_chars']]
            if self.loot_stage == 'look':
                self.loot_lines.extend([msg,*[s.lower() for s in rows]])
                if obs['misc'][2]:
                    return 32
                self.loot_stage = None
                if any(term in line for term in TOOL_NAMES for line in self.loot_lines):
                    self.loot_stage = 'menu'
                    return int(nh.Command.PICKUP)
                return None
            if self.loot_stage == 'end':
                self.loot_stage = None
                return 13
            if 'pick up what' in ' '.join(rows).lower():
                for row in rows:
                    match = re.search(r'([A-Za-z]) [-+] .*(?:pick-axe|broad pick|mattock|wand of digging)',row,re.I)
                    if match:
                        self.loot_stage = 'end'
                        return ord(match[1])
                self.loot_stage = None
                return 27
            self.loot_stage = None
        return None

    def _travel(self, obs, level, pos, bag, target, terrain):
        self.destination = target
        if pos == target:
            return None
        self.map.visits.setdefault(level, np.zeros(terrain.shape, dtype=np.uint16))
        walk, diagonal, dist = self.map._field(obs, level, pos, terrain, bag)
        if dist[target] > 0:
            move = self.map._step(obs, level, pos, terrain, bag, target, walk, diagonal, dist)
            if self.map.motion.held_keys:
                self.route.held_keys = self.map.motion.held_keys
            return move
        return self.route._move(obs, terrain, level, pos, target, bag)

    def key(self, obs):
        level,pos = position(obs); bag=inventory(obs)
        b=obs['blstats']; now=int(b[20]); msg=text(obs['message']).lower()
        if self.phase == 'done' or not any(kind(s)=='holder' and '7 candles' in s for _,s in bag):
            return None
        if self.previous and self.previous[0] != level:
            old,oldpos = self.previous
            self.destination = None
            if old[0] == 0 and level[0] == 2:
                self.memory.entry = old, oldpos
                self.first_mine = level,pos
            if self.probe and self.probe[0] == old and level[0]==0 and old[0]==0:
                self.wrong.add(self.probe)
                self.probe = None
                self.backtrack = level,pos
        self.previous = level,pos
        if 'where do you want to be teleported' in msg:
            self.cursor = self.destination or pos
        action = self._dialogs(obs,msg)
        if action is not None:
            return action
        carrying = any(('pick-axe' in s or 'broad pick' in s or 'mattock' in s or 'wand of digging' in s)
                       and '(0:0)' not in s and '(1:0)' not in s and 'unpaid' not in s for _,s in bag)
        if carrying and self.phase == 'seek':
            self.phase = 'return' if self.journey is not None else 'done'
        if self.phase == 'done':
            return None
        if level[0] not in (0,2,6):
            if self.phase == 'return':
                self.phase = 'done'
            return None
        if self.terrain.stage is not None:
            return self.terrain.key(obs, self.route.mem[level])
        if self.route.held_keys:
            action=self.route._next_prompt(obs)
            if action is not None:
                return action
        if any(obs['misc']):
            return None
        if self.backtrack is not None:
            if self.backtrack == (level,pos):
                self.backtrack = None
                return ord('<')
            self.backtrack = None
        if self.phase == 'seek' and not carrying and level[0] == 6:
            if level[1] != 3:
                return None
            self.journey = True
            floor = self.memory.entry[0][1] if self.memory.entry else 3
            return self._orb(obs,bag,floor)
        if self.phase == 'return' and level[0] == 0:
            self.destination=None
            return self._orb(obs,bag,50) or ord('.')
        if self.journey is None:
            self.journey = True
        if level[0] == 2 and self.phase == 'return' and level[1] > 1:
            action=self._orb(obs,bag,int(b[12])-level[1]+1)
            if action is not None:
                return action
        terrain = self.route._update(obs,level,pos)
        g = obs['glyphs']
        for p in np.argwhere(np.isin(g,list(TOOLS))):
            self.observed[level].add(tuple(map(int,p)))
        if level[0] == 2 and self.phase=='seek' and not int(b[25]) & nh.BL_MASK_HALLU:
            miners = {tuple(map(int,p)):MINERS[int(g[tuple(p)])] for p in np.argwhere(np.isin(g,list(MINERS)))
                      if tuple(map(int,p))!=pos}
            if 'you kill' in msg or 'you destroy' in msg:
                if self.melee_at is not None and self.melee_at[0]==level and (any(s in msg for s in MINERS.values()) or 'kill it!' in msg):
                    self.observed[level].add(self.melee_at[1])
                self.observed[level].update(p for p,n in self.last_miners.get(level,{}).items()
                                          if distance(pos,p)<=1 and n in msg)
                self.melee_at=None
            for p in np.argwhere(np.isin(g,[nh.GLYPH_BODY_OFF+k for k in MINERS])):
                tile=tuple(map(int,p))
                if (level,tile) not in self.inspected:
                    self.observed[level].add(tile)
            self.last_miners[level]=miners
        else:
            miners={}
        if 'you see here' in msg and any(s in msg for s in ('pick-axe','mattock','broad pick')):
            self.observed[level].add(pos)
        if self.phase == 'seek':
            if pos in self.observed[level] and now >= self.pending_loot:
                self.pending_loot = now + 3
                self.observed[level].discard(pos)
                self.inspected.add((level,pos))
                self.loot_stage='look'
                self.loot_lines=[]
                return ord(':')
            for p in sorted(self.observed[level], key=lambda p:distance(p,pos)):
                key=self._travel(obs,level,pos,bag,p,terrain)
                if key is not None:
                    return key
        if int(b[21]) >= 3 or int(b[10])*2 < int(b[11]):
            return None
        if level[0] == 0 and self.phase == 'seek' and self.memory.entry and level != self.memory.entry[0]:
            return self._orb(obs,bag,self.memory.entry[0][1]) or ord('.')
        read=self.terrain.start(level,now,90)
        if read is not None:
            return read
        if level[0] == 2 and self.phase == 'seek' and not int(b[25]) & nh.BL_MASK_HALLU:
            for other in sorted(miners,key=lambda p:distance(p,pos)):
                dr=other[0]-pos[0],other[1]-pos[1]
                if dr in DIRECTIONS:
                    self.attack=True
                    self.melee_at=level,other
                    return ord(DIRECTIONS[dr])
                step=self._travel(obs,level,pos,bag,other,terrain)
                if step is not None:
                    return step
        ascend = self.phase == 'return' or level[0]==0 and level[1]>4 and self.phase=='seek'
        symbol=O + (23 if ascend else 24)
        stairs = [tuple(map(int,p)) for p in np.argwhere(terrain == symbol)]
        if level[0]==0 and self.phase=='seek' and self.memory.entry and level==self.memory.entry[0]:
            stairs = [self.memory.entry[1]]
        elif level[0]==2 and self.phase=='return' and level[1]==1 and self.first_mine:
            stairs = [self.first_mine[1]]
        stairs=[p for p in stairs if (level,p) not in self.wrong]
        for p in sorted(stairs,key=lambda p:distance(p,pos)):
            if p == pos:
                self.probe=level,pos
                self.destination=None
                return ord('<' if ascend else '>')
            key=self._travel(obs,level,pos,bag,p,terrain)
            if key is not None:
                return key
        visits=self.map.visits.setdefault(level,np.zeros(terrain.shape,dtype=np.uint16));visits[pos]+=1
        walk,diagonal,dist=self.map._field(obs,level,pos,terrain,bag)
        fronts=(dist>0)&(visits==0)&maximum_filter(terrain==0,size=3)
        if fronts.any():
            p=min((tuple(map(int,p)) for p in np.argwhere(fronts)),key=lambda p:(int(dist[p]),p))
            return self._travel(obs,level,pos,bag,p,terrain)
        return None
