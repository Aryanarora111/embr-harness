# Unresolved questions (for the person and the team)

| # | Question | Blocks | Who can answer |
|---|---|---|---|
| Q1 | ANSWERED 2026-12-25: GitHub main and PRs are the source, so R0 no longer waits for the Cursor copy. Still unknown: uncommitted work there | R0 | Aryan |
| Q2 | Earlier chat transcript referenced by the brief (not uploaded) | requirement completeness | Aryan |
| Q3 | Total robot mass, COM, inertia (or the SolidWorks archive with mass properties) | G_registry, physics fidelity | mechanical team |
| Q4 | Drive topology: which wheels are sprockets, sprocket pitch radius, track pitch/grousers | drivetrain model | mechanical team |
| Q5 | ESCON2 current limits and control mode | actuator model | electrical team |
| Q6 | LiDAR, IMU, GNSS: which sensors does EMBR carry and where | G_sensors | team |
| Q7 | Probe mechanism: rail + leadscrew (CAD) vs hinge (sim); stroke | mission sampling | team |
| Q8 | Which open PRs (84/88/90/92) the team intends to merge, and when | R3 | team leads |
| Q9 | Exact route: start point at Upper Cascades, Pine Trail alignment, Quail Ridge target area | G_geo_aoi | Aryan |
| Q10 | ANSWERED 2026-12-22: yes. NRCan HRDEM `BC-Okanagan_2018-1m` DTM covers the AOI; imported as `hrdem1m`. Open part: confirm the vertical datum (CGVD2013 is source-reported) against a benchmark | G_terrain_patch | done / survey |
| Q11 | Battery capacity and power budget | energy metrics | electrical team |
| Q12 | Licence terms of City of Kelowna DEM/orthophotos for redistribution in screenshots | G_imagery | Aryan / City |
| Q13 | Wheel torque limit and measured on-the-spot turn rate. The simulated rover turns at about 0.2 rad/s on flat ground whatever the torque, because the wheels scrub sideways | drivetrain, planner | mechanical team |
| Q14 | GNSS receiver model and typical error under trees. Mission success depends strongly on it (assumed white noise, 0.3-2.0 m) | mission, G_sensors | electrical team |
| Q15 | The estimated waypoints run east; the campus plan puts Quail Ridge to the north-west. Which one is right? | G_geo_aoi | Aryan |
| Q16 | The audit's evidence pack (evidence/, toolkit/, chapters 01-10, 12, 13) was not uploaded. Regressions here are rebuilt, not the audit's originals | audit comparison | Aryan |
