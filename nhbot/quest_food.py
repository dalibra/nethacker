"""Use a fresh, safe corpse to acquire a missing resistance before the late game."""

from . import jf_config
from .glyph import Hunger, MON
from .strategy import Strategy


# Each source conveys poison resistance and has no petrification, sickness or polymorph effect.
POISON = frozenset(MON.id_from_name(name) for name in (
    'killer bee', 'soldier ant', 'giant beetle', 'queen bee', 'quivering blob',
    'centipede', 'cave spider', 'giant spider', 'scorpion',
    'golden naga hatchling', 'guardian naga hatchling', 'snake', 'water moccasin', 'pit viper', 'cobra',
))
FIRE = frozenset(MON.id_from_name(name) for name in (
    'fire ant', 'fire giant', 'hell hound pup', 'hell hound', 'red mold', 'red dragon',
))
SLEEP = frozenset(MON.id_from_name(name) for name in (
    'Woodland-elf', 'Green-elf', 'Grey-elf', 'elf-lord', 'Elvenking', 'orange dragon',
))


def enabled(agent):
    return jf_config.QUEST_POISON or (jf_config.QUEST_KIT and agent.blstats.experience_level >= jf_config.QUEST_FOOD_XL)


def note_message(agent, msg):
    if not enabled(agent):
        return
    if 'You feel a little sick!' in msg:
        agent._quest_poison_res = False
    elif 'You feel warmer.' in msg:
        agent._quest_fire_res = False
    elif 'You feel a momentary chill.' in msg:
        agent._quest_fire_res = True
    elif 'You feel wide awake.' in msg:
        agent._quest_sleep_res = True
    elif 'You feel healthy.' in msg or 'You feel especially healthy.' in msg:
        if agent.blstats.time <= getattr(agent, '_quest_poison_meal_until', -1):
            agent._quest_poison_res = True
            agent.log('QUEST FOOD acquired poison resistance')


def can_risk(agent, monster_id):
    bl = agent.blstats
    return (monster_id in POISON and bl.hitpoints >= 52 and bl.hitpoints >= .8 * bl.max_hitpoints
            and bl.strength >= 13 and not agent.character.prop.polymorph)


def benefit(agent, mid):
    if mid in POISON and not getattr(agent, '_quest_poison_res', False):
        return 'poison'
    if jf_config.QUEST_KIT and agent.blstats.experience_level >= jf_config.QUEST_FOOD_XL:
        if mid in FIRE and not getattr(agent, '_quest_fire_res', False):
            return 'fire'
        if mid in SLEEP and not getattr(agent, '_quest_sleep_res', False):
            return 'sleep'
    return None


@Strategy.wrap
def eat_for_resistance(agent):
    from .quest_kit import _quiet

    bl = agent.blstats
    if (not enabled(agent)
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
            if bl.time - turn > 25 or benefit(agent, mid) is None:
                continue
            if MON.permonst(mid).cnutrit >= 500 and bl.hunger_state < Hunger.HUNGRY:
                continue
            if agent._is_corpse_editable(mid, turn):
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
        kind = benefit(agent, mid)
        agent.log(f'QUEST FOOD seeking {kind} resistance from {meal.text!r}')
        if kind == 'poison':
            agent._quest_poison_meal_until = agent.blstats.time + 30
        agent.inventory.eat(meal)
