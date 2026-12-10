"""Counter an advancing minotaur or mind flayer while a quest-complete expedition is still mobile."""
import numpy as np
from nle import nethack as nh
from .endgame import inventory, kind, position, text
from .tower_route import DIRECTIONS

THREATS = {i:nh.permonst(i).mname.lower() for i in range(nh.NUMMONS)
           if nh.permonst(i).mname.lower() in ('minotaur','master mind flayer','mind flayer','arch-lich','master lich')}


class ExpeditionDefense:
    def __init__(self):
        self.prompts=[]
        self.orb_until=-1
        self.beamed={}
        self.hard=set()
        self.dug=None
        self.fleeing=False

    def queue(self,action,*answers):
        self.prompts=list(answers)
        return int(action)

    def key(self,obs):
        level,pos=position(obs);bl=obs['blstats'];now=int(bl[nh.NLE_BL_TIME])
        msg=text(obs['message']).lower()
        if self.dug and 'too hard to dig' in msg:
            self.hard.add(self.dug)
        if self.prompts:
            if obs['misc'][2]:
                return 32
            pats,ch=self.prompts[0]
            if any(p in msg for p in pats):
                self.prompts.pop(0)
                return ch
            self.prompts=[]
        if self.fleeing and 'to what level' in msg:
            self.fleeing=False
            return ord('*')
        if level[0]!=1 or any(obs['misc']):
            return None
        cond=int(bl[nh.NLE_BL_CONDITION])
        if cond & (nh.BL_MASK_BLIND|nh.BL_MASK_HALLU|nh.BL_MASK_STUN|nh.BL_MASK_CONF|nh.BL_MASK_STONE):
            return None
        bag=inventory(obs)
        if not any(kind(s)=='holder' for _,s in bag):
            return None
        glyphs=obs['glyphs']
        enemies=[]
        for y,x in np.argwhere(np.isin(glyphs,tuple(THREATS))):
            y,x=int(y),int(x);d=max(abs(y-pos[0]),abs(x-pos[1]))
            if d<=6:
                enemies.append((d,y,x,THREATS[int(glyphs[y,x])]))
        if not enemies:
            return None
        worn=[s for _,s in bag if 'being worn' in s or 'on left hand' in s or 'on right hand' in s]
        protected=any('reflection' in s or 'polished silver shield' in s for s in worn)
        safe_magic=any('gray dragon scale' in s or 'cloak of magic resistance' in s for s in worn)
        for d,y,x,name in sorted(enemies):
            dy,dx=y-pos[0],x-pos[1]
            if not (dy==0 or dx==0 or abs(dy)==abs(dx)):
                continue
            dy,dx=int(np.sign(dy)),int(np.sign(dx))
            if any(int(glyphs[pos[0]+j*dy,pos[1]+j*dx])<nh.GLYPH_OBJ_OFF for j in range(1,d)):
                continue
            spells=['death','sleep','teleportation','cold','fire','lightning','striking']
            if 'lich' in name:
                spells=['teleportation','fire','lightning','striking']
            for spell in spells:
                if (spell in ('cold','fire','lightning') and not protected or
                        spell=='death' and not (protected or safe_magic)):
                    continue
                wand=next((l for l,s in bag if 'wand of '+spell in s and '(0:0)' not in s
                           and '(1:0)' not in s and 'unpaid' not in s),None)
                if wand is None or self.beamed.get((level,wand),-100)+1>now:
                    continue
                self.beamed[level,wand]=now
                return self.queue(nh.Command.ZAP,(('what do you want',),wand),(('direction',),ord(DIRECTIONS[dy,dx])))
        d,_,_,name=min(enemies)
        urgent=(name.endswith('mind flayer') and int(bl[nh.NLE_BL_INT])<=6 and d<=3
                or d<=2 and int(bl[10])<.7*int(bl[11]))
        if urgent and now>=self.orb_until:
            orb=next((l for l,s in bag if 'orb of fate' in s),None)
            if orb:
                self.orb_until=now+90
                self.fleeing=True
                return self.queue(nh.Command.INVOKE,(('what do you want',),orb))
        if urgent and level not in self.hard and d<=2:
            dig=next((l for l,s in bag if 'wand of digging' in s and '(0:0)' not in s and '(1:0)' not in s),None)
            if dig:
                self.dug=level
                return self.queue(nh.Command.ZAP,(('what do you want',),dig),(('direction',),ord('>')))
        if d<=2:
            blade=next((l for l,s in bag if 'excalibur' in s and 'weapon in hand' not in s),None)
            if blade:
                return self.queue(nh.Command.WIELD,(('what do you want',),blade))
        return None
