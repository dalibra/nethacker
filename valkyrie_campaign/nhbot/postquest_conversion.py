"""Rework surplus equipment in the western Castle maze using observable item identities."""
import nle.nethack as nh

from . import quest_castle_stock, quest_supplies
from .item import Item
from .strategy import Strategy

MIX_TOOLS = True
GATE_WANDS = {'opening','cold','striking','death','teleportation','fire','lightning','wishing','sleep','polymorph'}
USEFUL_RINGS = {'levitation','polymorph control','teleport control','conflict','free action','regeneration','slow digestion'}
USEFUL_SCROLLS = {'scare monster','taming','genocide','stinking cloud','charging','earth','gold detection','identify'}


def fodder(items):
    selected = []
    for item in items:
        if item.shop_status != Item.NOT_SHOP or item.equipped or not item.text:
            continue
        if item.category == nh.WAND_CLASS and item.is_unambiguous() and item.object.name in (
                'make invisible','create monster','slow monster','nothing','secret door detection','probing','light','speed monster'):
            selected.append(item)
        elif item.category == nh.SCROLL_CLASS and not (item.is_unambiguous() and item.object.name in USEFUL_SCROLLS):
            selected.append(item)
        elif item.category == nh.RING_CLASS and item.status == Item.CURSED and not item.is_unambiguous():
            selected.append(item)
    if MIX_TOOLS:
        horns = [i for i in items if i.is_unambiguous() and i.object.name=='unicorn horn']
        keys = sorted([i for i in items if i.is_unambiguous() and i.object.name in ('lock pick','skeleton key')],
                      key=lambda i:i.object.name!='skeleton key')
        whistles=[i for i in items if i.category==nh.TOOL_CLASS and all('whistle' in o.name for o in i.objs)]
        other=[i for i in items if i.is_unambiguous() and i.object.name in ('leash','stethoscope','tin opener')]
        selected.extend(i for i in horns[1:]+keys[1:]+whistles[1:]+other if not i.equipped and i.shop_status==Item.NOT_SHOP)
    return selected


def valuable(item):
    if item.shop_status != Item.NOT_SHOP:
        return False
    if quest_supplies.instrument(item):
        return True
    if item.category == nh.TOOL_CLASS:
        return any(o.name == 'magic lamp' for o in item.objs) or item.is_unambiguous() and item.object.name in (
            'horn of plenty','magic marker','bag of holding')
    if item.category == nh.WAND_CLASS:
        return any(o.name in GATE_WANDS for o in item.objs) and len(item.objs)<=2
    if item.category == nh.RING_CLASS:
        return item.is_unambiguous() and item.status!=Item.CURSED and item.object.name in USEFUL_RINGS
    if item.category == nh.SCROLL_CLASS:
        return item.is_unambiguous() and item.object.name in USEFUL_SCROLLS
    return False


@Strategy.wrap
def prepare(agent):
    if not quest_castle_stock.at_castle(agent) or getattr(agent,'_shaping_finished',False):
        yield False
        return
    front=agent.global_logic.dive.front
    if front._open() or front._bridge_bell() or front._usable('opening') or agent.blstats.time<getattr(agent,'_shaping_retry',0):
        yield False
        return
    inv=agent.inventory
    ingredients=fodder(list(inv.items))
    wand=front._usable('polymorph')
    b=agent.blstats
    if (wand is None or not any(it.category==nh.WAND_CLASS for it in ingredients) or inv.items_below_me or
            agent.character.prop.confusion or agent.character.prop.hallu or agent.character.prop.blind or
            b.hitpoints<.90*b.max_hitpoints or any(max(abs(y-b.y),abs(x-b.x))<6 for _,y,x,_,_ in agent.get_visible_monsters())
            or any(quest_supplies.instrument(it) for it in inv.items)):
        yield False
        return
    yield True
    if inv.get_items_below_me():
        agent._shaping_retry=b.time+10
        return
    agent._shaping_finished=True
    agent.log(f'POSTQUEST converting worn-out and expendable stock: {[it.text for it in ingredients]}')
    original_cold={inv.items.get_letter(i) for i in inv.items if i.is_unambiguous() and i.object.name=='cold'}
    with agent.atom_operation():
        inv.drop(ingredients, counts=[1 for _ in ingredients])
        for turn in range(4):
            if any(max(abs(y-agent.blstats.y),abs(x-agent.blstats.x))<=2 for _,y,x,_,_ in agent.get_visible_monsters()):
                break
            if front._usable('polymorph') is None:
                break
            before=len(agent._message_history)
            agent.zap(wand,'>')
            floor=inv.get_items_below_me()
            reply=' '.join(dict.fromkeys(agent._message_history[before:]+[agent.message]))
            agent.log(f'POSTQUEST actual converted stock {turn+1}: {[it.text for it in floor]}, {reply[:210]!r}')
            take=[it for it in floor if valuable(it)]
            if take:
                inv.pickup(take)
                inv.items.update(force=True)
                for item in list(inv.items):
                    if inv.items.get_letter(item) not in original_cold and item.is_unambiguous() and item.object.name=='cold' and not item.comment:
                        inv.call_item(item,'reserve')
                        agent.log('POSTQUEST marked the distinct cold wand acquired from the pile')
                agent.log(f'POSTQUEST recovered useful converted stock {[it.text for it in take]}')
                if any(quest_supplies.instrument(it) or it.is_unambiguous() and it.object.name in ('opening', 'death') for it in take):
                    break
            if 'nothing happens' in reply.lower() or not inv.get_items_below_me():
                break
        floor = inv.get_items_below_me()
        take = [it for it in floor if valuable(it) or it.shop_status==Item.NOT_SHOP and it.category==nh.WAND_CLASS]
        if take:
            inv.pickup(take)
            agent.log(f'POSTQUEST recovered final armor and wands {[it.text for it in take]}')
