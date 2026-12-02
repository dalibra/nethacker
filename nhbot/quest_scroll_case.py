"""Keep the spare quest return scroll inside a bag until the hero needs it for the fire-giant quest."""
from .character import Character
from .item import Item
from .level import Level
from .strategy import Strategy


def _safe_to_stow(a):
    b = a.blstats
    return (a.character.role == Character.VALKYRIE and b.experience_level >= 14
            and (b.dungeon_number == Level.DUNGEONS_OF_DOOM or
                 (b.dungeon_number == Level.QUEST and b.level_number == 1))
            and 'bell' not in a.global_logic.dive.quest_route.carry)


def _case(a):
    cases = [it for it in a.inventory.items if it.is_container() and not it.content.locked
             and it.status != Item.CURSED and any(o.name in ('sack', 'oilskin sack', 'bag of holding') for o in it.objs)]
    return min(cases, key=lambda it: ('bag of holding' in {o.name for o in it.objs} and it.status not in (Item.UNCURSED, Item.BLESSED),
                                      it.container_id), default=None)


def marked(it):
    return '#questreturn' in (it.text or '').lower()


def protect_inventory_plan(a, plan, items):
    if not _safe_to_stow(a):
        return
    positions = [n for n,it in enumerate(items) if marked(it)]
    if not positions:
        return
    bag = _case(a)
    if bag is None:
        return
    in_bag = plan.setdefault(bag, [0] * len(items))
    # The normal capacity policy may otherwise discard the entire bag while keeping its contents in the plan.
    for n, it in enumerate(items):
        if it is bag:
            plan[None][n] = bag.count
    for i in positions:
        for container in plan:
            if container is not bag:
                plan[container][i] = 0
        in_bag[i] = items[i].count


@Strategy.wrap
def pack(a):
    if not _safe_to_stow(a) or a.blstats.time < getattr(a, '_next_pack_return', 0):
        yield False
        return
    scrolls = [it for it in a.inventory.items if marked(it)]
    if not scrolls or any(max(abs(y-a.blstats.y), abs(x-a.blstats.x)) < 4 for _,y,x,*_ in a.get_visible_monsters()):
        yield False
        return
    bag = _case(a)
    if bag is None:
        yield False
        return
    yield True
    a._next_pack_return = a.blstats.time + 80
    a.inventory.use_container(bag, scrolls, [])
    a.log('QUEST put the spare teleport scroll into a bag before the fire giants')
