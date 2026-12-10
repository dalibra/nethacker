"""Escape a demon's stomach at the retreat stairs and stabilize on entry to the Valley."""
import numpy as np
from nle import nethack as nh
from .endgame import inventory, position, text
from .tower_route import DIRECTIONS, distance


class CovetousFerry:
    def __init__(self, style):
        self.options = set(style.split('-'))
        self.previous = None
        self.refuge = None
        self.replies = []
        self.spent = set()
        self.last = None
        self.armed = False
        self.burst = False
        self.ranged = -99
        self.calls = 0
        self.in_lair = set()
        self.stale = {}
        self.refuge_try = set()
        self.fare = []

    def use(self, cmd, *answers):
        self.replies = list(answers)
        return int(cmd)

    def key(self, obs, field):
        floor, pos = position(obs)
        if floor[0] != 1 or floor[1] > 3:
            self.previous = None
            return None
        b, g = obs['blstats'], obs['glyphs']
        msg = text(obs['message']).lower()
        hp, cap, now, cond = int(b[10]), int(b[11]), int(b[20]), int(b[25])
        pack = inventory(obs)
        if not any('amulet of yendor' in s for _,s in pack):
            return None
        if 'asmodeus' in msg:
            self.in_lair.add(floor)
        if self.last and 'nothing happens' in msg:
            self.spent.add(self.last)
            self.last = None
        if self.replies:
            if obs['misc'][2]:
                return 32
            phrase, key = self.replies.pop(0)
            if phrase in msg:
                return key
            self.replies.clear()
        if self.fare:
            return self.fare.pop(0)
        if 'how much will you offer' in msg or 'how much do you offer' in msg:
            self.fare=[ord(c) for c in str(int(b[13]))]+[13]
            return self.fare.pop(0)
        swallowed = bool(np.any((g >= nh.GLYPH_SWALLOW_OFF) & (g < nh.GLYPH_WARNING_OFF)))
        if self.previous and self.previous[0]==floor and self.previous[2] and distance(self.previous[1],pos)>=6:
            self.refuge = floor,pos
        self.previous=floor,pos,swallowed
        near = min(pos[1],g.shape[1]-1-pos[1])<=6
        targeted = (floor,pos)==self.refuge or (floor[1] <= 2 and near and swallowed)
        if any(obs['misc']):
            return None
        if swallowed:
            if targeted:
                self.refuge=floor,pos
                for word in ('wand of opening','bell of opening','wand of digging','wand of teleportation'):
                    item=next((l for l,s in pack if word in s and l not in self.spent and ':0)' not in s and 'cursed' not in s.split()),None)
                    if item:
                        self.last=item
                        if word.startswith('bell'):
                            return self.use(nh.Command.APPLY,('what do you want',item))
                        return self.use(nh.Command.ZAP,('what do you want',item),('direction',ord('h')))
            return None
        if self.refuge==(floor,pos) and (floor,pos) not in self.refuge_try:
            self.refuge_try.add((floor,pos))
            return ord('<')
        if 'only' in self.options or (floor[1]!=1 and 'lair' not in self.options):
            return None
        if floor[1]>2 or (floor[1]==2 and floor not in self.in_lair and 'entrance' not in self.options):
            return None
        if 'delay' not in self.options:
            remedy=next((l for l,s in pack if 'unicorn horn' in s and ('uncursed' in s or 'blessed' in s)),None)
            if remedy and cond&(nh.BL_MASK_TERMILL|nh.BL_MASK_FOODPOIS):
                return self.use(nh.Command.APPLY,('what do you want',remedy))
        nearby=[]
        for (dy,dx), key in DIRECTIONS.items():
            q=pos[0]+dy,pos[1]+dx
            if not (0<=q[0]<g.shape[0] and 0<=q[1]<g.shape[1]):continue
            who=int(g[q]);
            if 0<=who<nh.NUMMONS or who==nh.GLYPH_INVIS_OFF:
                nearby.append((who,ord(key),q))
        frost=next((k for k,s in pack if 'wand of cold' in s and ':0)' not in s and k not in self.spent),None)
        if 'burst' in self.options and not self.burst and frost and (hp*2<cap or len(nearby)>=2 or 'entrance' in self.options):
            self.burst=True
            return self.use(nh.Command.APPLY,('what do you want',frost),('sure you want to break',ord('y')))
        if 'call' in self.options and self.calls<3 and (not nearby or hp*2<cap):
            bag=next((k for k,s in pack if 'bag of tricks' in s and ':0)' not in s and k not in self.spent),None)
            if bag:
                self.calls+=1;self.last=bag
                return self.use(nh.Command.APPLY,('what do you want',bag))
        if 'swing' in self.options and nearby:
            sword=next(((k,s) for k,s in pack if 'excalibur' in s),None)
            if sword and 'weapon in hand' not in sword[1]:
                return self.use(nh.Command.WIELD,('what do you want',sword[0]))
            preferred=sorted(nearby,key=lambda enemy:(enemy[0]!=nh.GLYPH_INVIS_OFF, self.stale.get(enemy[2],0)))
            species,dirn,spot=preferred[0]
            self.stale[spot]=self.stale.get(spot,0)+1
            if self.stale[spot]<=12 or hp*2<cap:
                return self.use(nh.Command.FIGHT,('direction',dirn))
        if 'ray' in self.options and frost and nearby and now>self.ranged+1:
            self.ranged=now;self.last=frost
            return self.use(nh.Command.ZAP,('what do you want',frost),('direction',nearby[0][1]))
        return None
