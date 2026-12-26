# EMBR field sheet

Date .................... Place .................... People ....................

Battery and probe fitted. Write the number, and how far off it could be. Leave out what was not measured.

**1. Four scales on level ground, one under each pod (kg)**

| front left | front right | rear left | rear right |
| --- | --- | --- | --- |
| ................ | ................ | ................ | ................ |

**2. From the scales and the lever** (how: HOW_TO_MEASURE.md)

| What | Value | Plus or minus |
| --- | --- | --- |
| mass_kg (kg) | ................ | ........ |
| com_x_m (m) | ................ | ........ |
| com_y_m (m) | ................ | ........ |
| com_height_m (m) | ................ | ........ |
| wheel_torque_nm (N m) | ................ | ........ |

**3. Look, ask, write down**

| Question | What | Answer |
| --- | --- | --- |
| Q5, Q13 | Motor current limit set in the ESCON2 controllers, in ampere, and the control mode (speed or current) | ................ |
| Q4 | Which wheels are driven, on each of the four pods? Sprocket radius and track pitch | ................ |
| Q17 | Can the four pods be given four different speeds? yes / no | ................ |
| Q18 | Emergency stop: does it cut motor power? Does the rover hold on a slope afterwards, and on what slope was it tried? | ................ |
| Q20 | Free height between flat ground and the base plate, in cm | ................ |
| Q6, Q21 | Sensors: model, place (forward, left, up from the middle of the body, in cm), direction. Is there a low sensor or a bumper? | ................ |
| Q11 | Battery: cell type, how many in series and in parallel. Power with the wheels stopped, in watts | ................ |
| Q14 | GPS standing still for 10 minutes under trees: receiver model, file name, and how long an error lasts | ................ |

**4. Drives** (DRIVES.md): tick when logged

[ ] turns  [ ] reversals  [ ] turn_reversals  [ ] curves  [ ] check_level  [ ] check_slope

Every chance of success in this project is a simulator number. It stays one until `calibration.fit` says `trust: yes` on logs of the real rover, and even then it holds for ground like the ground that was driven on.
