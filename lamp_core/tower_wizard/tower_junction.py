"""Carry an ordinary Valkyrie's equipment and discoveries through both towers."""
from nle import nethack as nh

from ..expedition_inventory import ObservedWands, known_inventory
from .artifact_loot import ArtifactLoot
from .ascent_route import AscentRoute
from .astral_finish import AstralOffering
from .endgame import inventory, kind, position, text
from .expedition_defense import ExpeditionDefense
from .deep_orb import DeepOrb
from .wizard_scry import WizardScry
from .petrification import Petrification
from .vlad_return import VladReturn
from .mining_provisions import MiningProvisions
from .expedition_wishes import ExpeditionWishes
from .gehennom_journey import GehennomJourney
from .tower_route import TowerRoute
from .vlad_tools import VladTools
from .wizard_approach import WizardApproach


class TowerExpedition:
    def __init__(self):
        self.attaching = None
        self.attach_after = 0
        self.wands = ObservedWands()
        self.identifications = {}
        self.loot = ArtifactLoot()
        self.route = TowerRoute()
        self.journey = GehennomJourney()
        self.journey.tower = self.route
        self.vlad = VladTools()
        self.defense = ExpeditionDefense()
        self.wishes = ExpeditionWishes()
        self.survey = WizardApproach()
        self.deep_orb = DeepOrb()
        self.portal = WizardScry()
        self.petrifier = Petrification()
        self.departure = None
        self.next_departure = 0
        self.vlad_return = VladReturn()
        self.mining = MiningProvisions()
        self.ascent = AscentRoute()
        self.astral = AstralOffering()

    def _attach_candles(self, obs):
        msg = text(obs['message']).lower()
        if self.attaching is not None:
            if 'what do you want to use' in msg or 'what do you want to apply' in msg:
                return self.attaching
            if 'attach' in msg and '[yn' in msg:
                self.attaching = None
                return ord('y')
            if obs['misc'][2]:
                return 32
            self.attaching = None
        if any(obs['misc']):
            return None
        bag = inventory(obs)
        holder = next((s for _, s in bag if kind(s) == 'holder'), '')
        if not holder or '7 candles' in holder:
            return None
        turn = int(obs['blstats'][nh.NLE_BL_TIME])
        if turn < self.attach_after:
            return None
        candles = next((letter for letter, raw in bag if kind(raw) == 'candles' and 'unpaid' not in raw), None)
        if candles is None:
            return None
        self.attach_after = turn + 12
        self.attaching = candles
        return int(nh.Command.APPLY)

    def _leave_tower(self, obs, floor):
        msg = text(obs['message']).lower()
        if self.departure is not None:
            orb, digits = self.departure
            if obs['misc'][2]:
                return 32
            if 'what do you want to invoke' in msg:
                return orb
            if 'to what level' in msg:
                if digits:
                    return digits.pop(0)
                self.departure = None
                return 13
            self.departure = None
        b = obs['blstats']
        turn = int(b[nh.NLE_BL_TIME])
        if floor != 3 or any(obs['misc']) or turn < self.next_departure or int(b[nh.NLE_BL_CONDITION]) & (nh.BL_MASK_CONF | nh.BL_MASK_STUN | nh.BL_MASK_HALLU):
            return None
        bag = inventory(obs)
        if not any('7 candles' in s and kind(s) == 'holder' for _, s in bag):
            return None
        if not any('teleport control' in s and ('on left hand' in s or 'on right hand' in s) for _, s in bag):
            return None
        orb = next((l for l, s in bag if 'orb of fate' in s), None)
        if orb is None:
            return None
        # Below the top floor number in an upward branch, level teleport resolves in its parent dungeon.
        dest = int(b[nh.NLE_BL_DEPTH]) - floor
        self.departure = orb, [ord(c) for c in str(dest)]
        self.next_departure = turn + 180
        return int(nh.Command.INVOKE)

    def _key(self, obs):
        (branch, floor), _ = position(obs)
        self.vlad_return.observe(obs)
        petrifier = self.petrifier.key(obs, self.route)
        if petrifier is not None:
            return petrifier
        if self.mining is not None:
            supply = self.mining.key(obs)
            if supply is not None:
                return supply
        if int(obs['blstats'][nh.NLE_BL_DEPTH]) == -5:
            key = self.astral.key(obs, self.ascent)
            if key is not None:
                return key
        held = {kind(raw) for _, raw in inventory(obs)}
        if 'amulet' in held:
            return self.ascent.key(obs)
        if branch in (1, 6):
            key = self._attach_candles(obs)
            if key is not None:
                return key
        if branch == 6:
            key = self.vlad.key(obs)
            if key is not None:
                return key
        if branch in (1, 2, 6):
            key = self.loot.key(obs)
            if key is not None:
                return key
        if 'holder' in held and branch == 1:
            key = self.deep_orb.key(obs)
            if key is not None:
                return key
        if 'holder' in held and branch == 1:
            key = self.wishes.key(obs)
            if key is not None:
                return key
        if branch in (1, 6):
            key = self.defense.key(obs)
            if key is not None:
                return key
        if 'holder' in held and branch == 1 and floor >= 15 and not self.route.held_keys:
            key = self.portal.key(obs, self.route)
            if key is not None:
                return key
        key = self.journey.key(obs)
        if key is not None:
            return key
        if branch == 6:
            key = self.vlad_return.key(obs, self.route)
            if key is None and (self.vlad_return.stair is None or self.vlad_return.tries > 3):
                key = self._leave_tower(obs, floor)
            if key is not None:
                return key
        if branch == 6 or branch == 1 and floor >= 9:
            key = self.route.key(obs)
            if key is not None:
                return key
        if 'holder' in held and branch == 1:
            return self.survey.key(obs, self.route)
        return None

    def act(self, obs, driver):
        self.wands.seen(obs, driver)
        identified = self.wands.annotate(known_inventory(obs, driver, self.identifications))
        key = self._key(identified)
        if key is None:
            key = int(nh.ACTIONS[driver.act(obs)])
            if self.journey.skip_legacy_descent(identified, key):
                key = 27
        self.wands.chosen(obs, key)
        return nh.ACTIONS.index(key)
