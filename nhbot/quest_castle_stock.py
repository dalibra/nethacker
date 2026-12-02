"""Use the Castle wand for the expedition below the completed role Quest."""

import nle.nethack as nh

from . import jf_config, objects as O
from .item import Item
from .strategy import Strategy


CONFLICT = O.from_name('conflict', nh.RING_CLASS)
WISH_CONFLICT = 'blessed ring of conflict'
CONTROL = O.from_name('teleport control', nh.RING_CLASS)
WISH_CONTROL = 'blessed ring of teleport control named #questcompass'
SLOW = O.from_name('slow digestion', nh.RING_CLASS)
WISH_SLOW = 'blessed ring of slow digestion named #sustenance'
WISH_ROD = 'blessed wand of death named #rodney'
GUARDS = {'xorn', 'ettin', 'winged gargoyle', 'master mind flayer', 'mind flayer',
          'minotaur', 'Olog-hai', 'ice troll', 'rock troll', 'troll', 'captain',
          'baluchitherium', 'titanothere', 'mumak', 'purple worm', 'titan'}


def at_castle(agent):
    dive = agent.global_logic.dive
    return ({'bell', 'orb'} <= dive.quest_route.carry
            and agent.current_level().key() == dive.castle.castle_key)


def choose(agent, known):
    from . import power, quest_kit
    if not at_castle(agent):
        return None
    if 'teleport control' not in known:
        return WISH_CONTROL
    if not getattr(agent, '_quest_purge_wished', False):
        return '3 uncursed scrolls of genocide named #specific'
    if 'slow digestion' not in known:
        return WISH_SLOW
    if not getattr(agent, '_quest_death_wished', False) and not any(
            it.is_wand() and it.is_unambiguous() and it.object.name == 'death'
            and not agent.inventory.is_known_empty(it) for it in agent.inventory.items):
        return WISH_ROD
    if 'horn of plenty' not in known and agent.carried_food_nutrition() < 1600:
        return quest_kit.WISH_PROVISIONS
    if 'conflict' not in known:
        return WISH_CONFLICT
    if 'speed boots' not in known:
        return power.WISH_SPEED
    if 'levitation' not in known:
        return power.WISH_LEV_RING
    if 'amulet of life saving' not in known:
        return power.WISH_LS
    return quest_kit.WISH_HEALING


@Strategy.wrap
def repel_guards(agent):
    if (not at_castle(agent) or agent.character.prop.polymorph or agent.character.prop.confusion
            or agent.blstats.time < getattr(agent, '_quest_guard_ray_retry', 0)):
        yield False
        return
    bl = agent.blstats
    near = sorted(((max(abs(int(y)-bl.y), abs(int(x)-bl.x)), int(y), int(x), mon.mname)
                   for _, y, x, mon, *_ in agent.get_visible_monsters()))
    adjacent = sum(d <= 1 for d, *_ in near)
    guards = agent.global_logic.mino
    worn = {it.object.name for it in agent.inventory.items if it.equipped and it.is_unambiguous()}
    shielded = bool(worn & {'gray dragon scale mail', 'silver dragon scale mail', 'gray dragon scales',
                           'silver dragon scales', 'amulet of reflection', 'shield of reflection',
                           'cloak of magic resistance'})
    wand = guards._wand(('death',))[0] if shielded else None
    wand = wand or guards._wand(('teleportation',))[0]
    if wand is None:
        yield False
        return
    for distance, y, x, name in near:
        extreme = adjacent >= 2 and bl.hitpoints < .65 * bl.max_hitpoints
        if distance > 4 or (name not in GUARDS and not extreme):
            continue
        line = guards._line((0,y,x))
        if line is None or agent.global_logic.known._line_hits_peaceful(*line[2]):
            continue
        dy, dx = line[2]
        from .glyph import G
        sight = [agent.current_level().objects[bl.y+i*dy, bl.x+i*dx] for i in range(1, distance)]
        if any(tile in G.WALL or tile in G.DOOR_CLOSED for tile in sight):
            continue
        yield True
        agent._quest_guard_ray_retry = bl.time + 2
        agent.log(f'QUEST CASTLE using {wand.text!r} against {name} at distance {distance}')
        agent.zap(wand,line[0])
        return
    yield False


@Strategy.wrap
def wear_conflict(agent):
    from . import power_route
    if (not getattr(agent, '_quest_castle_stocked', False) or not at_castle(agent)
            or agent.character.prop.polymorph or agent.current_level().shop[agent.blstats.y, agent.blstats.x]
            or agent.blstats.time < getattr(agent, '_conflict_retry', 0)):
        yield False
        return
    desired = (CONTROL, SLOW)
    worn = power_route.worn_rings(agent)
    equipped = {it.object for it in worn if it.is_unambiguous()}
    ring = next((it for goal in desired if goal not in equipped for it in agent.inventory.items
                 if it.shop_status == Item.NOT_SHOP and it.is_unambiguous() and it.object == goal
                 and not it.equipped and it.status != Item.CURSED), None)
    spare = next((it for it in worn if not power_route.known_cursed(it)
                  and (not it.is_unambiguous() or it.object not in desired
                       or sum(other.is_unambiguous() and other.object == it.object for other in worn) > 1)), None)
    if ring is None or (len(worn) >= 2 and spare is None):
        yield False
        return
    yield True
    agent._conflict_retry = agent.blstats.time + 12
    if len(worn) >= 2:
        power_route._remove(agent, spare)
    else:
        power_route._put_on(agent, ring, 'prepare the expedition rings before leaving the Castle')
