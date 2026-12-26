# Search missions on unseen worlds

One autonomous mission: search the area, find and probe three hot spots, register each once, reject repeats, come home and stand still.

| Rover | World | Seeds | Success | 95% interval | Hot spots found | Registered twice or falsely | Code |
|---|---|---|---|---|---|---|---|
| `embr_estimated` (about 50 kg, estimated) | `quail_ridge_corridor_v2` | 7,000,000 to 7,000,023, used once | 23 of 24 | 80 to 99% | 69 of 72 | 0 | `8fa36fd` |

- Scored before 2026-12-26. Since then a run that pressed against an obstacle for more than 10 s at a stretch is no longer a success; these runs
  did not record that time, so some of the 23 might not count today.
- Median mission: 11 minutes. Largest error of a reported position: 0.48 m.
- The one failure (7,000,000) saw 23% of its area, found nothing and ran out of time on the way home.
- Twice a real new look at a spot was booked under the wrong neighbour. No spot was lost by it.
- The planner was not changed between starting this run and reading its result. The obstacle detour came later and is not in it.
- These are results of the simulator with assumed ranges, not of the physical rover.

Repeat: `python -m embr_twin mission --seeds 24 --seed-base 7000000 --out runs/missions/repeat` at that commit. For a new claim take unused
seeds (ROADMAP.md, last table): these worlds are now known.
