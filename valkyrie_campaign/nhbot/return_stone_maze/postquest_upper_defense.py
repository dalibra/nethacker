"""Regain speed on dry land, restore sight, and avoid hand-to-hand contact with major threats."""
import numpy as np
from nle import nethack as nh

from .endgame import inventory, position, text
from .tower_route import DIRECTIONS, distance


NAMES={i:nh.permonst(i).mname.lower() for i in range(nh.NUMMONS)}
PRIORITY={'green slime':0,'master mind flayer':1,'mind flayer':1,'wizard of yendor':2,
          'arch-lich':3,'master lich':3,'demilich':4,'lich':5,
          'minotaur':3,'mastodon':4,'balrog':4,'hezrou':5,'umber hulk':5,'jabberwock':5,
          'marilith':4,'disenchanter':5,'vrock':5,'nalfeshnee':5,'iron golem':5,
          'couatl':5,'baluchitherium':5,'energy vortex':5,'purple worm':5}


class UpperDefense:
    def __init__(self, style):
        self.style=style
        self.prompts=[]
        self.empty=set()
        self.tested=set()
        self.last_wand=None
        self.last_gear=-100
        self.last_horn=-100
        self.last_wizard=-100
        self.last_blast=-100
        self.last_volley=-100
        self.unseen_until=-100
        self.attack_direction=None

    def queue(self,key,*prompts):
        self.prompts=list(prompts)
        return int(key)

    def key(self,obs,tower):
        level,pos=position(obs)
        if (tower.sanctum is None or level[0]!=1 or level[1]>=tower.sanctum[1]-1):
            return None
        b=obs['blstats'];now=int(b[20]);hp,cap=int(b[10]),int(b[11]);msg=text(obs['message']).lower()
        if self.last_wand is not None and 'nothing happens' in msg:
            self.empty.add(self.last_wand)
            self.last_wand=None
        if 'wizard of yendor' in msg:
            self.last_wizard=now
        if any(w in msg for w in ('it hits!','something casts a spell at you','it touches you','suddenly you cannot see the wizard')):
            self.unseen_until=now+8
        if self.attack_direction is not None:
            direction=self.attack_direction
            self.attack_direction=None
            return direction
        if self.prompts:
            if obs['misc'][2]:
                return 32
            want,answer=self.prompts.pop(0)
            if want in msg:
                return answer
            self.prompts.clear()
        if any(obs['misc']):
            return None
        g=obs['glyphs'];y,x=pos;bag=inventory(obs)
        if np.any((g>=nh.GLYPH_SWALLOW_OFF)&(g<nh.GLYPH_WARNING_OFF)):
            return None
        hp_potion=next((l for l,s in bag if 'potion' in s and 'healing' in s and 'cursed' not in s.split()),None)
        if hp*5<cap*3 and hp_potion:
            return self.queue(nh.Command.QUAFF,('what do you want',hp_potion))
        candidates=[]
        nearest=8
        for (dy,dx),label in DIRECTIONS.items():
            for step in range(1,7):
                p=y+dy*step,x+dx*step
                if not (0<=p[0]<g.shape[0] and 0<p[1]<g.shape[1]):
                    break
                glyph=int(g[p]);name=NAMES.get(glyph)
                if glyph==nh.GLYPH_INVIS_OFF and now-self.last_wizard<22:
                    name='wizard of yendor'
                warning=nh.GLYPH_WARNING_OFF+2<=glyph<nh.GLYPH_WARNING_OFF+6
                if self.style in ('duel','rush','panic') and (warning or glyph==nh.GLYPH_INVIS_OFF) and step<=2 and now<=self.unseen_until:
                    name='wizard of yendor'
                if name:
                    nearest=min(nearest,step)
                    if name in PRIORITY:
                        candidates.append((PRIORITY[name],step,label,p,name,glyph))
                    break
                if glyph<nh.GLYPH_OBJ_OFF or 0<=glyph-nh.GLYPH_CMAP_OFF<=11 or glyph-nh.GLYPH_CMAP_OFF in (15,16):
                    break
        if now>self.last_horn+2 and int(b[25])&(nh.BL_MASK_BLIND|nh.BL_MASK_CONF|nh.BL_MASK_STUN|nh.BL_MASK_HALLU):
            unicorn=next((l for l,s in bag if 'unicorn horn' in s and 'cursed' not in s.split()),None)
            if unicorn and (nearest>=2 or self.style in ('race','shelter')):
                self.last_horn=now
                return self.queue(nh.Command.APPLY,('what do you want',unicorn))
        speed=next(((l,s) for l,s in bag if 'speed boots' in s or 'boots of speed' in s),None)
        worn=next(((l,s) for l,s in bag if 'being worn' in s and ('boots' in s or 'shoes' in s)),None)
        if (speed and 'being worn' not in speed[1] and now>=self.last_gear+2 and
                (nearest>=2 or self.style=='race') and not int(b[25])&nh.BL_MASK_SLIME):
            if worn is None:
                self.last_gear=now
                return self.queue(nh.Command.WEAR,('what do you want',speed[0]))
            if 'cursed' not in worn[1].split():
                self.last_gear=now
                return self.queue(nh.Command.TAKEOFF,('what do you want',worn[0]))
        if not candidates:
            return None
        _,span,key,p,name,monster=min(candidates)
        if self.style=='race' and name not in ('green slime','wizard of yendor','mind flayer','master mind flayer'):
            return None
        if self.style in ('burst','panic') and span==1 and hp*3<cap*2 and now>self.last_blast+4:
            frost=next((l for l,s in bag if 'wand of cold' in s and ':0)' not in s and l not in self.empty),None)
            if frost:
                self.last_blast=now
                return self.queue(nh.Command.APPLY,('what do you want',frost),('sure you want to break',ord('y')))
        if self.style in ('shelter','rush') and span<=2 and hp*4<cap*3:
            options=[]
            for (dy,dx),escape in DIRECTIONS.items():
                q=y+dy,x+dx
                if not(0<=q[0]<g.shape[0] and 0<q[1]<g.shape[1]):
                    continue
                if int(g[q])-nh.GLYPH_CMAP_OFF not in (12,19,20,21,22,23,24,33):
                    continue
                gap=min(distance(q,m[3]) for m in candidates)
                if gap>span:
                    options.append((gap,escape))
            if options:
                return ord(max(options)[1])
        if self.style in ('duel','rush','panic') and span==1 and name in ('wizard of yendor','arch-lich','master lich'):
            blade=next(((l,s) for l,s in bag if 'excalibur' in s or ('cockatrice' in s or 'chickatrice' in s) and 'corpse' in s),None)
            if blade and 'weapon in hand' not in blade[1] and not any('weapon in hand' in s and 'cursed' in s.split() for _,s in bag):
                return self.queue(nh.Command.WIELD,('what do you want',blade[0]))
            # The ordinary F prefix awaits the movement key without displaying a direction prompt.
            self.attack_direction=ord(key)
            return int(nh.Command.FIGHT)
        guards=any(('gray dragon scale' in s or 'shield of reflection' in s) and 'being worn' in s for _,s in bag)
        if not guards or now<=self.last_volley:
            return None
        resist=int(nh.permonst(monster).mresists) if monster in NAMES else 0
        spells=['teleportation','death','sleep','cold','lightning','striking']
        for spell in spells:
            if (spell=='cold' and resist&2 or spell=='lightning' and resist&16 or spell=='sleep' and resist&4):
                continue
            wand=next((l for l,s in bag if 'wand of '+spell in s and ':0)' not in s and l not in self.empty),None)
            if wand:
                self.last_wand=wand;self.last_volley=now
                return self.queue(nh.Command.ZAP,('what do you want',wand),('direction',ord(key)))
        if self.style in ('burst','panic') and span>=2:
            wand=next((l for l,s in bag if 'wand' in s and 'wand of' not in s and 'wand named' not in s and l not in self.tested),None)
            if wand:
                self.tested.add(wand);self.last_wand=wand
                return self.queue(nh.Command.ZAP,('what do you want',wand),('direction',ord(key)))
        return None
