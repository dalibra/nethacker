"""Find Excalibur for a carried wraith scroll before committing to the deep dungeon."""

from . import jf_config
from .glyph import Hunger
from .level import Level
from .quest_wraith import training_scroll


def training(agent):
    if not jf_config.QUEST_WRAITH_PREP:
        return False
    bl = agent.blstats
    if (not getattr(agent, '_quest_xp_scroll_wished', False) or not 5 <= bl.experience_level < 14
            or bl.dungeon_number != Level.DUNGEONS_OF_DOOM or bl.depth > 13
            or bl.hunger_state >= Hunger.WEAK or agent.character.prop.polymorph):
        return False
    return (any(training_scroll(it) for it in agent.inventory.items)
            and agent.global_logic.dive.excalibur_candidate() is not None)


def needed(dive):
    agent = dive.agent
    if not training(agent):
        return False
    entries = getattr(agent, '_quest_fountain_entries', {})
    return agent.blstats.time - entries.get(agent.current_level().key(), agent.blstats.time) < 500


def survey(dive):
    if not needed(dive):
        return False
    agent = dive.agent
    level = agent.current_level()
    key = level.key()
    entries = agent.__dict__.setdefault('_quest_fountain_entries', {})
    if key not in entries:
        entries[key] = agent.blstats.time
        agent.log(f'QUEST XP searching for a fountain for the wraith scroll at {key}')
    if dive.prep_fountain_dip(training=True):
        return True
    step = agent.step_count
    dive.exploration(0).until(agent, lambda: agent.current_level().key() != key or agent.step_count - step >= 22).run()
    if step == agent.step_count:
        entries[key] -= 500
        return False
    return True
