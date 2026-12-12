"""Use the visible occupants of a Wizard's Tower zoo to choose a route and weapon."""
from heapq import heappop, heappush

import numpy as np
from nle import nethack as nh

from .tower_route import DIRECTIONS


class TowerCrowd:
    def __init__(self, stealth, use_rays):
        self.stealth = stealth
        self.use_rays = use_rays
        self.tried_stealth = False
        self.shots = {}
        self.petrifiers = {'cockatrice', 'chickatrice', 'green slime', 'Medusa'}
        self.exposure = {}
        self.occupants = {}

    def observe(self, obs, pos):
        glyphs = obs['glyphs']
        self.exposure = {}
        self.occupants = {}
        if int(obs['blstats'][25]) & nh.BL_MASK_HALLU:
            return
        for yy, xx in np.argwhere(glyphs < nh.NUMMONS):
            point = int(yy), int(xx)
            if point == pos:
                continue
            species = nh.permonst(int(glyphs[point]))
            self.occupants[point] = species
            if species.mname not in self.petrifiers:
                continue
            for dy, dx in DIRECTIONS:
                neighbor = point[0] + dy, point[1] + dx
                self.exposure[neighbor] = self.exposure.get(neighbor, 0) + 2.5
            self.exposure[point] = self.exposure.get(point, 0) + 18

    def path(self, tower, pos):
        distance = {pos: 0}
        first = {}
        queue = [(0, pos)]

        def tile(p):
            y, x = p[0] - tower.home[0], p[1] - tower.home[1]
            if 0 <= y < len(tower.layout) and 0 <= x < len(tower.layout[y]):
                return tower.layout[y][x]
            return 'X'

        while queue:
            cost, p = heappop(queue)
            if cost != distance[p]:
                continue
            if p == tower.goal:
                q, action, terrain = first[p]
                return cost, q, action, terrain
            for (dy, dx), char in DIRECTIONS.items():
                q = p[0] + dy, p[1] + dx
                terrain = tile(q)
                if terrain not in '.+S':
                    continue
                if dx and dy:
                    if terrain in '+S' or tile(p) in '+S':
                        continue
                    if tile((p[0], q[1])) not in '.+S' and tile((q[0], p[1])) not in '.+S':
                        continue
                cost_q = cost + 1 + .3 * bool(dy and dx) + .18 * (terrain in '+S')
                cost_q += self.exposure.get(q, 0) + .35 * (q in self.occupants)
                cost_q += min(2, tower.visits.get(q, 0) * .075)
                if cost_q >= distance.get(q, float('inf')):
                    continue
                distance[q] = cost_q
                first[q] = (q, ord(char), terrain) if p == pos else first[p]
                heappush(queue, (cost_q, q))
        return None

    def defend(self, tower, obs, pos, bag, nextp):
        msg = bytes(obs['message']).split(b'\0')[0].decode('latin1').lower()
        if 'nothing happens' in msg and tower.wand:
            tower.dry.add(tower.wand)

        def zap(letter, key):
            tower.wand = letter
            tower.pending = [('what do you want to zap', letter), ('direction', key)]
            return int(nh.Command.ZAP)

        def available(wanted):
            return next((letter for letter, desc in bag if wanted in desc
                         and letter not in tower.dry and '(0:0)' not in desc), None)

        if self.stealth and not self.tried_stealth:
            self.tried_stealth = True
            wand = available('wand of make invisible')
            if wand:
                return zap(wand, ord('.'))
        if int(obs['blstats'][25]) & (nh.BL_MASK_HALLU | nh.BL_MASK_BLIND):
            return None
        now = int(obs['blstats'][20])
        target = self.occupants.get(nextp)
        if self.use_rays:
            shots = []
            g = obs['glyphs']
            for (dy, dx), char in DIRECTIONS.items():
                danger = []
                for step in range(1, 6):
                    point = pos[0] + dy * step, pos[1] + dx * step
                    if not (0 <= point[0] < g.shape[0] and 0 <= point[1] < g.shape[1]):
                        break
                    if nh.GLYPH_CMAP_OFF < int(g[point]) <= nh.GLYPH_CMAP_OFF + 16:
                        break
                    species = self.occupants.get(point)
                    if species and species.mname in self.petrifiers and (step <= 2 or point == nextp):
                        danger.append((point, species.mname, step))
                if not danger:
                    continue
                point, name, steps = danger[0]
                priority = 5 * (steps == 1) + 3 * (point == nextp) + len(danger)
                if name == 'green slime':
                    names = ('sleep', 'fire', 'magic missile', 'striking')
                else:
                    names = ('cold', 'lightning', 'magic missile', 'sleep')
                for rank, wandname in enumerate(names):
                    wand = available('wand of ' + wandname)
                    if wand is None:
                        continue
                    previous = self.shots.get((wand, point), -100)
                    if now - previous <= (12 if wandname == 'sleep' else 1):
                        continue
                    shots.append((priority, -rank, -steps, point, wand, ord(char)))
                    break
            if shots:
                _, _, _, point, wand, key = max(shots)
                self.shots[wand, point] = now
                return zap(wand, key)
        if target and target.mname in self.petrifiers:
            blade = next(((l, desc) for l, desc in bag if 'excalibur' in desc), None)
            if blade and 'weapon in hand' not in blade[1]:
                tower.pending = [('what do you want to wield', blade[0])]
                return int(nh.Command.WIELD)
            return ord(DIRECTIONS[nextp[0]-pos[0], nextp[1]-pos[1]])
        return None
