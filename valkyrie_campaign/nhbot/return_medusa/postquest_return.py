"""Recover after obtaining the Amulet and retrace the observed Sanctum approaches."""
import numpy as np
from nle import nethack as nh

from .endgame import inventory, position, text, kind
from .tower_route import DIRECTIONS, distance
from .postquest_sanctum import MONSTERS, STONE_PROOF, WIZARD, petrifier


class AmuletReturn:
    def __init__(self, music, rest, direct, corner, carry_stone=False, range_vortex=False):
        self.music = music
        self.rest = rest
        self.direct = direct
        self.corner = corner
        self.next_bugle = -1
        self.prompts = []
        self.healing = 0
        self.last_hit = -100
        self.just_arrived = True
        self.doors = set()
        self.released = None
        self.void = set()
        self.ray = None
        self.carry_stone = carry_stone
        self.range_vortex = range_vortex
        self.peaceful = {}
        self.attacked = None
        self.sustain = False

    def queue(self, cmd, *steps):
        self.prompts = list(steps)
        return int(cmd)

    def key(self, obs, tower, returning):
        level,pos = position(obs)
        b = obs["blstats"]
        now,hp,cap = (int(b[i]) for i in (20,10,11))
        msg = text(obs["message"]).lower()
        if "diagonally out of an intact doorway" in msg:
            self.doors.add((level,pos))
        if self.ray is not None and "nothing happens" in msg:
            self.void.add(self.ray)
            self.ray=None
        if self.attacked is not None and 'really attack' in msg:
            self.peaceful[self.attacked]=now+24
            return ord('n')
        if level[0] != 1 or not any(kind(s)=="amulet" for _,s in inventory(obs)):
            return None
        if self.prompts:
            if obs["misc"][2]:
                return 32
            needle,key=self.prompts.pop(0)
            if needle in msg:
                return key
            self.prompts.clear()
        if any(w in msg for w in (" hits!", " bites!", " scratches", " stings!", " hits you", " touches you")):
            self.last_hit=now
        if any(obs["misc"]) or int(b[25]) & (nh.BL_MASK_HALLU|nh.BL_MASK_CONF|nh.BL_MASK_STUN):
            return None
        bag=inventory(obs)
        g=obs["glyphs"]
        if self.sustain and level!=tower.sanctum:
            if not any(petrifier(s) for _,s in bag):
                blade=next(((l,s) for l,s in bag if 'excalibur' in s),None)
                if blade and 'weapon in hand' not in blade[1] and not any('weapon in hand' in s and 'cursed' in s.split() for _,s in bag):
                    return self.queue(nh.Command.WIELD,('what do you want',blade[0]))
            if int(b[21])>=2:
                food=next((l for l,s in bag if any(w in s for w in ('food ration','k-ration','c-ration','lembas wafer'))),None)
                if food:
                    return self.queue(nh.Command.EAT,('what do you want',food))
        swallowed=np.argwhere((g>=nh.GLYPH_SWALLOW_OFF)&(g<nh.GLYPH_WARNING_OFF))
        if len(swallowed):
            mark=int(g[tuple(swallowed[0])])
            who=(mark-nh.GLYPH_SWALLOW_OFF)//8
            name=nh.permonst(who).mname.lower()
            if name in ("purple worm","juiblex","trapper","lurker above","ochre jelly"):
                names=("wand of digging","wand of death","wand of cold","wand of lightning")
            elif name=="energy vortex":
                names=("wand of cold","wand of death")
            else:
                names=("wand of death","wand of cold","wand of lightning")
            for wanted in names:
                wand=next((l for l,s in bag if wanted in s and ":0)" not in s and l not in self.void),None)
                if wand:
                    self.ray=wand
                    if wanted=="wand of digging":
                        self.released=(who,now)
                    return self.queue(nh.Command.ZAP,("what do you want",wand),("direction",ord("h")))
            blade=next(((l,s) for l,s in bag if "excalibur" in s),None)
            if blade and "weapon in hand" not in blade[1]:
                return self.queue(nh.Command.WIELD,("what do you want",blade[0]))
            return ord("h")
        if self.released is not None:
            who,start=self.released
            if now-start>3:
                self.released=None
            for (dy,dx),action in DIRECTIONS.items():
                yy,xx=pos[0]+dy,pos[1]+dx
                if 0<=yy<g.shape[0] and 0<=xx<g.shape[1] and int(g[yy,xx])==who:
                    self.released=None
                    return ord(action)
        near=[tuple(map(int,p)) for p in np.argwhere((g>=0)&(g<nh.NUMMONS)) if tuple(p)!=pos and distance(pos,p)<=7]
        adj=[p for p in near if distance(pos,p)<=1]
        danger=[p for p in near if distance(pos,p)<=3]
        if self.range_vortex:
            for p in near:
                monster=MONSTERS.get(int(g[p]),'')
                if monster not in ('energy vortex','air elemental','fire vortex','fog cloud'):
                    continue
                dy,dx=p[0]-pos[0],p[1]-pos[1]
                span=distance(pos,p)
                if span>5 or dy and dx and abs(dy)!=abs(dx):
                    continue
                direction=(int(np.sign(dy)),int(np.sign(dx)))
                clear=True
                for step in range(1,span):
                    glyph=int(g[pos[0]+direction[0]*step,pos[1]+direction[1]*step])
                    if glyph<nh.GLYPH_OBJ_OFF or 0<=glyph-nh.GLYPH_CMAP_OFF<=11 or glyph-nh.GLYPH_CMAP_OFF in (15,16):
                        clear=False
                        break
                wand=next((l for l,s in bag if any(w in s for w in ('wand of cold','wand of death')) and ':0)' not in s and l not in self.void),None)
                if wand and clear:
                    self.ray=wand
                    return self.queue(nh.Command.ZAP,('what do you want',wand),('direction',ord(DIRECTIONS[direction])))
        if self.carry_stone and adj and any(('gloves' in s or 'gauntlets' in s) and 'being worn' in s for _,s in bag):
            blade=next(((l,s) for l,s in bag if petrifier(s)),None)
            killable=[p for p in adj if int(g[p]) not in STONE_PROOF and self.peaceful.get((level,p),-1)<now]
            if blade and killable:
                if 'weapon in hand' not in blade[1]:
                    return self.queue(nh.Command.WIELD,('what do you want',blade[0]))
                foe=min(killable,key=lambda p:(int(g[p])!=WIZARD,p))
                self.attacked=(level,foe)
                return ord(DIRECTIONS[(foe[0]-pos[0],foe[1]-pos[1])])
        if hp*3<cap*2:
            heal=next((l for l,s in bag if "potion" in s and any(w in s for w in ("full healing","extra healing","potion of healing"))
                       and "cursed" not in s.split()),None)
            if heal:
                return self.queue(nh.Command.QUAFF,("what do you want",heal))
        cold=any(s in msg for s in ("touch of death","covers you","wizard of yendor","it hits!"))
        if self.music and now>=self.next_bugle and (self.just_arrived and hp<cap*.65 or
                len(danger)>=2 or adj and hp<cap*.78 or cold and hp<cap*.5):
            bugle=next((l for l,s in bag if "bugle" in s or "tooled horn" in s),None)
            if bugle:
                self.just_arrived=False
                self.next_bugle=now+self.music
                return self.queue(nh.Command.APPLY,("what do you want",bugle),("improvise",ord("y")))
        self.just_arrived=False
        if self.rest and hp < self.rest*cap/100 and self.healing<180 and int(b[21])<2:
            if not danger and now>self.last_hit+1:
                self.healing+=1
                return ord(".")
            if self.corner and adj:
                y,x=pos
                current=sum(min(4,distance(pos,p)) for p in danger),min(distance(pos,p) for p in danger)
                choices=[]
                for (dy,dx),key in DIRECTIONS.items():
                    q=y+dy,x+dx
                    if not (0<=q[0]<g.shape[0] and 0<=q[1]<g.shape[1]):
                        continue
                    symbol=int(g[q])-nh.GLYPH_CMAP_OFF
                    if symbol not in (12,13,14,19,20,21,22,23,24,27,28,33):
                        continue
                    if dy and dx and ((level,pos) in self.doors or symbol in (13,14)):
                        continue
                    gap=min(distance(q,p) for p in danger)
                    total=sum(min(4,distance(q,p)) for p in danger)
                    if gap>current[1] or gap>=current[1] and total>current[0]+1:
                        choices.append((gap,total,key))
                if choices:
                    return ord(max(choices)[2])
        if self.direct and level==tower.sanctum:
            key=tower.key(obs)
            if key is not None:
                if (level,pos) in self.doors and key in map(ord,"yubn"):
                    terrain=tower._update(obs,level,pos)
                    terrain[pos]=nh.GLYPH_CMAP_OFF+13
                    layout=tower._layout(level,pos,terrain)
                    if layout:
                        goal=(layout[1][0]+15,layout[1][1]+63)
                        walking,diagonal,dist=returning._field(obs,level,pos,terrain,bag)
                        if dist[goal]>=0:
                            safe=returning._step(obs,level,pos,terrain,bag,goal,walking,diagonal,dist)
                            if safe is not None and safe not in map(ord,"yubn"):
                                return safe
                    candidates=[]
                    for (dy,dx),label in DIRECTIONS.items():
                        yy,xx=pos[0]+dy,pos[1]+dx
                        if dy and dx or not (0<=yy<g.shape[0] and 0<=xx<g.shape[1]):
                            continue
                        what=int(g[yy,xx])-nh.GLYPH_CMAP_OFF
                        if what in (12,13,14,19,20,21,22,23,24,27,28,33):
                            candidates.append((dx,-dy,label))
                    return ord(max(candidates)[2]) if candidates else ord(".")
                return key
        return None
