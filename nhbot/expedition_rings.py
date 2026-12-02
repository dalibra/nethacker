"""Keep the food-saving ring on for long journeys; retain control for deliberate Orb trips."""
from nle import nethack as nh
from .endgame import inventory, text


class ExpeditionRings:
    def __init__(self):
        self.answer=None
        self.retry=-1

    def key(self,obs):
        b=obs['blstats']
        if int(b[23]) not in (1,6):
            self.answer=None
            return None
        msg=text(obs['message']).lower()
        if self.answer is not None:
            if obs['misc'][2]:
                return 32
            if 'what do you want' in msg:
                letter=self.answer
                self.answer=None
                return letter
            self.answer=None
        if any(obs['misc']) or int(b[nh.NLE_BL_CONDITION]) or int(b[10])<.75*int(b[11]):
            return None
        now=int(b[nh.NLE_BL_TIME])
        if now<self.retry:
            return None
        bag=inventory(obs)
        slow=next(((l,s) for l,s in bag if 'ring' in s and ('#sustenance' in s or 'slow digestion' in s)),None)
        if slow is None or 'on left' in slow[1] or 'on right' in slow[1]:
            return None
        worn=[(l,s) for l,s in bag if 'on right hand' in s or 'on left hand' in s]
        remove=next(((l,s) for l,s in worn if '#questcompass' in s or 'teleport control' in s),None)
        if len(worn)>=2 and (remove is None or 'cursed' in remove[1].split()):
            return None
        self.retry=now+5
        if len(worn)>=2:
            self.answer=remove[0]
            return int(nh.Command.REMOVE)
        self.answer=slow[0]
        return int(nh.Command.PUTON)
