"""Use a visibly worn control ring and the Orb to cross the crowded Valley."""

import nle.nethack as nh
from .endgame import inventory, kind, text


class ValleyOrb:
    def __init__(self):
        self.phase = None
        self.answer = []
        self.retry = 0

    def key(self, obs):
        bl = obs['blstats']
        if (int(bl[nh.NLE_BL_DNUM]), int(bl[nh.NLE_BL_DLEVEL])) != (1, 1):
            self.phase = None
            return None
        msg = text(obs['message']).lower()
        bag = inventory(obs)
        orb = next((key for key, value in bag if 'orb of fate' in value), None)
        if self.phase:
            if self.phase == 'select' and 'what do you want to invoke' in msg and orb:
                self.phase = 'destination'
                return orb
            if self.phase == 'destination' and 'to what level' in msg:
                self.answer = list(map(ord, str(int(bl[nh.NLE_BL_DEPTH]) + 1))) + [13]
                self.phase = 'typing'
            if self.phase == 'typing' and self.answer:
                key = self.answer.pop(0)
                if not self.answer:
                    self.phase = None
                return key
            if obs['misc'][2]:
                return ord(' ')
            self.phase = None
        if int(bl[nh.NLE_BL_TIME]) < self.retry or any(obs['misc']) or orb is None:
            return None
        equipped = any(('ring of teleport control' in s or '#questcompass' in s)
                       and ('on left' in s or 'on right' in s) for _, s in bag)
        if not equipped or not any(kind(s) == 'bell' for _, s in bag):
            return None
        if int(bl[nh.NLE_BL_CONDITION]) & (nh.BL_MASK_CONF | nh.BL_MASK_STUN | nh.BL_MASK_HALLU):
            return None
        self.phase = 'select'
        self.retry = int(bl[nh.NLE_BL_TIME]) + 320
        return int(nh.Command.INVOKE)
