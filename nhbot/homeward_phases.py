"""Carry the observed descent map into the changing terrain of the return journey."""
from copy import deepcopy
from importlib import import_module

from nle import nethack as nh

from .ritual_expedition.endgame import position
from .return_moat.postquest_home_trail import HomeTrail

ORCUS = next(i for i in range(nh.NUMMONS) if nh.permonst(i).mname == "Orcus")


class HomewardPhases:
    gather_on_ascent = False
    # The moat occupies the first return floor. Further up, open mazes and
    # a potentially long stretch without provisions need different tactics.
    phases = ((1, 'return_moat'), (3, 'return_maze'), (9, 'return_food'), (11, 'return_fortress'))
    # Measured from the first floor above the Book cache. Rebuild short-range
    # priorities after each ascent while preserving the map of the descent.
    upper_phases = ((1, 'return_halls'), (3, 'return_corridors'), (5, 'return_halls'),
                    (6, 'return_halls'), (7, 'return_upper_rooms'), (8, 'return_corridors'),
                    (15, 'return_rooms'))

    def __init__(self):
        self.history = HomeTrail(True)
        self.sanctum = None
        self.landing = None
        self.book_floor = None
        self.identified = None
        self.phase = 0
        self.city = None
        self.past_city = False
        self.branch_gate = None
        self.left_branch_behind = False
        self.left_gatehouse = False
        self.duke_floor = None
        self.crossing_swamp = False
        self.reached_valley = False
        self.back_in_dungeon = False
        self.castle = None
        self.island = None
        self.island_search = None
        self.checked_islands = {}
        self.past_medusa = False
        self.rooms = None
        self.left_book = False
        self.above_cache = None
        self.upper_phase = 0
        self.bird_seen = {}
        self.supplies_started = False
        self.fall_from = None
        self.fall_arrivals = set()

    def after(self, obs, action):
        level, square = position(obs)
        notice = bytes(obs['message']).split(b'\0',1)[0].lower()
        now = int(obs['blstats'][20])
        if any(phrase in notice for phrase in (b'you fall through', b'gaping hole under you', b'trap door opens up under you')):
            self.fall_from = level, now
        if self.history.previous is not None and self.history.previous[0] != level and self.fall_from is not None:
            origin, when = self.fall_from
            if origin == self.history.previous[0] and now - when <= 3:
                self.fall_arrivals.add((level, square))
            self.fall_from = None
        if self.past_city and level[0] == 6 and self.history.previous is not None:
            old, _ = self.history.previous
            if old[0] == 1:
                self.branch_gate = old
        if self.book_floor is None and level[0] == 1:
            message = bytes(obs['message']).split(b'\0', 1)[0].lower()
            if b' - ' in message and (b'book of the dead' in message or b'papyrus spellbook' in message):
                self.book_floor = level
        if self.sanctum == level and self.landing is None:
            self.landing = square
        self.history.observe(obs)
        self.history.after(obs, action)
        if self.sanctum is None and b'top of a stairwell leading down' in bytes(obs['message']).lower():
            self.sanctum = level[0], level[1] + 1

    def before(self, bot, obs):
        if self.landing is None:
            return
        if self.upper_phase == len(self.upper_phases):
            if self.gather_on_ascent and not self.supplies_started:
                self.consider_provisions(bot,obs)
            return
        level, square = position(obs)
        if any(obs['misc']):
            return
        if b'amulet of yendor' not in obs['inv_strs'].tobytes().lower():
            return
        if self.past_medusa:
            if level[0] != 0:
                return
            if self.left_book:
                distance = self.above_cache[1] - level[1]
                selected = None
                while self.upper_phase < len(self.upper_phases) and self.upper_phases[self.upper_phase][0] <= distance:
                    selected = self.upper_phases[self.upper_phase][1]
                    self.upper_phase += 1
                if selected is not None:
                    self.change_tactics(bot, obs, selected)
            elif self.rooms is None and self.island[1] - level[1] >= 3:
                self.rooms = level
                self.change_tactics(bot, obs, 'return_rooms')
            elif self.rooms is not None and level[1] < self.rooms[1]:
                gear = obs['inv_strs'].tobytes().lower()
                if b'papyrus spellbook' not in gear and b'book of the dead' not in gear:
                    self.left_book = True
                    self.above_cache = level
                    self.change_tactics(bot, obs, 'return_maze')
            return
        if self.back_in_dungeon:
            if level[0] != 0 or level[1] >= self.castle[1]:
                return
            if self.island is not None:
                if level[1] < self.island[1]:
                    self.past_medusa = True
                    self.change_tactics(bot, obs, 'return_maze')
                return
            now = int(obs['blstats'][20])
            if now - self.checked_islands.get(level,-1000) >= 12:
                if self.island_search is None:
                    from .return_medusa.postquest_home_main import HomeMain
                    self.island_search = HomeMain('patrol')
                self.checked_islands[level] = now
                layout = self.island_search.detect(level, self.history.terrain.get(level), square)
                if layout is not None:
                    self.island = level
                    self.change_tactics(bot, obs, 'return_medusa')
            return
        if self.reached_valley:
            if level[0] == 0:
                self.back_in_dungeon = True
                self.castle = level
                self.change_tactics(bot, obs, 'return_castle')
            return
        if level[0] != self.sanctum[0]:
            return
        if self.crossing_swamp:
            if level[1] == 1:
                self.reached_valley = True
                self.change_tactics(bot, obs, 'return_valley')
            return
        if self.duke_floor is not None:
            if level[1] < self.duke_floor[1]:
                # The upper route checks the observed terrain before using water-walking boots.
                self.crossing_swamp = True
                self.change_tactics(bot, obs, 'return_swamp')
            return
        if self.left_gatehouse:
            if b'asmodeus vanishes' in bytes(obs['message']).lower():
                self.duke_floor = level
                self.change_tactics(bot, obs, 'return_outer_gate')
            return
        if self.left_branch_behind:
            gate = getattr(bot._field, 'demon_pass', None)
            if gate is not None and (level[0], level[1] + 1) in gate.known:
                self.left_gatehouse = True
                self.change_tactics(bot, obs, 'return_stone_maze')
            return
        if self.past_city:
            if self.branch_gate is not None and level[1] < self.branch_gate[1]:
                self.left_branch_behind = True
                self.change_tactics(bot, obs, 'return_from_vlad')
            return
        if self.city is not None:
            if level[1] < self.city[1]:
                self.past_city = True
                self.change_tactics(bot, obs, 'return_branches')
            return
        if (obs['glyphs'] == ORCUS).any() and not int(obs['blstats'][25]) & nh.BL_MASK_HALLU:
            self.city = level
            self.change_tactics(bot, obs, 'return_demon_city')
            return
        if self.phase == len(self.phases):
            return
        distance, package = self.phases[self.phase]
        if self.sanctum[1] - level[1] < distance:
            return
        self.phase += 1
        self.change_tactics(bot, obs, package)

    def change_tactics(self, bot, obs, package):
        family = __package__ + '.' + package
        trail_class = import_module(family + '.postquest_home_trail').HomeTrail
        if package in ('return_outer_gate', 'return_swamp', 'return_valley', 'return_castle', 'return_medusa', 'return_rooms', 'return_halls', 'return_corridors', 'return_upper_rooms','return_supplies'):
            new_trail = trail_class(True, recognize_branches=True, verify_landings=True)
            new_trail.fall_arrivals.update(self.fall_arrivals)
        elif package in ('return_branches', 'return_from_vlad', 'return_stone_maze'):
            new_trail = trail_class(True, recognize_branches=True)
        else:
            new_trail = trail_class(True)
        for name in ('paths', 'stairs', 'terrain', 'visits'):
            getattr(new_trail, name).update(deepcopy(getattr(self.history, name)))
        if hasattr(new_trail, 'wizard_top'):
            new_trail.wizard_top = self.book_floor
        new_trail.previous = self.history.previous
        new_trail.down = self.history.down

        old_driver = bot._driver
        if self.identified is None:
            learned = old_driver._agent.inventory.item_manager.glyph_to_object
            self.identified = {g: obj for g, obj in learned.items() if obj.name}
        driver = type(old_driver)()
        driver.reset(obs)
        manager = driver._agent.inventory.item_manager
        manager.glyph_to_object.update(self.identified)
        manager.object_to_glyph.update({obj: g for g, obj in self.identified.items()})
        if bot._field is not None:
            bot._field.close()
        for name, existing in bot._drivers.items():
            if existing is old_driver:
                bot._drivers[name] = driver
        old_driver.close()
        bot._driver = driver
        bot._observed_trail = new_trail
        bot._ritual_lift = import_module(family + '.invocation_lift').InvocationLift()
        bot._field = import_module(family + '.book_mission').prepare_ritual(driver, None, obs)
        tower = bot._field.tower
        tower.sanctum = self.sanctum
        tower.landing[self.sanctum] = self.landing
        remembered = self.history.terrain[self.sanctum].copy()
        remembered[self.landing] = nh.GLYPH_CMAP_OFF + 23
        tower.mem[self.sanctum] = remembered
        tower._layout(self.sanctum, self.landing, remembered)

    def consider_provisions(self,bot,obs):
        import numpy as np
        b=obs['blstats']
        if int(b[23])!=0 or any(obs['misc']) or int(b[25]) & (nh.BL_MASK_HALLU | nh.BL_MASK_BLIND):
            return
        level,square=position(obs)
        y,x=square
        near=obs['glyphs'][max(0,y-7):y+8,max(0,x-7):x+8]
        if not hasattr(self,'bird_types'):
            self.bird_types=tuple(i for i in range(nh.NUMMONS) if nh.permonst(i).mname in ('cockatrice','chickatrice'))
        if np.isin(near,self.bird_types).any():
            now=int(b[20])
            old=self.bird_seen.get(level)
            self.bird_seen[level]=now
            if old is not None and now-old>=15:
                self.supplies_started=True
                self.change_tactics(bot,obs,'return_supplies')
