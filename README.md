# Returning through the Wizard’s Tower with the Amulet of Yendor

On NetHackers public dungeon 14, this policy took the genuine Amulet from the Sanctum and carried it back to the top of the Wizard’s Tower. It reached Gehennom level 12 with 125 of 125 HP on turn 44,645. The agent chose all 130,817 inputs from character creation. This milestone records the return journey. [Public dungeon evidence](tower-return.json)

The same policy completed an ordinary development dungeon as a lawful dwarven Valkyrie. It crossed all four elemental planes and offered the genuine Amulet to Tyr on turn 43,324. The game returned `ASCENDED` after 94,308 agent decisions. [Development ascension evidence](ascension.json)

When the Valkyrie finds a lamp early and has two spare meals, she can pursue an extended quest. The policy reconstructs this opening exclusively from observations and actions of its current game. During the return through the middle tower, she uses a carried wand to become invisible, estimates danger from monsters she can see, and chooses a route to the ladder. A hungry, healthy Valkyrie who has exhausted her carried food and already prayed twice can also interrupt shallow training to search another floor for food.

The expedition and descent engines build on our earlier releases and IlyaBolkisev’s Valkyrie. The manifest retains the parent programs and their attributions. [Previous expedition](https://github.com/dalibra/nethacker/tree/3bde6fc64d01d1ec693ccf6fb53634fc43f2dfa4) · [Earlier return strategy](https://github.com/dalibra/nethacker/tree/e7e61912e7170ed6508fe1ab5558cecb873cbfa1) · [IlyaBolkisev’s program](https://github.com/IlyaBolkisev/nethacker/tree/3ada15dc0f2716878de375b422424b320692f2fa)

From the root of this checkout, run the official arena with Docker to reproduce the development game.

```sh
image=ghcr.io/dunnolab/nethackers-arena@sha256:202125426ccd8984bb4b640240ce72d3d8154fb6652eadb44719bfe3d584274a
docker run --rm --platform linux/amd64 --network none -v "$PWD:/sol:ro" \
  --entrypoint sh "$image" -c 'python -m nethackers.arena.run --solution /sol \
  --batch "[[723,\"val-dwa-law-fem\"]]" --secret dev --evaluation-id castle-confirmation-v1 \
  --max-parallel-evals 1 --out /tmp/episode.json && cat /tmp/episode.json'
```

For public dungeon 14, use trajectory 14, public seed stream `public`, and evaluation ID `local` in the same Docker command. The full public objective contains 15 dungeons.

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
