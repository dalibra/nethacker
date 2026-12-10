"""Prepare the fresh petrifier before climbing and keep native direction dialogs responsive."""
import numpy as np
from nle import nethack as nh

from .endgame import inventory, position, text
from .ritual_petrifier import body
from .tower_route import DIRECTIONS


class HarvestGuard:
    def __init__(self,ready,pendant):
        self.ready=ready;self.pendant=pendant;self.tried=False;self.item=None;self.phase=None;self.seen={};self.fresh=False

    def key(self,obs,field,petrifiers):
        level,pos=position(obs);b=obs['blstats'];msg=text(obs['message']).lower()
        if level[0]!=1:return None
        if petrifiers.replacements:self.fresh=True
        if not self.fresh:return None
        if 'where do you want to be teleported' in msg and obs['misc'][2]:return 32
        if 'unknown direction' in msg:
            petrifiers.phase=None;petrifiers.combat.letter=None;petrifiers.combat.force=None;return 27
        if self.phase:
            if obs['misc'][2]:return 32
            phase,self.phase=self.phase,None
            if phase=='wield' and 'what do you want to wield' in msg:return self.item
            if phase=='wear' and 'what do you want to put on' in msg:return self.item
            if phase=='remove' and 'what do you want to remove' in msg:return self.item
        if any(obs['misc']) or int(b[25])&(nh.BL_MASK_HALLU|nh.BL_MASK_CONF|nh.BL_MASK_STUN|nh.BL_MASK_STONE):return None
        if tuple(map(int,obs['tty_cursor']))!=(pos[0]+1,pos[1]):return None
        bag=inventory(obs);g=obs['glyphs']
        if self.pendant and not self.tried:
            other=next(((l,s) for l,s in bag if 'amulet' in s and not any(w in s for w in ('yendor','strangulation','restful sleep','cursed','being worn'))),None)
            if other:
                self.tried=True;self.item=other[0];self.phase='wear';return int(nh.Command.PUTON)
        if self.tried and ('constrict' in msg or 'strangul' in msg):
            danger=next((l for l,s in bag if 'amulet' in s and 'being worn' in s and 'yendor' not in s),None)
            if danger:self.item=danger;self.phase='remove';return int(nh.Command.REMOVE)
        stairs=self.seen.setdefault(level,set());stairs.update(map(tuple,np.argwhere(g==nh.GLYPH_CMAP_OFF+23)))
        if field.return_trip:
            terrain=field.return_trip.motion.mem.get(level)
            if terrain is not None:stairs.update(map(tuple,np.argwhere(terrain==nh.GLYPH_CMAP_OFF+23)))
        stone=next(((l,s) for l,s in bag if body(s)),None)
        if self.ready and stone and pos in stairs and any('gloves' in s and 'being worn' in s for _,s in bag):
            if 'weapon in hand' not in stone[1]:
                self.item=stone[0];self.phase='wield';return int(nh.Command.WIELD)
            return ord('<')
        return None
