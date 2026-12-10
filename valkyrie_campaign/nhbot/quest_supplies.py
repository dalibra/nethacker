"""Search ordinary floors for a durable Castle crossing once the hero has the Quest treasures."""

from nle import nethack as nh

from .castle_music import MUSICAL
from .glyph import Hunger
from .item import Item
from .level import Level


def instrument(item):
    if item.category != nh.TOOL_CLASS or not item.objs:
        return False
    names = {o.name for o in item.objs}
    return bool(names & MUSICAL) and names <= MUSICAL | {'horn of plenty'}


def _passage_item(item):
    if item.shop_status != Item.NOT_SHOP:
        return False
    if instrument(item):
        return True
    if not item.is_unambiguous():
        return False
    name = item.object.name
    if item.category == nh.WAND_CLASS:
        return name in ('cold', 'opening', 'striking', 'wishing') and item.comment != 'EMPT' and not (item.uses or '').endswith(':0')
    if name == 'Bell of Opening':
        return item.status == Item.BLESSED and not (item.uses or '').endswith(':0')
    return (name in ('levitation', 'teleport control') and item.category == nh.RING_CLASS
            or name in ('water walking boots', 'levitation boots', 'amulet of magical breathing'))


def needed(dive):
    a = dive.agent
    bl = a.blstats
    level = a.current_level()
    if ('bell' not in dive.quest_route.carry or level.dungeon_number != Level.DUNGEONS_OF_DOOM
            or not 3 <= bl.depth <= 23 or bl.experience_level < 12 or a.character.prop.polymorph
            or bl.hunger_state >= Hunger.FAINTING or bl.hitpoints * 3 < bl.max_hitpoints):
        return False
    if any(_passage_item(i) for i in a.inventory.items):
        return False
    visits = a.__dict__.setdefault('_quest_floor_shopping', {})
    start = visits.get(level.key())
    return start is None or bl.time - start < 360


def survey(dive):
    if not needed(dive):
        return False
    a = dive.agent
    bl = a.blstats
    level = a.current_level()
    visits = a._quest_floor_shopping
    if level.key() not in visits:
        visits[level.key()] = bl.time
        a.log(f'QUEST SUPPLIES exploring {level.key()} for an instrument or a way across the moat')
    # Walk to a seen instrument or wand, including a shop item for which a price is known.
    dis = a.bfs()
    tried = a.__dict__.setdefault('_quest_checked_stock', {})
    options = []
    for y, x in zip(*((level.item_count > 0) & (dis >= 0) & (dis <= 20)).nonzero()):
        pos = int(y), int(x)
        if tried.get((level.key(), pos), 0) > bl.time:
            continue
        for item in level.items[pos]:
            sale = item.shop_status == Item.FOR_SALE
            if sale and (item.price <= 0 or item.price > bl.gold or a._carries_digging_tool()):
                continue
            if item.shop_status not in (Item.NOT_SHOP, Item.FOR_SALE):
                continue
            if instrument(item) or (item.category == nh.WAND_CLASS and not sale):
                options.append((not instrument(item), dis[pos], pos))
    if options and not a.get_visible_monsters():
        _, _, pos = min(options)
        if (bl.y, bl.x) != pos:
            a.go_to(*pos, max_steps=5)
            return True
        tried[(level.key(), pos)] = bl.time + 1000
        for item in a.inventory.get_items_below_me():
            if not (instrument(item) or item.category == nh.WAND_CLASS):
                continue
            sale = item.shop_status == Item.FOR_SALE
            if sale and not (instrument(item) and 0 < item.price <= bl.gold):
                continue
            if sale or item.shop_status == Item.NOT_SHOP:
                a.log(f'QUEST SUPPLIES picking up {item.text!r}')
                a.inventory.pickup(item, 1)
                if sale:
                    a.inventory.pay_or_drop_unpaid()
                return True
    first = a.step_count
    key = level.key()
    dive.exploration(0).until(a, lambda: a.current_level().key() != key or a.step_count - first >= 24).run()
    if a.step_count == first:
        visits[key] = bl.time - 360
        return False
    return True
