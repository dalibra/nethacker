"""Keep the gloved petrifier ready when the high priest approaches the temple door."""
import numpy as np
from nle import nethack as nh
from .artifact_loot import ArtifactLoot
from .endgame import inventory,kind,position,text
from .tower_route import DIRECTIONS,distance


ROYAL=next(i for i in range(nh.NUMMONS) if nh.permonst(i).mname=='high priest')


class RoyalEncounter:
    def __init__(self, hold):
        self.hold=hold;self.started=None;self.spotted=None;self.wield=None;self.pile=None;self.loot=ArtifactLoot();self.confirm=None

    def key(self,obs,tower,survey):
        level,pos=position(obs);layout=tower.layouts.get(level);b=obs['blstats'];msg=text(obs['message']).lower();now=int(b[20]);g=obs['glyphs']
        if level!=tower.sanctum or not layout:return None
        top,left=layout[1];altar=top+8,left+18;gear=inventory(obs)
        visible=[tuple(map(int,p)) for p in np.argwhere(g==ROYAL)]
        gate=survey.door
        if self.started is None:
            near=(gate is not None and distance(pos,gate)<=1) or (top+6<=pos[0]<=top+11 and left+14<=pos[1]<=left+22)
            if not near or not visible:return None
            self.started=now
        if 'infidel' in msg or 'entered moloch' in msg:tower.priest_angry=True
        if visible:self.spotted=min(visible,key=lambda p:distance(pos,p))
        if self.spotted and ('high priest' in msg and any(w in msg for w in ('turns to stone','you kill','priest dies','priestess dies'))):
            self.pile=self.spotted;tower.drop_goals[level]=self.pile;tower.book_loot.witnessed_amulets.add((level,self.pile));tower.book_loot.floor[level,self.pile]='amulet'
        if self.wield is not None:
            if obs['misc'][2]:return 32
            letter,self.wield=self.wield,None
            if 'what do you want to wield' in msg:return letter
        if 'really attack' in msg:
            return ord('y' if 'high priest' in msg and self.confirm==self.spotted else 'n')
        if self.loot.phase:
            key=self.loot.key(obs)
            if key is not None:return key
        if any(obs['misc']):return 32 if obs['misc'][2] else None
        if any(kind(s)=='amulet' for l,s in gear):return None
        if self.pile:
            if pos==self.pile:
                self.loot.witnessed_amulets.add((level,pos));self.loot.floor[level,pos]='amulet';return self.loot.key(obs)
            return tower._move(obs,tower._update(obs,level,pos),level,pos,self.pile,gear)
        if int(b[25])&(nh.BL_MASK_HALLU|nh.BL_MASK_STONE):return None
        body=next(((l,s) for l,s in gear if 'cockatrice corpse' in s or 'chickatrice corpse' in s),None)
        if not body or not any(('gloves' in s or 'gauntlets' in s) and 'being worn' in s for l,s in gear):return None
        if 'weapon in hand' not in body[1]:self.wield=body[0];return int(nh.Command.WIELD)
        if visible and distance(pos,self.spotted)==1:
            dy,dx=self.spotted[0]-pos[0],self.spotted[1]-pos[1];self.confirm=self.spotted
            return ord(DIRECTIONS[dy,dx])
        enemies=[]
        for (dy,dx),key in DIRECTIONS.items():
            q=pos[0]+dy,pos[1]+dx;r=int(g[q]);
            if 0<=r<nh.NUMMONS and not nh.permonst(r).mresists&0x80 and nh.permonst(r).mname not in ('shopkeeper','watchman','watch captain'):
                enemies.append((nh.permonst(r).difficulty,key,q))
        if enemies:
            _,k,self.confirm=max(enemies);return ord(k)
        if gate and pos!=gate and not tower.priest_angry and distance(pos,gate)<=1:
            y,x=gate
            if g[y,x] in (nh.GLYPH_CMAP_OFF+15,nh.GLYPH_CMAP_OFF+16):return None
            return ord(DIRECTIONS[int(np.sign(y-pos[0])),int(np.sign(x-pos[1]))])
        if visible and distance(pos,self.spotted)<=3 and now-self.started<self.hold:return ord('.')
        goal=self.spotted or altar
        return tower._move(obs,tower._update(obs,level,pos),level,pos,goal,gear) or ord('.')
