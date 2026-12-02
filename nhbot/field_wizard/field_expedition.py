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
from .wizard_approach import WizardApproach
from .postquest_moat import MoatGuard
from .wizard_scry import WizardScry
from .postquest_duel import DuelKit
from .wizard_duel import WizardDuel


class FieldExpedition:
    def __init__(self, driver, observation, fresh_driver, prior_knowledge):
        self.original = driver
        self.driver = driver
        self.levels = getattr(driver._agent, 'levels', {})
        self.known = dict(prior_knowledge)
        self.known.update(driver._agent.inventory.item_manager.glyph_to_object)
        if fresh_driver:
            self.driver = type(driver)()
            self.driver.reset(observation)
            manager = self.driver._agent.inventory.item_manager
            for glyph, obj in self.known.items():
                manager.glyph_to_object[glyph] = obj
                manager.object_to_glyph[obj] = glyph
        self.equipment = DeepOrb()
        self.wands = ObservedWands()
        self.moat = MoatGuard(3, True, True)
        self.scry = WizardScry()
        self.defense = ExpeditionDefense()
        self.duel_kit = DuelKit(None, True, False, False, 'shelter', False, False)
        self.duel = WizardDuel()
        self.approach = WizardApproach()
        self.artifacts = ArtifactLoot()
        self.tower = TowerRoute()
        self.journey = GehennomJourney()
        self.journey.tower = self.tower
        self.return_trip = None
        self.offering = AstralOffering()

    def act(self, raw):
        self.wands.seen(raw, self.driver)
        obs = self.wands.annotate(known_inventory(raw, self.driver, self.known))
        stats = obs['blstats']
        branch, depth = map(int, stats[23:25])
        gear = inventory(obs)
        if self.return_trip is None and any(kind(s) == 'amulet' for _, s in gear):
            self.return_trip = AscentRoute(self.levels)
        key = None
        if self.return_trip is not None:
            if int(stats[12]) == -5:
                key = self.offering.key(obs, self.return_trip)
            if key is None:
                key = self.return_trip.key(obs)
        elif branch in (1, 6) or self.journey.sick_escape:
            inside = self.scry.wizard_bottom is not None and self.scry.wizard_bottom[1] - 2 == depth
            key = self.duel_kit.key(obs, self.tower, self.artifacts, inside)
            if key is None:
                key = self.duel.key(obs)
            if key is None and self.scry.wizard_bottom is not None:
                key = self.moat.key(obs)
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
