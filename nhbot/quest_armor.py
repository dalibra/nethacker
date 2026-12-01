"""Choose major defensive upgrades while there is time to change armor."""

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
