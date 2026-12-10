"""Keep the opening charge until an engulfer retreats to the Castle branch of the Valley."""
import numpy as np
from nle import nethack as nh
from .. import valley
from .endgame import inventory, position, text
from .tower_route import DIRECTIONS, distance


class ValleyFerry:
    def __init__(self, style):
        self.options=set(style.split('-')); self.answers=[]; self.prev=None; self.landed=None; self.tried=set()
        self.first=None; self.swings=0;self.used=None;self.empty=set();self.prayed=False;self.seen=None;self.remove=False

    def do(self,key,*answers):
        self.answers=list(answers)
        return int(key)

    def key(self,obs,field):
        floor,pos=position(obs);b=obs['blstats'];msg=text(obs['message']).lower();now=int(b[20]);g=obs['glyphs']
        if self.used and 'nothing happens' in msg:self.empty.add(self.used);self.used=None
        if self.answers:
            if obs['misc'][2]:return 32
            word,reply=self.answers.pop(0)
            if word in msg:return reply
            self.answers.clear()
        gear=inventory(obs)
        if not any('amulet of yendor' in s for _,s in gear):return None
        hp,cap,cond=int(b[10]),int(b[11]),int(b[25]);ill=bool(cond&(nh.BL_MASK_TERMILL|nh.BL_MASK_FOODPOIS))
        if floor!=(1,1):
            if floor[0]==0 and self.first is not None and not self.prayed and (hp*2 < cap or ill or int(b[21])>=3) and not any(obs['misc']):
                self.prayed=True
                return self.do(nh.Command.PRAY,('sure you want to pray',ord('y')))
            return None
        if self.first is None:self.first=now
        if 'juiblex' in msg:self.seen=now
        swallowed=bool(np.any((g>=nh.GLYPH_SWALLOW_OFF)&(g<nh.GLYPH_WARNING_OFF)))
        if self.prev and self.prev[1] and distance(self.prev[0],pos)>=6:self.landed=pos
        self.prev=pos,swallowed
        close=distance(pos,valley.UP_STAIRS) <= (8 if 'wide' in self.options else 2)
        stairs=field.trail.stairs[floor]
        if any(obs['misc']):return None
        if not swallowed and (close or pos in stairs or pos==self.landed) and pos not in self.tried:
            self.tried.add(pos);return ord('<')
        good=next((l for l,s in gear if 'unicorn horn' in s and ('uncursed' in s or 'blessed' in s)),None)
        if swallowed:
            if close or pos in stairs or (self.landed==pos and distance(pos,valley.DOWN_STAIRS)>=16):
                for word in ('wand of opening','bell of opening','wand of digging','wand of teleportation'):
                    item=next((l for l,s in gear if word in s and l not in self.empty and ':0)' not in s and 'cursed' not in s.split()),None)
                    if item is None:continue
                    self.used=item
                    if word.startswith('bell'):return self.do(nh.Command.APPLY,('what do you want',item))
                    return self.do(nh.Command.ZAP,('what do you want',item),('direction',ord('h')))
            self.swings+=1
            frequency=2 if 'cure' in self.options else (5 if 'strike' in self.options else 3)
            if ill and good and self.swings%frequency==0:
                return self.do(nh.Command.APPLY,('what do you want',good))
            return ord('h')
        self.swings=0
        if ill and good:return self.do(nh.Command.APPLY,('what do you want',good))
        if self.landed and distance(pos,self.landed)<=3 and distance(pos,valley.UP_STAIRS)<=4:
            dy,dx=valley.UP_STAIRS[0]-pos[0],valley.UP_STAIRS[1]-pos[1]
            if dy or dx:return ord(DIRECTIONS[(int(np.sign(dy)),int(np.sign(dx)))])
        if 'bare' in self.options and not self.remove:
            self.remove=True
            worn=next((l for l,s in gear if 'ring of conflict' in s and ('on left' in s or 'on right' in s)),None)
            if worn:return self.do(nh.Command.REMOVE,('what do you want',worn))
        if 'blade' in self.options:
            wep=next(((l,s) for l,s in gear if 'excalibur' in s),None)
            if wep and 'weapon in hand' not in wep[1]:return self.do(nh.Command.WIELD,('what do you want',wep[0]))
        if 'camp' in self.options and self.first+100>now and distance(pos,valley.DOWN_STAIRS)<=3:
            return ord('.' if 'search' not in self.options else 's')
        return None
