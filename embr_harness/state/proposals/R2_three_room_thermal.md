# R2: what the gate cannot see

1. The gate's `inputs` name `embr_autonomy/simulation/mujoco/src/**/*.py`. That folder exists in the rover team's repository, not in this one, so here the glob matches nothing and the harness must fail the gate. Either run the loop in a rover checkout (as for R1), or drop that glob and let the check record the commit of the rooms, which `r2_three_room_thermal` already does (`details.rooms_commit`).
2. The rooms are in pull request 88 only. Until it is merged, the loop needs `EMBR_ROOMS_SRC` (see `embr_twin/checks/rooms.py`).
3. The rooms are deterministic: seeds 1 to 5 gave the same run to the last bit. The gate therefore says "each room was reproduced", not "15 of 15". A success rate needs rooms with some chance in them.
4. Room 3 gets the way to the spot in its order (`aim_at_spot`), so it tests driving and probing, not finding.

Nothing in `spec/` was changed.
