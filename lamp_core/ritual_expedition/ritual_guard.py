"""Survive the Wizard's return and free the movement controller after unsuccessful commands."""
import re
import numpy as np
from nle import nethack as nh
from .endgame import inventory, position, text
from .expedition_inventory import ObservedWands
from .tower_route import DIRECTIONS, WIZ
from .wizard_duel import WizardDuel

FLAYERS = [i for i in range(nh.NUMMONS) if nh.permonst(i).mname.endswith('mind flayer')]


class RitualGuard:
    def __init__(self):
        self.duel = WizardDuel()
        self.wands = ObservedWands()
        self.point = None
        self.repeats = 0
        self.invisible_threat = -1
        self.prompts = []

    def key(self, raw, identified, driver):
        self.wands.seen(raw,driver)
        obs=self.wands.annotate(identified)
        msg=text(obs['message']).lower()
        level,pos=position(obs)
        bl=obs['blstats']
        now=int(bl[20])
        if any(w in msg for w in ('tentacles suck','your brain is eaten','wizard of yendor')):
            self.invisible_threat=now+3
        if (level,pos,now)!=self.point:
            self.repeats=0
            self.point=(level,pos,now)
        elif not any(obs['misc']):
            self.repeats+=1
        if self.prompts:
            if obs['misc'][2]:
                return 32
            word,answer=self.prompts.pop(0)
            if word in msg:
                self.wands.chosen(raw,answer)
                return answer
            self.prompts.clear()
        if self.duel.answers:
            key=self.duel.key(obs)
            if key is not None:
                self.wands.chosen(raw,key)
                return key
        if any(obs['misc']) or level[0]!=1:
            return None
        if self.repeats>=9:
            self.repeats=0
            return ord('s')
        if int(bl[25]) & (nh.BL_MASK_HALLU|nh.BL_MASK_CONF|nh.BL_MASK_STUN):
            return None
        g=obs['glyphs']
        dangers=np.isin(g,FLAYERS)
        if now<=self.invisible_threat:
            dangers |= g==nh.GLYPH_INVIS_OFF
        if dangers.any():
            g=g.copy()
            g[dangers]=WIZ
            obs=dict(obs,glyphs=g)
        key=self.duel.key(obs)
        if key is not None:
            self.wands.chosen(raw,key)
            return key
        y,x=pos
        near=g[max(0,y-1):y+2,max(0,x-1):x+2]
        if np.any((near<nh.NUMMONS) & (near>=0)) and np.count_nonzero((near<nh.NUMMONS)&(near>=0))>1:
            pack=inventory(obs)
            sword=next(((l,s) for l,s in pack if 'excalibur' in s),None)
            if sword and 'weapon in hand' not in sword[1]:
                self.prompts=[('what do you want',sword[0])]
                return int(nh.Command.WIELD)
        return None
