"""NetHackers lamp_core integration for the observation-driven endgame policy."""

from .strategy import Strategy


@Strategy.wrap
def strategy(agent):
    from . import jf_config
    if not jf_config.QUEST_KIT:
        yield False
        return
    controller = agent.global_logic.endgame
    obs = agent._observation
    intent = controller.plan(obs, agent.current_level().objects, agent.bfs)
    if intent is None:
        if not hasattr(controller, "world_goals"):
            from .world_goals import WorldGoals

            controller.world_goals = WorldGoals()
        intent = controller.world_goals.intent(agent)
    if intent is None:
        yield False
        return
    if intent.verb in {
        "walk",
        "explore",
        "attach",
        "light",
        "ring",
        "read",
    } and agent.global_logic.dive._near_hostiles(radius=1):
        # Reading takes an uninterrupted turn. Let the usual combat policy clear the square first.
        yield False
        return
    yield True
    if intent.verb == "explore":
        initial_step = agent.step_count
        agent.exploration.explore1(None, check_altar_alignment=False).until(
            agent, lambda: agent.step_count >= initial_step + 8
        ).run()
        return
    if intent.verb == "walk":
        try:
            agent.go_to(*intent.point, max_steps=1)
        finally:
            # A step blocked by an object/door/monster can otherwise monopolize the priority queue.
            if (obs["blstats"][:2] == agent._observation["blstats"][:2]).all():
                from .endgame import position

                key = position(obs), intent
                controller.failed[key] = int(obs["blstats"][20]) + 3
        return

    def send(key):
        agent.step(key)
        return " ".join([agent.message, *agent.popup])

    with agent.atom_operation():
        agent._endgame_dialogue = True
        try:
            controller.perform(intent, lambda: agent._observation, send)
        finally:
            agent._endgame_dialogue = False
