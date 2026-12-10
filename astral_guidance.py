"""Choose Astral combat and movement actions from the public map, inventory and immediate combat history."""
import json
from pathlib import Path
import re

from nle import nethack as nh


DIR = {'h':(0,-1),'l':(0,1),'k':(-1,0),'j':(1,0),'y':(-1,-1),'u':(-1,1),'b':(1,-1),'n':(1,1)}
ORDER = tuple(DIR)
SPECIAL = ('rest','book','cure','look','offer','open','kick','unlock','rush','pray','land','wipe')
MARKERS = ('you hit','you kill','you miss','you swap','really attack','locked','opens','sick','potion',
           'summon','suddenly appears','really hurts','you are hit','seems to happen','flee','strong','conscious')
O = nh.GLYPH_CMAP_OFF


def action_code(macro):
    if not macro:return -1
    if macro in ORDER:return ORDER.index(macro)
    if macro in SPECIAL:return 8+SPECIAL.index(macro)
    return 17+8*SPECIAL.index(macro[:-1])+ORDER.index(macro[-1])


def glyph_data(glyph):
    if 0<=glyph<nh.NUMMONS:
        mon=nh.permonst(glyph)
        return (1,ord(mon.mlet),int(mon.mlevel),int(mon.ac))
    if nh.GLYPH_PET_OFF<=glyph<nh.GLYPH_PET_OFF+nh.NUMMONS:
        return (2,0,0,0)
    if glyph==nh.GLYPH_INVISIBLE:
        return (3,0,0,0)
    if O<=glyph<O+88:
        return (4,glyph-O,0,0)
    if nh.GLYPH_WARNING_OFF<=glyph<nh.GLYPH_WARNING_OFF+6:
        return (5,glyph-nh.GLYPH_WARNING_OFF,0,0)
    return (6,0,0,0)


class AstralPerception:
    def __init__(self):
        self.entrance=None
        self.altars=[]
        self.previous_moves=[]
        self.previous_square=None
        self.stationary=0
        self.known={}
        self.locked=set()
        self.destination=None
        self.verified=None
        self.wrong=set()

    def see(self,o):
        b,g=o['blstats'],o['glyphs'];y,x=int(b[1]),int(b[0])
        msg=bytes(o['message']).split(b'\0',1)[0].decode('latin1').lower()
        if self.entrance is None:
            from nhbot.field_wizard.tower_layout import LAYOUT
            rows=LAYOUT['astral'];off=x-(29 if x<g.shape[1]//2 else 45)
            flip=y<g.shape[0]//2;top=y-(len(rows)-16 if flip else 15)
            self.entrance=y,x
            self.altars=[(top+(len(rows)-1-a if flip else a),off+c) for a,c in ((9,7),(5,37),(9,67))]
        for dy in range(-4,5):
            for dx in range(-4,5):
                yy,xx=y+dy,x+dx
                if 0<=yy<g.shape[0] and 1<=xx<g.shape[1]:
                    glyph=int(g[yy,xx])
                    if O<glyph<=O+64 and not int(b[25])&nh.BL_MASK_HALLU:
                        self.known[yy,xx]=glyph-O
        if self.destination is not None:
            if 'door is locked' in msg:self.locked.add(self.destination)
            if 'succeed in unlocking' in msg or 'door opens' in msg:self.locked.discard(self.destination)
        result=re.search(r'high altar (?:to|dedicated to) [^()]+ \((lawful|neutral|chaotic)\) here',msg)
        if result:
            if result[1]=={1:'lawful',0:'neutral',-1:'chaotic'}.get(int(b[26])):
                self.verified=(y,x)
            else:
                self.wrong.add((y,x))
        return msg

    def features(self,o,goal):
        b,g=o['blstats'],o['glyphs'];y,x=int(b[1]),int(b[0]);msg=self.see(o)
        gy,gx=self.altars[goal];conditions=int(b[25])
        result=[gy-y,gx-x,self.entrance[0]-y,self.entrance[1]-x,int(b[10]),int(b[11]),
                int(b[3]),int(b[14]),int(b[16]),int(b[21]),self.stationary,
                *([action_code(a) for a in self.previous_moves]+[-1,-1])[:2]]
        result.extend(int(bool(conditions&flag)) for flag in (nh.BL_MASK_BLIND,nh.BL_MASK_HALLU,nh.BL_MASK_STUN,
                      nh.BL_MASK_CONF,nh.BL_MASK_TERMILL,nh.BL_MASK_FOODPOIS,nh.BL_MASK_SLIME,nh.BL_MASK_LEV))
        result.extend(int(marker in msg) for marker in MARKERS)
        for dy,dx in DIR.values():
            for step in (1,2,3):
                yy,xx=y+dy*step,x+dx*step
                if not(0<=yy<g.shape[0] and 1<=xx<g.shape[1]):
                    result.extend((-1,-1,-1,-1,-1,0))
                    continue
                result.extend((*glyph_data(int(g[yy,xx])),self.known.get((yy,xx),0),int((yy,xx) in self.locked)))
        return result

    def chosen(self,o,macro):
        b=o['blstats'];y,x=int(b[1]),int(b[0])
        self.stationary=self.stationary+1 if self.previous_square==(y,x) else 0
        self.previous_square=y,x
        self.previous_moves=[macro,*self.previous_moves[:1]]
        if macro[-1] in DIR:
            dy,dx=DIR[macro[-1]];self.destination=y+dy,x+dx
        else:self.destination=None


class AstralDecisionTree:
    def __init__(self, path=None):
        self.model=json.loads((Path(path) if path else Path(__file__).with_name('court_tree.json')).read_text())
        self.senses=AstralPerception()
        self.current=None
        self.repeat=0
        self.origin=None
        self.finished=False

    def predict(self,features):
        index=0
        while True:
            node=self.model['nodes'][index]
            if len(node)==1:return node[0]
            feature,mark,lower,upper=node
            index=lower if features[feature]<=mark else upper

    def key(self,o):
        b=o['blstats']
        if int(b[12])!=-5 and not self.finished:return None
        msg=self.senses.see(o);y,x=int(b[1]),int(b[0])
        if 'you offer the amulet of yendor to ' in msg:self.finished=True
        if o['misc'][2]:return 32
        if self.finished:return ord('n') if o['misc'][0] else 32
        def find(term):return next((int(l) for l,row in zip(o['inv_letters'],o['inv_strs']) if l and term in bytes(row).lower()),None)
        action=self.current or ''
        if 'what do you want to read' in msg:return find(b'book of the dead') or 27
        if 'what do you want to remove' in msg:return find(b'ring of levitation') or 27
        if 'what do you want to use or apply' in msg:
            return (find(b'uncursed unicorn horn') or find(b'unicorn horn') if action=='cure' else find(b'key')) or 27
        if 'what do you want to sacrifice' in msg:return find(b'named sanctum') or 27
        if 'direction' in msg and '?' in msg and action and action[-1] in DIR:return ord(action[-1])
        if 'unlock it?' in msg or 'pick its lock?' in msg:return ord('y')
        if 'sure you want to pray' in msg:return ord('y')
        if o['misc'][0]:return ord('n')
        if o['misc'][1]:return 27
        if self.repeat and self.origin==(y,x) and int(b[10])>=12:
            self.repeat-=1
            return ord(self.current[-1])
        self.repeat=0
        if (y,x) in self.senses.wrong:return None
        features=self.senses.features(o,self.model['goal'])
        if self.senses.verified==(y,x):
            action='offer'
        elif (y,x) in self.senses.altars and not int(b[25])&(nh.BL_MASK_BLIND|nh.BL_MASK_HALLU):
            action='look'
        else:
            action=self.predict(features)
        if action=='offer' and self.senses.verified!=(y,x):
            return None
        self.senses.chosen(o,action);self.current=action;self.origin=y,x
        if len(action)==1:return ord(action)
        if action=='rest':return ord('.')
        if action=='book':return int(nh.Command.READ)
        if action=='pray':return int(nh.Command.PRAY)
        if action=='wipe':return int(nh.Command.WIPE)
        if action=='land':return int(nh.Command.REMOVE)
        if action=='cure' or action.startswith('unlock'):return int(nh.Command.APPLY)
        if action=='look':return int(nh.Command.LOOK)
        if action=='offer':return int(nh.Command.OFFER)
        if action.startswith('open'):return int(nh.Command.OPEN)
        if action.startswith('kick'):return int(nh.Command.KICK)
        if action.startswith('rush'):
            self.repeat=4
            return ord(action[-1])
        return None
