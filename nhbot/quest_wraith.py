"""Seek fresh wraith corpses for their experience level and keep known drain resistance in hand."""
from nle import nethack as nh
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
    text = item.text.lower()
    return (item.category == nh.SCROLL_CLASS and item.shop_status == Item.NOT_SHOP
            and (MARK in text or (item.is_unambiguous() and item.object == GENOCIDE
            and 'cursed ' in text and 'uncursed ' not in text)))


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
    return (ready(agent) and agent.current_level().dungeon_number == Level.DUNGEONS_OF_DOOM
            and not any(max(abs(y-bl.y),abs(x-bl.x)) <= 8 for y,x in pets)
            and not any(m[3].mname != 'wraith' and max(abs(m[1]-agent.blstats.y),abs(m[2]-agent.blstats.x)) <= 5
                        for m in agent.get_visible_monsters()))


@Strategy.wrap
def hunt(agent):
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
    visible = (agent.glyphs == nh.GLYPH_MON_OFF + WRAITH).any()
    if not visible and not fresh:
        if bl.experience_level < 6 or bl.hitpoints < 40 or bl.hitpoints * 3 < bl.max_hitpoints * 2:
            yield False
            return
        # An identified cursed scroll above the Valley can summon 4–6 wraiths. Their single
        # attack is level drain; the held sword resists it. A corpse drops on half the kills.
        possible = next((i for i in flatten_items(agent.inventory.items) if training_scroll(i)), None)
        if possible is not None and not agent.character.prop.blind:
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
                opp_items.read_scroll(agent,agent.inventory.move_to_inventory(possible),'quest wraiths')
                return
        yield False
        return
    threats = agent.get_visible_monsters()
    others = [m for m in threats if m[3].mname != 'wraith'
              and max(abs(m[1]-pos[0]),abs(m[2]-pos[1])) <= 3]
    if others:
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
                level.corpses_to_eat[pos].pop(WRAITH,None)
                kills.pop((level.key(),pos),None)
                agent.inventory.eat(item)
                return
        level.corpses_to_eat[pos].pop(WRAITH,None)
        del fresh[pos]
    if fresh:
        dis = agent.bfs()
        paths = sorted((dis[p],p) for p in fresh if 0 < dis[p] <= 14)
        if paths:
            yield True
            agent.go_to(*paths[0][1],max_steps=4)
            return
    if visible and ready(agent):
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
            if any(agent.bfs()[n] >= 0 for n in agent.neighbors(*target,shuffle=False)):
                yield True
                agent.go_to(*target, stop_one_before=True,max_steps=3)
                return
    yield False
