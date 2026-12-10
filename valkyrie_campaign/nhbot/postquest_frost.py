"""Use distinct, genuinely acquired cold wands for the western coast or the guard column."""
from . import quest_castle_stock
from .castle_logic import to_bot
from .glyph import Hunger
from .item import Item
from .strategy import Strategy


def fresh_wand(agent):
    return next((it for it in agent.inventory.items if it.is_unambiguous() and it.object.name=='cold'
                 and it.shop_status == Item.NOT_SHOP and 'reserve' in (it.text or '')
                 and not agent.inventory.is_known_empty(it)), None)


@Strategy.wrap
def shoot(agent):
    if not quest_castle_stock.at_castle(agent) or not getattr(agent,'_shaping_finished',False):
        yield False
        return
    front=agent.global_logic.dive.front
    wand=fresh_wand(agent)
    x,y=front._pos()
    if (wand is None or not front._open() or not 2<=x<=7 or not 7<=y<=9
            or agent.character.prop.blind or agent.character.prop.confusion or agent.character.prop.hallu or
            not any(i.equipped and i.is_unambiguous() and i.object.name=='shield of reflection' for i in agent.inventory.items)):
        yield False
        return
    hit = [m for m in front._land_hostiles() if m[1]==agent.blstats.y and 0<m[2]-agent.blstats.x<=8]
    if len(hit)<2 or agent.global_logic.known._line_hits_peaceful(0,1):
        yield False
        return
    yield True
    old=len(agent._message_history)
    agent.zap(wand,'e')
    reply=' '.join(dict.fromkeys(agent._message_history[old:]+[agent.message]))
    agent.log(f'POSTQUEST frost volley down the hall at {[m[3].mname for m in hit]}, {reply[:500]!r}')
    if 'moat is bridged with ice' in reply.lower():
        front.span_filled=True
        front._postquest_ice_time=agent.blstats.time


@Strategy.wrap
def coast(agent):
    d=agent.global_logic.dive
    if not quest_castle_stock.at_castle(agent) or getattr(agent,'_coast_finished',False) or not getattr(agent,'_shaping_finished',False):
        yield False
        return
    wand=fresh_wand(agent)
    state=getattr(agent,'_ice_coast',None)
    if state is None:
        if wand is None or d.front._open() or d.front._bridge_bell() or d.digging_tool() is None:
            yield False
            return
        x,y=d.front._pos()
        state=agent._ice_coast={'row':0 if y<8 else 16,'stage':'west','ices':0,'dry':set(),'last':None,'stuck':0}
    b=agent.blstats
    if b.hunger_state>=Hunger.WEAK or b.hitpoints<.30*b.max_hitpoints or agent.character.prop.hallu or agent.character.prop.confusion or agent.character.prop.polymorph:
        yield False
        return
    yield True
    front=d.front
    castle=d.castle
    x,y=map(int,front._pos())
    row=state['row']
    if state['last']!=(x,y):
        state['last']=(x,y);state['stuck']=0
        if x<0 or x%5==0 or x>=60:
            agent.log(f'POSTQUEST coast position {(x,y)}, stage {state["stage"]}, freezes {state["ices"]}')
    else:
        state['stuck']+=1
    if state['stuck']>60:
        agent._coast_finished=True
        agent.log(f'POSTQUEST coast blocked at {(x,y)}')
        return
    near=front._hostiles_adjacent()
    if near and b.hitpoints<.75*b.max_hitpoints and not front._engraved() and agent.can_engrave() and any(m[3].mname not in ('soldier','captain','minotaur') for m in near):
        agent.engrave('Elbereth')
        return
    if front._held() and front._held_escape():
        return
    if b.hunger_state>=Hunger.HUNGRY and not near:
        ration=next((it for it in agent.edible_carried_food() if it.is_unambiguous() and it.object.name in
                     ('food ration','lembas wafer','K-ration','C-ration','cram ration')),None)
        if ration:
            agent.inventory.eat(ration)
            return
    if state['stage']=='west':
        if (x,y)==(-1,row):
            state['stage']='cross'
        else:
            if not castle._dig_toward((-1,row)):
                agent._coast_finished=True
            return
    if state['stage']=='cross':
        if x>=63:
            state['stage']='east'
            agent.log('POSTQUEST crossed the northern or southern water by the ordinary outside maze')
        else:
            nxt=(x+1,row)
            if nxt[0]<=62 and not castle._dry(*nxt) and nxt not in state['dry']:
                if wand is None:
                    agent._coast_finished=True
                    agent.log(f'POSTQUEST coast ran out of ice after {state["ices"]} rays at {(x,y)}')
                    return
                before=len(agent._message_history)
                agent.zap(wand,'e')
                msg=' '.join(dict.fromkeys(agent._message_history[before:]+[agent.message]))
                state['ices']+=1
                if 'bridged with ice' in msg.lower() or 'water freezes' in msg.lower():
                    state['dry'].add(nxt)
                agent.log(f'POSTQUEST coast ray {state["ices"]} from {(x,y)}: {msg[:300]!r}')
            elif x<62:
                if agent.wield_best_melee_weapon():return
                front._walk_dir('e','across the actual ice or the outer strip')
            else:
                if not castle._dig_toward((63,row)):
                    agent._coast_finished=True
            return
    if state['stage']=='east':
        if (x,y)!=(63,8):
            if not castle._dig_toward((63,8)):
                agent._coast_finished=True
            return
        state['stage']='back door'
    if state['stage']=='back door':
        if x>56:
            front._walk_dir('w','to the eastern postern from the outer shore')
            return
        # A trapdoor just inside the postern drops a hero with no levitation to the Valley.
        if x==56:
            front._walk_dir('w','onto the actual eastern trapdoor')
        else:
            agent.move('>')
