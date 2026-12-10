"""Use a last Castle gate charge when the crossed-off wand is the only way into its treasury."""
import nle.nethack as nh
from .castle_front import ZAP_SPOT, PORTCULLIS, SPAN
from .castle_logic import to_bot
from .glyph import Hunger

LIMIT = 900


def _owned_wand(front, name):
    return next((item for item in front.agent.inventory.items
                 if item.shop_status == item.NOT_SHOP and item.category == nh.WAND_CLASS and item.is_unambiguous()
                 and item.object.name == name and item.status != item.CURSED
                 and front.tries['last charge', name] < LIMIT), None)


def available(front):
    if ((front._open() and front._span_dry()) or front._pos()[0] > 6 or front.agent.character.prop.polymorph
            or {'bell', 'orb'} - front.dive.quest_route.carry or not front.on_castle()):
        return False
    if front._open() and not front._span_dry():
        return _owned_wand(front,'cold') is not None
    return bool(_owned_wand(front,'opening') or _owned_wand(front,'striking') and
                (front._span_dry() or _owned_wand(front,'cold')))


def open_with_last_charges(front):
    if not available(front):
        return False
    agent = front.agent
    b = agent.blstats
    if b.hitpoints < .65 * b.max_hitpoints or agent.character.prop.confusion or agent.character.prop.stun:
        return False
    if b.hunger_state>=Hunger.HUNGRY and not front._hostiles_adjacent():
        food=next((it for it in agent.edible_carried_food() if it.is_unambiguous() and it.object.name
                   in ('food ration','lembas wafer','K-ration','C-ration','cram ration')),None)
        if food:
            agent.inventory.eat(food)
            return True
    if front._pos()!=ZAP_SPOT:
        return front._go(ZAP_SPOT, 'to reach the portcullis with the remaining wands')
    if agent.can_engrave() and not front._hostiles_adjacent() and not front.tries['last inscription']:
        front.tries['last inscription']+=1
        agent.engrave('Elbereth')
        return True
    for x in range(ZAP_SPOT[0]+1, PORTCULLIS[0]+1):
        p = to_bot(x,SPAN[1])
        if nh.glyph_is_pet(int(agent.glyphs[p])) or agent.monster_tracker.peaceful_monster_mask[p]:
            front._set_state('waiting for a clear line to the raised gate')
            agent.search()
            return True
    name = 'opening' if _owned_wand(front,'opening') else 'cold' if front._open() else 'striking'
    item = _owned_wand(front,name)
    if item is None:
        return False
    count=front.tries['last charge',name]+1
    front.tries['last charge',name]=count
    mark=len(agent._message_history)
    agent.zap(item,'e')
    response=' '.join(dict.fromkeys(agent._message_history[mark:]+[agent.message]))
    low=response.lower()
    if count==1 or count % 40==0 or 'nothing happens' not in low or 'wrest' in low:
        front._log(f'gate {name} wand attempt {count}: {response[:470]!r}')
    if name=='cold' and (any(text in low for text in ('bridged with ice','water freezes','moat freezes'))
                          or front._span_dry()):
        front.span_filled=True
        front._mile('filled','the cold ray froze the raised span')
    if name in ('opening','striking') and (any(text in low for text in ('drawbridge disintegrates','falls into the moat','drawbridge collapses',
                                  'loud *crash*','loud *splash*','drawbridge coming down','drawbridge going down'))
                                           or front._open()):
        front.opened=True
        front._mile('open',f'{name} at the west portcullis')
    return True
