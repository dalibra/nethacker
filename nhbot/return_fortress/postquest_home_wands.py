"""Test unidentified wands against an ordinary dust mark and use a demonstrated vanishing effect."""
import numpy as np
from nle import nethack as nh

from .endgame import inventory, position, text
from .tower_route import DIRECTIONS


class HomeWands:
    def __init__(self):
        self.tested=set()
        self.vanish=set()
        self.empty=set()
        self.phase=None
        self.selected=None
        self.mark=None
        self.aim=None
        self.fired=-100
        self.harm=-100

    def key(self,obs,field):
        level,pos=position(obs)
        if field.tower.sanctum is None or level[0]!=1 or level==field.tower.sanctum:
            return None
        b=obs['blstats'];now=int(b[20]);g=obs['glyphs'];msg=text(obs['message']).lower()
        if 'nothing happens' in msg and self.aim and now-self.fired<=1:
            self.empty.add(self.aim[0])
        if any(w in msg for w in (' hits!',' bites!',' stings!','something casts a spell at you','it touches you','slimier')):
            self.harm=now
        if self.phase=='wand' and self.selected is not None and 'engraving' in msg and 'vanishes' in msg:
            self.vanish.add(self.selected)
        if self.phase:
            if obs['misc'][2]:return 32
            if self.phase=='wand selection' and 'what do you want to write with' in msg:
                self.phase='wand';return self.selected[0]
            if self.phase=='finger selection' and 'what do you want to write with' in msg:
                self.phase='finger';return ord('-')
            if self.phase in ('finger','wand') and 'add to' in msg:return ord('n')
            if self.phase=='finger' and 'what do you want to write' in msg:
                self.phase='finish mark';return ord('x')
            if self.phase=='finish mark' and 'what do you want to write' in msg:
                self.phase='next';self.mark=level,pos;return 13
            if self.phase=='wand' and 'what do you want to write' in msg:
                self.phase=None;self.mark=None;return 27
            if self.phase=='fire' and 'what do you want' in msg:
                self.phase='aim';return self.aim[0][0]
            if self.phase=='aim' and 'direction' in msg:
                self.phase=None;return self.aim[1]
            if self.phase!='next' and not any(obs['misc']):
                self.phase=None
            elif self.phase=='next':self.phase=None
        if any(obs['misc']) or int(b[25])&(nh.BL_MASK_CONF|nh.BL_MASK_BLIND|nh.BL_MASK_HALLU|nh.BL_MASK_STUN):
            return None
        wand_glyph={int(l):int(v) for l,v in zip(obs['inv_letters'],obs['inv_glyphs']) if l}
        unknown=[(l,wand_glyph[l]) for l,s in inventory(obs) if 'wand' in s and 'wand of ' not in s and ':0)' not in s and l in wand_glyph]
        visible=[]
        for (dy,dx),label in DIRECTIONS.items():
            for span in range(1,5):
                p=pos[0]+dy*span,pos[1]+dx*span
                if not(0<=p[0]<g.shape[0] and 0<p[1]<g.shape[1]):break
                v=int(g[p]);name=nh.permonst(v).mname.lower() if 0<=v<nh.NUMMONS else None
                if v==nh.GLYPH_INVIS_OFF:name='invisible monster'
                if name:
                    visible.append((name,span,ord(label)));break
                if v<nh.GLYPH_OBJ_OFF or 0<=v-nh.GLYPH_CMAP_OFF<=11 or v-nh.GLYPH_CMAP_OFF in (15,16):break
        wanted={'green slime':0,'energy vortex':1,'disenchanter':2,'mind flayer':2,'master mind flayer':2,
                'invisible monster':3,'marilith':4,'wizard of yendor':5,'master lich':6,'arch-lich':7}
        foes=[(wanted[n],span,label) for n,span,label in visible if n in wanted]
        if foes and now>self.fired+2:
            wand=next((s for s in unknown if s in self.vanish and s not in self.empty),None)
            if wand:
                self.aim=wand,min(foes)[2];self.fired=now;self.phase='fire'
                return int(nh.Command.ZAP)
        candidates=[s for s in unknown if s not in self.tested]
        if (candidates and not visible and now>self.harm+3 and not any(field.amulet_escape.prompts)
                and np.count_nonzero((g>=nh.GLYPH_WARNING_OFF+2)&(g<nh.GLYPH_WARNING_OFF+6))<3):
            self.selected=candidates[0]
            if self.mark==(level,pos):
                self.tested.add(self.selected);self.phase='wand selection'
            else:self.phase='finger selection'
            return int(nh.Command.ENGRAVE)
        return None
