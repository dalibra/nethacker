"""Reach the Valkyrie quest leader, retrieve the Bell and return through the portal."""

import numpy as np
from nle import nethack as nh
from nle.nethack import actions as A

from . import jf_log, objects as O, utils
from .character import Character
from .glyph import G, MON, SS
from .level import Level
from .strategy import Strategy

BELL = O.from_name("Bell of Opening")
BELL_GLYPH = nh.GLYPH_OBJ_OFF + O.objects.index(BELL)
ORB_GLYPH = nh.GLYPH_OBJ_OFF + O.objects.index(O.from_name("crystal ball"))


def quest_loot(item):
    text = (item.text or "").lower()
    if BELL in item.objs or "silver bell" in text:
        return "bell"
    if "orb of fate" in text:
        return "orb"
    return None


class ValkyrieQuest:
    def __init__(self, dive):
        self.dive = dive
        self.agent = dive.agent
        self.previous = None
        self.portal_pos = None
        self.home_portal = None
        self.checked_main_depths = set()
        self.assigned = False
        self.thanked = False
        self.rejected_until = 0
        self.rejections = 0
        self.chat_turn = None
        self.carry = set()
        self.surtur_pos = None
        self.surtur_died_here = None
        self.goal_level = None
        self.visited_piles = {}
        self.checked_death = set()
        self.observed_loot = {}
        self.ray_cooldown = 0
        self.sleep_retry = 0
        self.leaving_home = False
        self.next_loot_log = 0
        self.next_orb = 0
        self.blocked_return = None
        self.entered_turn = 0
        self.first_duel = None
        self.last_contact = 0
        self.duel_attacks = 0

    def observe(self):
        a = self.agent
        if a.character.role != Character.VALKYRIE:
            return
        level = a.current_level()
        key = level.key()
        pos = (a.blstats.y, a.blstats.x)
        time = a.blstats.time
        self.carry = {kind for item in a.inventory.items if (kind := quest_loot(item))}
        if key[0] == Level.DUNGEONS_OF_DOOM and a.blstats.experience_level >= 14:
            self.checked_main_depths.add(int(key[1]))
        if self.previous != key:
            self.entered_turn = time
            if key == (Level.QUEST, 1) and (self.previous is None or self.previous[0] != Level.QUEST):
                self.home_portal = pos
                if self.previous is not None and self.previous[0] == Level.DUNGEONS_OF_DOOM:
                    self.dive.portal_level = self.previous
            if key[0] == Level.DUNGEONS_OF_DOOM and self.previous == (Level.QUEST, 1):
                self.dive.portal_level = key
                self.portal_pos = pos
                if not self.leaving_home and not self.thanked and a.blstats.experience_level >= 14:
                    # quest.c expels an unqualified hero. Repeated bad-alignment interviews seal the portal.
                    self.rejections += 1
                    self.rejected_until = time + 1200 * 2 ** min(self.rejections, 5)
                    self.assigned = False
                self.chat_turn = None
                self.leaving_home = False
            if key[0] == Level.QUEST and key[1] > 1:
                self.assigned = True  # The down stair from Home only accepts an assigned hero.
            self.previous = key
        if key[0] != Level.QUEST:
            return
        if key[1] == 1:
            portal = np.argwhere(level.objects == SS.S_magic_portal)
            if portal.size:
                self.home_portal = tuple(portal[0])
            message = " ".join([a.message, *a.popup]).lower()
            if any(s in message for s in ("my sight is limited", "you must find the entrance", "defeat him and")):
                self.assigned = True
            if any(s in message for s in ("i have removed from", "you are its keeper", "keeper now")):
                self.thanked = True
        elif key[1] >= 5 and not a.character.prop.hallu:
            seen = np.argwhere(a.glyphs == MON.from_name("Lord Surtur"))
            if seen.size:
                self.surtur_pos = (key, tuple(seen[0]))
                self.last_contact = time
                self.goal_level = key
            if self.surtur_pos and self.surtur_pos[0] == key:
                text = " ".join([a.message, *a.popup]).lower()
                if any(s in text for s in ("you kill lord surtur", "lord surtur dies", "screams in agony")):
                    self.surtur_died_here = self.surtur_pos

    def duel_message(self, message):
        if self.surtur_pos is None or self.surtur_died_here:
            return
        text = message.lower()
        if any(phrase in text for phrase in ('you kill lord surtur', 'lord surtur dies', 'lord surtur is killed',
                                            'as lord surtur dies', 'lord surtur screams in agony')):
            self.surtur_died_here = self.surtur_pos
            self.agent.log(f'QUEST witnessed the death of Lord Surtur at {self.surtur_pos}')

    def wants_portal(self):
        a = self.agent
        items = a.last_observation['inv_strs'].tobytes().lower()
        if a.blstats.dungeon_number in (1, 6) and (b'silver bell' in items or b'bell of opening' in items):
            return False
        return (a.character.role == Character.VALKYRIE and a.blstats.experience_level >= 14
                and "bell" not in self.carry and a.blstats.time >= self.rejected_until
                and self._main_target() is not None)

    def _main_target(self):
        if self.dive.portal_level is not None:
            return self.dive.portal_level
        # A dig or a trap door may have skipped the whole level on the first trip down.
        # dungeon.def puts it six or seven levels below the Oracle (D5–9). do.c repeats
        # the Norn's message upon each main-dungeon arrival at the correct level.
        a = self.agent
        oracle = a.global_logic.oracle_level
        candidates = {oracle[1] + 6, oracle[1] + 7} if oracle is not None else set(range(11, 17))
        candidates -= self.checked_main_depths
        if candidates:
            depth = min(candidates, key=lambda d: (abs(d - a.blstats.depth), d))
            return (Level.DUNGEONS_OF_DOOM, depth)
        return None

    def _explore(self):
        a = self.agent
        steps = a.step_count
        key = a.current_level().key()
        self.dive.exploration(None).until(
            a, lambda: a.current_level().key() != key or a.step_count - steps >= 28,
        ).run()

    def _stairs(self, direction, first=None):
        a = self.agent
        level = a.current_level()
        group = G.STAIR_UP if direction == "<" else G.STAIR_DOWN
        stairs = set(zip(*utils.isin(level.objects, group).nonzero()))
        for pos, (dest, _) in level.stair_destination.items():
            if dest[0] == level.dungeon_number:
                if (dest[1] < level.level_number) == (direction == "<"):
                    stairs.add(pos)
            elif level.dungeon_number == Level.DUNGEONS_OF_DOOM:
                stairs.discard(pos)  # the main route does not descend the Mines branch
        if first is not None:
            stairs = {first}
        if stairs and self.dive._take_stairs(sorted(stairs), direction):
            return
        self._explore()

    def _portal(self, known):
        a = self.agent
        if known is None:
            self.dive.portal_sweep()
            return
        y, x = known
        pos = (a.blstats.y, a.blstats.x)
        if pos == known:
            dis = a.bfs()
            for yy, xx in a.neighbors(y, x, shuffle=False):
                if dis[yy, xx] == 1 and not a.monster_tracker.monster_mask[yy, xx]:
                    a.move(yy, xx)
                    return
            a.search()
        elif utils.adjacent(pos, known):
            self.dive.step_onto(y, x, "quest portal")
        else:
            dis = a.bfs()
            if any(dis[n] >= 0 for n in a.neighbors(y, x, shuffle=False)):
                a.go_to(y, x, stop_one_before=True, max_steps=8)
            else:
                self._explore()

    def _frontier_towards(self, target):
        """Reach an observed tile nearer the landmark; new line of sight extends the route."""
        a = self.agent
        dis = a.bfs()
        y, x = a.blstats.y, a.blstats.x
        ty, tx = target
        yy, xx = np.nonzero(dis > 0)
        if not len(yy):
            return False
        dist = np.maximum(abs(yy - ty), abs(xx - tx))
        dy = max(abs(y - ty), abs(x - tx))
        if dist.min() >= dy:
            return False
        i = np.lexsort((dis[yy, xx], abs(xx-tx) + abs(yy-ty), dist))[0]
        a.go_to(yy[i], xx[i], max_steps=8)
        return True

    def _home_xy(self, x, y):
        # Valkyrie.des sets the portal at (66,17); sp_lev may mirror either axis.
        if self.home_portal is None:
            return None
        py, px = self.home_portal
        if not (px < 20 or px > 60) or not (py < 6 or py > 14):
            return (10, 38) if (x, y) == (35, 10) else None
        return (py + (y - 17) * (1 if py > 10 else -1),
                px + (x - 66) * (1 if px > 40 else -1))

    def _visit_norn(self):
        a = self.agent
        pos = (a.blstats.y, a.blstats.x)
        visible = np.argwhere(a.glyphs == MON.from_name("Norn"))
        if visible.size and not a.character.prop.hallu:
            target = tuple(visible[0])
            if utils.adjacent(pos, target):
                self.chat_turn = a.blstats.time
                with a.atom_operation():
                    a.step(A.Command.CHAT)
                    if "direction" in a.message.lower():
                        a.direction(a.calc_direction(*pos, *target))
                        # Rejection transports the hero back to the main branch.
                        if a.current_level().key() == (Level.QUEST, 1):
                            if {"orb", "bell"} <= self.carry:
                                self.thanked = True
                            else:
                                self.assigned = True
                return
            dis = a.bfs()
            if any(dis[n] >= 0 for n in a.neighbors(*target, shuffle=False)):
                a.go_to(*target, stop_one_before=True, max_steps=8)
                return
        target = self._home_xy(35, 10)
        if target and self._frontier_towards(target):
            return
        self._explore()

    def _surtur_wand(self):
        a = self.agent
        if (a.current_level().dungeon_number != Level.QUEST or a.character.role != Character.VALKYRIE
                or a.character.prop.hallu or a.character.prop.blind or a.blstats.time < self.ray_cooldown):
            return None
        matches = np.argwhere(a.glyphs == MON.from_name("Lord Surtur"))
        if not matches.size:
            return None
        y, x = map(int, matches[0])
        target = (0, y, x)
        guard = a.global_logic.mino
        line = guard._line(target)
        if line is None:
            return None
        direction, distance, (dy, dx) = line
        if a.global_logic.known._line_hits_peaceful(dy, dx):
            return None
        # Terrain is checked only along the outgoing path. Lava does not stop rays.
        level = a.current_level()
        for i in range(1, distance):
            tile = int(level.objects[int(a.blstats.y) + i*dy, int(a.blstats.x) + i*dx])
            if tile in G.WALL or tile in G.DOOR_CLOSED:
                return None
        # Wished items may retain a randomized display name even after our own glyph
        # identification (e.g. an ornamental cope is this game's cloak of magic resistance).
        worn = {it.object.name for it in a.inventory.items if it.equipped and it.is_unambiguous()}
        reflect = bool(worn & {"silver dragon scale mail", "silver dragon scales", "shield of reflection", "amulet of reflection"})
        antimagic = bool(worn & {"gray dragon scale mail", "gray dragon scales", "cloak of magic resistance"})
        open_line = guard._free_run(dy, dx) >= 7
        death_safe = reflect or antimagic or open_line
        sleep_safe = reflect or open_line
        if death_safe:
            wand = guard._wand(('death',))[0]
            if wand is not None:
                return wand, direction
        if sleep_safe and a.blstats.time >= self.sleep_retry:
            wand = guard._wand(('sleep',))[0] or (guard._sleep_or_death() if death_safe else None)
            if wand is not None:
                return wand, direction
        # A force bolt also destroys a drawbridge when it hits the portcullis.
        from .quest_stronghold import OPEN, CLOSED
        bridges = set(map(tuple, np.argwhere(utils.isin(level.objects, OPEN, CLOSED))))
        near_bridge = bridges | {(y+oy, x+ox) for y, x in bridges for oy, ox in ((0,1),(0,-1),(1,0),(-1,0))}
        striking_safe = not any((a.blstats.y + i*dy, a.blstats.x + i*dx) in near_bridge for i in range(14))
        for name, safe in (('cold', True), ('lightning', reflect), ('magic missile', death_safe), ('striking', striking_safe)):
            if safe:
                wand = guard._wand((name,))[0]
                if wand is not None:
                    return wand, direction
        return None

    def _surtur_action(self):
        a = self.agent
        if a.current_level().dungeon_number != Level.QUEST or a.character.role != Character.VALKYRIE or a.character.prop.hallu:
            return None
        from .quest_stronghold import take_stair_guard
        step = take_stair_guard(self)
        if step is not None:
            return 'guard', step
        seen = np.argwhere(a.glyphs == MON.from_name('Lord Surtur'))
        if not len(seen):
            return None
        wand = self._surtur_wand()
        if wand is not None:
            return 'zap', wand
        pos = (a.blstats.y,a.blstats.x)
        target = tuple(seen[0])
        if not utils.adjacent(pos,target):
            return None
        held = a.inventory.items.main_hand
        if held is None or 'excalibur' not in (held.text or '').lower():
            sword = next((it for it in a.inventory.items if 'excalibur' in (it.text or '').lower()),None)
            if sword is not None and (not held or held.status != held.CURSED):
                return 'wield', sword
        return 'hit', target

    @Strategy.wrap
    def fight_surtur(self):
        a = self.agent
        act = self._surtur_action()
        if act is None:
            yield False
            return
        yield True
        for _ in range(32):
            kind, target = act
            if kind == 'guard':
                if getattr(self, 'stair_log', 0) <= a.blstats.time:
                    self.stair_log = a.blstats.time + 50
                    a.log(f'QUEST moving to the upstairs to deny Lord Surtur healing from {a.blstats.y, a.blstats.x}')
                a.move(*target)
                return
            if self.first_duel is None:
                self.first_duel = a.blstats.time
            if kind in ('zap', 'hit'):
                seen = np.argwhere(a.glyphs == MON.from_name('Lord Surtur'))
                if seen.size:
                    self.surtur_pos = (a.current_level().key(), tuple(map(int, seen[0])))
                    self.last_contact = a.blstats.time
                    self.duel_attacks += 1
            if kind == 'zap':
                wand, direction = target
                a.log(f'QUEST zap {wand.text} at Lord Surtur')
                self.ray_cooldown = a.blstats.time + 1
                if not wand.is_unambiguous() or wand.object.name == 'sleep':
                    self.sleep_retry = a.blstats.time + 9
                a.zap(wand,direction)
            elif kind == 'wield':
                a.inventory.wield(target)
            else:
                a.log('QUEST attacking adjacent Lord Surtur')
                a.melee_attack(*target)
            if self.duel_attacks < 4 or self.duel_attacks % 35 == 0:
                a.log(f'QUEST duel response {a.message!r}')
            act = self._surtur_action()
            if act is None:
                return

    def _goal_loot(self):
        a = self.agent
        level = a.current_level()
        pos = (a.blstats.y, a.blstats.x)
        take = [i for i in a.inventory.items_below_me if quest_loot(i)]
        if take:
            if self.dive.castle.levitating() and level.objects[pos] not in (SS.S_lava, SS.S_water, SS.S_pool):
                ring = next((it for it in a.inventory.items if it.equipped and it.is_unambiguous() and
                             it.object.name == 'levitation' and it.status != it.CURSED), None)
                if ring is not None:
                    self.dive.castle._remove_ring(ring)
                    return True
            a.inventory.pickup(take)
            return True
        key = level.key()
        for glyph, kind in ((BELL_GLYPH, 'bell'), (ORB_GLYPH, 'orb')):
            for y, x in zip(*(a.glyphs == glyph).nonzero()):
                self.observed_loot[key, (y, x)] = kind
        dis = a.bfs()
        death = self.surtur_died_here[1] if self.surtur_died_here and self.surtur_died_here[0] == key else None
        if jf_log.enabled() and level.level_number >= 5 and a.blstats.time >= self.next_loot_log:
            self.next_loot_log = a.blstats.time + 180
            state = None if death is None else (int(dis[death]), int(level.objects[death]), int(a.glyphs[death]))
            a.log(f"QUEST death {death} (distance, terrain, glyph) {state}; at {pos} reach={np.count_nonzero(dis>=0)} "
                  f"carry={self.carry} seen={self.observed_loot} floor={[i.text for i in a.inventory.items_below_me]}")
        # First inspect the nemesis's actual square. The artifact and the bell are often below his weapon or corpse.
        if death is not None and (key, death) not in self.checked_death:
            if pos == death:
                self.checked_death.add((key, death))
                a.log(f"QUEST inspected nemesis remains: {[i.text for i in a.inventory.items_below_me]}")
            elif self._approach_loot(death, dis):
                return True
        if (key, pos) in self.observed_loot:
            del self.observed_loot[key, pos]
        for (loc, target), kind in list(self.observed_loot.items()):
            if loc == key and kind not in self.carry and self._approach_loot(target, dis):
                return True
        if self.goal_level != key:
            return False
        if death is None and self.first_duel is not None:
            from . import quest_stronghold
            if quest_stronghold.pursue_retreat(self, dis):
                return True
        # A beam can kill the nemesis after he moves or picks up the Orb. Search nearby piles first.
        piles = (a.last_observation["specials"] & nh.MG_OBJPILE) != 0
        self.visited_piles[key, pos] = a.blstats.time
        reach = []
        for y, x in zip(*piles.nonzero()):
            when = self.visited_piles.get((key, (y, x)), -10000)
            if dis[y, x] > 0 and a.blstats.time - when > 500:
                by_death = max(abs(y-death[0]), abs(x-death[1])) if death else 0
                reach.append((when >= 0, by_death, dis[y, x], y, x))
        if reach:
            *_, y, x = min(reach)
            a.go_to(y, x, max_steps=8)
            return True
        return False

    def _approach_loot(self, target, dis):
        a = self.agent
        level = a.current_level()
        if dis[target] > 0:
            a.go_to(*target, max_steps=8)
            return True
        # Surtur can die carrying both treasures and a boulder. His other drops are then invisible
        # underneath it. Push or fracture that specific boulder, as for an obstructed staircase.
        if int(a.glyphs[target]) in G.BOULDER:
            pos = (int(a.blstats.y), int(a.blstats.x))
            target = tuple(map(int, target))
            if self.dive._stairs_blocked.get((level.key(), target), -1) <= a.blstats.time:
                if utils.adjacent(pos, target):
                    return self.dive._stair_boulder(pos, target)
                if any(dis[n] >= 0 for n in a.neighbors(*target, shuffle=False)):
                    a.go_to(*target, stop_one_before=True, max_steps=8)
                    return True
        if self.dive._stall_unblock([tuple(map(int, target))], "reach quest treasure"):
            return True
        # Lava remains impassable. Squeaky boards and fire traps can, however, be the only approaches
        # to Surtur's loot. A healthy hero can afford one fire-trap trigger (6-24 fire damage).
        safe = (level.objects == SS.S_squeaky_board)
        if a.blstats.hitpoints >= 50:
            safe |= level.objects == SS.S_fire_trap
        safe &= ~a.monster_tracker.monster_mask & ~utils.isin(a.glyphs, G.BOULDER)
        if not safe.any():
            return False
        through = a.bfs(open_mask=safe)
        if through[target] <= 0:
            return False
        y, x = a.blstats.y, a.blstats.x
        for ny, nx in a.path(y, x, *target, dis=through)[1:]:
            if dis[ny, nx] >= 0:
                a.move(ny, nx)
            elif safe[ny, nx] and not a.monster_tracker.monster_mask[ny, nx]:
                a.move(ny, nx)
            else:
                return False
            return True
        return False

    def _descend_by_scroll(self):
        """With the quest assigned, a second controlled level teleport can go straight to the nemesis."""
        from . import power_route
        a = self.agent
        level = a.current_level()
        if (not self.assigned or level.level_number not in (2, 3) or not power_route.tc_active(a)
                or a.character.prop.blind or a.character.prop.confusion or a.character.prop.stun
                or a.blstats.time < getattr(self, '_next_scroll_descent', 0)):
            return False
        from .item import flatten_items
        scroll = next((it for it in flatten_items(a.inventory.items) if '#questreturn' in (it.text or '').lower()), None)
        if scroll is None:
            return False
        self._next_scroll_descent = a.blstats.time + 100
        scroll = a.inventory.move_to_inventory(scroll)
        letter = a.inventory.items.get_letter(scroll)
        a.log('QUEST using the remaining cursed teleport scroll to reach Lord Surtur')
        a._quest_branch_destination = 6
        try:
            with a.atom_operation():
                a.step(A.Command.READ, iter(letter))
        finally:
            a._quest_branch_destination = None
        return True

    def _provisions_at_home(self):
        """Check the Norn's ordinary chest for portable supplies on the trip out."""
        a = self.agent
        if getattr(self, '_home_chest_finished', False) or int(a.blstats.hunger_state) >= 4:
            return False
        p = self._home_xy(36, 10) or getattr(self, '_home_chest_pos', None)
        if p is None:
            chest_glyph = nh.GLYPH_OBJ_OFF + O.objects.index(O.from_name('chest'))
            seen = np.argwhere(a.glyphs == chest_glyph)
            norn = np.argwhere(a.glyphs == MON.from_name('Norn'))
            if len(norn) == 1:
                p = next((tuple(tile) for tile in seen if utils.adjacent(tuple(norn[0]), tuple(tile))), None)
        if p is None or a.bfs()[p] < 0:
            return False
        self._home_chest_pos = p
        now = int(a.blstats.time)
        if not hasattr(self, '_home_chest_start'):
            self._home_chest_start = now
        if now - self._home_chest_start > 35:
            self._home_chest_finished = True
            return False
        if (a.blstats.y, a.blstats.x) != p:
            a.go_to(*p, max_steps=2)
            return True
        inv = a.inventory
        inv.get_items_below_me()
        chest = next((it for it in inv.items_below_me if it.is_unambiguous()
                      and it.object.name in ('chest', 'large box')), None)
        if chest is None or inv.items.free_slots() < 2:
            self._home_chest_finished = True
            return False
        inv.check_container_content(chest)
        if chest.content is not None and chest.content.locked:
            from . import castle_treasury
            state = getattr(self, '_home_chest_state', None)
            if state is None:
                state = self._home_chest_state = castle_treasury.TreasuryState(now, a.step_count)
            if state.done:
                self._home_chest_finished = True
                return False
            return castle_treasury._open(self.dive.castle, state, chest)
        self._home_chest_finished = True
        if chest.content is None:
            return False
        a.log(f'QUEST found supplies in the Norn chest: {[it.text for it in chest.content.items]}')
        supplies = [it for it in chest.content.items if it.category in (
            nh.FOOD_CLASS, nh.WAND_CLASS, nh.SCROLL_CLASS, nh.POTION_CLASS, nh.RING_CLASS, nh.AMULET_CLASS)
            and not it.is_corpse()]
        if not supplies:
            return False
        inv.use_container(chest, [], supplies[:inv.items.free_slots()])
        return True

    def _return_shortcut(self):
        a = self.agent
        level = a.current_level()
        key = level.key()
        if a.character.prop.polymorph or a.character.prop.stun or a.character.prop.confusion:
            return False
        orb = next((item for item in a.inventory.items if quest_loot(item) == 'orb'), None)
        if orb is None:
            return False
        # The Orb can only take us upwards or leave us in place from the goal level.
        # Higher up, keep a usable staircase and spend the Orb only if the route is blocked.
        if key != self.goal_level:
            stairs = [tuple(p) for p in np.argwhere(utils.isin(level.objects, G.STAIR_UP))]
            dis = a.bfs()
            if any(dis[p] >= 0 for p in stairs):
                self.blocked_return = None
                return False
            if self.blocked_return is None or self.blocked_return[0] != key:
                self.blocked_return = (key, a.blstats.time)
            elapsed = a.blstats.time - self.blocked_return[1]
            if elapsed < 30:
                return False
            if stairs and self._break_return_boulder(stairs, dis):
                return True
            if elapsed < 40:
                return False
        if a.blstats.time < self.next_orb:
            return False
        self.next_orb = a.blstats.time + 420
        self.blocked_return = None
        letter = a.inventory.items.get_letter(orb)

        a.log(f'QUEST invoking the Orb to return to the Norn from {key}')
        a._quest_branch_destination = 1
        try:
            with a.atom_operation():
                a.step(A.Command.INVOKE, iter(letter))
        finally:
            a._quest_branch_destination = None
        return True

    def _break_return_boulder(self, stairs, dis):
        a = self.agent
        tool = self.dive.digging_tool()
        if tool is None or a.character.prop.polymorph or a.blstats.time < self.dive._dig_blocked_until:
            return False
        pos = (a.blstats.y, a.blstats.x)
        boulders = utils.isin(a.glyphs, G.BOULDER)
        adjacent = [p for p in a.neighbors(*pos, shuffle=False) if boulders[p]]
        if not adjacent:
            return False
        through = a.bfs(open_mask=boulders)
        for stair in sorted(stairs, key=lambda p: through[p] if through[p] >= 0 else 10000):
            if through[stair] < 0:
                continue
            path = self.dive._stall_path(through, stair)
            if path and len(path) > 1 and path[1] in adjacent:
                self.dive._dig_at_boulder(tool, path[1])
                return True
        # A monster standing immediately beyond the boulder can hide the far approach.
        # Break out of a small pocket when it has a single adjacent boulder barrier.
        if len(adjacent) == 1 and np.count_nonzero(dis >= 0) <= 20:
            self.dive._dig_at_boulder(tool, adjacent[0])
            return True
        return False

    def plan(self):
        from . import jf_config
        if not jf_config.QUEST_KIT:
            return False
        a = self.agent
        level = a.current_level()
        key = level.key()
        if a.character.role != Character.VALKYRIE:
            return False
        if key[0] != Level.QUEST:
            if not self.wants_portal() or key[0] not in (Level.DUNGEONS_OF_DOOM, 1):
                return False
            self.dive._task("return to Valkyrie portal")
            target = self._main_target()
            if key == self.dive.portal_level:
                self._portal(self.portal_pos)
            else:
                path = a.exploration.get_path_to_level(*target) if target in a.levels else None
                if path:
                    landing, _, direction = path[0]
                    self._stairs(direction, landing)
                else:
                    self._stairs("<" if a.blstats.depth > target[1] else ">")
            return True

        if key[1] == 1:
            if self.thanked and {'bell', 'orb'} <= self.carry and self._provisions_at_home():
                return True
            if self.thanked or (not self.assigned and a.blstats.experience_level < 14):
                self.leaving_home = True
                self.dive._task("return through Valkyrie portal")
                self._portal(self.home_portal)
            elif not self.assigned or {"orb", "bell"} <= self.carry:
                self.dive._task("speak with the Norn")
                self._visit_norn()
            else:
                self.dive._task("descend from quest home")
                if utils.isin(level.objects, G.STAIR_DOWN).any():
                    self._stairs(">")
                else:
                    target = self._home_xy(18, 1)
                    if not target or not self._frontier_towards(target):
                        self._explore()
        elif {"orb", "bell"} <= self.carry:
            self.dive._task("return to the Norn")
            if not self._return_shortcut():
                self._stairs("<")
        elif self._descend_by_scroll():
            self.dive._task("teleport to Lord Surtur")
        elif self._goal_loot():
            self.dive._task("retrieve quest treasures")
        else:
            self.dive._task("reach Lord Surtur")
            from . import quest_stronghold
            if not quest_stronghold.advance(self):
                self._stairs(">")
        return True
