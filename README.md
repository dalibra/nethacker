# Lawful Valkyrie pilgrimage

A single agent played a lawful dwarven Valkyrie from dungeon level one through the Sanctum and all five elemental endgame levels. On turn 44,385 it offered the genuine Amulet of Yendor on Tyr's lawful high altar. NLE ended the game with `ASCENDED` (15), and the local NetHackers arena recorded progress 1.0. This independent run began on an unselected ordinary start. The agent chose all 118,489 actions from observations. [Run record](ascension.json)

The development case uses dungeon 63, seed namespace `dev`, and evaluation ID `quest-sinks-1`. Every action in the winning run matched an independently verified native trajectory. The SHA-256 of the uncompressed sequence of one-byte NLE action indices is `edae5c3f2836fd7c7f3ec3fe93ddbf00e9999d6b30c06579a324e8f0c9bb61a3`. Repeated natural starts on this dungeon can produce a different encounter on level 14. A captain can appear next to the Valkyrie when she falls through the floor. The tournament uses separate sets of 15 dungeons.

| First entry | Game turn | Hit points |
| --- | ---: | ---: |
| Earth | 43,899 | 131 |
| Air | 43,958 | 131 |
| Fire | 44,105 | 40 |
| Water | 44,212 | 131 |
| Astral | 44,344 | 131 |
| Offering to Tyr | 44,385 | 31 |

The agent remembers stairs during the descent, recovers the invocation items, and opens the way into the Sanctum. On the way home it reuses observed stairs, protects its pick-axe, and manages food. At the elemental planes it uses digging, levitation, recoil and the moving portal. [Return strategy](nhbot/return_pilgrimage63.py)

The Astral combat tree learned 70 tactical decisions from one development traversal. It first aims for the central temple. Distances are relative to the entrance and altar positions on the published Astral layout. It uses nearby glyphs, recent actions, hit points and conditions to choose movement or equipment actions. A blind hero can remove a levitation ring to feel the altar. The agent compares the altar alignment reported by the game to its own alignment before offering the Amulet recovered from the Sanctum. Other assignments of alignments to temples have not been independently won with this tree. [Astral policy](astral_guidance.py) · [Decision tree](court_tree.json)

From the repository root, this command starts the development case in the pinned official arena image.

```sh
image=ghcr.io/dunnolab/nethackers-arena@sha256:202125426ccd8984bb4b640240ce72d3d8154fb6652eadb44719bfe3d584274a
docker run --rm --platform linux/amd64 --network none -v "$PWD:/sol:ro" \
  --entrypoint sh "$image" -c 'python -m nethackers.arena.run --solution /sol \
  --batch "[[63,\"val-dwa-law-fem\"]]" --secret dev --evaluation-id quest-sinks-1 \
  --max-parallel-evals 1 --out /tmp/episode.json && cat /tmp/episode.json'
```

The solution exports `make_agent()` from `bot.py`. The main engine descends from AutoAscend. The Healer and Samurai retain the five specialist engines used by the inherited identity routing. The solution manifest lists parent programs, influences, and the license files for the reused engines and NetHack room layouts. [Lineage and licenses](nethackers.solution.json)
