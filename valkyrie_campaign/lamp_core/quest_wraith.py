"""Seek fresh wraith corpses for their experience level and keep known drain resistance in hand."""
from nle import nethack as nh
from nle.nethack import actions as A
import numpy as np
from . import objects as O, utils
from .character import Character
from .glyph import G, Hunger, MON
from .item import Item, flatten_items
from .level import Level
from .strategy import Strategy

WRAITH = MON.id_from_name('wraith')
GENOCIDE = O.from_name('genocide', nh.SCROLL_CLASS)
MARK = '#questxp'
WISH = '3 cursed scrolls of genocide named #questxp'


def training_scroll(item):
    if item.category != nh.SCROLL_CLASS or item.shop_status != Item.NOT_SHOP:
        return False
    text = (item.text or '').lower()
    if 'uncursed ' in text or 'blessed ' in text:
        return False
    return (MARK in text or (item.is_unambiguous() and item.object == GENOCIDE
            and (item.status == Item.CURSED or 'cursed ' in text)))


def ready(agent):
    bl = agent.blstats
    blade = agent.inventory.items.main_hand
    return (agent.character.role == Character.VALKYRIE and 6 <= bl.experience_level < 14
            and bl.hitpoints >= 40 and bl.hitpoints * 3 >= bl.max_hitpoints * 2
            and blade is not None and 'excalibur' in blade.text.lower()
            and not agent.character.prop.hallu and not agent.character.prop.polymorph)


def reverse_genocide(agent):
    bl = agent.blstats
    # A dog or cat can eat nearly an entire pile of corpses before the hero's next bite.
    pets = np.argwhere(utils.isin(agent.glyphs,G.PETS))
    return (ready(agent) and not agent.character.prop.confusion and not agent.character.prop.stun
            and agent.current_level().dungeon_number == Level.DUNGEONS_OF_DOOM
            and not any(max(abs(y-bl.y),abs(x-bl.x)) <= 8 for y,x in pets)
            and not any(m[3].mname != 'wraith' and max(abs(m[1]-agent.blstats.y),abs(m[2]-agent.blstats.x)) <= 5
                        for m in agent.get_visible_monsters()))


@Strategy.wrap
def _prepare_meal(agent):
    bl = agent.blstats
    if bl.hunger_state < Hunger.HUNGRY:
        yield False
        return
    pos = (bl.y,bl.x)
    if any(utils.adjacent(pos,(y,x)) for _,y,x,*_ in agent.get_visible_monsters()):
        yield False
        return
    inv = agent.inventory
    food = [it for it in agent.edible_carried_food() if it.shop_status == Item.NOT_SHOP
            and it.is_unambiguous() and it.object.name != 'tin' and not it.is_corpse()]
    food.sort(key=lambda it: -inv.BUY_FOOD_NUTRITION.get(it.object.name,0))
    if food:
        yield True
        agent.log(f'QUEST XP eating before summoning: {food[0].text}')
        inv.eat(inv.move_to_inventory(food[0]))
        return
    horn = next((i for i in inv.items if i.is_unambiguous() and i.object.name == 'horn of plenty'),None)
    if horn and not getattr(agent,'_quest_wraith_horn_dry',False):
        yield True
        with agent.atom_operation():
            agent.step(A.Command.APPLY,iter(inv.items.get_letter(horn)))
        agent._quest_wraith_horn_dry = 'nothing happens' in agent.message.lower()
        return
    yield False


def _alcove(agent):
    pos=(agent.blstats.y,agent.blstats.x)
    level=agent.current_level()
    dis=agent.bfs()
    def openings(p):
        return sum(bool(level.walkable[n]) for n in agent.neighbors(*p,shuffle=False))
    here = openings(pos)
    if here <= 3:
        return None
    candidates = [(openings((y,x)),int(dis[y,x]),(y,x)) for y,x in np.argwhere((dis > 0) & (dis <= 9))
                  if level.objects[y,x] in G.FLOOR and not level.shop[y,x]]
    if not candidates:
        return None
    count,_,target=min(candidates)
    return target if count <= 3 and count < here else None


@Strategy.wrap
def _leave_pet(agent):
    """A tame dog or cat follows over the stairs only when adjacent to the hero."""
    bl = agent.blstats
    level = agent.current_level()
    if (level.dungeon_number != Level.DUNGEONS_OF_DOOM or bl.hunger_state >= Hunger.WEAK
            or bl.time < getattr(agent, '_quest_pet_retry', 0) or agent.get_visible_monsters()):
        yield False
        return
    pets = np.argwhere(utils.isin(agent.glyphs, G.PETS))
    if not len(pets):
        yield False
        return
    pos = (bl.y, bl.x)
    nearest = min(max(abs(y - bl.y), abs(x - bl.x)) for y, x in pets)
    if nearest > 8:
        yield False
        return
    dis = agent.bfs()
    exits = []
    for direction, group in (('>', G.STAIR_DOWN), ('<', G.STAIR_UP)):
        if direction == '<' and level.level_number == 1:
            continue
        for p in map(tuple, np.argwhere(utils.isin(level.objects, group))):
            dest = level.stair_destination.get(p)
            if 0 <= dis[p] <= 10 and (dest is None or dest[0][0] == level.dungeon_number):
                exits.append((dis[p], p, direction))
    if not exits:
        yield False
        return
    _, target, direction = min(exits)
    mark = (level.key(), target)
    if getattr(agent, '_quest_pet_stair', None) != mark:
        agent._quest_pet_stair = mark
        agent._quest_pet_deadline = bl.time + 28
    if bl.time >= agent._quest_pet_deadline:
        agent._quest_pet_retry = bl.time + 100
        agent._quest_pet_stair = None
        yield False
        return
    yield True
    if pos != target:
        agent.go_to(*target, max_steps=4)
    elif nearest > 1:
        agent.log('QUEST XP taking stairs while the pet is out of reach')
        agent._quest_pet_retry = bl.time + 80
        agent._quest_pet_stair = None
        agent.move(direction)
    else:
        agent.search()


@Strategy.wrap
def hunt(agent):
    first = _one(agent).strategy()
    if not next(first):
        yield False
        return
    yield True
    try:
        next(first)
    except StopIteration:
        pass
    # An interrupted dig resumes for one action as soon as a preemption returns. Keep
    # command until the summoned group and its fresh bodies have actually been handled.
    for _ in range(100):
        if not _holding(agent):
            return
        step = agent.step_count
        if not _one(agent).run(return_condition=True) or step == agent.step_count:
            return


def _holding(agent):
    site = getattr(agent, '_quest_wraith_site', None)
    bl = agent.blstats
    return (site is not None and site[0] == agent.current_level().key() and bl.time < site[1]
            and bl.experience_level < 14 and bl.hitpoints >= max(33, 0.38 * bl.max_hitpoints)
            and bl.hunger_state < Hunger.FAINTING and not agent.character.prop.polymorph)


@Strategy.wrap
def _one(agent):
    bl = agent.blstats
    if (agent.character.role != Character.VALKYRIE or bl.experience_level >= 14
            or agent.character.prop.hallu or agent.character.prop.polymorph):
        yield False
        return
    level = agent.current_level()
    pos = (bl.y, bl.x)
    fresh = {p:t[WRAITH] for p,t in level.corpses_to_eat.items()
             if WRAITH in t and bl.time-t[WRAITH] <= 45 and not level.shop[p]}
    # The general corpse tracker can lose track when several identical wraiths are adjacent.
    # Record the exact target of a confirmed melee kill before trusting a body there.
    kills = getattr(agent,'_quest_wraith_kills',{})
    for (k,p),t in list(kills.items()):
        if bl.time-t > 45:
            del kills[k,p]
        elif k == level.key() and (int(agent.glyphs[p]) == nh.GLYPH_BODY_OFF + WRAITH
                or (p==pos and any(i.is_corpse() and i.monster_id == WRAITH for i in agent.inventory.items_below_me))):
            fresh[p]=t
    active = _holding(agent)
    threats = agent.get_visible_monsters()
    wraiths = [m for m in threats if m[3].mname == 'wraith']
    visible = bool(wraiths) or (agent.glyphs == nh.GLYPH_MON_OFF + WRAITH).any()
    blade = agent.inventory.items.main_hand
    if active:
        # Fight a wraith group from cover. On an engraving let adjacent enemies flee;
        # leave before attacking again to preserve the hero's alignment.
        standing = (agent.inventory.engraving_below_me or '').strip().lower() == 'elbereth'
        close = [m for m in threats if max(abs(m[1]-pos[0]),abs(m[2]-pos[1])) <= 2]
        hurt = bl.hitpoints * 100 < (88 if standing else 70) * bl.max_hitpoints
        if close and hurt and level.dungeon_number == Level.DUNGEONS_OF_DOOM and not agent.character.prop.blind:
            guards = ('wraith','rothe','giant bat','killer bee','giant ant','soldier ant','wolf','garter snake')
            if all(m[3].mname in guards for m in close):
                if standing and pos not in fresh:
                    yield True
                    agent.search(1)
                    return
                if not standing and agent.can_engrave() and not agent.in_pit() and bl.time >= getattr(agent,'_camp_engrave_time',0):
                    yield True
                    agent._camp_engrave_time = bl.time + 3
                    agent._quest_wraith_site = (level.key(),bl.time+100)
                    agent.log('QUEST XP engraving before the summoned group surrounds the hero')
                    agent.engrave('Elbereth')
                    return
        if standing and close and pos not in fresh and not hurt:
            available=[]
            for tile in agent.neighbors(*pos,shuffle=False):
                if agent.bfs()[tile]!=1 or agent.monster_tracker.monster_mask[tile] or level.objects[tile] not in G.FLOOR:
                    continue
                danger=sum(max(abs(m[1]-tile[0]),abs(m[2]-tile[1])) <= 1 for m in close)
                available.append((danger, 0 if tile in fresh else 1, tile))
            if available and min(available)[0]<=1:
                yield True
                agent.move(*min(available)[2])
                return
        # Acquisition is conservative; do not put the pick-axe back on while the wraiths remain.
        if blade is None or 'excalibur' not in (blade.text or '').lower():
            sword = next((i for i in agent.inventory.items if 'excalibur' in (i.text or '').lower()),None)
            if sword and (blade is None or blade.status != Item.CURSED):
                yield True
                agent.inventory.wield(sword)
                return
        swallowed = np.argwhere(utils.isin(agent.glyphs, G.SWALLOW))
        if len(swallowed):
            adjacent = next((tuple(p) for p in swallowed if utils.adjacent(pos,tuple(p))),None)
            if adjacent is not None:
                yield True
                agent.melee_attack(*adjacent)
                return
        nearby = [m for m in threats if m[3].mname != 'wraith' and utils.adjacent(pos,(m[1],m[2]))]
        if nearby:
            # Vortices can cross six squares and blind on the first turn after reading.
            # Deal with them before the general escape tries to dig away from this site.
            safe = [m for m in nearby if m[3].mname in ('dust vortex','fog cloud','air elemental','ice vortex','steam vortex','fire vortex','energy vortex','giant bat','raven','rothe','killer bee','soldier ant','fire ant','giant ant','wolf','garter snake')]
            if safe:
                _, y, x, *_ = safe[0]
                yield True
                agent.melee_attack(y,x)
                return
        if visible:
            agent._quest_wraith_last_seen = bl.time
        elif not fresh and bl.time - getattr(agent, '_quest_wraith_last_seen', bl.time) < 10:
            yield True
            agent.search()
            return
    if not visible and not fresh:
        if bl.experience_level < 6 or bl.hitpoints < 40 or bl.hitpoints * 3 < bl.max_hitpoints * 2:
            yield False
            return
        # An identified cursed scroll above the Valley can summon 4–6 wraiths. Their single
        # attack is level drain; the held sword resists it. A corpse drops on half the kills.
        possible = next((i for i in flatten_items(agent.inventory.items) if training_scroll(i)), None)
        if possible is not None and not agent.character.prop.blind:
            if bl.hunger_state >= Hunger.HUNGRY:
                yield from _prepare_meal(agent).strategy()
                return
            if not threats:
                target=_alcove(agent)
                if target is not None:
                    yield True
                    agent.log(f'QUEST XP moving to a sheltered summoning square {target}')
                    # Keep this level while we move. Otherwise the interrupted dive
                    # can resume between steps and carry us away from the alcove.
                    agent._quest_wraith_site = (level.key(), bl.time + 65)
                    agent._quest_wraith_last_seen = min(getattr(agent, '_quest_wraith_last_seen', bl.time - 12), bl.time - 12)
                    agent.go_to(*target,max_steps=4)
                    return
            if not ready(agent):
                blade = next((i for i in agent.inventory.items if 'excalibur' in i.text.lower()),None)
                held = agent.inventory.items.main_hand
                if blade and blade is not held and (not held or held.status != Item.CURSED):
                    yield True
                    agent.inventory.wield(blade)
                    return
            if reverse_genocide(agent):
                yield True
                from . import opp_items
                agent._quest_wraith_site = (level.key(), bl.time + 65)
                agent._quest_wraith_last_seen = bl.time
                agent.log(f'QUEST XP holding training site on {level.key()} at {pos}')
                opp_items.read_scroll(agent,agent.inventory.move_to_inventory(possible),'quest wraiths')
                return
            if ready(agent) and not agent.character.prop.stun and not agent.character.prop.confusion:
                yield from _leave_pet(agent).strategy()
                return
        yield False
        return
    threats = agent.get_visible_monsters()
    others = [m for m in threats if m[3].mname != 'wraith'
              and max(abs(m[1]-pos[0]),abs(m[2]-pos[1])) <= 3]
    if others and not (active and all(m[3].mname in ('rothe','killer bee','soldier ant','fire ant','giant ant','wolf','garter snake') for m in others)):
        yield False
        return
    # Wraiths provide no nutrition and last one bite. The game still tests for choking
    # before that bite at 2000 nutrition; the visible Satiated status is the safe cutoff.
    if fresh and bl.hunger_state == Hunger.SATIATED:
        fresh.clear()
    if pos in fresh:
        for item in agent.inventory.items_below_me:
            if item.is_corpse() and item.monster_id == WRAITH:
                yield True
                agent.log(f'QUEST XP eating {item.text!r} at XL {bl.experience_level}')
                agent.inventory.eat(item)
                if agent.blstats.experience_level > bl.experience_level:
                    level.corpses_to_eat[pos].pop(WRAITH,None)
                    kills.pop((level.key(),pos),None)
                elif (agent.blstats.y,agent.blstats.x)==pos and any(i.is_corpse() and i.monster_id==WRAITH
                                                                        for i in agent.inventory.get_items_below_me()):
                    level.corpses_to_eat[pos][WRAITH]=fresh[pos]
                else:
                    level.corpses_to_eat[pos].pop(WRAITH,None)
                    kills.pop((level.key(),pos),None)
                return
        level.corpses_to_eat[pos].pop(WRAITH,None)
        del fresh[pos]
    if fresh:
        dis = agent.bfs()
        paths = sorted((dis[p],p) for p in fresh if 0 < dis[p] <= 14)
        for _, destination in paths:
            route = agent.path(*pos, *destination, dis=dis)
            if len(route) < 2:
                continue
            step = tuple(route[1])
            if agent.monster_tracker.monster_mask[step]:
                if any((m[1], m[2]) == step and m[3].mname == 'wraith' for m in threats):
                    yield True
                    agent.melee_attack(*step)
                    if 'destroy the wraith' in agent.message.lower():
                        kills[level.key(), step] = bl.time
                        agent._quest_wraith_kills = kills
                    return
                continue
            yield True
            agent.move(*step)
            return
    if visible and (ready(agent) or active):
        foes = [m for m in threats if m[3].mname == 'wraith']
        if foes:
            target = min(((m[1], m[2]) for m in foes), key=lambda p:max(abs(p[0]-pos[0]),abs(p[1]-pos[1])))
            if max(abs(target[0]-pos[0]),abs(target[1]-pos[1])) == 1:
                yield True
                agent.melee_attack(*target)
                if 'destroy the wraith' in agent.message.lower():
                    kills[level.key(),target] = bl.time
                    agent._quest_wraith_kills = kills
                return
            if active and max(abs(target[0]-pos[0]),abs(target[1]-pos[1])) <= 6:
                yield True
                agent.search()
                return
            if any(agent.bfs()[n] >= 0 for n in agent.neighbors(*target,shuffle=False)):
                yield True
                agent.go_to(*target, stop_one_before=True,max_steps=1)
                return
    yield False
