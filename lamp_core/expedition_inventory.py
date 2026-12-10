"""Share identifications learned from ordinary play with the late-game inventory readers."""
from nle import nethack as nh
import numpy as np

PREFIX = {nh.WAND_CLASS: "wand", nh.RING_CLASS: "ring", nh.POTION_CLASS: "potion",
          nh.SCROLL_CLASS: "scroll", nh.SPBOOK_CLASS: "spellbook"}


def known_inventory(observation, driver, remembered=None):
    agent = getattr(driver, '_agent', None)
    manager = getattr(getattr(agent, 'inventory', None), 'item_manager', None)
    live={} if manager is None else manager.glyph_to_object
    if remembered is not None:
        remembered.update(live)
        live=remembered
    if not live:
        return observation
    rows = None
    for i, (letter, glyph, category) in enumerate(zip(observation['inv_letters'], observation['inv_glyphs'],
                                                       observation['inv_oclasses'])):
        if not letter:
            continue
        item = live.get(int(glyph))
        if item is None or not item.name:
            continue
        name = item.name.lower()
        typename = PREFIX.get(int(category))
        if typename and not name.startswith(typename):
            name = typename + ' of ' + name
        raw = bytes(observation['inv_strs'][i]).split(b'\0',1)[0]
        if name.encode('latin1') in raw.lower():
            continue
        if rows is None:
            rows = observation['inv_strs'].copy()
        suffix = (' [' + name + ']').encode('latin1')
        length = rows.shape[1]
        encoded = (raw + suffix)[:length-1]
        rows[i].fill(0)
        rows[i,:len(encoded)] = np.frombuffer(encoded,dtype=np.uint8)
    if rows is None:
        return observation
    return dict(observation, inv_strs=rows)


class ObservedWands:
    """A zap which does not reach the direction prompt and reports 'Nothing happens' has no charge."""

    def __init__(self):
        self.pending = None
        self.empty = set()

    @staticmethod
    def slots(obs):
        return {(int(l), int(g)) for l,g,c in zip(obs['inv_letters'],obs['inv_glyphs'],obs['inv_oclasses'])
                if l and int(c)==nh.WAND_CLASS}

    def seen(self,obs,driver):
        msg=bytes(obs['message']).split(b'\0',1)[0].decode('latin1').lower()
        slots=self.slots(obs)
        self.empty.intersection_update(slots)
        if 'wand' in msg and ('glows blue' in msg or 'vibrates briefly' in msg or 'glows briefly' in msg):
            self.empty.clear()
        if self.pending is not None:
            if 'nothing happens' in msg and self.pending in slots:
                self.empty.add(self.pending)
                agent=getattr(driver,'_agent',None)
                inv=getattr(agent,'inventory',None)
                if inv is not None:
                    for l,item in zip(inv.items.all_letters,inv.items.all_items):
                        if l==chr(self.pending[0]) and item.text:
                            inv.empty_wands.add(item.text)
            self.pending=None

    def chosen(self,obs,key):
        msg=bytes(obs['message']).split(b'\0',1)[0].decode('latin1').lower()
        if 'what do you want to zap' in msg:
            self.pending=next((pair for pair in self.slots(obs) if pair[0]==key),None)

    def annotate(self,obs):
        if not self.empty:
            return obs
        rows=None
        for i,(l,g,c) in enumerate(zip(obs['inv_letters'],obs['inv_glyphs'],obs['inv_oclasses'])):
            if (int(l),int(g)) not in self.empty:
                continue
            raw=bytes(obs['inv_strs'][i]).split(b'\0',1)[0]
            if b'(0:0)' in raw:
                continue
            if rows is None:
                rows=obs['inv_strs'].copy()
            buf=(raw+b' (0:0)')[:rows.shape[1]-1]
            rows[i].fill(0)
            rows[i,:len(buf)]=np.frombuffer(buf,dtype=np.uint8)
        return obs if rows is None else dict(obs,inv_strs=rows)
