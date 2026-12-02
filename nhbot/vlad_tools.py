"""Use an observed paralysis potion or petrifying object against Vlad while he is in sight."""
import numpy as np
from nle import nethack as nh
from .endgame import inventory, kind, position, text
from .tower_route import DIRECTIONS, VLAD

POTIONS = '3 blessed potions of paralysis named #holdvlad'
PETRIFIER = 'an uncursed chickatrice corpse named #vladstone'
EGGS = '3 uncursed cockatrice eggs named #vladegg'


class VladTools:
    def __init__(self):
        self.prompts = []
        self.last_stun = -999
        self.drop = None

    def queue(self, action, *prompts):
        self.prompts = list(prompts)
        return int(action)

    def key(self, obs):
        level, pos = position(obs)
        if level[0] != 6:
            self.prompts = []
            self.drop = None
            return None
        msg = text(obs['message']).lower()
        if self.prompts:
            if obs['misc'][2]:
                return ord(' ')
            needle, key = self.prompts[0]
            if needle in msg:
                self.prompts.pop(0)
                return key
            self.prompts = []
        if any(obs['misc']):
            return None
        bag = inventory(obs)
        sword = next((k for k,s in bag if 'excalibur' in s or 'grayswandir' in s),None)
        corpse = next(((k,s) for k,s in bag if 'corpse' in s and
                       ('cockatrice' in s or 'chickatrice' in s or '#vladstone' in s)),None)
        wielded = corpse is not None and 'weapon in hand' in corpse[1]
        bad = int(obs['blstats'][nh.NLE_BL_CONDITION]) & (nh.BL_MASK_CONF | nh.BL_MASK_STUN | nh.BL_MASK_HALLU | nh.BL_MASK_BLIND)
        targets = [tuple(map(int,p)) for p in np.argwhere(obs['glyphs'] == VLAD)] if not bad else []
        target = min(targets,key=lambda p:max(abs(p[0]-pos[0]),abs(p[1]-pos[1]))) if targets else None
        gloves = any(('gloves' in s or 'gauntlets' in s) and 'being worn' in s for _,s in bag)
        if target:
            dy,dx = target[0]-pos[0],target[1]-pos[1]
            distance = max(abs(dy),abs(dx))
            if (dy,dx) in DIRECTIONS and corpse and gloves:
                if not wielded:
                    return self.queue(nh.Command.WIELD,('what do you want',corpse[0]))
                return ord(DIRECTIONS[dy,dx])
        if wielded and sword is not None:
            return self.queue(nh.Command.WIELD,('what do you want',sword))
        if target is None or any(kind(s)=='holder' for _,s in bag):
            return None
        if not (dy == 0 or dx == 0 or abs(dy)==abs(dx)) or distance > 6:
            return None
        step = int(np.sign(dy)), int(np.sign(dx))
        glyphs = obs['glyphs']
        if any(int(glyphs[pos[0]+i*step[0],pos[1]+i*step[1]]) < nh.GLYPH_OBJ_OFF for i in range(1,distance)):
            return None
        egg = next((k for k,s in bag if 'egg' in s and ('#vladegg' in s or 'cockatrice' in s or 'chickatrice' in s)),None)
        free = any('free action' in s and ('on left' in s or 'on right' in s) for _,s in bag)
        now=int(obs['blstats'][nh.NLE_BL_TIME])
        potion = next((k for k,s in bag if 'potion' in s and ('#holdvlad' in s or 'of paralysis' in s)),None)
        missile=egg
        if missile is None and potion is not None and (distance>1 or free) and now-self.last_stun>=9:
            missile=potion
            self.last_stun=now
        if missile is None:
            return None
        return self.queue(nh.Command.THROW,('what do you want',missile),('direction',ord(DIRECTIONS[step])))
