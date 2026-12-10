"""Advance a gloved carrier of a visible petrifier through the high temple's observed door."""
import numpy as np
from nle import nethack as nh

from .endgame import inventory, kind, position, text
from .stone_field import BIRDS, PRIEST, STONE_PROOF, Sanctuary, petrifier
from .tower_route import DIRECTIONS, O, distance


class TempleRush(Sanctuary):
    def __init__(self, block, clear_first):
        super().__init__(0, True, False, "royal")
        self.block = block
        self.clear_first = clear_first
        self.tried_move = None
        self.boss_at = None

    def key(self, obs, tower):
        level, pos = position(obs)
        bag = inventory(obs)
        blade = next(((letter, raw) for letter, raw in bag if petrifier(raw)), None)
        if (level != tower.sanctum or blade is None or
                not any(("gloves" in s or "gauntlets" in s) and "being worn" in s for _, s in bag)):
            return super().key(obs, tower)
        if any(kind(s) == "amulet" for _,s in bag):
            return None
        msg = text(obs["message"]).lower()
        now = int(obs["blstats"][nh.NLE_BL_TIME])
        if self.tried_move and any(w in msg for w in ("behind the boulder","why you cannot move it",
                                                      "intact doorway","really attack","in your way")):
            old, target = self.tried_move
            if old == pos:
                tower.blocked[level, target] = now + 45
                self.avoid[target] = now + 45
        if "really attack" in msg and "[yn" in msg:
            return ord("n")
        if self.boss_at and "high priest" in msg and any(t in msg for t in ("turns to stone","is killed","dies")):
            tower.drop_goals[level] = self.boss_at
            tower.book_loot.witnessed_amulets.add((level,self.boss_at))
            tower.book_loot.floor[level,self.boss_at] = "amulet"
        if level in tower.drop_goals or tower.book_loot.phase:
            return tower.key(obs)
        if self.prompts:
            if obs["misc"][2]:
                return ord(" ")
            word, key = self.prompts.pop(0)
            if word in msg:
                return key
            self.prompts.clear()
        if tower.held_keys:
            return tower._next_prompt(obs)
        if obs["misc"][2]:
            return ord(" ")
        if any(obs["misc"]):
            return None
        if "weapon in hand" not in blade[1]:
            return self.keys(nh.Command.WIELD,("what do you want",blade[0]))
        terrain = tower._update(obs, level, pos)
        layout = tower._layout(level,pos,terrain)
        if layout is None:
            return None
        top, left = layout[1]
        inside = top+7 <= pos[0] <= top+10 and left+15 <= pos[1] <= left+21
        tower.priest_angry |= inside or "infidel" in msg or "desecrate" in msg
        glyphs = obs["glyphs"]
        clergy = [tuple(map(int,p)) for p in np.argwhere(glyphs == PRIEST)]
        if clergy:
            self.boss_at = min(clergy,key=lambda p:distance(pos,p))
            if tower.priest_angry:
                tower.last_boss[level] = self.boss_at
                if distance(pos, self.boss_at) == 1:
                    self.tried_move = pos,self.boss_at
                    dy,dx = self.boss_at[0]-pos[0], self.boss_at[1]-pos[1]
                    return ord(DIRECTIONS[dy,dx])
        if self.clear_first:
            targets=[]
            for (dy,dx),key in DIRECTIONS.items():
                p=pos[0]+dy,pos[1]+dx
                if not (0<=p[0]<glyphs.shape[0] and 0<p[1]<glyphs.shape[1]):
                    continue
                g=int(glyphs[p])
                if 0 <= g < nh.NUMMONS and g not in STONE_PROOF and g not in BIRDS and g!=PRIEST and self.avoid.get(p,-1)<=now:
                    targets.append((0 if g==PRIEST else 1, key, p))
            if targets:
                _,key,p=min(targets)
                self.tried_move=pos,p
                return ord(key)
        walls = [p for p, tile in layout[2].items() if tile=="?"]
        doors = [p for p in walls if O + 12 <= terrain[p] <= O + 16 or terrain[p] in (O+19,O+20)]
        if doors:
            entrance=min(doors,key=lambda p:distance(pos,p))
            tower.temple_stone.update((level,p) for p in walls if p != entrance)
        if not doors and not inside:
            return tower._sanctum_action(obs,terrain,layout,level,pos,bag,{kind(s) for _,s in bag})
        goal = self.boss_at if tower.priest_angry and self.boss_at else (top+8,left+18)
        step = tower._move(obs,terrain,level,pos,goal,bag)
        if step is not None:
            delta=next((v for v,k in DIRECTIONS.items() if ord(k)==step),None)
            if delta is not None:
                self.tried_move=pos,(pos[0]+delta[0],pos[1]+delta[1])
            return step
        return None
