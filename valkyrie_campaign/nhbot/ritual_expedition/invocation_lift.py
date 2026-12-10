"""Use a controlled level teleport to the deepest accessible floor once the real ritual kit is complete."""
from nle import nethack as nh
from .endgame import inventory, kind, position, text


class InvocationLift:
    def __init__(self):
        self.orb = None
        self.answer = None
        self.origin = None
        self.arrival = None
        self.submitted = False
        self.retry = -1

    def key(self, obs):
        level, pos = position(obs)
        stats = obs['blstats']
        message = text(obs['message']).lower()
        turn = int(stats[nh.NLE_BL_TIME])
        if self.submitted:
            if level != self.origin:
                if level[0] == 1:
                    self.arrival = level
                self.submitted = False
            elif 'shudder for a moment' in message:
                self.arrival = level
                self.submitted = False
        if self.orb is not None:
            if obs['misc'][2]:
                return 32
            letter, self.orb = self.orb, None
            if 'what do you want to invoke' in message:
                return letter
        if self.answer is not None:
            if 'to what level' in message:
                if self.answer:
                    return self.answer.pop(0)
                self.answer = None
                self.submitted = True
                return 13
            if obs['misc'][2]:
                return 32
            if not any(obs['misc']):
                self.answer = None
        if self.arrival or level[0] != 1 or any(obs['misc']) or turn < self.retry:
            return None
        if int(stats[nh.NLE_BL_CONDITION]) & (nh.BL_MASK_CONF | nh.BL_MASK_STUN | nh.BL_MASK_HALLU):
            return None
        gear = inventory(obs)
        goals = {kind(raw) for _, raw in gear}
        if 'amulet' in goals or not {'book','holder','bell'} <= goals:
            return None
        control = any(('ring of teleport control' in s or '#questcompass' in s)
                      and ('on left' in s or 'on right' in s) for _,s in gear)
        orb = next((l for l,s in gear if 'orb of fate' in s),None)
        if not orb or not control:
            return None
        self.retry = turn + 110
        self.origin = level
        self.orb = orb
        self.answer = [ord('9'), ord('9')]
        return int(nh.Command.INVOKE)
