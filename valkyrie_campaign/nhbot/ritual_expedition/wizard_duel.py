"""Keep the Wizard within reach of a charged ray while he can still summon help."""
import re
import numpy as np
from nle import nethack as nh

from .endgame import inventory, position, text
from .tower_route import WIZ, DIRECTIONS


class WizardDuel:
    def __init__(self):
        self.answers = []

    def key(self, obs):
        msg = text(obs['message']).lower()
        if self.answers:
            if obs['misc'][2]:
                return 32
            word, answer = self.answers.pop(0)
            if word in msg:
                return answer
            self.answers.clear()
        b = obs['blstats']
        if any(obs['misc']) or int(b[25]) & (nh.BL_MASK_HALLU | nh.BL_MASK_CONF | nh.BL_MASK_STUN):
            return None
        level, pos = position(obs)
        if level[0] != 1:
            return None
        glyphs = obs['glyphs']
        targets = np.argwhere(glyphs == WIZ)
        if not len(targets):
            return None
        bag = inventory(obs)
        reflects = any(('of reflection' in s or 'silver dragon scale' in s or 'polished silver shield' in s)
                       and 'being worn' in s for _, s in bag)
        if not reflects:
            shield = next((l for l, s in bag if 'shield of reflection' in s or 'polished silver shield' in s), None)
            if shield is not None:
                self.answers = [('what do you want', shield)]
                return int(nh.Command.WEAR)
        aligned = []
        for y, x in targets:
            dy, dx = int(y)-pos[0], int(x)-pos[1]
            steps = max(abs(dy), abs(dx))
            if not 1 <= steps <= 7 or dy and dx and abs(dy) != abs(dx):
                continue
            dy, dx = int(np.sign(dy)), int(np.sign(dx))
            intermediate = [int(glyphs[pos[0]+dy*i, pos[1]+dx*i]) for i in range(1,steps)]
            if any(nh.GLYPH_CMAP_OFF <= g <= nh.GLYPH_CMAP_OFF + 11 for g in intermediate):
                continue
            aligned.append((steps, ord(DIRECTIONS[dy, dx])))
        if not aligned:
            return None
        distance, direction = min(aligned)
        for name in ('death', 'cold', 'lightning', 'magic missile'):
            if not reflects and name != 'death':
                continue
            if name == 'death' and not reflects and not any('gray dragon scale' in s and 'being worn' in s for _,s in bag):
                continue
            wand = next((l for l,s in bag if 'wand of '+name in s and not re.search(r'\(\d+:0\)',s)), None)
            if wand is not None:
                self.answers = [('what do you want', wand), ('direction', direction)]
                return int(nh.Command.ZAP)
        if distance == 1:
            sword = next(((l,s) for l,s in bag if 'excalibur' in s or 'grayswandir' in s),None)
            if sword and 'weapon in hand' not in sword[1]:
                self.answers = [('what do you want', sword[0])]
                return int(nh.Command.WIELD)
            return direction
        return None
