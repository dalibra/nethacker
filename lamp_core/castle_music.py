"""Solve the Castle drawbridge's five-note lock using the audible gears and tumblers."""

from functools import lru_cache
from itertools import product
import re

import numpy as np
import nle.nethack as nh
from nle.nethack import actions as A

PITCHES = 'ABCDEFG'
MUSICAL = frozenset(('wooden flute', 'magic flute', 'tooled horn', 'frost horn', 'fire horn',
                     'wooden harp', 'magic harp', 'bugle'))
FIRST_TUNE = 'AABCD'
PLAY_SPOTS = ((4, 7), (4, 9), (4, 8))


@lru_cache(maxsize=1)
def _tunes():
    notes = np.asarray(list(product(range(7), repeat=5)), dtype=np.int8)
    counts = np.stack([(notes == i).sum(axis=1) for i in range(7)], axis=1).astype(np.int8)
    return notes, counts


def _responses(remaining, guess):
    """Encode each reply as six times the exact positions plus the misplaced pitches."""
    notes, counts = _tunes()
    gears = np.count_nonzero(notes[remaining] == notes[guess], axis=1)
    total = np.minimum(counts[remaining], counts[guess]).sum(axis=1)
    return 5 * gears + total


class TuneLock:
    def __init__(self):
        self.remaining = np.arange(7 ** 5)
        self.guess = sum(PITCHES.index(c) * 7 ** (4 - i) for i, c in enumerate(FIRST_TUNE))
        self.turns = 0

    def phrase(self):
        return ''.join(PITCHES[i] for i in _tunes()[0][self.guess])

    def listen(self, gears, tumblers):
        self.remaining = self.remaining[_responses(self.remaining, self.guess) == 6 * gears + tumblers]
        if not self.remaining.size:
            return False
        # Choose a consistent tune that leaves few candidates on average. The fixed sample bounds CPU time.
        proposals = self.remaining[np.linspace(0, self.remaining.size - 1, min(40, self.remaining.size),
                                               dtype=np.int32)]
        def expected(guess):
            sizes = np.bincount(_responses(self.remaining, guess), minlength=31)
            return sizes @ sizes
        self.guess = min(proposals, key=expected)
        return True


def instrument(front):
    prop = front.agent.character.prop
    if prop.confusion or prop.hallu or prop.stun or front.tries['music_failed'] or \
            front.agent.blstats.prop_mask & nh.BL_MASK_DEAF:
        return None
    for item in front.agent.inventory.items:
        if item.shop_status or not item.objs:
            continue
        names = {obj.name for obj in item.objs}
        if names <= MUSICAL:
            return item
        # A horn of plenty does not offer a tune. Try each unknown horn appearance only once.
        if names <= MUSICAL | {'horn of plenty'} and names & MUSICAL and item.glyphs and \
                item.glyphs[0] not in getattr(front, '_nonmusical_horns', ()):
            return item
    return None


def _play(front, item, phrase):
    agent = front.agent
    letter = agent.inventory.items.get_letter(item)
    played = False

    def keys():
        nonlocal played
        if 'What do you want to use or apply?' not in agent.single_message:
            return
        yield letter
        if 'Improvise?' not in agent.single_message:
            return
        yield 'n'
        if 'Play the passtune?' in agent.single_message:
            played = True
            yield 'y'
        elif 'What tune are you playing?' in agent.single_message:
            played = True
            yield from phrase
            yield A.MiscAction.MORE

    with agent.atom_operation():
        agent.step(A.Command.APPLY, keys())
    return played, agent.message or ''


def hold_square(front):
    """The dwarf may already have dug through the assumed choke. Count its actual accessible neighbors."""
    from .castle_front import MOUTH
    from .glyph import G
    here = front._pos()
    best = None
    for x in range(-7, 0):
        for y in range(2, 16):
            p = (x, y)
            if not front._walkable(p) or front._boulder(p) or front._sym(p) in G.TRAPS:
                continue
            neighbors = sum(front._walkable((x + dx, y + dy)) for dx, dy in product((-1, 0, 1), repeat=2)
                            if dx or dy)
            if not 1 <= neighbors <= 3:
                continue
            path = front._path(here, p)
            if (not path and here != p) or (path and len(path) > 16):
                continue
            quality = (neighbors, len(path or ()), abs(x - MOUTH[0]) + abs(y - MOUTH[1]), p)
            if best is None or quality < best:
                best = quality
    if best is not None:
        front._log(f'holding {best[-1]} with {best[0]} walkable neighbors')
        return best[-1]
    return None


def disrupt_guards(front):
    """Try a harp's charm or a flute's sleep when an actual Castle guard is in its range."""
    from .castle_front import PORTCULLIS, SPAN, to_map
    agent = front.agent
    prop = agent.character.prop
    if prop.stun or prop.confusion or prop.hallu:
        return False
    now = int(agent.blstats.time)
    if now - getattr(front, '_last_defensive_music', -100) < 4:
        return False
    hero = agent.blstats
    enemies = []
    for m in agent.get_visible_monsters():
        if nh.glyph_is_pet(int(m[4])) or agent.monster_tracker.peaceful_monster_mask[m[1], m[2]]:
            continue
        dist = (int(m[1]) - hero.y) ** 2 + (int(m[2]) - hero.x) ** 2
        target = to_map(m[1], m[2])
        if front._pos() in PLAY_SPOTS and front._open() and target in (SPAN, PORTCULLIS):
            continue
        name = getattr(m[3], 'mname', '')
        if dist <= 25 and name not in ('giant eel', 'electric eel', 'kraken', 'shark', 'piranha'):
            enemies.append((dist, name))
    if not enemies:
        return False
    from . import opp_items
    for kind, radius in (('harp', (hero.experience_level - 1) // 3 + 1),
                         ('flute', hero.experience_level * 5 - 1)):
        in_range = [(d, name) for d, name in enemies if d <= radius]
        if not any(name in ('minotaur', 'soldier', 'lieutenant', 'sergeant', 'captain') or d <= 2
                   for d, name in in_range):
            continue
        for item in agent.inventory.items:
            if item.shop_status or not item.glyphs or not any(obj.name == 'magic ' + kind for obj in item.objs):
                continue
            glyph = item.glyphs[0]
            if front.tries[('defensive music', glyph)] >= 12:
                continue
            front._last_defensive_music = now
            front.tries[('defensive music', glyph)] += 1
            response = opp_items.play(agent, item, 'e')['msg']
            magic = 'very attractive music' in response or 'very soothing vibrations' in response or \
                    'produce soft music' in response
            if not magic:
                front.tries[('defensive music', glyph)] = 12
            front._log(f'improvised on {item.text!r} with {len(in_range)} hostiles in range: {response[-160:]!r}')
            return True
    return False


def gate_watch(front):
    """An intact bridge can repeatedly shut on its occupants. Never operate it under the hero or a pet."""
    from .castle_front import MAX_LURES, PORTCULLIS, SPAN, to_bot, to_map
    if not hasattr(front, '_music_lock') or getattr(front, '_gate_watch_done', False) or 'open' not in front.logged:
        return False
    agent = front.agent
    pos = front._pos()
    across = getattr(front, '_crossing_gate', False)
    if across and pos != (7, 8):
        if pos[0] >= 7:
            front._gate_watch_done = True
            front.hold_over = True
            front.lures = MAX_LURES
            return False
        if front.tries['gate crossing'] < 16:
            front.tries['gate crossing'] += 1
            return front._go((7, 8), 'across the cleared bridge with the guards behind us')
        front._gate_watch_done = True
        return False
    if pos not in PLAY_SPOTS and not across:
        return False
    if across:
        front._mile('entered', 'past the cleared drawbridge')
        front.hold_over = True
        front.lures = MAX_LURES
        if not front._engraved() and front._can_write() and front.tries['inner gate engraving'] < 2:
            front.tries['inner gate engraving'] += 1
            agent.engrave('Elbereth')
            return True
    gate_closed = getattr(front, '_gate_closed', False)
    tool = instrument(front)
    if tool is None:
        return False
    occupied = [int(agent.glyphs[to_bot(*p)]) for p in (SPAN, PORTCULLIS)]
    harmless = any(nh.glyph_is_pet(g) or agent.monster_tracker.peaceful_monster_mask[to_bot(*p)]
                   for g, p in zip(occupied, (SPAN, PORTCULLIS)))
    close_now = (across or any(nh.glyph_is_monster(g) for g in occupied)) and not harmless
    western = [m for m in front._land_hostiles() if to_map(m[1], m[2])[0] < 5 and max(
        abs(m[1] - agent.blstats.y), abs(m[2] - agent.blstats.x)) <= 1 and
        (not front._engraved() or front.dive._melee_ignores_elbereth(m[3]))]
    if not gate_closed and not close_now and (western or front._hp_frac() < 0.5 or
                                              front.tries['gate idle'] >= (4 if across else 40)
                                              or front.tries['gate closures'] >= 55):
        if not across and front.tries['gate closures'] >= 5 and front._hp_frac() >= 0.35:
            front._crossing_gate = True
            front.tries['gate idle'] = 0
            front._log('taking the cleared bridge; the nearby west maze is occupied')
            return front._go((7, 8), 'across the cleared bridge')
        front._gate_watch_done = True
        return False
    if gate_closed or close_now:
        _, msg = _play(front, tool, front._music_lock.phrase())
        if gate_closed:
            front._gate_closed = False
            front.opened = True
        else:
            front._gate_closed = 'drawbridge coming up' in msg or 'drawbridge going up' in msg or \
                                 'chains rattling and gears turning' in msg
            if front._gate_closed:
                front.tries['gate closures'] += 1
                front.tries['gate idle'] = 0
                if across:
                    front._gate_watch_done = True
                    front._gate_sealed = True
                    front.opened = False
                    front.span_filled = False
                    front._log('left the drawbridge raised behind the hero')
        front._log(f'gate {"raised" if front._gate_closed else "lowered"}: {msg[-175:]!r}')
        return True
    front.tries['gate idle'] += 1
    if not front._engraved() and front._can_write() and front.tries['gate engrave'] < 12:
        front.tries['gate engrave'] += 1
        agent.engrave('Elbereth')
    else:
        agent.search()
    return True


def hold_with_pet(front):
    """Let a newly tamed Castle monster screen the hero while the court is coming through the hall."""
    from .castle_front import to_map
    from .glyph import G
    if 'entered' not in front.logged or front.tries['pet guard'] >= 220:
        return False
    agent = front.agent
    row, col = map(int, (agent.blstats.y, agent.blstats.x))
    pos = front._pos()
    if not (7 <= pos[0] <= 26 and 5 <= pos[1] <= 11):
        return False
    allies = []
    for py in range(row - 3, row + 4):
        for px in range(col - 3, col + 4):
            g = int(agent.glyphs[py, px])
            if nh.glyph_is_pet(g) and nh.permonst(nh.glyph_to_mon(g)).difficulty >= 8:
                allies.append((py, px))
    if not allies:
        return False
    near = [m for m in front._land_hostiles() if max(abs(m[1] - row), abs(m[2] - col)) <= 5]
    if not near:
        return False
    ignorers = [m for m in near if front.dive._melee_ignores_elbereth(m[3])]
    adjacent = [m for m in ignorers if max(abs(m[1] - row), abs(m[2] - col)) <= 1]
    if adjacent:
        if not front._on_scare() and front._drop_scare():
            return True
        def distance(p, m):
            return max(abs(p[0] - m[1]), abs(p[1] - m[2]))
        if not front._on_scare():
            choices = []
            for r, c in agent.neighbors(row, col, shuffle=False):
                p = to_map(r, c)
                if not (7 <= p[0] <= 26 and 5 <= p[1] <= 11) or not front._walkable(p) or front._boulder(p) or \
                        front._sym(p) in G.TRAPS or (front._monster_at(p) and (r, c) not in allies):
                    continue
                if front._path(pos, p) != [p]:
                    continue
                clear = min(distance((r, c), m) for m in ignorers)
                if clear >= 2:
                    ally_dist = min(max(abs(r - py), abs(c - px)) for py, px in allies)
                    choices.append((clear, -ally_dist, p))
            if choices and front.tries['pet sidesteps'] < 30:
                front.tries['pet sidesteps'] += 1
                front._log('stepping behind the tame Castle guard')
                return front._go(max(choices)[-1], 'behind the tame Castle guard')
        return False
    if front._hp_frac() >= .9 and len(near) < 2:
        return False
    front.tries['pet guard'] += 1
    if not front._engraved() and not front._on_scare() and front._can_write():
        agent.engrave('Elbereth')
    else:
        agent.search()
    return True


def stock_inner_gate(front):
    """Stack unidentified scare-scroll candidates at the inside choke, preserving identified escape resources."""
    if not getattr(front, '_gate_sealed', False) or front._pos() != (7, 8) or front.tries['inner scare trial']:
        return False
    front.tries['inner scare trial'] += 1
    if front._on_scare():
        return False
    if front._drop_scare():
        return True
    from . import power
    agent = front.agent
    _, candidates = power.scare_scrolls(agent)
    by_appearance = {}
    for item, probability in candidates:
        if item.shop_status or not item.glyphs or probability < .025:
            continue
        by_appearance.setdefault(item.glyphs[0], (probability, item))
    selected = [item for _, item in sorted(by_appearance.values(), key=lambda pair: -pair[0])[:8]]
    if not selected:
        return False
    front._log(f'leaving possible scare scrolls at the inside choke: {[item.text for item in selected]}')
    with agent.atom_operation():
        agent.inventory.drop(selected, [1] * len(selected))
        agent.inventory._note_dropped(selected, [1] * len(selected), force=True)
    return True


def open_bridge(front, item):
    agent = front.agent
    pos = front._pos()
    if pos not in PLAY_SPOTS:
        # Only a square adjacent to the span hears feedback. Either off-center square is out of reach of one eel.
        if pos[0] < 0:
            return front.dive.castle._approach((1, 8))
        def danger(spot):
            guards = sum(front._monster_at((x, y)) for y in range(spot[1] - 1, spot[1] + 2)
                         for x in range(spot[0] - 1, spot[0] + 2))
            return guards, spot[1] == 8, abs(pos[0] - spot[0]) + abs(pos[1] - spot[1])
        return front._go(min(PLAY_SPOTS, key=danger), 'within hearing of the raised drawbridge')
    if not front._engraved() and front._can_write() and front.tries['music_engrave'] < 2:
        front.tries['music_engrave'] += 1
        agent.engrave('Elbereth')
        return True
    if not hasattr(front, '_music_lock'):
        front._music_lock = TuneLock()
    lock = front._music_lock
    phrase = lock.phrase()
    played, msg = _play(front, item, phrase)
    if not played:
        if not hasattr(front, '_nonmusical_horns'):
            front._nonmusical_horns = set()
        if item.glyphs:
            front._nonmusical_horns.add(item.glyphs[0])
        if item.is_unambiguous() or not item.glyphs:
            front.tries['music_failed'] += 1
        front._log(f'instrument {item.text!r} did not offer a tune')
        return True
    lock.turns += 1
    if front._open() or any(cue in msg for cue in ('drawbridge coming down', 'drawbridge going down',
                                                    'gears turning and chains rattling')):
        front.opened = True
        front.span_filled = True
        front._mile('open', f'instrument after {lock.turns} tunes')
        return True
    gears = re.search(r'(\d+) gears? turn', msg)
    tumblers = re.search(r'(\d+) tumblers? click', msg)
    exact = int(gears.group(1)) if gears else 0
    misplaced = int(tumblers.group(1)) if tumblers else 0
    remaining = lock.remaining
    consistent = lock.listen(exact, misplaced)
    if not consistent and not (gears or tumblers) and front.tries['missed sound'] < 3:
        front.tries['missed sound'] += 1
        lock.remaining = remaining
        front._log(f'retrying {phrase} after its feedback was lost: {msg[-150:]!r}')
        return True
    front._log(f'tune {phrase}: {exact} gears, {misplaced} tumblers, {len(lock.remaining)} possible')
    if not consistent or lock.turns >= 11:
        front.tries['music_failed'] += 1
    return True
