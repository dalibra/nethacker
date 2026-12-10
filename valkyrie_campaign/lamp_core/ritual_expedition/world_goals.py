"""Select known candle shelves and branch staircases from lamp_core's visited level graph."""

from nle import nethack as nh
import numpy as np

from .artifact_loot import candle_count
from .endgame import Intent, inventory, kind, position


class WorldGoals:
    def __init__(self):
        self.trying = None
        self.wrong_stairs = set()
        self.sweeps = {}

    def intent(self, agent):
        obs = agent._observation
        level, pos = position(obs)
        if not (
            level[0] == 2
            and level[1] in (3, 4)
            or level[0] == 1
            and 8 <= level[1] <= 13
            or level[0] == 6
        ):
            return None
        bl = agent.blstats
        if bl.hitpoints <= max(8, bl.max_hitpoints // 3):
            return None
        world = agent.current_level()
        bag = inventory(obs)
        held = {kind(s) for _, s in bag}
        if "amulet" in held:
            return None
        if self.trying is not None:
            origin, source = self.trying
            if level != origin:
                self.trying = None
                if level[0] == 1 and level[1] == origin[1] - 1:
                    self.wrong_stairs.add((origin, source))
                    return Intent("down")
        if level[0] == 2:
            if bl.gold < 10 or candle_count(bag) >= 7 or not world.shop_interior.any():
                return None
            # A shopkeeper bars entry when a mining tool is carried.
            if not world.shop_interior[pos] and agent._carries_digging_tool():
                return None
            glyphs = obs["glyphs"]
            shelves = (
                np.isin(glyphs, [nh.GLYPH_OBJ_OFF + 199, nh.GLYPH_OBJ_OFF + 200])
                & world.shop_interior
            )
            candidates = []
            for y, x in zip(*shelves.nonzero()):
                p = int(y), int(x)
                if (
                    p == pos
                    or agent.global_logic.endgame.failed.get(
                        ((level, pos), Intent("walk", point=p)), -1
                    )
                    > bl.time
                ):
                    continue
                items = world.items[p]
                if items and all(
                    kind(i.text or "") != "candles" or i.price and i.price > bl.gold
                    for i in items
                ):
                    continue
                candidates.append(p)
            if not candidates:
                return None
            dis = agent.bfs()
            candidates = [p for p in candidates if 0 < dis[p] <= 10]
            if candidates:
                return Intent("walk", point=min(candidates, key=lambda p: (dis[p], p)))
            return None
        if level[0] == 6:
            if "holder" not in held or candle_count(bag) < 7:
                return None
            down = world.get_stairs(down=True)
            if pos in down:
                return Intent("down")
            if down:
                d = agent.bfs()
                pts = [p for p in down if d[p] > 0]
                if pts:
                    return Intent("walk", point=min(pts, key=lambda p: d[p]))
            return None
        if not (9 <= level[1] <= 13) or "holder" in held:
            return None
        upstairs = world.get_stairs(up=True)
        discovered_main = any(
            dest and dest[0][0] == 1 and dest[0][1] == level[1] - 1
            for dest in upstairs.values()
        )
        candidates = [
            p
            for p, dest in upstairs.items()
            if (level, p) not in self.wrong_stairs
            and (
                dest
                and dest[0][0] == 6
                or dest is None
                and (len(upstairs) > 1 or discovered_main or "bell" in held)
            )
        ]
        if pos in candidates:
            self.trying = level, pos
            return Intent("up")
        if candidates:
            dis = agent.bfs()
            pts = [p for p in candidates if dis[p] > 0]
            if pts:
                return Intent("walk", point=min(pts, key=lambda p: dis[p]))
        # Try a bounded sweep of each candidate level before the speed-oriented deep diver moves on.
        since = self.sweeps.setdefault(level, int(bl.time))
        # A quest-complete hero can test an unlabelled upstairs and return through it if it leads to the previous maze.
        # Let exploration find the second stair in these large dark levels before the speed-oriented diver digs through.
        budget = (
            250
            if "bell" in held and any("orb of fate" in raw for _, raw in bag)
            else 45
        )
        if bl.time - since < budget and len(upstairs) < 2:
            return Intent("explore")
        return None
