"""Look for the lawful high altar, using cover and nearby doors to get past the Astral courts."""
from heapq import heappop, heappush
import numpy as np
from nle import nethack as nh
from scipy.ndimage import maximum_filter, convolve

from air_navigation import DIRECTIONS


STYLES=('chancel','trumpet','nave','chapel','stride','shield','hymn','sprint','vestry','watch')
O=nh.GLYPH_CMAP_OFF
RIDERS={i for i in range(nh.NUMMONS) if nh.permonst(i).mname in ('Death','Famine','Pestilence')}


class TemplePath:
    def __init__(self,style):
        from nhbot.field_wizard.astral_finish import AstralOffering
        self.offering=AstralOffering()
        self.style=style
        self.astral_targets=[]
        self.altar_bad=set()
        self.amulet_marked=False
        self.music=-100
        self.prayer=-2000
        self.block={}
        self.plan=None
        self.motion=None
        self.door=None
        self.locked=set()
        self.rest=None

    def prepare(self,obs,msg):
        from nhbot.field_wizard.tower_layout import LAYOUT
        b,g=obs['blstats'],obs['glyphs']
        y,x,now=int(b[1]),int(b[0]),int(b[20])
        if not self.astral_targets:
            self.terrain=np.zeros(g.shape,dtype=np.int16)
            self.visits=np.zeros(g.shape,dtype=np.int16)
            rows=LAYOUT['astral']
            offset=x-(29 if x<g.shape[1]//2 else 45)
            flip=y<g.shape[0]//2
            top=y-(len(rows)-16 if flip else 15)
            for a,row in enumerate(rows):
                yy=top+((len(rows)-1-a) if flip else a)
                for c,ch in enumerate(row):
                    xx=offset+c
                    if 0<=yy<g.shape[0] and 1<=xx<g.shape[1] and ch in '.+':
                        self.terrain[yy,xx]=O+(15 if ch=='+' else 19)
            self.astral_targets=[(top+(len(rows)-1-ay if flip else ay),offset+ax)
                                 for ay,ax in ((9,7),(5,37),(9,67))]
            self.entrance=(y,x)
        known=(g>O)&(g<=O+64)
        if not int(b[25])&nh.BL_MASK_HALLU:
            self.terrain[known]=g[known]
            for p in np.argwhere(g==O+27):
                p=tuple(map(int,p))
                if p not in self.astral_targets:
                    self.astral_targets.append(p)
        if self.terrain[y,x]<O+12:
            self.terrain[y,x]=O+19
        if self.rest!=(now,y,x):
            self.visits[y,x]+=1
            self.rest=now,y,x
        if self.door and (b'succeed in unlocking' in msg or b'door opens' in msg):
            self.locked.discard(self.door)
        if self.door and b'lock it?' in msg and b'unlock it?' not in msg:
            self.locked.discard(self.door)
            return ord('n')
        if self.door and b'locked' in msg and b'unlock' not in msg:
            self.locked.add(self.door)
        if self.motion and b'really attack' in msg:
            self.block[self.motion]=now+20
            return ord('n')
        # Only the real Amulet was named at the Sanctum; the offering helper
        # checks the actual high altar's alignment using a cost-free look.
        self.amulet_marked=b'named sanctum' in obs['inv_strs'].tobytes().lower()
        return self.offering.key(obs,self)

    def best_step(self,obs,enemies):
        b=obs['blstats']
        y,x,now=int(b[1]),int(b[0]),int(b[20])
        ter=self.terrain
        passable=(ter>=O+12)&(ter<=O+31)
        passable&=(ter!=O+17)&(ter!=O+18)
        for p,limit in self.block.items():
            if now<limit:
                passable[p]=False
        door=(ter>=O+13)&(ter<=O+16)
        count=convolve(enemies.astype(float),np.ones((3,3)),mode='constant')
        rider=maximum_filter(np.isin(obs['glyphs'],list(RIDERS)),size=5)
        tight=self.style in ('chancel','shield','watch','vestry')
        penalty=1.+np.minimum(self.visits,8)*.12+enemies*(10. if tight else 5.)+rider*(13. if tight else 5.)
        penalty+=np.minimum(count,4)*(1.6 if tight else .65)
        penalty+=((ter==O+15)|(ter==O+16))*1.3
        # Penalize the next step into a pack more strongly than a square which
        # is several turns away. The monsters can move before we reach it.
        penalty[max(0,y-1):y+2,max(0,x-1):x+2]+=3.*count[max(0,y-1):y+2,max(0,x-1):x+2]
        goals={p:i for i,p in enumerate(self.astral_targets) if p not in self.altar_bad}
        court = 'near'
        if goals and court != 'near':
            preferred = {'right': 2, 'middle': 1, 'left': 0}[court]
            if self.astral_targets[preferred] in goals:
                goals = {self.astral_targets[preferred]: preferred}
        if not goals:
            return None
        dist={(y,x):0.}
        fringe=[(0.,(y,x),'')]
        first_choice=None
        while fringe:
            d,p,first=heappop(fringe)
            if dist.get(p)!=d:
                continue
            if p in goals and first:
                bias=0.
                if self.style in ('nave','hymn'):
                    bias=12. if goals[p]!=1 else 0.
                if self.style in ('chapel','vestry'):
                    bias=12. if goals[p]==1 else 0.
                rank=d+bias
                if first_choice is None or rank<first_choice[0]:
                    first_choice=(rank,first)
            if first_choice and d>=first_choice[0]:
                break
            py,px=p
            for dy,dx,key in DIRECTIONS:
                n=py+dy,px+dx
                ny,nx=n
                if not (0<=ny<ter.shape[0] and 1<=nx<ter.shape[1] and passable[n]):
                    continue
                if dy and dx and (door[p] or door[n] or (not passable[ny,px] and not passable[py,nx])):
                    continue
                cost=d+penalty[n]+.025*(dy!=0 and dx!=0)
                if cost<dist.get(n,float('inf')):
                    dist[n]=cost
                    heappush(fringe,(cost,n,first or key))
        return first_choice[1] if first_choice else None

    def key(self,obs,gear,command):
        b,g=obs['blstats'],obs['glyphs']
        y,x,now=int(b[1]),int(b[0]),int(b[20])
        hp,cap=int(b[10]),int(b[11])
        enemies=((g>=0)&(g<nh.NUMMONS))|(g==nh.GLYPH_INVISIBLE)
        enemies[y,x]=False
        local=enemies[max(0,y-1):y+2,max(0,x-1):x+2]
        instrument=next((l for l,s in gear if b'bugle' in s or b'tooled horn' in s),None)
        def play():
            self.music=now
            return command(nh.Command.APPLY,((b'what do you want',),instrument),((b'improvise',),ord('y')))
        if hp*2<cap:
            potion=next((l for l,s in gear if b'potion' in s and b'healing' in s),None)
            if potion:
                return command(nh.Command.QUAFF,((b'what do you want',),potion))
        if hp*7<=cap and now-self.prayer>900:
            self.prayer=now
            return command(nh.Command.PRAY,((b'sure you want to pray',),ord('y')))
        key=self.best_step(obs,enemies)
        if key:
            dy,dx=next((dy,dx) for dy,dx,k in DIRECTIONS if k==key)
            dest=y+dy,x+dx
        else:
            dest=None
        r=3 if self.style in ('trumpet','hymn','shield','vestry') else 2
        near=enemies[max(0,y-r):y+r+1,max(0,x-r):x+r+1].any()
        interval={'chancel':3,'trumpet':2,'nave':4,'chapel':4,'stride':5,
                  'shield':2,'hymn':3,'sprint':7,'vestry':3,'watch':4}[self.style]
        # Take an open escape route rather than spending another turn beside
        # several adjacent Angels. A blocked passage often needs a bugle first.
        exposed=local.sum()
        onward=99
        if dest:
            ny,nx=dest
            onward=enemies[max(0,ny-1):ny+2,max(0,nx-1):nx+2].sum()
        if (instrument and near and now-self.music>=interval and
                (self.style not in ('sprint','stride','watch') or exposed<=onward or self.music<0)):
            return play()
        if not dest:
            return play() if instrument and near else None
        if hp*2<cap and not near and self.style in ('shield','watch','chancel'):
            return ord('.')
        self.motion=dest
        if self.terrain[dest] in (O+15,O+16):
            self.door=dest
            if dest in self.locked:
                unlock=next((l for l,s in gear if b'key' in s or b'lock pick' in s),None)
                if unlock and self.style not in ('sprint','trumpet','chapel'):
                    return command(nh.Command.APPLY,((b'what do you want',),unlock),
                                   ((b'direction',),ord(key)),((b'unlock',b'pick'),ord('y')))
                return command(nh.Command.KICK,((b'direction',),ord(key)))
            return command(nh.Command.OPEN,((b'direction',),ord(key)))
        attempt=((y,x),dest,now)
        if self.plan==attempt:
            self.block[dest]=now+6
            self.plan=None
            return ord('s')
        self.plan=attempt
        return ord(key)
