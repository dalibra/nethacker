"""Use an observed mirror, equipped armor and ray wands in a demon encounter."""
import numpy as np
from nle import nethack as nh
from .endgame import inventory, position, text
from .tower_route import DIRECTIONS, O, distance


NAMES={i:nh.permonst(i).mname.lower() for i in range(nh.NUMMONS)}
DEMON={i for i,s in NAMES.items() if s in ("orcus","yeenoghu","demogorgon","baalzebub","asmodeus","geryon",
                                            "balrog","pit fiend","incubus","succubus","marilith")}
INCUBI={i for i in DEMON if NAMES[i] in ("incubus","succubus")}


class DemonDefense:
    def __init__(self,style):
        self.style=style
        self.replies=[]
        self.mirrors=set()
        self.tested=set()
        self.until={}
        self.used=None
        self.reported=-100

    def command(self,key,*replies):
        self.replies=list(replies)
        return int(key)

    def key(self,obs,field):
        floor,pos=position(obs)
        if field.tower.sanctum is None or floor[0] not in (0,1,6):return None
        b=obs["blstats"];now=int(b[20]);g=obs["glyphs"];msg=text(obs["message"]).lower()
        if "shall i remove" in msg or "may i remove" in msg:return ord("n")
        if self.used is not None:
            if "fogs up" in msg:self.mirrors.add(self.used)
            if "nothing happens" in msg:self.tested.add(self.used)
        if self.replies:
            if obs["misc"][2]:return 32
            word,answer=self.replies.pop(0)
            if word in msg:return answer
            self.replies.clear()
        if any(obs["misc"]) or int(b[25]) & (nh.BL_MASK_HALLU|nh.BL_MASK_CONF|nh.BL_MASK_STUN|nh.BL_MASK_SLIME|nh.BL_MASK_STONE):
            return None
        if "orcus" in msg or "yeenoghu" in msg or ("it stings" in msg and "it hits" in msg):
            self.reported=now
        gear=inventory(obs)
        if not any("amulet of yendor" in item for _,item in gear):return None
        if "armor" in self.style and not any("being worn" in s and "cloak" in s for _,s in gear):
            plate=next(((l,s) for l,s in gear if "dragon scale mail" in s),None)
            sh=next(((l,s) for l,s in gear if "shield of reflection" in s),None)
            cloak=next(((l,s) for l,s in gear if "mummy wrapping" in s or "cloak" in s),None)
            options=(sh,plate,cloak) if int(b[10])<60 else (plate,sh,cloak)
            for value in options:
                if value and "being worn" not in value[1] and self.until.get(("wear",value[0]),-1)<=now:
                    self.until["wear",value[0]]=now+14
                    return self.command(nh.Command.WEAR,("what do you want",value[0]))
        y,x=pos
        rays=[]
        for delta,ch in DIRECTIONS.items():
            for steps in range(1,7):
                yy,xx=y+steps*delta[0],x+steps*delta[1]
                if not(0<=yy<g.shape[0] and 1<=xx<g.shape[1]):break
                p=yy,xx;who=int(g[p])
                if who in DEMON or who==nh.GLYPH_INVIS_OFF and now-self.reported<=6:
                    rays.append((who not in INCUBI,steps,ord(ch),who))
                if who<nh.NUMMONS or who==nh.GLYPH_INVIS_OFF or O<=who<=O+12 or who in (O+15,O+16):break
        if not rays:return None
        _,gap,ch,who=min(rays)
        if who not in INCUBI and who!=nh.GLYPH_INVIS_OFF:self.reported=now
        if self.until.get(("mirror",who),-1)<=now:
            mirror=next((l for l,s in gear if ("mirror" in s or "looking glass" in s) and l not in self.mirrors),None)
            if mirror:
                self.used=mirror
                self.until["mirror",who]=now+(2 if "press" in self.style else 5)
                return self.command(nh.Command.APPLY,("what do you want",mirror),("direction",ch))
        if "wand" in self.style and self.until.get(("wand",who),-1)<=now and who not in INCUBI:
            for word in ("wand of teleportation","wand of cold","wand of sleep","wand of lightning","wand of striking"):
                w=next((l for l,s in gear if word in s and ":0)" not in s and l not in self.tested),None)
                if w:
                    self.used=w;self.until["wand",who]=now+3
                    return self.command(nh.Command.ZAP,("what do you want",w),("direction",ch))
        return None
