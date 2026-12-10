"""Return with the pick saved in its sack during the Sanctum fight."""
from .temple_pilgrimage import TemplePilgrimage


class ProtectedPilgrimage(TemplePilgrimage):
    # The ordinary source uses loose food in Gehennom before moving through
    # the long open levels above the Wizard's tower.
    return_policies = {
        2: (0, 'amulet_exit_policy', 'amulet_exit'),
        3: (1, 'recover_tool_policy', 'recover_tool'),
        4: (3, 'forage_policy', 'forage'),
        5: (5, 'keep_food_policy', 'keep_food'),
        6: (8, 'return_maze_policy', 'return_path'),
        7: (10, 'return_maze_policy', 'return_path'),
        8: (11, 'upper_maze_policy', 'upper_maze'),
        9: (13, 'stone_defense_policy', 'stone_defense'),
    }

    def before(self, initial, obs):
        if self.stage < 2:
            return super().before(initial, obs)
        if self.stage not in self.return_policies or self.history.entry is None:
            return
        b = obs['blstats']
        level = tuple(map(int,b[23:25]))
        if level[0] != self.sanctum[0] or b'amulet of yendor' not in obs['inv_strs'].tobytes().lower():
            return
        distance, wrapper, package = self.return_policies[self.stage]
        if self.sanctum[1] - level[1] != distance:
            return
        if self.stage == 8:
            if int(b[10]) < int(b[11]) or self.history.previous[0] == level:
                return
        self.return_to_stairs(initial, obs, level, wrapper, package)
