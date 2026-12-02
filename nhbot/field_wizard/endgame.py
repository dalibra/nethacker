"""Late-game decisions from public NetHack observations. No simulated game or seed is used."""

from dataclasses import dataclass
import re

import numpy as np
from nle import nethack as nh

if __package__:
    from .portal_search import PortalSearch
else:
    from portal_search import PortalSearch

# Display constants from NLE's defsym.h. Terrain hidden under the hero is remembered separately.
UP = {nh.GLYPH_CMAP_OFF + 23, nh.GLYPH_CMAP_OFF + 25}
DOWN = {nh.GLYPH_CMAP_OFF + 24, nh.GLYPH_CMAP_OFF + 26}
ALTAR = nh.GLYPH_CMAP_OFF + 27
PORTAL = nh.GLYPH_CMAP_OFF + 58
VIBRATING = nh.GLYPH_CMAP_OFF + 64
ALIGNMENT = {1: "lawful", 0: "neutral", -1: "chaotic"}


def text(row):
    return bytes(row).split(b"\0", 1)[0].decode("latin1").strip()


def inventory(obs):
    return [
        (int(k), text(v).lower())
        for k, v in zip(obs["inv_letters"], obs["inv_strs"])
        if k
    ]


def name(raw):
    # A player-assigned name or engraving is not evidence of an object's identity.
    s = re.split(r" (?:named|called) ", raw.lower(), maxsplit=1)[0]
    return re.sub(
        r"^(?:(?:a|an|the|\d+|blessed|cursed|uncursed|partly used|partially used|greased|diluted) )+",
        "",
        s,
    )


def kind(raw):
    s = name(raw)
    if re.match(r"candelabrum\b", s):
        return "holder"
    if re.match(r"(?:bell of opening|silver bell)\b", s):
        return "bell"
    if re.match(r"(?:book of the dead|papyrus spellbook)\b", s):
        return "book"
    if re.match(r"(?:(?:tallow|wax) )?candles?\b", s):
        return "candles"
    if re.match(r"amulet of yendor\b", s):
        return "amulet"
    if re.match(r"scrolls? of remove curse\b", s):
        return "remove curse"
    if re.match(r"(?:potions? of holy water|holy water)\b", s) or (
        re.match(r"(?:clear potions?|potions? of water)\b", s)
        and "blessed" in raw.lower().split(" named ", 1)[0].split(" called ", 1)[0].split()
    ):
        return "holy water"
    return None


def is_cursed(raw):
    return bool(re.search(r"\bcursed\b", raw))


def position(obs):
    b = obs["blstats"]
    return (int(b[nh.NLE_BL_DNUM]), int(b[nh.NLE_BL_DLEVEL])), (
        int(b[nh.NLE_BL_Y]),
        int(b[nh.NLE_BL_X]),
    )


@dataclass(frozen=True)
class Intent:
    verb: str
    letter: int = 0
    point: tuple | None = None
    second: int = 0


class Endgame:
    """Remember identified landmarks and execute an action only with the matching on-screen prompt."""

    def __init__(self):
        self.squares = {}
        self.opened = set()
        self.bell_when = None
        self.altar_align = {}
        self.examined = set()
        self.failed = {}
        self.bad_branch = set()
        self.portal_search = {}
        self.previous = None
        self.pending_stair = None
        self.cursed_objects = set()
        self.curing = None

    def observe(self, obs, message=None):
        b = obs["blstats"]
        depth = int(b[nh.NLE_BL_DEPTH])
        if not b[nh.NLE_BL_HPMAX]:
            return  # redrawing windows may blank the status
        level, pos = position(obs)
        loc = (level, pos)
        if self.previous != level:
            if (
                self.pending_stair is not None
                and self.previous == self.pending_stair[0]
            ):
                # A second upstairs in Gehennom leads up into Vlad's tower and away from the surface.
                if self.previous[0] in (0, 1) and level[0] not in (0, 1) and depth > 0:
                    self.bad_branch.add(self.pending_stair)
            self.previous = level
            self.pending_stair = None
        if level[0] != 1 and depth >= 0:
            return
        msg = (text(obs["message"]) if message is None else message).lower()
        if -4 <= depth <= -1:
            if level not in self.portal_search:
                self.portal_search[level] = PortalSearch(depth, obs["glyphs"].shape)
            self.portal_search[level].visit(pos, int(b[nh.NLE_BL_TIME]), msg)
        if level[0] == 1:
            if "runes appear scrambled" in msg:
                self.cursed_objects.add("book")
                self.bell_when = None
            if "at least one of your artifacts is cursed" in msg:
                self.bell_when = None
                self.cursed_objects.update(
                    k
                    for _, s in inventory(obs)
                    if (k := kind(s)) in ("holder", "bell")
                    and not re.search(r"\b(?:uncursed|blessed)\b", s)
                )
            if self.curing and any(
                marker in msg
                for marker in (
                    "light blue",
                    "glows amber",
                    "like someone is helping",
                    "universal oneness",
                )
            ):
                self.cursed_objects.discard(self.curing)
                self.curing = None
                self.bell_when = None
            if (
                "you feel a strange vibration" in msg
                or "there is a vibrating square here" in msg
            ):
                self.squares[level] = pos
            if "an unsettling shrill sound" in msg:
                self.bell_when = (loc, int(b[nh.NLE_BL_TIME]))
            if "top of a stairwell leading down" in msg:
                self.opened.add(loc)
        if depth == -5 and ("altar to " in msg or "altar dedicated to " in msg):
            match = re.search(
                r"\b(?:high )?altar (?:to|dedicated to) [^()]+ \((lawful|neutral|chaotic|unaligned)\) here",
                msg,
            )
            if match:
                self.altar_align[loc] = match.group(1)

    def plan(self, obs, terrain=None, distances=None):
        """Return one high-level action. distances() is a lazy walk-distance map supplied by the main policy."""
        b = obs["blstats"]
        depth = int(b[nh.NLE_BL_DEPTH])
        level, pos = position(obs)
        if not b[nh.NLE_BL_HPMAX]:
            return None
        # Ordinary games spend most turns above Gehennom. Never ask the pathfinder there without the Amulet.
        items_text = obs["inv_strs"].tobytes().lower()
        if b"candelabrum" not in items_text and b"amulet of yendor" not in items_text:
            return None
        bag = {}
        for letter, raw in inventory(obs):
            k = kind(raw)
            if k is not None and ("unpaid" not in raw):
                bag.setdefault(k, []).append((letter, raw))
        if level[0] != 1 and "amulet" not in bag and len(bag.get("holder", ())) == 0:
            return None
        turn = int(b[nh.NLE_BL_TIME])
        loc = (level, pos)

        def available(intent):
            return None if self.failed.get((loc, intent), -1) > turn else intent

        def walk(points):
            pts = list(points)
            if not pts:
                return None
            if distances is None:
                pts.sort(key=lambda p: (max(abs(p[0] - pos[0]), abs(p[1] - pos[1])), p))
            else:
                dist = distances()
                pts = sorted(
                    (p for p in pts if dist[p] >= 0), key=lambda p: (int(dist[p]), p)
                )
            return next(
                (
                    Intent("walk", point=p)
                    for p in pts
                    if available(Intent("walk", point=p))
                ),
                None,
            )

        features = obs["glyphs"] if terrain is None else terrain
        if "amulet" in bag:
            amulet = bag["amulet"][0][0]
            if depth == -5:
                desired = ALIGNMENT.get(int(b[nh.NLE_BL_ALIGN]))
                if not desired:
                    return None
                known = self.altar_align.get(loc)
                if known == desired:
                    return available(Intent("offer", amulet))
                altars = set(zip(*np.where(features == ALTAR))) | {
                    p for lev, p in self.altar_align if lev == level
                }
                # Looking beneath the hero is free and verifies the exact temple and alignment.
                if loc not in self.examined and (pos in altars or not altars):
                    return available(Intent("look"))
                targets = [
                    p
                    for p in altars
                    if self.altar_align.get((level, p)) == desired and p != pos
                ]
                if targets:
                    known = walk(targets)
                    if known:
                        return known
                targets = sorted(
                    p
                    for p in altars
                    if p != pos
                    and (level, p) not in self.altar_align
                    and (level, p) not in self.examined
                )
                if targets:
                    return walk(targets)
                return Intent("explore")
            if depth < 0:
                if (features == PORTAL).any():
                    destination = walk(
                        p for p in zip(*np.where(features == PORTAL)) if p != pos
                    )
                    if destination:
                        return destination
                amulet_letter, amulet_text = bag["amulet"][0]
                # Keep an existing defensive amulet. A free neck can provide passive portal directions.
                if (
                    "being worn" not in amulet_text
                    and "weapon in hand" not in amulet_text
                ):
                    if not any(
                        "amulet" in v and "being worn" in v for _, v in inventory(obs)
                    ):
                        equip = available(Intent("wear amulet", amulet_letter))
                        if equip:
                            return equip
                search = self.portal_search.get(level)
                if search is not None and distances is not None:
                    target = search.target(distances(), pos)
                    if target is not None:
                        return available(Intent("walk", point=target)) or Intent(
                            "explore"
                        )
                return Intent("explore")
            # Upward branches are entered from their bottom. Exit them downward before resuming the ascent.
            go_down = level[0] in (4, 6)
            glyphs = DOWN if go_down else UP
            pts = set(zip(*np.where(np.isin(features, list(glyphs)))))
            pts = [p for p in pts if (level, p) not in self.bad_branch]
            if pos in pts:
                return available(Intent("down" if go_down else "up"))
            return walk(pts) or Intent("explore")
        if "holder" not in bag:
            return None
        holder, holder_text = bag["holder"][0]
        count = re.search(r"\((no|\d+) candles?(?: attached|, lit)\)", holder_text)
        if count is None:
            return None
        attached = 0 if count[1] == "no" else int(count[1])
        lit = ", lit)" in holder_text
        if attached < 7 and "candles" in bag:
            return available(Intent("attach", bag["candles"][0][0]))
        if level[0] != 1:
            return None
        if loc in self.opened:
            return available(Intent("down"))
        if attached != 7 or "bell" not in bag or "book" not in bag:
            return None
        if level not in self.squares:
            points = np.argwhere(features == VIBRATING)
            if len(points):
                self.squares[level] = tuple(map(int, points[0]))
        target = self.squares.get(level)
        if target is None:
            return None
        if target != pos:
            return walk([target])
        bell, bell_text = bag["bell"][0]
        book, book_text = bag["book"][0]
        cursed = next(
            (
                letter
                for letter, s in (
                    (holder, holder_text),
                    (bell, bell_text),
                    (book, book_text),
                )
                if is_cursed(s) or kind(s) in self.cursed_objects
            ),
            None,
        )
        if cursed is not None:
            target_kind = kind(dict(inventory(obs))[cursed])
            if "holy water" in bag:
                self.curing = target_kind
                return available(Intent("dip", cursed, second=bag["holy water"][0][0]))
            scroll = next(
                (
                    l
                    for l, s in bag.get("remove curse", ())
                    if re.search(r"\bblessed\b", s)
                ),
                None,
            )
            if scroll:
                self.curing = target_kind
                return available(Intent("uncurse", scroll))
            ordinary = next(
                (l for l, s in bag.get("remove curse", ()) if not is_cursed(s)), None
            )
            if ordinary:
                if "weapon in hand" not in dict(inventory(obs))[cursed]:
                    return available(Intent("wield", cursed))
                self.curing = target_kind
                return available(Intent("uncurse", ordinary))
            return None
        if not lit:
            return available(Intent("light", holder))
        if (
            self.bell_when is None
            or self.bell_when[0] != loc
            or turn - self.bell_when[1] >= 5
        ):
            return available(Intent("ring", bell))
        return available(Intent("read", book))

    def perform(self, intent, current, send, walk=None):
        """send(int) returns all visible messages produced by one ordinary game key, including paginated ones."""
        obs = current()
        level, pos = position(obs)
        loc = (level, pos)
        turn = int(obs["blstats"][nh.NLE_BL_TIME])
        v = intent.verb
        if v == "walk":
            if walk:
                walk(intent.point)
            return
        if v in ("up", "down"):
            self.pending_stair = loc
            msg = send(ord("<" if v == "up" else ">")).lower()
            if v == "up" and level == (0, 1) and "still climb?" in msg:
                send(ord("y"))
            if position(current())[0] == level:
                self.pending_stair = None
                self.failed[loc, intent] = turn + 3
            return
        if v == "look":
            self.examined.add(loc)
            msg = send(ord(":"))
            self.observe(current(), msg)
            return
        if v in ("attach", "light", "ring"):
            command, prompt = nh.Command.APPLY, (
                "what do you want to use",
                "what do you want to apply",
            )
        elif v in ("read", "uncurse"):
            command, prompt = nh.Command.READ, ("what do you want to read",)
        elif v == "wield":
            command, prompt = nh.Command.WIELD, ("what do you want to wield",)
        elif v == "wear amulet":
            command, prompt = nh.Command.PUTON, ("what do you want to put on",)
        elif v == "offer":
            command, prompt = nh.Command.OFFER, ("what do you want to sacrifice",)
        elif v == "dip":
            command, prompt = nh.Command.DIP, ("what do you want to dip",)
        else:
            raise ValueError(v)
        msg = send(int(command)).lower()
        if v == "offer":
            # Corpses on the altar may be offered before the inventory selection.
            for _ in range(52):
                if not re.search(r"\bsacrifice (?:it|one)\?", msg):
                    break
                msg = send(ord("n")).lower()
        if not any(p in msg for p in prompt):
            if current()["misc"][0] or current()["misc"][1]:
                send(27)
            self.failed[loc, intent] = turn + 12
            return
        msg = send(intent.letter).lower()
        if v == "attach" and "attach " in msg and "?" in msg:
            msg = send(ord("y")).lower()
        if v == "dip":
            # On water or a fountain, decline the terrain choice to reach inventory water.
            if "dip" in msg and "?" in msg and ("fountain" in msg or "pool" in msg):
                msg = send(ord("n")).lower()
            if "what do you want to dip" in msg and " into?" in msg:
                msg = send(intent.second).lower()
        self.observe(current(), msg)
        # Retry only after time has passed. The successful read may take several game turns.
        self.failed[loc, intent] = turn + (
            5 if v == "ring" and "unsettling shrill sound" in msg else 12
        )
