"""Train with a sink's resident incubus. Everything here is visible to a player."""
from nle.nethack import actions as A
import numpy as np
from . import jf_config, utils
from .character import Character
from .glyph import Hunger, MON, SS
from .level import Level
from .strategy import Strategy


class QuestTraining:
    def __init__(self, agent):
        self.agent = agent
        self.attempts = {}
        self.spent = set()
        self.active = {}
        self.chat_after = 0
        self.last_chat = None
        self.pending_sink = None
        self.last_message_index = 0
        self.known_sinks = {}
        self.travel = {}
        self.survey_started = {}
        self.hunt = {}
        self.rest_until = 0
        self.sink_started = {}
        self.exhausted = set()

    def stay(self):
        if not jf_config.QUEST_KIT:
            return False
        a = self.agent
        if a.character.role != Character.VALKYRIE or a.blstats.experience_level >= 14:
            return False
        key = a.current_level().key()
        if self.active.get(key,0) > a.blstats.time:
            return True
        return any(p[0] == key and p not in self.spent and self.attempts.get(p,0) < 64
                   and a.blstats.time-start < 1000 for p,start in self.sink_started.items())

    @Strategy.wrap
    def hold_floor(self):
        a = self.agent
        if not self.stay() or a.blstats.hitpoints * 3 < a.blstats.max_hitpoints:
            yield False
            return
        yield True
        if a.global_logic.dive._rest_elbereth():
            return
        a.search(8)

    def survey(self):
        if not jf_config.QUEST_KIT:
            return False
        a = self.agent
        bl = a.blstats
        lv = a.current_level()
        if (a.character.role != Character.VALKYRIE or lv.dungeon_number != Level.DUNGEONS_OF_DOOM
                or bl.experience_level >= 14 or not 3 <= bl.depth <= 13
                or bl.hunger_state >= Hunger.HUNGRY or bl.hitpoints * 4 < 3 * bl.max_hitpoints):
            return False
        key = lv.key()
        if bl.time - self.survey_started.setdefault(key,bl.time) >= 280:
            return False
        steps = a.step_count
        strategy = a.global_logic.dive.exploration(0).until(
            a, lambda: a.current_level().key() != key or a.step_count - steps >= 30)
        return bool(strategy.run(return_condition=True))

    def _update(self):
        a = self.agent
        key = a.current_level().key()
        bl = a.blstats
        history = a._message_history
        start = max(len(history) - 30, self.last_message_index)
        self.last_message_index = len(history)
        msg = ' '.join([*history[start:], a.message or '']).lower()
        if self.pending_sink and self.pending_sink[0] == key and 'dish washer returns' in msg:
            self.spent.add(self.pending_sink)
            self.exhausted.discard(key)
            self.active[key] = bl.time + 1800
            self.pending_sink = None
            a.log('QUEST XP found the sink incubus')
        if self.last_chat and self.last_chat[0] == key:
            if 'severe headache' in msg:
                self.active.pop(key, None)
                self.exhausted.add(key)
                self.last_chat = None
                self.chat_after = bl.time + 50
                a.log('QUEST XP incubus is permanently tired')
            elif 'got a headache' in msg:
                self.chat_after = max(self.chat_after, bl.time + 10)
            elif any(s in msg for s in ('time stands still', 'educational experience', 'on the house',
                                        'for services rendered')):
                self.active[key] = bl.time + 1500
                self.chat_after = max(self.chat_after, bl.time + 8)

    @Strategy.wrap
    def train(self):
        if not jf_config.QUEST_KIT:
            yield False
            return
        first = self._one().strategy()
        if not next(first):
            yield False
            return
        yield True
        # Keep control between kicks and visits. Resuming a half-completed dig or a downward
        # stairs route for one action can strand the trainer on the floor above.
        try:
            next(first)
        except StopIteration:
            pass
        for _ in range(40):
            steps = self.agent.step_count
            if not self._one().run(return_condition=True) or self.agent.step_count == steps:
                return

    @Strategy.wrap
    def _one(self):
        a = self.agent
        bl = a.blstats
        if a.character.role != Character.VALKYRIE or bl.experience_level >= 14:
            yield False
            return
        self._update()
        lv = a.current_level()
        key = lv.key()
        if key[0] == Level.DUNGEONS_OF_DOOM:
            for p in np.argwhere(a.glyphs == SS.S_sink):
                waypoint = (key,tuple(map(int,p)))
                if waypoint not in self.known_sinks:
                    a.log(f'QUEST XP observed a sink on {key} at {waypoint[1]}')
                    self.known_sinks[waypoint] = bl.time
        prop = a.character.prop
        if (lv.dungeon_number != Level.DUNGEONS_OF_DOOM or bl.depth > 18 or prop.hallu or prop.blind
                or prop.polymorph or prop.confusion or prop.stun or bl.hunger_state >= Hunger.HUNGRY):
            yield False
            return
        pos = (bl.y, bl.x)
        # A lawful female dwarf's sink always supplies the opposite-sex monster (dokick.c).
        # Draining on a bad encounter is resisted while actually wielding Excalibur.
        wielded = a.inventory.items.main_hand
        drain_safe = wielded and 'excalibur' in wielded.text.lower()
        engaged = self.active.get(key, 0) > bl.time
        if bl.experience_level < 5 or (bl.hitpoints < 36 and not engaged) or (not drain_safe and bl.experience_level < 7):
            yield False
            return
        seen = np.argwhere(a.glyphs == MON.from_name('incubus'))
        warded = (a.inventory.engraving_below_me or '').lower() == 'elbereth'
        others = [m for m in a.get_visible_monsters()
                  if m[3].mname != 'incubus' and max(abs(m[1]-pos[0]), abs(m[2]-pos[1])) <= 4
                  and not (m[3].mname == 'black pudding' and warded)]
        if others:
            yield False
            return
        if self.active.get(key,0) > bl.time and bl.time < self.rest_until:
            yield True
            # It still has two claw attacks while its special attack recharges (up to 100 turns).
            # Elbereth lets the hero recover without attacking the only renewable source of levels.
            if a.global_logic.dive._rest_elbereth():
                return
            if seen.size and (a.inventory.engraving_below_me or '').lower() != 'elbereth':
                y,x = tuple(seen[0])
                dis = a.bfs()
                options = [p for p in a.neighbors(*pos,shuffle=False) if dis[p] == 1]
                if options:
                    a.move(*max(options,key=lambda p: max(abs(p[0]-y), abs(p[1]-x))))
                    return
            a.search(16)
            return
        if bl.hitpoints * 2 < bl.max_hitpoints:
            yield False
            return
        dis = None
        if seen.size and key not in self.exhausted:
            target = min(map(tuple,seen), key=lambda p: max(abs(p[0]-pos[0]),abs(p[1]-pos[1])))
            if self.last_chat and self.last_chat[0] == key and not self.active.get(key):
                yield False
                return
            if bl.time < self.chat_after:
                # Keep an exhausted demon alive long enough to recover. On its own it can only claw us.
                if self.active.get(key, 0) > bl.time and utils.adjacent(pos,target):
                    yield True
                    a.search(3)
                    return
                yield False
                return
            if utils.adjacent(pos,target):
                yield True
                self.active[key] = bl.time + 1500
                self.last_chat = (key, bl.time)
                self.chat_after = bl.time + 1
                a.log(f'QUEST XP talks to incubus at XL {bl.experience_level}')
                with a.atom_operation():
                    a.step(A.Command.CHAT)
                    if 'direction' in a.message.lower():
                        a.direction(a.calc_direction(*pos,*target))
                msg = a.message.lower()
                if 'you seem to have enjoyed it more' in msg or 'got a headache' in msg:
                    self.rest_until = bl.time + 105
                a.log(f'QUEST XP interview: {a.message!r}')
                return
            dis = a.bfs()
            if any(dis[n] >= 0 for n in a.neighbors(*target,shuffle=False)):
                yield True
                a.go_to(*target,stop_one_before=True,max_steps=4)
                return
        if self.active.get(key, 0) > bl.time:
            yield True
            # The monster teleports to any square on this floor. It may be trapped behind a door,
            # or on the other side of an Elbereth engraving. Patrol while it recovers.
            start = a.step_count
            scout = a.global_logic.dive.exploration(0).until(a,lambda:
                a.step_count-start >= 22 or (a.glyphs == MON.from_name('incubus')).any())
            if scout.run(return_condition=True):
                return
            dis = a.bfs()
            ys,xs = np.nonzero(dis > 2)
            if len(ys):
                region = (key, int(pos[0])//3, int(pos[1])//3)
                self.hunt[region] = bl.time
                choices = [(self.hunt.get((key,int(y)//3,int(x)//3),-100000),int(dis[y,x]),int(y),int(x))
                           for y,x in zip(ys,xs) if (int(y)//3,int(x)//3) != region[1:]]
                if choices:
                    _,_,y,x = min(choices)
                    a.go_to(y,x,max_steps=6)
                    return
            a.search(8)
            return
        sinks = [p for k,p in self.known_sinks
                 if k == key and (k,p) not in self.spent and self.attempts.get((k,p),0) < 64]
        if not sinks:
            # A sink first seen at XL1 is still there once we've acquired the sword or enough HP.
            remembered = sorted({k for k, p in self.known_sinks
                                 if k != key and (k,p) not in self.spent and self.attempts.get((k,p),0) < 64},
                                key=lambda k: abs(k[1] - bl.depth))
            for dest in remembered:
                if bl.time - self.travel.setdefault((key,dest), bl.time) > 1200:
                    continue
                path = a.exploration.get_path_to_level(*dest)
                if path:
                    landing, _, direction = path[0]
                    yield True
                    if not a.global_logic.dive._take_stairs([landing],direction):
                        self.travel[key,dest] = -10000
                    return
        if not sinks or bl.time < a._no_kick_until or a.global_logic.dive.castle.levitating():
            yield False
            return
        dis = a.bfs() if dis is None else dis
        options = [(min((dis[n] for n in a.neighbors(*p,shuffle=False) if dis[n]>=0), default=1000),p) for p in sinks]
        near,target = min(options)
        if near >= 1000:
            yield False
            return
        yield True
        if not utils.adjacent(pos,target) or pos == target:
            if pos == target:
                n = next((n for n in a.neighbors(*target,shuffle=False) if dis[n]==1),None)
                if n is not None:
                    a.move(*n)
                else:
                    a.search()
            else:
                a.go_to(*target,stop_one_before=True,max_steps=6)
            return
        waypoint = (key,target)
        self.pending_sink = waypoint
        self.sink_started.setdefault(waypoint,bl.time)
        if not warded and a.global_logic.dive._rest_elbereth():
            return
        self.attempts[waypoint] = self.attempts.get(waypoint,0)+1
        if self.attempts[waypoint] == 1:
            a.log(f'QUEST XP trying the sink at {target} at XL {bl.experience_level}')
        a.kick(*target)
        if self.attempts[waypoint] in (1,8,16,32,64) or 'washer' in a.message.lower() or 'pudding' in a.message.lower():
            a.log(f'QUEST XP sink kick {self.attempts[waypoint]}: {a.message!r}')
