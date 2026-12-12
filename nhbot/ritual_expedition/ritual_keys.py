"""Single-key interface to the same observed ritual state used by the strategic planner."""

from nle import nethack as nh

if __package__:
    from .endgame import Endgame, inventory, kind, position, text
else:
    from endgame import Endgame, inventory, kind, position, text


class RitualKeys:
    def __init__(self):
        self.ritual = Endgame()
        self.pending = None
        self.active = None
        self.phase = None
        self.peaceful = {}
        self.blocker = None

    def key(self, obs):
        level, pos = position(obs)
        if level[0] != 1:
            return None
        msg = text(obs["message"]).lower()
        self.ritual.observe(obs, msg)
        here = level, pos
        if self.active is not None and self.active != here:
            self.active = None
            self.pending = None
            self.phase = None
        turn = int(obs["blstats"][nh.NLE_BL_TIME])
        if self.blocker and "really attack" in msg:
            self.peaceful[self.blocker] = turn + 50
            self.blocker = None
            return ord("n")
        if self.active is not None and obs["misc"][2]:
            return ord(" ")
        if self.pending is not None:
            verb = self.pending.verb
            if self.phase == "item":
                prompt = {
                    "attach": "what do you want to use",
                    "light": "what do you want to use",
                    "ring": "what do you want to use",
                    "read": "what do you want to read",
                    "uncurse": "what do you want to read",
                    "dip": "what do you want to dip",
                    "wield": "what do you want to wield",
                }[verb]
                if (
                    prompt in msg
                    or verb in ("attach", "light", "ring")
                    and "what do you want to apply" in msg
                ):
                    self.phase = "after item"
                    return self.pending.letter
            if self.phase == "after item":
                if verb == "attach" and "attach" in msg and "[yn" in msg:
                    self.phase = "complete"
                    return ord("y")
                if verb == "dip" and "what do you want to dip" in msg and " into?" in msg:
                    self.phase = "complete"
                    return self.pending.second
                if (
                    verb == "dip"
                    and ("fountain" in msg or "pool" in msg)
                    and "[yn" in msg
                ):
                    return ord("n")
            self.pending = None
            self.phase = None
        if (
            any(obs["misc"])
            or self.ritual.squares.get(level) != pos
            and here not in self.ritual.opened
        ):
            return None
        intent = self.ritual.plan(obs)
        if (intent and intent.verb in ("ring", "read")) or (
            intent is None and self.active == here
        ):
            # Reading the Book takes several consecutive turns; a monster's attack cancels the occupation.
            glyphs = obs["glyphs"]
            motions = (
                (-1, 0, "k"),
                (0, -1, "h"),
                (0, 1, "l"),
                (1, 0, "j"),
                (-1, -1, "y"),
                (-1, 1, "u"),
                (1, -1, "b"),
                (1, 1, "n"),
            )
            for dy, dx, key in motions:
                target = (pos[0] + dy, pos[1] + dx)
                if not (
                    0 <= target[0] < glyphs.shape[0] and 0 < target[1] < glyphs.shape[1]
                ):
                    continue
                if (
                    0 <= int(glyphs[target]) < nh.NUMMONS
                    and self.peaceful.get((level, target), -1) < turn
                ):
                    self.blocker = (level, target)
                    return ord(key)
            if intent is None and any(kind(raw) == "book" for _, raw in inventory(obs)):
                return ord(".")
        if intent is None:
            return None
        command = {
            "attach": nh.Command.APPLY,
            "light": nh.Command.APPLY,
            "ring": nh.Command.APPLY,
            "read": nh.Command.READ,
            "uncurse": nh.Command.READ,
            "dip": nh.Command.DIP,
            "wield": nh.Command.WIELD,
            "down": ord(">"),
        }.get(intent.verb)
        if command is None:
            return None
        turn = int(obs["blstats"][nh.NLE_BL_TIME])
        if (
            intent.verb == "read"
            and self.active == here
            and "begin to recite the runes" in msg
            and "stop studying" not in msg
        ):
            return ord(".")
        # A failed read releases control to the normal combat strategy until another attempt is useful.
        self.ritual.failed[here, intent] = turn + (
            4 if intent.verb in ("ring", "read") else 2
        )
        self.active = here
        if intent.verb != "down":
            self.pending = intent
            self.phase = "item"
        return int(command)
