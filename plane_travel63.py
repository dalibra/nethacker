"""Equip levitation before moving through the air and lava; read flight, fire and tide from the public map."""
from nle import nethack as nh
from plane_equipment import PlaneDefense
from air_navigation import DIRECTIONS


class PlaneTravel:
    def __init__(self,style):
        self.parts=style.split(':');self.loc=None;self.defense=None;self.pending=[];self.last_swap=-100;self.tries=0;self.ignore=set();self.last_attack=None

    def issue(self,key,*replies):self.pending=list(replies);return int(key)

    def key(self,obs):
        b=obs['blstats'];depth=int(b[12]);now=int(b[20]);flags=int(b[25]);x,y=map(int,b[:2]);raw=bytes(obs['message']).split(b'\0',1)[0].lower();pack=[(int(l),bytes(s).split(b'\0',1)[0].lower())for l,s in zip(obs['inv_letters'],obs['inv_strs']) if l]
        if depth not in (-2,-3,-4,-5):return None
        if self.loc!=depth:
            self.loc=depth;self.defense=PlaneDefense(self.parts[1] if depth==-2 else self.parts[2] if depth==-3 else self.parts[3] if depth==-4 else self.parts[4]);self.tries=0;self.pending=[];self.last_attack=None
        if self.pending:
            if obs['misc'][2]:return 32
            hint,ans=self.pending.pop(0)
            if hint in raw:return ans
            self.pending.clear()
        if self.defense.pending:return self.defense.key(obs)
        if any(obs['misc']):return self.defense.key(obs)
        if 'float' in self.parts[0] and depth in (-2,-3) and not flags&(nh.BL_MASK_LEV|nh.BL_MASK_FLY) and self.tries<9:
            lev=next(((l,s)for l,s in pack if b'ring of levitation' in s),None)
            if lev:
                slots=[(l,s)for l,s in pack if b'on right hand' in s or b'on left hand' in s]
                if len(slots)>=2:
                    old=next((l for l,s in slots if (b'conflict' if 'peace' in self.parts[0] else b'slow digestion') in s and b'cursed' not in s.split()),None)
                    if not old and 'peace' in self.parts[0]:
                        old=next((l for l,s in slots if b'cursed' not in s.split() and b'levitation' not in s),None)
                    if old:
                        self.tries+=1;return self.issue(nh.Command.REMOVE,(b'what do you want',old))
                else:
                    self.tries+=1;return self.issue(nh.Command.PUTON,(b'what do you want',lev[0]),(b'ring-finger',ord('r' if any(b'on left hand' in s for _,s in slots) else 'l')))
        if 'fight' in self.parts[0] and depth==-2:
            g=obs['glyphs'];swallowed=((g>=nh.GLYPH_SWALLOW_OFF)&(g<nh.GLYPH_WARNING_OFF)).any()
            if swallowed:
                sword=next(((k,s)for k,s in pack if b'excalibur' in s),None)
                if sword and b'weapon in hand' not in sword[1]:return self.issue(nh.Command.WIELD,(b'what do you want',sword[0]))
                return ord('h')
        return self.defense.key(obs)
