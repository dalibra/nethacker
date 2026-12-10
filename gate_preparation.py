"""Prepare for Astral combat when the moving water portal is first seen nearby."""
import numpy as np
from nle import nethack as nh

from air_navigation import DIRECTIONS


class GatePreparation:
    def __init__(self, preparation, repetitions):
        self.preparation = preparation
        self.left = repetitions
        self.found = False
        self.pending = []

    def issue(self, key, *responses):
        self.pending = list(responses)
        return int(key)

    def key(self, obs):
        b, g = obs['blstats'], obs['glyphs']
        if int(b[12]) != -4:
            return None
        msg = bytes(obs['message']).split(b'\0',1)[0].lower()
        if not int(b[25]) & nh.BL_MASK_HALLU and np.any(g == nh.GLYPH_CMAP_OFF+58):
            self.found = True
        if self.pending:
            if obs['misc'][2]:
                return 32
            hint, ans = self.pending.pop(0)
            if hint in msg:
                return ans
            self.pending.clear()
        if not self.found or not self.left or any(obs['misc']):
            return None
        gear = [(int(l), bytes(row).split(b'\0',1)[0].lower())
                for l,row in zip(obs['inv_letters'],obs['inv_strs']) if l]
        def find(term):
            return next(((l,s) for l,s in gear if term in s), None)
        self.left -= 1
        if self.preparation == 'search':
            return ord('s')
        if self.preparation == 'cure':
            horn = find(b'unicorn horn')
            if horn:
                return self.issue(nh.Command.APPLY, (b'what do you want', horn[0]))
        if self.preparation == 'book':
            book = find(b'book of the dead')
            if book:
                return self.issue(nh.Command.READ, (b'what do you want', book[0]))
        if self.preparation in ('ground','diplomacy','jewelry'):
            lev = find(b'ring of levitation')
            if lev and (b'on left hand' in lev[1] or b'on right hand' in lev[1]):
                return self.issue(nh.Command.REMOVE, (b'what do you want', lev[0]))
            other = find(b'conflict') if self.preparation == 'diplomacy' else find(b'copper ring')
            if self.preparation != 'ground' and other and b'on left hand' not in other[1] and b'on right hand' not in other[1]:
                return self.issue(nh.Command.PUTON, (b'what do you want', other[0]), (b'ring-finger',ord('l')))
        if self.preparation == 'provisions':
            horn = find(b'horn of plenty')
            if horn:
                return self.issue(nh.Command.APPLY, (b'what do you want', horn[0]))
        if self.preparation == 'light':
            candles = next(((l,s) for l,s in gear if b'candle' in s and b'candelabrum' not in s),None)
            holder = find(b'candelabrum')
            if candles:
                return self.issue(nh.Command.APPLY, (b'what do you want', candles[0]), (b'attach',ord('y')))
            if holder and b'lit' not in holder[1] and b'no candles' not in holder[1]:
                return self.issue(nh.Command.APPLY, (b'what do you want', holder[0]))
        if self.preparation == 'mirror':
            y,x = int(b[1]), int(b[0])
            mirror = find(b'looking glass') or find(b'mirror')
            if mirror:
                for dy,dx,k in DIRECTIONS:
                    yy,xx=y+dy,x+dx
                    if 0<=yy<g.shape[0] and 1<=xx<g.shape[1] and 0<=g[yy,xx]<nh.NUMMONS:
                        return self.issue(nh.Command.APPLY,(b'what do you want',mirror[0]),(b'direction',ord(k)))
        return None
