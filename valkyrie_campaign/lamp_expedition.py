from __future__ import annotations

import importlib
import os
import tempfile
from pathlib import Path

_cache_root = Path(tempfile.gettempdir()) / "nethack_arena_submission_cache"
_cache_root.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("XDG_CACHE_HOME", str(_cache_root / "xdg"))
os.environ.setdefault("NUMBA_CACHE_DIR", str(_cache_root / "numba"))

import lamp_roles as roles  # noqa: E402

# One modern main engine for all67 non-Healer/Samurai identities.
# Preserve the parent six Healer/Samurai specialist routes exactly.
SPECIALISTS = {'hea-gno-neu-fem': 'adapter_pf_vlom_9ef4063', 'hea-gno-neu-mal': 'adapter_pf_vlom_9ef4063', 'hea-hum-neu-fem': 'adapter_pf_hh', 'hea-hum-neu-mal': 'adapter_pf_vlom_8b492ce', 'sam-hum-law-fem': 'adapter_pf_v37', 'sam-hum-law-mal': 'adapter_pf_vk_s25'}

# Uniform transfer policy disables all legacy per-identity engine choices.
LEGACY = {}
_LEGACY_TABLES = {
    "v2": ({"hea-gno": "adapter_pf_hg", "hea-hum": "adapter_pf_hh", "pri-hum": "adapter_pf_pa", "sam": "adapter_pf_v35"},
           "adapter_nhbot_v2"),
    "v3": ({"hea-gno": "adapter_pf_hg", "hea-hum": "adapter_pf_hh", "sam": "adapter_pf_v35"}, "adapter_nhbot_v3"),
}


def _lookup(table, ident):
    if not ident:
        return None
    for prefix in sorted(table, key=len, reverse=True):
        if ident == prefix or ident.startswith(prefix + "-"):
            return table[prefix] or None
    return None


def route(ident, pre_ident):
    """(engine module, apply roles config?) for the identity; pre_ident = the identity read before any ^X probe."""
    src = LEGACY.get(ident) if ident and not os.environ.get("NHBOT_ROUTE") else None
    if src is not None:
        table, default = _LEGACY_TABLES[src]
        return _lookup(table, pre_ident) or default, False
    module_name = _specialist(ident) or "adapter"
    return module_name, module_name == "adapter"


def _specialist(ident):
    if not ident or os.environ.get("NHBOT_NO_SPECIALISTS"):
        return None
    table = dict(SPECIALISTS)
    # dev runs: NHBOT_ROUTE='{"tou": "adapter_pf_v25"}' (an empty name routes to lamp_core)
    if os.environ.get("NHBOT_ROUTE"):
        import json
        table.update(json.loads(os.environ["NHBOT_ROUTE"]))
    for prefix in sorted(table, key=len, reverse=True):
        if ident == prefix or ident.startswith(prefix + "-"):
            return table[prefix] or None
    return None


class Bot:
    """Routes each identity to an engine: lamp_core (an AutoAscend descendant) or a specialist."""

    def __init__(self) -> None:
        self._drivers = {}
        self._driver = None

    def _get(self, module_name):
        if module_name not in self._drivers:
            self._drivers[module_name] = importlib.import_module("lamp_adapter" if module_name == "adapter" else module_name).AutoAscendDriver()
        return self._drivers[module_name]

    def reset(self, initial_observation):
        self._mine_entry = None
        from lamp_core.ritual_expedition.return_tower_portal import ReturnTowerPortal
        self._return_portal=ReturnTowerPortal()
        self._lower_tower_exit = False
        self._book_route = None
        self._book_lift = None
        self._book_recovery = None
        self._book_guard = None
        self._survey_started = False
        self._last_gehennom = None
        self._last_main = None
        self._expedition = None
        self._deep_journey = None
        self._ascent_route = None
        self._artifact_loot = None
        self._tower_route = None
        self._astral_offering = None
        ident = None
        try:
            ident = roles.identity(initial_observation)
        except Exception:  # noqa: BLE001
            pass
        # a role-only identity means the welcome line was not seen: ask ^X before choosing the engine
        self._probe = 0 if ident is None or ident.count("-") != 3 else None
        self._probe_ident = ident
        self._pre_ident = ident
        if self._probe is None:
            self._start(initial_observation, ident)

    def _start(self, initial_observation, ident):
        module_name, apply_roles = route(ident, getattr(self, "_pre_ident", ident))
        if apply_roles:
            try:
                roles.apply(ident)
            except Exception:  # noqa: BLE001 -- a bad override must never cost the episode
                pass
        self._driver = self._get(module_name)
        self._driver.reset(initial_observation)

    def act(self, observation):
        stats = observation['blstats']
        branch = int(stats[23])
        if branch==1:self._return_portal.observe(observation)
        if self._book_route is not None or (branch == 1 and self._driver is not None and
                any(word in observation['inv_strs'].tobytes().lower() for word in (b'papyrus spellbook',b'book of the dead'))):
            from nle import nethack as nh
            from lamp_core.ritual_expedition.expedition_inventory import known_inventory
            if self._book_route is None:
                from lamp_core.ritual_expedition.field_expedition import FieldExpedition
                from lamp_core.ritual_expedition.inner_sanctum import TowerRoute
                from lamp_core.ritual_expedition.invocation_lift import InvocationLift
                from lamp_core.ritual_expedition.ritual_recovery import RitualRecovery
                from lamp_core.ritual_expedition.ritual_guard import RitualGuard
                self._book_route = FieldExpedition(self._driver, observation, fresh_driver=True)
                self._book_route.tower = TowerRoute()
                self._book_route.journey.tower = self._book_route.tower
                if self._expedition is not None:
                    self._book_route.known.update(self._expedition.identifications)
                    self._book_route.wands.empty.update(self._expedition.wands.empty)
                scout = self._driver._agent
                fighter = self._book_route.driver._agent
                fighter.last_prayer_turn, fighter.prayer_failed, fighter.prayer_hold_until = (
                    scout.last_prayer_turn, scout.prayer_failed, scout.prayer_hold_until)
                manager = fighter.inventory.item_manager
                manager.glyph_to_object.update(self._book_route.known)
                manager.object_to_glyph.update({obj: glyph for glyph,obj in self._book_route.known.items()})
                self._book_lift, self._book_recovery, self._book_guard = InvocationLift(), RitualRecovery(), RitualGuard()
                from lamp_core.ritual_expedition.sanctum_arms import SanctumArms
                from lamp_core.ritual_expedition.sanctum_approach import SanctumApproach
                self._west_fighter,self._approach=SanctumArms(),SanctumApproach()
                self._west_entered=False
                from lamp_core.ritual_expedition.middle_tower import MiddleTower
                self._middle_tower=MiddleTower(('----------------------------.', '|.....|.S....|.............|.', '|.....|.-------S--------S--|.', '|.....|.|.........|........|.', '|..-S--S|.........|........|.', '|..|....|.........|------S-|.', '|..|....|.........|.....|..|.', '|-S-----|.........|.....|..|.', '|.......|.........|S--S--..|.', '|.......|.........|.|......|.', '|-----S----S-------.|......|.', '|............|....S.|......|.', '----------------------------.'),True,False)
                from lamp_core.ritual_expedition.harvest_guard import HarvestGuard
                self._harvest_guard=HarvestGuard(True,False)
                self._harvest_dest=None
                from lamp_core.ritual_expedition.carrier_petrifier import CarrierPetrifier
                self._carrier_petrifier=CarrierPetrifier(True,False)
                from lamp_core.ritual_expedition.carrier_provisions import CarrierProvisions
                self._carrier_provisions=CarrierProvisions(2,True,False)
                from lamp_core.ritual_expedition.carrier_relics import CarrierRelics
                self._carrier_relics=CarrierRelics('maze')
                from lamp_core.ritual_expedition.maze_exit_survey import MazeExitSurvey
                self._exit_survey=MazeExitSurvey(True)
                from lamp_core.ritual_expedition.maze_carrier import MazeCarrier
                self._maze_carrier=MazeCarrier(False)
                from lamp_core.ritual_expedition.amulet_trail import AmuletTrail
                self._amulet_trail=AmuletTrail(False)
                from lamp_core.ritual_expedition.royal_encounter import RoyalEncounter
                self._royal=RoyalEncounter(5)
                from lamp_core.ritual_expedition.temple_door_survey import TempleDoorSurvey
                self._door_survey=TempleDoorSurvey(False,True)
                from lamp_core.ritual_expedition.ritual_petrifier import RitualPetrifier
                self._ritual_hunt = RitualPetrifier(True)
                from lamp_core.ritual_expedition.postbook_petrifier import PostbookPetrifier
                self._book_petrifier = PostbookPetrifier(True)
            identified = known_inventory(observation, self._book_route.driver, self._book_route.known)
            t=self._book_route.tower
            middle=self._middle_tower.key(identified,self._return_portal,self._book_route)
            if middle is not None:return nh.ACTIONS.index(middle)
            portal=self._return_portal.key(identified,self._book_route,self._carrier_relics,self._expedition)
            if portal is not None:return nh.ACTIONS.index(portal)
            guarded=self._harvest_guard.key(identified,self._book_route,self._carrier_petrifier)
            if guarded is not None:return nh.ACTIONS.index(guarded)
            if self._carrier_relics.dropped and self._carrier_petrifier.acquired>=0:
                from lamp_core.ritual_expedition.endgame import text
                message=text(identified['message']).lower()
                if int(stats[20])-self._carrier_petrifier.acquired<=40 and self._carrier_petrifier.replacements and 'where do you want to be teleported' in message:
                    return nh.ACTIONS.index(27)
            leaving=self._carrier_relics.key(identified,t)
            if leaving is not None:return nh.ACTIONS.index(leaving)
            if (self._book_route.return_trip is not None and t.sanctum is not None and branch==1
                    and int(stats[24])<t.sanctum[1]-2 and self._book_route.return_trip.terrain_view.stage is not None):
                return self._book_route.act(observation)
            stone=self._carrier_petrifier.key(identified,t,self._carrier_relics)
            if stone is not None:return nh.ACTIONS.index(stone)
            provisions=self._carrier_provisions.key(identified,t,self._carrier_relics)
            if provisions is not None:return nh.ACTIONS.index(provisions)
            carrier=self._maze_carrier.key(identified,t)
            if carrier is not None:return nh.ACTIONS.index(carrier)
            explore=self._exit_survey.key(identified,t)
            if explore is not None:return nh.ACTIONS.index(explore)
            trail=self._amulet_trail.key(identified,t)
            if trail is not None:return nh.ACTIONS.index(trail)
            here=tuple(map(int,stats[23:25]))
            layout=t.layouts.get(here)
            if here==t.sanctum and layout is not None:
                top,left=layout[1]
                self._west_entered |= int(stats[0])<=left+32
                if self._west_entered:
                    priest_action=self._royal.key(identified,t,self._door_survey)
                    if priest_action is not None:return nh.ACTIONS.index(priest_action)
                    if self._door_survey.initial and not self._door_survey.prompts:
                        y,x=int(stats[1]),int(stats[0]);g=identified['glyphs']
                        close=g[max(0,y-1):y+2,max(0,x-1):x+2]
                        if self._west_fighter.letter is not None or self._west_fighter.invisible is not None or (close<nh.NUMMONS).sum()>1:
                            action=self._west_fighter.key(identified,t)
                            if action is not None:return nh.ACTIONS.index(action)
                    gate=self._door_survey.key(identified,t)
                    if gate is not None:return nh.ACTIONS.index(gate)
                    fighting=self._west_fighter.key(identified,t)
                    if fighting is not None:return nh.ACTIONS.index(fighting)
            hunt_key=self._ritual_hunt.key(identified,self._book_route.tower)
            if hunt_key is not None:return nh.ACTIONS.index(hunt_key)
            key = self._book_lift.key(identified)
            if key is None:
                key = self._book_petrifier.key(identified)
            if key is None:
                key = self._book_recovery.key(identified)
            if key is None:
                key = self._book_guard.key(observation,identified,self._book_route.driver)
            if key is not None:
                return nh.ACTIONS.index(key)
            return self._book_route.act(observation)
        if branch == 2 and self._last_main is not None:
            self._mine_entry = self._last_main
        self._last_main = ((0, int(stats[24])), (int(stats[1]), int(stats[0]))) if branch == 0 else None
        if self._driver is not None and self._probe is None:
            branch, floor = map(int, observation['blstats'][23:25])
            carrying_holder = b'7 candles attached' in observation['inv_strs'].tobytes().lower()
            old_gehennom = self._last_gehennom
            self._last_gehennom = floor if branch == 1 else None
            if (branch == 1 and carrying_holder and not self._survey_started and old_gehennom is not None
                    and 15 <= old_gehennom <= 22 and floor == old_gehennom + 1):
                # Start the first adjacent deep-floor survey with its own map and tactical commands.
                # The previous jump, mining mission and digging dialogs are complete.
                self._expedition = None
                self._survey_started = True
            if branch==6 and floor==3 and carrying_holder and not self._lower_tower_exit:
                self._lower_tower_exit=True
                # A tower operation can suspend the normal driver's dialog generator for hundreds of turns.
                # Clear those UI intentions once, retaining the learned item identities and prayer state below.
                self._expedition=None
            if self._expedition is None and (branch == 6 or carrying_holder):
                raw = observation['inv_strs'].tobytes().lower()
                if b'orb of fate' in raw and (b'silver bell' in raw or b'bell of opening' in raw):
                    from lamp_core.tower_expedition.tower_junction import TowerExpedition
                    self._expedition = TowerExpedition()
                    from lamp_core.tower_wizard.mining_provisions import MineMemory
                    self._expedition.mine_memory = MineMemory()
                    self._expedition.mine_memory.entry = self._mine_entry
                    from lamp_core import jf_config
                    scout = self._driver._agent
                    known = dict(scout.inventory.item_manager.glyph_to_object)
                    previous_prayer = scout.last_prayer_turn, scout.prayer_failed, scout.prayer_hold_until
                    self._driver.reset(observation)
                    fighter = self._driver._agent
                    fighter.last_prayer_turn, fighter.prayer_failed, fighter.prayer_hold_until = previous_prayer
                    fighter.inventory.item_manager.glyph_to_object.update(known)
                    fighter.inventory.item_manager.object_to_glyph.update({obj: glyph for glyph, obj in known.items()})
                    self._expedition.identifications.update(known)
                    jf_config.QUEST_KIT = jf_config.QUEST_ARMOR = False
                    jf_config.VALLEY_LOTTERY = False
            if self._expedition is not None:
                return self._expedition.act(observation, self._driver)
        from lamp_core import jf_config
        if self._driver is not None and self._probe is None and (self._probe_ident or '').startswith('val') and not jf_config.QUEST_KIT:
            message = bytes(observation['message']).lower()
            is_wish = b'for what do you wish' in message or b'you may wish for an object' in message
            source = getattr(self._driver, '_agent', None)
            if is_wish and source is not None and getattr(source, 'wish_source', None) != 'lamp':
                from lamp_core import tele_route
                dive = source.global_logic.dive
                is_castle_wand = tele_route._wand_source(source)
            else:
                is_castle_wand = False
            if is_castle_wand:
                jf_config.QUEST_KIT = jf_config.QUEST_ARMOR = True
                jf_config.VALLEY_LOTTERY = False
            else:
                return self._driver.act(observation)
        b = observation['blstats']
        if (int(b[23]) == 1 and int(b[24]) >= 2 and b'Orb of Fate' in observation['inv_strs'].tobytes()):
            from lamp_core.late_expedition.gehennom_journey import GehennomJourney
            import nle.nethack as nh
            if getattr(self, '_deep_journey', None) is None:
                self._deep_journey = GehennomJourney()
            from lamp_core import power_route
            self._deep_journey.confirmed_control = power_route.tc_active(self._driver._agent)
            key = self._deep_journey.key(observation)
            if key is not None:
                return nh.ACTIONS.index(key)
        if int(observation['blstats'][23]) in (1, 2, 6):
            from lamp_core.artifact_loot import ArtifactLoot
            import nle.nethack as nh
            if getattr(self, '_artifact_loot', None) is None:
                self._artifact_loot = ArtifactLoot()
            key = self._artifact_loot.key(observation)
            if key is not None:
                return nh.ACTIONS.index(key)
        if int(observation['blstats'][23]) == 6 or (int(observation['blstats'][23]) == 1 and int(observation['blstats'][24]) >= 9):
            from lamp_core.tower_route import TowerRoute
            import nle.nethack as nh
            if getattr(self, '_tower_route', None) is None:
                self._tower_route = TowerRoute()
            key = self._tower_route.key(observation)
            if key is not None:
                return nh.ACTIONS.index(key)
        if int(observation['blstats'][12]) == -5 or getattr(self, '_astral_offering', None) is not None:
            from lamp_core.astral_finish import AstralOffering
            import nle.nethack as nh
            if getattr(self, '_astral_offering', None) is None:
                self._astral_offering = AstralOffering()
            key = self._astral_offering.key(observation)
            if key is not None:
                return nh.ACTIONS.index(key)
        if b'amulet of yendor' in observation['inv_strs'].tobytes().lower():
            from lamp_core.ascent_route import AscentRoute
            import nle.nethack as nh
            if getattr(self, '_ascent_route', None) is None:
                self._ascent_route = AscentRoute()
            key = self._ascent_route.key(observation)
            if key is not None:
                return nh.ACTIONS.index(key)
        if self._probe is not None:
            import nle.nethack as nh
            from nle.nethack import actions as A
            actions = tuple(nh.ACTIONS)
            if self._probe == 0:
                self._probe = 1
                return actions.index(A.Command.ATTRIBUTES)
            if self._probe == 1:
                try:
                    self._probe_ident = roles.attributes_identity(observation) or self._probe_ident
                except Exception:  # noqa: BLE001
                    pass
                self._probe = 2
                return actions.index(A.Command.ESC)
            self._probe = None
            self._start(observation, self._probe_ident)
        action = self._driver.act(observation)
        journey = getattr(self, '_deep_journey', None)
        import nle.nethack as nh
        if journey is not None and journey.skip_legacy_descent(observation, int(nh.ACTIONS[action])):
            return nh.ACTIONS.index(nh.Command.ESC)
        return action

    def close(self):
        if self._book_route is not None:
            self._book_route.close()
        for driver in self._drivers.values():
            driver.close()


def make_agent():
    return Bot()
