"""Cross the ring of water left by the invocation before resuming the climb."""
import numpy as np
from nle import nethack as nh

from .endgame import inventory, position, text
from .tower_route import DIRECTIONS, O


class InvocationMoat:
    def __init__(self, strategy):
        self.strategy = strategy
        self.center = None
        self.delta = None
        self.prompts = []
        self.done = set()
        self.zapped = {}
        self.attempted_scroll = False

    def queue(self, command, *prompts):
        self.prompts = list(prompts)
        return int(command)

    def key(self, obs, tower, terrain, route):
        level, pos = position(obs)
        if tower.sanctum is None or level != (tower.sanctum[0], tower.sanctum[1] - 1):
            return None
        if level in self.done:
            return None
        if self.center is None:
            self.center = pos
        msg = text(obs['message']).lower()
        if self.prompts:
            if obs['misc'][2]:
                return 32
            expected, result = self.prompts.pop(0)
            if expected in msg:
                return result
            self.prompts.clear()
        if route.cursor_mode or route.tele_target is not None:
            return None
        if obs['misc'][2]:
            return ord(' ')
        if 'for instructions type' in msg or 'showing known terrain' in msg:
            return 27
        if any(obs['misc']):
            return None
        gy, gx = self.center
        if abs(pos[1] - gx) >= 6 or abs(pos[0] - gy) >= 5:
            self.done.add(level)
            return None
        water = np.isin(terrain, [O + 32, O + 41])
        if not water.any():
            return None
        bag = inventory(obs)
        now = int(obs['blstats'][nh.NLE_BL_TIME])
        glyphs = obs['glyphs']
        if self.delta is None:
            choices = []
            for dy, dx in ((0, -1), (0, 1), (-1, 0), (1, 0)):
                length = 6 if dx else 5
                lane = [(gy+k*dy, gx+k*dx) for k in range(1, length+1)]
                if not all(0 <= y < water.shape[0] and 0 < x < water.shape[1] for y,x in lane):
                    continue
                if not any(water[p] for p in lane) or water[lane[-1]]:
                    continue
                monsters = sum(0 <= int(glyphs[p]) < nh.NUMMONS for p in lane)
                y,x = lane[-1]
                apron = terrain[max(0,y-3):y+4, max(0,x-3):x+4]
                exits = np.count_nonzero((apron == O+21) | (apron == O+22))
                choices.append((monsters, -int(exits), length, dy, dx))
            if not choices:
                return None
            _, _, _, dy, dx = min(choices)
            self.delta = dy, dx
        dy, dx = self.delta
        key = ord(DIRECTIONS[dy,dx])
        nxt = pos[0] + dy, pos[1] + dx
        if not (0 <= nxt[0] < water.shape[0] and 0 < nxt[1] < water.shape[1]):
            return None
        if self.strategy == 'scroll' and not self.attempted_scroll:
            scroll = next((l for l,s in bag if 'of teleportation' in s and 'scroll' in s and 'cursed' not in s.split()), None)
            control = any(('teleport control' in s or '#questcompass' in s) and ('on left' in s or 'on right' in s) for _,s in bag)
            if scroll and control and not int(obs['blstats'][25]) & (nh.BL_MASK_CONF | nh.BL_MASK_STUN):
                self.attempted_scroll = True
                stairs = np.argwhere(terrain == O+23)
                if len(stairs):
                    dest = tuple(map(int, stairs[0]))
                else:
                    corridor = np.argwhere((terrain == O+21) | (terrain == O+22))
                    if not len(corridor):
                        return None
                    dest = max((tuple(map(int,p)) for p in corridor),
                               key=lambda p: abs(p[1]-gx)+abs(p[0]-gy))
                route.tele_target = dest
                return self.queue(nh.Command.READ, ('what do you want',scroll))
        if not water[nxt]:
            return key
        afloat = int(obs['blstats'][nh.NLE_BL_CONDITION]) & (nh.BL_MASK_FLY|nh.BL_MASK_LEV)
        boots = next(((l,s) for l,s in bag if 'named vlad shoes' in s or 'water walking' in s), None)
        if afloat or boots and 'being worn' in boots[1]:
            return key
        cold = next((l for l,s in bag if 'wand of cold' in s and ':0)' not in s and
                     (l, pos) not in self.zapped), None)
        if cold and (self.strategy == 'ice' or not boots):
            self.zapped[cold, pos] = now
            return self.queue(nh.Command.ZAP, ('what do you want',cold), ('direction',key))
        if boots:
            worn = next((l for l,s in bag if 'being worn' in s and ('boots' in s or 'shoes' in s)), None)
            if worn:
                return self.queue(nh.Command.TAKEOFF, ('what do you want',worn))
            return self.queue(nh.Command.WEAR, ('what do you want',boots[0]))
        return None
