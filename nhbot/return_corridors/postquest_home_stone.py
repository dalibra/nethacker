"""Recover and use newly observed petrifying corpses on the ascent, and cure petrification promptly."""
import numpy as np
from nle import nethack as nh

from .endgame import inventory, position, text
from .postquest_sanctum import BIRDS,CORPSES,MONSTERS,STONE_PROOF,WIZARD,StoneLoot,petrifier
from .tower_route import DIRECTIONS,distance


class HomeStone:
    def __init__(self, ready_range=0):
        self.loot=StoneLoot()
        self.targets={}
        self.confirmed={}
        self.checked={}
        self.needed=None
        self.pending_weapon=None
        self.swing=None
        self.friends={}
        self.last_foe=None
        self.ready_range=ready_range

    def key(self,obs,field):
        level,pos=position(obs)
        if level[0] not in (0,1) or field.tower.sanctum is None or level==field.tower.sanctum:return None
        b=obs['blstats'];now=int(b[20]);msg=text(obs['message']).lower();gear=inventory(obs);g=obs['glyphs']
        if self.needed is not None:
            if obs['misc'][2]:return 32
            if 'eat' in msg and '[yn' in msg:return ord('n')
            if 'what do you want' in msg:
                answer=self.needed;self.needed=None;return answer
            self.needed=None
        if self.pending_weapon is not None:
            if obs['misc'][2]:return 32
            if 'what do you want' in msg:
                answer=self.pending_weapon;self.pending_weapon=None;return answer
            self.pending_weapon=None
        if self.swing is not None:
            answer=self.swing;self.swing=None;return answer
        if self.last_foe and 'really attack' in msg:
            self.friends[level,self.last_foe]=now+60
            return ord('n')
        if not any(obs['misc']) and int(b[25])&nh.BL_MASK_STONE:
            cure=next((l for l,s in gear if 'lizard corpse' in s or 'potion of acid' in s),None)
            if cure:
                self.needed=cure
                return int(nh.Command.EAT if 'lizard corpse' in dict(gear)[cure] else nh.Command.QUAFF)
        if self.loot.phase:
            response=self.loot.key(obs)
            if response is not None:return response
        if not int(b[25])&(nh.BL_MASK_HALLU|nh.BL_MASK_BLIND):
            for p in np.argwhere(np.isin(g,tuple(BIRDS))):
                key=tuple(map(int,p));self.targets[level,key]=now
            for p in np.argwhere(np.isin(g,CORPSES)):
                key=tuple(map(int,p));self.confirmed[level,key]=now
            if petrifier(msg) and any(w in msg for w in ('see here','feel here','lying here')):
                self.confirmed[level,pos]=now
            if 'kill the cockatrice' in msg or 'kill the chickatrice' in msg:
                for (which,p),t in self.targets.items():
                    if which==level and now-t<3:self.confirmed[level,p]=now
        if any(obs['misc']) or int(b[25])&(nh.BL_MASK_STUN|nh.BL_MASK_CONF|nh.BL_MASK_HALLU):return None
        if not any(('gloves' in s or 'gauntlets' in s) and 'being worn' in s for _,s in gear):return None
        blade=next(((l,s) for l,s in gear if petrifier(s)),None)
        if blade:
            route=field.return_trip
            if self.ready_range and level in route.motion.mem:
                terrain=route.motion.mem[level]
                falls=np.argwhere(np.isin(terrain,np.array([52,53,54,55])+nh.GLYPH_CMAP_OFF))
                route.tmp_block.setdefault(level,{}).update((tuple(map(int,p)),now+3) for p in falls)
            foes=[]
            for (dy,dx),direction in DIRECTIONS.items():
                p=pos[0]+dy,pos[1]+dx
                if not (0<=p[0]<g.shape[0] and 0<p[1]<g.shape[1]) or self.friends.get((level,p),-1)>now:continue
                glyph=int(g[p])
                if glyph==nh.GLYPH_INVIS_OFF or glyph in MONSTERS and glyph not in STONE_PROOF:
                    foes.append((glyph not in (WIZARD,nh.GLYPH_INVIS_OFF),p,ord(direction)))
            ready=not self.ready_range or bool(foes)
            if self.ready_range and not ready:
                y,x=pos;r=self.ready_range
                for row,col in np.argwhere((g<nh.NUMMONS)|(g==nh.GLYPH_INVIS_OFF)|
                        ((g>=nh.GLYPH_WARNING_OFF+2)&(g<nh.GLYPH_WARNING_OFF+6))):
                    p=int(row),int(col)
                    if p!=pos and max(abs(row-y),abs(col-x))<=r and int(g[p]) not in STONE_PROOF and self.friends.get((level,p),-1)<=now:
                        ready=True
                        break
            if not ready and 'weapon in hand' in blade[1]:
                sword=next((letter for letter,s in gear if 'excalibur' in s),None)
                if sword:
                    self.pending_weapon=sword;return int(nh.Command.WIELD)
            if ready and 'weapon in hand' not in blade[1] and not any('weapon in hand' in s and 'cursed' in s.split() for _,s in gear):
                self.pending_weapon=blade[0];return int(nh.Command.WIELD)
            if foes and 'weapon in hand' in blade[1]:
                _,self.last_foe,direction=min(foes)
                if int(g[self.last_foe])==nh.GLYPH_INVIS_OFF:
                    self.swing=direction;return int(nh.Command.FIGHT)
                return direction
            return None
        choices=[p for (which,p),t in self.confirmed.items() if which==level and now-t<=30 and distance(pos,p)<=6 and self.checked.get((level,p),-1)<=now]
        if choices:
            p=min(choices,key=lambda q:distance(q,pos))
            if p==pos:
                self.loot.tile=(level,pos);self.loot.floor[level,pos]='stone';self.loot.phase='look'
                self.loot.remaining_keys=16;self.loot.inspected=[];self.checked[level,pos]=now+25
                return int(nh.Command.LOOK)
            route=field.return_trip;terrain=route.motion.mem.get(level)
            if terrain is not None:
                walk,diag,dis=route._field(obs,level,pos,terrain,gear)
                route.visits.setdefault(level,np.zeros_like(g,dtype=np.uint16))
                if 0<dis[p]<=8:return route._step(obs,level,pos,terrain,gear,p,walk,diag,dis)
        return None
