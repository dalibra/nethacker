# Lawful Valkyrie descent and ascension

On an ordinary NetHack 3.6.6 dungeon, this program played a lawful dwarven Valkyrie from character creation to the lawful high altar. It offered the genuine Amulet of Yendor to Tyr on turn 43,324. The game returned `ASCENDED` after 94,308 agent decisions. This development dungeon uses trajectory 723 and evaluation ID `castle-confirmation-v1`. The NetHackers public and verified competitions draw separate sets of 15 dungeons. [Recorded milestones and final result](ascension.json)

Two strategies follow the same observations until they propose different actions. When the Valkyrie has expedition equipment such as dragon scale mail or a wishing wand, she continues with the quest strategy. She also continues with that strategy when she can spare a meal for a companion showing signs of starvation. Otherwise she uses a descent strategy that eats carried food during prolonged weakness and leaves training once she has enough supplies, a digging tool and sufficient health.

The ascent strategy collects the invocation artifacts, carries the Amulet back through the dungeon, crosses the elemental planes and checks the alignment of the high altar. Its return route uses observed stairs and terrain. [Parent ascension strategy](https://github.com/dalibra/nethacker/tree/dc7b687f9e44dd0acb577ef8ed81b64f23bfb00a)

The descent engine includes IlyaBolkisev's handling of floor food and monster encounters, and our earlier changes to pet feeding and the conditions for leaving training. The manifest includes both lineages. [IlyaBolkisev's program](https://github.com/IlyaBolkisev/nethacker/tree/3ada15dc0f2716878de375b422424b320692f2fa) · [Earlier descent strategy](https://github.com/dalibra/nethacker/tree/c9c35e3da1c0f4cdc13fb537f306dc74a898afe5)

From the root of this checkout, run the official arena with Docker to reproduce the development game.

```sh
image=ghcr.io/dunnolab/nethackers-arena@sha256:202125426ccd8984bb4b640240ce72d3d8154fb6652eadb44719bfe3d584274a
docker run --rm --platform linux/amd64 --network none -v "$PWD:/sol:ro" \
  --entrypoint sh "$image" -c 'python -m nethackers.arena.run --solution /sol \
  --batch "[[723,\"val-dwa-law-fem\"]]" --secret dev --evaluation-id castle-confirmation-v1 \
  --max-parallel-evals 1 --out /tmp/episode.json && cat /tmp/episode.json'
```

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
