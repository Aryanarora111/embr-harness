# Mission, home, and contact

## What to look at

| File | Why |
|---|---|
| `embr_twin/mission/executive.py` | State machine, return, home check |
| `embr_twin/mission/localizer.py` | Filter, lasting GPS error, `REPEATS` |
| `embr_twin/mission/ground.py` | Slope memory around home |
| `embr_twin/mission/targets.py` | Register once, reject repeats |
| `embr_twin/mission/coverage.py` | Search coverage |
| `embr_twin/eval/mission.py` | Judge. Truth is allowed here |
| `embr_twin/api/session.py` | Dashboard mission metrics |
| `embr_twin/tests/test_mission.py` | Existing mission tests |
| `embr_harness/state/handoffs/2026-12-26_driver_and_mission.md` | Latest mission results |
| `docs/missions/README.md` | Older 23 of 24 claim |

## Mission loop

```text
PREFLIGHT -> SET_HOME -> DEPART -> SEARCH -> CONFIRM -> APPROACH -> INSPECT -> REGISTER -> STOW -> RESUME
SEARCH -> RETURN -> HOME_CHECK -> COMPLETE
any state -> FAULT or RETURN_FAILED
```

The probe sits under the chassis. Inspect means drive over the spot. While the probe is out, safety zeros motion.

Thermal bins currently carry a sample range. A real camera gives a bearing only. That field replacement is a later sensor job. Do not pretend the current thermal model is a camera.

## Home rules already in the code

- Judge home: true pose within `HOME_M = 1.0`, speed at most `STILL_M_S = 0.05`, state COMPLETE.
- Mission claim: estimate within `home_tolerance_m = 0.6`, and `gap + 2.6 * sigma <= home_radius_m`.
- `HOME_SIGMA = 0.32`, `HOME_ROUNDS = 5` in the current file. The handoff text said six tries after the false-claim fix. Read the code, not the older sentence, before changing the number.
- Witness fixes while standing. The receiver can veto a home claim.
- Do not loosen these to raise success.

## Contact rules already in the code

- `LEANING_S = 10.0` in `eval/mission.py`: longer than this is reported beside success.
- Success formula today: home ok, enough unique spots, at least one genuine repeat rejection, no false, no double. Contact is absent from that formula.
- LOCAL-RUN seed 11: success with 29.96 s contact.

## Return failure modes to separate

When a mission fails on the way home, log which of these happened:

1. Planner `no_route` for more than 30 s.
2. Slip or stall, wheels turn, body stays.
3. Long lean on a log or rock.
4. Rover reaches the believed home, home check never proves it.
5. Time budget + 300 s expires.

A3b is mostly class 1 to 3. A2c is mostly class 4.

## Seed 11 replay

```bash
python -m embr_twin mission --seeds 1 --seed-base 11 --workers 1 --out runs/mission_seed11
```

The Mac watch used dashboard scenario `quail-search`, classical. The headless seed-11 command is the reproduce path. Check the dashboard recording `quail-search-11-classical-1226040225-417091` if it is still under `runs/mission_control`. If the two runs differ, trust the headless judge and say so.

Expected LOCAL-RUN facts to reproduce: 3 registered, 13 repeats rejected, home about 0.42 m, contact about 30 s.

## What good looks like

- A clean success has contact at or under the declared lean line.
- A wedged or leaning run is a named failure, not a quiet success.
- Home stays a 1 m truth check.
- Development worlds do not get worse.
- A new public claim uses unused seeds.

## Do not

- Give the executive the true hotspot list.
- Count a COMPLETE from the mission report without the truth home check.
- Reuse seeds 7,000,000 to 7,000,023 for a new claim.
- Reuse GPS draws 30 to 104 for a new claim.
