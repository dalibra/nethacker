"""Post-Candelabrum play, using the map and object identifications learned on the way down."""
import numpy as np
from nle import nethack as nh

from .artifact_loot import ArtifactLoot
from .ascent_route import AscentRoute
from .astral_finish import AstralOffering
from .deep_orb import DeepOrb
from .endgame import inventory, kind
from .expedition_defense import ExpeditionDefense, PETRIFY_OR_DRAIN
from .expedition_inventory import known_inventory, ObservedWands
from .gehennom_journey import GehennomJourney
from .tower_route import TowerRoute
from .sanctum_exit import SanctumExit
from .wizard_approach import WizardApproach
from .postquest_sanctum import Sanctuary
from .postquest_return import AmuletReturn
from .invocation_moat import InvocationMoat
from .postquest_upper_defense import UpperDefense
from .postquest_home_food import HomeFood
from .postquest_home_stone import HomeStone
from .postquest_home_relic import HomeRelic
from .postquest_home_aid import HomeAid
from .postquest_home_rooms import HomeRooms
from .postquest_home_stores import HomeStores
from .postquest_home_bird import HomeBird
from .postquest_home_shelter import HomeShelter
from .wizard_scry import WizardScry


class FieldExpedition:
    def __init__(self, driver, observation, fresh_driver):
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
        self.sanctuary = Sanctuary(7, True, True, 'all', True, True, True)
        self.scry = WizardScry()
        self.defense = ExpeditionDefense()
        self.approach = WizardApproach()
        self.artifacts = ArtifactLoot()
        self.tower = TowerRoute()
        self.journey = GehennomJourney()
        self.journey.tower = self.tower
        self.exit = SanctumExit(0)
        self.amulet_escape = AmuletReturn(5, 78, False, True, True, True)
        self.home_shelter=HomeShelter('music')
        self.home_bird=HomeBird(3,'recover')
        self.home_stores=HomeStores('flasks')
        self.home_rooms=HomeRooms('court')
        self.home_aid=HomeAid(None)
        self.home_relic=HomeRelic(6)
        self.home_stone=HomeStone(2)
        self.food = HomeFood(3)
        self.home_departed = False
        self.upper_defense = UpperDefense('shelter')
        self.moat = InvocationMoat('ice')
        self.amulet_escape.sustain = True
        self.return_trip = None
        self.offering = AstralOffering()

    def act(self, raw):
        self.wands.seen(raw, self.driver)
        obs = self.wands.annotate(known_inventory(raw, self.driver, self.known))
        stats = obs['blstats']
        branch, depth = map(int, stats[23:25])
        gear = inventory(obs)
        self.exit.observe(obs, self.tower)
        if self.return_trip is None and any(kind(s) == 'amulet' for _, s in gear):
            self.return_trip = AscentRoute(self.levels)
            for key, seen in self.exit.levels.items():
                terrain = self.return_trip.motion.mem.setdefault(key, np.zeros_like(seen))
                terrain[seen != 0] = seen[seen != 0]
        key = None
        if self.return_trip is not None:
            if not self.home_departed and self.tower.sanctum is not None and (branch,depth)!=self.tower.sanctum and not any(obs['misc']):
                self.home_departed=True
                previous=self.amulet_escape
                self.amulet_escape=AmuletReturn(previous.music,previous.rest,previous.direct,previous.corner,previous.carry_stone,previous.range_vortex)
                self.amulet_escape.sustain=previous.sustain
                self.return_trip=AscentRoute({})
                self.exit=type(self.exit)(self.exit.music_interval)
                self.exit.observe(obs,self.tower)
            if self.home_departed and hasattr(self, "observed_trail"):
                key = self.observed_trail.screen(obs,self.return_trip)
            if key is None:
                key=self.home_rooms.modal(obs,self)
            if key is None:
                key=self.home_aid.key(obs,self)
            if key is None:
                key=self.home_bird.key(obs,self)
            if key is None:
                key=self.home_stores.key(obs,self)
            if key is None:
                key=self.home_shelter.key(obs,self)
            if key is None:
                key=self.home_rooms.key(obs,self)
            if key is None:
                key=self.home_relic.key(obs,self)
            if key is None:
                key = self.home_stone.key(obs,self)
            if key is None:
                key = self.food.key(obs,self)
            if key is None and not self.amulet_escape.prompts and hasattr(self,"observed_trail"):
                key = self.observed_trail.evade(obs,self,'room')
            if key is None and not self.amulet_escape.prompts:
                key = self.upper_defense.key(obs,self.tower)
            if key is None:
                key = self.amulet_escape.key(obs,self.tower,self.return_trip)
            if key is None and hasattr(self, "observed_trail"):
                key = self.observed_trail.forage(obs,self)
            if key is None and (branch, depth) in self.exit.levels:
                key = self.moat.key(obs,self.tower,self.exit.levels[branch,depth],self.return_trip)
            if key is None and hasattr(self, "observed_trail"):
                key = self.observed_trail.key(obs,self.tower)
            if key is None and hasattr(self, "observed_trail"):
                key = self.observed_trail.survey(obs,self.return_trip,self.tower,'flank')
            if key is None:
                key = self.exit.key(obs, self.tower)
            if int(stats[12]) == -5:
                key = self.offering.key(obs, self.return_trip)
            if key is None:
                key = self.return_trip.key(obs)
            if key is None and hasattr(self, "observed_trail"):
                key = self.observed_trail.fallback(obs,self.return_trip)
        elif branch in (1, 6) or self.journey.sick_escape:
            key = self.sanctuary.key(obs, self.tower)
            if key is None:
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
