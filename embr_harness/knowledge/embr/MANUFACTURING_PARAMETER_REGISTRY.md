# Manufacturing parameter registry

Seed: `embr_harness/spec/parameter_registry.seed.json` (protected copy). The twin's working registry is `embr_autonomy/twin/registry/parameters.json`, created by copying the seed at G_registry and then updated only with provenance.

## Schema (per parameter)
`id`, `value_si`, `unit_si`, `value_original`, `unit_original`, `frame`, `source_kind` (MEASURED, MANUFACTURER_SPEC, CAD_DERIVED, TEAM_DOCUMENTATION, PROVISIONAL_ASSUMPTION, UNKNOWN), `source_ref` (URL or `repo@sha:path`), `source_revision`, `conversion`, `provenance_note`, `confidence` (high/medium/low/none), `uncertainty_si`, `calibration_status` (UNMEASURED, PARTIAL, MEASURED, CALIBRATED, REJECTED_FOR_TWIN), `used_by`.

Rules: units convert with `reference/mechanics.py: to_si` (factor table documented); `null` means unknown and the model must report which provisional default it used; history is append-only (`history[]` with date, old value, reason, evidence).

## Seed contents (62 parameters; 17 null, plus `drive.topology` UNKNOWN)
| id | value (SI) | unit | source kind | confidence | calibration |
|---|---|---|---|---|---|
| `geom.track.idler_radius` | 0.0889979 | m | CAD_DERIVED | medium | UNMEASURED |
| `geom.track.separation` | 0.876046 | m | CAD_DERIVED | medium | UNMEASURED |
| `geom.track.wheelbase` | 1.19219 | m | CAD_DERIVED | medium | UNMEASURED |
| `geom.track.idler_width` | 0.06 | m | CAD_DERIVED | low | UNMEASURED |
| `geom.base_plate.length` | 0.70612 | m | CAD_DERIVED | medium | UNMEASURED |
| `geom.base_plate.width` | 0.508 | m | CAD_DERIVED | medium | UNMEASURED |
| `geom.base_plate.thickness` | 0.00635 | m | CAD_DERIVED | medium | UNMEASURED |
| `geom.idler_center.rear_left_maxon` | [-0.5960930064320555, 0.44657075540341573, 2.7755575615628914e-17] | m | CAD_DERIVED | medium | UNMEASURED |
| `geom.idler_center.rear_right_maxon` | [-0.5960930064320555, -0.42947536571703715, -2.7755575615628914e-17] | m | CAD_DERIVED | medium | UNMEASURED |
| `geom.idler_center.front_left_maxon` | [0.5960932299494752, 0.42947543090961426, -2.7755575615628914e-17] | m | CAD_DERIVED | medium | UNMEASURED |
| `geom.idler_center.front_right_maxon` | [0.5960932299494752, -0.44657063060619384, 2.7755575615628914e-17] | m | CAD_DERIVED | medium | UNMEASURED |
| `drive.topology` | UNKNOWN: which wheels are driven (sprocket vs idler) and track routing | 1 | UNKNOWN | none | UNMEASURED |
| `drive.sprocket_pitch_radius` | **null** | m | UNKNOWN | none | UNMEASURED |
| `drive.track.pitch_and_grouser` | **null** | m | UNKNOWN | none | UNMEASURED |
| `motor.count` | 4 | 1 | TEAM_DOCUMENTATION | high | UNMEASURED |
| `motor.nominal_voltage` | 24 | V | MANUFACTURER_SPEC | medium | UNMEASURED |
| `motor.no_load_speed` | 508.938 | rad/s | MANUFACTURER_SPEC | medium | UNMEASURED |
| `motor.nominal_speed` | 397.935 | rad/s | MANUFACTURER_SPEC | medium | UNMEASURED |
| `motor.nominal_torque` | 0.972 | N*m | MANUFACTURER_SPEC | medium | UNMEASURED |
| `motor.stall_torque` | 4.56 | N*m | MANUFACTURER_SPEC | medium | UNMEASURED |
| `motor.torque_constant` | 0.0467 | N*m/A | MANUFACTURER_SPEC | medium | UNMEASURED |
| `motor.speed_constant` | 21.3628 | rad/s/V | MANUFACTURER_SPEC | medium | UNMEASURED |
| `motor.rotor_inertia` | 1.7e-05 | kg*m^2 | MANUFACTURER_SPEC | medium | UNMEASURED |
| `motor.terminal_resistance` | 0.0863 | ohm | MANUFACTURER_SPEC | medium | UNMEASURED |
| `motor.mass` | 0.752 | kg | MANUFACTURER_SPEC | medium | UNMEASURED |
| `motor.max_speed` | 628.319 | rad/s | MANUFACTURER_SPEC | medium | UNMEASURED |
| `gear.ratio` | 20.9514 | 1 | MANUFACTURER_SPEC | medium | UNMEASURED |
| `gear.max_efficiency` | 0.92 | 1 | MANUFACTURER_SPEC | medium | UNMEASURED |
| `gear.cont_torque_limit` | 22.5 | N*m | MANUFACTURER_SPEC | medium | UNMEASURED |
| `gear.int_torque_limit` | 34.5 | N*m | MANUFACTURER_SPEC | medium | UNMEASURED |
| `gear.cont_power_limit` | 300 | W | MANUFACTURER_SPEC | medium | UNMEASURED |
| `gear.backlash` | 0.00698132 | rad | MANUFACTURER_SPEC | medium | UNMEASURED |
| `gear.mass` | 0.698 | kg | MANUFACTURER_SPEC | medium | UNMEASURED |
| `drive.polarity` | [-1, -1, 1, 1] | 1 | TEAM_DOCUMENTATION | low | PARTIAL |
| `drive.can_node_ids` | [1, 3, 2, 4] | 1 | TEAM_DOCUMENTATION | medium | UNMEASURED |
| `controller.escon2_current_limit` | **null** | A | UNKNOWN | none | UNMEASURED |
| `mass.total` | **null** | kg | UNKNOWN | none | UNMEASURED |
| `mass.sim_placeholder_chassis` | 4 | kg | PROVISIONAL_ASSUMPTION | none | REJECTED_FOR_TWIN |
| `mass.com_position` | **null** | m | UNKNOWN | none | UNMEASURED |
| `mass.com_height` | **null** | m | UNKNOWN | none | UNMEASURED |
| `mass.inertia_tensor` | **null** | kg*m^2 | UNKNOWN | none | UNMEASURED |
| `contact.track_ground_mu` | **null** | 1 | UNKNOWN | none | UNMEASURED |
| `contact.rolling_resistance_coeff` | **null** | 1 | UNKNOWN | none | UNMEASURED |
| `sensor.thermal.model` | FLIR Lepton 3.1R on PureThermal 3 | 1 | MANUFACTURER_SPEC | medium | UNMEASURED |
| `sensor.thermal.resolution` | [160, 120] | px | MANUFACTURER_SPEC | high | UNMEASURED |
| `sensor.thermal.hfov` | 1.65806 | rad | MANUFACTURER_SPEC | high | UNMEASURED |
| `sensor.thermal.frame_rate` | 8.7 | Hz | MANUFACTURER_SPEC | high | UNMEASURED |
| `sensor.thermal.accuracy_high_gain` | {'abs_K': 5.0, 'rel': 0.05} | K | MANUFACTURER_SPEC | medium | UNMEASURED |
| `sensor.thermal.range_high_gain` | [263.15, 413.15] | K | MANUFACTURER_SPEC | high | UNMEASURED |
| `sensor.thermal.range_low_gain` | [263.15, 673.15] | K | MANUFACTURER_SPEC | high | UNMEASURED |
| `sensor.thermal.mount_pose` | **null** | m,rad | UNKNOWN | none | UNMEASURED |
| `sensor.lidar.model` | **null** | 1 | UNKNOWN | none | UNMEASURED |
| `sensor.lidar.mount_pose` | **null** | m,rad | UNKNOWN | none | UNMEASURED |
| `sensor.imu.model` | **null** | 1 | UNKNOWN | none | UNMEASURED |
| `sensor.encoder.counts_per_rev` | 4096 | 1 | TEAM_DOCUMENTATION | medium | UNMEASURED |
| `probe.mechanism` | rail + leadscrew + thermoprobe (CAD filenames); sim uses a 1-DOF hinge boom | 1 | CAD_DERIVED | low | UNMEASURED |
| `probe.leadscrew_length` | 0.134813 | m | CAD_DERIVED | low | UNMEASURED |
| `probe.thermoprobe_length` | 0.073 | m | CAD_DERIVED | low | UNMEASURED |
| `probe.stroke` | **null** | m | UNKNOWN | none | UNMEASURED |
| `capstan.spec` | **null** | 1 | UNKNOWN | none | UNMEASURED |
| `articulation.pitch_pods` | **null** | rad | UNKNOWN | none | UNMEASURED |
| `battery.capacity` | **null** | Wh | UNKNOWN | none | UNMEASURED |

## Notable findings
- `mass.sim_placeholder_chassis` = 4 kg is marked REJECTED_FOR_TWIN: drive parts alone (4 × 0.752 kg motor + 4 × 0.698 kg gearhead = 5.8 kg) exceed it.
- `drive.polarity` [-1, -1, 1, 1] comes from PR #90 (PARTIAL: from config and tests, not a bench measurement).
- Sprocket radius is unknown; worked examples use the idler radius as a proxy and say so.
