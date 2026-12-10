"""Post-Candelabrum play, using the map and object identifications learned on the way down."""
import numpy as np
from nle import nethack as nh
from astral_guidance import AstralDecisionTree

from .artifact_loot import ArtifactLoot
from .home_camp import HomeCamp
from .return_maze import ReturnMaze
from .maze_sectors import SectorSearch
from .observed_climb import ObservedClimb
from .postquest_upper_defense import UpperDefense
from .invocation_moat import InvocationMoat
from .postquest_home_trail import HomeTrail
from .postquest_home_food import HomeFood
from .sanctum_exit import SanctumExit
from .stone_field import Sanctuary, petrifier
from .ascent_route import AscentRoute
from .astral_finish import AstralOffering
from .deep_orb import DeepOrb
from .endgame import inventory, kind
from .expedition_defense import ExpeditionDefense, PETRIFY_OR_DRAIN
from .expedition_inventory import known_inventory, ObservedWands
from .gehennom_journey import GehennomJourney
from .tower_route import TowerRoute
from .wizard_approach import WizardApproach
from .wizard_scry import WizardScry


from elemental_departure import ElementalDeparture


from surface_provisions import SurfaceProvisions


from last_cockatrice import LastCockatrice


from earth_excavation import EarthExcavation


from plane_travel63 import PlaneTravel
from moving_stargate import MovingStargate
from court_liturgy import CourtLiturgy
from gate_preparation import GatePreparation


from gale_escape import GaleEscape


from elemental_compass import ElementalCompass


from portal_flight import PortalFlight


class FieldExpedition:
    def __init__(self, driver, observation, fresh_driver):
        self.planes = ElementalDeparture('conflict-freeze')
        self.surface = SurfaceProvisions('late')
        self.bird_stone = LastCockatrice('start')
        self.excavation = EarthExcavation('stand')
        self.gate_plan = GatePreparation('cure', 2)
        self.liturgy = CourtLiturgy('prompt')
        self.water_gate = MovingStargate('follow')
        self.plane_travel = PlaneTravel('floatpeacefight:lee:coast:bubble:nave')
        self.gale = GaleEscape('coin-south-bell-rush-ray-cure')
        self.compass = ElementalCompass('south:direct:now')
        self.flight = PortalFlight('high_east:coin:hold:evade')
        self.court_tree = AstralDecisionTree()
        self.original = driver
        self.driver = driver
        self.levels = getattr(driver._agent, 'levels', {})
        self.known = dict(driver._agent.inventory.item_manager.glyph_to_object)
        if fresh_driver:
            self.driver = type(driver)()
            self.driver.reset(observation)
            manager = self.driver._agent.inventory.item_manager
            for glyph, obj in self.known.items():
                manager.glyph_to_object[glyph] = obj
                manager.object_to_glyph[obj] = glyph
        self.equipment = DeepOrb()
        self.wands = ObservedWands()
        self.scry = WizardScry()
        self.defense = ExpeditionDefense()
        self.approach = WizardApproach()
        self.artifacts = ArtifactLoot()
        self.tower = TowerRoute()
        self.journey = GehennomJourney()
        self.journey.tower = self.tower
        self.trail = HomeTrail(True)
        self.seer = SectorSearch('parallel')
        self.upper = UpperDefense('shelter')
        self.home_camp = HomeCamp('food')
        self.home_food = HomeFood(2)
        self.last_unicorn = None
        self.bad_horns = set()
        self.observed_climb = ObservedClimb('checks')
        self.maze = ReturnMaze('frontier', 'conflict')
        self.exit = SanctumExit(0)
        self.moat = InvocationMoat('boots')
        self.temple_ready = False
        self.collector = Sanctuary(0, True, False, "royal")
        self.return_trip = None
        self.offering = AstralOffering()
        from .stone_temple_rush import TempleRush
        self.stone = TempleRush(15, True)
        from .sustain_temple import Sustain
        self.sustain = Sustain('ring-conflict')

    def act(self, raw):
        if self.return_trip is not None:
            self.seer.note(raw,self)
        self.trail.observe(raw)
        self.exit.observe(raw, self.tower)
        action = self._act(raw)
        prompt = bytes(raw['message']).split(b'\0',1)[0].lower()
        if b'what do you want to use or apply' in prompt:
            pick = int(nh.ACTIONS[action])
            if any(l==pick and 'unicorn horn' in label for l,label in inventory(raw)):
                self.last_unicorn = (pick,int(raw['blstats'][20]),int(raw['blstats'][25]))
        self.trail.after(raw, action)
        return action

    def _act(self, raw):
        self.wands.seen(raw, self.driver)
        obs = self.wands.annotate(known_inventory(raw, self.driver, self.known))
        chosen = self.court_tree.key(raw)
        if chosen is not None:
            self.wands.chosen(raw,chosen)
            return nh.ACTIONS.index(chosen)
        chosen = self.gate_plan.key(obs)
        if chosen is not None:
            self.wands.chosen(raw,chosen)
            return nh.ACTIONS.index(chosen)
        chosen = self.liturgy.key(obs)
        if chosen is not None:
            self.wands.chosen(raw,chosen)
            return nh.ACTIONS.index(chosen)
        chosen = self.water_gate.key(obs)
        if chosen is not None:
            self.wands.chosen(raw,chosen)
            return nh.ACTIONS.index(chosen)
        chosen = self.flight.key(obs,self)
        if chosen is not None:
            self.wands.chosen(raw,chosen)
            return nh.ACTIONS.index(chosen)
        chosen = self.compass.key(obs)
        if chosen is not None:
            self.wands.chosen(raw,chosen)
            return nh.ACTIONS.index(chosen)
        if int(raw['blstats'][12])==-2:
            chosen = self.gale.key(obs)
            if chosen is not None:
                self.wands.chosen(raw,chosen)
                return nh.ACTIONS.index(chosen)
        if int(raw['blstats'][12]) in (-2,-3,-4,-5):
            chosen = self.plane_travel.key(obs)
            if chosen is not None:
                self.wands.chosen(raw,chosen)
                return nh.ACTIONS.index(chosen)
        chosen = self.excavation.key(obs,self)
        if chosen is not None:
            self.wands.chosen(raw,chosen)
            return nh.ACTIONS.index(chosen)
        chosen = self.bird_stone.key(obs,self)
        if chosen is not None:
            self.wands.chosen(raw,chosen)
            return nh.ACTIONS.index(chosen)
        chosen=self.surface.key(obs,self)
        if chosen is not None:
            self.wands.chosen(raw,chosen)
            return nh.ACTIONS.index(chosen)
        if int(raw['blstats'][12])<0:
            chosen=self.planes.key(obs)
            if chosen is not None:
                self.wands.chosen(raw,chosen)
                return nh.ACTIONS.index(chosen)
        if self.last_unicorn is not None:
            former,when,condition = self.last_unicorn
            msg = bytes(obs['message']).split(b'\0',1)[0].lower()
            ill = nh.BL_MASK_FOODPOIS | nh.BL_MASK_TERMILL
            if int(obs['blstats'][20])-when<=1 and (any(w in msg for w in (b'feel much worse',b'feel deathly sick',b'slightly confused',b'world seems to tilt'))
                    or not condition & ill and int(obs['blstats'][25]) & ill):
                self.bad_horns.add(former)
            if int(obs['blstats'][20])-when>1:
                self.last_unicorn = None
        if self.bad_horns:
            rows = obs['inv_strs'].copy()
            for index,(letter,encoded_row) in enumerate(zip(obs['inv_letters'],obs['inv_strs'])):
                words = bytes(encoded_row).split(b'\0',1)[0]
                if int(letter) in self.bad_horns and b'unicorn horn' in words and b'cursed' not in words:
                    wording = b'a cursed unicorn horn'
                    rows[index].fill(0)
                    rows[index,:len(wording)] = np.frombuffer(wording,dtype=np.uint8)
            obs = dict(obs,inv_strs=rows)
        stats = obs['blstats']
        branch, depth = map(int, stats[23:25])
        gear = inventory(obs)
        if self.return_trip is None and any(kind(s) == 'amulet' for _, s in gear):
            self.return_trip = AscentRoute(self.levels)
            for floor, seen in self.trail.terrain.items():
                terrain = self.return_trip.motion.mem.setdefault(floor, np.zeros_like(seen))
                terrain[seen != 0] = seen[seen != 0]
        key = None
        if self.return_trip is None:
            if not self.temple_ready and any(petrifier(raw) and 'weapon in hand' in raw for _,raw in gear):
                self.temple_ready = True
                pass
            if self.temple_ready:
                key = self.sustain.key(obs, self.tower, True)
                if key is None:
                    key = self.stone.key(obs, self.tower)
            else:
                key = self.collector.key(obs, self.tower)
        if key is not None:
            self.wands.chosen(raw, key)
            return nh.ACTIONS.index(key)
        if self.return_trip is not None:
            trouble = int(stats[25]) & (nh.BL_MASK_SLIME | nh.BL_MASK_STONE | nh.BL_MASK_FOODPOIS | nh.BL_MASK_TERMILL)
            key = self.return_trip.key(obs) if trouble else None
            if key is None:
                key = self.home_camp.key(obs, self)
            if key is None:
                key = self.trail.screen(obs, self.return_trip)
            if key is None:
                key = self.home_food.key(obs, self)
            if key is None:
                key = self.observed_climb.key(obs,self)
            if key is None and (branch, depth) in self.trail.terrain:
                if self.moat.center is None:
                    on = np.argwhere(self.trail.terrain[branch, depth] == nh.GLYPH_CMAP_OFF+24)
                    if len(on) == 1:
                        self.moat.center = tuple(map(int,on[0]))
                key = self.moat.key(obs, self.tower, self.trail.terrain[branch, depth], self.return_trip)
            if key is None and self.return_trip and (branch,depth) != self.tower.sanctum:
                if (branch,depth) not in self.seer.searched:
                    self.seer.note(obs,self)
                if not self.seer.view.stage:
                    key = self.maze.gear(obs,self,(branch,depth),(int(stats[1]),int(stats[0])),gear,int(stats[20]))
                if key is None:
                    if not self.seer.view.stage:
                        key = self.upper.key(obs,self.tower)
                    if key is None:
                        key = self.seer.key(obs,self)
            if key is None:
                key = self.maze.key(obs,self)
            if key is None:
                key = self.trail.key(obs, self.tower)
            if key is None:
                key = self.exit.key(obs, self.tower)
            if key is None and int(stats[12]) == -5:
                key = self.offering.key(obs, self.return_trip)
            if key is None:
                key = self.return_trip.key(obs)
            if key is None:
                key = self.trail.fallback(obs, self.return_trip)
        elif branch in (1, 6) or self.journey.sick_escape:
            key = self.equipment.key(obs)
            if key is None:
                key = self.scry.key(obs, self.tower)
            if key is None:
                x, y = map(int, stats[:2])
                nearby = obs['glyphs'][max(0, y - 3):y + 4, max(0, x - 3):x + 4]
                if int(stats[25]) & nh.BL_MASK_STONE or np.isin(nearby, PETRIFY_OR_DRAIN).any():
                    key = self.defense.key(obs)
            if key is None:
                key = self.artifacts.key(obs)
            if key is None:
                key = self.journey.key(obs)
            if key is None and (branch == 6 or branch == 1 and depth >= 9):
                key = self.tower.key(obs)
            if key is None:
                key = self.approach.key(obs, self.tower)
        if key is not None:
            self.wands.chosen(raw, key)
            return nh.ACTIONS.index(key)
        action = self.driver.act(raw)
        self.wands.chosen(raw, int(nh.ACTIONS[action]))
        if self.return_trip is None and self.journey.skip_legacy_descent(obs, int(nh.ACTIONS[action])):
            return nh.ACTIONS.index(nh.Command.ESC)
        return action

    def close(self):
        if self.driver is not self.original:
            self.driver.close()
