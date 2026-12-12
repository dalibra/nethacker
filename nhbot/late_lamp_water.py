"""Recover a source of water for a genuine, already identified quest lamp."""
import nle.nethack as nh
from nle.nethack import actions as A

from . import quest_kit, utils
from .glyph import G, Hunger
from .item import Item
from .level import Level
from .strategy import Strategy

DILUTABLE = {'booze','blindness','confusion','fruit juice','hallucination','see invisible','sickness'}
HORN_WATER = {'blindness','confusion','hallucination'}


def keep(item, agent):
    mark=getattr(agent,'_late_water_donor',None)
    return (mark is not None and item.shop_status==Item.NOT_SHOP and item.category==nh.POTION_CLASS
            and mark[1] in item.glyphs and agent.blstats.time<mark[2])


def take_step(agent, pos):
    if (agent.blstats.y,agent.blstats.x)==pos:
        return False
    if agent.bfs()[pos]<0:
        return False
    agent.go_to(*pos,max_steps=1)
    return True


def dip(agent, item):
    letter=agent.inventory.items.get_letter(item)
    start=len(agent._message_history)
    def answer():
        for _ in range(12):
            msg=agent.single_message or ''
            if 'What do you want to dip?' in msg:
                yield letter
            elif 'into the fountain?' in msg:
                yield 'y'
            elif 'What do you want to dip' in msg and 'into?' in msg:
                yield A.Command.ESC
            else:
                return
    with agent.atom_operation():
        agent.step(A.Command.DIP,answer())
    agent.inventory.items.update(force=True)
    reply=' '.join(dict.fromkeys(agent._message_history[start:]+[agent.message]))
    agent.log(f'LATE WATER fountain as seen: {reply[:360]!r}')


@Strategy.wrap
def seek(agent):
    b=agent.blstats
    lv=agent.current_level()
    if (lv.dungeon_number!=Level.QUEST or lv.level_number>4 or b.experience_level<14
            or b.hunger_state>=Hunger.WEAK or b.hitpoints<.7*b.max_hitpoints
            or agent.character.prop.hallu or agent.character.prop.blind or agent.character.prop.confusion):
        yield False
        return
    owned=[i for i in agent.inventory.items if i.shop_status==Item.NOT_SHOP]
    lamps=[i for i in owned if i.is_unambiguous() and i.object==quest_kit.MAGIC_LAMP
           and i.status==Item.UNCURSED]
    if (not lamps or any(quest_kit._holy(i) for i in owned)
            or any(i.is_unambiguous() and i.object==quest_kit.WATER for i in owned)
            or not any(getattr(agent,'_quest_lamp_rubs',{}).get((agent.inventory.items.get_letter(i),i.glyphs[0]),0)>=8
                       for i in lamps)):
        yield False
        return
    zone=agent.levels.get((Level.QUEST,1))
    sources=[] if zone is None else list(zip(*utils.isin(zone.objects,G.FOUNTAIN).nonzero()))
    donor=getattr(agent,'_late_water_donor',None)
    if not sources or (donor and b.time>donor[2]):
        yield False
        return
    pot=next((i for i in owned if donor and i.category==nh.POTION_CLASS and donor[1] in i.glyphs),None)
    if pot is None:
        pot=next((i for i in owned if i.category==nh.POTION_CLASS and all(o.name in DILUTABLE for o in i.objs)),None)
    if pot is None:
        yield False
        return
    if not quest_kit._quiet(agent,4):
        yield False
        return
    yield True
    if donor is None:
        agent._late_water_donor=agent.inventory.items.get_letter(pot),pot.glyphs[0],b.time+1300
        agent.log(f'LATE WATER taking {pot.text!r} to the previously observed quest fountain')
    ix=lv.key()
    if lv.level_number>1:
        path=agent.exploration.get_path_to_level(Level.QUEST,1)
        dis=agent.bfs()
        possible=[p for p in lv.get_stairs(up=True) if dis[p]>=0]
        tile=path[0][0] if path and dis[path[0][0]]>=0 else min(possible,key=lambda p:dis[p],default=None)
        if tile is not None:
            if not take_step(agent,tile):
                agent.move('<')
        else:
            agent.exploration.explore1(0,kick_doors=False).until(agent,lambda: agent.blstats.time-b.time>=9
                    or lv.key()!=agent.current_level().key() or bool(lv.get_stairs(up=True))).run()
        return
    dis=agent.bfs()
    tile=min((p for p in sources if dis[p]>=0),key=lambda p:dis[p],default=None)
    if tile is None:
        agent.exploration.explore1(0,kick_doors=False).until(agent,lambda:agent.blstats.time-b.time>=9
                or any(agent.bfs()[p]>=0 for p in sources)).run()
        return
    if take_step(agent,tile):
        return
    tries=getattr(agent,'_late_water_dips',0)
    if tries>=4:
        agent._late_water_donor=('expired',pot.glyphs[0],b.time-1)
        return
    agent._late_water_dips=tries+1
    dip(agent,pot)


@Strategy.wrap
def sanctify(agent):
    from . import late_offering
    from .character import Character
    from .glyph import MON
    b=agent.blstats
    lv=agent.current_level()
    if b.dungeon_number==0 and lv.altars:
        priests=[MON.from_name('aligned priest'),MON.from_name('high priest')]
        if utils.isin(agent.glyphs,priests).any():
            sightings=agent.__dict__.setdefault('_late_priest_altars',set())
            coords=zip(*utils.isin(agent.glyphs,priests).nonzero())
            for y,x in coords:
                for pos in lv.altars:
                    if max(abs(pos[0]-y),abs(pos[1]-x))<=10:sightings.add((lv.key(),pos))
    if (b.experience_level<14 or not getattr(agent,'_late_water_dips',0) or b.hitpoints<.7*b.max_hitpoints
            or agent.character.prop.hallu or agent.character.prop.blind or not b.dungeon_number in (0,3)):
        yield False
        return
    inv=agent.inventory
    if not any(i.is_unambiguous() and i.object==quest_kit.MAGIC_LAMP and i.status==Item.UNCURSED for i in inv.items):
        yield False
        return
    waters=[i for i in inv.items if i.shop_status==Item.NOT_SHOP and i.is_unambiguous() and i.object==quest_kit.WATER]
    if not waters or any(quest_kit._holy(i) for i in waters):
        yield False
        return
    start=getattr(agent,'_late_water_bless_start',b.time)
    if b.time-start>4200 or b.time<getattr(agent,'_late_water_pause',0):
        yield False
        return
    blocked=getattr(agent,'_late_priest_altars',set())
    targets=[(int(al!=agent.character.alignment),abs(int(k[1])-int(b.depth)),k,p)
             for k,z in agent.levels.items() if k[0]==Level.DUNGEONS_OF_DOOM and k[1]<=15
             for p,al in z.altars.items() if (al==agent.character.alignment or (k,p) not in blocked)]
    if not targets:
        yield False
        return
    key,tile=min(targets)[-2:]
    if not hasattr(agent,'_late_water_bless_start'):
        agent._late_water_bless_start=b.time
        agent.log(f'LATE WATER prepared water {waters[0].text!r}; known altar destination {key} {tile}, staffed {blocked}')
    if lv.dungeon_number==0 and lv.key()==key:
        reported=agent.__dict__.setdefault('_late_water_fresh_log',set())
        for pt, bodies in lv.corpses_to_eat.items():
            for mon,turn in bodies.items():
                token=lv.key(),pt,mon,turn
                if b.time-turn<12 and token not in reported:
                    reported.add(token)
                    agent.log(f'LATE WATER observed kill area {pt}, nearby {MON.permonst(mon+nh.GLYPH_MON_OFF).mname}; bfs={agent.bfs()[pt]}, shop={lv.shop[pt]}, quiet={quest_kit._altar_quiet(agent,4)}, alignment={agent.global_logic.dive._align_est}, prayerfailed={agent.prayer_failed}, me={(b.y,b.x)}')
    if b.hunger_state>=Hunger.HUNGRY and quest_kit._altar_quiet(agent,4):
        meal=next((i for i in inv.items if i.shop_status==Item.NOT_SHOP and i.is_unambiguous()
                   and i.object.name in ('food ration','lembas wafer','cram ration','K-ration','C-ration')),None)
        if meal is not None:
            yield True
            agent.log(f'LATE WATER eating {meal.text!r} to preserve the next altar prayer')
            inv.eat(meal)
            return
    if not quest_kit._altar_quiet(agent,4):
        if b.hunger_state>=Hunger.WEAK:
            yield False
            return
        yield True
        if agent.wield_best_melee_weapon():return
        if not agent.fight2().until(agent,lambda:agent.blstats.time-b.time>=5 or agent.blstats.hitpoints<.7*b.max_hitpoints
                or agent.current_level().key()!=lv.key()).run(return_condition=True):
            agent._late_water_pause=b.time+3
        return
    if lv.dungeon_number==Level.QUEST and lv.level_number==1:
        portal=agent.global_logic.dive.quest_route
        if portal.home_portal is None:
            yield False
            return
        yield True
        portal.leaving_home=True
        portal._portal(portal.home_portal)
        return
    if lv.key()!=key:
        path=agent.exploration.get_path_to_level(*key)
        dis=agent.bfs()
        direction='<' if lv.dungeon_number==Level.QUEST or lv.level_number>key[1] else '>'
        stairs=[p for p in lv.get_stairs(up=direction=='<',down=direction=='>') if dis[p]>=0]
        if path and dis[path[0][0]]>=0:
            pos,_,direction=path[0]
        else:pos=min(stairs,key=lambda p:dis[p],default=None)
        yield True
        if pos is not None:
            if not take_step(agent,pos):agent.move(direction)
        elif not agent.exploration.explore1(0,kick_doors=False).until(agent,lambda:agent.blstats.time-b.time>=8
                or agent.current_level().key()!=lv.key()).run(return_condition=True):
            agent._late_water_pause=b.time+8
        return
    dis=agent.bfs()
    options=[p for p,al in lv.altars.items() if dis[p]>=0 and (al==agent.character.alignment or (key,p) not in blocked)]
    if not options:
        yield False
        return
    tile=min(options,key=lambda p:(lv.altars[p]!=agent.character.alignment,dis[p]))
    yield True
    if lv.altars[tile]==Character.UNKNOWN:
        if not take_step(agent,tile):agent.exploration.check_altar().run()
        return
    if lv.altars[tile]!=agent.character.alignment:
        if not late_offering._ordinary_conversion(agent,tile):
            first = getattr(agent, '_lamp_altar_watch', {}).get((key, tile))
            if first is not None and b.time - first > 320:
                agent.__dict__.setdefault('_late_priest_altars',set()).add((key,tile))
                agent.log(f'LATE WATER ended timed offering attempt at {tile}')
            else:
                agent._late_water_pause=b.time+8
        return
    if take_step(agent,tile):return
    agent._lamp_prayer_camp=key,tile,start+4200
    if not quest_kit.bless_water(agent).run(return_condition=True):
        if b.time>=getattr(agent,'_late_pray_report',0):
            agent._late_pray_report=b.time+100
            agent.log(f'LATE WATER at coaligned altar with raw water, last prayer {agent.last_prayer_turn}')
        agent.search(4)


@Strategy.wrap
def release_by_stairs(agent):
    b=agent.blstats
    lv=agent.current_level()
    origin=getattr(agent,'_late_water_bless_start',None)
    if origin is None or b.time-origin>1900 or lv.dungeon_number!=Level.DUNGEONS_OF_DOOM:
        yield False
        return
    spent=getattr(agent,'_spent_lamps',set())
    lamp=next((i for i in agent.inventory.items if i.shop_status==Item.NOT_SHOP and i.is_unambiguous()
               and i.object==quest_kit.MAGIC_LAMP and i.status==Item.BLESSED
               and agent.inventory.items.get_letter(i) not in spent),None)
    if lamp is None or b.hitpoints<.8*b.max_hitpoints or b.hunger_state>=Hunger.WEAK:
        yield False
        return
    if agent.character.prop.confusion or agent.character.prop.hallu or agent.character.prop.blind:
        yield False
        return
    if not quest_kit._quiet(agent,6):
        yield False
        return
    dis=agent.bfs()
    stairs=[p for p in lv.get_stairs(up=True) if 0<=dis[p]<=16 and not lv.shop[p]]
    target=min(stairs,key=lambda p:dis[p],default=None)
    if target is None:
        yield False
        return
    start=getattr(agent,'_late_refuge_start', b.time)
    if b.time-start>55:
        yield False
        return
    agent._late_refuge_start=start
    if (b.y,b.x)!=target:
        yield True
        if b.time==start:agent.log(f'LATE WATER moving to the known up staircase {target} before rubbing our blessed lamp')
        take_step(agent,target)
        return
    if (agent.inventory.engraving_below_me or '').lower()=='elbereth':
        yield True
        if not quest_kit.use_resources(agent).run(return_condition=True):
            agent.search(1)
        return
    if not agent.can_engrave():
        yield False
        return
    yield True
    if agent.engrave('Elbereth'):
        agent.log(f'LATE WATER stair inscription as seen: {agent.inventory.engraving_below_me!r}')
