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


def levelport_target(agent):
    """Choose a destination for an actual level-teleport prompt from known quest progress."""
    if not jf_config.QUEST_KIT:
        return 50
    expedition = getattr(agent, '_expedition_orb_target', None)
    if expedition is not None:
        return int(expedition)
    dive = agent.global_logic.dive
    if 'bell' not in dive.quest_route.carry:
        portal = dive.portal_level
        if getattr(agent, '_quest_withdrawing', False):
            return int(portal[1]) if portal else max(1, int(agent.blstats.depth) // 2)
        if (agent.blstats.experience_level >= 14 and portal is not None and portal[0] == 0
                and agent.blstats.depth != portal[1]):
            return int(portal[1])
        return None
    from .endgame import kind
    carried = {kind(item.text or '') for item in flatten_items(agent.inventory.items)}
    if (dive.castle.castle_key == agent.current_level().key() and dive.castle.given_up
            and {'bell', 'orb'} <= dive.quest_route.carry):
        return int(agent.blstats.depth) + 1
    if dive.in_valley() and {'bell', 'orb'} <= dive.quest_route.carry:
        return int(agent.blstats.depth) + 1
    if {'book', 'holder'} <= carried and agent.blstats.dungeon_number == 1:
        return 50
    return None


def _lamp_wish(agent):
    from . import power

    identified = {it.object for it in flatten_items(agent.inventory.items)
                  if it.is_unambiguous() and it.shop_status == Item.NOT_SHOP}
    known = {item.name for item in identified}
    if not known.intersection({'gray dragon scale mail', 'gray dragon scales', 'cloak of magic resistance'}):
        suit = agent.inventory.items.suit
        if suit is not None and suit.status == Item.CURSED:
            if getattr(agent, 'wish_source', None) == 'lamp':
                agent._lamp_cloak_until = agent.blstats.time + 80
            return WISH_CLOAK
        return power.WISH_GDSM
    if not known.intersection({'silver dragon scale mail', 'silver dragon scales',
                               'amulet of reflection', 'shield of reflection'}):
        return WISH_SHIELD
    from . import tele_route
    travel_wish = {'levitation': power.WISH_LEV_RING,
                   'teleport control': tele_route.WISH_TC_RING}.get(jf_config.QUEST_TRAVEL_WISH)
    if travel_wish and O.from_name(jf_config.QUEST_TRAVEL_WISH, nh.RING_CLASS) not in identified:
        return travel_wish
    if travel_wish is None and 'speed boots' not in known:
        return power.WISH_SPEED
    if agent.blstats.experience_level < 14:
        levels = sum(it.count for it in flatten_items(agent.inventory.items)
                     if it.is_unambiguous() and it.object == GAIN_LEVEL and it.status != Item.CURSED)
        if levels + agent.blstats.experience_level < 14:
            if agent.blstats.experience_level <= 11 and any(
                    'excalibur' in (item.text or '').lower() for item in flatten_items(agent.inventory.items)):
                from .quest_wraith import WISH
                return WISH
            return WISH_LEVEL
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


def _altar_quiet(agent, radius):
    passive = {'floating eye', 'blue jelly', 'brown mold', 'yellow mold', 'red mold', 'green mold'}
    b = agent.blstats
    return all(mon.mname in passive or max(abs(y-b.y), abs(x-b.x)) > radius
               for _, y, x, mon, _ in agent.get_visible_monsters())


def _quiet(agent, radius=6):
    bl = agent.blstats
    return not any(max(abs(y - bl.y), abs(x - bl.x)) <= radius for _, y, x, *_ in agent.get_visible_monsters())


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
    if not jf_config.QUEST_KIT and not any(_lamp(i) for i in agent.inventory.items):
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
    camp = getattr(agent, '_lamp_prayer_camp', None)
    on_camped_altar = (camp is not None and camp[:2] == (level.key(), (bl.y, bl.x))
                       and bl.time <= camp[2])
    if (not level.altars or bl.dungeon_number == 1 or agent.step_count < getattr(agent, '_quest_water_retry', 0)
            or bl.time < 1000 or (bl.hunger_state >= Hunger.HUNGRY and not on_camped_altar)
            or bl.hitpoints < .8 * bl.max_hitpoints):
        yield False
        return
    altars = [pos for pos, alignment in level.altars.items() if alignment == agent.character.alignment]
    water = [it for it in inv.items if it.shop_status == Item.NOT_SHOP
             and it.is_unambiguous() and it.object == WATER and not _holy(it)]
    prepare_bell = jf_config.QUEST_KIT and bl.experience_level >= 12 and not any(_bell(it) and it.status == Item.BLESSED for it in inv.items)
    if (not altars or not water or any(_holy(it) for it in inv.items)
            or not (prepare_bell or any(_lamp(it) and it.status != Item.BLESSED for it in inv.items))):
        yield False
        return
    prop = agent.character.prop
    timer = getattr(agent, '_lamp_altar_ready', None)
    confirmed = timer and timer[:2] == (level.key(), (bl.y, bl.x)) and timer[2] >= (agent.last_prayer_turn or 0)
    delay = 0 if confirmed else 1200
    if on_camped_altar and bl.hunger_state >= Hunger.WEAK and getattr(agent, 'prayer_model', None):
        if agent.prayer_model.p_answered() >= .9:
            delay = 0
    if (prop.blind or prop.confusion or prop.hallu or prop.stun or prop.polymorph or agent.prayer_failed
            or not agent.is_safe_to_pray(delay)
            or not (_altar_quiet(agent, 6) if on_camped_altar else _quiet(agent, 9))):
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


def _prepare_lone_lamp(agent):
    b = agent.blstats
    if b.depth >= 14:
        return False
    if getattr(agent, '_lamp_preparation_committed', False):
        return True
    inv = agent.inventory
    lamps = [i for i in inv.items if _lamp(i) and i.shop_status == Item.NOT_SHOP and i.status != Item.CURSED]
    if len(lamps) != 1:
        return False
    suit = inv.items.suit
    stuck = (suit is not None and (suit.status == Item.CURSED or
             (suit.modifier or 0) < 0 and not any(w in (suit.text or '') for w in ('uncursed', 'blessed'))))
    weapon = inv.items.main_hand
    eroded = weapon is not None and any(w in (weapon.text or '') for w in
                ('thoroughly rusty', 'thoroughly corroded', 'thoroughly burnt', 'thoroughly rotted'))
    # A known cursed or negatively enchanted suit makes unprepared scale mail unusable.
    # When we already own water and a reachable coaligned altar, prepare the lamp first as well.
    level = agent.current_level()
    water = any(i.is_unambiguous() and i.object == WATER and i.shop_status == Item.NOT_SHOP for i in inv.items)
    shrine = water and any(a == agent.character.alignment and 0 <= agent.bfs()[p] <= 12 for p, a in level.altars.items())
    if stuck or shrine or eroded:
        agent._lamp_preparation_committed = True
    reserve = getattr(agent, '_lamp_preparation_committed', False)
    if reserve and not getattr(agent, '_lamp_save_reported', False):
        agent._lamp_save_reported = True
        agent.log(f'LAMP SANCTUARY reserving a single lamp, suit={suit.text if suit else None!r}, weapon={weapon.text if weapon else None!r}, water={water}, nearby shrine={shrine}')
    return reserve


def _early_lamp_ground(agent):
    b = agent.blstats
    level = agent.current_level()
    pos = b.y, b.x
    prop = agent.character.prop
    return (agent.character.role == agent.character.VALKYRIE and level.dungeon_number in (0, 2)
            and 1 <= b.depth < 18 and b.experience_level >= 6 and b.hitpoints >= 60
            and b.hitpoints * 10 >= b.max_hitpoints * 9 and b.armor_class <= 4
            and b.hunger_state < Hunger.HUNGRY and not level.shop[pos] and not agent._on_altar()
            and not (prop.blind or prop.confusion or prop.stun or prop.hallu or prop.polymorph)
            and not agent.hands_welded() and agent.can_engrave() and _quiet(agent, 8) and not _prepare_lone_lamp(agent))


@Strategy.wrap
def use_resources(agent):
    from . import power_route

    if not jf_config.QUEST_KIT and agent.character.role != agent.character.VALKYRIE:
        yield False
        return
    bl = agent.blstats
    inv = agent.inventory
    pending = getattr(agent, '_lamp_restore', None)
    if pending:
        held = inv.items.main_hand
        prior_letter, prior_glyph, lamp_letter = pending
        agent._lamp_restore = None
        if held is not None and inv.items.get_letter(held) == lamp_letter:
            prior = next((i for i in inv.items if inv.items.get_letter(i) == prior_letter and prior_glyph in i.glyphs), None)
            if prior is not None:
                yield True
                inv.wield(prior)
                return
    if agent.step_count < getattr(agent, '_quest_kit_retry', 0) or agent.character.prop.polymorph:
        yield False
        return
    items = [it for it in agent.inventory.items if it.shop_status == Item.NOT_SHOP]
    lamps = [it for it in items if _lamp(it)]
    lamp_letters = {inv.items.get_letter(i) for i in lamps}
    paid = agent.__dict__.setdefault('_paid_lamps', set())
    spent = agent.__dict__.setdefault('_spent_lamps', set())
    paid.intersection_update(lamp_letters)
    spent.intersection_update(lamp_letters)
    level_potions = [it for it in items if it.category == nh.POTION_CLASS and GAIN_LEVEL in it.objs
                     and set(it.objs) <= HIGH_PRICE_POTIONS and it.status != Item.CURSED]
    bell = next((it for it in items if _bell(it) and it.status != Item.BLESSED), None)
    if not jf_config.QUEST_KIT:
        level_potions, bell = [], None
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
    suit = inv.items.suit
    if lamps and suit is not None and suit.status == Item.CURSED and not agent.character.prop.blind:
        scroll = next((it for it in items if it.category == nh.SCROLL_CLASS and it.is_unambiguous()
                       and it.object.name == 'remove curse' and it.status in (Item.BLESSED, Item.UNCURSED)), None)
        if scroll is not None:
            yield True
            agent._quest_kit_retry = agent.step_count + 10
            agent.log(f'LAMP SANCTUARY reading identified {scroll.text!r} for the cursed suit')
            with agent.atom_operation():
                agent.step(A.Command.READ, iter(inv.items.get_letter(scroll)))
            inv.items.update(force=True)
            return
    holy = next((it for it in items if _holy(it)), None)
    if holy is not None:
        needed = min((2 if i.status == Item.CURSED else int(i.status != Item.BLESSED) for i in lamps), default=0)
        if (suit is not None and suit.status == Item.CURSED and lamps and sum(i.count for i in items if _holy(i)) > needed):
            yield True
            agent._quest_kit_retry = agent.step_count + 10
            power_route._dip(agent, suit, holy, 'free cursed armor while retaining water for the lamp')
            return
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
    # A lamp can be put down even when cursed (wield.c will_weld). Its djinni could be hostile.
    attempts = getattr(agent, '_quest_lamp_rubs', {})
    for it in lamps:
        letter = agent.inventory.items.get_letter(it)
        key = (letter, it.glyphs[0])
        if letter in spent or attempts.get(key, 0) >= 8 or power_route.known_cursed(it):
            continue
        early = it.status != Item.BLESSED and _early_lamp_ground(agent)
        if it.status != Item.BLESSED and not early and (
                bl.depth < 17 or bl.hitpoints < 65 or not power_route.buc_known(it) or not _quiet(agent, 10)):
            continue
        if not jf_config.QUEST_KIT and not (early or it.status == Item.BLESSED):
            continue
        yield True
        agent._quest_lamp_rubs = attempts
        agent._quest_kit_retry = agent.step_count + 4
        if early and (agent.inventory.engraving_below_me or '').lower() != 'elbereth':
            if not agent.engrave('Elbereth') or (agent.inventory.engraving_below_me or '').lower() != 'elbereth':
                agent._quest_kit_retry = agent.step_count + 30
                return
        previous = agent.inventory.items.main_hand
        previous_letter = agent.inventory.items.get_letter(previous) if previous is not None else None
        if previous is not None and previous_letter != letter:
            agent._lamp_restore = previous_letter, previous.glyphs[0], letter
        origin = 'paid shop lamp' if letter in paid else 'carried lamp'
        for _ in range(8 - attempts.get(key, 0)):
            it = next((i for i in agent.inventory.items if _lamp(i) and i.shop_status == Item.NOT_SHOP
                       and agent.inventory.items.get_letter(i) == letter), None)
            if it is None or not _quiet(agent, 6) or agent.character.prop.hallu or agent.character.prop.confusion:
                break
            if early and (agent.inventory.engraving_below_me or '').lower() != 'elbereth':
                break
            attempts[key] = attempts.get(key, 0) + 1
            mark = len(agent._message_history)
            agent.log(f'FIELD LAMP rub {attempts[key]}/8 on {it.text!r}, {origin}, Elbereth={early}')
            old_source = getattr(agent, 'wish_source', None)
            agent.wish_source = 'lamp'
            try:
                with agent.atom_operation():
                    agent.step(A.Command.RUB, iter(letter))
            finally:
                agent.wish_source = old_source
            reply = ' '.join(dict.fromkeys(agent._message_history[mark:] + [agent.message]))
            # The wish prompt echoes every typed prefix; keep the actual game result readable.
            result = reply.split('For what do you wish?', 1)[0]
            agent.log(f'FIELD LAMP result {result[:340]!r}')
            agent.inventory.items.update(force=True)
            if any(word in reply.lower() for word in ('puff of smoke', 'smell smoke')):
                agent.log('FIELD LAMP charged magic lamp confirmed by its puff of smoke')
            if any(word in reply.lower() for word in ('djinni', 'for an object', 'in your debt')):
                spent.add(letter)
                break
            if 'welded' in reply.lower():
                break
        if previous_letter is not None and previous_letter != letter:
            weapon = next((i for i in agent.inventory.items
                           if agent.inventory.items.get_letter(i) == previous_letter
                           and i.glyphs[0] == previous.glyphs[0]), None)
            if weapon is not None and agent.inventory.items.main_hand is not weapon:
                if agent.inventory.wield(weapon):
                    agent.log(f'FIELD LAMP restored {weapon.text!r}')
        agent._lamp_restore = None
        if getattr(agent, '_lamp_cloak_until', -1) >= agent.blstats.time:
            from . import lamp_sanctuary
            lamp_sanctuary.equip_lamp_gift(agent).run()
        return
    yield False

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
    from . import power_route
    ring = power_route._tc_ring_to_wear(agent)
    if ring is not None and not power_route.tc_active(agent):
        yield True
        agent._quest_next_withdrawal = bl.time + 5
        power_route._put_on(agent,ring,'choose the quest portal floor before reading the return scroll')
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


def wish(agent):
    from . import power, power_route, tele_route
    if getattr(agent, 'wish_source', None) == 'lamp':
        return _lamp_wish(agent)

    identified = {it.object for it in flatten_items(agent.inventory.items)
                  if it.is_unambiguous() and it.shop_status == Item.NOT_SHOP}
    known = {item.name for item in identified}
    dive = agent.global_logic.dive
    # A proven wand before the Castle supplies training on ordinary levels and leaves the Castle treasury untouched.
    if agent.blstats.dungeon_number == 0 and agent.blstats.depth < 18 and agent.blstats.experience_level < 14:
        if 'teleport control' not in known and not power_route.tc_active(agent):
            return tele_route.WISH_TC_RING
        if 'horn of plenty' not in known and agent.carried_food_nutrition() < 900:
            return WISH_PROVISIONS
        agent._quest_castle_wanderer = True
    if (dive.castle.castle_key == agent.current_level().key() and 'bell' not in dive.quest_route.carry
            and agent.blstats.experience_level < 14):
        agent._quest_castle_wanderer = True
        from . import power_route, tele_route
        if 'teleport control' not in known and not power_route.tc_active(agent):
            return tele_route.WISH_TC_RING
        if not getattr(agent, '_quest_return_wished', False):
            return WISH_RETURN
    if getattr(agent, '_quest_castle_wanderer', False):
        if (agent.blstats.hunger_state >= Hunger.HUNGRY and 'horn of plenty' not in known
                and agent.carried_food_nutrition() < 150):
            return WISH_PROVISIONS
        if agent.blstats.experience_level < 14 and any('excalibur' in (it.text or '').lower() for it in agent.inventory.items):
            from . import quest_wraith
            if not getattr(agent, '_quest_xp_scroll_wished', False):
                return quest_wraith.WISH
    if (agent.blstats.experience_level < 14 and getattr(agent, '_quest_xp_scroll_wished', False)
            and not any(it.is_unambiguous() and it.object == GAIN_LEVEL for it in agent.inventory.items)
            and not any('#questxp' in (it.text or '').lower() for it in agent.inventory.items)):
        from . import quest_wraith
        return WISH_LEVEL if agent.blstats.experience_level >= 12 else quest_wraith.WISH
    if not known.intersection({'gray dragon scale mail', 'gray dragon scales', 'cloak of magic resistance'}):
        suit = agent.inventory.items.suit
        if suit is not None and suit.status == Item.CURSED:
            return WISH_CLOAK
        return power.WISH_GDSM
    if not known.intersection({'silver dragon scale mail', 'silver dragon scales',
                               'amulet of reflection', 'shield of reflection'}):
        return WISH_SHIELD
    from . import tele_route
    travel_wish = {'levitation': power.WISH_LEV_RING,
                   'teleport control': tele_route.WISH_TC_RING}.get(jf_config.QUEST_TRAVEL_WISH)
    if travel_wish and O.from_name(jf_config.QUEST_TRAVEL_WISH, nh.RING_CLASS) not in identified:
        return travel_wish
    if travel_wish is None and 'speed boots' not in known:
        return power.WISH_SPEED
    if agent.blstats.experience_level < 14:
        levels = sum(it.count for it in flatten_items(agent.inventory.items)
                     if it.is_unambiguous() and it.object == GAIN_LEVEL and it.status != Item.CURSED)
        if levels + agent.blstats.experience_level < 14:
            if agent.blstats.experience_level <= 11 and any(
                    'excalibur' in (item.text or '').lower() for item in flatten_items(agent.inventory.items)):
                from .quest_wraith import WISH
                return WISH
            return WISH_LEVEL
    if 'speed boots' not in known:
        return power.WISH_SPEED
    if power.LEV_RING not in identified:
        return power.WISH_LEV_RING
    if 'amulet of life saving' not in known:
        return power.WISH_LS
    return WISH_HEALING
