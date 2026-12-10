"""Fight a visible covetous demon and use the western exit of Orcus's recognized town."""
import numpy as np
from nle import nethack as nh

from .endgame import inventory,position,text
from .postquest_home_trail import FloorRemedy
from .postquest_sanctum import petrifier
from .postquest_orcus_town import OrcusTown
from .tower_route import DIRECTIONS,distance


NAMES={i:nh.permonst(i).mname.lower() for i in range(nh.NUMMONS)}
PRINCES={i for i,name in NAMES.items() if name in ('orcus','demogorgon','yeenoghu','asmodeus','baalzebub','juiblex')}
ORCUS=next(i for i,name in NAMES.items() if name=='orcus')


class HomeLord:
    def __init__(self,method):
        self.method=method
        self.town=None
        self.target={}
        self.recent={}
        self.dead=set()
        self.cache={}
        self.checked=set()
        self.loot=FloorRemedy()
        self.responses=[]
        self.empty=set()
        self.vanish={}
        self.used=None
        self.gap={}
        self.force=None
        self.lanes=OrcusTown(method) if method in ('lanes','charge','ward') else None

    def queue(self,key,*responses):
        self.responses=list(responses)
        return int(key)

    def key(self,obs,field):
        level,pos=position(obs)
        if level[0]!=1:return None
        msg=text(obs['message']).lower()
        g=obs['glyphs'];b=obs['blstats'];now=int(b[20])
        if self.force is not None:
            key=self.force;self.force=None;return key
        if self.responses:
            if obs['misc'][2]:return 32
            pattern,key=self.responses.pop(0)
            if any(word in msg for word in pattern):return key
            self.responses.clear()
        if self.used is not None:
            if 'nothing happens' in msg:self.empty.add(self.used)
            if not any(obs['misc']):self.used=None
        if 'orcus' in msg or np.any(g==ORCUS):self.town=level
        if level!=self.town and not np.any(np.isin(g,tuple(PRINCES))):return None
        if self.lanes and field.return_trip.motion.held_keys:
            return field.return_trip.motion._next_prompt(obs)
        for p in np.argwhere(np.isin(g,tuple(PRINCES))):
            p=tuple(map(int,p));m=int(g[p])
            self.target[level,m]=p;self.recent[level,m]=now
        for m in PRINCES:
            name=NAMES[m]
            if (name in msg and any(frag in msg for frag in ('you kill','you destroy','turns to stone',name+' is killed',name+' dies'))):
                self.dead.add((level,m))
                if (level,m) in self.target:self.cache[level]=self.target[level,m]
        if self.loot.phase:
            answer=self.loot.key(obs)
            if answer is not None:return answer
        if any(obs['misc']):return None
        gear=inventory(obs)
        if self.cache.get(level)==pos and (level,pos) not in self.checked:
            self.loot.tile=level,pos;self.loot.floor[level,pos]='wand';self.loot.phase='look'
            self.loot.remaining_keys=18;self.loot.inspected=[];self.checked.add((level,pos))
            return int(nh.Command.LOOK)
        enemies=[]
        for (lev,m),p in self.target.items():
            if lev!=level or (level,m) in self.dead:continue
            gy=int(g[p])
            if gy!=m and (now-self.recent[level,m]>8 or gy!=nh.GLYPH_INVIS_OFF):continue
            enemies.append((distance(pos,p),m,p))
        if enemies:
            dist,m,p=min(enemies)
            dy,dx=p[0]-pos[0],p[1]-pos[1]
            aligned=dy==0 or dx==0 or abs(dy)==abs(dx)
            direction=ord(DIRECTIONS[int(np.sign(dy)),int(np.sign(dx))]) if aligned and (dx or dy) else None
            stone=next(((l,s) for l,s in gear if petrifier(s)),None)
            gloves=any(('gloves' in s or 'gauntlets' in s) and 'being worn' in s for _,s in gear)
            if direction and dist<=1 and stone and gloves and not nh.permonst(m).mresists&128:
                if 'weapon in hand' not in stone[1]:
                    return self.queue(nh.Command.WIELD,(('what do you want',),stone[0]))
                self.force=direction;return int(nh.Command.FIGHT)
            if direction and dist<=6 and (self.method in ('bolt','ward') or dist>1 and self.method in ('fight','strike')):
                for name in ('cold','lightning','sleep','striking'):
                    wand=next((l for l,s in gear if 'wand of '+name in s and ':0)' not in s and l not in self.empty),None)
                    if wand:
                        self.used=wand
                        return self.queue(nh.Command.ZAP,(('what do you want',),wand),(('direction',),direction))
            if direction and dist==1 and self.method in ('fight','bolt','strike','ward'):
                sword=next(((l,s) for l,s in gear if 'excalibur' in s),None)
                if sword and 'weapon in hand' not in sword[1]:
                    return self.queue(nh.Command.WIELD,(('what do you want',),sword[0]))
                self.force=direction;return int(nh.Command.FIGHT)
        route=field.return_trip
        if route.motion.held_keys or route.terrain_view.stage or route.cursor_mode or route.tele_target is not None:return None
        terrain=route.motion.mem.get(level)
        if terrain is None:return None
        if self.town!=level:return None
        visible=(g>nh.GLYPH_CMAP_OFF)&(g<nh.GLYPH_CMAP_OFF+65)
        terrain[visible]=g[visible]
        walking,diag,dis=route._field(obs,level,pos,terrain,gear)
        route.visits.setdefault(level,np.zeros_like(g,dtype=np.uint16))
        if level in self.cache and (level,self.cache[level]) not in self.checked:
            p=self.cache[level]
            if dis[p]>0:return route._step(obs,level,pos,terrain,gear,p,walking,diag,dis)
        if self.lanes and hasattr(field,'observed_trail'):
            def sword_action():
                sword=next(((l,s) for l,s in gear if 'excalibur' in s),None)
                if sword and 'weapon in hand' not in sword[1]:
                    return self.queue(nh.Command.WIELD,(('what do you want',),sword[0]))
                return None
            return self.lanes.key(obs,route,level,pos,terrain,gear,field.observed_trail,sword_action)
        passage=sorted(tuple(map(int,p)) for p in np.argwhere(terrain==nh.GLYPH_CMAP_OFF+23) if (level,tuple(p)) not in route.bad_stairs)
        if passage:
            p=min(passage,key=lambda q:distance(q,pos))
            if p==pos:return ord('<')
            if dis[p]>=0:return route._step(obs,level,pos,terrain,gear,p,walking,diag,dis)
            return route._through_walls(obs,level,pos,[p],terrain,gear,walking)
        y,x=pos
        if x<=13:return None
        if self.method in ('bore','strike') and self.gap.get(level,-100)<now and x>24:
            dig=next((l for l,s in gear if 'wand of digging' in s and ':0)' not in s and l not in self.empty),None)
            # Dig horizontally across the ruined buildings to create a continuous lane toward the maze.
            if dig and not all(walking[y,xx] for xx in range(max(1,x-8),x)):
                self.used=dig;self.gap[level]=now+10
                return self.queue(nh.Command.ZAP,(('what do you want',),dig),(('direction',),ord('h')))
        target=min([(yy,8) for yy in range(3,g.shape[0]-2,2)],key=lambda p:abs(p[0]-y))
        return route._through_walls(obs,level,pos,[target],terrain,gear,walking)
