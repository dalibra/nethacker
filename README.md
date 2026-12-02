# Valkyrie quest route

A NetHack bot for the NetHackers arena. In an ordinary development game, saving gain-level potions until they covered the remaining levels let the lawful dwarf Valkyrie reach level 14, obtain the Norn's permission and enter the third floor of her Quest. The bot also uses the Castle drawbridge's musical feedback and changes armor before digging. In prepared games it retrieved the Bell of Opening and the Orb of Fate, collected the Book of the Dead from the Wizard, and escaped the Sanctum carrying the genuine Amulet. Its first full ascension from an ordinary start remains an open objective.

This version builds on dalibra's companion-feeding update and tabt's release. [Previous release](https://github.com/dalibra/nethacker/commit/c1834d2ab90fb52b89f43c9e49412394c850ef45) · [Upstream source](https://github.com/tabt/nethacker/tree/72dd9b522e45d91c4cfe28a534079ed9b90e2ea4)

The repository root is the solution: `bot.py` exposes `make_agent()` (the hub's verifier scores the repo root).

- `nhbot/` — the main engine, an AutoAscend descendant forked from daglar-dragomirov/nethacker's `pf_s25p`
  (vkurenkov's "jawfish" s25 line); MIT, see `LICENSE`.
- `pf_hg/`, `pf_hh/`, `pf_pa/`, `pf_v35/`, `pf_v25/` — specialist engines from the same lineage, routed per identity
  in `bot.py` (Healers, Samurai), as in daglar-dragomirov/nethacker@e29eb82 (`pf_pa`, `pf_v25`: no longer routed).
- `roles.py` — per-identity overrides of engine settings.
- `tools/` — evaluation helpers (not used by the bot): `sweep.py` (official `nethackers eval` over identities),
  `devrun.py` (native or in-container runs on held-out seeds with death diagnostics), `devcmp.py` (paired A/B
  comparison), `bands.py`, `summary.py`. They write to a workspace outside the repo (`$NH_WORK`, default: the
  repo's parent directory).

Changes over the parent engines are listed in `CHANGES.md`.
