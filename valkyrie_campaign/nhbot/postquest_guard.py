"""Cast sleep down the congested Castle entrance while the silver shield is still worn."""
from . import quest_castle_stock
from .glyph import G

def has_reflecting_armor(agent):
    worn={i.object.name for i in agent.inventory.items if i.equipped and i.is_unambiguous()}
    return bool(worn & {'shield of reflection','amulet of reflection','silver dragon scale mail'})

def sleep_line(front):
    a=front.agent
    if (not front._open() or not quest_castle_stock.at_castle(a) or not has_reflecting_armor(a)
            or a.blstats.time<getattr(front,'_sleep_gate_retry',0)):
        return False
    wand=front._usable('sleep')
    if wand is None:return False
    near=[m for m in front._land_hostiles() if abs(m[1]-a.blstats.y)<=6 and abs(m[2]-a.blstats.x)<=6]
    if len(near)<3:return False
    guards=a.global_logic.mino
    options={}
    for _,y,x,mon,_ in near:
        if mon.mname in ('red naga','black dragon','sleeping'):continue
        line=guards._line((0,int(y),int(x)))
        if not line or a.global_logic.known._line_hits_peaceful(*line[2]):continue
        dy,dx=line[2]
        dist=max(abs(y-a.blstats.y),abs(x-a.blstats.x))
        if any(a.current_level().objects[a.blstats.y+k*dy,a.blstats.x+k*dx] in G.WALL
               or a.current_level().objects[a.blstats.y+k*dy,a.blstats.x+k*dx] in G.DOOR_CLOSED
               for k in range(1,dist)):continue
        options[line[0]]=options.get(line[0],0)+1
    if not options:return False
    direction,count=max(options.items(),key=lambda k:k[1])
    if count<2 and a.blstats.hitpoints>=.65*a.blstats.max_hitpoints:return False
    front._sleep_gate_retry=a.blstats.time+10
    a.zap(wand,direction)
    a.log(f'POSTQUEST put the Castle guards to sleep towards {direction}: {a.message[:190]!r}')
    return True

def cross_before_thaw(front):
    """Cross a temporary ice span while the west-side retreat would still be waiting for soldiers."""
    age=getattr(front,'_postquest_ice_time',None)
    if age is None or not front._open() or not quest_castle_stock.at_castle(front.agent):
        return False
    a=front.agent
    x,y=front._pos()
    if x>=27:
        front.phase='wand'
        front.hold_i=1
        front.hold_over=True
        return False
    if x<3 or y!=8 or a.character.prop.polymorph:
        return False
    if front._held():
        return front._held_escape()
    if x<6 and a.blstats.time-age>46:
        return False
    if a.blstats.hitpoints<.30*a.blstats.max_hitpoints and x>6 and front._near():
        if front._rest_inside():return True
        return front._walk_dir('w','off the exposed inner square to recover')
    if a.wield_best_melee_weapon():return True
    if x<=14:
        near=front._land_hostiles()
        in_line=[m for m in near if m[1]==a.blstats.y and 0<m[2]-a.blstats.x<=8]
        if in_line and front.tries['sleep at guard entrance']<3 and a.blstats.time>=getattr(front,'_passage_sleep',0):
            wand=front._usable('sleep')
            if wand and has_reflecting_armor(a) and not a.global_logic.known._line_hits_peaceful(0,1):
                front.tries['sleep at guard entrance']+=1
                front._passage_sleep=a.blstats.time+16
                a.zap(wand,'e')
                front._log(f'physical entry sleep towards {len(in_line)} guards: {a.message[:190]!r}')
                return True
    if x in (6,7,15,16,25):
        front._mile('reached'+str(x),f'physical entry at {(x,y)}')
    return front._walk_dir('e','over the temporary span and through the guard hall')
