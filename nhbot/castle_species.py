"""Use the single-species prompt for monsters sharing the dwarf's own class."""
from nle import nethack as nh
from .endgame import inventory,text

class CastleSpecies:
    def __init__(self):
        self.names=('master mind flayer','mind flayer','green slime')
        self.index=0
        self.letters=None
        self.phase=None
        self.item=None
        self.last=-1

    def key(self,obs):
        msg=text(obs['message']).lower()
        if self.phase is not None:
            if obs['misc'][2]:
                return 32
            if self.phase=='read' and 'what do you want to read' in msg:
                self.phase='species'
                return self.item
            if self.phase=='species' and 'monster do you want to genocide' in msg:
                if self.letters is None:
                    self.letters=[ord(c) for c in self.names[self.index]]
                if self.letters:
                    return self.letters.pop(0)
                self.letters=None
                self.index+=1
                self.phase=None
                return 13
            if self.phase=='species' and 'class of monsters' in msg:
                # A blessed scroll uses a class prompt. Never enter the dwarf's class.
                if self.letters is None:
                    self.letters=[]
                    return ord(';')
                self.letters=None
                self.index=len(self.names)
                self.phase=None
                return 13
            self.phase=None
        b=obs['blstats'];now=int(b[nh.NLE_BL_TIME])
        if self.index>=len(self.names) or any(obs['misc']) or now<=self.last or int(b[25]):
            return None
        self.item=next((l for l,s in inventory(obs) if 'scroll' in s and '#specific' in s),None)
        if self.item is None:
            return None
        self.last=now;self.phase='read'
        return int(nh.Command.READ)
