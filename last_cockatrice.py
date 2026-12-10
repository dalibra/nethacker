"""Collect a freshly witnessed petrifying corpse and keep it available for the first plane."""
import re
import numpy as np
from nle import nethack as nh

MOVES=((-1,0,'k'),(0,-1,'h'),(0,1,'l'),(1,0,'j'),(-1,-1,'y'),(-1,1,'u'),(1,-1,'b'),(1,1,'n'))
NAMES={i:nh.permonst(i).mname.lower() for i in range(nh.NUMMONS)}
BIRDS=tuple(i for i,s in NAMES.items() if s in ('cockatrice','chickatrice'))
BODIES=tuple(nh.GLYPH_BODY_OFF+i for i in BIRDS)
IMMUNE={i for i in NAMES if nh.permonst(i).mresists&0x80}


def petrifier(name):
    return 'corpse' in name and ('cockatrice' in name or 'chickatrice' in name)


class LastCockatrice:
    def __init__(self,style):
        self.options=set(style.split('-'));self.replies=[];self.remains={};self.bird={};self.attempt={};self.menu=False;self.confirm=False;self.empty={};self.last=None

    def cmd(self,command,*answers):
        self.replies=list(answers);return int(command)

    def key(self,obs,field):
        b=obs['blstats'];floor=tuple(map(int,b[23:25]));depth=int(b[12]);now=int(b[20]);g=obs['glyphs'];y,x=int(b[1]),int(b[0]);pos=y,x
        if not (floor[0]==0 and 1<=floor[1]<=14 or depth<0):return None
        msg=bytes(obs['message']).split(b'\0',1)[0].decode('latin1').lower()
        if 'really attack' in msg and self.last:
            self.empty[floor,self.last]=now+6;return ord('n')
        if self.last and 'thin air' in msg:self.empty[floor,self.last]=now+2
        if self.replies:
            if obs['misc'][2]:return 32
            hint,ans=self.replies.pop(0)
            if hint in msg:return ans
            self.replies.clear()
        gear=[(int(l),bytes(s).split(b'\0',1)[0].decode('latin1').lower())for l,s in zip(obs['inv_letters'],obs['inv_strs']) if l]
        if not any('amulet of yendor' in s for _,s in gear):return None
        body=next(((l,s)for l,s in gear if petrifier(s)),None)
        if self.menu:
            rows=[bytes(r).decode('latin1').strip() for r in obs['tty_chars']]
            for row in rows:
                m=re.search(r'(?:^|\s)([A-Za-z])\s+([-+])\s+(.+)',row)
                if m and petrifier(m[3].lower()):
                    if m[2]=='-' and not self.confirm:self.confirm=True;return ord(m[1])
                    self.menu=self.confirm=False;return 13
            if 'pick up what' in msg or any('pick up what' in s.lower() for s in rows):
                self.menu=False;return 27
            if obs['misc'][2]:return 32
            self.menu=False
        if any(obs['misc']):return None
        if int(b[25])&(nh.BL_MASK_HALLU|nh.BL_MASK_STONE|nh.BL_MASK_SLIME):return None
        gloves=next(((l,s)for l,s in gear if 'gloves' in s or 'gauntlets' in s),None)
        if not gloves:return None
        if 'being worn' not in gloves[1]:return self.cmd(nh.Command.WEAR,('what do you want',gloves[0]))
        if body:
            nearby=[]
            for dy,dx,k in MOVES:
                q=y+dy,x+dx
                if not(0<=q[0]<g.shape[0] and 0<=q[1]<g.shape[1]):continue
                who=int(g[q]);name=NAMES.get(who)
                if who==nh.GLYPH_INVISIBLE:name='unseen'
                if not name or who in IMMUNE or self.empty.get((floor,q),-1)>now:continue
                priority={'wizard of yendor':0,'unseen':1,'minotaur':2,'elvenking':3,'elf-lord':4,'air elemental':3}.get(name,7)
                nearby.append((priority,ord(k),q))
            if 'weapon in hand' not in body[1] and (depth<0 or ('start' in self.options and floor[1]==1) or ('armed' in self.options and nearby)):
                return self.cmd(nh.Command.WIELD,('what do you want',body[0]))
            if nearby and 'weapon in hand' in body[1] and (depth<0 or 'armed' in self.options):
                _,key,self.last=min(nearby);return key
            return None
        for q in np.argwhere(np.isin(g,BIRDS)):
            q=tuple(map(int,q));self.bird[floor,q]=now
        for q in np.argwhere(np.isin(g,BODIES)):
            q=tuple(map(int,q));self.remains[floor,q]=now
        options=[]
        for (f,q),when in self.remains.items():
            if f==floor and now-when<45 and self.attempt.get((f,q),0)<8:options.append((0,q))
        for (f,q),when in self.bird.items():
            if f==floor and int(g[q]) in BIRDS and now-when<3:options.append((1,q))
        if not options:return None
        kind,goal=min(options,key=lambda o:(o[0],max(abs(y-o[1][0]),abs(x-o[1][1]))))
        if pos==goal and kind==0:
            if int(b[25])&nh.BL_MASK_LEV:
                lev=next((k for k,s in gear if 'levitation' in s and ('on left' in s or 'on right' in s or 'being worn' in s)),None)
                if lev:return self.cmd(nh.Command.REMOVE,('what do you want',lev))
            self.attempt[floor,goal]=self.attempt.get((floor,goal),0)+1
            self.menu=True;self.confirm=False;return int(nh.Command.PICKUP)
        span=max(abs(y-goal[0]),abs(x-goal[1]))
        if span>9:return None
        if kind==1 and span<=2:
            sword=next(((k,s)for k,s in gear if 'excalibur' in s),None)
            if sword and 'weapon in hand' not in sword[1]:return self.cmd(nh.Command.WIELD,('what do you want',sword[0]))
        dirs=[]
        for dy,dx,ch in MOVES:
            q=y+dy,x+dx
            if not(0<=q[0]<g.shape[0] and 0<=q[1]<g.shape[1]):continue
            v=int(g[q]);gap=max(abs(q[0]-goal[0]),abs(q[1]-goal[1]));
            if gap>=span or q!=goal and not nh.GLYPH_CMAP_OFF+12<=v<=nh.GLYPH_CMAP_OFF+33:continue
            dirs.append((gap, abs(q[0]-goal[0])+abs(q[1]-goal[1]),ord(ch)))
        return min(dirs)[2] if dirs else None
