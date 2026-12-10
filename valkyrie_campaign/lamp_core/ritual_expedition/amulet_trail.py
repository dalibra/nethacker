"""Carry the Amulet back along actual steps observed while entering the Sanctum."""
from collections import defaultdict
from heapq import heappop,heappush
import numpy as np
from nle import nethack as nh
from .endgame import inventory,kind,position,text
from .tower_route import DIRECTIONS,distance


class AmuletTrail:
    def __init__(self, fight):
        self.fight=fight;self.edges=defaultdict(set);self.entry=None;self.last=None;self.prompts=[]
        self.blocked={};self.try_move=None;self.pokes={};self.hands=None;self.slow=0

    def _command(self,verb,*steps):
        self.prompts=list(steps);return int(verb)

    def key(self,obs,tower):
        level,pos=position(obs);b=obs['blstats'];now=int(b[20]);g=obs['glyphs'];msg=text(obs['message']).lower()
        if level!=tower.sanctum:
            self.last=None
            return None
        if self.entry is None:self.entry=pos
        if self.last is not None and 0<distance(self.last,pos)<=1:
            self.edges[self.last].add(pos);self.edges[pos].add(self.last)
        self.last=pos
        bag=inventory(obs)
        if not any(kind(s)=='amulet' for _,s in bag):return None
        if self.prompts:
            if obs['misc'][2]:return 32
            words,key=self.prompts.pop(0)
            if any(w in msg for w in words):return key
            self.prompts=[]
        if 'really attack' in msg:
            if self.try_move:self.blocked[self.try_move]=now+10
            return ord('n')
        if any(obs['misc']):return 32 if obs['misc'][2] else None
        if pos==self.entry:return ord('<')
        if 'too hard' in msg or 'you bump' in msg or 'really attack' in msg:
            if self.try_move:self.blocked[self.try_move]=now+5
        if int(b[25])&(nh.BL_MASK_HALLU|nh.BL_MASK_STONE):return None
        gear=inventory(obs)
        stone=next(((l,s) for l,s in gear if 'cockatrice corpse' in s or 'chickatrice corpse' in s),None)
        if not any(('gloves' in s or 'gauntlets' in s) and 'being worn' in s for _,s in gear):stone=None
        sword=next(((l,s) for l,s in gear if 'excalibur' in s or 'grayswandir' in s),None)
        heap=[(0,pos)];costs={pos:0};first={pos:None}
        while heap:
            cost,p=heappop(heap)
            if costs[p]!=cost:continue
            if p==self.entry:break
            for q in sorted(self.edges[p]):
                if self.blocked.get(q,-1)>now:continue
                raw=int(g[q]);cost1=1
                if 0<=raw<nh.NUMMONS:cost1+=4 if stone and not nh.permonst(raw).mresists&0x80 else 11
                elif raw==nh.GLYPH_INVISIBLE:cost1+=4
                if cost+cost1<costs.get(q,99999):
                    costs[q]=cost+cost1;first[q]=q if p==pos else first[p];heappush(heap,(cost+cost1,q))
        dest=first.get(self.entry)
        if dest is None:return None
        if self.fight and stone:
            threats=[]
            for delta in DIRECTIONS:
                p=pos[0]+delta[0],pos[1]+delta[1]
                if 0<=p[0]<g.shape[0] and 0<p[1]<g.shape[1] and 0<=int(g[p])<nh.NUMMONS:
                    mon=nh.permonst(int(g[p]));name=mon.mname
                    if not mon.mresists&0x80 and (p==dest or mon.difficulty>=10 or name in ('cockatrice','chickatrice')):
                        threats.append((name in ('Wizard of Yendor','master mind flayer','mind flayer','guardian naga'),mon.difficulty,p))
            if threats:dest=max(threats)[2]
        delta=dest[0]-pos[0],dest[1]-pos[1];key=ord(DIRECTIONS[delta]);raw=int(g[dest]);self.try_move=dest
        if 0<=raw<nh.NUMMONS:
            mon=nh.permonst(raw);weapon=stone if stone and not mon.mresists&0x80 else sword
            if weapon and 'weapon in hand' not in weapon[1]:return self._command(nh.Command.WIELD,(('what do you want to wield',),weapon[0]))
            return key
        if raw==nh.GLYPH_INVISIBLE and self.pokes.get(dest,-1)<now:
            self.pokes[dest]=now
            if stone and 'weapon in hand' not in stone[1]:return self._command(nh.Command.WIELD,(('what do you want to wield',),stone[0]))
            return self._command(ord('F'),(('direction',),key))
        if raw in (nh.GLYPH_CMAP_OFF+15,nh.GLYPH_CMAP_OFF+16) or int(obs['chars'][dest])==ord('+'):
            return self._command(nh.Command.OPEN,(('direction',),key))
        if sword and 'weapon in hand' not in sword[1]:return self._command(nh.Command.WIELD,(('what do you want to wield',),sword[0]))
        return key
