"""Use free space and a carried mirror against threats that can overwhelm the ascender in melee."""
import numpy as np
from nle import nethack as nh

from .endgame import inventory, position, text
from .tower_route import DIRECTIONS, O, distance


THREATS=("minotaur","giant","dragon","jabberwock","green slime","mind flayer","vortex","gargoyle",
         "pit fiend","olog-hai","long worm","purple worm","cockatrice","chickatrice","balrog",
         "marilith","energy vortex","umber hulk","kraken","disenchanter","yenoghu","yeenoghu",
         "demogorgon","mastodon","titanothere","baluchitherium")
RANK={i:nh.permonst(i).mname.lower() for i in range(nh.NUMMONS) if any(w in nh.permonst(i).mname.lower() for w in THREATS)}
# NetHack's use_mirror consults these public species flags.
NOEYES=0x00001000
HUMANOID=0x00020000
REFLECT={i for i,n in RANK.items() if not int(nh.permonst(i).mflags1)&(NOEYES|HUMANOID)
         and "unicorn" not in n} | {i for i,n in RANK.items() if n=="umber hulk"}


class Retreat:
    def __init__(self,mode):
        self.mode=mode
        self.prompts=[]
        self.used={}
        self.visited={}
        self.last_pos=None
        self.lure=-100
        self.depth=None
        self.lured={}
        self.challenge=None
        self.tread=None
        self.steps={}

    def cmd(self,key,*steps):
        self.prompts=list(steps)
        return int(key)

    def key(self,obs,field):
        lev,pos=position(obs)
        if lev[0] not in (0,1) or field.tower.sanctum is None or lev==field.tower.sanctum:return None
        b=obs["blstats"];now=int(b[20]);g=obs["glyphs"];bag=inventory(obs);msg=text(obs["message"]).lower()
        if "sense your surroundings" in msg or "showing known terrain only" in msg and not field.return_trip.terrain_view.stage:
            q=field.trail.screen(obs,field.return_trip)
            return q if q is not None else 27
        if self.prompts:
            if obs["misc"][2]:return 32
            word,ans=self.prompts.pop(0)
            if word in msg:return ans
            self.prompts.clear()
        if any(obs["misc"]) or int(b[25])&(nh.BL_MASK_HALLU|nh.BL_MASK_CONF):return None
        if self.tread:
            prev,old,dest,t=self.tread
            if (prev,old,t)==(lev,pos,now):
                self.steps[lev,pos,dest]=now+15
            self.tread=None
        if self.last_pos!=(lev,pos):
            self.visited[lev,pos]=self.visited.get((lev,pos),0)+1;self.last_pos=lev,pos
        route=field.return_trip
        if route is None or route.motion.held_keys or route.terrain_view.stage or route.cursor_mode:return None
        y,x=pos
        threats=[]
        for rr in range(max(0,y-5),min(g.shape[0],y+6)):
            for cc in range(max(1,x-5),min(g.shape[1],x+6)):
                p=rr,cc;who=int(g[p])
                if p!=pos and who in RANK:threats.append((distance(p,pos),p,who))
        if not threats:return None
        nearest,_,_=min(threats)
        if self.mode in ("draft","crowd","safe","hurry"):
            avoid={i for i,n in RANK.items() if n in ("minotaur","ettin","olog-hai","titan","balrog","marilith","jabberwock","mastodon","umber hulk","purple worm","green slime")}
            attackers=[(gap,p,who) for gap,p,who in threats if who in avoid]
            if attackers and min(attackers)[0]<=5:
                gap,p,who=min(attackers)
                conflict=next(((l,s) for l,s in bag if "ring of conflict" in s),None)
                if conflict and ("on left" in conflict[1] or "on right" in conflict[1]):
                    wand=next((l for l,s in bag if "wand of create monster" in s and ":0)" not in s),None)
                    if not wand:
                        wand=next((l for l,s in bag if "bag of tricks" in s and ":0)" not in s),None)
                        cast=nh.Command.APPLY
                    else:
                        cast=nh.Command.ZAP
                    used=self.lured.setdefault((lev,who),[])
                    interval=1 if self.mode=="crowd" else 4
                    if wand and (not used or now-used[-1]>=interval) and len(used)<(5 if self.mode=="crowd" else 3):
                        used.append(now)
                        return self.cmd(cast,("what do you want",wand))
        if self.mode!="flee":
            mirror=next((l for l,s in bag if "mirror" in s or "looking glass" in s),None)
            if mirror:
                for gap,q,who in sorted(threats):
                    if who not in REFLECT or gap>4 or self.used.get((lev,who),-100)+4>now:continue
                    dy,dx=q[0]-y,q[1]-x
                    if dy and dx and abs(dy)!=abs(dx):continue
                    direction=int(np.sign(dy)),int(np.sign(dx))
                    clear=True
                    for n in range(1,gap):
                        k=int(g[y+n*direction[0],x+n*direction[1]])
                        if k<nh.NUMMONS or O<=k<O+12 or k in (O+15,O+16):clear=False;break
                    if clear:
                        self.used[lev,who]=now
                        return self.cmd(nh.Command.APPLY,("what do you want",mirror),("direction",ord(DIRECTIONS[direction])))
        if nearest>(4 if self.mode in ("hurry","safe","draft","crowd") else 3 if self.mode=="range" else 2):return None
        seen=field.trail.terrain.get(lev)
        if seen is None:return None
        walk,diag,dis=route._field(obs,lev,pos,seen,bag)
        known=field.trail.stairs[lev]
        def hazard(q):
            return sum(max(0,5-distance(q,p))**2 for _,p,_ in threats)
        danger=hazard(pos);options=[]
        for (dy,dx),char in DIRECTIONS.items():
            q=y+dy,x+dx
            if not(0<=q[0]<g.shape[0] and 1<=q[1]<g.shape[1]) or dis[q]!=1:continue
            glyph=int(g[q])
            if glyph<nh.NUMMONS or glyph==nh.GLYPH_INVIS_OFF or int(seen[q]) in (O+51,O+53,O+54,O+55,O+57):continue
            if dy and dx and any((lev,p) in field.trail.no_diagonal for p in (pos,q)):continue
            if field.trail.blocked.get((lev,pos,q),-1)>now:continue
            if self.steps.get((lev,pos,q),-1)>now:continue
            h=hazard(q)
            if h>danger:continue
            future=[]
            for ddy,ddx in DIRECTIONS:
                p=q[0]+ddy,q[1]+ddx
                if 0<=p[0]<g.shape[0] and 1<=p[1]<g.shape[1] and p!=pos and walk[p] and int(g[p])>=nh.NUMMONS:
                    future.append(hazard(p))
            if not future:continue
            gain=(danger-h)*3+.8*(h-min(future))+.35*min(5,len(future))-.8*min(7,self.visited.get((lev,q),0))
            if self.mode in ("draft","crowd","safe","hurry"):
                gain+=.85*min(5,len(future))-2.8*min(12,self.visited.get((lev,q),0))
                if not self.visited.get((lev,q),0):gain+=3
            if known:gain+=.6*(min(distance(pos,s) for s in known)-min(distance(q,s) for s in known))
            options.append((gain,char,q))
        if options and max(options)[0]>0:
            gain,char,q=max(options)
            self.tread=lev,pos,q,now
            return ord(char)
        if self.mode=="summon" and nearest<=1 and now>=self.lure+14 and int(b[10])<int(b[11])*.85:
            wand=next((l for l,s in bag if "wand of create monster" in s and ":0)" not in s),None)
            if wand:
                self.lure=now
                return self.cmd(nh.Command.ZAP,("what do you want",wand))
        return None
