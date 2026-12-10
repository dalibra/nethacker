"""Recover a buried digging wand from petrified enemies and use it to bore toward the detected portal."""
import re
import sys
import numpy as np
from nle import nethack as nh
from plane_equipment import MOVES, NAMES, STONE_PROOF
from earth_tunnels import EarthTunnels

OFF=nh.GLYPH_CMAP_OFF
MINOTAUR=next(k for k,n in NAMES.items() if n=='minotaur')
DIRECTIONS={(dy,dx):ord(ch) for dy,dx,ch in MOVES}


def sign(n):return (n>0)-(n<0)


class EarthExcavation:
    def __init__(self,style):
        self.options=set(style.split('-'));self.tunnels=EarthTunnels('bore');self.mino=None;self.statue=None;self.opened=False;self.finished=False;self.tries=0;self.replies=[];self.pickmenu=False;self.selected=False;self.portal=None;self.waited=0;self.last_move=None;self.walls=set();self.open=set();self.empty=set();self.ray=None;self.position=None;self.equipped=False;self.scry=False;self.last_heal=-10000;self.loops={};self.previous=None;self.attack=None;self.pray=-10000;self.spent=[];self.look=0;self.last_dir=None;self.rays=0

    def issue(self,key,*replies):
        self.replies=list(replies);return int(key)

    def key(self,obs,field):
        b=obs['blstats'];depth=int(b[12]);now=int(b[20]);g=obs['glyphs'];y,x=int(b[1]),int(b[0]);pos=y,x
        if depth!=-1:return None
        msg=bytes(obs['message']).split(b'\0',1)[0].decode('latin1').lower();flags=int(b[25]);hp,maximum=map(int,b[10:12]);self.tunnels.observe(obs,msg.encode('latin1'))
        if b'amulet of yendor' not in obs['inv_strs'].tobytes().lower():return None
        gear=[(int(l),bytes(s).split(b'\0',1)[0].decode('latin1').lower())for l,s in zip(obs['inv_letters'],obs['inv_strs']) if l]
        if not flags & nh.BL_MASK_HALLU:
            if self.tunnels.known_portal and not self.portal:
                self.portal=self.tunnels.known_portal;print('Crystal ball displayed the Earth portal at',self.portal,'on',now,file=sys.stderr,flush=True)
            if 'feel entrapped' in msg and not self.portal:
                hits=[(tuple(map(int,q)),int(g[tuple(q)])-OFF)for q in np.argwhere((g>=OFF+42)&(g<=OFF+64))];print('Crystal ball trap display',hits,file=sys.stderr,flush=True)
                if len(hits)==1:self.portal=hits[0][0];self.tunnels.known_portal=self.portal
            m=np.argwhere(g==MINOTAUR)
            if len(m):self.mino=tuple(map(int,m[0]))
            m=np.argwhere(g==nh.GLYPH_STATUE_OFF+MINOTAUR)
            if len(m) and not self.opened:self.statue=tuple(map(int,m[0]))
            if 'minotaur' in msg and 'turns to stone' in msg:self.statue=self.statue or self.mino
        if 'feel entrapped' in msg or 'for instructions type' in msg and self.portal:
            return 27
        if self.last_move and self.last_move[0]==pos and ('solid stone' in msg or 'bump into' in msg):self.walls.add(self.last_move[1]);self.open.discard(self.last_move[1])
        if self.last_move and (self.last_move[0]!=pos or now>self.last_move[2]+2):self.last_move=None
        if 'cutting away some rock' in msg and self.last_dir:self.open.add(self.last_dir);self.walls.discard(self.last_dir)
        if self.ray and 'nothing happens' in msg:self.empty.add(self.ray);self.ray=None
        if self.statue and any(t in msg for t in ('statue shatters','statue breaks','statue falls apart','shatter the statue','break the statue','statue into tiny pieces','statue crumbles')):
            self.opened=True
        if self.replies:
            if obs['misc'][2]:return 32
            hint,ans=self.replies.pop(0)
            if hint in msg:return ans
            self.replies.clear()
        if self.pickmenu:
            rows=[bytes(s).decode('latin1').strip().lower() for s in obs['tty_chars']]
            for i,raw in enumerate(obs['tty_chars']):
                row=bytes(raw).decode('latin1');m=re.search(r'(?:^|\s)([A-Za-z])\s+([-+])\s+(.+)',row)
                if m and ('wand' in m[3].lower() or 'pick-axe' in m[3].lower()):
                    if m[2]=='-' and not self.selected:self.selected=True;return ord(m[1])
                    self.pickmenu=False;return 13
            if 'pick up what' in msg or any('pick up what' in row for row in rows):self.pickmenu=False;return 27
            if obs['misc'][2]:return 32
            self.pickmenu=False
        if 'really attack' in msg:return ord('n')
        if any(obs['misc']):return None
        self.open.add(pos)
        ready=lambda name:next(((k,s) for k,s in gear if name in s),None)
        amulet=ready('amulet of yendor');pick=ready('pick-axe') or ready('mattock');blade=ready('excalibur');horn=next(((k,s)for k,s in gear if 'unicorn horn' in s and 'uncursed' in s),None)
        body=next(((k,s)for k,s in gear if 'corpse' in s and ('cockatrice' in s or 'chickatrice' in s)),None)
        wands=[(k,s)for k,s in gear if ('wand of digging' in s or 'oak wand' in s) and ':0)' not in s and k not in self.empty]
        if wands and not self.finished:
            self.finished=True;print('Collected charged digging wand',wands[0],file=sys.stderr,flush=True)
        # Preserve the initial confrontation until the trap map has been viewed. Some approaches favour the statue first.
        if not self.portal and not (self.statue and ('early' in self.options or self.tunnels.start and now-self.tunnels.start[1]>14)):
            return None
        enemies=[]
        for dy,dx,k in MOVES:
            q=y+dy,x+dx
            who=int(g[q]);name=NAMES.get(who)
            if nh.GLYPH_SWALLOW_OFF<=who<nh.GLYPH_WARNING_OFF:who=(who-nh.GLYPH_SWALLOW_OFF)//8;name=NAMES.get(who)
            if not name and who!=nh.GLYPH_INVISIBLE:continue
            enemies.append((['wizard of yendor','minotaur','xorn','earth elemental'].index(name) if name in ('wizard of yendor','minotaur','xorn','earth elemental') else 8,ord(k),who))
        if flags&(nh.BL_MASK_HALLU|nh.BL_MASK_BLIND|nh.BL_MASK_CONF) and horn and now>self.last_heal+2:
            self.last_heal=now;return self.issue(nh.Command.APPLY,('what do you want',horn[0]))
        if hp*4<maximum and now-self.pray>=980:
            self.pray=now;return self.issue(nh.Command.PRAY,('sure you want to pray',ord('y')))
        viable=[(s,k,m)for s,k,m in enemies if m not in STONE_PROOF and m!=nh.GLYPH_INVISIBLE]
        if body and viable:
            if 'weapon in hand' not in body[1]:return self.issue(nh.Command.WIELD,('what do you want',body[0]))
            return min(viable)[1]
        at_risk=enemies and ('stand' in self.options or not self.finished or hp*5<maximum*3)
        if at_risk and blade:
            if 'weapon in hand' not in blade[1]:return self.issue(nh.Command.WIELD,('what do you want',blade[0]))
            return min(enemies)[1]
        if self.statue and not self.finished and pick and self.tries<9:
            goal=self.statue;dy,dx=goal[0]-y,goal[1]-x;gap=max(abs(dy),abs(dx))
            if not self.opened and gap==1:
                self.tries+=1;return self.issue(nh.Command.APPLY,('what do you want',pick[0]),('direction',DIRECTIONS[(dy,dx)]))
            if gap:
                dy,dx=sign(dy),sign(dx);return DIRECTIONS[dy,dx]
            if self.opened:
                self.tries+=1;self.pickmenu=True;self.selected=False;return int(nh.Command.PICKUP)
            if 'statue' in msg and gap==0:
                options=[(int(g[y+dy,x+dx])!=OFF+19,DIRECTIONS[dy,dx])for dy,dx,k in MOVES if OFF+12<=int(g[y+dy,x+dx])<=OFF+31]
                if options:return min(options)[1]
            return None
        if not self.portal:return None
        if amulet and 'being worn' not in amulet[1]:return self.issue(nh.Command.PUTON,('what do you want',amulet[0]))
        if 'rest' in self.options and not enemies and 2*hp<maximum and int(b[21])<=2:return ord('.')
        if 'path' in self.options:
            keys=self.tunnels.key(obs,[(k,s.encode('latin1')) for k,s in gear if k not in self.empty],lambda key,*answers:self.issue(key,*[(w[0].decode('latin1'),a)for w,a in answers]))
            if keys is not None:return keys
        ty,tx=self.portal;dy,dx=ty-y,tx-x
        if dx==0 and dy==0:return ord('.')
        if 'diag' in self.options and dx and dy:dy,dx=sign(dy),sign(dx)
        elif abs(dx)>=abs(dy) and dx:dy,dx=0,sign(dx)
        else:dy,dx=sign(dy),0
        q=y+dy,x+dx;key=DIRECTIONS[dy,dx];glyph=int(g[q]);floor=q in self.open or OFF+12<=glyph<=OFF+31 or OFF+37<=glyph<=OFF+63 or nh.GLYPH_OBJ_OFF<=glyph<OFF or nh.GLYPH_STATUE_OFF<=glyph<nh.MAX_GLYPH
        if self.previous==(pos,q,now) and ('cannot move' in msg or 'cannot squeeze' in msg or 'carrying too much' in msg) and dx and dy:
            dy=0;q=y,x+dx;key=DIRECTIONS[dy,dx];floor=False
        self.previous=pos,q,now;self.last_dir=q
        if floor and q not in self.walls:
            self.last_move=pos,q,now;return key
        if wands:
            self.ray=wands[0][0];self.rays+=1;return self.issue(nh.Command.ZAP,('what do you want',self.ray),('direction',key))
        if pick:return self.issue(nh.Command.APPLY,('what do you want',pick[0]),('direction',key))
        return None
