"""Terrain, stairs and adjacent steps actually observed on the way into the dungeon."""
from collections import defaultdict
from copy import deepcopy
import numpy as np
from nle import nethack as nh


class PilgrimageTerrain:
    def __init__(self):
        self.paths = defaultdict(lambda: defaultdict(set))
        self.stairs = defaultdict(set)
        self.terrain = {}
        self.chart_terrain = {}
        self.chart_stairs = defaultdict(set)
        self.other_down = []
        self.previous = None
        self.down = None
        self.sanctum = None
        self.entry = None

    def advance(self, obs, action):
        b = obs['blstats']
        level = tuple(map(int,b[23:25]))
        pos = int(b[1]),int(b[0])
        turn = int(b[20])
        msg = bytes(obs['message']).split(b'\0',1)[0].lower()
        moved = self.previous != (level,pos)
        if self.sanctum is None and b'top of a stairwell leading down' in bytes(obs['message']).lower():
            self.sanctum = level[0],level[1]+1
        if level == self.sanctum and self.entry is None:
            self.entry = pos
        if moved:
            old, start = self.previous or (None,None)
            if old == level and max(abs(start[0]-pos[0]), abs(start[1]-pos[1])) == 1:
                self.paths[level][start].add(pos)
                self.paths[level][pos].add(start)
            elif (old is not None and old[0] == level[0] and old[1]+1 == level[1] and self.down
                    and self.down[:2] == (old,start) and turn-self.down[2] <= 2):
                self.stairs[level].add(pos)
            elif old is not None and old != level and self.down and self.down[:2] == (old,start) and turn-self.down[2] <= 2:
                self.other_down.append((turn,old,level,pos))
            if old != level:
                self.down = None
            g = obs['glyphs']
            mem = self.terrain.setdefault(level,np.zeros_like(g))
            if not int(b[25]) & nh.BL_MASK_HALLU:
                visible = (g>nh.GLYPH_CMAP_OFF) & (g<nh.GLYPH_CMAP_OFF+65)
                mem[visible] = g[visible]
                self.stairs[level].update(tuple(map(int,p)) for p in np.argwhere(g == nh.GLYPH_CMAP_OFF+23))
            if not mem[pos]:
                mem[pos] = nh.GLYPH_CMAP_OFF + 19
            self.previous = level,pos
        if moved or b'sense your surroundings' in msg or b'showing known terrain' in msg:
            glyph = obs['glyphs']
            chart = self.chart_terrain.setdefault(level,np.zeros_like(glyph))
            if not int(b[25]) & nh.BL_MASK_HALLU:
                visible = (glyph>nh.GLYPH_CMAP_OFF) & (glyph<nh.GLYPH_CMAP_OFF+65)
                chart[visible] = glyph[visible]
                self.chart_stairs[level].update(tuple(map(int,p)) for p in np.argwhere(glyph == nh.GLYPH_CMAP_OFF+23))
            if moved and not chart[pos]:
                chart[pos] = nh.GLYPH_CMAP_OFF + 19
        if b'fall through' in msg or b'fall down' in msg or b'gaping hole' in msg:
            self.down = None
        if int(nh.ACTIONS[action]) == ord('>') and not any(obs['misc']) and b'direction' not in msg:
            self.down = level,pos,turn

    def restore(self, field, level):
        origin = self.sanctum
        self.stairs[origin].add(self.entry)
        self.terrain[origin][self.entry] = nh.GLYPH_CMAP_OFF + 23
        field.tower.sanctum = origin
        field.tower.branch_level = origin
        field.tower.landing[origin] = self.entry
        field.tower.mem[origin] = self.terrain[origin].copy()
        for attr in ('paths','stairs','terrain'):
            getattr(field.trail,attr).update(deepcopy(getattr(self,attr)))
        field.exit.levels.update({f: terr.copy() for f,terr in self.terrain.items()})
        field.exit.entered[origin] = self.entry
        field.exit.last = level
        if hasattr(field, 'side_stairs'):
            self.chart_terrain[origin][self.entry] = nh.GLYPH_CMAP_OFF + 23
            field.tower.mem[origin] = self.chart_terrain[origin].copy()
            field.trail.terrain.update({f: terr.copy() for f, terr in self.chart_terrain.items()})
            field.exit.levels.update({f: terr.copy() for f, terr in self.chart_terrain.items()})
            for f, stairs in self.chart_stairs.items():
                field.trail.stairs[f].update(stairs)
            field.side_stairs.restore(self.other_down)
