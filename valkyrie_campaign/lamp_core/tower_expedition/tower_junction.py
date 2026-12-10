"""Carry an ordinary Valkyrie's equipment and discoveries through both towers."""
from nle import nethack as nh

from ..expedition_inventory import ObservedWands, known_inventory
from .artifact_loot import ArtifactLoot
from .ascent_route import AscentRoute
from .astral_finish import AstralOffering
from .endgame import inventory, kind, position, text
from .expedition_defense import ExpeditionDefense
from .expedition_wishes import ExpeditionWishes
from .gehennom_journey import GehennomJourney
from .tower_route import TowerRoute
from .vlad_tools import VladTools
from .wizard_approach import WizardApproach
from ..tower_wizard.vlad_return import VladReturn


class TowerExpedition:
    def __init__(self):
        self.attaching = None
        self.attach_after = 0
        self.old_path = VladReturn()
        self.after_vlad = None
        self.mine_memory = None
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

    def _key(self, obs):
        (branch, floor), _ = position(obs)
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
            key = self.wishes.key(obs)
            if key is None:
                key = self.defense.key(obs)
            if key is not None:
                return key
        key = self.journey.key(obs)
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
        self.old_path.observe(obs)
        if self.after_vlad is None and b'7 candles attached' in obs['inv_strs'].tobytes().lower():
            from ..tower_wizard.tower_junction import TowerExpedition as WizardExpedition
            self.after_vlad = WizardExpedition()
            if self.mine_memory is not None:
                self.after_vlad.mining.memory = self.mine_memory
            self.after_vlad.vlad_return = self.old_path
            self.after_vlad.identifications = self.identifications
            self.after_vlad.wands = self.wands
            self.after_vlad.route = self.route
            self.after_vlad.journey.tower = self.route
        if self.after_vlad is not None:
            return self.after_vlad.act(obs, driver)
        self.wands.seen(obs, driver)
        identified = self.wands.annotate(known_inventory(obs, driver, self.identifications))
        key = self._key(identified)
        if key is None:
            key = int(nh.ACTIONS[driver.act(obs)])
            if self.journey.skip_legacy_descent(identified, key):
                key = 27
        if key in (ord('<'), ord('>')):
            glyphs = obs['glyphs']
            if ((glyphs >= nh.GLYPH_SWALLOW_OFF) & (glyphs < nh.GLYPH_WARNING_OFF)).any():
                key = ord('h')
        self.wands.chosen(obs, key)
        return nh.ACTIONS.index(key)
