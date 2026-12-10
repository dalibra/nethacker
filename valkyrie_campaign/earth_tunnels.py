"""Find a route through rock to cells allowed by the Amulet's heat readings."""
from heapq import heappop, heappush
import re
import numpy as np
from nle import nethack as nh


MOVES=((-1,0,'k'),(0,-1,'h'),(0,1,'l'),(1,0,'j'),(-1,-1,'y'),(-1,1,'u'),(1,-1,'b'),(1,1,'n'))
O=nh.GLYPH_CMAP_OFF


class EarthTunnels:
    def __init__(self, style):
        self.style=style
        self.start=None
        self.samples={}
        self.visited=set()
        self.floor=set()
        self.rock=set()
        self.blocked=set()
        self.last_move=None
        self.empty=set()
        self.zapping=None
        self.last_ray=None
        self.known_portal=None
        self.hard=set()
        self.digging=None
        self.minotaur_dead=False
        self.stalled=0

    def observe(self, obs, msg):
        b=obs['blstats']; x,y=map(int,b[:2]); pos=(y,x); now=int(b[20])
        if self.start is None:
            self.start=pos,now
        self.visited.add(pos)
        self.floor.add(pos)
        g=obs['glyphs']
        if not int(b[25]) & nh.BL_MASK_HALLU:
            visible=set(map(tuple,np.argwhere(((g>=O+12)&(g<=O+31))|((g>O+37)&(g<=O+63))|((g>=nh.GLYPH_OBJ_OFF)&(g<O)))))
            self.floor.update(visible)
            self.rock.difference_update(visible)
            glyphs=np.argwhere(g==O+58)
            if len(glyphs):
                self.known_portal=tuple(map(int,glyphs[0]))
        heat=re.search(rb'amulet of yendor[^.!?]*? feels? (hot|very warm|warm)[.!]',msg)
        if heat:
            self.samples[pos,heat[1]]={'hot':(0,9),'very warm':(9,64),'warm':(64,144)}[heat[1].decode()]
        if b'minotaur' in msg and any(k in msg for k in (b'you kill',b'turns to stone',b' dies')):
            self.minotaur_dead=True
        if self.zapping and b'nothing happens' in msg:
            self.empty.add(self.zapping)
            self.zapping=None
        if self.digging and any(k in msg for k in (b'too hard to dig',b'undiggable',b'glows then fades')):
            self.hard.add(self.digging)
            self.digging=None
        if self.digging and b'cutting away some rock' in msg:
            self.floor.add(self.digging)
            self.rock.discard(self.digging)
            self.digging=None
        if self.last_move is not None:
            old,q,when=self.last_move
            if old==pos and b'solid stone' in msg:
                self.rock.add(q)
                self.floor.discard(q)
            if old==pos and any(w in msg for w in (b'too much to get through',b'cannot squeeze',b"won't fit",b"won't roll",b'behind the boulder',b'really attack')):
                self.blocked.add((old,q))
            if old!=pos or now>when+2:
                self.last_move=None

    def next_square(self,obs):
        b=obs['blstats']; pos=(int(b[1]),int(b[0])); height,width=obs['glyphs'].shape
        yy,xx=np.indices((height,width))
        # Use only the playable interior, making no assumptions about the generated portal.
        area=(xx>=2)&(xx<width-1)&(yy>=1)&(yy<height-1)
        possible=area.copy()
        if self.known_portal:
            possible[:]=False
            possible[self.known_portal]=True
        elif self.samples:
            for ((y,x),_), (lo,hi) in self.samples.items():
                squared=(yy-y)**2+(xx-x)**2
                band=(squared>lo)&(squared<=hi)
                if np.any(possible&band):
                    possible &= band
        else:
            sy,sx=self.start[0]
            possible &= (yy-sy)**2+(xx-sx)**2>=81
        for q in self.visited | self.hard:
            possible[q]=False
        if not possible.any():
            return None
        cy,cx=np.mean(np.argwhere(possible),axis=0)
        dist={pos:0}; first={pos:None}; queue=[(0,pos)]; goal=None; score=float('inf')
        while queue:
            cost,q=heappop(queue)
            if cost!=dist[q] or cost>score:
                continue
            if possible[q]:
                value=cost + .35*(abs(q[0]-cy)+abs(q[1]-cx)) + (0 if q in self.floor else 3)
                if value<score:
                    goal,score=q,value
            for dy,dx,k in MOVES:
                n=q[0]+dy,q[1]+dx
                if not (1<=n[0]<height-1 and 2<=n[1]<width-1) or n in self.hard or (q,n) in self.blocked:
                    continue
                if dy and dx and (q[0]+dy,q[1]) not in self.floor and (q[0],q[1]+dx) not in self.floor:
                    continue
                step_cost=1 if n in self.floor else (4 if self.style=='bore' else 7)
                new=cost+step_cost
                if new<dist.get(n,1e9) and new<=score:
                    dist[n]=new; first[n]=first[q] or (n,ord(k)); heappush(queue,(new,n))
        return first.get(goal)

    def key(self, obs, gear, command):
        b=obs['blstats'];now=int(b[20])
        if not self.samples and not self.minotaur_dead and now-self.start[1]<15:
            return None
        worn=any(b'amulet of yendor' in s and b'being worn' in s for _,s in gear)
        if not worn and not self.known_portal:
            return None
        if self.style in ('rested','shelter','fresh'):
            hp,cap=int(b[10]),int(b[11])
            close=any(band[1]<=64 for band in self.samples.values())
            g=obs['glyphs'];y,x=int(b[1]),int(b[0])
            adj=g[max(0,y-1):y+2,max(0,x-1):x+2].copy()
            adj[min(1,y),min(1,x)]=O
            threats=((adj>=0)&(adj<nh.NUMMONS)) | (adj==nh.GLYPH_INVISIBLE)
            if close and hp*5<cap*(4 if self.style=='fresh' else 3) and not threats.any() and int(b[21])<3:
                return ord('.')
        next_step=self.next_square(obs)
        if next_step is None:
            return None
        dest,direction=next_step
        if dest in self.floor and dest not in self.rock:
            attempt=(int(b[1]),int(b[0])),dest,now
            self.stalled=self.stalled+1 if self.last_move==attempt else 0
            if self.stalled>=2:
                self.blocked.add((attempt[0],dest))
                self.stalled=0
                return ord('s')
            self.last_move=attempt
            return direction
        wand=next((l for l,s in gear if b'wand of digging' in s and l not in self.empty and b':0)' not in s),None)
        pick=next((l for l,s in gear if b'pick-axe' in s or b'mattock' in s),None)
        if not (wand or pick):
            return None
        self.digging=dest
        self.zapping=wand
        return command(nh.Command.ZAP if wand else nh.Command.APPLY,((b'what do you want',),wand or pick),
                       ((b'direction',b'where do you want to dig'),direction))
