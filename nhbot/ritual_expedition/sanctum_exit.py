"""Use the doors and landing seen on the way to the inner shrine to carry the Amulet out."""
import numpy as np
from nle import nethack as nh

from .endgame import inventory, kind, position, text
from .tower_layout import LANDMARKS
from .tower_route import O


class SanctumExit:
    def __init__(self, music_interval):
        self.music_interval = music_interval
        self.next_music = -1
        self.next_heal = -1
        self.next_up = -1
        self.prompts = []
        self.levels = {}
        self.entered = {}
        self.open_doors = {}
        self.last_door = None
        self.ray_until = {}
        self.last = None

    def observe(self, obs, tower):
        level, pos = position(obs)
        if level[0] != 1:
            return
        glyphs = obs['glyphs']
        terrain = self.levels.setdefault(level, np.zeros_like(glyphs))
        good = (glyphs > O) & (glyphs < O + 65)
        terrain[good] = glyphs[good]
        if not terrain[pos]:
            terrain[pos] = O + 19
        hallu = int(obs['blstats'][nh.NLE_BL_CONDITION]) & nh.BL_MASK_HALLU
        if not hallu and level == tower.sanctum and self.last is not None and self.last != level:
            self.entered[level] = pos
            terrain[pos] = O + 23
        self.last = level

    def queue(self, key, *answers):
        self.prompts = list(answers)
        return int(key)

    def unanswered(self, obs, route):
        msg = text(obs['message']).lower()
        if obs['misc'][2] or b'--More--' in obs['tty_chars'].tobytes():
            return ord(' ')
        if obs['misc'][1]:
            return 13 if msg.startswith(('call ', 'what do you want to call')) else 27
        if obs['misc'][0]:
            return ord('y') if 'still climb' in msg else 27
        # At a dead end the next search can reveal a secret corridor or door.
        return ord('s')

    def key(self, obs, tower):
        level, pos = position(obs)
        if level[0] != 1:
            return None
        bag = inventory(obs)
        if not any(kind(s) == 'amulet' for _, s in bag):
            return None
        terrain = self.levels.get(level)
        if terrain is None:
            return None
        if tower.sanctum is None and level[1] >= 19:
            # While reorienting, the lit shrine and its enclosing rectangular chamber identify the Sanctum.
            candidates = np.argwhere(terrain == O + 27)
            if len(candidates) == 1:
                y, x = map(int, candidates[0])
                perimeter = [(y-2, col) for col in range(x-4, x+5)] + [(y+3, col) for col in range(x-4,x+5)]
                walls = sum(0 <= a < terrain.shape[0] and 0 <= b < terrain.shape[1]
                            and O < terrain[a,b] < O+12 for a,b in perimeter)
                if walls >= 5:
                    tower.sanctum = level
        if level != tower.sanctum:
            return None
        msg = text(obs['message']).lower()
        opened = self.open_doors.setdefault(level, set())
        if self.last_door is not None:
            door_level, door = self.last_door
            if door_level == level:
                if any(v in msg for v in ('already open', 'cannot lock an open door', 'door opens',
                        'door crashes open', 'doorway has no door')):
                    opened.add(door)
                elif 'door is locked' in msg or 'closes the door' in msg:
                    opened.discard(door)
        if 'diagonally out of an intact doorway' in msg:
            opened.add(pos)
        if self.prompts:
            if obs['misc'][2]:
                return 32
            expected, letter = self.prompts.pop(0)
            if expected in msg:
                return letter
            self.prompts.clear()
        if tower.held_keys:
            return tower.key(obs)
        if any(obs['misc']):
            return None
        b = obs['blstats']
        now = int(b[nh.NLE_BL_TIME])
        known = tower.mem.setdefault(level, np.zeros_like(terrain))
        known[terrain != 0] = terrain[terrain != 0]
        for door in opened:
            known[door] = O + 13
        layout = tower.layouts.get(level)
        evidence = level in self.entered or (known == O + 27).any() or (known == O + 23).any()
        if layout is None and evidence:
            layout = tower._layout(level, self.entered.get(level, pos), known)
        if not layout:
            return None
        top, left = layout[1]
        dx, dy = LANDMARKS['sanctum'][23]
        landing = self.entered.get(level, (top + dy, left + dx))
        if pos == landing and now >= self.next_up:
            self.next_up = now + 2
            return ord('<')
        escape = next((l for l,s in bag if ('cursed' in s.split() and 'of gain level' in s)
                       or '#sanctumexit' in s), None)
        if escape:
            return self.queue(nh.Command.QUAFF, ('what do you want', escape))
        hp, cap = int(b[10]), int(b[11])
        if hp * 3 < cap * 2 and now >= self.next_heal:
            for name in ('full healing', 'extra healing', 'of healing'):
                cure = next((l for l,s in bag if 'potion' in s and name in s and 'cursed' not in s.split()), None)
                if cure:
                    self.next_heal = now + 1
                    return self.queue(nh.Command.QUAFF, ('what do you want', cure))
        glyphs = obs['glyphs']
        y, x = pos
        stomach = glyphs[(glyphs >= nh.GLYPH_SWALLOW_OFF) & (glyphs < nh.GLYPH_WARNING_OFF)]
        if stomach.size:
            species = int(stomach[0] - nh.GLYPH_SWALLOW_OFF) // 8
            name = nh.permonst(species).mname.lower()
            gas = 'vortex' in name or name in ('fog cloud', 'air elemental')
            beams = (('teleportation','cold','fire','striking') if gas else
                     ('digging','teleportation','death','cold','striking'))
            for effect in beams:
                for letter, raw in bag:
                    if ('wand of '+effect in raw and ':0)' not in raw and 'unpaid' not in raw
                            and self.ray_until.get(letter, -1) < now and not (effect == 'cold' and name == 'ice vortex')):
                        self.ray_until[letter] = now + 1
                        return self.queue(nh.Command.ZAP, ('what do you want',letter), ('direction',ord('h')))
            return ord('h')
        close = glyphs[max(0,y-3):y+4, max(0,x-3):x+4]
        if self.music_interval and now >= self.next_music and np.count_nonzero((close >= 0) & (close < nh.NUMMONS)) >= 2:
            horn = next((l for l,s in bag if 'bugle' in s or 'tooled horn' in s or 'leather drum' in s), None)
            if horn:
                self.next_music = now + self.music_interval
                return self.queue(nh.Command.APPLY, ('what do you want', horn), ('improvise', ord('y')))
        # All Sanctum walls are non-diggable. A secret door crossed on the way in is still a legal doorway.
        tools = [(l, s) for l, s in bag if not any(w in s for w in ('pick-axe','mattock','wand of digging'))]
        step = tower._move(obs, known, level, pos, landing, tools)
        if step in (nh.Command.OPEN, nh.Command.APPLY, nh.Command.KICK) and tower.prev_attempt:
            target = tower.prev_attempt[1]
            if known[target] in (O + 15, O + 16):
                self.last_door = level, target
        return step
