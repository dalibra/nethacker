"""Search the exit region of the air plane using heat readings and a patrol across its quadrants."""
import numpy as np
from nle import nethack as nh
from air_navigation import OPPOSITE,DIRECTIONS,AirNavigation
from plane_equipment import NAMES


class SkySearch:
    def __init__(self,style):
        tag,mode,attack,patrol=style.split(':');self.target=tag;self.mode=mode;self.attack=attack;self.patrol=patrol;self.air=AirNavigation('lee');self.pending=[];self.last_pray=-2000;self.bell=False;self.skip=set();self.last=None;self.start=None;self.tries=0;self.horn=-99;self.progress={};self.seen=set();self.facing=None

    def issue(self,key,*replies):self.pending=list(replies);return int(key)

    def key(self,o):
        b=o['blstats'];depth=int(b[12]);y,x=int(b[1]),int(b[0]);now=int(b[20]);flags=int(b[25]);g=o['glyphs'];msg=bytes(o['message']).split(b'\0',1)[0].lower()
        if depth!=-2:return None
        self.air.observe(o,msg)
        if self.start is None:self.start=(y,x),now
        if self.facing and b'bumping into' in msg:self.skip.add(self.facing)
        if self.pending:
            if o['misc'][2]:return 32
            hint,ans=self.pending.pop(0)
            if hint in msg:return ans
            self.pending.clear()
        if any(o['misc']):return None
        gear=[(int(l),bytes(s).split(b'\0',1)[0].lower())for l,s in zip(o['inv_letters'],o['inv_strs']) if l]
        if not any(b'amulet of yendor' in s for _,s in gear):return None
        def find(w):return next(((l,s)for l,s in gear if w in s),None)
        lev=bool(flags&(nh.BL_MASK_LEV|nh.BL_MASK_FLY));swallow=((g>=nh.GLYPH_SWALLOW_OFF)&(g<nh.GLYPH_WARNING_OFF)).any()
        if self.mode=='foot' and not lev and self.tries<4:
            ring=find(b'ring of levitation');slots=[(k,s)for k,s in gear if b'on right hand' in s or b'on left hand' in s];old=next((k for k,s in slots if b'conflict' in s),None)
            if ring and len(slots)>=2 and old:self.tries+=1;return self.issue(nh.Command.REMOVE,(b'what do you want',old))
            if ring and len(slots)<2:self.tries+=1;return self.issue(nh.Command.PUTON,(b'what do you want',ring[0]),(b'ring-finger',ord('r' if any(b'on left' in s for _,s in slots) else 'l')))
        if swallow and self.attack=='bell' and not self.bell:
            bell=find(b'bell of opening')
            if bell and b':0)' not in bell[1]:self.bell=True;return self.issue(nh.Command.APPLY,(b'what do you want',bell[0]))
        if swallow:
            sword=find(b'excalibur')
            if sword and b'weapon in hand' not in sword[1]:return self.issue(nh.Command.WIELD,(b'what do you want',sword[0]))
            return ord('h')
        if self.attack=='heal' and int(b[10])*7<=int(b[11]) and now-self.last_pray>1200:
            self.last_pray=now;return self.issue(nh.Command.PRAY,(b'sure you want to pray',ord('y')))
        horn=next(((k,s)for k,s in gear if b'uncursed unicorn horn' in s),None)
        if flags&(nh.BL_MASK_BLIND|nh.BL_MASK_CONF) and horn and 'cure' in self.patrol and now-self.horn>3:
            self.horn=now;return self.issue(nh.Command.APPLY,(b'what do you want',horn[0]))
        if 'rest' in self.patrol and int(b[10])*4<int(b[11])*3 and int(b[21])<=2:
            nearby=((g[max(0,y-2):y+3,max(0,x-2):x+3]<nh.NUMMONS).sum()-1)
            if nearby==0:return ord('.')
        self.seen.add((y,x));self.progress[y,x]=self.progress.get((y,x),0)+1
        cost=self.air.heat;possible=cost.possible.copy();possible[:,:57]=False;possible[:,79:]=False;possible[:1]=False;possible[20:]=False
        if self.air.portal:goal=self.air.portal
        else:
            pts=np.argwhere(possible)
            if not len(pts):return None
            ay,ax={'nw':(5,61),'ne':(5,72),'south':(16,66),'center':(10,67),'north':(3,68),'sw':(16,61),'se':(16,73),'west':(10,58),'east':(10,75),'high_east':(2,76),'high_west':(2,59),'low_east':(18,76),'low_west':(18,59),'center_east':(10,77),'center_west':(10,58)}[self.target]
            if self.air.heat.samples:
                cy,cx=pts.mean(axis=0);ay,ax=(ay+3*cy)/4,(ax+3*cx)/4
            score=1.6*abs(pts[:,0]-ay)+abs(pts[:,1]-ax)+.21*np.maximum(abs(pts[:,0]-y),abs(pts[:,1]-x));goal=tuple(map(int,pts[int(score.argmin())]))
        enemies=((g>=0)&(g<nh.NUMMONS))|(g==nh.GLYPH_INVISIBLE);enemies[y,x]=False;choices=[];self.facing=None
        for dy,dx,k in DIRECTIONS:
            q=y+dy,x+dx
            if not(0<=q[0]<=20 and 1<=q[1]<=78):continue
            far=max(abs(goal[0]-q[0]),abs(goal[1]-q[1]));taxicab=abs(goal[0]-q[0])+abs(goal[1]-q[1]);threat=int(enemies[q]);adj=int(enemies[max(0,q[0]-1):q[0]+2,max(0,q[1]-1):q[1]+2].sum());danger=int(int(g[q])==nh.GLYPH_CMAP_OFF+40);rev=q==self.last
            v=3.6*far+taxicab+20*threat+(1.6 if 'evade' in self.patrol else .1)*adj+2*danger+3*(q in self.skip)+min(self.progress.get(q,0),6)*1.6+rev
            choices.append((v,far,taxicab,k,q))
        if not choices:return None
        _,_,_,k,q=min(choices);self.facing=q;self.last=y,x
        if lev:return ord(k)
        money=find(b'gold piece')
        if money and (b'quiver' in money[1] or b'at the ready' in money[1]):return self.issue(nh.Command.FIRE,(b'direction',ord(OPPOSITE[k])))
        if money:return self.issue(nh.Command.QUIVER,(b'what do you want to ready',money[0]))
        return ord(k)
