# Unresolved questions (for the person and the team)

| # | Question | Blocks | Who can answer |
|---|---|---|---|
| Q1 | ANSWERED 2026-12-25: GitHub main and PRs are the source, so R0 no longer waits for the Cursor copy. Still unknown: uncommitted work there | R0 | Aryan |
| Q2 | Earlier chat transcript referenced by the brief (not uploaded) | requirement completeness | Aryan |
| Q3 | (range estimated from the CAD: about 50 kg, 44-56; `embr_twin/rover/budget.py`) Total robot mass, COM, inertia (or the SolidWorks archive with mass properties) | G_registry, physics fidelity | mechanical team |
| Q4 | (the CAD mesh shows four track pods, each with a drive shaft into its inner wheel, so all four inner wheels look driven) Drive topology: which wheels are sprockets, sprocket pitch radius, track pitch/grousers | drivetrain model | mechanical team |
| Q5 | ESCON2 current limits and control mode | actuator model | electrical team |
| Q6 | LiDAR, IMU, GNSS: which sensors does EMBR carry and where | G_sensors | team |
| Q7 | Probe mechanism: rail + leadscrew (CAD) vs hinge (sim); stroke | mission sampling | team |
| Q8 | Which open PRs (84/88/90/92) the team intends to merge, and when | R3 | team leads |
| Q9 | Exact route: start point at Upper Cascades, Pine Trail alignment, Quail Ridge target area | G_geo_aoi | Aryan |
| Q10 | ANSWERED 2026-12-22: yes. NRCan HRDEM `BC-Okanagan_2018-1m` DTM covers the AOI; imported as `hrdem1m`. Open part: confirm the vertical datum (CGVD2013 is source-reported) against a benchmark | G_terrain_patch | done / survey |
| Q11 | (the CAD holds 40 cells of 18650 size: roughly 360-500 Wh depending on the cell) Battery capacity and power budget | energy metrics | electrical team |
| Q12 | Licence terms of City of Kelowna DEM/orthophotos for redistribution in screenshots | G_imagery | Aryan / City |
| Q13 | Wheel torque limit and measured on-the-spot turn rate. The simulated rover turns at about 0.2 rad/s on flat ground whatever the torque, because the wheels scrub sideways | drivetrain, planner | mechanical team |
| Q14 | GNSS receiver model and typical error under trees. Mission success depends strongly on it (assumed white noise, 0.3-2.0 m) | mission, G_sensors | electrical team |
| Q15 | ANSWERED 2026-12-24 from public sources: north-west. UBC describes Quail Ridge as "atop a ridge and surrounded by golf courses", 25 minutes on foot along the forested Pine Trail; the 2018 lidar shows exactly that north-northwest of campus, and flat fields at the old waypoint `quail_ridge_est`. The corridor is zone `campus_to_quail_ridge` in `embr_twin/geo/sites/quail_ridge.json`. Still open: the exact trail line (Q9) | G_geo_aoi | done / Aryan to confirm |
| Q16 | The audit's evidence pack (evidence/, toolkit/, chapters 01-10, 12, 13) was not uploaded. Regressions here are rebuilt, not the audit's originals | audit comparison | Aryan |
| Q17 | Can the four track motors be given four separate speeds? The simulation assumes yes; without it the rover cannot turn when facing up or down a slope of about 12 degrees or more | steep ground, drivetrain | electrical team |
| Q18 | Does the emergency stop cut motor power? If so, what holds the rover on a slope? | safety | electrical team |
| Q19 | May a marker stand at the start point, one the lidar or camera can see? With 3 to 6 m GPS error the rover cannot tell that it is home (5 of 30 simulated missions succeed). | mission | team |
| Q20 | How much room is there between the ground and the base plate, with the rover standing on its tracks? The simulated body (from the CAD) has about 5 cm, so a 5 cm bump under the middle can lift the wheels off the ground | rough ground | mechanical team |
