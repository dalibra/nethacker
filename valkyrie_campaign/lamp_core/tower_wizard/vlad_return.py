"""Retrace the lower tower's passages to the observed branch staircase."""
from collections import defaultdict, deque
from nle import nethack as nh
from .endgame import inventory, kind, position, text
from .tower_route import DIRECTIONS, O


class VladReturn:
    def __init__(self):
        self.first = None
        self.stair = None
        self.last = None
        self.passages = defaultdict(set)
        self.last_turn = None
        self.tries = 0

    def observe(self, obs):
        level, pos = position(obs)
        if level != (6, 3):
            self.last = None
            return
        if self.first is None:
            self.first = pos
        glyphs = obs['glyphs']
        if int(glyphs[self.first]) == O + 24:
            self.stair = self.first
        if self.last is not None and self.last != pos and max(abs(pos[0]-self.last[0]), abs(pos[1]-self.last[1])) == 1:
            self.passages[self.last].add(pos)
            self.passages[pos].add(self.last)
        self.last = pos

    def key(self, obs, route):
        level, pos = position(obs)
        if level != (6, 3):
            return None
        bag = inventory(obs)
        if not any(kind(s) == 'holder' and '7 candles' in s for _, s in bag):
            return None
        if any(obs['misc']) or text(obs['message']).lower().startswith('showing known terrain'):
            return None
        if self.stair is None:
            return None
        if pos == self.stair:
            return ord('>')
        turn = int(obs['blstats'][nh.NLE_BL_TIME])
        if self.last_turn == (turn, pos):
            self.tries += 1
        else:
            self.last_turn = turn, pos
            self.tries = 0
        if self.tries > 3 or pos not in self.passages:
            return None
        queue = deque([self.stair])
        parent = {self.stair: None}
        while queue:
            p = queue.popleft()
            for n in sorted(self.passages[p]):
                if n not in parent:
                    parent[n] = p
                    queue.append(n)
        dest = parent.get(pos)
        if dest is None:
            return None
        delta = dest[0]-pos[0], dest[1]-pos[1]
        if abs(delta[0]) + abs(delta[1]) == 1:
            terrain = route._update(obs, level, pos)
            if int(terrain[dest]) in (O + 15, O + 16):
                return route._move(obs, terrain, level, pos, dest, bag)
        return ord(DIRECTIONS[delta])
