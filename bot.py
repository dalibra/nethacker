"""Use an early light source and spare meals to prepare for a long Valkyrie quest."""
import pickle
import re
import zlib

from nle import nethack as nh

from prepared_descent import ProvisionedValkyrie


_FOOD = re.compile(rb"^(?:(\d+) |an? )(?:blessed |uncursed )*(?:food ration|cram ration|k-ration|c-ration|lembas wafer)s?\b")


def has_light_and_provisions(obs):
    food = 0
    has_light = False
    for row in obs["inv_strs"]:
        if not row[0]:
            continue
        item = bytes(row).split(b"\0", 1)[0].lower()
        if b"unpaid" in item or b"for sale" in item:
            continue
        if b"lamp" in item or b"brass lantern" in item:
            if not (item.startswith(b"a cursed ") or b"(no oil)" in item):
                has_light = True
        match = _FOOD.match(item)
        if match:
            food += int(match.group(1) or 1)
    return has_light and food >= 2


class PreparedQuest:
    def reset(self, obs):
        if getattr(self, "active", None) is not None:
            self.active.close()
        self.scout = ProvisionedValkyrie()
        self.active = self.scout
        self.active.reset(obs)
        self.opening = []
        self.opening_size = 0
        self.tried = False
        self.choice = None

    def consider_quest(self, obs):
        from lamp_expedition import Bot
        quest = Bot()
        # Both decision-makers must agree with the actual game up to the point
        # where the hero acquires the supplies. All frames come from this game.
        first = True
        for data, key in self.opening:
            before = pickle.loads(zlib.decompress(data))
            if first:
                quest.reset(before)
                first = False
            if int(quest.act(before)) != key:
                quest.close()
                return
        if first:
            quest.reset(obs)
        self.scout.close()
        self.active = quest
        self.scout = None
        self.choice = dict(turn=int(obs["blstats"][nh.NLE_BL_TIME]),
                           previous_decisions=len(self.opening))

    def act(self, obs):
        if self.tried:
            return self.active.act(obs)
        stats = obs["blstats"]
        if (self.scout.chosen is not None or int(stats[nh.NLE_BL_DEPTH]) > 5
                or int(stats[nh.NLE_BL_XP]) > 6 or self.opening_size > 12 * 1024**2
                or len(self.opening) >= 5000):
            self.tried = True
        elif (self.scout.expedition._probe_ident == "val-dwa-law-fem" and not any(obs["misc"])
              and 4 * int(stats[nh.NLE_BL_HP]) >= 3 * int(stats[nh.NLE_BL_HPMAX])
              and has_light_and_provisions(obs)):
            self.tried = True
            self.consider_quest(obs)
        if self.tried:
            self.opening.clear()
            return self.active.act(obs)
        frame = zlib.compress(pickle.dumps(dict(obs), protocol=5), level=1)
        action = int(self.active.act(obs))
        self.opening.append((frame, action))
        self.opening_size += len(frame)
        return action

    def close(self):
        self.active.close()


def make_agent():
    return PreparedQuest()
