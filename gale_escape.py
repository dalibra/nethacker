"""Cross the air by recoil or levitation, using a charged bell and critical-health prayer to survive engulfing."""
import numpy as np
from nle import nethack as nh
from air_navigation import AirNavigation, DIRECTIONS, OPPOSITE
from plane_equipment import NAMES, STONE_PROOF


class GaleEscape:
    def __init__(self,style):
        self.parts=set(style.split('-'));self.air=AirNavigation('lee');self.pending=[];self.first=None;self.last_prayer=-3000;self.tries={};self.bell=False;self.unknown=None;self.empty=set();self.stone=None;self.ignore=set();self.last_heal=-100;self.bounce=0;self.had_bell=False

    def issue(self,key,*replies):self.pending=list(replies);return int(key)

    def key(self,obs):
        b=obs['blstats'];depth=int(b[12]);now=int(b[20]);flags=int(b[25]);x,y=map(int,b[:2]);raw=bytes(obs['message']).split(b'\0',1)[0].lower();g=obs['glyphs']
        if depth!=-2:return None
        self.air.observe(obs,raw)
        if self.first is None:self.first=now,x,y
        if self.unknown and b'nothing happens' in raw:self.empty.add(self.unknown);self.unknown=None
        if self.stone and b'really attack' in raw:self.ignore.add(self.stone);return ord('n')
        if self.pending:
            if obs['misc'][2]:return 32
            hint,ans=self.pending.pop(0)
            if hint in raw:return ans
            self.pending.clear()
        if any(obs['misc']):return None
        pack=[(int(l),bytes(s).split(b'\0',1)[0].lower())for l,s in zip(obs['inv_letters'],obs['inv_strs']) if l]
        if not any(b'amulet of yendor' in s for _,s in pack):return None
        def find(name):return next(((l,s)for l,s in pack if name in s),None)
        hp,maxhp=map(int,b[10:12]);lev=bool(flags&(nh.BL_MASK_LEV|nh.BL_MASK_FLY));swallow=((g>=nh.GLYPH_SWALLOW_OFF)&(g<nh.GLYPH_WARNING_OFF)).any()
        enemies=((g>=0)&(g<nh.NUMMONS))|(g==nh.GLYPH_INVISIBLE);enemies[y,x]=False
        if hp*7<=maxhp and now-self.last_prayer>950:
            self.last_prayer=now;return self.issue(nh.Command.PRAY,(b'sure you want to pray',ord('y')))
        if 'lev' in self.parts and not lev:
            ring=find(b'ring of levitation');worn=[(k,s)for k,s in pack if b'on right hand' in s or b'on left hand' in s]
            if ring and len(worn)>=2 and self.tries.get('ring',0)<2:
                old=next((k for k,s in worn if b'conflict' in s),None)
                if old:self.tries['ring']=self.tries.get('ring',0)+1;return self.issue(nh.Command.REMOVE,(b'what do you want',old))
            if ring and len(worn)<2 and self.tries.get('lev',0)<3:
                self.tries['lev']=self.tries.get('lev',0)+1;return self.issue(nh.Command.PUTON,(b'what do you want',ring[0]),(b'ring-finger',ord('r' if any(b'on left' in s for _,s in worn) else 'l')))
        if swallow and 'bell' in self.parts and not self.bell:
            bell=find(b'bell of opening')
            if bell and b':0)' not in bell[1]:self.bell=True;return self.issue(nh.Command.APPLY,(b'what do you want',bell[0]))
        if swallow and 'ray' in self.parts:
            wand=next(((k,s)for k,s in pack if b'wand' in s and b'wand of' not in s and b':0)' not in s and k not in self.empty),None)
            if wand and self.tries.get(wand[0],0)<3:
                self.unknown=wand[0];self.tries[wand[0]]=self.tries.get(wand[0],0)+1;return self.issue(nh.Command.ZAP,(b'what do you want',wand[0]),(b'direction',ord('h')))
        if swallow:
            sword=find(b'excalibur')
            if sword and b'weapon in hand' not in sword[1]:return self.issue(nh.Command.WIELD,(b'what do you want',sword[0]))
            return ord('h')
        horn=next(((k,s)for k,s in pack if b'uncursed unicorn horn' in s),None)
        if horn and flags&(nh.BL_MASK_BLIND|nh.BL_MASK_CONF|nh.BL_MASK_HALLU) and now-self.last_heal>4 and 'cure' in self.parts:
            self.last_heal=now;return self.issue(nh.Command.APPLY,(b'what do you want',horn[0]))
        body=next(((k,s)for k,s in pack if b'corpse' in s and (b'cockatrice' in s or b'chickatrice' in s)),None)
        for dy,dx,k in DIRECTIONS:
            ny,nx=y+dy,x+dx
            if not (0<=ny<g.shape[0] and 0<nx<g.shape[1]):continue
            v=int(g[ny,nx]);name=NAMES.get(v)
            if body and name in ('wizard of yendor','arch-lich','purple worm','red dragon') and (ny,nx) not in self.ignore:
                if b'weapon in hand' not in body[1]:return self.issue(nh.Command.WIELD,(b'what do you want',body[0]))
                self.stone=ny,nx;return ord(k)
        if self.air.portal or self.air.heat.samples or x>=56:
            key=self.air.move(obs,enemies.copy())
        else:
            dest=17 if 'south' in self.parts else 3 if 'north' in self.parts else 10
            choices=[]
            for dy,dx,k in DIRECTIONS:
                ny,nx=y+dy,x+dx
                if not(0<=ny<=20 and 1<=nx<=78):continue
                if 'rush' in self.parts and dx<=0:continue
                near=enemies[max(0,ny-1):ny+2,max(0,nx-1):nx+2].sum();cur_case=(int(g[ny,nx])==nh.GLYPH_CMAP_OFF+40)
                val=-7*dx+(.95 if 'rush' in self.parts else 2.4)*abs(ny-dest)+(2 if 'rush' in self.parts else 5)*near+20*enemies[ny,nx]+cur_case*4+min(4,self.air.heat.visits[ny,nx])
                choices.append((val,abs(ny-dest),k))
            key=min(choices)[2] if choices else None
        if not key:return None
        if not lev:
            money=find(b'gold piece')
            if money and (b'quiver' in money[1] or b'at the ready' in money[1]):return self.issue(nh.Command.FIRE,(b'direction',ord(OPPOSITE[key])))
            if money:return self.issue(nh.Command.QUIVER,(b'what do you want to ready',money[0]))
        return ord(key)
