"""Remove a unicorn horn's curse outside Gehennom and protect it from subsequent curses."""
import numpy as np
from nle import nethack as nh
from .endgame import inventory,position,text


class VladBlessing:
    def __init__(self,style):
        self.style=style
        self.phase=None
        self.replies=[]
        self.horn=None
        self.target=None
        self.bad=set()
        self.welded=False
        self.prayed=False
        self.proven=False
        self.protected=False
        self.out=False
        self.shield=None
        self.retry=0
        self.tries=0

    def command(self,cmd,*prompt):
        self.replies=list(prompt);return int(cmd)

    def key(self,obs,field):
        level,pos=position(obs);b=obs['blstats'];now=int(b[20]);msg=text(obs["message"]).lower();pack=inventory(obs)
        rows=[bytes(r).decode("latin1").rstrip() for r in obs["tty_chars"]]
        if self.replies:
            if obs["misc"][2]:return 32
            word,value=self.replies.pop(0)
            if word in msg:return value
            self.replies.clear()
        if self.protected:
            if self.shield is not None and not any(obs["misc"]):
                sh=next((v for l,v in pack if l==self.shield),None)
                if sh and "being worn" not in sh:
                    l=self.shield;self.shield=None
                    return self.command(nh.Command.WEAR,("what do you want",l))
            return None
        if level[0]!=6:return None
        if self.phase=='test' and ("weld" in msg or "is cursed" in msg):
            self.welded=True;self.phase='prayer'
        if ('amber' in msg or 'less burdened' in msg) and self.phase=='test_again':
            self.welded=False
        if self.phase=='bag_open' and any("do what with" in r.lower() for r in rows):
            self.phase='bag_item';return ord('s')
        if self.phase=='bag_item' and "want to stash" in msg:
            self.phase='bag_end';return self.horn
        if self.phase=='bag_end' and all(l!=self.horn for l,s in pack):
            self.protected=True;self.phase=None;return None
        if any(obs['misc']):return None
        life=next((l for l,s in pack if "amulet of life saving" in s and "being worn" in s),None)
        if life is None:return None
        if self.tries>8 or now<self.retry:return None
        y,x=pos;near=obs['glyphs'][max(0,y-1):y+2,max(1,x-1):x+2]
        if self.phase is None and np.count_nonzero((near>=0)&(near<nh.NUMMONS))>1 and "brave" not in self.style:return None
        blade=next(((l,s) for l,s in pack if "excalibur" in s),None)
        if blade is None:return None
        if self.horn is None:
            horns=[l for l,s in pack if "unicorn horn" in s and l not in self.bad]
            if not horns:return None
            self.horn=horns[-1] if "last" in self.style else horns[0]
        horn=next((v for l,v in pack if l==self.horn),None)
        if horn is None:return None
        if self.phase is None:
            shield=next(((l,v) for l,v in pack if "shield" in v and "being worn" in v),None)
            if shield:
                self.shield=shield[0]
                return self.command(nh.Command.TAKEOFF,("what do you want",self.shield))
            self.phase='test' 
            return self.command(nh.Command.WIELD,('what do you want',self.horn))
        if self.phase=='test':
            if "weapon in hand" in horn:
                self.phase='switch'
                return self.command(nh.Command.WIELD,('what do you want',blade[0]))
            if 'weld' in msg:self.phase='prayer'
            else:self.phase=None;self.retry=now+5
        if self.phase=='switch':
            if 'weapon in hand' in blade[1]:
                self.proven=True;self.phase='stash'
            elif "weapon in hand" in horn:self.phase='prayer';self.welded=True
            else:self.phase=None;self.retry=now+3
        if self.phase=='prayer':
            if self.prayed:
                self.proven=False;self.protected=True;return None
            self.prayed=True;self.phase='test_again'
            return self.command(nh.Command.PRAY,('pray',ord('y')))
        if self.phase=='test_again':
            self.phase='switch';self.tries+=1
            return self.command(nh.Command.WIELD,('what do you want',blade[0]))
        if self.phase=='stash':
            bag=next((l for l,s in pack if "bag named #" in s and "cursed" not in s.split()),None)
            if bag:
                self.phase='bag_open';self.tries+=1
                return self.command(nh.Command.APPLY,('what do you want',bag))
            self.protected=True
        return None
