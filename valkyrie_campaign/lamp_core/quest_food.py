"""Acquire poison resistance from a recently observed kill."""

from . import jf_config
from .glyph import Hunger, MON
from .strategy import Strategy


# Each source conveys poison resistance and has no petrification, sickness or polymorph effect.
SOURCES = frozenset(MON.id_from_name(name) for name in (
    'killer bee', 'soldier ant', 'giant beetle', 'queen bee', 'quivering blob',
    'centipede', 'cave spider', 'giant spider', 'scorpion',
    'golden naga hatchling', 'guardian naga hatchling', 'snake', 'water moccasin', 'pit viper', 'cobra',
))


def note_message(agent, msg):
    if not jf_config.QUEST_POISON:
        return
    if 'You feel a little sick!' in msg:
        agent._quest_poison_res = False
    elif 'You feel healthy.' in msg or 'You feel especially healthy.' in msg:
        if agent.blstats.time <= getattr(agent, '_quest_poison_meal_until', -1):
            agent._quest_poison_res = True
            agent.log('QUEST FOOD acquired poison resistance')


def can_risk(agent, monster_id):
    bl = agent.blstats
    return (monster_id in SOURCES and bl.hitpoints >= 52 and bl.hitpoints >= .8 * bl.max_hitpoints
            and bl.strength >= 13 and not agent.character.prop.polymorph)


@Strategy.wrap
def eat_for_resistance(agent):
    from .quest_kit import _quiet

    bl = agent.blstats
    if (not jf_config.QUEST_POISON or getattr(agent, '_quest_poison_res', False)
            or bl.hunger_state == Hunger.SATIATED or bl.hitpoints < 40 or agent.character.prop.hallu
            or bl.time < getattr(agent, '_quest_food_retry', 0)):
        yield False
        return
    level = agent.current_level()
    options = []
    for (y, x), killed in level.corpses_to_eat.items():
        if max(abs(y - bl.y), abs(x - bl.x)) > 5 or level.shop[y, x]:
            continue
        for mid, turn in killed.items():
            if (mid in SOURCES and bl.time - turn <= 25 and agent._is_corpse_editable(mid, turn)):
                options.append((y, x, mid))
    if not options or not _quiet(agent, 7):
        yield False
        return
    dis = agent.bfs()
    target = min((p for p in options if 0 <= dis[p[:2]] <= 5), key=lambda p: dis[p[:2]], default=None)
    if target is None:
        yield False
        return
    yield True
    y, x, mid = target
    agent._quest_food_retry = bl.time + 8
    if (bl.y, bl.x) != (y, x):
        agent.go_to(y, x)
    if (agent.blstats.y, agent.blstats.x) != (y, x) or not _quiet(agent, 6):
        return
    turn = level.corpses_to_eat.get((y, x), {}).get(mid, -1000)
    if agent.blstats.time - turn > 30 or not agent._is_corpse_editable(mid, turn):
        return
    meal = next((it for it in agent.inventory.get_items_below_me()
                 if it.is_corpse() and it.monster_id == mid and it.count == 1), None)
    if meal is not None:
        agent.log(f'QUEST FOOD seeking poison resistance from {meal.text!r}')
        agent._quest_poison_meal_until = bl.time + 30
        agent.inventory.eat(meal)
