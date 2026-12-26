# Current state

Evidence classes used here: **LOCAL-RUN** means re-executed on this Mac on 26 December 2026. **HISTORICAL** means a PR or handoff number that was not re-run in that Mac session. **SOURCE-REPORTED** means a repo document says it.

## What PR 2 already is

PR 2, `EMBR twin: one connected system, dashboard, forecasts, training and handoff`, combines the work after 10 December onto `claude/project-thread-tnmvma`.

Built, according to the repo and CI:

- 1 m NRCan lidar ground for the campus to Quail Ridge corridor
- Mapped trees from the 2018 lidar
- Pine Trail from OpenStreetMap / Overture, 1180 m, `SOURCE-REPORTED`
- Estimated rover `embr_estimated`, about 50 kg from CAD, nothing weighed
- Classical planner, safety supervisor, search mission, dashboard
- Forecasts, calibration fit on simulated logs, training pipeline
- `python -m embr_twin check` as the headless chain check

Defaults: `embr_twin/defaults.py` → rover `embr_estimated`, prior `quail_ridge_corridor_v2`.

## What the Mac run showed

These are LOCAL-RUN results from `~/embr-qualridge-pr2`.

### Setup

- Python 3.12 venv, MuJoCo 3.17.0, `embr_local_sim` from AutoBot `b5c751fd`
- 1 m DEM loaded: 3361 x 4061, status `REAL_1M_BARE_EARTH`
- Pine Trail loaded: 297 points, 1180.0 m

### Two planner drives

Command: `python -m embr_twin drives --episodes 2 --workers 1 --policy planner --seed-base 3000000`

| Seed | Outcome | Time | Notes |
|---|---|---|---|
| 3000000 | success | 92.4 s | 24.8 m goal, 0 contact, `stuck: true` |
| 3000001 | timeout | 150 s | 33.9 deg patch, still 12.9 m from goal, 322 contact steps on `obs_rock78`, 4 recoveries, `stuck: true` |

Both rows carry `stuck: true`, including the success. Inspect the stuck flag before treating it as a failure count.

### Pine Trail corridor, one dry day

Command: `python -m embr_twin.eval.corridor --days 1 --jobs 1`

- 1180 m, 45 legs, 42 legs succeeded, **3 helps**, 1.37 h simulated
- Helps: `no_progress` at 29.0 m, 248.5 m, 773.5 m
- Median off-trail 0.46 m
- Legs that leaned on an obstacle: 6.2 s, 9.4 s, 7.4 s, and 12.2 s near 1134.5 m
- Corridor limits, from `eval/corridor.py`: rocks and logs are drawn anew each 28 m leg; battery is not modelled; obstacle memory and the position filter restart each leg

### Live search mission, seed 11

Dashboard scenario `quail-search`, classical, 1x then left running.

- COMPLETE, success true
- 3 of 3 hot spots, 0 false, 0 double
- 13 repeats rejected
- 100% of the 14 m by 12 m area seen
- Home error 0.42 m
- Time 834 s, path 165 m
- **Obstacle contact time 29.96 s**
- Position estimate error 0.45 m
- The mission registered spots, then kept seeing heat tracks up to track 33 before returning

The mission loop works. Success still allows a long contact.

### Training smoke

- PPO smoke: 0.5 min, policy 0/2, planner 1/2, saved `runs/local_train_smoke_ppo/model.zip`
- SAC smoke: 0.3 min, policy 0/2, planner 1/2, saved `runs/local_train_smoke_sac/model.zip`

The train/save/load path works on this Mac. The smoke policies are not drivers.

## What the older docs still say

HISTORICAL, from PR 2 and the 26 December handoffs. Re-run before using any of these as a new claim.

- Drive odds with the slope fix: dry 80% (73-87) on the wider area; Pine Trail dry 83% (77-89)
- Mission claim on seeds 7,000,000 to 7,000,023: 23 of 24, older code, before the detour
- Last unused-world mission test in the driver handoff: normal GPS 14 of 15, poor GPS 13 of 15, lasting GPS error 8 of 20, no false home claim in 36
- Planner exam after the belly-reset rule: 62 of 88. Older 52/53 scores are not comparable
- Taught policy 30 of 88; after 100,000 PPO steps 16 and 17; correction network 49 and 50 against planner 53 on the older exam
- No released policy in `embr_twin/policies/`
- No gate is VERIFIED
- Independent test was Linux. This pack's Mac run is the first local check of PR 2 on this machine

## Boston year goal

From `~/embr/README.md`: remote control, navigate a simple space, find and log hotspots, operator can take the stick back. Simulation and real-world testing.

In simulation, stick, autonomy, search, and takeover exist. On the physical rover, none of that is demonstrated by this PR. January is the hardware window. Software can still make the sim honest and the January log useful.
