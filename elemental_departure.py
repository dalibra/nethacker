"""Equip for the Earth entrance and cross each plane using signals observed there."""
import numpy as np
from nle import nethack as nh
from plane_equipment import PlaneDefense, NAMES, MOVES


class ElementalDeparture:
    def __init__(self, style):
        self.options=set(style.split('-'))
        self.phase=None
        self.defense=None
        self.first=None
        self.input=[]
        self.used=set()
        self.tries={}
        self.last_ray=None
        self.last_swing=-100
        self.got_wiz=False
        self.last_enemy=None
        self.empty_tiles=set()

    def issue(self,cmd,*answers):
        self.input=list(answers)
        return int(cmd)

    def key(self,obs):
        b=obs['blstats']; depth,now=int(b[12]),int(b[20]);g=obs['glyphs'];msg=bytes(obs['message']).split(b'\0',1)[0].lower()
        if depth not in (-1,-2,-3,-4,-5):return None
        if self.phase!=depth:
            self.phase=depth
            mode={-1:'rested',-2:'lee',-3:'ember',-4:'bubble',-5:'chapel'}[depth]
            self.defense=PlaneDefense(mode);self.first=now
        if self.last_ray and b'nothing happens' in msg:self.used.add(self.last_ray);self.last_ray=None
        if b'you kill the wizard of yendor' in msg or b'you kill the invisible wizard' in msg:self.got_wiz=True
        if b'thin air' in msg and self.last_enemy:self.empty_tiles.add(self.last_enemy)
        if self.input:
            if obs['misc'][2]:return 32
            hint,ans=self.input.pop(0)
            if hint in msg:return ans
            self.input.clear()
        if self.defense.pending:return self.defense.key(obs)
        if depth!=-1 or any(obs['misc']):return self.defense.key(obs)
        pack=[(int(l),bytes(s).split(b'\0',1)[0].lower()) for l,s in zip(obs['inv_letters'],obs['inv_strs']) if l]
        if not any(b'amulet of yendor' in s for _,s in pack):return None
        def item(word):return next(((l,s) for l,s in pack if word in s),None)
        if 'conflict' in self.options and now<self.first+45:
            ring=item(b'ring of conflict')
            if ring and b'on left' not in ring[1] and b'on right' not in ring[1] and self.tries.get('ring',0)<4:
                self.tries['ring']=self.tries.get('ring',0)+1
                worn=[(l,s) for l,s in pack if b'on left' in s or b'on right' in s]
                if len(worn)>=2:
                    old=next((l for l,s in worn if b'levitation' in s and b'cursed' not in s.split()),None)
                    if old:return self.issue(nh.Command.REMOVE,(b'what do you want',old))
                else:
                    which=ord('r' if any(b'on left' in s for _,s in worn) else 'l')
                    return self.issue(nh.Command.PUTON,(b'what do you want',ring[0]),(b'ring-finger',which))
        nearby=[]
        y,x=int(b[1]),int(b[0])
        for dy,dx,k in MOVES:
            for i in range(1,5):
                p=y+i*dy,x+i*dx
                if not(0<=p[0]<g.shape[0] and 0<=p[1]<g.shape[1]):break
                who=int(g[p]);name=NAMES.get(who)
                if who==nh.GLYPH_INVISIBLE and p not in self.empty_tiles:name='unseen'
                if name:
                    score={'wizard of yendor':0,'unseen':1,'minotaur':2,'elvenking':3,'elf-lord':4}.get(name,7)
                    nearby.append((score,i,name,ord(k),p));break
                if who<=nh.GLYPH_CMAP_OFF+12 and who>=nh.GLYPH_CMAP_OFF:break
        ages=now-self.first;hp,cap=int(b[10]),int(b[11])
        if ages<55 and nearby:
            score,dist,name,direction,point=min(nearby)
            frost=item(b'wand of cold');sleep=item(b'wand of sleep');ray=None
            if 'burst' in self.options and frost and frost[0] not in self.used and (sum(i==1 for _,i,*_ in nearby)>=2 or hp*2<cap):
                self.used.add(frost[0]);return self.issue(nh.Command.APPLY,(b'what do you want',frost[0]),(b'sure you want to break',ord('y')))
            if 'freeze' in self.options and frost and ':0)' not in frost[1].decode() and self.tries.get(frost[0],0)<5:
                ray=frost
            if 'sleep' in self.options and sleep and self.tries.get((name,sleep[0]),0)<2:
                ray=sleep;self.tries[name,sleep[0]]=self.tries.get((name,sleep[0]),0)+1
            if ray and ray[0] not in self.used:
                self.last_ray=ray[0];self.tries[ray[0]]=self.tries.get(ray[0],0)+1
                return self.issue(nh.Command.ZAP,(b'what do you want',ray[0]),(b'direction',direction))
            if score<4 and 'fight' in self.options and dist==1 and hp*4>cap:
                self.last_enemy=point
                blade=item(b'excalibur')
                if blade and b'weapon in hand' not in blade[1]:return self.issue(nh.Command.WIELD,(b'what do you want',blade[0]))
                return direction
            if 'run' in self.options and ages<15 and (hp*3<cap*2 or len(nearby)>1):
                walk=[]
                for dy,dx,k in MOVES:
                    p=y+dy,x+dx
                    if not(0<p[0]<g.shape[0]-1 and 0<p[1]<g.shape[1]-1):continue
                    t=int(g[p])-nh.GLYPH_CMAP_OFF
                    if t not in (19,20,21,22,23,24,58):continue
                    closest=min(max(abs(p[0]-v[4][0]),abs(p[1]-v[4][1])) for v in nearby)
                    walk.append((-closest,self.tries.get(p,0),p[1],ord(k),p))
                if walk:
                    _,_,_,key,p=min(walk);self.tries[p]=self.tries.get(p,0)+1;return key
        if ages<30 and 'tunnel' in self.options:
            self.defense.earth.observe(obs,msg)
            amu=item(b'amulet of yendor')
            if amu and b'being worn' not in amu[1]:return self.issue(nh.Command.PUTON,(b'what do you want',amu[0]))
            self.defense.earth.minotaur_dead=True
            step=self.defense.earth.key(obs,pack,self.defense.command)
            if step is not None:return step
        return self.defense.key(obs)
