"""Prepare wearable equipment at the last staircase, and keep it through the initial summons."""
from nle import nethack as nh


class SurfaceProvisions:
    def __init__(self, style):
        self.options=set(style.split('-')); self.answers=[]; self.attempts={};self.first={};self.napped=False

    def command(self,key,*replies):
        self.answers=list(replies);return int(key)

    def key(self,obs,field):
        b=obs['blstats'];floor=tuple(map(int,b[23:25]));now=int(b[20]);msg=bytes(obs['message']).split(b'\0',1)[0].lower()
        pack=[(int(l),bytes(s).split(b'\0',1)[0].lower()) for l,s in zip(obs['inv_letters'],obs['inv_strs']) if l]
        if self.answers:
            if obs['misc'][2]:return 32
            hint,ans=self.answers.pop(0)
            if hint in msg:return ans
            self.answers.clear()
        if floor!=(0,1) or any(obs['misc']) or not any(b'amulet of yendor' in name for _,name in pack):return None
        self.first.setdefault(floor,now)
        point=int(b[1]),int(b[0]);stairs=field.trail.stairs[floor]
        if 'late' in self.options and not any(max(abs(yy-point[0]),abs(xx-point[1]))<=3 for yy,xx in stairs):return None
        # All these slots are visible to the agent. A final preparation sequence is allowed only once.
        if self.attempts.get('stop',0):return None
        if 'truce' not in self.options:
            ring=next(((k,s) for k,s in pack if b'ring of conflict' in s),None)
            if ring and b'on left' not in ring[1] and b'on right' not in ring[1] and self.attempts.get('ring',0)<4:
                self.attempts['ring']=self.attempts.get('ring',0)+1
                worn=[(k,s) for k,s in pack if b'on left' in s or b'on right' in s]
                if len(worn)>=2:
                    old=next((k for k,s in worn if b'levitation' in s and b'cursed' not in s.split()),None)
                    if old:return self.command(nh.Command.REMOVE,(b'what do you want',old))
                else:
                    which=ord('r' if any(b'on left' in s for _,s in worn) else 'l')
                    return self.command(nh.Command.PUTON,(b'what do you want',ring[0]),(b'ring-finger',which))
        amu=next(((k,s) for k,s in pack if b'amulet of yendor' in s),None)
        if amu and b'being worn' not in amu[1] and self.attempts.get('amulet',0)<2:
            self.attempts['amulet']=self.attempts.get('amulet',0)+1
            return self.command(nh.Command.PUTON,(b'what do you want',amu[0]))
        w=next(((k,s) for k,s in pack if (b'pick-axe' if 'pick' in self.options else b'excalibur') in s),None)
        if w and b'weapon in hand' not in w[1] and self.attempts.get('wield',0)<2:
            self.attempts['wield']=self.attempts.get('wield',0)+1
            return self.command(nh.Command.WIELD,(b'what do you want',w[0]))
        if 'rest' in self.options and not self.napped:
            self.napped=True
            return ord('.')
        self.attempts['stop']=1
        return None
