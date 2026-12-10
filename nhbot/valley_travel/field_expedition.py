"""Post-Candelabrum play, using the map and object identifications learned on the way down."""
import numpy as np
from nle import nethack as nh

from .prepared_swamp import PreparedSwamp
from .artifact_loot import ArtifactLoot
from .home_camp import HomeCamp
from .return_equipment import ReturnEquipment
from .direct_stair import DirectStair
from .retreat_giants import Retreat
from .hover_return import HoverReturn
from .survey_rest import SurveyRest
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


from .covetous_ferry import CovetousFerry


from .valley_ferry import ValleyFerry


class FieldExpedition:
    def __init__(self, driver, observation, fresh_driver):
        self.prepared = PreparedSwamp('stairs-inside')
        self.ferry = CovetousFerry('only')
        self.valley_ferry = ValleyFerry('camp-blade')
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
        self.maintenance = ReturnEquipment('cure-armor')
        self.wands = ObservedWands()
        self.scry = WizardScry()
        self.defense = ExpeditionDefense()
        self.approach = WizardApproach()
        self.artifacts = ArtifactLoot()
        self.tower = TowerRoute()
        self.journey = GehennomJourney()
        self.journey.tower = self.tower
        self.trail = HomeTrail(True)
        self.seer = SectorSearch('edge-cautious')
        self.upper = UpperDefense('shelter')
        self.home_camp = HomeCamp('food')
        self.home_food = HomeFood(2)
        self.quick_stair = DirectStair('path')
        self.retreat = Retreat('draft')
        self.quarters = SurveyRest('walk')
        self.hover = HoverReturn('trail')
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
        urgent = self.valley_ferry.key(obs, self)
        if urgent is not None:
            self.wands.chosen(raw, urgent)
            return nh.ACTIONS.index(urgent)
        urgent = self.ferry.key(obs, self)
        if urgent is not None:
            self.wands.chosen(raw, urgent)
            return nh.ACTIONS.index(urgent)
        cure = self.prepared.key(obs,self)
        if cure is not None:
            self.wands.chosen(raw,cure)
            return nh.ACTIONS.index(cure)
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
        if self.return_trip is not None:
            obs = self.maintenance.prepare(obs)
            immediate = self.maintenance.key(obs)
            if immediate is not None:
                return nh.ACTIONS.index(immediate)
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
            direct = self.quick_stair.key(obs,self)
            if direct is not None:
                self.wands.chosen(raw,direct)
                return nh.ACTIONS.index(direct)
            trouble = int(stats[25]) & (nh.BL_MASK_SLIME | nh.BL_MASK_STONE | nh.BL_MASK_FOODPOIS | nh.BL_MASK_TERMILL)
            key = self.return_trip.key(obs) if trouble else None
            if key is None:
                key = self.hover.key(obs,self)
            if key is None:
                key = self.retreat.key(obs,self)
            if key is None:
                key = self.home_camp.key(obs, self)
            if key is None:
                key = self.trail.screen(obs, self.return_trip)
            if key is None:
                key = self.home_food.key(obs, self)
            if key is None:
                key = self.quarters.key(obs,self)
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
