# Drives to log

Weigh the rover first and build its preset: a wrong weight cannot be seen in the drives. Start every log with the rover standing still.
Shares are of the rover's top speed and top turn rate; left turns are positive. Someone holds the emergency stop.

The four `fit` drives need a level field. The `check` drives are never fitted: they show whether the answer holds.

## turns (fit)

Slope 0 degrees, facing 0 degrees from straight up the slope (left is positive).

| Seconds | Forward | Turn |
| --- | --- | --- |
| 1 | +0% | +0% |
| 4 | +0% | +100% |
| 1 | +0% | +0% |
| 4 | +0% | -100% |
| 1 | +0% | +0% |
| 5 | +0% | +40% |
| 1 | +0% | +0% |
| 5 | +0% | -40% |
| 1 | +0% | +0% |

## reversals (fit)

Slope 0 degrees, facing 0 degrees from straight up the slope (left is positive).

| Seconds | Forward | Turn |
| --- | --- | --- |
| 1 | +0% | +0% |
| 1 | +100% | +0% |
| 1 | -100% | +0% |
| 1 | +100% | +0% |
| 1 | -100% | +0% |
| 1 | +100% | +0% |
| 1 | -100% | +0% |
| 1 | +100% | +0% |
| 1 | -100% | +0% |
| 1 | +100% | +0% |
| 1 | -100% | +0% |
| 1 | +100% | +0% |
| 1 | -100% | +0% |
| 1 | +0% | +0% |

## turn_reversals (fit)

Slope 0 degrees, facing 0 degrees from straight up the slope (left is positive).

| Seconds | Forward | Turn |
| --- | --- | --- |
| 1 | +0% | +0% |
| 1 | +0% | +100% |
| 1 | +0% | -100% |
| 1 | +0% | +100% |
| 1 | +0% | -100% |
| 1 | +0% | +100% |
| 1 | +0% | -100% |
| 1 | +0% | +100% |
| 1 | +0% | -100% |
| 1 | +0% | +100% |
| 1 | +0% | -100% |
| 1 | +0% | +50% |
| 1 | +0% | -50% |
| 1 | +0% | +50% |
| 1 | +0% | -50% |
| 1 | +0% | +50% |
| 1 | +0% | -50% |
| 1 | +0% | +50% |
| 1 | +0% | -50% |
| 1 | +0% | +0% |

## curves (fit)

Slope 0 degrees, facing 0 degrees from straight up the slope (left is positive).

| Seconds | Forward | Turn |
| --- | --- | --- |
| 1 | +0% | +0% |
| 2 | +100% | +0% |
| 4 | +100% | +50% |
| 4 | +100% | -50% |
| 1 | +0% | +0% |
| 2 | -100% | +0% |
| 3 | -100% | +50% |
| 1 | +0% | +0% |

## check_level (check)

Slope 0 degrees, facing 0 degrees from straight up the slope (left is positive).

| Seconds | Forward | Turn |
| --- | --- | --- |
| 1 | +0% | +0% |
| 2 | +100% | +0% |
| 5 | +0% | +70% |
| 4 | +100% | -80% |
| 2 | +0% | +0% |

## check_slope (check)

Slope 8 degrees, facing -60 degrees from straight up the slope (left is positive).

| Seconds | Forward | Turn |
| --- | --- | --- |
| 1 | +0% | +0% |
| 5 | +100% | +30% |
| 5 | +0% | -80% |
| 2 | +0% | +0% |

## The log

One row per control tick (50 a second), as CSV with these columns. Leave a column out, or a cell empty, when the rover does not have it.

| Column | Unit | Needed | Meaning |
| --- | --- | --- | --- |
| `t` | s | yes | time since the log began, strictly increasing |
| `request_v` | m/s | yes | forward speed asked for by the driver, planner or policy |
| `request_w` | rad/s | yes | turn rate asked for, left is positive |
| `allowed_v` | m/s |  | forward speed after the safety supervisor |
| `allowed_w` | rad/s |  | turn rate after the safety supervisor |
| `wheel_v` | m/s | yes | forward ground speed from the wheel encoders, mean of both sides |
| `gyro_x` | rad/s |  | roll rate, body frame (x forward, y left, z up) |
| `gyro_y` | rad/s |  | pitch rate, body frame |
| `gyro_z` | rad/s | yes | yaw rate, body frame |
| `roll` | rad |  | from the IMU |
| `pitch` | rad |  | from the IMU, nose down is positive |
| `gnss_e` | m |  | GNSS fix, east of the start; empty between fixes |
| `gnss_n` | m |  | GNSS fix, north of the start; empty between fixes |
| `gnss_sigma` | m |  | accuracy the receiver reports for that fix |
| `truth_e` | m |  | true position, east of the start |
| `truth_n` | m |  | true position, north of the start |
| `truth_yaw` | rad |  | true heading, counter-clockwise from east |
| `truth_v` | m/s |  | true forward speed of the body |

```bash
python -m embr_twin field log turns.csv field/embr_01 --drive turns --rover embr_01
python -m embr_twin field status field/embr_01
```

Every chance of success in this project is a simulator number. It stays one until `calibration.fit` says `trust: yes` on logs of the real rover, and even then it holds for ground like the ground that was driven on.
