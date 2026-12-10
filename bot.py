"""Choose between a supply-conscious descent and a prepared Valkyrie expedition."""
import re

from nle import nethack as nh

import roles
from expedition import Bot as Expedition


_PET_HUNGER = re.compile(rb"(?:kitten|housecat|large cat|little dog|large dog|dog) is confused from hunger")
_MEAL = re.compile(r"^(?:(\d+) |an? )(?:blessed |uncursed )*(?:food ration|cram ration|k-ration|c-ration|lembas wafer)s?\b")


def has_expedition_equipment(inventory):
    for item in inventory:
        if "unpaid" in item or "for sale" in item:
            continue
        if any(name in item for name in ("wand of wishing", "bell of opening", "orb of fate",
                                           "book of the dead", "dragon scale mail")):
            return True
    return False


def retire(strategy, driver):
    import gc
    thread = driver._thread
    strategy.close()
    if thread is not None:
        thread.join(timeout=1)
    gc.collect()


class ProvisionedValkyrie:
    def reset(self, observation):
        self.chosen = None
        self.descent = None
        self.expedition = Expedition()
        self.expedition.reset(observation)
        self.pet_warning = None
        self.awaiting_identity = self.expedition._probe is not None
        if not self.awaiting_identity:
            self.start_descent(roles.identity(observation), observation)

    def start_descent(self, identity, observation):
        if identity != "val-dwa-law-fem":
            self.chosen = self.expedition
            return
        from descent_adapter import AutoAscendDriver
        self.descent = AutoAscendDriver()
        self.descent.reset(observation)

    def act(self, observation):
        if self.chosen is not None:
            return self.chosen.act(observation)
        quest_action = self.expedition.act(observation)
        if self.awaiting_identity:
            if self.expedition._probe is not None:
                return quest_action
            self.awaiting_identity = False
            self.start_descent(self.expedition._probe_ident, observation)
            if self.chosen is not None:
                return quest_action
        turn = int(observation["blstats"][nh.NLE_BL_TIME])
        if _PET_HUNGER.search(bytes(observation["message"]).lower()):
            self.pet_warning = turn
        travel_action = self.descent.act(observation)
        if travel_action == quest_action:
            return travel_action

        inventory = [bytes(item).split(b"\0", 1)[0].decode("latin1").lower()
                     for item in observation["inv_strs"] if item[0]]
        ready = has_expedition_equipment(inventory)
        if (not ready and self.pet_warning is not None and turn - self.pet_warning <= 20
                and nh.ACTIONS[quest_action] == nh.Command.THROW):
            meals = sum(int(match.group(1) or 1) for item in inventory
                        if "unpaid" not in item and (match := _MEAL.match(item)))
            ready = meals >= 2
        if ready:
            self.chosen = self.expedition
            retire(self.descent, self.descent)
            return quest_action
        self.chosen = self.descent
        retire(self.expedition, self.expedition._driver)
        return travel_action

    def close(self):
        if self.descent is not None:
            self.descent.close()
        self.expedition.close()


def make_agent():
    return ProvisionedValkyrie()
