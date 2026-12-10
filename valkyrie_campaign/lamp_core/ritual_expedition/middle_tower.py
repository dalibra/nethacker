"""Follow the walkable winding corridors and secret doors on the nondiggable middle level."""
from heapq import heappop,heappush
import numpy as np
from nle import nethack as nh
from .endgame import inventory,position,text
from .tower_route import DIRECTIONS,distance
from .postbook_petrifier import SUSCEPTIBLE


from .tower_crowd import TowerCrowd


class MiddleTower:
    def __init__(self,layout,combat,force):
        self.crowd=TowerCrowd(True, True)
        self.stay_armed=True;self.scarred=False;self.locked=set();self.try_tools={};self.resolved={};self.boulder=None;self.layout=layout;self.combat=combat;self.force=force;self.home=None;self.entrance=None;self.goal=None;self.pending=[];self.last=None;self.known={};self.visits={};self.door={};self.dry=set();self.wand=None;self.last_turn=-1;self.last_weapon=None

    def _plan(self,begin,nearby):
        def terrain(p):
            yy,xx=p[0]-self.home[0],p[1]-self.home[1]
            return self.layout[yy][xx] if 0<=yy<len(self.layout) and 0<=xx<len(self.layout[0]) else 'X'
        pq=[(0,self.goal)];cost={self.goal:0}
        while pq:
            d,p=heappop(pq)
            if d!=cost[p]:continue
            for dy,dx in DIRECTIONS:
                q=p[0]+dy,p[1]+dx;tile=terrain(q)
                if tile not in '.+S':continue
                if dx and dy and (tile in '+S' or terrain(p) in '+S' or terrain((p[0],q[1])) not in '.+S' and terrain((q[0],p[1])) not in '.+S'):continue
                nc=d+1+.3*bool(dy and dx)+.18*(tile in '+S')
                if nc<cost.get(q,9999):cost[q]=nc;heappush(pq,(nc,q))
        opts=[]
        for (dy,dx),char in DIRECTIONS.items():
            q=begin[0]+dy,begin[1]+dx;tile=terrain(q)
            if q not in cost or dx and dy and (tile in '+S' or terrain(begin) in '+S' or terrain((q[0],begin[1])) not in '.+S' and terrain((begin[0],q[1])) not in '.+S'):continue
            opts.append((cost[q]+min(2,self.visits.get(q,0)*.05)+(1 if q in nearby else 0),q,ord(char),tile))
        return min(opts) if opts else None

    def key(self,obs,portal,field):
        lvl,pos=position(obs);b=obs['blstats'];now=int(b[20]);g=obs['glyphs'];msg=text(obs['message']).lower();bag=inventory(obs);O=nh.GLYPH_CMAP_OFF
        if not (portal.trip and portal.destination and lvl==(portal.destination[0],portal.destination[1]-1)):return None
        if self.home is None:
            self.home=pos[0]-11,pos[1]-14;self.entrance=pos;self.goal=self.home[0]+1,self.home[1]+12
        if 'no shape for kicking' in msg or 'leg is injured' in msg:self.scarred=True
        if 'monster behind the boulder' in msg or 'boulder' in msg and 'in vain' in msg:self.boulder=self.last
        if self.last and 'door is locked' in msg:self.locked.add(self.last)
        if self.last and any(w in msg for w in ('succeed in unlocking','cannot lock','can\'t lock','door opens','door crashes open')):self.locked.discard(self.last)
        if self.pending:
            if obs['misc'][2]:return 32
            word,answer=self.pending.pop(0)
            if word in msg:return answer
            self.pending=[]
        if self.wand and 'nothing happens' in msg:self.dry.add(self.wand)
        if any(obs['misc']):return 32 if obs['misc'][2] else None
        if 'for instructions type' in msg or tuple(map(int,obs['tty_cursor']))!=(pos[0]+1,pos[1]):return 27
        if now!=self.last_turn:self.visits[pos]=self.visits.get(pos,0)+1;self.last_turn=now
        if pos==self.goal:return ord('<')
        nearby={};blind=bool(int(b[25])&nh.BL_MASK_BLIND)
        for (dy,dx),char in DIRECTIONS.items():
            point=pos[0]+dy,pos[1]+dx;symbol=int(g[point]);m=symbol if symbol<nh.NUMMONS else symbol-nh.GLYPH_DETECT_OFF if nh.GLYPH_DETECT_OFF<=symbol<nh.GLYPH_DETECT_OFF+nh.NUMMONS else -1
            if m>=0:nearby[point]=m
        self.crowd.observe(obs,pos)
        plan=self.crowd.path(self,pos)
        if plan is None:return None
        _,nextp,key,tile=plan
        defence=self.crowd.defend(self,obs,pos,bag,nextp)
        if defence is not None:return defence
        bird=next(((l,w) for l,w in bag if 'trice corpse' in w),None);blade=next(((l,w) for l,w in bag if 'excalibur' in w),None);weapon=bird or blade
        if self.combat and nearby and (int(b[10])<.52*int(b[11]) or len(nearby)>=2 or nextp in nearby):
            susceptible=[(0 if p==nextp else 2,0 if nh.permonst(m).mname.lower() in ('leocrotta','warhorse','forest centaur','master lich','demilich','cockatrice','green dragon') else 1,p) for p,m in nearby.items() if not bird or m in SUSCEPTIBLE]
            if susceptible:
                _,_,p=min(susceptible)
                if weapon and 'weapon in hand' not in weapon[1]:self.pending=[('what do you want to wield',weapon[0])];return int(nh.Command.WIELD)
                char=ord(DIRECTIONS[p[0]-pos[0],p[1]-pos[1]])
                if blind or int(g[p])>=nh.NUMMONS:self.pending=[('direction',char)];return int(nh.Command.FIGHT)
                return char
        terrain=field.tower.mem.setdefault(lvl,np.zeros_like(g));mask=(g>O)&(g<O+63);terrain[mask]=g[mask];seen=int(terrain[nextp])
        self.last=nextp
        if int(g[nextp])==nh.GLYPH_OBJ_OFF+447 or self.boulder==nextp:
            wand=next((l for l,w in bag if 'wand of striking' in w and l not in self.dry and '(0:0)' not in w),None)
            if wand and self.try_tools.get(nextp,0)==0:
                self.wand=wand;self.try_tools[nextp]=1;self.pending=[('what do you want to zap',wand),('direction',key)];return int(nh.Command.ZAP)
            pick=next((l for l,w in bag if 'pick-axe' in w),None)
            if pick:
                self.boulder=None;self.pending=[('what do you want to use',pick),('direction',key)];return int(nh.Command.APPLY)
        if self.stay_armed and weapon and 'weapon in hand' not in weapon[1] and any(k in msg for k in ('you make an opening','you break','the door','rock falls apart')):
            self.pending=[('what do you want to wield',weapon[0])];return int(nh.Command.WIELD)
        closed=seen in (O+15,O+16);apparently_wall=O<seen<=O+11 or (not seen and int(g[nextp])==O)
        if tile in '+S' and (closed or apparently_wall):
            self.door[nextp]=self.door.get(nextp,0)+1
            if self.force and self.door[nextp]%8==1:
                wand=next((l for l,w in bag if 'wand of striking' in w and l not in self.dry and '(0:0)' not in w),None)
                if wand:
                    self.wand=wand;self.pending=[('what do you want to zap',wand),('direction',key)];return int(nh.Command.ZAP)
            if apparently_wall:return ord('s')
            if nextp in self.locked:
                tool=next((l for candidate in ('skeleton key','lock pick','credit card') for l,w in bag if candidate in w),None)
                if tool:
                    self.pending=[('what do you want to use',tool),('direction',key),('unlock',ord('y'))];return int(nh.Command.APPLY)
            self.pending=[('direction',key)];return int(nh.Command.OPEN if self.scarred or nextp not in self.locked else nh.Command.KICK)
        return key
