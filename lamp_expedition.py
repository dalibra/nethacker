from __future__ import annotations

import importlib
import os
import tempfile
from pathlib import Path

_cache_root = Path(tempfile.gettempdir()) / "nethack_arena_submission_cache"
_cache_root.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("XDG_CACHE_HOME", str(_cache_root / "xdg"))
os.environ.setdefault("NUMBA_CACHE_DIR", str(_cache_root / "numba"))

import lamp_roles as roles  # noqa: E402

# One modern main engine for all67 non-Healer/Samurai identities.
# Preserve the parent six Healer/Samurai specialist routes exactly.
SPECIALISTS = {'hea-gno-neu-fem': 'adapter_pf_vlom_9ef4063', 'hea-gno-neu-mal': 'adapter_pf_vlom_9ef4063', 'hea-hum-neu-fem': 'adapter_pf_hh', 'hea-hum-neu-mal': 'adapter_pf_vlom_8b492ce', 'sam-hum-law-fem': 'adapter_pf_v37', 'sam-hum-law-mal': 'adapter_pf_vk_s25'}

# Uniform transfer policy disables all legacy per-identity engine choices.
LEGACY = {}
_LEGACY_TABLES = {
    "v2": ({"hea-gno": "adapter_pf_hg", "hea-hum": "adapter_pf_hh", "pri-hum": "adapter_pf_pa", "sam": "adapter_pf_v35"},
           "adapter_nhbot_v2"),
    "v3": ({"hea-gno": "adapter_pf_hg", "hea-hum": "adapter_pf_hh", "sam": "adapter_pf_v35"}, "adapter_nhbot_v3"),
}


def _lookup(table, ident):
    if not ident:
        return None
    for prefix in sorted(table, key=len, reverse=True):
        if ident == prefix or ident.startswith(prefix + "-"):
            return table[prefix] or None
    return None


def route(ident, pre_ident):
    """(engine module, apply roles config?) for the identity; pre_ident = the identity read before any ^X probe."""
    src = LEGACY.get(ident) if ident and not os.environ.get("NHBOT_ROUTE") else None
    if src is not None:
        table, default = _LEGACY_TABLES[src]
        return _lookup(table, pre_ident) or default, False
    module_name = _specialist(ident) or "adapter"
    return module_name, module_name == "adapter"


def _specialist(ident):
    if not ident or os.environ.get("NHBOT_NO_SPECIALISTS"):
        return None
    table = dict(SPECIALISTS)
    # dev runs: NHBOT_ROUTE='{"tou": "adapter_pf_v25"}' (an empty name routes to lamp_core)
    if os.environ.get("NHBOT_ROUTE"):
        import json
        table.update(json.loads(os.environ["NHBOT_ROUTE"]))
    for prefix in sorted(table, key=len, reverse=True):
        if ident == prefix or ident.startswith(prefix + "-"):
            return table[prefix] or None
    return None


class Bot:
    """Routes each identity to an engine: lamp_core (an AutoAscend descendant) or a specialist."""

    def __init__(self) -> None:
        self._drivers = {}
        self._driver = None

    def _get(self, module_name):
        if module_name not in self._drivers:
            self._drivers[module_name] = importlib.import_module("lamp_adapter" if module_name == "adapter" else module_name).AutoAscendDriver()
        return self._drivers[module_name]

    def reset(self, initial_observation):
        self._mine_entry = None
        from lamp_core.ritual_expedition.return_tower_portal import ReturnTowerPortal
        self._return_portal=ReturnTowerPortal()
        self._lower_tower_exit = False
        self._book_route = None
        self._book_lift = None
        self._book_recovery = None
        self._book_guard = None
        self._survey_started = False
        self._last_gehennom = None
        self._last_main = None
        self._expedition = None
        self._deep_journey = None
        self._ascent_route = None
        self._artifact_loot = None
        self._tower_route = None
        self._astral_offering = None
        ident = None
        try:
            ident = roles.identity(initial_observation)
        except Exception:  # noqa: BLE001
            pass
        # a role-only identity means the welcome line was not seen: ask ^X before choosing the engine
        self._probe = 0 if ident is None or ident.count("-") != 3 else None
        self._probe_ident = ident
        self._pre_ident = ident
        if self._probe is None:
            self._start(initial_observation, ident)

    def _start(self, initial_observation, ident):
        module_name, apply_roles = route(ident, getattr(self, "_pre_ident", ident))
        if apply_roles:
            try:
                roles.apply(ident)
            except Exception:  # noqa: BLE001 -- a bad override must never cost the episode
                pass
        self._driver = self._get(module_name)
        self._driver.reset(initial_observation)

    def act(self, observation):
        # The driver thread must see every observation. Override only the key
        # that is sent, the same way the bullwhip pickup does.
        action = self._cure_slime(observation, self._sword(observation, self._act_body(observation)))
        if getattr(self, "_slime_phase", None):
            return action
        action = self._stone_arm(observation, action)
        if getattr(self, "_stone_phase", None) or getattr(self, "_stone_held", False):
            return action
        in_zap = getattr(self, "_zap_phase", None)
        survived = self._zap_threat(observation, action)
        if in_zap or getattr(self, "_zap_phase", None) or survived != action:
            return survived
        return self._eat_weak(observation, survived)

    def _cure_slime(self, observation, action):
        """Burn a green slime's touch off. Outside Gehennom the driver already prays.
        'covered in slime' is acid while engulfed, not sliming (mhitu.c AD_ACID)."""
        from nle import nethack as nh
        raw = bytes(observation["message"]).split(b"\0", 1)[0].decode("latin-1", "replace")
        low = raw.lower()
        screen = bytes(observation["tty_chars"]).decode("latin-1", "replace").lower()
        blob = low + "\n" + screen
        actions = list(nh.ACTIONS)

        def idx(ch):
            if isinstance(ch, str):
                ch = ord(ch)
            return actions.index(int(ch))

        phase = getattr(self, "_slime_phase", None)
        if phase == "tool":
            if "what do you want" in blob:
                self._slime_phase = getattr(self, "_slime_after", None)
                print(f"SLIME tool {chr(self._slime_letter)}", flush=True)
                return idx(self._slime_letter)
            self._slime_phase = None
            print(f"SLIME abort {low[:160]}", flush=True)
            return action
        if phase == "dir":
            self._slime_phase = None
            if "direction" in blob:
                print("SLIME zap self", flush=True)
                return idx(".")
            print(f"SLIME dir abort {low[:160]}", flush=True)
            return action
        if phase == "center":
            self._slime_phase = None
            if any(part in blob for part in ("center the explosion", "desired position")):
                print("SLIME center", flush=True)
                return idx(".")
            print(f"SLIME center abort {low[:160]}", flush=True)
            return action
        if phase == "wish":
            if "wish" in low:
                self._slime_text = "scroll of fire\r"
                self._slime_phase = "text"
                print("SLIME wish text", flush=True)
            else:
                self._slime_phase = None
                print(f"SLIME wish abort {low[:160]}", flush=True)
                return action
            phase = "text"
        if phase == "text":
            pending = getattr(self, "_slime_text", "")
            if not pending:
                self._slime_phase = None
                return action
            ch = pending[0]
            self._slime_text = pending[1:]
            if not self._slime_text:
                self._slime_phase = None
            return idx(ch)
        if phase == "pray":
            self._slime_phase = None
            if "pray" in blob:
                print("SLIME pray yes", flush=True)
                return idx("y")
            return action
        cond = int(observation["blstats"][nh.NLE_BL_CONDITION])
        # Acid inside an engulfer says "covered in slime" and does not slime her.
        # Food poisoning says "don't feel very well" alone. The touch that starts
        # the timer is both phrases together. Later lines are often a --more--
        # (any key is consumed), so remember the touch and cure on the next prompt.
        now = int(observation["blstats"][nh.NLE_BL_TIME])
        started = (
            "green slime touches you" in low and "don't feel very well" in low
        ) or any(
            phrase in low for phrase in (
                "turning a little green",
                "limbs are getting oozy",
                "skin begins to peel",
                "turning into a green slime",
                "have become a green slime",
            )
        ) or bool(cond & nh.BL_MASK_SLIME)
        if started and int(observation["blstats"][nh.NLE_BL_DNUM]) == 1:
            self._slime_until = now + 15
        if now > getattr(self, "_slime_until", -1):
            return action
        if any(observation["misc"]):
            if observation["misc"][2]:
                return idx(" ")
            return action
        if getattr(self, "_slime_tried", None) == now:
            return action
        self._slime_tried = now
        if cond & nh.BL_MASK_CONF:
            print("SLIME confused", flush=True)
            return action
        rows = []
        fire = None
        scroll = None
        wish = None
        for letter, row in zip(observation["inv_letters"], observation["inv_strs"]):
            if not letter:
                continue
            name = bytes(row).split(b"\0", 1)[0].decode("latin-1", "replace").lower()
            rows.append(name)
            empty = "(0:0)" in name
            if not empty and ("wand of fire" in name or "fire horn" in name):
                fire = (int(letter), "wand of fire" in name, name)
            elif scroll is None and "scroll" in name and "of fire" in name:
                scroll = (int(letter), name)
            elif wish is None and "wand of wishing" in name and "(0:0)" not in name and "(0:-1)" not in name:
                wish = (int(letter), name)
        if not getattr(self, "_slime_dumped", False):
            self._slime_dumped = True
            dnum = int(observation["blstats"][nh.NLE_BL_DNUM])
            print(f"SLIME INV dnum={dnum} " + " | ".join(rows), flush=True)
        if fire is not None:
            letter, is_wand, name = fire
            self._slime_phase = "tool"
            self._slime_after = "dir"
            self._slime_letter = letter
            print(f"SLIME fire {name}", flush=True)
            return idx(nh.Command.ZAP if is_wand else nh.Command.APPLY)
        if scroll is not None:
            letter, name = scroll
            self._slime_phase = "tool"
            self._slime_after = "center" if "blessed" in name else None
            self._slime_letter = letter
            print(f"SLIME scroll {name}", flush=True)
            return idx(nh.Command.READ)
        if wish is not None:
            letter, name = wish
            self._slime_phase = "tool"
            self._slime_after = "wish"
            self._slime_letter = letter
            print(f"SLIME wish {name}", flush=True)
            return idx(nh.Command.ZAP)
        hero_y = int(observation["blstats"][nh.NLE_BL_Y])
        hero_x = int(observation["blstats"][nh.NLE_BL_X])
        glyphs = observation["glyphs"]
        fire_glyph = nh.GLYPH_CMAP_OFF + 51
        steps = {
            (-1, -1): "y", (-1, 0): "k", (-1, 1): "u",
            (0, -1): "h", (0, 1): "l",
            (1, -1): "b", (1, 0): "j", (1, 1): "n",
        }
        height, width = glyphs.shape
        for dy, dx in steps:
            y, x = hero_y + dy, hero_x + dx
            if 0 <= y < height and 0 <= x < width and int(glyphs[y, x]) == fire_glyph:
                print(f"SLIME step trap {steps[(dy, dx)]}", flush=True)
                return idx(steps[(dy, dx)])
        if int(glyphs[hero_y, hero_x]) == fire_glyph:
            print("SLIME sit trap", flush=True)
            return idx(nh.Command.SIT)
        # pray.c Inhell: the god does nothing and may become angry.
        print("SLIME no fire", flush=True)
        return action

    _SAFE_FOOD = (
        "food ration", "cram ration", "lembas wafer", "k-ration", "c-ration",
        "pancake", "candy bar", "lump of royal jelly", "cream pie", "fortune cookie",
        "apple", "orange", "carrot", "banana", "pear", "melon", "lichen corpse",
        "tripe ration", "egg",
    )

    def _eat_weak(self, observation, action):
        """AscentRoute eats only three foods, and other book-route keys run first.
        The faint turn is already unconscious, so eat at Weak while the Amulet is carried."""
        from nle import nethack as nh
        if getattr(self, "_slime_phase", None) or getattr(self, "_sword_phase", None):
            return action
        raw = bytes(observation["message"]).split(b"\0", 1)[0].decode("latin-1", "replace")
        low = raw.lower()
        actions = list(nh.ACTIONS)

        def idx(ch):
            if isinstance(ch, str):
                ch = ord(ch)
            return actions.index(int(ch))

        phase = getattr(self, "_eat_phase", None)
        if phase == "yes":
            self._eat_phase = None
            if "eat it" in low:
                print("EAT yes", flush=True)
                return idx("y")
            return action
        if phase == "letter":
            self._eat_phase = None
            if "what do you want" in low:
                print(f"EAT letter {chr(self._eat_letter)}", flush=True)
                return idx(self._eat_letter)
            return action
        if any(observation["misc"]) or "what do you want" in low or "direction?" in low:
            return action
        hunger = int(observation["blstats"][nh.NLE_BL_HUNGER])
        stoning = bool(int(observation["blstats"][nh.NLE_BL_CONDITION]) & nh.BL_MASK_STONE) or (
            "cockatrice" in low and "touch" in low
        )
        if hunger < 2 and not stoning:
            return action
        now = int(observation["blstats"][nh.NLE_BL_TIME])
        if now < getattr(self, "_eat_until", 0) and not stoning:
            return action
        if b"amulet of yendor" not in observation["inv_strs"].tobytes().lower():
            return action
        letter = None
        seen = []
        for inv_letter, row in zip(observation["inv_letters"], observation["inv_strs"]):
            if not inv_letter:
                continue
            name = bytes(row).split(b"\0", 1)[0].decode("latin-1", "replace").lower()
            seen.append(name)
            if "unpaid" in name or any(bad in name for bad in ("cockatrice", "chickatrice", "green slime")):
                continue
            if stoning and "lizard corpse" in name:
                letter = int(inv_letter)
                break
            if "corpse" in name and "lichen" not in name:
                continue
            if "tin" in name:
                continue
            if hunger >= 3 and any(food in name for food in self._SAFE_FOOD):
                letter = int(inv_letter)
                break
        if letter is None:
            meal = self._meal_corpse(observation, nh)
            if meal == "here":
                self._eat_phase = "yes"
                self._eat_until = now + 8
                print("EAT floor", flush=True)
                return idx(nh.Command.EAT)
            if meal is not None:
                print(f"EAT step {meal}", flush=True)
                return idx(meal)
            if not getattr(self, "_eat_dumped", False):
                self._eat_dumped = True
                print(f"EAT none hunger={hunger} " + " | ".join(seen), flush=True)
            return action
        self._eat_phase = "letter"
        self._eat_letter = letter
        self._eat_until = now + 8
        print(f"EAT weak hunger={hunger}", flush=True)
        return idx(nh.Command.EAT)

    def _stone_arm(self, observation, action):
        """Hit with the cockatrice corpse until the devil is a statue.

        uhitm.c stones the target on a connecting corpse hit. CarrierPetrifier
        then wields Excalibur again whenever PostbookPetrifier declines, which
        spent the sanctum turns in the wield prompt. A stale corpse still
        petrifies. Winged gargoyles have MR_STONE, so they are not targets.
        """
        from nle import nethack as nh
        self._stone_held = False
        if b"amulet of yendor" not in observation["inv_strs"].tobytes().lower():
            return action
        raw = bytes(observation["message"]).split(b"\0", 1)[0].decode("latin-1", "replace")
        low = raw.lower()
        screen = bytes(observation["tty_chars"]).decode("latin-1", "replace").lower()
        blob = low + "\n" + screen
        actions = list(nh.ACTIONS)

        def idx(ch):
            if isinstance(ch, str):
                ch = ord(ch)
            return actions.index(int(ch))

        if "really attack" in blob:
            self._stone_held = True
            if "moloch" in blob:
                print("STONE yes", flush=True)
                return idx("y")
            print("STONE no", flush=True)
            return idx("n")
        if getattr(self, "_drop_phase", None) == "letter":
            self._drop_phase = None
            if "what do you want to drop" in blob:
                self._stone_held = True
                self._amulet_dropped = True
                print(f"DROP letter {chr(self._drop_letter)}", flush=True)
                return idx(self._drop_letter)
            return action

        letter = None
        in_hand = False
        sword = None
        sword_hand = False
        for inv_letter, row in zip(observation["inv_letters"], observation["inv_strs"]):
            if not inv_letter:
                continue
            name = bytes(row).split(b"\0", 1)[0].decode("latin-1", "replace").lower()
            if "excalibur" in name:
                sword = int(inv_letter)
                sword_hand = "weapon in hand" in name
            if "cockatrice corpse" not in name and "chickatrice corpse" not in name:
                continue
            letter = int(inv_letter)
            in_hand = "weapon in hand" in name
        steps = {
            (-1, -1): "y", (-1, 0): "k", (-1, 1): "u",
            (0, -1): "h", (0, 1): "l",
            (1, -1): "b", (1, 0): "j", (1, 1): "n",
        }
        glyphs = observation["glyphs"]
        y = int(observation["blstats"][nh.NLE_BL_Y])
        x = int(observation["blstats"][nh.NLE_BL_X])
        height, width = glyphs.shape
        skip = ("green slime", "brown pudding", "gray ooze", "cockatrice", "chickatrice")
        # A temple priest on the way up is peaceful. Bumping one asks
        # "Really attack?" and a yes is murder. Moloch's priest is handled
        # by the sanctum code.
        no_melee = skip + ("disenchanter",)
        best = None
        killer = None
        adjacent = 0
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy == 0 and dx == 0:
                    continue
                yy, xx = y + dy, x + dx
                if not (0 <= yy < height and 0 <= xx < width):
                    continue
                glyph = int(glyphs[yy, xx])
                if not 0 <= glyph < nh.NUMMONS:
                    continue
                mon = nh.permonst(glyph)
                name = mon.mname.lower()
                level = int(mon.mlevel)
                stone = bool(int(mon.mresists) & 0x80)
                rank = (level, name)
                chosen = (rank, steps[(dy, dx)], name)
                adjacent += 1
                if name not in skip and not stone and level >= 5 and (best is None or rank > best[0]):
                    best = chosen
                # Ghosts are also mlevel 10 and stone-resistant. Meleeing every
                # one of them trapped her in the sanctum until the barbed devil
                # stung her to death. Dragons are the climb death: a chameleon
                # that turned into a yellow dragon bit her at dlvl 48 while the
                # planner never swung.
                if "dragon" in name and name not in no_melee and (killer is None or rank > killer[0]):
                    killer = chosen
        # A lone dragon at dlvl 48 bit her to death while the planner never
        # swung. The same override in a crowd (white dragon plus vrocks) held
        # her still until the vrocks killed her. Fight only when it is alone.
        if adjacent != 1:
            killer = None
        threat = best is not None
        if "what do you want to wield" in blob:
            if letter is not None and threat:
                self._stone_held = True
                if in_hand:
                    print("STONE cancel swap", flush=True)
                    return idx("\x1b")
                print(f"STONE letter {chr(letter)}", flush=True)
                return idx(letter)
            if killer is not None and sword is not None and not sword_hand:
                self._stone_held = True
                print(f"MELEE letter {chr(sword)}", flush=True)
                return idx(sword)
        if "wizard of yendor" in low:
            self._rodney = True
        if "wizard of yendor" in low and not getattr(self, "_wiz_dumped", False):
            self._wiz_dumped = True
            hero = int(glyphs[y, x])
            print(
                f"WIZMAP y={y} x={x} depth={int(observation['blstats'][nh.NLE_BL_DEPTH])} "
                f"hp={int(observation['blstats'][nh.NLE_BL_HP])} hero={hero}",
                flush=True,
            )
            for yy in range(max(0, y - 4), min(height, y + 5)):
                row = []
                for xx in range(max(0, x - 6), min(width, x + 7)):
                    g = int(glyphs[yy, xx])
                    cmap_i = g - nh.GLYPH_CMAP_OFF
                    if yy == y and xx == x:
                        row.append("@")
                    elif 0 <= g < nh.NUMMONS:
                        row.append(nh.permonst(g).mname[:4])
                    elif g == nh.GLYPH_INVIS_OFF:
                        row.append("I")
                    elif cmap_i in (23, 25):
                        row.append("<")
                    elif cmap_i in (24, 26):
                        row.append(">")
                    else:
                        row.append("." if cmap_i > 11 else "#")
                print(" ".join(f"{cell:4}" for cell in row), flush=True)
        if any(observation["misc"]):
            return action
        if threat and in_hand:
            self._stone_held = True
            print(f"STONE hit {best[1]} {best[2]}", flush=True)
            return idx(best[1])
        if threat and letter is not None:
            self._stone_held = True
            print("STONE wield", flush=True)
            return idx("w")
        # The first Rodney message shows an open corridor and no monster glyph:
        # he teleports after the hit, and the hero glyph hides the tile under her.
        # Try the stairs once, then leave any adjacent monster instead of swinging.
        if getattr(self, "_rodney", False):
            if getattr(self, "_zap_phase", None):
                return action
            upstairs = {nh.GLYPH_CMAP_OFF + 23, nh.GLYPH_CMAP_OFF + 25}

            def crowded(yy, xx):
                touch = 0
                for dy2 in (-1, 0, 1):
                    for dx2 in (-1, 0, 1):
                        if dy2 == 0 and dx2 == 0:
                            continue
                        zy, zx = yy + dy2, xx + dx2
                        if not (0 <= zy < height and 0 <= zx < width):
                            continue
                        zg = int(glyphs[zy, zx])
                        if 0 <= zg < nh.NUMMONS or zg == nh.GLYPH_INVIS_OFF:
                            touch += 1
                return touch

            # wizard.c: once he is carrying the Amulet he will not bring it back.
            # Drop it while he is adjacent so his turn takes it and he leaves.
            # AscentRoute._recover already chases a stolen Amulet.
            if not getattr(self, "_amulet_dropped", False) and crowded(y, x):
                prize = None
                for inv_letter, row in zip(observation["inv_letters"], observation["inv_strs"]):
                    if not inv_letter:
                        continue
                    name = bytes(row).split(b"\0", 1)[0].decode("latin-1", "replace").lower()
                    if "amulet of yendor" in name and "being worn" not in name:
                        prize = int(inv_letter)
                        break
                if prize is not None:
                    self._drop_phase = "letter"
                    self._drop_letter = prize
                    self._stone_held = True
                    print("DROP amulet", flush=True)
                    return idx(nh.Command.DROP)
            # He teleports next to her after her action, so standing and
            # swinging never gets a clean turn. Walk to a visible upstairs.
            stairs = []
            for yy in range(height):
                for xx in range(width):
                    if int(glyphs[yy, xx]) in upstairs:
                        stairs.append((max(abs(yy - y), abs(xx - x)), yy, xx))
            if stairs:
                _, ty, tx = min(stairs)
                best = None
                for (dy, dx), key in steps.items():
                    yy, xx = y + dy, x + dx
                    if not (0 <= yy < height and 0 <= xx < width):
                        continue
                    g = int(glyphs[yy, xx])
                    if 0 <= g < nh.NUMMONS or g == nh.GLYPH_INVIS_OFF:
                        continue
                    cmap_i = g - nh.GLYPH_CMAP_OFF
                    if 0 <= cmap_i <= 11 and g not in upstairs:
                        continue
                    dist = max(abs(ty - yy), abs(tx - xx))
                    if best is None or dist < best[0]:
                        best = (dist, key)
                if best is not None:
                    self._stone_held = True
                    print(f"RODNEY stair {best[1]}", flush=True)
                    return idx(best[1])
        # Yellow dragons are stone-resistant, so the corpse does nothing.
        # The climb planner did not swing, and the bite killed her at dlvl 48.
        if killer is not None:
            self._stone_held = True
            if sword is not None and not sword_hand:
                print("MELEE wield", flush=True)
                return idx("w")
            print(f"MELEE hit {killer[1]} {killer[2]}", flush=True)
            return idx(killer[1])
        # A connecting corpse hit petrifies Rodney's pets. The sanctum corpse
        # rots (250 turns) before he appears. Once it is gone, walk toward a
        # visible cockatrice so the wand zap can make a fresh one.
        depth = int(observation["blstats"][nh.NLE_BL_DEPTH])
        if letter is None and depth < 50:
            birds = [
                i
                for i in range(nh.NUMMONS)
                if nh.permonst(i).mname in ("cockatrice", "chickatrice")
            ]
            charged = False
            for kind in ("wand of sleep", "wand of cold", "wand of striking", "wand of lightning"):
                for inv_letter, row in zip(observation["inv_letters"], observation["inv_strs"]):
                    if not inv_letter:
                        continue
                    name = bytes(row).split(b"\0", 1)[0].decode("latin-1", "replace").lower()
                    if kind in name and "(0:0)" not in name and int(inv_letter) not in getattr(self, "_zap_dead", ()):
                        charged = True
                        break
                if charged:
                    break
            if charged and birds:
                nearest = None
                for yy in range(height):
                    for xx in range(width):
                        if int(glyphs[yy, xx]) not in birds:
                            continue
                        dist = max(abs(yy - y), abs(xx - x))
                        if nearest is None or dist < nearest[0]:
                            nearest = (dist, yy, xx)
                if nearest is not None and nearest[0] > 1:
                    sy = (nearest[1] > y) - (nearest[1] < y)
                    sx = (nearest[2] > x) - (nearest[2] < x)
                    step = steps.get((sy, sx))
                    ny, nx = y + sy, x + sx
                    blocked = False
                    if 0 <= ny < height and 0 <= nx < width:
                        g = int(glyphs[ny, nx])
                        cmap_i = g - nh.GLYPH_CMAP_OFF
                        blocked = 0 <= g < nh.NUMMONS or 0 <= cmap_i <= 11
                    if step and not blocked:
                        self._stone_held = True
                        print(f"HUNT {step}", flush=True)
                        return idx(step)
        return action

    _MEALS = frozenset((
        "wolf", "winter wolf", "winter wolf cub", "warg", "yeti", "ape", "monkey",
        "owlbear", "gargoyle", "winged gargoyle", "tiger", "minotaur", "ettin",
        "umber hulk", "purple worm", "long worm", "baby purple worm", "hell hound",
        "hell hound pup", "fire ant", "fire giant", "frost giant", "hill giant",
        "stone giant", "giant", "rock troll", "troll", "ice troll", "water troll",
        "red dragon", "black dragon", "blue dragon", "white dragon", "gray dragon",
        "silver dragon", "orange dragon", "lizard", "lichen", "crocodile",
        "baby crocodile", "floating eye", "rothe", "leocrotta", "jaguar", "python",
        "raven", "centaur",
    ))

    def _meal_corpse(self, observation, nh):
        """A visible safe corpse on or next to her. 'here' means she is standing on it."""
        low = bytes(observation["message"]).split(b"\0", 1)[0].decode("latin-1", "replace").lower()
        if "corpse" in low and any(name in low for name in self._MEALS):
            return "here"
        glyphs = observation["glyphs"]
        y = int(observation["blstats"][nh.NLE_BL_Y])
        x = int(observation["blstats"][nh.NLE_BL_X])
        body = nh.GLYPH_BODY_OFF
        steps = {
            (0, 0): "here",
            (-1, -1): "y", (-1, 0): "k", (-1, 1): "u",
            (0, -1): "h", (0, 1): "l",
            (1, -1): "b", (1, 0): "j", (1, 1): "n",
        }
        height, width = glyphs.shape

        def meal_at(yy, xx):
            if not (0 <= yy < height and 0 <= xx < width):
                return False
            glyph = int(glyphs[yy, xx])
            if not (body <= glyph < body + nh.NUMMONS):
                return False
            name = nh.permonst(glyph - body).mname.lower()
            return name in self._MEALS or name.endswith(("worm", "dragon", "troll", "giant", "hound"))

        for (dy, dx), key in steps.items():
            if meal_at(y + dy, x + dx):
                return key
        for dy in range(-2, 3):
            for dx in range(-2, 3):
                if max(abs(dy), abs(dx)) != 2 or not meal_at(y + dy, x + dx):
                    continue
                step = steps.get((int(dy > 0) - int(dy < 0), int(dx > 0) - int(dx < 0)))
                if step:
                    return step
        return None

    def _zap_threat(self, observation, action):
        """Sleep or cold a green slime or purple worm beside her. She has no wand of fire,
        and a slime's touch is fatal once she is already fainting."""
        from nle import nethack as nh
        if getattr(self, "_sword_phase", None):
            return action
        raw = bytes(observation["message"]).split(b"\0", 1)[0].decode("latin-1", "replace")
        low = raw.lower()
        actions = list(nh.ACTIONS)

        def idx(ch):
            if isinstance(ch, str):
                ch = ord(ch)
            return actions.index(int(ch))

        phase = getattr(self, "_zap_phase", None)
        if phase == "tool":
            if "what do you want" in low:
                self._zap_phase = "dir"
                print(f"ZAP tool {chr(self._zap_letter)}", flush=True)
                return idx(self._zap_letter)
            self._zap_phase = None
            if "nothing happens" in low:
                self._zap_dead = getattr(self, "_zap_dead", set())
                self._zap_dead.add(getattr(self, "_zap_letter", None))
            return action
        if phase == "dir":
            self._zap_phase = None
            if "direction" in low:
                print(f"ZAP dir {self._zap_dir}", flush=True)
                return idx(self._zap_dir)
            if "nothing happens" in low:
                self._zap_dead = getattr(self, "_zap_dead", set())
                self._zap_dead.add(getattr(self, "_zap_letter", None))
            return action
        if any(observation["misc"]) or b"amulet of yendor" not in observation["inv_strs"].tobytes().lower():
            return action
        now = int(observation["blstats"][nh.NLE_BL_TIME])
        if now < getattr(self, "_zap_until", 0):
            return action
        glyphs = observation["glyphs"]
        y = int(observation["blstats"][nh.NLE_BL_Y])
        x = int(observation["blstats"][nh.NLE_BL_X])
        steps = {
            (-1, -1): "y", (-1, 0): "k", (-1, 1): "u",
            (0, -1): "h", (0, 1): "l",
            (1, -1): "b", (1, 0): "j", (1, 1): "n",
        }
        height, width = glyphs.shape
        cmap = nh.GLYPH_CMAP_OFF
        water = {cmap + 32, cmap + 34, cmap + 38, cmap + 41}

        def cell(dy, dx):
            yy, xx = y + dy, x + dx
            if not (0 <= yy < height and 0 <= xx < width):
                return None
            return int(glyphs[yy, xx])

        def is_mon(g):
            if g is None:
                return False
            if 0 <= g < nh.NUMMONS:
                return True
            # Rodney is usually the invisible glyph, so a normal zap never sees him.
            return bool(getattr(self, "_rodney", False) and g == nh.GLYPH_INVIS_OFF)

        def walkable(g):
            if g is None or is_mon(g) or g in water:
                return False
            return not (cmap <= g <= cmap + 11)

        monsters = []
        for (dy, dx), key in steps.items():
            g = cell(dy, dx)
            if is_mon(g):
                if g == nh.GLYPH_INVIS_OFF:
                    monsters.append((30, key, "wizard of yendor", 0))
                else:
                    mon = nh.permonst(g)
                    monsters.append((mon.mlevel, key, mon.mname.lower(), int(mon.mresists)))
        if not monsters:
            return action
        hp = int(observation["blstats"][nh.NLE_BL_HP])
        hpmax = max(1, int(observation["blstats"][nh.NLE_BL_HPMAX]))
        petrify = {"cockatrice", "chickatrice", "green slime"}
        serious = [m for m in monsters if m[0] >= 5 or m[2] in petrify]
        crowded = len(monsters) >= 2 or hp * 2 < hpmax
        if not crowded and not serious:
            return action
        found_level, found_key, found_name, _resists = min(
            serious or monsters,
            key=lambda m: (m[2] not in petrify, -m[0]),
        )
        found = (found_key, found_name)
        letter = None
        for kind in ("wand of sleep", "wand of cold", "wand of striking", "wand of lightning", "wand of magic missile"):
            for inv_letter, row in zip(observation["inv_letters"], observation["inv_strs"]):
                if not inv_letter:
                    continue
                name = bytes(row).split(b"\0", 1)[0].decode("latin-1", "replace").lower()
                if kind in name and "(0:0)" not in name and int(inv_letter) not in getattr(self, "_zap_dead", ()):
                    letter = int(inv_letter)
                    break
            if letter is not None:
                break
        if letter is None:
            return action
        self._zap_phase = "tool"
        self._zap_letter = letter
        self._zap_dir = found[0]
        self._zap_until = now if getattr(self, "_rodney", False) else now + 1
        print(f"ZAP {found[1]} {found[0]}", flush=True)
        return idx(nh.Command.ZAP)

    def _sword(self, observation, action):
        """The live late game is this bot. A horned devil's bullwhip drops Excalibur
        on the current square and the next agreed key is another melee swing."""
        from nle import nethack as nh
        raw = bytes(observation["message"]).split(b"\0", 1)[0].decode("latin-1", "replace")
        low = raw.lower()
        actions = list(nh.ACTIONS)

        def idx(ch):
            return actions.index(ord(ch) if isinstance(ch, str) else int(ch))

        phase = getattr(self, "_sword_phase", None)
        if phase == "letter":
            self._sword_phase = None
            if "what do you want to wield" in low:
                print(f"SWORD letter {chr(self._sword_letter)}", flush=True)
                return idx(self._sword_letter)
            return action
        if "pick up what?" in low:
            screen = bytes(observation["tty_chars"]).decode("latin-1", "replace").lower()
            for line in screen.splitlines():
                stripped = line.strip()
                if "excalibur" in stripped and len(stripped) > 4 and stripped[1:4] == " - ":
                    self._sword_phase = "wield"
                    print(f"SWORD menu {stripped[0]}", flush=True)
                    return idx(stripped[0])
            self._sword_phase = None
            return idx("\x1b")
        if phase == "wield" and not any(observation["misc"]):
            pack = []
            for letter, row in zip(observation["inv_letters"], observation["inv_strs"]):
                if not letter:
                    continue
                pack.append((int(letter), bytes(row).split(b"\0", 1)[0].decode("latin-1", "replace").lower()))
            if any("cockatrice corpse" in name and "weapon in hand" in name for _, name in pack):
                self._sword_phase = None
                return action
            for letter, name in pack:
                if "excalibur" in name and "weapon in hand" not in name:
                    self._sword_phase = "letter"
                    self._sword_letter = letter
                    print("SWORD wield", flush=True)
                    return idx("w")
            self._sword_phase = None
        if "yanks" in low and "excalibur" in low and "from your" not in low:
            if observation["misc"][2]:
                return idx(" ")
            self._sword_phase = "wield"
            print("SWORD pickup", flush=True)
            return idx(",")
        return action

    def _act_body(self, observation):
        stats = observation['blstats']
        branch = int(stats[23])
        if branch==1:self._return_portal.observe(observation)
        if self._book_route is not None or (branch == 1 and self._driver is not None and
                any(word in observation['inv_strs'].tobytes().lower() for word in (b'papyrus spellbook',b'book of the dead'))):
            from nle import nethack as nh
            from lamp_core.ritual_expedition.expedition_inventory import known_inventory
            if self._book_route is None:
                from lamp_core.ritual_expedition.field_expedition import FieldExpedition
                from lamp_core.ritual_expedition.inner_sanctum import TowerRoute
                from lamp_core.ritual_expedition.invocation_lift import InvocationLift
                from lamp_core.ritual_expedition.ritual_recovery import RitualRecovery
                from lamp_core.ritual_expedition.ritual_guard import RitualGuard
                self._book_route = FieldExpedition(self._driver, observation, fresh_driver=True)
                self._book_route.tower = TowerRoute()
                self._book_route.journey.tower = self._book_route.tower
                if self._expedition is not None:
                    self._book_route.known.update(self._expedition.identifications)
                    self._book_route.wands.empty.update(self._expedition.wands.empty)
                scout = self._driver._agent
                fighter = self._book_route.driver._agent
                fighter.last_prayer_turn, fighter.prayer_failed, fighter.prayer_hold_until = (
                    scout.last_prayer_turn, scout.prayer_failed, scout.prayer_hold_until)
                manager = fighter.inventory.item_manager
                manager.glyph_to_object.update(self._book_route.known)
                manager.object_to_glyph.update({obj: glyph for glyph,obj in self._book_route.known.items()})
                self._book_lift, self._book_recovery, self._book_guard = InvocationLift(), RitualRecovery(), RitualGuard()
                from lamp_core.ritual_expedition.sanctum_arms import SanctumArms
                from lamp_core.ritual_expedition.sanctum_approach import SanctumApproach
                self._west_fighter,self._approach=SanctumArms(),SanctumApproach()
                self._west_entered=False
                from lamp_core.ritual_expedition.middle_tower import MiddleTower
                self._middle_tower=MiddleTower(('----------------------------.', '|.....|.S....|.............|.', '|.....|.-------S--------S--|.', '|.....|.|.........|........|.', '|..-S--S|.........|........|.', '|..|....|.........|------S-|.', '|..|....|.........|.....|..|.', '|-S-----|.........|.....|..|.', '|.......|.........|S--S--..|.', '|.......|.........|.|......|.', '|-----S----S-------.|......|.', '|............|....S.|......|.', '----------------------------.'),True,False)
                from lamp_core.ritual_expedition.harvest_guard import HarvestGuard
                self._harvest_guard=HarvestGuard(True,False)
                self._harvest_dest=None
                from lamp_core.ritual_expedition.carrier_petrifier import CarrierPetrifier
                self._carrier_petrifier=CarrierPetrifier(True,False)
                from lamp_core.ritual_expedition.carrier_provisions import CarrierProvisions
                self._carrier_provisions=CarrierProvisions(2,True,False)
                from lamp_core.ritual_expedition.carrier_relics import CarrierRelics
                self._carrier_relics=CarrierRelics('maze')
                from lamp_core.ritual_expedition.maze_exit_survey import MazeExitSurvey
                self._exit_survey=MazeExitSurvey(True)
                from lamp_core.ritual_expedition.maze_carrier import MazeCarrier
                self._maze_carrier=MazeCarrier(False)
                from lamp_core.ritual_expedition.amulet_trail import AmuletTrail
                self._amulet_trail=AmuletTrail(False)
                from lamp_core.ritual_expedition.royal_encounter import RoyalEncounter
                self._royal=RoyalEncounter(5)
                from lamp_core.ritual_expedition.temple_door_survey import TempleDoorSurvey
                self._door_survey=TempleDoorSurvey(False,True)
                from lamp_core.ritual_expedition.ritual_petrifier import RitualPetrifier
                self._ritual_hunt = RitualPetrifier(True)
                from lamp_core.ritual_expedition.postbook_petrifier import PostbookPetrifier
                self._book_petrifier = PostbookPetrifier(True)
            identified = known_inventory(observation, self._book_route.driver, self._book_route.known)
            t=self._book_route.tower
            middle=self._middle_tower.key(identified,self._return_portal,self._book_route)
            if middle is not None:return nh.ACTIONS.index(middle)
            portal=self._return_portal.key(identified,self._book_route,self._carrier_relics,self._expedition)
            if portal is not None:return nh.ACTIONS.index(portal)
            guarded=self._harvest_guard.key(identified,self._book_route,self._carrier_petrifier)
            if guarded is not None:return nh.ACTIONS.index(guarded)
            if self._carrier_relics.dropped and self._carrier_petrifier.acquired>=0:
                from lamp_core.ritual_expedition.endgame import text
                message=text(identified['message']).lower()
                if int(stats[20])-self._carrier_petrifier.acquired<=40 and self._carrier_petrifier.replacements and 'where do you want to be teleported' in message:
                    return nh.ACTIONS.index(27)
            leaving=self._carrier_relics.key(identified,t)
            if leaving is not None:return nh.ACTIONS.index(leaving)
            if (self._book_route.return_trip is not None and t.sanctum is not None and branch==1
                    and int(stats[24])<t.sanctum[1]-2 and self._book_route.return_trip.terrain_view.stage is not None):
                return self._book_route.act(observation)
            stone=self._carrier_petrifier.key(identified,t,self._carrier_relics)
            if stone is not None:return nh.ACTIONS.index(stone)
            provisions=self._carrier_provisions.key(identified,t,self._carrier_relics)
            if provisions is not None:return nh.ACTIONS.index(provisions)
            carrier=self._maze_carrier.key(identified,t)
            if carrier is not None:return nh.ACTIONS.index(carrier)
            explore=self._exit_survey.key(identified,t)
            if explore is not None:return nh.ACTIONS.index(explore)
            trail=self._amulet_trail.key(identified,t)
            if trail is not None:return nh.ACTIONS.index(trail)
            here=tuple(map(int,stats[23:25]))
            layout=t.layouts.get(here)
            if here==t.sanctum and layout is not None:
                top,left=layout[1]
                self._west_entered |= int(stats[0])<=left+32
                if self._west_entered:
                    priest_action=self._royal.key(identified,t,self._door_survey)
                    if priest_action is not None:return nh.ACTIONS.index(priest_action)
                    if self._door_survey.initial and not self._door_survey.prompts:
                        y,x=int(stats[1]),int(stats[0]);g=identified['glyphs']
                        close=g[max(0,y-1):y+2,max(0,x-1):x+2]
                        if self._west_fighter.letter is not None or self._west_fighter.invisible is not None or (close<nh.NUMMONS).sum()>1:
                            action=self._west_fighter.key(identified,t)
                            if action is not None:return nh.ACTIONS.index(action)
                    gate=self._door_survey.key(identified,t)
                    if gate is not None:return nh.ACTIONS.index(gate)
                    fighting=self._west_fighter.key(identified,t)
                    if fighting is not None:return nh.ACTIONS.index(fighting)
            hunt_key=self._ritual_hunt.key(identified,self._book_route.tower)
            if hunt_key is not None:return nh.ACTIONS.index(hunt_key)
            key = self._book_lift.key(identified)
            if key is None:
                key = self._book_petrifier.key(identified)
            if key is None:
                key = self._book_recovery.key(identified)
            if key is None:
                key = self._book_guard.key(observation,identified,self._book_route.driver)
            if key is not None:
                return nh.ACTIONS.index(key)
            return self._book_route.act(observation)
        if branch == 2 and self._last_main is not None:
            self._mine_entry = self._last_main
        self._last_main = ((0, int(stats[24])), (int(stats[1]), int(stats[0]))) if branch == 0 else None
        if self._driver is not None and self._probe is None:
            branch, floor = map(int, observation['blstats'][23:25])
            carrying_holder = b'7 candles attached' in observation['inv_strs'].tobytes().lower()
            old_gehennom = self._last_gehennom
            self._last_gehennom = floor if branch == 1 else None
            if (branch == 1 and carrying_holder and not self._survey_started and old_gehennom is not None
                    and 15 <= old_gehennom <= 22 and floor == old_gehennom + 1):
                # Start the first adjacent deep-floor survey with its own map and tactical commands.
                # The previous jump, mining mission and digging dialogs are complete.
                self._expedition = None
                self._survey_started = True
            if branch==6 and floor==3 and carrying_holder and not self._lower_tower_exit:
                self._lower_tower_exit=True
                # A tower operation can suspend the normal driver's dialog generator for hundreds of turns.
                # Clear those UI intentions once, retaining the learned item identities and prayer state below.
                self._expedition=None
            if self._expedition is None and (branch == 6 or carrying_holder):
                raw = observation['inv_strs'].tobytes().lower()
                if b'orb of fate' in raw and (b'silver bell' in raw or b'bell of opening' in raw):
                    from lamp_core.tower_expedition.tower_junction import TowerExpedition
                    self._expedition = TowerExpedition()
                    from lamp_core.tower_wizard.mining_provisions import MineMemory
                    self._expedition.mine_memory = MineMemory()
                    self._expedition.mine_memory.entry = self._mine_entry
                    from lamp_core import jf_config
                    scout = self._driver._agent
                    known = dict(scout.inventory.item_manager.glyph_to_object)
                    previous_prayer = scout.last_prayer_turn, scout.prayer_failed, scout.prayer_hold_until
                    self._driver.reset(observation)
                    fighter = self._driver._agent
                    fighter.last_prayer_turn, fighter.prayer_failed, fighter.prayer_hold_until = previous_prayer
                    fighter.inventory.item_manager.glyph_to_object.update(known)
                    fighter.inventory.item_manager.object_to_glyph.update({obj: glyph for glyph, obj in known.items()})
                    self._expedition.identifications.update(known)
                    jf_config.QUEST_KIT = jf_config.QUEST_ARMOR = False
                    jf_config.VALLEY_LOTTERY = False
            if self._expedition is not None:
                return self._expedition.act(observation, self._driver)
        from lamp_core import jf_config
        if self._driver is not None and self._probe is None and (self._probe_ident or '').startswith('val') and not jf_config.QUEST_KIT:
            message = bytes(observation['message']).lower()
            is_wish = b'for what do you wish' in message or b'you may wish for an object' in message
            source = getattr(self._driver, '_agent', None)
            if is_wish and source is not None and getattr(source, 'wish_source', None) != 'lamp':
                from lamp_core import tele_route
                dive = source.global_logic.dive
                is_castle_wand = tele_route._wand_source(source)
            else:
                is_castle_wand = False
            if is_castle_wand:
                jf_config.QUEST_KIT = jf_config.QUEST_ARMOR = True
                jf_config.VALLEY_LOTTERY = False
            else:
                return self._driver.act(observation)
        b = observation['blstats']
        if (int(b[23]) == 1 and int(b[24]) >= 2 and b'Orb of Fate' in observation['inv_strs'].tobytes()):
            from lamp_core.late_expedition.gehennom_journey import GehennomJourney
            import nle.nethack as nh
            if getattr(self, '_deep_journey', None) is None:
                self._deep_journey = GehennomJourney()
            from lamp_core import power_route
            self._deep_journey.confirmed_control = power_route.tc_active(self._driver._agent)
            key = self._deep_journey.key(observation)
            if key is not None:
                return nh.ACTIONS.index(key)
        if int(observation['blstats'][23]) in (1, 2, 6):
            from lamp_core.artifact_loot import ArtifactLoot
            import nle.nethack as nh
            if getattr(self, '_artifact_loot', None) is None:
                self._artifact_loot = ArtifactLoot()
            key = self._artifact_loot.key(observation)
            if key is not None:
                return nh.ACTIONS.index(key)
        if int(observation['blstats'][23]) == 6 or (int(observation['blstats'][23]) == 1 and int(observation['blstats'][24]) >= 9):
            from lamp_core.tower_route import TowerRoute
            import nle.nethack as nh
            if getattr(self, '_tower_route', None) is None:
                self._tower_route = TowerRoute()
            key = self._tower_route.key(observation)
            if key is not None:
                return nh.ACTIONS.index(key)
        if int(observation['blstats'][12]) == -5 or getattr(self, '_astral_offering', None) is not None:
            from lamp_core.astral_finish import AstralOffering
            import nle.nethack as nh
            if getattr(self, '_astral_offering', None) is None:
                self._astral_offering = AstralOffering()
            key = self._astral_offering.key(observation)
            if key is not None:
                return nh.ACTIONS.index(key)
        if b'amulet of yendor' in observation['inv_strs'].tobytes().lower():
            from lamp_core.ascent_route import AscentRoute
            import nle.nethack as nh
            if getattr(self, '_ascent_route', None) is None:
                self._ascent_route = AscentRoute()
            key = self._ascent_route.key(observation)
            if key is not None:
                return nh.ACTIONS.index(key)
        if self._probe is not None:
            import nle.nethack as nh
            from nle.nethack import actions as A
            actions = tuple(nh.ACTIONS)
            if self._probe == 0:
                self._probe = 1
                return actions.index(A.Command.ATTRIBUTES)
            if self._probe == 1:
                try:
                    self._probe_ident = roles.attributes_identity(observation) or self._probe_ident
                except Exception:  # noqa: BLE001
                    pass
                self._probe = 2
                return actions.index(A.Command.ESC)
            self._probe = None
            self._start(observation, self._probe_ident)
        action = self._driver.act(observation)
        journey = getattr(self, '_deep_journey', None)
        import nle.nethack as nh
        if journey is not None and journey.skip_legacy_descent(observation, int(nh.ACTIONS[action])):
            return nh.ACTIONS.index(nh.Command.ESC)
        return action

    def close(self):
        if self._book_route is not None:
            self._book_route.close()
        for driver in self._drivers.values():
            driver.close()


def make_agent():
    return Bot()
