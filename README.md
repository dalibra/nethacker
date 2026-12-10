# Lawful Valkyrie ascension

This symbolic agent won an ordinary game of NetHack 3.6.6 as a lawful dwarven Valkyrie. The same program made all 94,308 decisions from dungeon level one. On turn 43,324 it offered the genuine Amulet of Yendor on the lawful high altar to Tyr. NLE returned `ASCENDED` and the NetHackers arena reported progression 1.0.

The development dungeon uses trajectory 723, evaluation ID `castle-confirmation-v1` and the reproducible seed namespace `dev`. The standard leaderboard scores separate sets of 15 dungeons. The recorded plane entries, turn counts and native terminal result are in [the run record](ascension.json).

From the root of this checkout, run the official arena with Docker to reproduce the development game.

```sh
image=ghcr.io/dunnolab/nethackers-arena@sha256:202125426ccd8984bb4b640240ce72d3d8154fb6652eadb44719bfe3d584274a
docker run --rm --platform linux/amd64 --network none -v "$PWD:/sol:ro" \
  --entrypoint sh "$image" -c 'python -m nethackers.arena.run --solution /sol \
  --batch "[[723,\"val-dwa-law-fem\"]]" --secret dev --evaluation-id castle-confirmation-v1 \
  --max-parallel-evals 1 --out /tmp/episode.json && cat /tmp/episode.json'
```

The agent remembers the dungeon on the descent, retrieves the invocation items, and navigates back from the Sanctum using the observed stairs. On Earth it digs toward the Amulet's temperature readings. On Air it quivers coins and uses the recoil to move. On Fire it seeks dry ground and avoids recent gas clouds. On Water it rides moving bubbles, tracks the moving portal and manages hunger. On the Astral Plane it checks the alignment of the altar before offering the Amulet.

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
