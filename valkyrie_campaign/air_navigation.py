"""Navigate the Plane of Air with observed weather and the recoil from one quivered coin."""
from heapq import heappop, heappush

import numpy as np
from nle import nethack as nh
from scipy.ndimage import maximum_filter


DIRECTIONS = ((-1,0,'k'), (0,-1,'h'), (0,1,'l'), (1,0,'j'),
              (-1,-1,'y'), (-1,1,'u'), (1,-1,'b'), (1,1,'n'))
OPPOSITE = {key: other for dy, dx, key in DIRECTIONS for oy, ox, other in DIRECTIONS
            if (oy, ox) == (-dy, -dx)}
STYLES = ('clear', 'brisk', 'lee', 'ward', 'steady', 'bearing')


class AirNavigation:
    def __init__(self, style):
        self.style = style
        self.heat = None
        self.portal = None
        self.cloud = None
        self.known_hazard = None
        self.last_music = -100
        self.last_quiver = -100

    def observe(self, obs, msg):
        from nhbot.return_rooms.portal_search import PortalSearch
        b, glyphs = obs['blstats'], obs['glyphs']
        y, x, now = int(b[1]), int(b[0]), int(b[20])
        if self.heat is None:
            self.heat = PortalSearch(-2, glyphs.shape)
            self.heat.area[:,79:] = False
            self.heat.possible &= self.heat.area
            self.cloud = np.zeros(glyphs.shape, dtype=bool)
            self.known_hazard = np.full(glyphs.shape, -100, dtype=np.int32)
        self.heat.visit((y,x), now, msg.decode('latin1'))
        if int(b[25]) & nh.BL_MASK_HALLU:
            return
        sky = glyphs == nh.GLYPH_CMAP_OFF + 39
        self.cloud[sky] = False
        self.cloud[glyphs == nh.GLYPH_CMAP_OFF + 40] = True
        self.known_hazard[glyphs == nh.GLYPH_CMAP_OFF + 77] = now
        if b'burning your lungs' in msg or b'spit blood' in msg:
            self.known_hazard[y,x] = now
        visible = np.argwhere(glyphs == nh.GLYPH_CMAP_OFF + 58)
        if len(visible):
            self.portal = tuple(map(int, visible[0]))

    def move(self, obs, enemies):
        b = obs['blstats']
        pos = int(b[1]), int(b[0])
        now = int(b[20])
        yy, xx = self.heat.yy, self.heat.xx
        candidates = self.heat.possible.copy()
        if self.portal:
            candidates[:] = False
            candidates[self.portal] = True
        if not candidates.any():
            candidates = self.heat.area.copy()
        cy, cx = np.argwhere(candidates).mean(axis=0)
        bias = (.45 if self.style == 'bearing' else .14) * (abs(yy - cy) + abs(xx - cx))
        danger = maximum_filter(enemies, size=3).astype(float)
        if self.style in ('ward','lee'):
            danger += .4 * maximum_filter(enemies, size=5)
        penalty = (1.8 if self.style == 'brisk' else 4.5) * danger + enemies * 14.
        penalty += (1.3 if self.style in ('bearing','brisk') else 4.) * self.cloud
        penalty += (now - self.known_hazard < 12) * 25
        penalty += np.minimum(self.heat.visits, 8) * (.65 if self.style == 'steady' else 1.35)
        cost = np.full(yy.shape, np.inf)
        cost[pos] = 0.
        frontier = [(0., pos, '')]
        best, best_key = np.inf, None
        while frontier:
            distance, (y,x), first = heappop(frontier)
            if distance != cost[y,x]:
                continue
            if distance >= best:
                break
            if first and candidates[y,x]:
                rank = distance + (0. if self.portal else bias[y,x])
                if rank < best:
                    best, best_key = rank, first
            for dy, dx, key in DIRECTIONS:
                ny, nx = y+dy, x+dx
                if 0 <= ny < yy.shape[0] and 1 <= nx < yy.shape[1]:
                    step = distance + 1. + .045 * (dy != 0 and dx != 0) + penalty[ny,nx]
                    if step < cost[ny,nx]:
                        cost[ny,nx] = step
                        heappush(frontier, (step, (ny,nx), first or key))
        return best_key

    def key(self, obs, gear, command, ignored):
        b, glyphs = obs['blstats'], obs['glyphs']
        now, busy = int(b[20]), int(b[25])
        y, x = int(b[1]), int(b[0])
        swallowed = ((glyphs >= nh.GLYPH_SWALLOW_OFF) & (glyphs < nh.GLYPH_WARNING_OFF)).any()
        enemies = ((glyphs >= 0) & (glyphs < nh.NUMMONS)) | (glyphs == nh.GLYPH_INVISIBLE)
        enemies[y,x] = False
        nearby = np.argwhere(enemies & (np.maximum(abs(self.heat.yy-y), abs(self.heat.xx-x)) <= 3))
        instrument = next((l for l,s in gear if b'bugle' in s or b'tooled horn' in s), None)
        def play():
            self.last_music = now
            return command(nh.Command.APPLY, ((b'what do you want',),instrument),
                           ((b'improvise',),ord('y')))
        if swallowed:
            return play() if instrument else ord('h')
        if int(b[10]) * 2 < int(b[11]):
            potion = next((l for l,s in gear if b'healing' in s and b'potion' in s), None)
            if potion:
                return command(nh.Command.QUAFF, ((b'what do you want',),potion))
        bird = next(((l,s) for l,s in gear if b'corpse' in s and (b'cockatrice' in s or b'chickatrice' in s)), None)
        gloves = any(b'being worn' in s and (b'gloves' in s or b'gauntlets' in s) for l,s in gear)
        if bird and gloves and not busy & nh.BL_MASK_HALLU and self.style not in ('brisk','steady'):
            for ny,nx in nearby:
                index = int(glyphs[ny,nx])
                if (max(abs(ny-y),abs(nx-x)) == 1 and index < nh.NUMMONS and
                    not nh.permonst(index).mresists & 0x80 and ignored.get((-2,ny,nx),-1) < now):
                    return None
            if self.style == 'ward' and b'weapon in hand' not in bird[1]:
                return command(nh.Command.WIELD, ((b'what do you want',),bird[0]))
        interval = {'clear':5, 'brisk':7, 'lee':3, 'ward':3, 'steady':2, 'bearing':4}[self.style]
        if instrument and len(nearby) and now-self.last_music >= interval:
            return play()
        if not any(b'amulet of yendor' in s and b'being worn' in s for _,s in gear):
            return None
        if self.portal == (y,x):
            return ord('>')
        key = self.move(obs, enemies)
        if not key:
            return None
        if not busy & (nh.BL_MASK_LEV | nh.BL_MASK_FLY):
            money = next(((l,s) for l,s in gear if b'gold piece' in s),None)
            if money:
                if b'quiver' in money[1] or b'at the ready' in money[1]:
                    return command(nh.Command.FIRE, ((b'direction',),ord(OPPOSITE[key])))
                if self.last_quiver != now:
                    self.last_quiver = now
                    return command(nh.Command.QUIVER, ((b'what do you want to ready',),money[0]))
        return ord(key)
