"""Keep portable food and use familiar floor food when an expedition runs short."""

import re

import nle.nethack as nh
from nle.nethack import actions as A

from . import jf_config
from .glyph import Hunger
from .item import Item
from .strategy import Strategy


FOODS = frozenset({
    'food ration', 'cram ration', 'K-ration', 'C-ration', 'lembas wafer', 'pancake',
    'melon', 'apple', 'orange', 'pear', 'banana', 'carrot', 'slime mold', 'cream pie',
    'fortune cookie', 'candy bar', 'lump of royal jelly', 'clove of garlic',
})


def known_horn(item):
    return (item.shop_status == Item.NOT_SHOP and item.is_unambiguous()
            and item.object.name == 'horn of plenty')


def floor_food(item):
    return (item.category == nh.FOOD_CLASS and item.shop_status == Item.NOT_SHOP
            and item.status != Item.CURSED and item.is_unambiguous() and item.object.name in FOODS)


@Strategy.wrap
def provision(agent):
    bl = agent.blstats
    if (not jf_config.QUEST_RATIONS or not jf_config.QUEST_KIT or bl.experience_level < 14
            or agent.character.prop.polymorph or agent.character.prop.hallu):
        yield False
        return
    inv = agent.inventory
    if bl.hunger_state >= Hunger.HUNGRY and not agent.current_level().shop[bl.y, bl.x]:
        below = inv.items_below_me or []
        food = max((it for it in below if floor_food(it)),
                   key=lambda it: it.object.nutrition, default=None)
        if food is not None:
            yield True
            agent.log(f'QUEST RATIONS eating {food.text!r} from the floor')
            inv.eat(food)
            return
        if (bl.hunger_state >= Hunger.WEAK and bl.time >= getattr(agent, '_quest_floor_food_retry', 0)
                and below and not agent.character.prop.blind):
            yield True
            agent._quest_floor_food_retry = bl.time + 12
            floor = inv.get_items_below_me()
            food = max((it for it in floor if floor_food(it)), key=lambda it: it.object.nutrition, default=None)
            if food is not None:
                agent.log(f'QUEST RATIONS found {food.text!r} in the pile')
                inv.eat(food)
            return
    if (bl.time < getattr(agent, '_quest_ration_retry', 0) or getattr(agent, '_quest_horn_dry', False)
            or agent.carried_food_nutrition() >= 650):
        yield False
        return
    horn = next((it for it in inv.items if known_horn(it)), None)
    if horn is None or re.search(r':0\)?$', horn.uses or ''):
        yield False
        return
    from .quest_kit import _quiet
    if not _quiet(agent, 5):
        yield False
        return
    yield True
    agent._quest_ration_retry = bl.time + 25
    with agent.atom_operation():
        agent.step(A.Command.APPLY, iter(inv.items.get_letter(horn)))
    agent.log(f'QUEST RATIONS drawing food from the horn: {agent.message!r}')
    agent._quest_horn_dry = 'nothing happens' in agent.message.lower()
