"""Use the Book after an undead adversary approaches; choose a high temple to visit."""
from nle import nethack as nh
import numpy as np


UNDEAD = {
    i for i in range(nh.NUMMONS)
    if any(w in nh.permonst(i).mname.lower() for w in ('lich', 'wraith', 'shade', 'vampire', 'ghost'))
}


class CourtLiturgy:
    def __init__(self, mode):
        self.mode = mode
        self.waiting = None
        self.recent = -100
        self.attacked = False
        self.autonomous = False

    def key(self, obs):
        b, g = obs['blstats'], obs['glyphs']
        if int(b[12]) != -5 or self.autonomous:
            return None
        now = int(b[20])
        msg = bytes(obs['message']).split(b'\0', 1)[0].lower()
        if any(s in msg for s in (b'ancestors are annoyed', b'headstones in', b'appears in the book', b'raised the dead')):
            self.autonomous = True
            return None
        if any(s in msg for s in (b'lich touches you', b'lich casts', b'lich suddenly appears', b'lich points')):
            self.attacked = True
        if self.waiting:
            if obs['misc'][2]:
                return 32
            item = self.waiting
            self.waiting = None
            if b'what do you want to read' in msg:
                return item
        if any(obs['misc']) or int(b[25]) & (nh.BL_MASK_HALLU | nh.BL_MASK_BLIND):
            return None
        y, x = int(b[1]), int(b[0])
        local = g[max(0,y-3):y+4, max(0,x-3):x+4]
        seen = np.isin(local, tuple(UNDEAD)).any()
        interval = {'prompt': 16, 'careful': 7, 'active': 3, 'once': 9999}[self.mode]
        if (self.attacked or (seen and self.recent < 0)) and (self.recent < 0 or now-self.recent >= interval):
            book = next((int(l) for l,s in zip(obs['inv_letters'],obs['inv_strs'])
                         if l and b'book of the dead' in bytes(s).lower()), None)
            if book:
                self.recent = now
                self.attacked = False
                self.waiting = book
                return int(nh.Command.READ)
        return None
