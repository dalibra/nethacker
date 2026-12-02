"""Use an attuned Orb to traverse the main dungeon after the Norn receives the quest artifact."""
from nle.nethack import actions as A
from . import power_route
from .strategy import Strategy

# The five possible Castle depths are D25 to D29; their midpoint minimizes the distance to a new Castle.
PROSPECT = 50


@Strategy.wrap
def travel(a):
    dive = a.global_logic.dive
    route = dive.quest_route
    b = a.blstats
    if (not route.thanked or {'bell', 'orb'} - route.carry or b.dungeon_number not in (0, 1)
            or a.character.prop.stun or a.character.prop.confusion or a.character.prop.polymorph):
        yield False
        return
    level = a.current_level()
    if b.dungeon_number == 1 and b.level_number >= 9:
        yield False
        return
    castle = dive.castle.castle_key
    if castle == level.key():
        yield False
        return
    if b.dungeon_number == 0:
        if castle is not None:
            target = int(castle[1])
        elif b.depth < 25:
            target = PROSPECT
        elif int(b.depth) < 30 and dive.turns_on_level() >= 130:
            target = int(b.depth) + 1
        else:
            yield False
            return
    elif b.level_number == 1:
        target = int(b.depth) + 1
    else:
        target = int(b.depth) + 9 - int(b.level_number)
    if (b.time < max(route.next_orb - 220, getattr(a, '_expedition_orb_retry', 0))
            or not power_route.tc_active(a)):
        yield False
        return
    orb = next((i for i in a.inventory.items if 'orb of fate' in (i.text or '').lower()), None)
    if orb is None:
        yield False
        return
    yield True
    a._expedition_orb_retry = b.time + 210
    a._expedition_orb_target = target
    try:
        a.log(f'QUEST invoking the Orb from {level.key()} for expedition depth {target}')
        with a.atom_operation():
            a.step(A.Command.INVOKE, iter(a.inventory.items.get_letter(orb)))
    finally:
        a._expedition_orb_target = None
