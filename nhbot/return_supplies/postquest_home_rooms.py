"""Search the ordinary dungeon for its upstairs using the chart and the Amulet's clairvoyance."""
from collections import defaultdict
import re

import numpy as np
from nle import nethack as nh
from scipy.ndimage import uniform_filter

from .endgame import inventory,position,text
from .known_terrain import KnownTerrain
from .tower_route import DIRECTIONS,distance


O=nh.GLYPH_CMAP_OFF
PRI={i for i in range(nh.NUMMONS) if 'priest' in nh.permonst(i).mname.lower()}


class HomeRooms:
    def __init__(self,style):
        self.style=style;self.view=KnownTerrain();self.pending=[]
        self.arrived={};self.choose={};self.at={};self.tally=defaultdict(int)
        self.drop=False;self.retry={};self.used=set();self.stuck=defaultdict(int)
        self.previous=None;self.last=None;self.sealed=set();self.locked=set();self.open=set();self.door=None
        self.next_prayer=-1;self.music=-100;self.outfit=None;self.priest=False
        self.eat=None;self.tin=None;self.last_tin=-100
        self.probed=defaultdict(int)

    def queue(self,key,*answers):
        self.pending=list(answers)
        return int(key)

    def mapping_frontier(self,obs,field,level,pos,terrain,bag,walk,diag,dis):
        route=field.return_trip
        code=terrain-O
        surface=(code>=12)&(code<=31)
        unknown=(terrain==0)|(code==0)
        rows,cols=unknown.shape
        # An unmapped square past an open door or at the end of a corridor
        # is often reachable without digging. Walk to the visible edge first.
        unknown[:1]=False
        unknown[-1:]=False
        unknown[:,:2]=False
        unknown[:,-1:]=False
        candidates=[]
        for (dy,dx),key in DIRECTIONS.items():
            if dy and dx:continue
            adjacent=np.roll(unknown,(-dy,-dx),axis=(0,1))
            for y,x in np.argwhere((dis>=0)&surface&adjacent):
                point=int(y),int(x)
                outside=point[0]+dy,point[1]+dx
                if not (1<=outside[0]<rows-1 and 1<outside[1]<cols-1):continue
                if self.probed[level,point,outside]>=2:continue
                passage=int(code[point]) in (12,13,14,19,21,22)
                if self.style=='corridors' and not passage:continue
                baseline=12 if passage else 0
                if int(code[point]) in (12,13,14,19):baseline+=5
                radius=4
                crop=unknown[max(1,point[0]-radius):point[0]+radius+1,max(1,point[1]-radius):point[1]+radius+1]
                unknown_area=float(crop.mean()) if crop.size else 0.0
                value=baseline+unknown_area*8-int(dis[point])*.35-min(15,self.tally[level,point])*1.3
                candidates.append((value,point,outside,key))
        if not candidates:return None
        _,point,outside,key=max(candidates)
        if point!=pos:return route._step(obs,level,pos,terrain,bag,point,walk,diag,dis)
        self.probed[level,point,outside]+=1
        if self.style=='doors' and self.probed[level,point,outside]==1:
            return int(nh.Command.SEARCH)
        return ord(key)

    def modal(self,obs,field):
        level,pos=position(obs)
        if level[0]!=0 or not hasattr(field,'observed_trail'):return None
        terrain=field.observed_trail.terrain.get(level)
        if terrain is None:return None
        if self.view.stage:return self.view.key(obs,terrain)
        route=field.return_trip
        if route.terrain_view.stage:
            memory=route.motion.mem.setdefault(level,terrain.copy())
            return route.terrain_view.key(obs,memory)
        msg=text(obs['message']).lower()
        if 'showing known terrain' in msg:
            g=obs['glyphs'];mask=(g>O)&(g<O+42);terrain[mask]=g[mask]
            return 27
        if msg.startswith('#') and not self.pending:return 27
        return None

    def key(self,obs,field):
        level,pos=position(obs);b=obs['blstats'];g=obs['glyphs'];msg=text(obs['message']).lower();now=int(b[20])
        if level[0]!=0 or int(b[12])<=0 or not hasattr(field,'observed_trail'):return None
        trail=field.observed_trail
        if level not in trail.terrain:return None
        memo=trail.terrain[level]
        if self.view.stage:
            key=self.view.key(obs,memo)
            if key is not None:return key
        if ('shall i remove' in msg or 'shall i take' in msg) and '[yn' in msg:return ord('n')
        if self.door:
            if 'door is locked' in msg:self.locked.add(self.door)
            if 'lock it?' in msg and 'unlock it?' not in msg:
                self.locked.discard(self.door);self.pending.clear();return ord('n')
            if 'succeed in unlocking' in msg:self.locked.discard(self.door)
            if any(w in msg for w in ('already open','door opens','crashes open','door is broken','cannot lock an open','doorway has no door','door splinters')):
                self.open.add(self.door);memo[self.door[1]]=O+19
        if self.last and self.last[:2]==(level,pos):
            q=self.last[2]
            if 'really attack' in msg:
                self.retry[level,q]=now+18;return ord('n')
            if any(w in msg for w in ('wall is too hard','too hard to dig','wall glows then fades')):
                self.sealed.add((level,q));self.choose.pop(level,None)
            if 'diagonally' in msg and 'doorway' in msg:
                mpos=pos if 'out of' in msg else q
                memo[mpos]=O+13
                field.return_trip.tmp_block.setdefault(level,{})[q]=now+14
        if self.pending:
            if obs['misc'][2]:return 32
            want,key=self.pending.pop(0)
            if any(w in msg for w in want):return key
            self.pending.clear()
        if self.eat is not None:
            if obs['misc'][2]:return 32
            if 'eat' in msg and '[yn' in msg:return ord('n')
            if 'what do you want to eat' in msg:
                l=self.eat;self.eat=None;return l
            self.eat=None
        if self.tin is not None:
            if 'eat' in msg and '[yn' in msg:
                self.tin=None;self.last_tin=now
                return ord('n' if any(w in msg for w in ('green slime','cockatrice','chickatrice','medusa','yellow mold')) else 'y')
            if 'stop opening the tin' in msg or now-self.tin>40:self.tin=None;self.last_tin=now
        if any(obs['misc']):return None
        bag=inventory(obs)
        if not any('amulet of yendor' in s for _,s in bag):return None
        if np.any((g>=nh.GLYPH_SWALLOW_OFF)&(g<nh.GLYPH_WARNING_OFF)):return None
        y,x=pos
        close=g[max(0,y-2):y+3,max(1,x-2):x+3]
        danger=np.count_nonzero((close<nh.NUMMONS)|(close==nh.GLYPH_INVIS_OFF))>1
        if now>self.next_prayer and (int(b[10])<=max(20,int(b[11])//4) or int(b[21])>=3 or int(b[25])&(nh.BL_MASK_FOODPOIS|nh.BL_MASK_TERMILL|nh.BL_MASK_SLIME|nh.BL_MASK_STONE)):
            self.next_prayer=now+680;return self.queue(nh.Command.PRAY,(('pray','sure'),ord('y')))
        if int(b[21])>=2 and not danger:
            ration=next((l for l,s in bag if any(w in s for w in ('food ration','k-ration','c-ration','lembas','tripe ration'))),None)
            tin=next((l for l,s in bag if ' tin' in s),None)
            if ration:self.eat=ration;return int(nh.Command.EAT)
            if tin and now-self.last_tin>10:
                self.tin=now;self.eat=tin;return int(nh.Command.EAT)
        if self.style in ('cache','court') and not self.drop and not danger:
            book=next((l for l,s in bag if 'book of the dead' in s or 'papyrus spellbook' in s),None)
            if book:
                self.drop=True;return self.queue(nh.Command.DROP,(('what do you want',),book))
        if self.style=='court' and (any((g==m).any() for m in PRI) or 'priest' in msg or 'temple' in msg):
            ring=next((l for l,s in bag if ('on right hand' in s or 'on left hand' in s) and
                       not any(w in s for w in ('slow digestion','#sustenance','teleport control','#questcompass')) and 'cursed' not in s.split()),None)
            if ring:return self.queue(nh.Command.REMOVE,(('what do you want',),ring))
        if not danger or self.style not in ('trail','rapid'):
            sequence=(('speed boots',),('gray dragon','silver dragon'),('shield of reflection',),('helm',),('gloves','gauntlet'),('cloak',))
            if self.style in ('armor','cache'):sequence=sequence[1:2]+sequence[:1]+sequence[2:]
            for tags in sequence:
                obj=next(((l,s) for l,s in bag if any(z in s for z in tags)),None)
                if not obj or 'being worn' in obj[1] or self.retry.get((level,obj[0]),-1)>now:continue
                if tags==('speed boots',):
                    oth=next(((l,s) for l,s in bag if ('boots' in s or 'shoes' in s) and 'being worn' in s),None)
                    if oth:
                        if 'cursed' in oth[1].split():continue
                        self.retry[level,obj[0]]=now+1;return self.queue(nh.Command.TAKEOFF,(('what do you want',),oth[0]))
                self.retry[level,obj[0]]=now+6
                return self.queue(nh.Command.WEAR,(('what do you want',),obj[0]))
        current=(g>O)&(g<O+65);memo[current]=g[current]
        upstairs=set(trail.stairs[level])|{tuple(map(int,p)) for p in np.argwhere(memo==O+23)}
        upstairs={p for p in upstairs if (level,p) not in trail.false_stairs and (level,p) not in trail.side_exits}
        if pos in upstairs:return ord('<')
        if not upstairs:
            key=self.view.start(level,now,25 if self.style=='map' else 55)
            if key is not None:return key
        if self.style=='rapid' and danger:
            return None
        first=self.arrived.setdefault(level,now)
        if self.previous==(level,pos):self.stuck[level,pos]+=1
        self.previous=level,pos;self.tally[level,pos]+=1
        route=field.return_trip;terrain=route.motion.mem.setdefault(level,memo.copy())
        mask=memo!=0;terrain[mask]=memo[mask]
        for (lev,q),t in self.retry.items():
            if lev==level and isinstance(q,tuple) and t>now:route.tmp_block.setdefault(level,{})[q]=t
        route.hard.setdefault(level,set()).update(q for lev,q in self.sealed if lev==level)
        route.visits.setdefault(level,np.zeros_like(g,dtype=np.uint16))
        walk,diag,dis=route._field(obs,level,pos,terrain,bag)
        if upstairs:
            goals=sorted(upstairs,key=lambda q:int(dis[q]) if dis[q]>=0 else 100+distance(pos,q))
            target=goals[0]
        else:
            if self.style in ('frontier','corridors','doors'):
                action=self.mapping_frontier(obs,field,level,pos,terrain,bag,walk,diag,dis)
                if action is not None:return action
            if self.style in ('trail','rapid') and now-first<35:return None
            target=self.choose.get(level)
            if target is None or distance(target,pos)<=2 or self.tally[level,pos]%12==0:
                known=uniform_filter((memo!=0).astype(float),size=(9,19),mode='nearest')
                explored=uniform_filter(((memo!=0)&(memo<O+12)).astype(float),size=(9,17),mode='nearest')
                available=[(yy,xx) for yy in range(3,g.shape[0]-1,4) for xx in range(5,g.shape[1]-3,7)
                           if self.at.get((level,(yy,xx)),-1)<=now and distance((yy,xx),pos)>3 and (level,(yy,xx)) not in self.sealed]
                if not available:return None
                def score(p):
                    yp,xp=p
                    edge=(xp if self.style=='east' else -xp if self.style=='west' else 2*yp if self.style=='lower' else -2*yp if self.style=='upper' else 0)
                    return (1-known[p])*65+explored[p]*5+edge*.8-distance(pos,p)*(.8 if self.style=='map' else 1.17)-min(8,self.tally[level,p])
                target=max(available,key=score);self.choose[level]=target;self.at[level,target]=now+28
        if dis[target]>=0:
            return route._step(obs,level,pos,terrain,bag,target,walk,diag,dis)
        # Move toward a nearby walkable point which has a view of the uncharted area;
        # when all such points are exhausted, drill one short orthogonal connection.
        if not upstairs:
            reachable=np.argwhere(dis>0)
            if len(reachable):
                choices=[tuple(map(int,p)) for p in reachable if self.tally[level,tuple(map(int,p))]<4 and distance(tuple(p),target)<distance(pos,target)]
                if choices:
                    q=min(choices,key=lambda p:distance(p,target)*2+int(dis[p])+2*self.tally[level,p])
                    answer=route._step(obs,level,pos,terrain,bag,q,walk,diag,dis)
                    if answer is not None:return answer
        # Let the standard powered wall walker use its ordinary pick-axe when the digging wand is spent.
        clean=[(l,s) for l,s in bag if not ('wand of digging' in s and self.style in ('tunnel','cache','court','armor'))]
        key=route._through_walls(obs,level,pos,[target],terrain,clean,walk)
        if route.last_action and route.last_action[:2]==(level,pos):self.last=route.last_action
        return key
