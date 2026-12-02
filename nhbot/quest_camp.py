"""Earn the last inexpensive natural levels before consuming a bank of gain-level potions."""

import nle.nethack as nh

from . import jf_config
from .glyph import Hunger
from .item import Item
from .level import Level
from .quest_kit import GAIN_LEVEL


def expedition(agent):
    if not jf_config.QUEST_LAMP_TRAIN or not getattr(agent, '_lamp_tour_done', False):
        return False
    b = agent.blstats
    if b.armor_class > 1 or b.max_hitpoints < 60 or b.experience_level < 8:
        return False
    if getattr(agent, '_lamp_training_start', None) is None:
        if agent.carried_food_nutrition() < 1800:
            return False
        agent._lamp_training_start = b.time
        agent.log(f'QUEST CAMP starting natural experience training with {agent.carried_food_nutrition()} nutrition')
    return (b.time - agent._lamp_training_start < 30000 and b.hunger_state < Hunger.WEAK
            and not (agent.prayer_failed and agent.carried_food_nutrition() < 200))


def target(agent):
    b = agent.blstats
    if (not jf_config.QUEST_KIT or not 6 <= b.experience_level < 14 or b.dungeon_number != Level.DUNGEONS_OF_DOOM
            or agent.character.prop.polymorph or b.hunger_state >= Hunger.FAINTING):
        return None
    if getattr(agent, '_next_camp', 0) > b.time:
        return None
    potions = sum(it.count for it in agent.inventory.items if it.category == nh.POTION_CLASS
                  and it.status != Item.CURSED and it.is_unambiguous() and it.object == GAIN_LEVEL)
    goal = 14 - potions
    if expedition(agent) and b.experience_level < goal:
        return goal
    gap = 5 if jf_config.QUEST_EXPECTED_LEVEL >= 11 else 3
    return goal if potions >= 3 and b.experience_level < goal <= min(11, b.experience_level + gap) else None


def floors(agent):
    b = agent.blstats
    if expedition(agent):
        low = max(8, min(15, b.experience_level + 1))
        return low, low + 3
    if jf_config.QUEST_EXPECTED_LEVEL >= 11 and b.armor_class <= 0 and b.max_hitpoints >= 50:
        low = max(5, min(10, b.experience_level - 1))
        return low, low + 3
    return 4, 10


def holds_descent(agent):
    return target(agent) is not None and agent.blstats.depth >= floors(agent)[0]


def plan(dive):
    a = dive.agent
    goal = target(a)
    if goal is None:
        return False
    b = a.blstats
    level = a.current_level()
    low, high = floors(a)
    if b.depth < low and jf_config.QUEST_EXPECTED_LEVEL >= 11:
        return False
    progress = (b.experience_level, int(a._observation['blstats'][nh.NLE_BL_EXP]))
    current = getattr(a, '_camp_progress', None)
    if current is None or current[0] != progress:
        a._camp_progress = (progress, b.time)
    started = getattr(a, '_camp_started', None)
    if started is None:
        a._camp_started = b.time
        a.log(f'QUEST CAMP holding the dive until XL{goal}, with {14-goal} known level potions')
    elif b.time - started > (30000 if expedition(a) else 14000):
        a._next_camp = b.time + 1200
        a._camp_started = None
        return False
    direction = '>' if b.depth < low else '<' if b.depth > high else None
    if direction is None and jf_config.QUEST_EXPECTED_LEVEL >= 11 and dive.turns_on_level() > 850:
        direction = '<' if b.depth >= high else '>'
    if direction is None and b.time - a._camp_progress[1] > 500:
        direction = '<' if b.depth >= 8 else '>'
    if direction is not None:
        stairs = list(level.get_stairs(up=direction == '<', down=direction == '>'))
        stairs = [p for p in stairs if not level.stair_destination.get(p)
                  or level.stair_destination[p][0][0] == Level.DUNGEONS_OF_DOOM]
        if stairs and dive._take_stairs(stairs, direction):
            if a.current_level().key() != level.key():
                a._camp_progress = (progress, a.blstats.time)
            return True
    first = a.step_count
    key = level.key()
    dive.exploration(0).until(a, lambda: a.current_level().key() != key or a.step_count - first >= 28).run()
    if a.step_count == first:
        stairs = list(level.get_stairs(up=True))
        dis = a.bfs()
        reachable = [p for p in stairs if 0 < dis[p] <= 14]
        if reachable:
            a.go_to(*min(reachable, key=lambda p: dis[p]), max_steps=4)
        else:
            a.search(5)
    return True
