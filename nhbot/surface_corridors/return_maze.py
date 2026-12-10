"""Search the public maze for the upstairs while keeping suitable travel and combat gear."""
import sys

import numpy as np
from nle import nethack as nh
from scipy.ndimage import maximum_filter, uniform_filter

from .endgame import inventory, position, text
from .stone_field import BIRDS, STONE_PROOF, petrifier
from .tower_route import DIRECTIONS, O, distance


class ReturnMaze:
    def __init__(self, style, combat):
        self.style = style
        self.combat = combat
        self.prompts = []
        self.seen = {}
        self.walked = {}
        self.goals = {}
        self.discard = {}
        self.visit = None
        self.last_report = {}
        self.ring_after = -1
        self.welded = False
        self.Attacked = None
        self.peaceful = {}
        self.speed_ready = set()

    def queue(self, action, *answers):
        self.prompts = list(answers)
        return int(action)

    def gear(self, obs, field, level, pos, bag, now):
        b = obs["blstats"]
        g = obs["glyphs"]
        msg = text(obs["message"]).lower()
        if self.Attacked and "really attack" in msg:
            self.peaceful[level,self.Attacked] = now+60
            return ord("n")
        if self.prompts:
            if obs["misc"][2]:
                return 32
            word, ans = self.prompts.pop(0)
            if word in msg:
                return ans
            self.prompts.clear()
        if "welds itself to your hand" in msg or "is welded to your hand" in msg:
            self.welded = True
        if any(obs["misc"]) or int(b[25]) & (nh.BL_MASK_CONF|nh.BL_MASK_HALLU|nh.BL_MASK_STUN):
            return None
        armed = next((s for _,s in bag if "weapon in hand" in s),"")
        self.welded |= "cursed" in armed.split() and ("pick-axe" in armed or "mattock" in armed)
        adjacent = []
        nearby = 0
        for yy in range(max(0,pos[0]-4),min(g.shape[0],pos[0]+5)):
            for xx in range(max(1,pos[1]-4),min(g.shape[1],pos[1]+5)):
                p = yy, xx
                if p == pos:
                    continue
                glyph = int(g[p])
                if glyph < nh.NUMMONS or glyph == nh.GLYPH_INVIS_OFF:
                    nearby += 1
                    if distance(p,pos) == 1 and self.peaceful.get((level,p),-1)<now:
                        adjacent.append((glyph,p))
        if self.combat != "none":
            blade = next(((l,s) for l,s in bag if petrifier(s)),None)
            glove = any(("gloves" in s or "gauntlets" in s) and "being worn" in s for _,s in bag)
            feast = int(b[21]) < 3 or int(b[25]) & nh.BL_MASK_LEV
            viable = [(g,p) for g,p in adjacent if g not in STONE_PROOF and g not in BIRDS]
            if blade and glove and feast and viable and not self.welded:
                if "weapon in hand" not in blade[1]:
                    return self.queue(nh.Command.WIELD,("what do you want",blade[0]))
                _, target = min(viable,key=lambda v:(v[0]!=nh.GLYPH_INVIS_OFF,v[1]))
                self.Attacked = target
                return ord(DIRECTIONS[target[0]-pos[0],target[1]-pos[1]])
            sword = next((l for l,s in bag if "excalibur" in s),None)
            if sword and not self.welded and "excalibur" not in armed and (not blade or not feast or adjacent):
                return self.queue(nh.Command.WIELD,("what do you want",sword))
        if self.combat in ("conflict","fight") and now >= self.ring_after:
            ready = next(((l,s) for l,s in bag if "ring of conflict" in s),None)
            if ready and not ("on left" in ready[1] or "on right" in ready[1]):
                worn = [(l,s) for l,s in bag if "on left" in s or "on right" in s]
                remove = next((l for l,s in worn if "teleport control" in s or "#questcompass" in s),None)
                self.ring_after = now+2
                if len(worn)<2:
                    hand = ord("r" if any("on left" in s for _,s in worn) else "l")
                    return self.queue(nh.Command.PUTON,("what do you want",ready[0]),("ring-finger",hand))
                if remove:
                    return self.queue(nh.Command.REMOVE,("what do you want",remove))
        if self.combat != "none" and level not in self.speed_ready and not adjacent:
            water = np.isin(g,[O+32,O+41])
            neighborhood = water[max(pos[0]-1,0):pos[0]+2,max(pos[1]-1,0):pos[1]+2]
            fast = next(((l,s) for l,s in bag if "speed boots" in s),None)
            if not neighborhood.any() and fast and (level != (field.tower.sanctum[0],field.tower.sanctum[1]-1) or level in field.moat.done):
                if "being worn" in fast[1]:
                    self.speed_ready.add(level)
                else:
                    old = next((l for l,s in bag if "being worn" in s and ("boots" in s or "shoes" in s)),None)
                    return (self.queue(nh.Command.TAKEOFF,("what do you want",old)) if old
                            else self.queue(nh.Command.WEAR,("what do you want",fast[0])))
        return None

    def key(self, obs, field):
        level,pos = position(obs)
        if field.tower.sanctum is None or level == field.tower.sanctum or level[0] not in (0,1):
            return None
        b = obs["blstats"]
        now = int(b[20])
        g = obs["glyphs"]
        route = field.return_trip
        bag = inventory(obs)
        memo = field.trail.terrain.setdefault(level,np.zeros_like(g))
        visible = (g>O)&(g<O+65)
        memo[visible] = g[visible]
        if not memo[pos]:
            memo[pos] = O+19
        walked = self.walked.setdefault(level,np.zeros_like(g,dtype=np.int16))
        if self.visit != (level,pos):
            walked[pos] += 1
            self.visit = level,pos
        if now >= self.last_report.get(level,-100)+100:
            self.last_report[level] = now
            print("Observed ascent",level,pos,now,"stairs",field.trail.stairs[level],
                  "terrain",np.count_nonzero(memo),"walked",np.count_nonzero(walked),
                  "hp",tuple(map(int,b[10:12])), "hunger", int(b[21]), file=sys.stderr)
            if len(self.last_report)==1 and np.count_nonzero(walked)==1:
                print("Identified expedition pack",[(chr(l),s) for l,s in bag],file=sys.stderr)
        control = self.gear(obs,field,level,pos,bag,now)
        if control is not None:
            return control
        if any(obs["misc"]) or route.motion.held_keys or route.terrain_view.stage or route.cursor_mode or route.naming is not None:
            return None
        if self.style == "legacy" or level==(field.tower.sanctum[0],field.tower.sanctum[1]-1) and level not in field.moat.done:
            return None
        terrain = route.motion.mem.setdefault(level,np.zeros_like(g))
        terrain[memo!=0] = memo[memo!=0]
        stairs = np.argwhere((terrain==O+23)|(terrain==O+25))
        goals = set(map(tuple, stairs)) | field.trail.stairs[level]
        goals = {p for p in goals if (level,p) not in field.trail.false_stairs}
        walking,diagonal,dis = route._field(obs,level,pos,terrain,bag)
        route.visits.setdefault(level,np.zeros_like(g,dtype=np.uint16))
        if pos in goals:
            return ord("<")
        reach = [p for p in goals if dis[p]>=0]
        if reach:
            target = min(reach,key=lambda p:dis[p])
            return route._step(obs,level,pos,terrain,bag,target,walking,diagonal,dis)
        if self.style in ("walk","dig","wide"):
            return field.trail.survey(obs,route,field.tower,self.style)
        unknown = (terrain==0).astype(float)
        unknown[0,:] = unknown[-1,:] = unknown[:,0] = unknown[:,-1] = 0
        gain = uniform_filter(unknown, size=5,mode="constant")
        unseen = uniform_filter((walked==0).astype(float),size=5,mode="constant")
        eligible = walking & (dis>=1) & (terrain>=O+12) & (terrain<O+65)
        eligible &= ~np.isin(terrain,[O+32,O+34,O+41,O+54,O+55,O+57])
        for p, until in self.discard.setdefault(level,{}).items():
            if until>now:
                eligible[p]=False
        if not eligible.any():
            return None
        last = self.goals.get(level)
        if last:
            target, started = last
            if (pos==target or now-started>35 or not eligible[target] or
                    np.all(walked[max(0,pos[0]-1):pos[0]+2,max(1,pos[1]-1):pos[1]+2]>1)):
                self.discard[level][target]=now+55
                self.goals.pop(level,None)
                last=None
        if not last:
            score = (gain*50 + unseen*19 + (walked==0)*16 - 0.72*dis -
                     8*np.minimum(walked,5))
            score[~eligible] = -1e5
            target = tuple(map(int,np.unravel_index(score.argmax(),score.shape)))
            self.goals[level] = target,now
        return route._step(obs,level,pos,terrain,bag,target,walking,diagonal,dis)
