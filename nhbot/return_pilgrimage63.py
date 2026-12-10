"""Switch return tactics at observed landmarks, beginning with the fight outside Orcus-town."""
from nle import nethack as nh
import numpy as np
from .protected_pilgrimage import ProtectedPilgrimage

PETRIFIERS = tuple(i for i in range(nh.NUMMONS) if nh.permonst(i).mname.lower() in ('cockatrice', 'chickatrice'))


class HomePilgrimage(ProtectedPilgrimage):
    air_relay = True
    fire_crossing = True
    water_exit = True

    def __init__(self):
        super().__init__()
        self.orcus_petrified = False
        self.castle_floor = None
        self.bumped_in_wind = False

    def before(self, initial, obs):
        level = tuple(map(int, obs['blstats'][23:25]))
        msg = bytes(obs['message']).split(b'\0',1)[0].lower()
        if b'orcus turns to stone' in msg:
            self.orcus_petrified = True
        if self.stage < 10:
            return super().before(initial, obs)
        gear = obs['inv_strs'].tobytes().lower()
        if b'amulet of yendor' not in gear:
            return
        hp, maximum = map(int,obs['blstats'][10:12])
        if self.stage == 10:
            if self.orcus_petrified and b'a voice booms out' in msg:
                self.return_to_stairs(initial, obs, level, 'vlad_remedy_policy','vlad_remedy')
            return
        if self.stage == 11:
            if level==(1,6) and hp==maximum:
                self.return_to_stairs(initial, obs, level,'demon_travel_policy','demon_travel')
            return
        if self.stage == 12:
            if level==(1,1):
                self.return_to_stairs(initial,obs,level,'valley_travel_policy','valley_travel')
            return
        if self.stage == 13:
            if level[0]==0 and self.history.previous[0] != level and 4*hp>=3*maximum:
                self.castle_floor=level[1]
                self.return_to_stairs(initial,obs,level,'return_maze_policy','return_path')
            return
        if self.stage == 21 and level[0] == 0:
            x, y = map(int, obs['blstats'][:2])
            local = obs['glyphs'][max(0, y-9):y+10, max(0, x-9):x+10]
            gloves = any(b'being worn' in bytes(s) and (b'gloves' in bytes(s) or b'gauntlets' in bytes(s)) for s in obs['inv_strs'])
            if gloves and not int(obs['blstats'][25]) & nh.BL_MASK_HALLU and np.isin(local, PETRIFIERS).any():
                self.return_to_stairs(initial, obs, level, 'fresh_bird_policy', 'fresh_bird')
            elif level[1] == 1:
                self.return_to_stairs(initial, obs, level, 'surface_corridors_policy', 'surface_corridors')
                self.stage = 23
            return
        if self.stage == 22 and level == (0, 1):
            self.return_to_stairs(initial, obs, level, 'surface_corridors_policy', 'surface_corridors')
            return
        if self.stage in (22, 23) and int(obs['blstats'][12]) < 0:
            self.return_to_stairs(initial, obs, level, 'elemental_search_policy', 'elemental_search')
            self.stage = 24
            return
        if self.air_relay and level == (7, 4):
            x = int(obs['blstats'][0])
            if self.stage == 24:
                was_blocked = self.bumped_in_wind
                self.bumped_in_wind = b'bumping into it' in msg
                if was_blocked and msg.count(b'it hits!') >= 2 and hp*10 >= maximum*9:
                    self.return_to_stairs(initial, obs, level, 'blind_wind_policy', 'blind_wind')
            elif self.stage == 25 and x >= 63 and hp*100 >= maximum*44 and b'float in the opposite direction' in msg:
                self.return_to_stairs(initial, obs, level, 'air_recovery_policy', 'air_recovery')
            elif self.stage == 26 and hp*3 >= maximum*2:
                self.return_to_stairs(initial, obs, level, 'east_bearing_policy', 'east_bearing')
            elif self.stage == 27 and x >= 73 and b'gold piece misses the jabberwock' in msg:
                self.return_to_stairs(initial, obs, level, 'air_edge_policy', 'air_edge')
            return
        if self.fire_crossing and self.stage == 28 and level == (7, 3):
            self.return_to_stairs(initial, obs, level, 'fire_crossing_policy', 'fire_crossing')
            return
        if self.water_exit and self.stage == 29 and level == (7, 2) and b'find a magic portal' in msg:
            self.return_to_stairs(initial, obs, level, 'water_exit_policy', 'water_exit')
            return
        route={14:(2,'hover_corridors'),15:(3,'hover_corridors'),16:(5,'flee_corridors'),17:(6,'return_path'),18:(7,'mixed_corridors'),19:(10,'sweep_corridors'),20:(15,'return_path')}
        if self.stage in route and level[0]==0:
            diff,package=route[self.stage]
            if self.castle_floor-level[1]==diff:
                wrapper='return_maze_policy' if package=='return_path' else package+'_policy'
                self.return_to_stairs(initial,obs,level,wrapper,package)
