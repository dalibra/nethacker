"""Equipment and consumables used while preparing for the role Quest."""

import nle.nethack as nh
from nle.nethack import actions as A

from . import jf_config, objects as O
from .glyph import Hunger
from .item import Item, flatten_items
from .strategy import Strategy


GAIN_LEVEL = O.from_name('gain level', nh.POTION_CLASS)
MAGIC_LAMP = O.from_name('magic lamp')
BELL = O.from_name('Bell of Opening')
WATER = O.from_name('water', nh.POTION_CLASS)
HIGH_PRICE_POTIONS = {GAIN_LEVEL, O.from_name('paralysis', nh.POTION_CLASS),
                      O.from_name('gain ability', nh.POTION_CLASS)}
WISH_LEVEL = '3 blessed potions of gain level'
WISH_SHIELD = 'blessed greased +2 shield of reflection'
WISH_HEALING = '3 blessed potions of full healing'
WISH_CLOAK = 'blessed greased +2 cloak of magic resistance'
WISH_RETURN = '2 cursed scrolls of teleportation named #questreturn'
WISH_PROVISIONS = 'blessed horn of plenty'
WISH_GUARDIAN = 'blessed figurine of an Archon'
WISH_OPENING = 'blessed wand of opening'
WISH_DEATH = 'blessed wand of death'
OPENING_WAND = O.from_name('opening', nh.WAND_CLASS)
DEATH_WAND = O.from_name('death', nh.WAND_CLASS)


def levelport_target(agent):
    """Choose a destination for an actual level-teleport prompt from known quest progress."""
    if not jf_config.QUEST_KIT:
        return 50
    dive = agent.global_logic.dive
    if 'bell' not in dive.quest_route.carry:
        portal = dive.portal_level
        if getattr(agent, '_quest_withdrawing', False):
            return int(portal[1]) if portal and agent.blstats.experience_level >= 14 else 4
        if (agent.blstats.experience_level >= 14 and portal is not None and portal[0] == 0
                and agent.blstats.depth != portal[1]):
            return int(portal[1])
        return None
    from .endgame import kind
    carried = {kind(item.text or '') for item in flatten_items(agent.inventory.items)}
    if getattr(agent, '_quest_crossing_medusa', False):
        return int(agent.blstats.depth) + 1
    if (dive.castle.castle_key == agent.current_level().key() and dive.castle.given_up
            and {'bell', 'orb'} <= dive.quest_route.carry):
        return int(agent.blstats.depth) + 1
    if {'book', 'holder'} <= carried and agent.blstats.dungeon_number == 1:
        return 50
    return None


def wish(agent):
    from . import power

    identified = {it.object for it in flatten_items(agent.inventory.items)
                  if it.is_unambiguous() and it.shop_status == Item.NOT_SHOP}
    known = {item.name for item in identified}
    dive = agent.global_logic.dive
    if agent.blstats.dungeon_number == 6 and 'Candelabrum of Invocation' not in known:
        from .vlad_tools import PETRIFIER, POTIONS
        if (agent.blstats.level_number <= 2 and agent.inventory.items.gloves is not None
                and not any('trice corpse' in (it.text or '').lower() for it in agent.inventory.items)):
            return PETRIFIER
        if 'paralysis' not in known and not any('#holdvlad' in (it.text or '').lower() for it in agent.inventory.items):
            return POTIONS
    if (dive.castle.castle_key == agent.current_level().key() and 'bell' not in dive.quest_route.carry
            and agent.blstats.experience_level < 14):
        agent._quest_castle_wanderer = True
        if not getattr(agent, '_quest_return_wished', False):
            return WISH_RETURN
    if getattr(agent, '_quest_castle_wanderer', False):
        if (agent.blstats.hunger_state >= Hunger.HUNGRY and 'horn of plenty' not in known
                and agent.carried_food_nutrition() < 150):
            return WISH_PROVISIONS
        if jf_config.QUEST_GUARDIAN and not getattr(agent, '_quest_guardian_wished', False):
            return WISH_GUARDIAN
        if agent.blstats.experience_level < 14 and any('excalibur' in (it.text or '').lower() for it in agent.inventory.items):
            from . import quest_wraith
            if jf_config.QUEST_CASTLE_TRAINING == 'wraiths' and not getattr(agent, '_quest_xp_scroll_wished', False):
                return quest_wraith.WISH
            if jf_config.QUEST_CASTLE_TRAINING == 'potions':
                levels = sum(it.count for it in agent.inventory.items if it.is_unambiguous() and it.object == GAIN_LEVEL)
                if levels + agent.blstats.experience_level < 14:
                    return WISH_LEVEL
    if not known.intersection({'gray dragon scale mail', 'gray dragon scales', 'cloak of magic resistance'}):
        suit = agent.inventory.items.suit
        if suit is not None and suit.status == Item.CURSED:
            return WISH_CLOAK
        return power.WISH_GDSM
    has_reflection = bool(known.intersection({'silver dragon scale mail', 'silver dragon scales',
                                             'amulet of reflection', 'shield of reflection'}))
    if not has_reflection and not jf_config.QUEST_DEFER_REFLECTION:
        return WISH_SHIELD
    from .quest_castle_stock import choose
    expedition = choose(agent, known)
    if expedition is not None:
        return expedition
    from . import tele_route
    travel_wish = {'levitation': (power.WISH_LEV_RING, power.LEV_RING),
                   'teleport control': (tele_route.WISH_TC_RING, tele_route.TC_RING),
                   'death': (WISH_DEATH, DEATH_WAND)}.get(jf_config.QUEST_TRAVEL_WISH)
    if travel_wish and travel_wish[1] not in identified:
        return travel_wish[0]
    if travel_wish is None and 'speed boots' not in known:
        return power.WISH_SPEED
    if agent.blstats.experience_level < 14:
        levels = sum(it.count for it in flatten_items(agent.inventory.items)
                     if it.is_unambiguous() and it.object == GAIN_LEVEL and it.status != Item.CURSED)
        xp_scroll = getattr(agent, '_quest_xp_scroll_wished', False)
        if jf_config.QUEST_WRAITH_PREP and not xp_scroll and agent.blstats.experience_level <= 11:
            if dive.excalibur_candidate() is not None or any('excalibur' in (it.text or '').lower()
                                                            for it in agent.inventory.items):
                from .quest_wraith import WISH
                return WISH
        if (not jf_config.QUEST_WRAITH_PREP or not xp_scroll or jf_config.QUEST_WRAITH_PREP == 'levels') and (
                levels + max(agent.blstats.experience_level, jf_config.QUEST_EXPECTED_LEVEL) < 14):
            if not xp_scroll and agent.blstats.experience_level <= 11 and any(
                    'excalibur' in (item.text or '').lower() for item in flatten_items(agent.inventory.items)):
                from .quest_wraith import WISH
                return WISH
            return WISH_LEVEL
    if jf_config.QUEST_LAST_TRAVEL == 'teleport control' and tele_route.TC_RING not in identified:
        return tele_route.WISH_TC_RING
    if jf_config.QUEST_LAST_TRAVEL in ('opening', 'opening and death') and OPENING_WAND not in identified:
        return WISH_OPENING
    if jf_config.QUEST_LAST_TRAVEL in ('death', 'opening and death') and DEATH_WAND not in identified:
        return WISH_DEATH
    if not has_reflection:
        return WISH_SHIELD
    if 'speed boots' not in known:
        return power.WISH_SPEED
    if power.LEV_RING not in identified:
        return power.WISH_LEV_RING
    if 'amulet of life saving' not in known:
        return power.WISH_LS
    return WISH_HEALING


def keep(item):
    if item.shop_status != Item.NOT_SHOP:
        return False
    if jf_config.QUEST_RATIONS:
        from .quest_rations import known_horn
        if known_horn(item):
            return True
        if item.is_unambiguous() and item.status != Item.CURSED and item.object.name in (
                'unicorn horn', 'eucalyptus leaf', 'extra healing', 'full healing'):
            return True
    if item.is_unambiguous() and item.object in (GAIN_LEVEL, WATER):
        return True
    if item.category == nh.SCROLL_CLASS:
        from .quest_wraith import training_scroll
        return training_scroll(item)
    return item.category == nh.TOOL_CLASS and MAGIC_LAMP in item.objs and item.status != Item.CURSED


def _lamp(item):
    return item.category == nh.TOOL_CLASS and MAGIC_LAMP in item.objs


def _holy(item):
    return item.is_unambiguous() and item.object == WATER and (
        item.status == Item.BLESSED or ' holy water' in (item.text or '').lower())


def _bell(item):
    return BELL in item.objs or 'silver bell' in (item.text or '').lower()


def _quiet(agent, radius=6):
    bl = agent.blstats
    return not any(max(abs(y - bl.y), abs(x - bl.x)) <= radius for _, y, x, *_ in agent.get_visible_monsters())


@Strategy.wrap
def summon_guardian(agent):
    from .glyph import G

    if not jf_config.QUEST_GUARDIAN or agent.character.prop.polymorph or agent.character.prop.hallu:
        yield False
        return
    figurine = next((it for it in agent.inventory.items if 'figurine of an archon' in (it.text or '').lower()
                     and it.status != Item.CURSED and it.shop_status == Item.NOT_SHOP), None)
    if figurine is None or agent.blstats.time < getattr(agent, '_quest_guardian_retry', 0):
        yield False
        return
    bl = agent.blstats
    level = agent.current_level()
    neighbors = [pos for pos in agent.neighbors(bl.y, bl.x, shuffle=False) if level.walkable[pos]
                 and not level.shop[pos] and level.objects[pos] not in G.TRAPS
                 and agent.glyphs[pos] not in G.MONS and agent.glyphs[pos] not in G.PETS]
    if not neighbors:
        yield False
        return
    yield True
    agent._quest_guardian_retry = bl.time + 15
    direction = agent.calc_direction(bl.y, bl.x, *neighbors[0])
    with agent.atom_operation():
        agent.step(A.Command.APPLY, iter(agent.inventory.items.get_letter(figurine)))
        if 'direction' in agent.single_message.lower():
            agent.direction(direction)
    agent.log(f'QUEST KIT applied an Archon figurine: {agent.message!r}')


@Strategy.wrap
def castle_provisions(agent):
    """Bring the wand away from the Castle while training for the role Quest."""
    if not getattr(agent, '_quest_castle_wanderer', False):
        yield False
        return
    from .glyph import MON
    bl = agent.blstats
    inv = agent.inventory
    if bl.time >= getattr(agent, '_next_provision', 0) and bl.hunger_state >= Hunger.HUNGRY:
        horn = next((it for it in inv.items if it.is_unambiguous() and it.object.name == 'horn of plenty'), None)
        if horn is not None and '0:0' not in (horn.uses or '') and not getattr(agent, '_quest_horn_dry', False):
            yield True
            agent._next_provision = bl.time + 20
            with agent.atom_operation():
                agent.step(A.Command.APPLY, iter(inv.items.get_letter(horn)))
            agent.log(f'QUEST KIT horn of plenty: {agent.message!r}')
            agent._quest_horn_dry = 'nothing happens' in agent.message.lower()
            return
        food = [it for it in agent.edible_carried_food() if it.shop_status == Item.NOT_SHOP]
        if not food and bl.hunger_state >= Hunger.WEAK:
            food = [it for it in inv.items if it.is_corpse() and it.monster_id == MON.id_from_name('lizard')]
        if food:
            yield True
            agent._next_provision = bl.time + 6
            inv.eat(food[0])
            return
    dive = agent.global_logic.dive
    scroll = next((it for it in inv.items if '#questreturn' in (it.text or '').lower()), None)
    if (scroll is None or dive.castle.castle_key != agent.current_level().key() or 'bell' in dive.quest_route.carry
            or bl.experience_level >= 14 or agent.character.prop.blind or bl.time < getattr(agent, '_quest_next_withdrawal', 0)):
        yield False
        return
    yield True
    agent._quest_next_withdrawal = bl.time + 500
    agent._quest_withdrawing = True
    try:
        agent.log('QUEST KIT reading a cursed teleport scroll to leave the Castle with the wand')
        with agent.atom_operation():
            agent.step(A.Command.READ, iter(inv.items.get_letter(scroll)))
    finally:
        agent._quest_withdrawing = False


@Strategy.wrap
def leave_medusa(agent):
    from . import power_route

    dive = agent.global_logic.dive
    bl = agent.blstats
    if (not dive.on_medusa_level() or {'bell', 'orb'} - dive.quest_route.carry
            or dive.turns_on_level() < 200 or bl.time < getattr(agent, '_quest_medusa_orb_retry', 0)
            or agent.character.prop.confusion or agent.character.prop.stun or agent.character.prop.polymorph):
        yield False
        return
    stairs = agent.current_level().get_stairs(down=True)
    if stairs and any(agent.bfs()[pos] >= 0 for pos in stairs):
        yield False
        return
    orb = next((it for it in agent.inventory.items if 'orb of fate' in (it.text or '').lower()), None)
    if orb is None:
        yield False
        return
    yield True
    ring = power_route._tc_ring_to_wear(agent)
    if ring is not None and not power_route.tc_active(agent):
        agent._quest_medusa_orb_retry = bl.time + 13
        power_route._put_on(agent, ring, 'control the Orb above the Castle')
        return
    agent._quest_medusa_orb_retry = bl.time + 420
    agent._quest_crossing_medusa = True
    try:
        agent.log(f'QUEST KIT invoking the Orb from Medusa after {dive.turns_on_level()} turns on the island')
        with agent.atom_operation():
            agent.step(A.Command.INVOKE, iter(agent.inventory.items.get_letter(orb)))
    finally:
        agent._quest_crossing_medusa = False


@Strategy.wrap
def leave_blocked_castle(agent):
    """Invoke the quest Orb when a sustained attempt to cross the moat has exhausted its options."""
    from . import power_route

    dive = agent.global_logic.dive
    bl = agent.blstats
    castle = dive.castle
    if (not jf_config.QUEST_KIT or castle.castle_key != agent.current_level().key()
            or not castle.given_up or {'bell', 'orb'} - dive.quest_route.carry
            or dive.turns_on_level() < 300 or bl.time < getattr(agent, '_quest_castle_orb_time', 0)
            or agent.character.prop.confusion or agent.character.prop.stun or agent.character.prop.polymorph):
        yield False
        return
    front = getattr(dive, 'front', None)
    if front is not None and front.active() and bl.hunger_state < Hunger.WEAK:
        yield False
        return
    orb = next((it for it in agent.inventory.items if 'orb of fate' in (it.text or '').lower()), None)
    if orb is None:
        yield False
        return
    yield True
    ring = power_route._tc_ring_to_wear(agent)
    if ring is not None and not power_route.tc_active(agent):
        agent._quest_castle_orb_time = bl.time + 15
        power_route._put_on(agent, ring, 'control the Orb of Fate at the blocked Castle')
        return
    agent._quest_castle_orb_time = bl.time + 700
    agent.log(f'QUEST KIT invoking the Orb on the blocked Castle, teleport control={power_route.tc_active(agent)}')
    letter = agent.inventory.items.get_letter(orb)
    with agent.atom_operation():
        agent.step(A.Command.INVOKE, iter(letter))


@Strategy.wrap
def bless_water(agent):
    """Make holy water on a confirmed coaligned altar, then recover the stack."""
    if not jf_config.QUEST_KIT:
        yield False
        return
    bl = agent.blstats
    level = agent.current_level()
    inv = agent.inventory
    pending = getattr(agent, '_quest_water_pickup', None)
    if pending is not None and pending[:2] == (level.key(), (bl.y, bl.x)) and bl.time <= pending[2]:
        yield True
        agent._quest_water_pickup = None
        water = [it for it in inv.get_items_below_me() if it.is_unambiguous() and it.object == WATER
                 and it.shop_status == Item.NOT_SHOP]
        if water:
            inv.pickup(water)
        return
    if (not level.altars or bl.dungeon_number == 1 or agent.step_count < getattr(agent, '_quest_water_retry', 0)
            or bl.time < 1000 or bl.hunger_state >= Hunger.HUNGRY or bl.hitpoints < .8 * bl.max_hitpoints):
        yield False
        return
    altars = [pos for pos, alignment in level.altars.items() if alignment == agent.character.alignment]
    water = [it for it in inv.items if it.shop_status == Item.NOT_SHOP
             and it.is_unambiguous() and it.object == WATER and not _holy(it)]
    prepare_bell = bl.experience_level >= 12 and not any(_bell(it) and it.status == Item.BLESSED for it in inv.items)
    if (not altars or not water or any(_holy(it) for it in inv.items)
            or not (prepare_bell or any(_lamp(it) and it.status != Item.BLESSED for it in inv.items))):
        yield False
        return
    prop = agent.character.prop
    if (prop.blind or prop.confusion or prop.hallu or prop.stun or prop.polymorph or agent.prayer_failed
            or not agent.is_safe_to_pray(1200) or not _quiet(agent, 9)):
        yield False
        return
    dis = agent.bfs()
    target = min((p for p in altars if 0 <= dis[p] <= 12), key=lambda p: dis[p], default=None)
    if target is None:
        yield False
        return
    yield True
    agent._quest_water_retry = agent.step_count + 20
    if target != (bl.y, bl.x):
        agent.go_to(*target)
        return
    agent._quest_water_pickup = (level.key(), target, bl.time + 80)
    agent._quest_water_retry = agent.step_count + 700
    with agent.atom_operation():
        inv.drop(water)
        if not any(it.is_unambiguous() and it.object == WATER for it in inv.get_items_below_me()):
            return
        agent.log('QUEST KIT praying over water on a coaligned altar')
        agent.pray()
        water = [it for it in inv.get_items_below_me() if it.is_unambiguous() and it.object == WATER
                 and it.shop_status == Item.NOT_SHOP]
        if water:
            inv.pickup(water)
        agent._quest_water_pickup = None


@Strategy.wrap
def acquire_lamp(agent):
    from . import power_route

    if not jf_config.QUEST_KIT or agent.character.prop.polymorph:
        yield False
        return
    bl = agent.blstats
    level = agent.current_level()
    pos = (bl.y, bl.x)
    if not level.shop_interior.any() or bl.gold < 40 or bl.hunger_state >= Hunger.HUNGRY:
        yield False
        return
    if agent._carries_digging_tool() and not level.shop_interior[pos]:
        yield False
        return
    if agent.character.teleportitis and not agent.character.teleport_control:
        yield False
        return
    inv = agent.inventory
    if any(i.shop_status == Item.UNPAID for i in inv.items):
        yield True
        inv.pay_or_drop_unpaid()
        return
    blocked = getattr(agent, '_lamp_shop_retry', {})
    options = []
    for y, x in zip(*(level.shop_interior & (level.item_count > 0)).nonzero()):
        if blocked.get((level.key(), y, x), 0) > bl.time:
            continue
        for it in level.items[y, x]:
            # At ordinary Valkyrie charisma, even a marked-up 10-zorkmid oil lamp costs under 40.
            if (it.shop_status == Item.FOR_SALE and _lamp(it) and 0 < it.price <= bl.gold
                    and (it.is_unambiguous() or it.price >= 40) and not power_route.known_cursed(it)):
                options.append((y, x))
    if not options or not _quiet(agent):
        yield False
        return
    dis = agent.bfs()
    target = min((p for p in options if dis[p] >= 0), key=lambda p: dis[p], default=None)
    if target is None:
        yield False
        return
    yield True
    agent._lamp_shop_retry = blocked
    blocked[(level.key(), *target)] = bl.time + 500
    if pos != target:
        agent.go_to(*target)
    if (agent.blstats.y, agent.blstats.x) != target:
        return
    for it in inv.get_items_below_me():
        if (it.shop_status == Item.FOR_SALE and _lamp(it) and 0 < it.price <= agent.blstats.gold
                and (it.is_unambiguous() or it.price >= 40) and not power_route.known_cursed(it)):
            agent.log(f'QUEST KIT purchasing {it.text!r} for {it.price}')
            inv.pickup(it, 1)
            inv.pay_or_drop_unpaid()
            return


@Strategy.wrap
def use_resources(agent):
    from . import power_route

    if not jf_config.QUEST_KIT:
        yield False
        return
    bl = agent.blstats
    if agent.step_count < getattr(agent, '_quest_kit_retry', 0) or agent.character.prop.polymorph:
        yield False
        return
    items = [it for it in agent.inventory.items if it.shop_status == Item.NOT_SHOP]
    lamps = [it for it in items if _lamp(it)]
    level_potions = [it for it in items if it.category == nh.POTION_CLASS and GAIN_LEVEL in it.objs
                     and set(it.objs) <= HIGH_PRICE_POTIONS and it.status != Item.CURSED]
    bell = next((it for it in items if _bell(it) and it.status != Item.BLESSED), None)
    if not lamps and not level_potions and bell is None:
        yield False
        return
    if not _quiet(agent) or agent.character.prop.hallu or agent.character.prop.confusion:
        yield False
        return
    stored_levels = sum(it.count for it in level_potions
                        if it.is_unambiguous() and it.object == GAIN_LEVEL)
    if 7 <= bl.experience_level < 14:
        for it in level_potions:
            # An early gain-level potion increases the cost of the next natural level. Reserve
            # identified bottles until they can bridge the remaining gap to the Norn.
            if it.is_unambiguous() and bl.experience_level + stored_levels < 14:
                continue
            # A price-identified 300-zorkmid potion may cause paralysis. Test it only on a clear,
            # fully visible dungeon stair while healthy. A cursed gain-level potion can move us up.
            if not it.is_unambiguous():
                if (bl.hitpoints < 70 or bl.hitpoints < bl.max_hitpoints * .9 or bl.dungeon_number != 0
                        or (bl.y, bl.x) not in agent.current_level().get_stairs(up=True)
                        or agent.get_visible_monsters() or agent.character.prop.blind
                        or not power_route.buc_known(it)):
                    continue
            if not power_route.buc_known(it) and (bl.dungeon_number != 0 or bl.depth < 3):
                continue
            yield True
            agent._quest_kit_retry = agent.step_count + 4
            agent.log(f'QUEST KIT drinking {it.text!r} at XL {bl.experience_level}')
            agent.inventory.quaff(it)
            return
    holy = next((it for it in items if _holy(it)), None)
    if holy is not None:
        if bell is not None:
            yield True
            agent._quest_kit_retry = agent.step_count + 20
            power_route._dip(agent, bell, holy, 'bless the Bell to lower the Castle drawbridge')
            return
        # Prefer a known magic lamp when several items have the same unidentified appearance.
        lamp = next((it for it in sorted(lamps, key=lambda i: not i.is_unambiguous())
                     if it.status != Item.BLESSED and (it.status != Item.CURSED or holy.count >= 2)), None)
        if lamp is not None:
            yield True
            agent._quest_kit_retry = agent.step_count + 10
            power_route._dip(agent, lamp, holy, 'bless the lamp before releasing the djinni')
            return
    # An oil lamp has the same appearance as a magic lamp. Eight ordinary rubs miss a charged
    # magic lamp only (2/3)^8 of the time. A cursed lamp would weld itself into our hand.
    attempts = getattr(agent, '_quest_lamp_rubs', {})
    for it in lamps:
        letter = agent.inventory.items.get_letter(it)
        key = (letter, it.glyphs[0])
        if attempts.get(key, 0) >= 8:
            continue
        if it.status != Item.BLESSED:
            # Save an ordinary lamp for holy water while the hero can still reach the early shops.
            if (bl.depth < 17 or bl.hitpoints < 65 or not power_route.buc_known(it)
                    or power_route.known_cursed(it) or not _quiet(agent, 10)):
                continue
        yield True
        agent._quest_lamp_rubs = attempts
        attempts[key] = attempts.get(key, 0) + 1
        agent._quest_kit_retry = agent.step_count + 3
        with agent.atom_operation():
            agent.step(A.Command.RUB, iter(letter))
        agent.inventory.items.update(force=True)
        return
    yield False
