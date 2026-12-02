"""Use the pick to open an unexplored sector when the carrier circles the same maze pocket."""
from collections import deque
import numpy as np
from scipy.ndimage import uniform_filter
from nle import nethack as nh
from .endgame import inventory,kind,position,text
from .tower_route import DIRECTIONS,distance
from .maze_carrier import MazeCarrier


class MazeExitSurvey:
    def __init__(self, forage=False):
        self.forage=forage;self.ground={};self.seen={};self.entered={};self.recent={};self.lastturn={};self.wall={};self.hard={}
        self.prompts=[];self.target=None;self.dug=None;self.food={};self.last_eat=-1000;self.stairs={};self.wait={};self.carry=None
        self.cursor=None;self.landings=MazeCarrier(True);self.attempt=None

    def _queue(self,verb,*steps):
        self.prompts=list(steps);return int(verb)

    def key(self,obs,tower):
        level,pos=position(obs);b=obs['blstats'];now=int(b[20]);msg=text(obs['message']).lower();g=obs['glyphs'];O=nh.GLYPH_CMAP_OFF
        if tower.sanctum is None or level[0]!=1 or level[1]>=tower.sanctum[1]-1 or not any(kind(s)=='amulet' for l,s in inventory(obs)):return None
        terrain=self.ground.setdefault(level,np.zeros_like(g));seen=self.seen.setdefault(level,np.zeros_like(g,dtype=bool));vis=(g>O)&(g<O+65)
        terrain[vis]=g[vis];seen[vis]=True;seen[pos]=True
        if not terrain[pos]:terrain[pos]=O+19
        self.entered.setdefault(level,now);trail=self.recent.setdefault(level,deque(maxlen=32));hard=self.hard.setdefault(level,set())
        if self.lastturn.get(level)!=now:trail.append(pos);self.lastturn[level]=now
        if 'where do you want to be teleported' in msg or 'desired position' in msg:
            self.cursor=self.stairs.get(level) or self.landings._new_area(level,pos,seen,g);self.attempt=level,self.cursor
        if self.cursor is not None:
            y,x=map(int,obs['tty_cursor']);dy=self.cursor[0]-y+1;dx=self.cursor[1]-x
            if not dy and not dx:self.cursor=None;return ord('.')
            return ord(DIRECTIONS[int(np.sign(dy)),int(np.sign(dx))])
        if self.attempt and 'sorry' in msg:self.landings.bad.setdefault(self.attempt[0],set()).add(self.attempt[1]);self.attempt=None
        if 'for instructions type' in msg or 'showing known terrain' in msg or 'unknown direction' in msg or msg.startswith('#'):return 27
        if not msg and not any(obs['misc']) and tuple(map(int,obs['tty_cursor']))!=(pos[0]+1,pos[1]):return 27
        if self.prompts:
            if obs['misc'][2]:return 32
            tests,answer=self.prompts.pop(0)
            if any(t in msg for t in tests):return answer
            self.prompts=[]
        if 'what direction' in msg or 'in what direction' in msg:return None
        if self.dug and self.dug[0]==level:
            if 'too hard' in msg or 'undiggable' in msg or 'wall glows then fades' in msg:
                hard.add(self.dug[1]);self.target=None;self.dug=None
            elif any(k in msg for k in ('opening in the','break through','cut away','through thin air')):
                terrain[self.dug[1]]=O+19;self.dug=None
        if any(obs['misc']) or int(b[25])&(nh.BL_MASK_HALLU|nh.BL_MASK_STUN|nh.BL_MASK_CONF|nh.BL_MASK_BLIND|nh.BL_MASK_STONE):return None
        for p in np.argwhere(g==O+23):self.stairs[level]=tuple(map(int,p))
        if level in self.stairs:return None
        if self.forage and any(w in msg for w in ('you kill ','you destroy ')) and 'corpse' not in msg:
            self.wait[level]=now
        if self.forage:
            allowed=('master mind flayer','mind flayer','leocrotta','yeti','giant ant','owlbear','minotaur','mumak','titanothere','ogre','giant beetle','rock troll','troll','mastodon','baluchitherium','python','warhorse')
            corpses=[tuple(map(int,p)) for p in np.argwhere((g>=nh.GLYPH_BODY_OFF)&(g<nh.GLYPH_RIDDEN_OFF))
                     if nh.permonst(int(g[tuple(p)])-nh.GLYPH_BODY_OFF).mname in allowed]
            for p in corpses:
                if (level,p) not in self.food and abs(now-self.wait.get(level,-1000))<=3 and distance(pos,p)<=2:self.food[level,p]=now
            if int(b[21])>=2 and now-self.last_eat>=4:
                targets=[p for (lv,p),t in self.food.items() if lv==level and now-t<38]
                if pos in targets:
                    self.last_eat=now;self.food.pop((level,pos),None)
                    return self._queue(nh.Command.EAT,(('eat it','eat one','there is'),ord('y')))
        if now-self.entered[level]<18 or len(trail)<16:return None
        if self.target is not None and self.target[0]!=level:self.target=None
        if self.target and (pos==self.target[1] or now-self.target[2]>32):self.target=None
        if self.target is None and len(set(trail))>16:return None
        if np.count_nonzero(g[max(0,pos[0]-1):pos[0]+2,max(0,pos[1]-1):pos[1]+2]<nh.NUMMONS)>1:return None
        gear=inventory(obs);pick=next((l for l,s in gear if 'pick-axe' in s or 'mattock' in s),None)
        if not pick:return None
        if self.target is None:
            coverage=uniform_filter(seen.astype(float),size=7,mode='constant',cval=1.)
            points=[]
            for y,x in np.argwhere((terrain>O)&(terrain<=O+11)):
                p=int(y),int(x)
                if p in hard or not 2<=y<g.shape[0]-2 or not 2<=x<g.shape[1]-2 or distance(p,pos)>10:continue
                for dy,dx in ((0,1),(0,-1),(1,0),(-1,0)):
                    beyond=(y+dy,x+dx);access=(y-dy,x-dx)
                    if seen[beyond] or not O+19<=terrain[access]<=O+28:continue
                    far=(int(np.clip(y+4*dy,2,g.shape[0]-3)),int(np.clip(x+4*dx,2,g.shape[1]-3)))
                    points.append((coverage[far]+.025*distance(pos,access),p,access))
            if not points:return None
            _,p,access=min(points);self.target=level,p,now,access
        _,target,started,access=self.target
        if terrain[target]==O+19 and distance(pos,target)==1:
            return ord(DIRECTIONS[target[0]-pos[0],target[1]-pos[1]])
        if pos==access:
            delta=target[0]-pos[0],target[1]-pos[1];self.dug=level,target;self.hands=pick
            return self._queue(nh.Command.APPLY,(('what do you want to use','what do you want to apply'),pick),(('direction','dig'),ord(DIRECTIONS[delta])))
        if distance(pos,access)==1:return ord(DIRECTIONS[access[0]-pos[0],access[1]-pos[1]])
        return tower._move(obs,tower._update(obs,level,pos),level,pos,access,gear)
