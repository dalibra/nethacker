"""Use NetHack's ordinary #terrain menu to read the map the hero already remembers."""

import re

from nle import nethack as nh

from .endgame import text


class KnownTerrain:
    def __init__(self):
        self.stage = None
        self.last = {}
        self.letters = 0

    def start(self, level, turn, interval=60):
        if self.stage is not None or turn < self.last.get(level, -interval) + interval:
            return None
        self.stage = "name"
        self.letters = 0
        self.last[level] = turn
        return ord("#")

    def key(self, obs, memory):
        if self.stage is None:
            return None
        msg = text(obs["message"]).lower()
        if self.stage == "name" and msg.startswith("#"):
            if msg.lstrip("# ").strip() == "terrain" or self.letters == len("terrain"):
                self.stage = "menu"
                return 13
            key = ord("terrain"[self.letters])
            self.letters += 1
            return key
        if self.stage == "menu":
            for row in obs["tty_chars"]:
                line = text(row).lower()
                choice = re.search(
                    r"\b([a-z]) [+-] known map without monsters, objects, and traps",
                    line,
                )
                if choice is not None:
                    self.stage = "display"
                    return ord(choice[1])
        if self.stage == "display" and "showing known terrain" in msg:
            g = obs["glyphs"]
            inside = (g > nh.GLYPH_CMAP_OFF) & (g < nh.GLYPH_CMAP_OFF + 42)
            memory[inside] = g[inside]
            self.stage = None
            return 27
        self.stage = None
        return 27
