# Three-room thermal baseline (PR #88) as a regression fixture

SOURCE-REPORTED from PR #88 head `96b38fe4…`: three hot rooms (room 3 puts the hotspot behind trees), a motor twin, and a `heat_track` histogram method that finds a hidden hotspot from thermal frames.

VERIFIED here: PR #88 suite has one failure, `tests/test_heat_track.py::test_the_histogram_finds_the_hidden_spot`, with the measured `probe_c` value 69.891 against a 70.0 threshold.

## Gate R2 plan
1. Do not merge PR #88 into the work branch without the person's approval. Reproduce its rooms through the twin's world loader by reading the bundled room configs from the PR checkout or after the team merges it.
2. Acceptance test `test_R2_three_room_thermal.py` (to be written by embr-tester, then frozen): for each room and 5 fixed seeds, the robot is driven by the existing scripted controller; thermal observations come only from the sensor model; the hotspot detection is within the room's tolerance; the run is deterministic per seed.
3. Metrics script writes `embr_harness/evidence/R2_three_room_thermal/metrics.json` with per-room detection error, success k/N and Wilson interval.
4. The 69.891 vs 70.0 margin: record Mac result in KNOWN_FAILURES. If it also fails on macOS, open a proposal with both numbers; the authors decide.
