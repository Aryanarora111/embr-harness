# Driving and search missions, 2026-12-26

Simulation only, rover estimated from its CAD at about 50 kg. Old code is `3ad2e03`.

## Results
| Test | Old | New |
|---|---|---|
| Missions, poor GPS (3 to 6 m), 15 worlds not used for tuning | 4 | 9 |
| The same, but 90% of the GPS error lasts 1 to 10 minutes | 0 | 5 |
| Missions, normal GPS, same 15 worlds | 13 | 12 |
| Home claimed more than 1 m from home (a wider test found some, see the end) | 0 | 0 |
| Exam, 88 drives (8 places, 11 scenarios) | 53 | 62 |

The worlds are draws 30 to 44 of `forecast/studies/quail_ridge_gps_v1.json` (seeds 9,130,000 to 9,144,000), now spent. The new code ran on them
twice: first 10, 5 and 12, then again after the last check below went in. Nothing was tuned on them. On the 12 worlds used for tuning
poor GPS gave 9 and lasting errors 9, so expect less than the practice score. The first two rows together (14 of 30 against 4) are a clear
gain; 9 against 4 alone could still be partly luck, and 12 against 13 is no difference.

**Pine Trail end to end** (`python -m embr_twin.eval.corridor --days 4`): the new code needed 2 and 3 helps on two dry days over 1.18 km,
about 1.3 hours a trip. A first, cruder count (4 min per leg) gave 15 helps in 4 trips with the new code and 25 with the old.

## What changed
- **Finding home** (`mission/ground.py`): the rover leaves home straight for 4 m and remembers the slope of the ground. Coming back it lays
  the slope it feels over that and learns where it is. This follows work on terrain-aided navigation, such as Wheel-SLAM (arXiv 2211.03174).
- **GPS error that lasts** (`mission/localizer.py`): under trees a receiver is wrong the same way for minutes, so averaging does not help. The filter
  now holds that part as its own unknown and learns from the run how much lasts. The simulator can make such errors (`sensors.gnss_drift_s`).
- **Claiming home** (`mission/executive.py`): the filter must be sure, and the fixes heard while standing must not contradict it.
- **Exam drives** use the mission's position tracking (`autonomy/driver.py`). A rover set down on its belly is set down again nearby (`sim/reset.py`).
  This rule holds for every controller; exam scores from before it (53, 49, 30 of 88) must not be compared with later ones.
- **Calibration** (`calibration/`): friction, wheel torque and drag from 90 s of driving on a level field, within 5% on two simulated rovers. HANDOFF.md section 6.
- Mission results report contact with obstacles (`longest_contact_s`); `rover build` refuses a part far above its estimate.

## Tried, did not work
- Freeing a rover wedged at a log end (seed 9810011): four versions, all dropped. The lidar looks over a log of 12 cm radius, reversing is limited to 1 m
  of ground just driven, and turning slides the rover back. It needs a low sensor, a bumper or a view to the back (Q21).
- Steering by a smoothed position: 56 of 88 against 62.
- Exam place 3: the direct way crosses a 31 degree bank that friction 0.48 cannot hold. CORRECTED later the same day: the way round is 19 m and takes 72 s, not 85 m ([winter_field_and_proof](2026-12-26_winter_field_and_proof.md)).
- Weak motors (`weak_drive`): 0 of 88. No way of turning helped at 1.8 to 4 N m per wheel. It is a requirement: about 15 N m times the friction (Q13).

## Next
1. Of the 19 new missions that failed, 14 ran out of time on the way home, and worlds 34, 37 and 41 did so with normal GPS too: there the driving is the problem
   (ROADMAP.md A3b), not the position. Look at those first. Five came home but could not prove it; more remembered ground around home
   (a longer or a crossing departure) is the idea for them.
2. The filter is sometimes too sure of itself while driving: up to 8 m of error at a reported 0.9 m, with GPS errors that last.
3. The shuttle turn was checked on this planner and stays off (ROADMAP.md B4b).

## Correction, later the same day: false claims of home
The independent retest found a mission that claimed home from 1.51 m away (`poor_drifting_gps`, draw 54; the limit is 1 m). "0 false claims" above held
for 45 missions only. There were two causes:
1. **The same ground again counted as new proof.** On recorded missions with lasting GPS errors, about half of a look's error (0.52, 90% range 0.40 to 0.61)
   came out the same in the other looks of that mission. A look now only counts for what is new in it (`REPEATS` = 0.6 in `mission/localizer.py`).
2. **Trying until the doubt looks small.** With cause 1 fixed, 19 new worlds (draws 65 to 83) still gave 2 false claims, 1.00 and 1.42 m off. All three
   came at the 7th, 8th and 10th try. None of the claims within six tries was false. The rover now stops after six (`HOME_ROUNDS`) and reports that it cannot prove it is home.

The rover also drives the last bit straight home before it waits for fixes (`HOME_CLOSE_M`): one waited 90 s near the limit and crept out of it on a slope.

Final test on worlds used for nothing before, draws 85 to 104 (lasting errors) and 85 to 99 (the others), one mission each, now spent. "Old" is 0ea0f14.

| Scenario | Old: success | Old: false claims | New: success | New: false claims |
|---|---|---|---|---|
| Poor GPS, errors last minutes | 11 of 20 | 1 of 12 claims | 8 of 20 | 0 of 9 claims |
| Poor GPS | not run | not run | 13 of 15 | 0 of 13 claims |
| Normal GPS | not run | not run | 14 of 15 | 0 of 14 claims |

So the price is paid where GPS stays wrong for minutes: some rovers that are home no longer say so. 8 against 11 may also be partly luck. No false claim in
36 is not proof of none: up to about 8% would still fit. Draws 50 to 104 are spent, 105 and up are free.

**Calibration** now needs the weighed mass (`calibration/fit.py --weighed KG`) and stops when the preset is more than 3% off, because the drives cannot show a wrong mass.
