"""Retrace squares actually crossed on the way to an observed upstairs."""
from collections import defaultdict, deque

import numpy as np
from nle import nethack as nh

from .endgame import position, text
from .tower_route import DIRECTIONS, distance


class HomeTrail:
    def __init__(self, all_levels=False):
        self.all_levels = all_levels
        self.paths = defaultdict(lambda: defaultdict(set))
        self.stairs = defaultdict(set)
        self.previous = None
        self.down = None
        self.observed_open = set()
        self.locked = set()
        self.blocked = {}
        self.no_diagonal = set()
        self.attempt = None
        self.prompts = []
        self.same = 0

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
            self.stairs[level].update(tuple(map(int,p)) for p in np.argwhere(obs['glyphs']==nh.GLYPH_CMAP_OFF+23))
        self.previous = level, pos

    def after(self, obs, key):
        if int(nh.ACTIONS[key]) == ord('>'):
            level,pos=position(obs)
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
        goals=set(self.stairs[level])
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
        seen={q:None for q in goals}
        pending=deque(goals)
        while pending and pos not in seen:
            q=pending.popleft()
            for n in sorted(graph.get(q,())):
                if n in seen or self.blocked.get((level,n,q),-1)>now:
                    continue
                if q[0]!=n[0] and q[1]!=n[1] and any((level,p) in self.no_diagonal for p in (q,n)):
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
