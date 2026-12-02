"""Use an ordinary Elbereth engraving and leave a visible stinking cloud during the homeward trip."""
import numpy as np
from nle import nethack as nh

from .endgame import inventory,position,text
from .postquest_sanctum import petrifier
from .tower_route import DIRECTIONS,distance


O=nh.GLYPH_CMAP_OFF
NAMES={i:nh.permonst(i).mname.lower() for i in range(nh.NUMMONS)}
HUMAN={i for i,name in NAMES.items() if nh.permonst(i).mlet==nh.permonst(next(m for m,n in NAMES.items() if n=='human')).mlet}
IMMUNE=HUMAN|{i for i,n in NAMES.items() if n in ('minotaur','angel','archon','couatl','aleax','ki-rin','death','famine','pestilence')}
HIGH={i for i,n in NAMES.items() if any(s in n for s in ('minotaur','wizard of yendor','owlbear','giant','balrog','jabberwock','flayer','vortex','lich','slime','troll','dragon','barbed devil'))}


class HomeShelter:
    def __init__(self,style):
        self.style=style;self.prompts=[];self.engraving=None;self.letters=[]
        self.written={};self.health=None;self.last_music=-100;self.last_ray=-100
        self.ray=None;self.empty=set();self.used=set();self.once=-1000;self.last_gas=-100

    def queue(self,key,*responses):
        self.prompts=list(responses);return int(key)

    def key(self,obs,field):
        level,pos=position(obs);b=obs['blstats'];g=obs['glyphs'];msg=text(obs['message']).lower();now=int(b[20])
        if level[0]!=0 or int(b[12])<=0:return None
        if self.ray and 'nothing happens' in msg:self.empty.add(self.ray);self.ray=None
        if self.engraving:
            if obs['misc'][2]:return 32
            if self.engraving=='tool' and 'what do you want to write with' in msg:
                self.engraving='text';return ord('-')
            if self.engraving=='text' and 'add to' in msg:return ord('n')
            if self.engraving=='text' and any(w in msg for w in ('what do you want to write','what do you want to engrave','what do you want to scribble')):
                if self.letters:return self.letters.pop(0)
                self.engraving=None;self.written[level,pos]=now;return 13
            self.engraving=None
        if self.prompts:
            if obs['misc'][2]:return 32
            want,key=self.prompts.pop(0)
            if any(w in msg for w in want):return key
            self.prompts.clear()
        if any(obs['misc']):return None
        gear=inventory(obs)
        if not any('amulet of yendor' in s for _,s in gear):return None
        if np.any((g>=nh.GLYPH_SWALLOW_OFF)&(g<nh.GLYPH_WARNING_OFF)):return None
        if any(w in msg for w in ('burning your lungs','cough and spit blood','eyes sting','poisonous cloud')):self.last_gas=now
        others=[]
        for p in np.argwhere((g<nh.NUMMONS)|(g==nh.GLYPH_INVIS_OFF)):
            p=tuple(map(int,p))
            if p!=pos and distance(p,pos)<=6:others.append((p,int(g[p])))
        nearby=[(p,m) for p,m in others if distance(pos,p)<=2]
        near=[(p,m) for p,m in nearby if distance(pos,p)==1]
        if now-self.last_gas<3 or int(g[pos])==O+77:
            y,x=pos;candidates=[];memo=field.observed_trail.terrain.get(level)
            gas=[tuple(map(int,p)) for p in np.argwhere(g==O+77) if distance(pos,p)<=7]
            for (dy,dx),s in DIRECTIONS.items():
                p=y+dy,x+dx
                if not(0<=p[0]<g.shape[0] and 0<p[1]<g.shape[1]):continue
                code=(int(memo[p]) if memo is not None else int(g[p]))-O
                if int(g[p])==O+77 or code not in (12,13,14,19,20,21,22,23,24,25,26,27,28,29,30,31,33):continue
                if any(t==p for t,_ in others):continue
                score=min((distance(p,q) for q in gas),default=0)+min((distance(p,q) for q,_ in others),default=3)
                candidates.append((score,s))
            if candidates:return ord(max(candidates)[1])
        blade=next(((l,s) for l,s in gear if 'excalibur' in s),None)
        if near and blade and 'weapon in hand' not in blade[1] and not any(petrifier(s) and 'weapon in hand' in s for _,s in gear):
            return self.queue(nh.Command.WIELD,(('what do you want',),blade[0]))
        if self.style in ('ray','mystery','music') and now-self.last_ray>=(2 if self.style=='mystery' else 4):
            targets=[]
            for p,m in others:
                dy,dx=p[0]-pos[0],p[1]-pos[1];d=distance(pos,p)
                if m not in HIGH and m!=nh.GLYPH_INVIS_OFF or dy and dx and abs(dy)!=abs(dx):continue
                direction=(int(np.sign(dy)),int(np.sign(dx)))
                if any((pos[0]+direction[0]*j,pos[1]+direction[1]*j) in {r for r,_ in others} for j in range(1,d)):continue
                targets.append((0 if m in HIGH else 1,d,ord(DIRECTIONS[direction])))
            if targets:
                if self.style=='mystery':
                    w=next((l for l,s in gear if 'wand' in s and 'wand of ' not in s and l not in self.empty and l not in self.used),None)
                else:w=None
                w=w or next((l for word in ('wand of death','wand of cold','wand of sleep','wand of lightning') for l,s in gear if word in s and ':0)' not in s and l not in self.empty),None)
                if w:
                    self.ray=w;self.last_ray=now;self.used.add(w)
                    return self.queue(nh.Command.ZAP,(('what do you want',),w),(('direction',),min(targets)[2]))
        if self.style in ('music','mystery') and now-self.last_music>=7 and near:
            horn=next((l for l,s in gear if 'bugle' in s or 'tooled horn' in s),None)
            if horn:
                self.last_music=now;return self.queue(nh.Command.APPLY,(('what do you want',),horn),(('improvise',),ord('y')))
        if self.style in ('ward','ray','mystery','shelter') and near and all(m not in IMMUNE for _,m in near):
            hp,cap=int(b[10]),int(b[11])
            if len(near)>1 or hp*4<cap*3 or any(m in HIGH for _,m in near):
                if self.written.get((level,pos),-100)<now-(9 if self.style=='shelter' else 22):
                    self.engraving='tool';self.letters=list(map(ord,'Elbereth'))
                    return int(nh.Command.ENGRAVE)
                if hp*3<cap*2 and self.written.get((level,pos),-100)>=now-8:
                    return int(nh.Command.SEARCH)
        return None
