"""Reuse the previously crossed magic portal while carrying the Amulet and climb the tower's native ladders."""
import numpy as np
from nle import nethack as nh
from .endgame import PORTAL,inventory,kind,position,text
from .tower_route import DIRECTIONS,distance
from .orcus_supplies import OrcusSupplies


def before_mob(obs,pos):
    y,x=pos;g=obs['glyphs'];return np.count_nonzero(g[max(y-1,0):y+2,max(x-1,0):x+2]<nh.NUMMONS)>1


class ReturnTowerPortal:
    def __init__(self):
        self.need_bird=True;self.sedate=True;self.ready=False;self.desc=None;self.pend=[];self.last_ray=-1;self.seen_rays=set();self.wand_used=None;self.boots=False
        self.reIlluminate=True;self.survey=True;self.lit=False;self.origins={};self.doors={};self.tried_doors={}
        self.previous=None;self.look=None;self.source=None;self.destination=None;self.ladders={};self.past=False;self.at=None
        self.mem={};self.trip=False;self.expected=None;self.top=None;self.cursor=None;self.possible=None;self.asked=[]
        self.navigation=OrcusSupplies();self.stalls={};self.last_step=None;self.climbs=0;self.undo=None

    def observe(self,obs):
        level,pos=position(obs);branch=level[0]
        if branch!=1:return
        raw=obs['inv_strs'].tobytes().lower()
        if b'7 candles attached' not in raw:return
        before=self.previous;g=obs['glyphs'];O=nh.GLYPH_CMAP_OFF;msg=text(obs['message']).lower();condition=int(obs['blstats'][25])
        if b'papyrus spellbook' in raw or b'book of the dead' in raw or b'amulet of yendor' in raw:self.past=True
        if not self.past:
            terrain=self.mem.setdefault(level,np.zeros_like(g));good=(g>O)&(g<O+65);terrain[good]=g[good]
            if terrain[pos]==0:terrain[pos]=O+19
            if not condition&nh.BL_MASK_HALLU:
                spots=np.argwhere(g==PORTAL)
                if len(spots):self.look=level,tuple(map(int,spots[0]))
            if 'activated a magic portal' in msg:self.possible=(level,pos)
            if before and level!=before[0]:
                old,step=before
                if old[0]==1 and old[1]-level[1]>2 and (self.possible and self.possible[0]==old or self.look and self.look[0]==old):
                    source=self.possible if self.possible and self.possible[0]==old else self.look
                    self.source=source;self.destination=level;self.expected=level[1];self.top=level[1]-2
                elif self.destination and old[0]==1 and self.top<old[1]<=self.destination[1] and level[1]==old[1]-1:
                    self.ladders[old]=step
        self.previous=level,pos

    def key(self,obs,field,relics,scout):
        level,pos=position(obs);b=obs['blstats'];g=obs['glyphs'];now=int(b[20]);msg=text(obs['message']).lower();O=nh.GLYPH_CMAP_OFF
        if level[0]!=1 or not relics.dropped:return None
        bag=inventory(obs)
        if not any(kind(raw)=='amulet' for _,raw in bag):return None
        after=getattr(scout,'after_vlad',None);scry=getattr(after,'portal',None)
        if self.source is None and scry and scry.positive:
            src,point=max(scry.positive.items(),key=lambda pair:pair[0][1]);stages=getattr(getattr(after,'route',None),'tower_levels',{})
            bottom=next((loc for loc,k in stages.items() if k in (3,'wizard3')),None)
            if bottom:self.source=src,point;self.destination=bottom;self.top=bottom[1]-2
        if self.source is None:
            # Only a live, already revealed magic portal can establish a new source.
            available=np.argwhere(g==PORTAL)
            if not len(available) or int(b[25])&nh.BL_MASK_HALLU:return None
            if field.tower.sanctum and field.tower.sanctum[1]-6<=level[1]<=field.tower.sanctum[1]-2:self.source=level,tuple(map(int,available[0]))
            else:return None
        if self.pend:
            if obs['misc'][2]:return 32
            word,answer=self.pend.pop(0)
            if word in msg:return answer
            self.pend=[]
        stone=next(((l,w) for l,w in bag if 'trice corpse' in w),None)
        blade=next(((l,w) for l,w in bag if 'excalibur' in w),None)
        weapon=stone or blade
        if self.wand_used is not None and 'nothing happens' in msg:self.seen_rays.add(self.wand_used)
        if self.need_bird and not self.ready:
            if stone and level[1]<self.source[0][1] and any('gloves' in w and 'being worn' in w for _,w in bag):self.ready=True
            else:return None
        if self.need_bird and self.ready and not self.trip and level[1]<self.source[0][1] and self.at!=self.source[0]:
            known=self.mem.setdefault(level,np.zeros_like(g));mask=(g>O)&(g<O+64);known[mask]=g[mask]
            if field.return_trip:
                learn=field.return_trip.motion.mem.get(level)
                if learn is not None:mask=(learn>O)&(learn<O+64);known[mask]=learn[mask]
                landing=field.return_trip.motion.landing.get(level)
            else:landing=None
            choices=list(map(tuple,np.argwhere(known==O+24)))
            target=min(choices,key=lambda p:distance(pos,p)) if choices else landing
            if target and before_mob(obs,pos) and stone:
                if not hasattr(self,'fighter'):
                    from .postbook_petrifier import PostbookPetrifier
                    self.fighter=PostbookPetrifier()
                fight=self.fighter.key(obs)
                if fight is not None:return fight
            if target:
                if any(obs['misc']):return None
                if 'for instructions type' in msg or tuple(map(int,obs['tty_cursor']))!=(pos[0]+1,pos[1]):return 27
                if pos==target:return ord('>')
                nav=self.navigation
                if nav.route.held_keys:
                    key=nav.route._next_prompt(obs)
                    if key is not None:return key
                if nav.walk.motion.held_keys:
                    key=nav.walk.motion._next_prompt(obs)
                    if key is not None:return key
                if level not in nav.route.mem:nav.route.mem[level]=known.copy()
                return nav._move(obs,level,pos,bag,target)
        if self.trip and self.destination and self.top<level[1]<=self.destination[1]:
            rt=field.tower
            if rt.held_keys:
                choice=rt._next_prompt(obs)
                if choice is not None:return choice
        if self.trip and level==self.source[0]:self.trip=False
        if self.at==self.source[0] and level[1]+2<self.source[0][1] and self.at!=level:
            self.trip=True;self.destination=level;self.top=level[1]-2
        self.at=level
        if level==self.source[0]:goal=self.source[1];inside=False
        elif self.trip and self.destination and self.top<level[1]<=self.destination[1]:
            inside=True;goal=self.ladders.get(level)
        else:return None
        if self.asked:
            if obs['misc'][2]:return 32
            word,answer=self.asked.pop(0)
            if word in msg:return answer
            self.asked=[]
        motion=self.navigation.path if hasattr(self.navigation,'path') else self.navigation
        if motion.route.held_keys:
            key=motion.route._next_prompt(obs)
            if key is not None:return key
        if motion.walk.motion.held_keys:
            key=motion.walk.motion._next_prompt(obs)
            if key is not None:return key
        if goal is None:
            spots=np.argwhere(g==O+25)
            if len(spots):goal=tuple(map(int,spots[0]))
            if goal is None:
                stage='wizard3' if level==self.destination else 'wizard2'
                # The center,right geometry and ladder coordinates come from yendor.des.
                # Anchor it on the actual inbound portal or ladder, never a guessed floor number.
                origin=field.tower.landing.get(level,pos)
                if stage=='wizard3':goal=(origin[0]-4,origin[1]-14)
                else:goal=(origin[0]-10,origin[1]-2)
            self.ladders[level]=goal
        if not (0<goal[0]<20 and 0<goal[1]<79):return None
        if 'where do you want to be teleported' in msg and self.cursor is None:self.cursor=goal
        if self.cursor:
            if obs['misc'][2]:return 32
            y,x=map(int,obs['tty_cursor']);dy,dx=self.cursor[0]-y+1,self.cursor[1]-x
            if not dy and not dx:self.cursor=None;return ord('.')
            return ord(DIRECTIONS[int(np.sign(dy)),int(np.sign(dx))])
        if 'for instructions type' in msg or 'pick an object' in msg or ('where do you want' not in msg and tuple(map(int,obs['tty_cursor']))!=(pos[0]+1,pos[1]) and not any(obs['misc'])):
            self.cursor=None;return 27
        if 'what do you want to wield' in msg:
            pick=next((l for l,s in bag if 'pick-axe' in s),None)
            if pick:return pick
        if any(obs['misc']):return 32 if obs['misc'][2] else None
        if (inside or level==self.source[0] and distance(pos,goal)<=2) and weapon and 'weapon in hand' not in weapon[1]:
            self.pend=[('what do you want to wield',weapon[0])];return int(nh.Command.WIELD)
        if inside:
            if not hasattr(self,'fighter'):
                from .postbook_petrifier import PostbookPetrifier
                self.fighter=PostbookPetrifier()
            if stone:
                fight=self.fighter.key(obs)
                if fight is not None:return fight
            if self.sedate and now>=self.last_ray:
                taking=[]
                for (dy,dx),char in DIRECTIONS.items():
                    y,x=pos[0]+dy,pos[1]+dx
                    if not(0<y<20 and 0<x<79):continue
                    m=int(g[y,x]);name=nh.permonst(m).mname if 0<=m<nh.NUMMONS else ''
                    if name in ('owlbear','Olog-hai','pit fiend','green dragon') or m==nh.GLYPH_INVISIBLE:taking.append((name!='owlbear',name!='Olog-hai',ord(char)))
                wand=next((l for l,w in bag if 'wand of sleep' in w and l not in self.seen_rays and '(0:0)' not in w),None)
                if wand and taking:
                    self.last_ray=now+5;self.wand_used=wand;self.pend=[('what do you want to zap',wand),('direction',min(taking)[2])];return int(nh.Command.ZAP)
        if pos==goal:
            if inside:return ord('<')
            if 'magic portal' in msg:return ord('>')
            # The portal activates on entry. Step aside if we materialized on it.
            for (dy,dx),key in DIRECTIONS.items():
                q=pos[0]+dy,pos[1]+dx
                if 0<q[0]<20 and 0<q[1]<79 and O+19<=int(g[q])<=O+29:return ord(key)
            return ord('>')
        if level not in motion.route.mem and level in self.mem:motion.route.mem[level]=self.mem[level].copy()
        stone=next(((l,s) for l,s in bag if 'trice corpse' in s),None);near=g[max(0,pos[0]-1):pos[0]+2,max(0,pos[1]-1):pos[1]+2]
        if np.count_nonzero(near<nh.NUMMONS)>1 and stone and 'weapon in hand' in stone[1]:
            from .postbook_petrifier import PostbookPetrifier
            if not hasattr(self,'fighter'):self.fighter=PostbookPetrifier()
            key=self.fighter.key(obs)
            if key is not None:return key
        if inside:
            rt=field.tower;floor=level[1]-(self.destination[1]-3);rt.tower_levels[level]=floor
            origin=self.origins.get(level)
            if origin is None:
                if floor==3:origin=(self.ladders[level][0]-7,self.ladders[level][1]-11)
                elif floor==2:origin=(self.ladders[level][0]-1,self.ladders[level][1]-12)
                else:return None
                self.origins[level]=origin
            if self.reIlluminate and not self.lit:
                lamp=next((l for l,w in bag if 'lamp' in w and 'cursed' not in w.replace('uncursed','') and '(lit)' not in w),None)
                if lamp:self.lit=True;self.pend=[('what do you want to use',lamp)];return int(nh.Command.APPLY)
            y0,x0=origin
            land=(y0+11,x0+25) if floor==3 else (y0+11,x0+14)
            if level not in rt.mem and level in self.mem:rt.mem[level]=self.mem[level].copy()
            rt._update(obs,level,pos);rt.landing[level]=land
            terrain=rt.mem[level];rt._layout(level,pos,terrain)
            if self.survey and floor==3 and pos[0]>y0+5 and pos[1]>x0+19:
                looks=self.tried_doors.setdefault(level,{});O=nh.GLYPH_CMAP_OFF
                west=[(y0+d,x0+19) for d in range(6,12)];north=[(y0+5,x0+d) for d in range(20,27)]
                revealed=next((c for c in west+north if O+12<=int(terrain[c])<=O+16),None)
                if revealed is not None:interior=revealed
                else:
                    candidates=[((y,x+1), (y,x)) for y,x in west]+[((y+1,x),(y,x)) for y,x in north]
                    point,_=min(candidates,key=lambda pair:(looks.get(pair[0],0)//3,distance(pos,pair[0]),pair[0]))
                    if point==pos:
                        looks[pos]=looks.get(pos,0)+1;return ord('s')
                    interior=point
                go=rt._move(obs,terrain,level,pos,interior,bag,center=goal)
                if go is not None:return go
            go=rt._move(obs,terrain,level,pos,goal,bag,center=goal)
            if go is not None:return go
        return motion._move(obs,level,pos,bag,goal)
