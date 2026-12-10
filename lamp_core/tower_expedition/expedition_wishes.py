"""Use a previously identified wishing wand and blessed scrolls after completing Vlad's tower."""
import numpy as np
from nle import nethack as nh
from .endgame import inventory, kind, position, text

WISH = '3 blessed scrolls of genocide named #expedition'
# The dwarf Valkyrie's own class is lowercase h. Capital H contains minotaurs.
CLASSES = ('H', 'L', 'c')


class ExpeditionWishes:
    def __init__(self):
        self.attempts=0
        self.wand_prompt=None
        self.typing=None
        self.just_zapped=-100
        self.scroll_prompt=None
        self.next_class=0
        self.choosing_class=False
        self.have_wished=False
        self.per_square={}
        self.spent_scroll_at=-1

    def key(self, obs):
        level,pos=position(obs)
        if level[0]!=1:
            return None
        b=obs['blstats'];now=int(b[nh.NLE_BL_TIME])
        msg=text(obs['message']).lower()
        wish_prompt = 'for what do you wish' in msg or 'what do you want to wish for' in msg
        if self.typing is not None:
            if wish_prompt:
                if self.typing<len(WISH):
                    ch=WISH[self.typing];self.typing+=1
                    return ord(ch)
                self.typing=None;self.have_wished=True
                return 13
            if obs['misc'][2]:
                return 32
            self.typing=None
        if wish_prompt and not self.have_wished:
            self.typing=1
            return ord(WISH[0])
        if self.wand_prompt is not None:
            if obs['misc'][2]:
                return 32
            letter=self.wand_prompt;self.wand_prompt=None
            if 'what do you want to zap' in msg:
                self.just_zapped=now
                return letter
        if self.scroll_prompt is not None:
            if obs['misc'][2]:
                return 32
            letter=self.scroll_prompt;self.scroll_prompt=None
            if 'what do you want to read' in msg:
                self.choosing_class=True
                return letter
        if self.choosing_class:
            if 'class of monsters' in msg and self.next_class<len(CLASSES):
                target=CLASSES[self.next_class]
                if msg.endswith(' '+target.lower()):
                    self.next_class+=1
                    self.choosing_class=False
                    return 13
                return ord(target)
            if 'monster do you want to genocide' in msg:
                self.choosing_class=False
                self.next_class=len(CLASSES)
                return 27
            if obs['misc'][2]:
                return 32
            if not any(obs['misc']):
                self.choosing_class=False
        if any(obs['misc']) or int(b[nh.NLE_BL_CONDITION]) or int(b[10])<.73*int(b[11]):
            return None
        bag=inventory(obs)
        if not any(kind(s)=='holder' and '7 candles' in s for _,s in bag):
            return None
        if any(kind(s) in ('book','amulet') for _,s in bag):
            return None
        scroll=next((l for l,s in bag if '#expedition' in s and 'scroll' in s),None)
        if scroll and self.next_class<len(CLASSES) and now>self.spent_scroll_at:
            self.spent_scroll_at=now;self.scroll_prompt=scroll
            return int(nh.Command.READ)
        if self.attempts>=650 or self.have_wished or int(b[nh.NLE_BL_HUNGER])>=2:
            return None
        wand=next((l for l,s in bag if 'wand of wishing' in s),None)
        if wand is None:
            return None
        y,x=pos
        nearby=obs['glyphs'][max(0,y-2):y+3,max(0,x-2):x+3]
        if np.count_nonzero((nearby>=0)&(nearby<nh.NUMMONS))>1:
            return None
        if self.per_square.get((level,pos),0)>=165:
            return None
        self.per_square[level,pos]=self.per_square.get((level,pos),0)+1
        self.attempts+=1;self.wand_prompt=wand
        return int(nh.Command.ZAP)
