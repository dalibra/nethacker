"""Take a well-armored early lamp recipient to Sokoban's food and reflection prize."""

from . import jf_config
from .glyph import Hunger
from .level import Level


def active(dive):
    budget = jf_config.QUEST_LAMP_TOUR
    if not budget:
        return False
    agent = dive.agent
    if not getattr(agent, '_quest_early_lamp', False) or getattr(agent, '_lamp_tour_done', False):
        return False
    from .global_logic import Milestone
    gl = agent.global_logic
    bl = agent.blstats
    start = getattr(agent, '_lamp_tour_start', None)
    if start is None:
        suit = agent.inventory.items.suit
        if (bl.depth > 13 or bl.experience_level >= 12 or suit is None or not suit.is_unambiguous()
                or 'dragon scale mail' not in suit.object.name):
            return False
        agent._lamp_tour_start = start = bl.time
        gl.milestone = Milestone.FIND_SOKOBAN
        agent.log('QUEST LAMP going to Sokoban after equipping dragon scale mail')
    finished = gl.milestone not in (Milestone.FIND_SOKOBAN, Milestone.SOLVE_SOKOBAN)
    if (finished or bl.time - start > budget or bl.dungeon_number in (1, Level.QUEST)
            or (agent.prayer_failed and bl.hunger_state >= Hunger.WEAK and not agent.edible_carried_food())):
        agent._lamp_tour_done = True
        gl.milestone = Milestone.BE_ON_FIRST_LEVEL
        agent.log(f'QUEST LAMP ending the Sokoban trip at XL{bl.experience_level} on {agent.current_level().key()}')
        return False
    return True


def advance(dive):
    if not active(dive):
        return False
    agent = dive.agent
    start = agent.step_count
    agent.global_logic.tour_strategy().until(agent, lambda: agent.step_count - start >= 35
                                            or not active(dive)).run()
    if agent.step_count == start:
        agent.search()
    return True
