"""Ring from a corner and search the exposed temple walls with Excalibur."""
from heapq import heappop, heappush
from nle import nethack as nh
from .endgame import inventory,kind,position,text
from .tower_route import DIRECTIONS,distance


class TempleDoorSurvey:
    def __init__(self, sheltered=False, outer=False):
        self.sheltered=sheltered;self.initial=False;self.origin=None;self.points=[];self.index=0
        self.outer=outer
        self.scans=0;self.rung=False;self.lamp=False;self.prompts=[];self.last=None;self.finish=False
        self.mask=set();self.door=None;self.spots={};self.extra=False

    def _choose(self,verb,steps):
        self.prompts=steps
        return int(verb)

    def _step(self,obs,pos,goal,altar,inside):
        g=obs['glyphs'];cy,cx=altar
        heap=[(0,pos)];dist={pos:0};first={pos:None}
        while heap:
            cost,p=heappop(heap)
            if cost!=dist[p]:continue
            if p==goal:return first[p]
            for delta in DIRECTIONS:
                q=p[0]+delta[0],p[1]+delta[1];y,x=q
                if not cy-7<=y<=cy+7 or not cx-9<=x<=cx+10:continue
                iswall=cy-2<=y<=cy+3 and cx-4<=x<=cx+4
                if iswall and (not inside or y in (cy-2,cy+3) or x in (cx-4,cx+4)) and q!=self.door:continue
                if delta[0] and delta[1] and (p==self.door or q==self.door):continue
                raw=int(g[q]);n=1
                if nh.GLYPH_CMAP_OFF<raw<=nh.GLYPH_CMAP_OFF+11 and q!=self.door:continue
                if 0<=raw<nh.NUMMONS and q!=goal:n+=3 if not nh.permonst(raw).mresists&0x80 else 8
                if nh.GLYPH_WARNING_OFF+3<=raw<nh.GLYPH_STATUE_OFF:n+=3
                if raw==nh.GLYPH_CMAP_OFF+45:n+=4
                if self.outer and q!=goal and ((y in (cy-3,cy+4) and cx-5<=x<=cx+5) or (x in (cx-5,cx+5) and cy-3<=y<=cy+4)):n+=9
                if p[0]!=q[0] and p[1]!=q[1]:n+=0.1
                if cost+n<dist.get(q,10000):
                    dist[q]=cost+n;first[q]=delta if p==pos else first[p];heappush(heap,(cost+n,q))
        return None

    def key(self,obs,tower):
        level,pos=position(obs);layout=tower.layouts.get(level);b=obs['blstats'];msg=text(obs['message']).lower();now=int(b[20]);g=obs['glyphs']
        if level!=tower.sanctum or not layout or self.finish:return None
        top,left=layout[1];altar=top+8,left+18;cy,cx=altar
        if self.prompts:
            if obs['misc'][2]:return 32
            words,answer=self.prompts.pop(0)
            if any(w in msg for w in words):return answer
            self.prompts=[]
        bag=inventory(obs)
        if any(kind(s)=='amulet' for _,s in bag):return None
        if any(obs['misc']) or int(b[25])&(nh.BL_MASK_HALLU|nh.BL_MASK_CONF|nh.BL_MASK_STUN|nh.BL_MASK_STONE):return None
        if not self.initial:
            if distance(pos,altar)>6:return None
            self.initial=True;self.origin=pos
            east= cx+5;west=cx-5;north=cy-3;south=cy+4
            corners=[(north,east),(south,east),(north,west),(south,west)]
            def score(q):
                crowd=sum(0<=g[y,x]<nh.NUMMONS for y in range(q[0]-2,q[0]+3) for x in range(q[1]-2,q[1]+3));return distance(pos,q)+(2*crowd if self.sheltered else 0),q
            corner=min(corners,key=score);self.points=[corner]
            if self.outer:
                opposite=west if pos[1]>=cx else east
                corner=min((p for p in corners if p[1]==opposite),key=score);self.points=[corner]
            clockwise=[(north,cx+2),(north,cx-1),(north,cx-3),(north,west),(cy-1,west),(cy+1,west),
                        (south,west),(south,cx-3),(south,cx),(south,cx+3),(south,east),(cy+1,east),(cy-1,east)]
            if corner[0]==south:clockwise.reverse()
            remaining=set(clockwise)
            while remaining:
                end=self.points[-1];q=min(remaining,key=lambda p:(distance(end,p),abs(p[0]-end[0])+abs(p[1]-end[1]),clockwise.index(p)))
                remaining.remove(q)
                if q!=end:self.points.append(q)
        if tower.priest_angry or (cy-1<=pos[0]<=cy+2 and cx-3<=pos[1]<=cx+3):self.finish=True;return None
        stone=next(((l,s) for l,s in bag if 'cockatrice corpse' in s or 'chickatrice corpse' in s),None)
        sword=next(((l,s) for l,s in bag if 'excalibur' in s),None)
        if not sword:return None
        if not self.lamp and not any('lit)' in s for l,s in bag):
            self.lamp=True
            light=next((l for l,s in bag if ('magic lamp' in s or 'lamp' in s) and 'uncursed' in s),None)
            if light:return self._choose(nh.Command.APPLY,[(('what do you want',),light)])
        terrain=tower._update(obs,level,pos)
        doors=[q for q,c in layout[2].items() if c=='?' and (nh.GLYPH_CMAP_OFF+12<=terrain[q]<=nh.GLYPH_CMAP_OFF+16 or int(obs['chars'][q]) in (ord('+'),ord('/')))]
        if doors:self.door=min(doors,key=lambda p:distance(p,pos))
        if self.door:
            if pos==self.door:goal=altar
            else:goal=self.door
        else:
            goal=self.points[self.index]
            if pos==goal:
                if self.index==0 and not self.rung:
                    self.rung=True
                    if self.outer:self.scans=4
                    bell=next((l for l,s in bag if kind(s)=='bell' and ':0)' not in s and 'cursed' not in s.split()),None)
                    if bell:return self._choose(nh.Command.APPLY,[(('what do you want',),bell)])
                if self.scans<4:
                    self.scans+=1
                    if 'weapon in hand' not in sword[1]:return self._choose(nh.Command.WIELD,[(('what do you want to wield',),sword[0])])
                    return ord('s')
                self.scans=0;self.index=(self.index+1)%len(self.points);goal=self.points[self.index]
        step=self._step(obs,pos,goal,altar,bool(self.door))
        if not step:return None
        q=pos[0]+step[0],pos[1]+step[1];raw=int(g[q]);k=ord(DIRECTIONS[step]);self.last=q
        if 0<=raw<nh.NUMMONS:
            weapon=(stone if stone and not nh.permonst(raw).mresists&0x80 else sword)
            if 'weapon in hand' not in weapon[1]:return self._choose(nh.Command.WIELD,[(('what do you want to wield',),weapon[0])])
            return k
        if raw in (nh.GLYPH_CMAP_OFF+15,nh.GLYPH_CMAP_OFF+16) or int(obs['chars'][q])==ord('+'):
            return self._choose(nh.Command.OPEN,[(('direction',),k)])
        if stone and 'weapon in hand' in stone[1]:return self._choose(nh.Command.WIELD,[(('what do you want to wield',),sword[0])])
        return k
