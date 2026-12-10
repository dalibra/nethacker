"""Dilute a spare carried potion at a visible dungeon fountain before a two-item water prayer."""
import nle.nethack as nh
from nle.nethack import actions as A

from . import quest_kit, utils
from .glyph import G, Hunger
from .item import Item
from .level import Level
from .strategy import Strategy


def candidate(item):
    if item.category != nh.POTION_CLASS or item.shop_status != Item.NOT_SHOP:
        return False
    if item.is_unambiguous():
        return item.object.name in {'booze', 'blindness', 'confusion', 'hallucination', 'fruit juice',
                                    'sickness', 'sleeping', 'paralysis', 'oil'}
    return True


@Strategy.wrap
def make_water(agent):
    b = agent.blstats
    lv = agent.current_level()
    if (lv.dungeon_number != Level.DUNGEONS_OF_DOOM or b.depth > 12 or b.experience_level < 7
            or b.hitpoints < min(85, b.max_hitpoints) or b.hunger_state >= Hunger.HUNGRY
            or not getattr(agent, '_lamp_preparation_committed', False) or agent.character.prop.blind
            or agent.character.prop.hallu or agent.character.prop.confusion or not quest_kit._quiet(agent, 7)):
        yield False
        return
    water = sum(i.count for i in agent.inventory.items if i.shop_status == Item.NOT_SHOP
                and i.is_unambiguous() and i.object == quest_kit.WATER)
    suit = agent.inventory.items.suit
    if (suit is None or suit.status != Item.CURSED or water != 1
            or not any(quest_kit._lamp(i) for i in agent.inventory.items)):
        yield False
        return
    dis = agent.bfs()
    fountains = list(zip(*utils.isin(lv.objects, G.FOUNTAIN).nonzero()))
    observed = agent.__dict__.setdefault('_lamp_fountains_reported', set())
    state = lv.key(), tuple(fountains)
    if state not in observed:
        observed.add(state)
        agent.log(f'LAMP FOUNTAIN observed {len(fountains)} fountains, reachable distances {[int(dis[p]) for p in fountains]}')
    attempts = agent.__dict__.setdefault('_lamp_fountain_attempts', {})
    options = [p for p in fountains if 0 <= dis[p] <= 22 and not lv.shop[p] and attempts.get((lv.key(), p),0) < 4]
    spare = next((i for i in agent.inventory.items if candidate(i) and 'diluted' in (i.text or '')), None)
    if spare is None:
        spare = next((i for i in sorted(agent.inventory.items,key=lambda x:not x.is_unambiguous()) if candidate(i)),None)
    if not options or spare is None:
        # On the Oracle's part of the main dungeon a short exploration may reveal public fountains.
        if spare is None or lv.altars or not 5 <= b.depth <= 9:
            yield False
            return
        by_floor = agent.__dict__.setdefault('_lamp_fountain_survey', {})
        start = by_floor.setdefault(lv.key(), b.time)
        total = getattr(agent, '_lamp_fountain_survey_spent', 0)
        if b.time - start >= 135 or total >= 360 or b.time < getattr(agent, '_lamp_fountain_rest', 0):
            yield False
            return
        yield True
        now = b.time
        if now == start:
            agent.log(f'LAMP FOUNTAIN surveying the dungeon floor with a spare {spare.text!r}')
        if not agent.exploration.explore1(0, kick_doors=False).until(
                agent, lambda: bool(utils.isin(lv.objects,G.FOUNTAIN).any()) or agent.blstats.time - now >= 9
                or agent.current_level().key() != lv.key() or not quest_kit._quiet(agent, 7)).run(return_condition=True):
            agent._lamp_fountain_rest = b.time + 8
        agent._lamp_fountain_survey_spent = total + max(1, agent.blstats.time - now)
        return
    tile = min(options,key=lambda p:dis[p])
    yield True
    if (b.y,b.x) != tile:
        agent.go_to(*tile,max_steps=1)
        return
    key = lv.key(),tile
    attempts[key] = attempts.get(key,0) + 1
    letter = agent.inventory.items.get_letter(spare)
    mark = len(agent._message_history)
    agent.log(f'LAMP FOUNTAIN dipping spare potion {spare.text!r}, with {water} water already owned')
    def answers():
        for _ in range(12):
            prompt = agent.single_message or ''
            if 'What do you want to dip?' in prompt:
                yield letter
            elif 'into the fountain?' in prompt:
                yield 'y'
            elif 'What do you want to dip' in prompt and 'into?' in prompt:
                yield A.Command.ESC
            else:
                return
    with agent.atom_operation():
        agent.step(A.Command.DIP, answers())
    agent.inventory.items.update(force=True)
    msg = ' '.join(dict.fromkeys(agent._message_history[mark:] + [agent.message]))
    agent.log(f'LAMP FOUNTAIN result {msg[:380]!r}')
