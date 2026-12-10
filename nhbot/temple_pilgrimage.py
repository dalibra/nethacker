"""Change equipment and navigation tactics when the Book and its staircase are observed."""
from collections import deque
from importlib import import_module
from nle import nethack as nh
from .pilgrimage_terrain import PilgrimageTerrain

BOULDER = nh.GLYPH_OBJ_OFF + next(i for i in range(nh.NUM_OBJECTS) if nh.OBJ_NAME(nh.objclass(i)) == 'boulder')


class TemplePilgrimage:
    def __init__(self):
        self.policy = None
        self.history = PilgrimageTerrain()
        self.stage = 0
        self.sanctum = None
        self.learned = {}
        self.steps = deque(maxlen=33)
        self.search_floor = None
        self.crossing_entry = None

    def before(self, initial, obs):
        level = tuple(map(int, obs['blstats'][23:25]))
        if self.stage == 0:
            if level[0] != 1 or any(obs['misc']):
                return
            gear = obs['inv_strs'].tobytes().lower()
            if b'book of the dead' not in gear and b'papyrus spellbook' not in gear:
                return
            manager = initial._driver._agent.inventory.item_manager
            self.learned = {g: o for g, o in manager.glyph_to_object.items() if o.name}
            self.change(initial, obs, 'book_ritual_policy')
            self.stage = 1
        elif self.stage == 1:
            if self.sanctum is None and b'top of a stairwell leading down' in bytes(obs['message']).lower():
                self.sanctum = level[0], level[1] + 1
            if self.sanctum == level:
                self.change(initial, obs, 'high_temple_policy')
                from nhbot.high_temple.field_expedition import FieldExpedition
                self.policy._field = FieldExpedition(self.policy._driver, obs, False)
                self.policy._field.tower.sanctum = level
                self.stage = 2
        elif self.history.entry is not None and level[0] == self.sanctum[0]:
            if b'amulet of yendor' not in obs['inv_strs'].tobytes().lower():
                return
            distance = self.sanctum[1] - level[1]
            if self.stage == 2 and distance == 1:
                b = obs['blstats']
                x, y = map(int, b[:2])
                msg = bytes(obs['message']).lower()
                near = obs['glyphs'][max(0,y-1):y+2,max(0,x-1):x+2]
                # A fed and healthy hero can leave food behind and concentrate on
                # getting around an obstructed corridor once the fight is over.
                if (int(b[21]) == 0 and int(b[10])*10 >= int(b[11])*9
                        and (b'try to move the boulder, but in vain' in msg or b'you kill' in msg and (near == BOULDER).any())):
                    self.return_to_stairs(initial, obs, level, 'return_maze_policy', 'return_path')
            elif self.stage == 3 and distance >= 2:
                self.return_to_stairs(initial, obs, level, 'hover_return_policy', 'hover_return')
            elif self.stage == 4 and distance >= 4:
                self.return_to_stairs(initial, obs, level, 'upper_maze_policy', 'upper_maze')
            elif self.stage == 5 and distance >= 6:
                self.search_floor = level
                self.return_to_stairs(initial, obs, level, 'stair_search_policy', 'stair_search')
            elif self.stage == 6 and level == self.search_floor:
                b = obs['blstats']
                if not int(b[25]) & nh.BL_MASK_HALLU and (obs['glyphs'] == nh.GLYPH_CMAP_OFF+23).any():
                    self.return_to_stairs(initial, obs, level, 'stair_dig_policy', 'stair_dig')
            elif self.stage == 7 and distance >= 9:
                self.return_to_stairs(initial, obs, level, 'stair_search_policy', 'stair_search')
            elif self.stage == 8 and distance >= 10:
                b = obs['blstats']
                # A wounded hero walking back and forth is still gaining health.
                if int(b[10]) < int(b[11]):
                    self.steps.clear()
                    return
                square = tuple(map(int,b[:2]))
                if self.steps and self.steps[-1][0] != level:
                    self.steps.clear()
                self.steps.append((level,square,int(b[20])))
                if len(self.steps) == self.steps.maxlen and self.steps[-1][2] - self.steps[0][2] >= 20:
                    route = [entry[1] for entry in self.steps]
                    if len(set(route)) == 2 and all(a != b for a,b in zip(route,route[1:])):
                        self.return_to_stairs(initial, obs, level, 'escape_loop_policy', 'escape_loop')
            elif self.stage == 9 and distance >= 11:
                self.crossing_entry = level, tuple(map(int, obs['blstats'][:2]))
                self.return_to_stairs(initial, obs, level, 'return_maze_policy', 'return_path')
            elif self.stage == 10 and level == self.crossing_entry[0]:
                x, y = map(int, obs['blstats'][:2])
                start_x, start_y = self.crossing_entry[1]
                if max(abs(x - start_x), abs(y - start_y)) >= 26:
                    self.return_to_stairs(initial, obs, level, 'far_corridor_policy', 'far_corridor')

    def return_to_stairs(self, initial, obs, level, wrapper, package):
        self.change(initial, obs, wrapper)
        expedition = import_module('nhbot.' + package + '.field_expedition').FieldExpedition
        self.policy._field = expedition(self.policy._driver, obs, False)
        self.history.restore(self.policy._field, level)
        self.stage += 1

    def change(self, initial, obs, module):
        old = self.policy
        new = import_module(module).make_agent()
        new.reset(obs)
        if new._driver is None:
            new._probe = None
            new._start(obs, initial._journey_identity)
        known = new._driver._agent.inventory.item_manager
        known.glyph_to_object.update(self.learned)
        known.object_to_glyph.update({o: g for g, o in self.learned.items()})
        if old is None:
            initial._close_initial()
        else:
            old.close()
        self.policy = new
