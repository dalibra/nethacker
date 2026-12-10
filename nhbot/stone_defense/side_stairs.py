"""Remember the destination of a staircase that led into an optional branch."""
from nle import nethack as nh
from .endgame import position, text


class SideStairs:
    def __init__(self):
        self.rejected = set()
        self.pending = None
        self.entry = None
        self.drop = None

    def restore(self, transitions):
        for _, origin, destination, arrival in transitions:
            if origin[0] not in (0, 1, 7) and destination[0] in (0, 1):
                self.rejected.add((tuple(destination), tuple(arrival)))

    def observe(self, obs, field):
        level, pos = position(obs)
        now = int(obs["blstats"][20])
        if self.pending:
            before, at, turn, key = self.pending
            if level != before and now - turn <= 2:
                if before[0] in (0,1) and level[0] not in (0,1,7) and key == ord("<"):
                    self.rejected.add((before, at))
                    self.entry = level, pos
                elif before[0] not in (0,1,7) and level[0] in (0,1) and key == ord(">"):
                    self.rejected.add((level,pos))
                    self.entry = None
                self.pending = None
            elif now - turn > 2:
                self.pending = None
        marks = [q for floor,q in self.rejected if floor == level]
        if not marks:
            return obs
        trail = field.trail
        floor_glyph = nh.GLYPH_CMAP_OFF + 19
        upstairs = nh.GLYPH_CMAP_OFF + 23
        glyphs = obs["glyphs"]
        for q in marks:
            trail.false_stairs.add((level,q))
            trail.stairs[level].discard(q)
            for memory in (trail.terrain, field.exit.levels):
                if level in memory:
                    memory[level][q] = floor_glyph
            if field.return_trip is not None:
                route = field.return_trip
                route.bad_stairs.add((level,q))
                if level in route.motion.mem:
                    route.motion.mem[level][q] = floor_glyph
            if int(glyphs[q]) == upstairs:
                if glyphs is obs["glyphs"]:
                    glyphs = glyphs.copy()
                glyphs[q] = floor_glyph
        return dict(obs,glyphs=glyphs) if glyphs is not obs["glyphs"] else obs

    def departure(self, raw, action):
        level, pos = position(raw)
        now = int(raw["blstats"][20])
        key = int(nh.ACTIONS[action])
        msg = text(raw["message"]).lower()
        if key in (ord("<"),ord(">")) and "direction" not in msg and not any(raw["misc"]):
            self.pending = level, pos, now, key

    def key(self, obs):
        if self.entry == position(obs) and not any(obs["misc"]):
            return ord(">")
        return None
