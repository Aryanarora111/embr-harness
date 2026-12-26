# How to measure

Type the results into `measurements.json`: `measured` and `uncertainty` (plus or minus, same unit). What stays `null` keeps its estimate.

## The rover

| Name | Unit | How |
| --- | --- | --- |
| `mass_kg` | kg | Weigh the assembled rover with battery and probe: one scale under each of the four pods, add them up. |
| `com_x_m` | m | From the four scales on level ground: 1.192 m x (front share - 0.5). Forward of the middle is positive. |
| `com_y_m` | m | From the four scales: 0.876 m x (left share - 0.5). Left of the middle is positive. |
| `com_height_m` | m | Above the ground. Raise the front by a known angle, weigh again: height = pod wheel radius + 1.192 x (rise of the rear share) / tan(angle). |
| `wheel_torque_nm` | N m | Largest torque at one pod drive wheel: hold the wheel with a lever on a luggage scale at the current limit. Newtons x lever length. |
| `motion_resistance` | fraction of weight | Tow it slowly on level trail with the drives open: newtons on the scale / (mass x 9.81). |
| `battery_wh` | Wh | Full charge to cut-off through a watt-hour meter, or cell label capacity x cells x 3.6 V. |
| `speed_cap_m_s` | m/s | The top speed the team allows in the field. |

## The drive

| Name | Unit | How |
| --- | --- | --- |
| `gear_ratio` | 1 | Motor turns per wheel turn, with every belt and gear stage. Changes with the gearbox. |
| `motor_torque_nm` | N m | Continuous torque from the motor datasheet. Changes with the motor. |
| `motor_speed_rad_s` | rad/s | Loaded speed from the motor datasheet at the battery voltage. |

## The ground and the receiver

| Name | Unit | How |
| --- | --- | --- |
| `ground_friction` | 1 | Pull the braked rover on the trail until it slides: newtons / (mass x 9.81). Average of several places. |
| `gnss_sigma_m` | m | Leave the receiver still under the trees for 10 minutes: standard deviation of the fixes, one axis. |
