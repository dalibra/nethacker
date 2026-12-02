from __future__ import annotations

import importlib
import os
import tempfile
from pathlib import Path

_cache_root = Path(tempfile.gettempdir()) / "nethack_arena_submission_cache"
_cache_root.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("XDG_CACHE_HOME", str(_cache_root / "xdg"))
os.environ.setdefault("NUMBA_CACHE_DIR", str(_cache_root / "numba"))

import roles  # noqa: E402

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
    # dev runs: NHBOT_ROUTE='{"tou": "adapter_pf_v25"}' (an empty name routes to nhbot)
    if os.environ.get("NHBOT_ROUTE"):
        import json
        table.update(json.loads(os.environ["NHBOT_ROUTE"]))
    for prefix in sorted(table, key=len, reverse=True):
        if ident == prefix or ident.startswith(prefix + "-"):
            return table[prefix] or None
    return None


class Bot:
    """Routes each identity to an engine: nhbot (an AutoAscend descendant) or a specialist."""

    def __init__(self) -> None:
        self._drivers = {}
        self._driver = None

    def _get(self, module_name):
        if module_name not in self._drivers:
            self._drivers[module_name] = importlib.import_module(module_name).AutoAscendDriver()
        return self._drivers[module_name]

    def reset(self, initial_observation):
        self._entered_vlad_tower = False
        self._vlad_tools = None
        self._valley_orb = None
        self._gehennom_journey = None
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
        if int(observation['blstats'][23]) == 6 and not self._entered_vlad_tower:
            from nhbot.tower_expedition.artifact_loot import ArtifactLoot
            from nhbot.tower_expedition.gehennom_journey import GehennomJourney
            from nhbot.tower_expedition.tower_route import TowerRoute
            self._entered_vlad_tower = True
            self._artifact_loot = ArtifactLoot()
            self._gehennom_journey = GehennomJourney()
            self._tower_route = TowerRoute()
        if tuple(map(int, observation['blstats'][23:25])) == (1, 1):
            from nhbot.valley_orb import ValleyOrb
            import nle.nethack as nh
            if getattr(self, '_valley_orb', None) is None:
                self._valley_orb = ValleyOrb()
            key = self._valley_orb.key(observation)
            if key is not None:
                return nh.ACTIONS.index(key)
        if int(observation['blstats'][23]) == 6:
            from nhbot.vlad_tools import VladTools
            import nle.nethack as nh
            if getattr(self, '_vlad_tools', None) is None:
                self._vlad_tools = VladTools()
            key = self._vlad_tools.key(observation)
            if key is not None:
                return nh.ACTIONS.index(key)
        if int(observation['blstats'][23]) in (1, 2, 6):
            from nhbot.artifact_loot import ArtifactLoot
            import nle.nethack as nh
            if getattr(self, '_artifact_loot', None) is None:
                self._artifact_loot = ArtifactLoot()
            key = self._artifact_loot.key(observation)
            if key is not None:
                return nh.ACTIONS.index(key)
        if (int(observation['blstats'][23]) in (1, 6) and b'Orb of Fate' in observation['inv_strs'].tobytes()) or getattr(getattr(self, '_gehennom_journey', None), 'sick_escape', False):
            from nhbot.gehennom_journey import GehennomJourney
            import nle.nethack as nh
            if getattr(self, '_gehennom_journey', None) is None:
                self._gehennom_journey = GehennomJourney()
            key = self._gehennom_journey.key(observation)
            if key is not None:
                return nh.ACTIONS.index(key)
        if int(observation['blstats'][23]) == 6 or (int(observation['blstats'][23]) == 1 and int(observation['blstats'][24]) >= 9):
            from nhbot.tower_route import TowerRoute
            import nle.nethack as nh
            if getattr(self, '_tower_route', None) is None:
                self._tower_route = TowerRoute()
            key = self._tower_route.key(observation)
            if key is not None:
                return nh.ACTIONS.index(key)
        if int(observation['blstats'][12]) == -5 or getattr(self, '_astral_offering', None) is not None:
            from nhbot.astral_finish import AstralOffering
            import nle.nethack as nh
            if getattr(self, '_astral_offering', None) is None:
                self._astral_offering = AstralOffering()
            key = self._astral_offering.key(observation, getattr(self, '_ascent_route', None))
            if key is not None:
                return nh.ACTIONS.index(key)
        if getattr(self, '_ascent_route', None) is not None or b'amulet of yendor' in observation['inv_strs'].tobytes().lower():
            from nhbot.ascent_route import AscentRoute
            import nle.nethack as nh
            if getattr(self, '_ascent_route', None) is None:
                self._ascent_route = AscentRoute(getattr(getattr(self._driver, '_agent', None), 'levels', None))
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
        if self._entered_vlad_tower:
            import nle.nethack as nh
            if self._gehennom_journey.skip_legacy_descent(observation, int(nh.ACTIONS[action])):
                return nh.ACTIONS.index(nh.Command.ESC)
        return action

    def close(self):
        for driver in self._drivers.values():
            driver.close()


def make_agent():
    return Bot()
