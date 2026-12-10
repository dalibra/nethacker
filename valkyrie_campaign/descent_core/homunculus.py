"""Defend a young Valkyrie against sleep while a second opponent can close."""


def sleep_guard_action(agent, monsters):
    bl = agent.blstats
    character = agent.character
    # Valkyries gain intrinsic speed at XL7. Limit this tradeoff to the early fight.
    if character.role != character.VALKYRIE or bl.experience_level >= 7 or len(monsters) < 2:
        return None
    if not any(mon.mname == 'homunculus' and max(abs(y - bl.y), abs(x - bl.x)) == 1
               for _, y, x, mon, _ in monsters):
        return None
    nearby = [mon for _, y, x, mon, _ in monsters if max(abs(y - bl.y), abs(x - bl.x)) <= 2]
    if len(nearby) < 2:
        return None
    dive = agent.global_logic.dive
    if character.prop.blind or character.prop.hallu or character.prop.polymorph or agent.in_pit():
        return None
    if dive.shot_recently() or any(dive._ignores_elbereth(mon) or dive._melee_ignores_elbereth(mon)
                                  for mon in nearby):
        return None
    if agent.inventory.engraving_below_me.lower() == 'elbereth':
        return 'wait'
    if agent.can_engrave():
        return 'elbereth'
    return None
