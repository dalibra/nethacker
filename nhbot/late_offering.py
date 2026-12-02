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
    if (level.dungeon_number != Level.DUNGEONS_OF_DOOM or b.depth > 15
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
        floor = agent.inventory.get_items_below_me()
        distance = max(abs(tile[0]-altar[0]),abs(tile[1]-altar[1]))
        body = next((it for it in floor if it.is_corpse() and it.monster_id == mon
                     and it.shop_status == Item.NOT_SHOP and agent.global_logic.can_sacrify(it)
                     and (distance==0 or it.weight() <= (1300 if distance==1 else 1000 if distance<=3 else 500 if distance<=5 else 200))), None)
        if any(it.is_corpse() for it in floor):
            agent.log(f'LATE WATER fresh pile at {tile} for {altar}; {[(it.text,it.weight(),it.shop_status) for it in floor if it.is_corpse()]}')
        if body and distance==0:
            label=MON.permonst(mon+nh.GLYPH_MON_OFF).mname
            mark=len(agent._message_history)
            def answer_floor():
                for _ in range(16):
                    prompt=agent.single_message or ''
                    if 'sacrifice it?' in prompt or 'sacrifice one?' in prompt:
                        yield 'y' if label in prompt and 'corpse' in prompt else 'n'
                    else:
                        if 'What do you want to sacrifice?' in prompt:yield A.Command.ESC
                        return
            with agent.atom_operation():
                agent.step(A.Command.OFFER,answer_floor())
            reply=' '.join(dict.fromkeys(agent._message_history[mark:]+[agent.message]))
            agent.log(f'LAMP SANCTUARY offering result from the floor {reply[:420]!r}')
            if 'altar glows' in reply.lower() or 'conflict between' in reply.lower():
                level.altars[altar]=Character.UNKNOWN
                agent.exploration.check_altar().run()
            return True
        if body:
            agent._lamp_offering = mon,at
            agent._late_lamp_lift = (distance==1 and b.hitpoints>=.8*b.max_hitpoints and quest_kit._altar_quiet(agent,5))
            try:
                agent.inventory.pickup(body,1)
            finally:
                agent._late_lamp_lift = False
            agent.log(f'LAMP SANCTUARY collected a fresh offering {body.text!r}')
        return True
    if for_water:
        return False
    watch = agent.__dict__.setdefault('_lamp_altar_watch', {})
    first = watch.setdefault(key,b.time)
    if b.time-first > 320:
        return False
    if pos != altar:
        return _move(agent,altar)
    if agent.wield_best_melee_weapon():
        return True
    nearby = [m for m in agent.get_visible_monsters() if max(abs(m[1]-b.y),abs(m[2]-b.x)) <= 5]
    if len(nearby) == 1 and b.hitpoints >= max(45,.9*b.max_hitpoints):
        _, my, mx, monster, _ = nearby[0]
        if max(abs(my-b.y),abs(mx-b.x)) == 1 and monster.mname in ('green mold', 'brown mold'):
            swings = agent.__dict__.setdefault('_late_mold_swings', {})
            count = swings.get((key,my,mx), 0)
            if count < 4:
                swings[key,my,mx] = count+1
                agent.log(f'LATE WATER confronting {monster.mname} beside the altar')
                agent.melee_attack(my,mx)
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
    handles = agent.__dict__.setdefault('_late_offering_wands', {})
    old_time, tries = handles.get(key, (-100, 0))
    wands = [i for i in agent.inventory.items if i.shop_status == Item.NOT_SHOP and i.is_unambiguous()
             and i.object.name == 'create monster' and '(0:0)' not in (i.text or '')]
    if (wands and b.experience_level >= 10 and b.hitpoints >= .9 * b.max_hitpoints
            and b.armor_class <= -2 and b.time-old_time >= 12 and tries < 5 and quest_kit._quiet(agent, 6)):
        handles[key] = b.time,tries+1
        wand = wands[tries % len(wands)]
        mark = len(agent._message_history)
        with agent.atom_operation():
            agent.step(A.Command.ZAP,iter(agent.inventory.items.get_letter(wand)))
        reply = ' '.join(dict.fromkeys(agent._message_history[mark:]+[agent.message]))
        agent.log(f'LATE WATER summoned for an offering with {wand.text!r}: {reply[:200]!r}')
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


