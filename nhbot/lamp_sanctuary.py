"""Keep a carried lamp and water together and use an observed temple to prepare them."""
from . import quest_kit, utils
from .character import Character
from .glyph import G, MON, Hunger
import nle.nethack as nh
from nle.nethack import actions as A
from .item import Item
from .level import Level
from .strategy import Strategy


def _summoning_bag(item):
    return (item.shop_status == Item.NOT_SHOP and item.is_unambiguous()
            and item.object.name == 'bag of tricks' and '(0:0)' not in (item.text or ''))


def keep(item, agent):
    carry = getattr(agent, '_lamp_offering', None)
    if carry and item.is_corpse() and item.monster_id == carry[0] and agent.blstats.time - carry[1] <= 42:
        return True
    return (item.shop_status == Item.NOT_SHOP
            and (quest_kit._lamp(item) or item.is_unambiguous() and item.object == quest_kit.WATER))


def _ordinary_conversion(agent, altar, for_water=False):
    """Consider fresh offerings at a shallow, ordinary altar; staffed Minetown temples keep their priests."""
    level = agent.current_level()
    b = agent.blstats
    key = level.key(), altar
    priest = {MON.from_name('aligned priest'), MON.from_name('high priest')}
    if (level.dungeon_number != Level.DUNGEONS_OF_DOOM or b.depth > 8
            or utils.isin(agent.glyphs, priest).any() or agent.prayer_failed
            or (agent.global_logic.dive._align_est or 0) < 10):
        return False
    attempts = agent.__dict__.setdefault('_lamp_offers_tried', {})
    if attempts.get(key, 0) >= (7 if for_water else 3):
        return False
    # Freshness is timed from the observed kill, not from the moment we first saw the carcass.
    offering = getattr(agent, '_lamp_offering', None)
    dis = agent.bfs()
    held = next((it for it in agent.inventory.items if offering and it.is_corpse()
                 and it.monster_id == offering[0] and b.time - offering[1] <= 45
                 and agent.global_logic.can_sacrify(it)), None)
    pos = b.y, b.x
    if held is not None:
        if pos != altar:
            return _move(agent, altar)
        if agent.blstats.hunger_state >= Hunger.HUNGRY:
            return False
        attempts[key] = attempts.get(key, 0) + 1
        agent._lamp_offering = None
        mark = len(agent._message_history)
        agent.log(f'LAMP SANCTUARY offering {held.text!r} on the ordinary {level.altars[altar]} altar')
        with agent.atom_operation():
            agent.step(A.Command.OFFER)
            while 'sacrifice it?' in agent.message or 'sacrifice one?' in agent.message:
                agent.type_text('n')
            if 'What do you want to sacrifice?' in agent.message:
                agent.type_text(agent.inventory.items.get_letter(held))
        response = ' '.join(dict.fromkeys(agent._message_history[mark:] + [agent.message]))
        agent.log(f'LAMP SANCTUARY offering result {response[:420]!r}')
        if ('feeling of reconciliation' in response.lower() or 'four-leaf clover' in response.lower()):
            agent._lamp_altar_ready = level.key(), altar, b.time
        if 'altar glows' in response.lower() or 'conflict between' in response.lower():
            level.altars[altar] = Character.UNKNOWN
            agent.exploration.check_altar().run()
        return True
    candidates = []
    ignored = agent.__dict__.setdefault('_lamp_offers_missing', set())
    for tile, bodies in level.corpses_to_eat.items():
        if dis[tile] < 0 or dis[tile] > 14 or level.shop[tile]:
            continue
        for mon, at in bodies.items():
            if (key, tile, mon, at) in ignored or b.time - at + dis[tile] + max(abs(tile[0]-altar[0]),abs(tile[1]-altar[1])) > 40:
                continue
            candidates.append((dis[tile],tile,mon,at))
    if candidates:
        _,tile,mon,at = min(candidates)
        if tile != pos:
            return _move(agent,tile)
        ignored.add((key,tile,mon,at))
        body = next((it for it in agent.inventory.get_items_below_me()
                     if it.is_corpse() and it.monster_id == mon and it.shop_status == Item.NOT_SHOP
                     and agent.global_logic.can_sacrify(it) and it.weight() <= (500 if max(abs(tile[0]-altar[0]),abs(tile[1]-altar[1])) <= 5 else 200)), None)
        if body:
            agent._lamp_offering = mon,at
            agent.inventory.pickup(body,1)
            agent.log(f'LAMP SANCTUARY collected a fresh offering {body.text!r}')
        return True
    if for_water:
        return False
    watch = agent.__dict__.setdefault('_lamp_altar_watch', {})
    first = watch.setdefault(key,b.time)
    if b.time-first > 200:
        return False
    if pos != altar:
        return _move(agent,altar)
    if agent.wield_best_melee_weapon():
        return True
    bag = next((it for it in agent.inventory.items if _summoning_bag(it)), None)
    summons = agent.__dict__.setdefault('_lamp_altar_summons', {})
    if (bag and b.experience_level >= 8 and b.hitpoints == b.max_hitpoints
            and b.time - summons.get(key, (-100, 0))[0] >= 15 and summons.get(key, (0, 0))[1] < 3):
        summons[key] = b.time, summons.get(key, (0, 0))[1] + 1
        mark = len(agent._message_history)
        with agent.atom_operation():
            agent.step(A.Command.APPLY)
            if 'What do you want to use or apply?' in agent.message:
                agent.type_text(agent.inventory.items.get_letter(bag))
        response = ' '.join(dict.fromkeys(agent._message_history[mark:] + [agent.message]))
        agent.log(f'LAMP SANCTUARY used known bag for an offering: {response[:250]!r}')
        return True
    if b.time == first:
        agent.log('LAMP SANCTUARY waiting briefly for a fresh offering at the ordinary altar')
    agent.search(5)
    return True


def _move(agent, dest):
    b = agent.blstats
    if (b.y, b.x) == dest or agent.bfs()[dest] < 0:
        return False
    agent.go_to(*dest, max_steps=1)
    return True


@Strategy.wrap
def equip_lamp_gift(agent):
    """Fit the confirmed wishing reward before the dive resumes."""
    b = agent.blstats
    if (b.time > getattr(agent, '_lamp_cloak_until', -1) or b.hitpoints < .75 * b.max_hitpoints
            or b.hunger_state >= Hunger.WEAK or agent.character.prop.polymorph or not quest_kit._quiet(agent, 4)):
        yield False
        return
    inv = agent.inventory
    cloak = next((it for it in inv.items if it.shop_status == Item.NOT_SHOP and it.is_unambiguous()
                  and it.object.name == 'cloak of magic resistance'), None)
    old = inv.items.cloak
    if cloak is None or cloak.equipped or old is not None and old.status == Item.CURSED:
        yield False
        return
    yield True
    if old is not None and not inv.takeoff(old):
        agent._lamp_cloak_until = -1
        return
    cloak = next((it for it in inv.items if it.is_unambiguous() and it.object.name == 'cloak of magic resistance'
                  and it.shop_status == Item.NOT_SHOP), None)
    if cloak is not None and quest_kit._quiet(agent, 4) and inv.wear(cloak):
        inv.items.update(force=True)
        actual = inv.items.cloak
        if actual is not None and actual.is_unambiguous() and actual.object.name == 'cloak of magic resistance':
            agent.log(f'LAMP SANCTUARY equipped wished cloak: {actual.text!r}, AC={agent.blstats.armor_class}')
            agent._lamp_cloak_until = -1


@Strategy.wrap
def prepare(agent):
    b = agent.blstats
    level = agent.current_level()
    camp = getattr(agent, '_lamp_prayer_camp', None)
    camping = camp is not None and camp[0] == level.key() and b.time <= camp[2]
    if (agent.character.role != Character.VALKYRIE or b.experience_level < 6
            or level.dungeon_number not in (0, 2) or b.depth >= 18
            or (b.hunger_state >= Hunger.HUNGRY and not camping)
            or b.hitpoints * 4 < b.max_hitpoints * 3 or agent.character.prop.hallu
            or agent.character.prop.blind):
        yield False
        return
    if not (quest_kit._altar_quiet(agent, 4) if camping else quest_kit._quiet(agent, 4)):
        shrine = next((p for (key, p), start in getattr(agent, '_lamp_altar_watch', {}).items()
                       if key == level.key() and b.time - start <= 200), None)
        if camping:
            shrine = camp[1]
        if shrine is None or b.time < getattr(agent, '_lamp_foe_rest', 0):
            yield False
            return
        yield True
        if agent.wield_best_melee_weapon():
            return
        if not agent.fight2().until(agent, lambda: agent.blstats.time-b.time >= 5
                                    or agent.blstats.hitpoints < .7 * b.max_hitpoints
                                    or agent.current_level().key() != level.key()).run(return_condition=True):
            agent._lamp_foe_rest = b.time + 3
        return
    inv = agent.inventory
    lamps = [i for i in inv.items if quest_kit._lamp(i) and i.shop_status == Item.NOT_SHOP]
    if not lamps or any(i.status == Item.BLESSED for i in lamps):
        yield False
        return
    water = [i for i in inv.items if i.shop_status == Item.NOT_SHOP and i.is_unambiguous()
             and i.object == quest_kit.WATER]
    if not water or any(quest_kit._holy(i) for i in water):
        yield False
        return
    now = b.time
    init = getattr(agent, '_lamp_water_started', None)
    if init is None:
        agent._lamp_water_started = init = now
        agent.log(f'LAMP SANCTUARY carrying a lamp and {sum(i.count for i in water)} water; looking for an altar')
    # The normal policy may enter another temple long after the deliberate one-off trip has ended.
    # Give each newly observed altar its own window for BUC identification and a prayer.
    notices = agent.__dict__.setdefault('_lamp_altar_notices', {})
    for key, candidate in agent.levels.items():
        for tile, align in candidate.altars.items():
            if notices.get((key, tile)) != align:
                notices[key, tile] = align
                if key[0] == Level.DUNGEONS_OF_DOOM and align in (Character.UNKNOWN, agent.character.alignment):
                    agent._lamp_recent_altar = key, tile, now
                agent.log(f'LAMP SANCTUARY known {key} altar {tile} alignment {align}, hero {agent.character.alignment}')
    if level.altars:
        visits = agent.__dict__.setdefault('_lamp_altar_visits', {})
        if level.key() not in visits:
            visits[level.key()] = now
            agent.log(f'LAMP SANCTUARY orientation at {level.key()} with {level.altars}')
        deadline = visits[level.key()] + 900
    else:
        deadline = init + 700
    recent = getattr(agent, '_lamp_recent_altar', None)
    if recent is not None:
        deadline = max(deadline, recent[2] + 420)
    if camping:
        deadline = max(deadline, camp[2])
    if now > deadline or now < getattr(agent, '_lamp_water_wait', 0):
        yield False
        return
    # Reuse any observed, reachable suitable altar. MineTown has a guaranteed temple on Mines 3 or 4.
    alts = [(k, p, alignment) for k, lv in agent.levels.items() for p, alignment in lv.altars.items()
            if k[0] in (0, 2) and alignment in (Character.UNKNOWN, agent.character.alignment)]
    dis = agent.bfs()
    here = [(p, al) for key, p, al in alts if key == level.key() and dis[p] >= 0]
    if here:
        pos, al = min(here, key=lambda kv: (kv[1] != agent.character.alignment, dis[kv[0]]))
        yield True
        if _move(agent, pos):
            return
        if al == Character.UNKNOWN:
            agent.exploration.check_altar().run()
            agent.log(f'LAMP SANCTUARY altar {pos}, alignment={level.altars.get(pos)} hero={agent.character.alignment}')
            return
        if camp is None or camp[:2] != (level.key(), pos):
            agent._lamp_prayer_camp = level.key(), pos, b.time + 1450
            agent.log(f'LAMP SANCTUARY holding the confirmed coaligned altar, last prayer {agent.last_prayer_turn}')
        from . import power_route
        if any(not power_route.buc_known(i) for i in lamps + water):
            power_route._altar_step(agent, pos)
            agent._lamp_water_wait = now + 3
            return
        if not quest_kit.bless_water(agent).run(return_condition=True):
            if b.hunger_state < Hunger.HUNGRY and _ordinary_conversion(agent, pos, for_water=True):
                return
            if b.time >= getattr(agent, '_lamp_prayer_report', 0):
                agent._lamp_prayer_report = b.time + (35 if b.hunger_state >= Hunger.HUNGRY else 100)
                agent.log(f'LAMP SANCTUARY waiting at altar, prayer={agent.is_safe_to_pray(1200)}, hunger={b.hunger_state}, health={b.hitpoints}/{b.max_hitpoints}')
            if b.hunger_state >= Hunger.FAINTING and agent.blstats.time - (agent.last_prayer_turn or 0) < 800:
                agent._lamp_water_wait = b.time + 8
            else:
                agent.search(3 if b.hunger_state >= Hunger.WEAK else 7)
        return
    # Remembered islands of mapped terrain can be disconnected from the arrival staircase.
    # Explore toward the altar; a normal dungeon wall can be opened with the hero's pick.
    local_cutoff = [p for key, p, _ in alts if key == level.key()]
    local_cutoff += [p for (key, p), started in getattr(agent, '_lamp_altar_watch', {}).items()
                     if key == level.key() and now - started <= 200 and dis[p] < 0]
    if local_cutoff and level.dungeon_number == Level.DUNGEONS_OF_DOOM:
        dest = local_cutoff[0]
        yield True
        pos = b.y, b.x
        distance = lambda p: max(abs(p[0] - dest[0]), abs(p[1] - dest[1]))
        tool = agent.global_logic.dive.digging_tool()
        if tool is not None and tool.object.name == 'dwarvish mattock' and agent.inventory.items.off_hand is not None:
            tool = None
        options = [p for p in zip(*((dis >= 0) & ~level.shop).nonzero()) if distance(p) < distance(pos)]
        closest = min(options, key=lambda p: (distance(p), dis[p]), default=None)
        if closest is not None and _move(agent, closest):
            return
        blocks = [q for q in agent.neighbors(*pos, shuffle=False) if distance(q) < distance(pos)
                  and not level.shop[q] and (agent.glyphs[q] in G.WALL or agent.glyphs[q] in G.STONE)
                  and q not in agent.global_logic.dive._valley_undiggable_doors]
        if blocks and tool is not None and not level.shop[pos]:
            block = min(blocks, key=lambda q: (distance(q),abs(q[0]-dest[0])+abs(q[1]-dest[1])))
            agent.log(f'LAMP SANCTUARY making a passage to the visible altar at {dest}')
            agent.global_logic.dive.dig_toward(tool, *block)
            return
        if not agent.exploration.explore1(0, kick_doors=False).until(
                agent, lambda: agent.bfs()[dest] >= 0 or agent.blstats.time - now > 8
                or not quest_kit._quiet(agent, 4)).run(return_condition=True):
            attempts = agent.__dict__.setdefault('_lamp_unreachable', {})
            tries = attempts.get((level.key(),dest),0) + 1
            attempts[level.key(),dest] = tries
            if tries >= 4:
                if recent and recent[0] == level.key():
                    agent._lamp_recent_altar = None
                agent._lamp_water_wait = now + 200
            else:
                agent.search(3)
        return
    neutral = [pos for pos, alignment in level.altars.items() if alignment in (Character.NEUTRAL, Character.CHAOTIC)
               and dis[pos] >= 0 and level.dungeon_number == Level.DUNGEONS_OF_DOOM and b.depth <= 8]
    if neutral:
        altar = min(neutral,key=lambda p: dis[p])
        yield True
        if not _ordinary_conversion(agent, altar):
            agent._lamp_water_wait = now + 16
        return
    for key, _, _ in alts:
        if key == level.key():
            continue
        path = agent.exploration.get_path_to_level(*key)
        if path and len(path) <= 5:
            pos, _, direction = path[0]
            if dis[pos] < 0:
                continue
            yield True
            if not _move(agent, pos):
                agent.move(direction)
            return
    if (recent and now - recent[2] < 420 and level.dungeon_number == recent[0][0]
            and 0 < level.level_number - recent[0][1] <= 3):
        upstairs = [p for p in level.get_stairs(up=True) if dis[p] >= 0]
        yield True
        if upstairs:
            stair = min(upstairs, key=lambda p: dis[p])
            if not _move(agent, stair):
                agent.move('<')
            return
        if not agent.exploration.explore1(0, kick_doors=False).until(
                agent, lambda: bool(level.get_stairs(up=True)) or agent.blstats.time - now > 8
                or not quest_kit._quiet(agent, 4)).run(return_condition=True):
            agent._lamp_water_wait = now + 5
        return
    if level.dungeon_number != Level.GNOMISH_MINES or level.level_number > 4:
        yield False
        return
    town = level.key() == agent.global_logic.minetown_level or level.key() in agent.global_logic.dive._town_levels
    if level.altars and not alts:
        yield False
        return
    stairs = [p for p in level.get_stairs(down=True) if dis[p] >= 0]
    if level.level_number < 4 and not town and stairs:
        yield True
        stair = min(stairs, key=lambda p: dis[p])
        if not _move(agent, stair):
            agent.move('>')
        return
    yield True
    key = level.key()
    def stop():
        return (agent.current_level().key() != key or agent.blstats.time - now > 12
                or not quest_kit._quiet(agent, 4) or bool(level.altars))
    if not agent.exploration.explore1(0, kick_doors=False).until(agent, stop).run(return_condition=True):
        agent._lamp_water_wait = now + 12
