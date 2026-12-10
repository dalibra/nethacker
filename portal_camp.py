"""Recover health, choose a weapon and prepare for the next plane beside a genuinely identified portal."""
import numpy as np
from nle import nethack as nh
from plane_equipment import MOVES


class PortalCamp:
    def __init__(self,style):
        n,*self.options=style.split('-');self.delay=int(n);self.portal=None;self.since=None;self.replies=[];self.last=None;self.closed=False;self.tries=0;self.entering=None

    def issue(self,key,*replies):self.replies=list(replies);return int(key)

    def key(self,o):
        b=o['blstats'];depth=int(b[12]);now=int(b[20]);y,x=int(b[1]),int(b[0]);g=o['glyphs'];msg=bytes(o['message']).split(b'\0',1)[0].lower();flags=int(b[25]);
        if depth!=-1:return None
        if not flags&nh.BL_MASK_HALLU:
            found=np.argwhere(g==nh.GLYPH_CMAP_OFF+58)
            if len(found):self.portal=tuple(map(int,found[0]))
        if self.replies:
            if o['misc'][2]:return 32
            hint,ans=self.replies.pop(0)
            if hint in msg:return ans
            self.replies.clear()
        if self.closed or not self.portal or any(o['misc']):return None
        if max(abs(y-self.portal[0]),abs(x-self.portal[1]))!=1:return None
        if self.since is None:self.since=now
        pack=[(int(l),bytes(s).split(b'\0',1)[0].lower())for l,s in zip(o['inv_letters'],o['inv_strs']) if l]
        if not any(b'amulet of yendor' in s for _,s in pack):return None
        nearby=[]
        for dy,dx,k in MOVES:
            q=y+dy,x+dx
            if 0<=q[0]<g.shape[0] and 0<q[1]<g.shape[1] and (0<=int(g[q])<nh.NUMMONS or int(g[q])==nh.GLYPH_INVISIBLE):nearby.append(ord(k))
        if nearby and now-self.since<self.delay+12:return None
        if self.tries<7:
            if 'lev' in self.options and not flags&nh.BL_MASK_LEV:
                ring=next(((k,s)for k,s in pack if b'ring of levitation' in s),None);slots=[(k,s)for k,s in pack if b'on right hand' in s or b'on left hand' in s]
                other=next((k for k,s in slots if b'conflict' in s and b'cursed' not in s.split()),None)
                if ring and len(slots)>=2 and other:
                    self.tries+=1;return self.issue(nh.Command.REMOVE,(b'what do you want',other))
                if ring and len(slots)<2:
                    self.tries+=1;return self.issue(nh.Command.PUTON,(b'what do you want',ring[0]),(b'ring-finger',ord('r' if any(b'on left' in s for _,s in slots) else 'l')))
            itemname=b'cockatrice corpse' if 'bird' in self.options else b'excalibur'
            blade=next(((k,s)for k,s in pack if itemname in s),None)
            if blade and b'weapon in hand' not in blade[1]:
                self.tries+=1;return self.issue(nh.Command.WIELD,(b'what do you want',blade[0]))
            if 'ready' in self.options:
                money=next(((k,s) for k,s in pack if b'gold piece' in s),None)
                if money and b'quiver' not in money[1] and b'at the ready' not in money[1]:self.tries+=1;return self.issue(nh.Command.QUIVER,(b'what do you want to ready',money[0]))
        if now-self.since<self.delay or ('heal' in self.options and b[10]<b[11] and now-self.since<self.delay+15):return ord('.')
        self.closed=True
        if 'cross' in self.options:
            return next(ord(k) for dy,dx,k in MOVES if (y+dy,x+dx)==self.portal)
        return None
