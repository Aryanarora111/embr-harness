"""Turn a summary into something a person reads: a Markdown table and two figures. No statistics here."""
from __future__ import annotations

import calendar
from pathlib import Path
from typing import Any

INK, MUTED, GRID, BLUE, PALE = "#191919", "#666666", "#e6e6e6", "#257de0", "#b9d5f5"
NAMES = {"ground.friction.mean": "Average ground friction", "rocks.density_per_100m2.median": "How many rocks", "rocks.diameter_m.median": "Rock size",
         "logs.density_per_ha.median": "How many logs", "sensors.gnss_sigma_m": "GPS error", "rover.mass_kg": "Rover mass",
         "rover.com_height_m": "Balance point height", "rover.com_x_m": "Balance point, front-back", "rover.com_y_m": "Balance point, left-right",
         "rover.wheel_torque_nm": "Wheel torque", "rover.ixx_kg_m2": "Resistance to rolling over", "rover.iyy_kg_m2": "Resistance to pitching",
         "rover.izz_kg_m2": "Resistance to spinning", "rover.motion_resistance": "Track drag", "rover.battery_wh": "Battery size", "rover.battery_usable_wh": "Usable battery", "area_slope_deg": "Slope of the area", "leg_m": "Length of the leg", "climb_m": "Climb to the goal",
         "trees_per_ha": "Trees nearby", "friction_here": "Friction at this place", "rocks": "Rocks nearby", "logs": "Logs nearby",
         "terrain_error.sigma_m": "Map height error", "terrain_error.corr_length_m": "Map error patch size", "terrain_error.micro_roughness_m": "Small bumps",
         "sensors.encoder_noise_rad": "Wheel sensor noise", "sensors.gyro_noise_rad_s": "Gyro noise", "sensors.accel_noise_m_s2": "Accelerometer noise",
         "snow_depth_m": "Snow depth", "snow_resistance": "Drag from snow here", "snow.carried_share": "How little the tracks sink into snow", "snow.friction": "Friction on snow", "snow.resistance": "Drag from snow",
         "sensors.lidar_delay_s": "Lidar delay", "sensors.imu_delay_s": "IMU delay", "sensors.gnss_delay_s": "GPS delay", "battery.start_charge": "Battery charge at the start",
         "battery.motor_and_controller_efficiency": "Motor efficiency", "battery.electronics_w": "Electronics power", "trees.recall": "Trees the lidar found", "trees.precision": "Lidar trees that are real"}

ENDS = {"no_progress": "ran out of time without getting closer", "could_not_move": "never got 1 m away", "timeout": "ran out of time on the way",
        "slid_at_start": "slid before it could start", "left_patch": "left the simulated area", "tipped": "tipped over", "fault_stop": "stopped on a sensor fault", "battery_empty": "ran out of battery",
        "not_home": "did not get home", "missed_hotspot": "missed a hot spot", "wrong_report": "reported a hot spot that is not there",
        "leaned": "met every goal, but pressed against an obstacle for more than 10 s"}


def pct(q) -> str:
    return f"{100 * q[1]:.0f}% ({100 * q[0]:.0f}-{100 * q[2]:.0f})"


def markdown(summary: dict[str, Any], titles: dict[str, str]) -> str:
    L = ["| Scenario | Success, all plausible rovers | Success, the one real rover | Hits something | Stalls or slips at some point | Versus nominal | Episodes |",
         "|---|---|---|---|---|---|---|"]
    ref = next((v for k, v in summary.items() if k.startswith("against_")), {})
    for name, o in summary["scenarios"].items():
        if not o["success"]:
            continue
        d = ref.get(name)
        diff = f"{100 * d['difference']:+.0f} pts ({100 * d['ci90'][0]:+.0f} to {100 * d['ci90'][1]:+.0f})" if d else ""
        L.append(f"| {titles.get(name, name)} | {pct(o['success']['average_p05_p50_p95'])} | {pct(o['success']['one_rover_p05_p50_p95'])} | "
                 f"{pct(o['events']['collision']['average_p05_p50_p95'])} | {pct(o['events']['got_stuck']['average_p05_p50_p95'])} | {diff} | {o['success_count']}/{o['counted']} |")
    L += ["", "| Scenario | How the failed runs ended |", "|---|---|"]
    for name, o in summary["scenarios"].items():
        bad = [f"{round(v * o['counted'])} {ENDS.get(k, k)}" for k, v in (o.get("ends") or {}).items() if k != "success"]
        L.append(f"| {titles.get(name, name)} | {', '.join(bad) or 'none failed'} |")
    if summary.get("by_month"):
        L += ["", "| Month | Days with rain | Snow on the ground | Success over all days |", "|---|---|---|---|"]
        for m in summary["by_month"]:
            snow = m["snow_on_ground_share"]
            L.append(f"| {calendar.month_abbr[m['month']]} | {100 * m['wet_share']:.0f}% | {'no readings' if snow is None else f'{100 * snow:.0f}%'} | "
                     f"{100 * m['success']:.0f}% ({100 * m['ci90'][0]:.0f}-{100 * m['ci90'][1]:.0f}) |")
        L += ["", "Rain and snow: records of the site's weather station. " + (
            "Days with snow on the ground use the snow scenario, which leaves out the belly dragging on snow: still hopeful." if summary["by_month"][0].get("snow_simulated") else
            "Driving on snow is not simulated, so the winter rows are too hopeful.")]
    L += ["", "Middle value with a 90% range. All odds hold for this simulator, these assumed ranges and this controller; they are not measured on the real rover.", "",
          "| What moves the odds | Low third | High third | Difference (90% range, all factors at once) |", "|---|---|---|---|"]
    for r in summary["drivers"][:12]:
        lo, hi = r["ci90_all_factors"]
        L.append(f"| {NAMES.get(r['factor'], r['factor'])}{'' if r['clear'] else ' (not clear)'} | {100 * r['low_third']:.0f}% | {100 * r['high_third']:.0f}% | "
                 f"{100 * r['difference']:+.0f} pts ({100 * lo:+.0f} to {100 * hi:+.0f}) |")
    return "\n".join(L) + "\n"


def _axes(rows: int, width: float = 8.6):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(width, 1.5 + 0.42 * rows), dpi=200)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.tick_params(length=0, labelsize=9.5, colors=MUTED)
    ax.grid(axis="x", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.set_ylim(rows - 0.4, -0.6)
    ax.xaxis.set_major_formatter(lambda v, _: f"{v:.0f}%")
    return fig, ax


def _finish(fig, ax, labels, title: str, sub: str, path: Path) -> None:
    ax.set_yticks(range(len(labels)), labels, color=INK)
    fig.tight_layout(rect=(0, 0, 1, 1 - 0.72 / fig.get_figheight()))
    fig.text(0.015, 1 - 0.27 / fig.get_figheight(), title, fontsize=12.5, color=INK, weight="bold")
    fig.text(0.015, 1 - 0.52 / fig.get_figheight(), sub, fontsize=9, color=MUTED)
    fig.savefig(path, facecolor="white")


def figures(summary: dict[str, Any], titles: dict[str, str], out: Path, what: str = "one autonomous leg") -> list[Path]:
    names = [n for n, o in summary["scenarios"].items() if o["success"]]
    names = names[:1] + sorted(names[1:], key=lambda n: -summary["scenarios"][n]["success"]["average_p05_p50_p95"][1])
    fig, ax = _axes(len(names) + 1)
    for i, n in enumerate(names):
        s = summary["scenarios"][n]["success"]
        one, avg = ([100 * v for v in s[k]] for k in ("one_rover_p05_p50_p95", "average_p05_p50_p95"))
        ax.plot([one[0], one[2]], [i, i], color=PALE, lw=7, solid_capstyle="round", label="The one real rover (90% range)" if i == 0 else None)
        ax.plot([avg[0], avg[2]], [i, i], color=BLUE, lw=2.2, solid_capstyle="round", label="Average over plausible rovers (90% range)" if i == 0 else None)
        ax.plot(avg[1], i, "o", color=BLUE, ms=8, mec="white", mew=1.5)
        ax.text(103, i, f"{avg[1]:.0f}%", va="center", fontsize=9.5, color=INK)
    ax.set_xlim(0, 110)
    ax.set_xticks(range(0, 101, 20))
    ax.legend(loc="lower left", fontsize=8.5, frameon=False, labelcolor=MUTED, ncol=2, bbox_to_anchor=(-0.01, -0.01))
    a = out / "scenario_odds.png"
    _finish(fig, ax, [titles.get(n, n) for n in names], f"Chance that {what} succeeds, by scenario",
            "Simulated, not measured. The pale range shrinks only when the real rover and trail are measured.", a)
    rows = summary["drivers"][:10]
    if not rows:
        return [a]
    fig, ax = _axes(len(rows))
    ax.axvline(0, color=MUTED, lw=1)
    for i, r in enumerate(rows):
        c = BLUE if r["clear"] else "#a8a8a8"
        ax.plot([100 * v for v in r["ci90_all_factors"]], [i, i], color=c, lw=2.2, solid_capstyle="round")
        ax.plot(100 * r["difference"], i, "o", color=c, ms=8, mec="white", mew=1.5)
    ax.xaxis.set_major_formatter(lambda v, _: f"{v:+.0f}" if v else "0")
    b = out / "what_moves_the_odds.png"
    _finish(fig, ax, [NAMES.get(r["factor"], r["factor"]) for r in rows], "What moves the odds",
            "Success in the highest third minus the lowest third, percentage points. Gray: could be chance.", b)
    return [a, b]
