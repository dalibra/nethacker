"""Choose major defensive upgrades while there is time to change armor."""

import nle.nethack as nh
from nle.nethack import actions as A

from . import jf_config, objects as O
from .glyph import Hunger
from .item import Item
from .strategy import Strategy


PROTECTION = {
    'gray dragon scale mail': 6, 'gray dragon scales': 6, 'cloak of magic resistance': 6,
    'silver dragon scale mail': 5, 'silver dragon scales': 5, 'shield of reflection': 5,
    'speed boots': 5, 'cloak of displacement': 3,
}


def effective_ac(item):
    if item is None:
        return 0
    return item.get_ac() - PROTECTION.get(item.object.name, 0)


SLOTS = ((O.ARM_SUIT, 'suit'), (O.ARM_SHIELD, 'off_hand'), (O.ARM_HELM, 'helm'),
         (O.ARM_CLOAK, 'cloak'), (O.ARM_GLOVES, 'gloves'), (O.ARM_BOOTS, 'boots'))
REMOVE_CURSE = O.from_name('remove curse', nh.SCROLL_CLASS)
ENCHANT_WEAPON = O.from_name('enchant weapon', nh.SCROLL_CLASS)
ARMOR_SCROLLS = {REMOVE_CURSE, O.from_name('enchant armor', nh.SCROLL_CLASS),
                 ENCHANT_WEAPON}


def uncurse_method(agent, suit):
    from .quest_kit import _holy, _quiet

    bl = agent.blstats
    if (suit is None or suit.status != Item.CURSED or not suit.is_unambiguous() or bl.experience_level < 12
            or getattr(agent, '_quest_uncurse_retry', 0) > bl.time or agent.character.prop.confusion
            or not _quiet(agent, 8)):
        return None
    inv = agent.inventory
    for scroll in inv.items:
        if (scroll.category != nh.SCROLL_CLASS or scroll.shop_status != Item.NOT_SHOP
                or scroll.status not in (Item.BLESSED, Item.UNCURSED) or agent.character.prop.blind):
            continue
        if scroll.is_unambiguous() and scroll.object == REMOVE_CURSE:
            return 'read', scroll
        if (REMOVE_CURSE in scroll.objs and set(scroll.objs) <= ARMOR_SCROLLS
                and all((i.modifier or 0) <= 3 for i in inv.items if i.equipped)):
            return 'read', scroll
    better = inv.get_best_armorset(armor_up=True, allow_unknown_status=True)[O.ARM_SUIT]
    if better is None or effective_ac(suit) - effective_ac(better) < 2:
        return None
    holy = next((i for i in inv.items if i.shop_status == Item.NOT_SHOP and _holy(i)), None)
    if holy is not None:
        return 'dip', holy
    altar = agent.current_level().altars.get((bl.y, bl.x))
    if (bl.dungeon_number != 1 and altar == agent.character.alignment and not agent.prayer_failed
            and bl.hunger_state < Hunger.HUNGRY and agent.is_safe_to_pray(1400)):
        return 'pray', None
    return None


@Strategy.wrap
def avoid_lava(agent):
    from .glyph import SS
    bl = agent.blstats
    prop = agent.character.prop
    if (not jf_config.QUEST_KIT or bl.dungeon_number != 3 or not (prop.confusion or prop.stun or prop.hallu)
            or agent.global_logic.dive.levitating()):
        yield False
        return
    here = bl.y, bl.x
    level = agent.current_level()
    if not any(level.objects[tile] == SS.S_lava for tile in [here, *agent.neighbors(*here, shuffle=False)]):
        yield False
        return
    dive = agent.global_logic.dive
    horn = dive._deep_unihorn_item()
    if horn is None and not (prop.confusion or prop.stun):
        yield False
        return
    yield True
    if horn is None:
        agent.search()
        return
    agent.log(f'QUEST ARMOR applying {horn.text!r} beside lava')
    with agent.atom_operation():
        agent.step(A.Command.APPLY, iter(agent.inventory.items.get_letter(horn)))
    if any(x.lower() in agent.message.lower() for x in dive._CURSED_UNIHORN):
        dive._deep_bad_horns.add(horn.text)


@Strategy.wrap
def giant_hall(agent):
    from .glyph import G
    from .level import Level
    from .quest_kit import _quiet

    bl = agent.blstats
    prop = agent.character.prop
    if (not jf_config.QUEST_KIT or bl.dungeon_number != Level.QUEST or bl.level_number < 4
            or prop.hallu or prop.blind or prop.stun or prop.confusion or prop.polymorph
            or bl.time < getattr(agent, '_quest_hall_ray_retry', 0)):
        yield False
        return
    guard = agent.global_logic.mino
    cloak = agent.inventory.items.cloak
    if not getattr(agent, '_quest_invis_tried', False) and not getattr(agent, '_cfp_invis', False):
        wand = guard._wand(('make invisible',))[0]
        if (wand is not None and not (cloak and 'mummy wrapping' in (cloak.text or '').lower())
                and _quiet(agent, 3)):
            yield True
            agent._quest_invis_tried = True
            agent.log(f'QUEST HALL turning invisible with {wand.text!r}')
            agent.zap(wand, '.')
            return
    giants = [(int(y), int(x)) for _, y, x, mon, *_ in agent.get_visible_monsters()
              if mon.mname in ('fire giant', 'Lord Surtur')]
    if len(giants) < 2 and bl.hitpoints >= .75 * bl.max_hitpoints:
        yield False
        return
    wand = guard._wand(('cold',))[0]
    if wand is None:
        yield False
        return
    rays = {}
    level = agent.current_level()
    for y, x in giants:
        line = guard._line((0, y, x))
        if line is None:
            continue
        direction, distance, (dy, dx) = line
        if distance > 6 or agent.global_logic.known._line_hits_peaceful(dy, dx):
            continue
        tiles = (level.objects[bl.y+i*dy, bl.x+i*dx] for i in range(1, distance))
        if any(t in G.WALL or t in G.DOOR_CLOSED for t in tiles):
            continue
        count, nearest = rays.get(direction, (0, distance))
        rays[direction] = count + 1, min(nearest, distance)
    if not rays:
        yield False
        return
    direction = max(rays, key=lambda d: (rays[d][0], -rays[d][1]))
    number, nearest = rays[direction]
    if number == 1 and nearest > 3:
        yield False
        return
    yield True
    agent._quest_hall_ray_retry = bl.time + 2
    agent.log(f'QUEST HALL cold ray against {number} giant(s), nearest at {nearest}')
    agent.zap(wand, direction)


@Strategy.wrap
def equip(agent):
    from .quest_kit import _quiet

    bl = agent.blstats
    if (not jf_config.QUEST_ARMOR or bl.hunger_state >= Hunger.WEAK or bl.hitpoints < .7 * bl.max_hitpoints
            or bl.time < getattr(agent, '_quest_armor_retry', 0) or agent.character.prop.polymorph
            or agent.character.prop.hallu or agent.character.prop.stun or agent.hands_welded()):
        yield False
        return
    inv = agent.inventory
    if (bl.experience_level >= 12 and not agent.character.prop.blind
            and not agent.character.prop.confusion):
        blade = next((i for i in inv.items if 'excalibur' in (i.text or '').lower()
                      and i.modifier is not None and -3 <= i.modifier <= 5), None)
        scroll = next((i for i in inv.items if i.category == nh.SCROLL_CLASS and i.is_unambiguous()
                       and i.object == ENCHANT_WEAPON and i.shop_status == Item.NOT_SHOP
                       and i.status != Item.CURSED), None)
        if blade is not None and scroll is not None and _quiet(agent, 8):
            yield True
            if inv.items.main_hand != blade:
                inv.wield(blade)
                return
            agent._quest_armor_retry = bl.time + 4
            agent.log(f'QUEST ARMOR enchanting {blade.text!r} with {scroll.text!r}')
            with agent.atom_operation():
                agent.step(A.Command.READ, iter(inv.items.get_letter(scroll)))
            inv.items.update(force=True)
            return
    suit = inv.items.suit
    remedy = uncurse_method(agent, suit) if bl.experience_level >= 12 else None
    if remedy:
        yield True
        how, item = remedy
        agent._quest_uncurse_retry = bl.time + (1000 if how == 'pray' else 50)
        agent.log(f'QUEST ARMOR freeing {suit.text!r} with {how}')
        if how == 'read':
            with agent.atom_operation():
                agent.step(A.Command.READ, iter(inv.items.get_letter(item)))
            inv.items.update(force=True)
        elif how == 'dip':
            from .power_route import _dip
            _dip(agent, suit, item, 'free the cursed body armor for an upgrade')
        else:
            agent.pray()
        return
    best = inv.get_best_armorset(armor_up=True)
    upgrades = []
    for slot, attr in SLOTS:
        wanted, worn = best[slot], getattr(inv.items, attr)
        if (wanted is None or wanted.equipped or wanted.shop_status != Item.NOT_SHOP
                or (worn is not None and (worn.status == Item.CURSED or not worn.is_unambiguous()))):
            continue
        if slot == O.ARM_SHIELD and inv.items.main_hand is not None and inv.items.main_hand.objs[0].bi:
            continue
        if slot == O.ARM_SUIT and inv.items.cloak is not None and inv.items.cloak.status == Item.CURSED:
            continue
        gain = effective_ac(worn) - effective_ac(wanted)
        if gain >= 2:
            upgrades.append((gain, slot, attr, wanted))
    if not upgrades or not _quiet(agent, 8):
        yield False
        return
    gain, slot, attr, wanted = max(upgrades, key=lambda u: u[0])
    yield True
    agent._quest_armor_retry = bl.time + 40
    agent.log(f'QUEST ARMOR {wanted.text!r} over {getattr(inv.items, attr)}, priority {gain}')
    restore_cloak = slot == O.ARM_SUIT and inv.items.cloak is not None
    if restore_cloak and not inv.takeoff(inv.items.cloak):
        return
    if getattr(inv.items, attr) is not None:
        if not _quiet(agent, 6) or not inv.takeoff(getattr(inv.items, attr)):
            return
    if _quiet(agent, 6):
        current_best = inv.get_best_armorset(armor_up=True)[slot]
        if current_best is not None:
            inv.wear(current_best)
    if restore_cloak and inv.items.cloak is None and _quiet(agent, 6):
        cloak = inv.get_best_armorset(armor_up=True)[O.ARM_CLOAK]
        if cloak is not None:
            inv.wear(cloak)
