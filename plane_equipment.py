"""Respond to attackers at the portal while preserving tools for the next plane."""
from nle import nethack as nh


MOVES = ((-1,0,'k'),(0,-1,'h'),(0,1,'l'),(1,0,'j'),(-1,-1,'y'),(-1,1,'u'),(1,-1,'b'),(1,1,'n'))
NAMES = {i:nh.permonst(i).mname.lower() for i in range(nh.NUMMONS)}
STONE_PROOF = {i for i in NAMES if nh.permonst(i).mresists & 0x80}
PRIORITY = ('wizard of yendor','minotaur','umber hulk','air elemental','pestilence','famine','balrog')


class PlaneDefense:
    def __init__(self, style='blade'):
        self.style = style
        self.pending = []
        self.last_music = -100
        self.last_prayer = -2000
        self.ignore = {}
        self.attack = None
        self.failed = {}
        self.earth = None
        self.air = None
        self.flight = None
        self.fire = None
        self.water = None
        self.temple = None
        if style in ('chancel','trumpet','nave','chapel','stride','shield','hymn','sprint','vestry','watch'):
            from temple_path import TemplePath
            self.temple=TemplePath(style)
        if style in ('bubble','current','fish','tide','shell','foam','ripple','reef','pilgrim','quiet','guide','shore','escort','vigil','solace','chant','shrine','relief','keeper','hallow'):
            from water_bubbles import WaterBubbles
            self.water=WaterBubbles(style)
        if style in ('ridge','cinder','coast','valley','scout','sweep','ember','vent'):
            from fire_trail import FireTrail
            self.fire = FireTrail(style)
        if style in ('clear','brisk','lee','ward','steady','bearing'):
            from air_navigation import AirNavigation
            from earth_tunnels import EarthTunnels
            self.flight = AirNavigation(style)
            self.earth = EarthTunnels('rested')
        if style in ('drift','wind','sail','glide','rested','fresh'):
            from air_crossing import AirCrossing
            self.air=AirCrossing(style)
        if style in ('tunnel','bore','passage','quarry','rested','shelter','fresh'):
            from earth_tunnels import EarthTunnels
            self.earth=EarthTunnels(style)

    def command(self, key, *replies):
        self.pending = list(replies)
        return int(key)

    def key(self, obs):
        b = obs['blstats']
        depth, now = int(b[12]), int(b[20])
        if not -5 <= depth <= -1:
            return None
        msg = bytes(obs['message']).split(b'\0',1)[0].lower()
        if self.temple is not None and depth==-5:
            chosen=self.temple.prepare(obs,msg)
            if chosen is not None:
                return chosen
        if self.earth is not None and depth==-1:
            self.earth.observe(obs,msg)
        if self.flight is not None and depth==-2:
            self.flight.observe(obs,msg)
        if self.fire is not None and depth==-3:
            self.fire.observe(obs,msg)
            if b'really attack' in msg:
                return ord('n')
        if self.water is not None and depth==-4:
            self.water.observe(obs,msg)
        if self.attack is not None and b'really attack' in msg:
            self.ignore[self.attack] = now+30
            self.attack = None
            return ord('n')
        if self.earth is not None and b'really attack' in msg:
            return ord('n')
        if self.pending:
            if obs['misc'][2]:
                return 32
            words, response = self.pending.pop(0)
            if any(word in msg for word in words):
                return response
            self.pending.clear()
        if any(obs['misc']):
            return None
        gear = [(int(letter),bytes(raw).split(b'\0',1)[0].lower()) for letter,raw in zip(obs['inv_letters'],obs['inv_strs']) if letter]
        if not any(b'amulet of yendor' in s for _,s in gear):
            return None
        # Earth, Air, Fire and Water controllers all refuse to move until the Amulet is worn.
        if not any(b'amulet of yendor' in s and b'being worn' in s for _, s in gear):
            letter = next(l for l, s in gear if b'amulet of yendor' in s)
            current = next((l for l, s in gear if b'amulet' in s and b'being worn' in s), None)
            if current is not None:
                return self.command(nh.Command.REMOVE, ((b'what do you want',), current))
            return self.command(nh.Command.PUTON, ((b'what do you want',), letter))
        if depth == -3 and not any(
                b'being worn' in s and (b'fire resistance' in s or b'red dragon' in s)
                for _, s in gear):
            # Organic water-walking boots burn on the Plane of Fire without fire resistance.
            boots = next((l for l, s in gear if b'water walking' in s and b'being worn' in s), None)
            if boots is not None:
                return self.command(nh.Command.TAKEOFF, ((b'what do you want',), boots))
        if self.flight is not None and depth==-2:
            key=self.flight.key(obs,gear,self.command,self.ignore)
            if key is not None:
                return key
        if self.fire is not None and depth==-3:
            key=self.fire.key(obs,gear,self.command)
            if key is not None:
                return key
        if self.water is not None and depth==-4:
            key=self.water.key(obs,gear,self.command)
            if key is not None:
                return key
        if self.temple is not None and depth==-5:
            key=self.temple.key(obs,gear,self.command)
            if key is not None:
                return key
        if self.air is not None and depth==-2:
            key=self.air.key(obs,gear,self.command)
            if key is not None:
                return key
        busy = int(b[25])
        hp, maximum = int(b[10]), int(b[11])
        if hp * 4 <= maximum and now - self.last_prayer >= 900:
            for l,s in gear:
                if any(word in s for word in (b'full healing',b'extra healing',b'potion of healing')):
                    return self.command(nh.Command.QUAFF,((b'what do you want',),l))
            self.last_prayer = now
            return self.command(nh.Command.PRAY,((b'sure you want to pray',),ord('y')))
        def item(word):
            return next(((l,s) for l,s in gear if word in s), None)
        x,y = int(b[0]),int(b[1])
        g = obs['glyphs']
        observed = []
        for dy,dx,direction in MOVES:
            yy,xx=y+dy,x+dx
            if not (0<=yy<g.shape[0] and 0<xx<g.shape[1]):
                continue
            species = int(g[yy,xx])
            if nh.GLYPH_SWALLOW_OFF <= species < nh.GLYPH_WARNING_OFF:
                species = (species-nh.GLYPH_SWALLOW_OFF)//8
            if (species in NAMES or species==nh.GLYPH_INVISIBLE) and self.ignore.get((depth,yy,xx),-1)<now:
                name = NAMES.get(species,'invisible opponent')
                rank = PRIORITY.index(name) if name in PRIORITY else len(PRIORITY)
                observed.append((rank,direction,species,(depth,yy,xx)))
        birds = next(((l,s) for l,s in gear if b'corpse' in s and any(w in s for w in (b'cockatrice',b'chickatrice'))),None)
        gloves = any(b'being worn' in s and (b'gloves' in s or b'gauntlets' in s) for _,s in gear)
        candidates = [t for t in observed if t[2] not in STONE_PROOF]
        if birds and gloves and candidates and not busy & nh.BL_MASK_HALLU:
            if b'weapon in hand' not in birds[1]:
                return self.command(nh.Command.WIELD,((b'what do you want',),birds[0]))
            _,direction,_,self.attack=min(candidates)
            return ord(direction)
        if (self.style in ('signal','frequent','stand','tunnel','bore','quarry','rested','shelter','fresh') or
            self.flight is not None and depth==-1) and now-self.last_music >= (3 if self.style=='frequent' else 7):
            horn=item(b'bugle') or item(b'tooled horn')
            if horn and observed:
                self.last_music=now
                return self.command(nh.Command.APPLY,((b'what do you want',),horn[0]),((b'improvise',),ord('y')))
        if observed:
            blade=item(b'excalibur') or item(b'grayswandir')
            priority = min(observed)[0] < 2
            if blade and b'weapon in hand' not in blade[1] and self.failed.get(('wield',blade[0]),-1)<now and (not self.earth or priority or hp*2<maximum):
                self.failed['wield',blade[0]] = now+12
                return self.command(nh.Command.WIELD,((b'what do you want',),blade[0]))
            if self.style in ('press','stand','strike') or min(observed)[0] < 2:
                _,direction,_,self.attack = min(observed)
                return ord(direction)
        if depth in (-2,-3) and not busy & (nh.BL_MASK_LEV | nh.BL_MASK_FLY):
            ring=item(b'ring of levitation')
            worn=[(l,s) for l,s in gear if b'on left hand' in s or b'on right hand' in s]
            if ring and len(worn)==2 and self.failed.get('swap',-1)<now:
                old=next((l for l,s in worn if b'slow digestion' in s and b'cursed' not in s.split()), None)
                if old:
                    self.failed['swap']=now+12
                    return self.command(nh.Command.REMOVE,((b'what do you want',),old))
        if self.earth is not None and depth==-1:
            return self.earth.key(obs,gear,self.command)
        return None
