"""Use the Castle wand for the expedition below the completed role Quest."""

import nle.nethack as nh

from . import jf_config, objects as O
from .item import Item
from .strategy import Strategy


CONFLICT = O.from_name('conflict', nh.RING_CLASS)
WISH_CONFLICT = 'blessed ring of conflict'
SLOW = O.from_name('slow digestion', nh.RING_CLASS)
WISH_SLOW = 'blessed ring of slow digestion named #sustenance'
CONTROL = O.from_name('teleport control', nh.RING_CLASS)
WISH_CONTROL = 'blessed ring of teleport control named #questcompass'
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
    if agent.carried_food_nutrition() < 1600 and 'horn of plenty' not in known:
        return quest_kit.WISH_PROVISIONS
    if 'conflict' not in known:
        return WISH_CONFLICT
    if getattr(agent, '_quest_new_castle_wand', False) and 'slow digestion' not in known:
        return WISH_SLOW
    if jf_config.QUEST_CASTLE_ORB and 'teleport control' not in known:
        return WISH_CONTROL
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
def finish_outfitting(agent):
    from . import tele_route
    from .castle_front import TOWERS
    from .glyph import Hunger
    if not getattr(agent, '_quest_new_castle_wand', False) or not at_castle(agent):
        yield False
        return
    bl = agent.blstats
    here = agent.global_logic.dive.castle._pos()
    ring = agent.inventory.items
    prop = agent.character.prop
    wand = tele_route.wishing_wand(agent)
    if (not any(here == chest for _, _, _, chest, _ in TOWERS.values()) or wand is None
            or bl.hitpoints < .72 * bl.max_hitpoints or bl.hunger_state >= Hunger.WEAK
            or prop.hallu or prop.blind or prop.confusion or prop.stun or prop.polymorph):
        yield False
        return
    if getattr(agent, '_outfitting_since', None) is None:
        agent._outfitting_since = bl.time
    if bl.time - agent._outfitting_since >= 165:
        yield False
        return
    known = {i.object.name for i in ring if i.is_unambiguous()}
    if {'horn of plenty', 'conflict', 'slow digestion', 'teleport control'} <= known:
        yield False
        return
    scroll = tele_route.charging_scroll(agent)
    if scroll is not None and tele_route._known_empty(agent,wand) and not tele_route._recharged(agent,wand):
        yield True
        tele_route._read_charging(agent,wand,scroll)
        return
    if getattr(agent, '_outfit_attempt', 0) >= 120:
        yield False
        return
    yield True
    agent._outfit_attempt = getattr(agent, '_outfit_attempt', 0) + 1
    if agent._outfit_attempt % 20 == 1:
        agent.log(f'QUEST CASTLE preparing on the chest with {wand.text!r} (attempt {agent._outfit_attempt})')
    agent.zap(wand,None)
    ring.update(force=True)


@Strategy.wrap
def wear_conflict(agent):
    from . import power_route
    if (not getattr(agent, '_quest_castle_stocked', False) or not at_castle(agent)
            or agent.character.prop.polymorph or agent.current_level().shop[agent.blstats.y, agent.blstats.x]
            or agent.blstats.time < getattr(agent, '_conflict_retry', 0)):
        yield False
        return
    if getattr(agent, '_quest_new_castle_wand', False):
        desired = (CONFLICT, SLOW)
    else:
        desired = (CONFLICT, CONTROL) if jf_config.QUEST_CASTLE_ORB else (CONFLICT,)
    ring = next((it for goal in desired for it in agent.inventory.items if it.shop_status == Item.NOT_SHOP
                 and it.is_unambiguous() and it.object == goal and not it.equipped and it.status != Item.CURSED), None)
    worn = power_route.worn_rings(agent)
    spare = next((it for it in worn if not (it.is_unambiguous() and it.object in desired)
                  and not power_route.known_cursed(it)), None)
    if ring is None or (len(worn) >= 2 and spare is None):
        yield False
        return
    yield True
    agent._conflict_retry = agent.blstats.time + 12
    if len(worn) >= 2:
        power_route._remove(agent, spare)
    else:
        power_route._put_on(agent, ring, 'prepare the expedition rings before leaving the Castle')
