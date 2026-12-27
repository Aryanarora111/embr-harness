# Acceptance, seeds, and commands

Work from `~/embr-qualridge-pr2` with the venv active and `PYTHONPATH` set to the repo root.

Commit under test: `026212f77758d0da721e18066e567d975556c0bb`.

## Setup check

```bash
python -m embr_twin check
./run_demo.sh --smoke
python -m pytest -q embr_twin/tests/test_mission.py embr_twin/tests/test_corridor.py embr_twin/tests/test_authority.py
```

## Seeds already used

From `ROADMAP.md`. Confirm the table again before a claim.

| Range | Use |
|---|---|
| 1M, 2M, 5M, 6M | spent |
| 3,000,000+ and 3,100,000+ | development drives and missions |
| 7,000,000 to 7,000,023 | mission claim, spent |
| 8,200,000+ | policy claim, unused |
| 9,100,000+ | forecast study `quail_ridge_v1` / `quail_ridge_gps_v1` |
| 9,500,000+ | development exams |
| 9,800,000+ | independent testing |
| 9,810,000 to 9,810,011 | independent missions, used |
| 9,820,000 to 9,820,059 | independent drives, used |
| GPS draws 0 to 11 | tune |
| GPS draws 30 to 104 | spent |
| GPS draws 105 and up | free for a new claim |
| 100,000,000+ and 200,000,000+ | teaching and practice |
| 210,000,000+ planner tuning ranges | spent 2026-12-26 |

A new public claim needs unused seeds. Development work may reuse 3,000,000+ and 3,100,000+.

## Study seed map

`quail_ridge_gps_v1` extends `quail_ridge_v1`, `seed_base` 9,100,000. `Study.seed(k, j)` is `seed_base + k * 1000 + j`.

| Draw | Seed of episode 0 |
|---|---|
| 0 | 9,100,000 |
| 11 | 9,111,000 |
| 34 | 9,134,000 |
| 37 | 9,137,000 |
| 41 | 9,141,000 |
| 105 | 9,205,000 |

Confirm with:

```bash
python -c "from embr_twin.forecast.study import Study; s=Study.load('quail_ridge_gps_v1');
print([(k, s.seed(k,0)) for k in (0,11,34,37,41,105)])"
```

A plain `python -m embr_twin mission --seed-base 9134000` uses the default rover and prior. It does **not** replay a GPS study draw. GPS worlds need the study draw: rover, prior, and GNSS unknowns.

## Reproduce the Mac findings

Seed 11 mission, default world:

```bash
python -m embr_twin mission --seeds 1 --seed-base 11 --workers 1 --out runs/mission_seed11
```

Expect LOCAL-RUN: 3 spots, repeats rejected, home near 0.42 m, contact near 30 s. Re-run before quoting.

Independent wedge seed:

```bash
python -m embr_twin mission --seeds 1 --seed-base 9810011 --workers 1 --out runs/mission_9810011
```

Two planner drives:

```bash
python -m embr_twin drives --episodes 2 --workers 1 --policy planner --seed-base 3000000
```

One dry corridor day:

```bash
python -m embr_twin.eval.corridor --days 1 --jobs 1 --out runs/corridor_mac_dry
```

Training chain:

```bash
python -m embr_twin train --recipe proof
```

## GPS and return-home diagnosis

Watch draws 34, 37 and 41 on `nominal`, then the lasting-error cases. The forecast runner starts at draw 0, so a full `--draws 42` is a long job. Prefer a one-draw reconstruction:

```bash
python - <<'PY'
from embr_twin.forecast.study import Study
from embr_twin.forecast.tasks import mission
st = Study.load("quail_ridge_gps_v1")
for k in (34, 37, 41):
    print(k, mission({"seed": st.seed(k, 0), "draw": st.draw("nominal", k)}))
PY
```

This matches `forecast/runner.py`: the mission task needs `seed` and the study `draw`. Do not invent rover values. One mission can take several minutes. Run the three draws one after another, as the only heavy job.

Tune GPS only on draws 0 to 11:

```bash
python -m embr_twin.forecast run --study quail_ridge_gps_v1 --task mission \
  --scenarios poor_gps,poor_drifting_gps --draws 12 --episodes 1 \
  --out runs/gps_tune_0_11
```

A new claim uses draws 105 and up, one mission per draw, in a new folder. Draws 30 to 104 stay spent.

## Exam places 3 and 6

```bash
python -m embr_twin exam --policy planner --draws 8 --out runs/exam_planner_places
```

Read `exam.json` for draws 3 and 6. Then watch those drives. `rover_readiness_v1` seed base is 9,500,000. Confirm the exam's own seed map in `rl/exam.py` before quoting a seed.

## Corridor B9

After continuity work, and only as the one heavy job:

```bash
python -m embr_twin.eval.corridor --days 6 --scenarios nominal,slippery,poor_gps --out runs/corridor
```

## Gate feedback, no signature

```bash
python3 embr_harness/harness.py status --brief
python3 embr_harness/harness.py check G_mission
```

## Dashboard

```bash
./run_demo.sh
```

Open the printed address. Scenario `quail-search` is the live search. After a code change, rebuild if `run_demo.sh` asks.

## Acceptance for this software pass

An item is done when:

1. The named command was run on this Mac.
2. The result file is under `runs/`.
3. Tests that cover the change pass.
4. Controllers still do not read truth.
5. Home stays 1 m.
6. The handoff uses LOCAL-RUN for the new numbers.
7. No gate is called VERIFIED.
8. `NEXT_PROMPT_CONTEXT.md` names the next item.

## Do not run in this pass

- `--recipe quail_ridge`
- policy claim on 8,200,000+
- a new mission claim on spent seeds
- `harness verify` or any signature
- two heavy jobs at once
