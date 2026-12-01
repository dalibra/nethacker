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
    consistent = lock.listen(exact, misplaced)
    front._log(f'tune {phrase}: {exact} gears, {misplaced} tumblers, {len(lock.remaining)} possible')
    if not consistent or lock.turns >= 11:
        front.tries['music_failed'] += 1
    return True
