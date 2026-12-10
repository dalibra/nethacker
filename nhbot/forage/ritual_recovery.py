"""Keep the hero able to see and choose directions after using a crystal ball."""
import re
import numpy as np
from nle import nethack as nh
from .endgame import inventory, position, text


class RitualRecovery:
    def __init__(self):
        self.answer = None
        self.last_horn = None
        self.bad_horns = set()
        self.next_boot = -1
        self.boot = None

    def key(self, obs):
        message = text(obs['message']).lower()
        level, pos = position(obs)
        stats = obs['blstats']
        turn = int(stats[20])
        if self.answer is not None:
            if obs['misc'][2]:
                return 32
            answer, self.answer = self.answer, None
            if 'what do you want' in message:
                return answer
        if level[0] != 1 or any(obs['misc']):
            return None
        status = int(stats[25])
        pack = inventory(obs)
        trouble = status & (nh.BL_MASK_HALLU | nh.BL_MASK_CONF | nh.BL_MASK_STUN | nh.BL_MASK_BLIND)
        if self.last_horn is not None:
            horn, old_trouble, used_at = self.last_horn
            if used_at + 1 >= turn and old_trouble & trouble != trouble:
                self.bad_horns.add(horn)
            self.last_horn = None
        if trouble:
            horns = [l for l,s in pack if 'unicorn horn' in s and not re.search(r'\bcursed\b',s) and l not in self.bad_horns]
            if horns:
                self.answer = horns[0]
                self.last_horn = (self.answer, trouble, turn)
                return int(nh.Command.APPLY)
        if self.boot is not None:
            self.answer, self.boot = self.boot, None
            return int(nh.Command.WEAR)
        if turn < self.next_boot or status & nh.BL_MASK_LEV or level[1] < 19:
            return None
        speed = next(((l,s) for l,s in pack if 'speed boots' in s),None)
        if not speed or 'being worn' in speed[1]:
            return None
        y,x=pos
        around=obs['glyphs'][max(0,y-4):y+5,max(0,x-4):x+5]
        monsters=(around>=0) & (around<nh.NUMMONS)
        water=np.isin(around,(nh.GLYPH_CMAP_OFF+32,nh.GLYPH_CMAP_OFF+41))
        if monsters.sum()>1 or water.any():
            return None
        worn=next(((l,s) for l,s in pack if ('boots' in s or 'shoes' in s) and 'being worn' in s),None)
        self.next_boot=turn+80
        if worn:
            if re.search(r'\bcursed\b',worn[1]):
                return None
            self.answer=worn[0]
            self.boot=speed[0]
            return int(nh.Command.TAKEOFF)
        self.answer=speed[0]
        return int(nh.Command.WEAR)
