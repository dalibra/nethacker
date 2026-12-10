"""Approach the most recently seen portal while its air bubble moves around the hero."""
import numpy as np
from nle import nethack as nh

from air_navigation import DIRECTIONS


class MovingStargate:
    def __init__(self, mode):
        self.mode = mode
        self.visible = None
        self.at = None
        self.offset = None
        self.tick = -100
        self.tries = 0

    def key(self, obs):
        b, g = obs['blstats'], obs['glyphs']
        if int(b[12]) != -4 or int(b[25]) & nh.BL_MASK_HALLU:
            return None
        y, x, now = int(b[1]), int(b[0]), int(b[20])
        msg = bytes(obs['message']).split(b'\0', 1)[0].lower()
        portals = np.argwhere(g == nh.GLYPH_CMAP_OFF + 58)
        if len(portals):
            py, px = map(int, portals[0])
            self.visible = (py, px)
            self.at = (y, x)
            self.offset = (py - y, px - x)
            self.tick = now
            self.tries = 0
        if not self.visible or now - self.tick > 10:
            return None
        if any(obs['misc']):
            return None
        if b'portal here' in msg:
            return ord('>')
        if ((g >= nh.GLYPH_SWALLOW_OFF) & (g < nh.GLYPH_WARNING_OFF)).any():
            return None
        if self.tries >= 9:
            return None
        ty, tx = self.visible
        if not len(portals):
            if self.mode == 'follow':
                ty, tx = y + self.offset[0], x + self.offset[1]
            elif self.mode == 'bubble':
                dy = np.sign(y - self.at[0])
                dx = np.sign(x - self.at[1])
                ty, tx = ty + dy, tx + dx
            elif self.mode == 'orbit' and self.tries % 2 == 0:
                ty, tx = y + self.offset[0], x + self.offset[1]
        self.tries += 1
        dy, dx = int(np.sign(ty - y)), int(np.sign(tx - x))
        if not (dy or dx):
            return ord('>')
        return next(ord(c) for iy, ix, c in DIRECTIONS if (iy, ix) == (dy, dx))
