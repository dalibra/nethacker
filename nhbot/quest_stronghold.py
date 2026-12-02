"""Find Surtur's hall from its visible drawbridges and use lasting levitation to cross lava."""

from nle import nethack as nh

from . import utils
from .glyph import G, SS


OPEN = (SS.S_hodbridge, SS.S_vodbridge)
CLOSED = (SS.S_hcdbridge, SS.S_vcdbridge)


def take_stair_guard(route):
    """Get within the healing radius of the upstairs after waking the covetous nemesis."""
    a = route.agent
    b = a.blstats
    if (route.first_duel is None or b.time - route.first_duel < 16 or b.time - route.last_contact > 300
            or route.surtur_died_here or {'bell', 'orb'} <= route.carry or a.character.prop.confusion
            or a.character.prop.blind or a.character.prop.stun):
        return None
    level = a.current_level()
    if not route.surtur_pos or route.surtur_pos[0] != level.key():
        return None
    pos = (int(b.y), int(b.x))
    stairs = set(level.get_stairs(up=True))
    stairs.update(p for p, (k, _) in level.stair_destination.items()
                  if k[0] == level.dungeon_number and k[1] < level.level_number)
    if not stairs:
        return None
    sy, sx = min(stairs, key=lambda p: abs(p[0]-b.y) + abs(p[1]-b.x))
    if (pos[0]-sy)**2 + (pos[1]-sx)**2 <= 16:
        return None
    dis = a.bfs()
    choices = []
    for y in range(max(0, sy-3), min(dis.shape[0], sy+4)):
        for x in range(max(0, sx-3), min(dis.shape[1], sx+4)):
            if dis[y, x] > 0 and not a.monster_tracker.monster_mask[y, x]:
                choices.append((dis[y, x], (y-sy)**2 + (x-sx)**2, (y, x)))
    if not choices:
        return None
    step = a.path(*pos, *min(choices)[2], dis=dis)[1]
    if a.monster_tracker.monster_mask[step]:
        return None
    return step


def pursue_retreat(route, dis):
    a = route.agent
    b = a.blstats
    if b.time - route.first_duel < 45 or b.time - route.last_contact < 2:
        return False
    key, last = route.surtur_pos
    level = a.current_level()
    if key != level.key():
        return False
    pos = (int(b.y), int(b.x))
    unseen = b.time - route.last_contact
    if unseen < 150:
        # A wounded covetous monster heals up to 8 HP per turn at its stair
        # only while the hero is farther than BOLT_LIM. Stand at that end of the fight.
        stairs = set(level.get_stairs(up=True))
        stairs.update(p for p, (k, _) in level.stair_destination.items() if k[0] == key[0] and k[1] < key[1])
        if not stairs:
            return False
        stair = min(stairs, key=lambda p: max(abs(p[0]-b.y), abs(p[1]-b.x)))
        if pos == stair:
            a.search(3)
            return True
        if dis[stair] >= 0 and not a.monster_tracker.monster_mask[stair]:
            a.go_to(*stair, max_steps=7)
            return True
        if utils.adjacent(pos, stair):
            a.search(2)
            return True
        if any(dis[n] >= 0 for n in a.neighbors(*stair, shuffle=False)):
            a.go_to(*stair, stop_one_before=True, max_steps=7)
            return True
    elif unseen < 550 and getattr(route, 'examined_contact', None) != (last, route.last_contact):
        if pos == last:
            route.examined_contact = (last, route.last_contact)
        elif route._approach_loot(last, dis):
            return True
    return False


def open_gate(route, gates, ground):
    a = route.agent
    b = a.blstats
    if b.time < getattr(route, 'zap_gate_retry', 0):
        return False
    wand = route.dive.front._usable('opening') or route.dive.front._usable('striking')
    if wand is None:
        return False
    level = a.current_level()
    h, w = level.objects.shape
    pos = (int(b.y), int(b.x))
    shots = []
    for gy, gx in gates:
        # Stand beyond the raised span so that dropping or destroying it is safe.
        outward = -1 if gy < h // 2 else 1
        for dx in (-1, 0, 1):
            for length in range(2, 6):
                y, x = int(gy + outward * length), int(gx + dx * length)
                if not (0 <= y < h and 0 <= x < w) or ground[y, x] < 0:
                    continue
                blocked = False
                for i in range(1, length):
                    p = (int(gy + outward * i), int(gx + dx * i))
                    if level.objects[p] in G.WALL | G.DOOR_CLOSED or a.monster_tracker.monster_mask[p]:
                        blocked = True
                        break
                if not blocked:
                    shots.append((int(ground[y, x]), length, (y, x), (int(gy), int(gx))))
    if not shots:
        return False
    _, _, firing, gate = min(shots)
    if pos != firing:
        a.go_to(*firing, max_steps=6)
        return True
    route.zap_gate_retry = b.time + 20
    a.log(f'QUEST opening the portcullis at {gate} from {firing} with {wand.text!r}')
    step_y = (gate[0] > pos[0]) - (gate[0] < pos[0])
    step_x = (gate[1] > pos[1]) - (gate[1] < pos[1])
    a.zap(wand, a.calc_direction(*pos, pos[0] + step_y, pos[1] + step_x))
    return True


def advance(route):
    a = route.agent
    level = a.current_level()
    b = a.blstats
    if level.level_number < 5 or b.time - route.entered_turn < 100 or a.character.prop.hallu:
        return False
    opened = list(zip(*utils.isin(level.objects, OPEN).nonzero()))
    closed = list(zip(*utils.isin(level.objects, CLOSED).nonzero()))
    if b.time >= getattr(route, 'gate_report', 0):
        route.gate_report = b.time + 700
        a.log(f'QUEST looking for the hall from {(int(b.y), int(b.x))}; observed open spans {opened}, portcullises {closed}')
    if not opened and not closed:
        return False
    # Val-goal has two axial spans. A closed span shows its underlying lava,
    # while its portcullis is visible one square closer to the centre.
    marker = opened[0] if opened else closed[0]
    y, x = map(int, marker)
    cy = y + (1 if y < level.objects.shape[0] // 2 else -1) * (6 if opened else 5)
    centre = (cy, x)
    key = level.key()
    target = centre
    if route.surtur_died_here and route.surtur_died_here[0] == key:
        target = route.surtur_died_here[1]
    elif route.surtur_pos and route.surtur_pos[0] == key:
        target = route.surtur_pos[1]

    pos = (int(b.y), int(b.x))
    lev = route.dive.castle.levitating()
    ring = next((it for it in a.inventory.items if it.category == nh.RING_CLASS and
                 it.is_unambiguous() and it.object.name == 'levitation' and it.status != it.CURSED), None)
    wet = utils.isin(level.objects, (SS.S_lava, SS.S_pool, SS.S_water))
    avoid = a.monster_tracker.monster_mask | utils.isin(a.glyphs, G.BOULDER)
    ground = a.bfs()
    if not opened and closed and open_gate(route, closed, ground):
        return True
    if lev and ring is not None and ring.equipped and not wet[pos] and not utils.isin(level.objects, G.TRAPS)[pos]:
        if pos == target or (ground[target] >= 0 and max(abs(pos[0]-cy), abs(pos[1]-x)) <= 3):
            a.log('QUEST landing on firm ground inside the stronghold')
            route.dive.castle._remove_ring(ring)
            return True
    if pos == target:
        return False
    modes = [(ground, False)]
    if lev or ring is not None:
        modes.append((a.bfs(open_mask=wet & ~avoid), True))
    choices = []
    for dis, floating in modes:
        options = []
        if dis[target] > 0:
            options.append((0, dis[target], target))
        elif dis[target] < 0:
            # Approach a landing on the inside of an observed open portcullis.
            # This exposes the next section even when the walls still block line of sight.
            for gy, gx in opened:
                inward = 1 if gy < cy else -1
                for steps in (3, 2, 1, 0):
                    p = (int(gy + inward * steps), int(gx))
                    if dis[p] > 0 and not avoid[p]:
                        options.append((5 - steps, dis[p], p))
                        break
            if not opened:
                for gy in (cy - 7, cy + 7):
                    p = (gy, x)
                    if (cy + (5 if gy > cy else -5), x) not in closed and dis[p] > 0:
                        options.append((8, dis[p], p))
        if not options:
            continue
        priority, distance, destination = min(options)
        choices.append((priority, int(floating), distance, destination, dis))
    for _, floating, _, destination, dis in sorted(choices, key=lambda choice: choice[:3]):
        if floating and not lev:
            if b.time < getattr(route, 'ring_retry', 0):
                continue
            route.ring_retry = b.time + 12
            a.log('QUEST equipping the levitation ring for a route across the moat')
            route.dive.castle._put_on_ring(ring)
            return True
        step = a.path(*pos, *destination, dis=dis)[1]
        if avoid[step] or (wet[step] and not lev):
            continue
        a.move(*step)
        return True
    return False
