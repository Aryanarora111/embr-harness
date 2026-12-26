"""The first days with the physical rover: what to measure, what to drive, and what is still missing.

    python -m embr_twin field new field/embr_01                       # empty sheets and a folder for the logs
    python -m embr_twin field log turns.csv field/embr_01 --drive turns --rover embr_01   # a logged drive into the common format
    python -m embr_twin field status field/embr_01                    # what is there, what is missing, what to do next

`new` writes measurements.json (every `measured` empty), FIELD_SHEET.md to print, HOW_TO_MEASURE.md, DRIVES.md and logs/.
Nothing here talks to the rover. A copy of the printed pages is in docs/january/.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path

import numpy as np

from embr_twin.calibration.drive import PROGRAM, Drive
from embr_twin.logs import format as fmt
from embr_twin.rover import measure

CHECK_NOTE = ("Every chance of success in this project is a simulator number. It stays one until `calibration.fit` says "
              "`trust: yes` on logs of the real rover, and even then it holds for ground like the ground that was driven on.")
# What the drives and the scales cannot tell: (question in UNRESOLVED_QUESTIONS.md, what to write down)
ASK = (
    ("Q5, Q13", "Motor current limit set in the ESCON2 controllers, in ampere, and the control mode (speed or current)"),
    ("Q4", "Which wheels are driven, on each of the four pods? Sprocket radius and track pitch"),
    ("Q17", "Can the four pods be given four different speeds? yes / no"),
    ("Q18", "Emergency stop: does it cut motor power? Does the rover hold on a slope afterwards, and on what slope was it tried?"),
    ("Q20", "Free height between flat ground and the base plate, in cm"),
    ("Q6, Q21", "Sensors: model, place (forward, left, up from the middle of the body, in cm), direction. Is there a low sensor or a bumper?"),
    ("Q11", "Battery: cell type, how many in series and in parallel. Power with the wheels stopped, in watts"),
    ("Q14", "GPS standing still for 10 minutes under trees: receiver model, file name, and how long an error lasts"),
)
ON_THE_SHEET = ("mass_kg", "com_x_m", "com_y_m", "com_height_m", "wheel_torque_nm")


def drives() -> dict[str, tuple[Drive, str]]:
    from embr_twin.calibration.fit import CHECK_DRIVES

    return {**{d.name: (d, "fit") for d in PROGRAM}, **{d.name: (d, "check") for d in CHECK_DRIVES}}


def _table(head: list[str], rows: list[list[str]]) -> list[str]:
    return ["| " + " | ".join(r) + " |" for r in (head, ["---"] * len(head), *rows)]


def sheet() -> str:
    """One page to print and fill in with a pen."""
    blank = "................"
    L = ["# EMBR field sheet", "", "Date .................... Place .................... People ....................", "",
         "Battery and probe fitted. Write the number, and how far off it could be. Leave out what was not measured.", "",
         "**1. Four scales on level ground, one under each pod (kg)**", "",
         *_table(["front left", "front right", "rear left", "rear right"], [[blank] * 4]), "",
         "**2. From the scales and the lever** (how: HOW_TO_MEASURE.md)", "",
         *_table(["What", "Value", "Plus or minus"], [[f"{k} ({measure.ROVER[k][0]})", blank, "........"] for k in ON_THE_SHEET]), "",
         "**3. Look, ask, write down**", "",
         *_table(["Question", "What", "Answer"], [[q, w, blank] for q, w in ASK]), "",
         "**4. Drives** (DRIVES.md): tick when logged", "",
         "  ".join(f"[ ] {n}" for n in drives()), "",
         CHECK_NOTE, ""]
    return "\n".join(L)


def how_to() -> str:
    L = ["# How to measure", "", "Type the results into `measurements.json`: `measured` and `uncertainty` (plus or minus, same unit). What stays `null` keeps its estimate.", ""]
    for title, group in (("The rover", {k: (u, how) for k, (u, _, how) in measure.ROVER.items()}), ("The drive", measure.DRIVE),
                         ("The ground and the receiver", {k: (u, how) for k, (u, _, how) in measure.WORLD.items()})):
        L += [f"## {title}", "", *_table(["Name", "Unit", "How"], [[f"`{k}`", u, how] for k, (u, how) in group.items()]), ""]
    return "\n".join(L)


def program() -> str:
    L = ["# Drives to log", "",
         "Weigh the rover first and build its preset: a wrong weight cannot be seen in the drives. Start every log with the rover standing still.",
         "Shares are of the rover's top speed and top turn rate; left turns are positive. Someone holds the emergency stop.", "",
         "The four `fit` drives need a level field. The `check` drives are never fitted: they show whether the answer holds."]
    for d, use in drives().values():
        L += ["", f"## {d.name} ({use})", "", f"Slope {d.slope_deg:g} degrees, facing {d.heading_deg:g} degrees from straight up the slope (left is positive).", "",
              *_table(["Seconds", "Forward", "Turn"], [[f"{s:g}", f"{100 * v:+.0f}%", f"{100 * w:+.0f}%"] for v, w, s in d.steps])]
    need = _table(["Column", "Unit", "Needed", "Meaning"], [[f"`{k}`", u, "yes" if must else "", text] for k, (u, text, must) in fmt.COLUMNS.items()])
    L += ["", "## The log", "", "One row per control tick (50 a second), as CSV with these columns. Leave a column out, or a cell empty, when the rover does not have it.", "",
          *need, "", "```bash", "python -m embr_twin field log turns.csv field/embr_01 --drive turns --rover embr_01", "python -m embr_twin field status field/embr_01", "```", "", CHECK_NOTE, ""]
    return "\n".join(L)


PAGES = {"FIELD_SHEET.md": sheet, "HOW_TO_MEASURE.md": how_to, "DRIVES.md": program}


def new(folder: Path, budget: str = "embr_cad_v1") -> list[Path]:
    """Never overwrites: a filled-in sheet is worth more than an empty one."""
    if folder.exists() and any(folder.iterdir()):
        raise ValueError(f"{folder} is not empty; choose another folder")
    (folder / "logs").mkdir(parents=True, exist_ok=True)
    pages = {"measurements.json": json.dumps(measure.template(budget), indent=1) + "\n", **{k: f() for k, f in PAGES.items()}}
    for name, text in pages.items():
        (folder / name).write_text(text, encoding="utf-8")
    return [folder / k for k in pages]


def read_csv(path: Path) -> dict[str, np.ndarray]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise ValueError(f"{path} has no rows")

    def number(name: str, i: int, cell: str | None) -> float:
        try:
            return float(cell) if cell and cell.strip() else math.nan
        except ValueError:
            raise ValueError(f"{path}, row {i + 2}, {name}: {cell!r} is not a number") from None
    return {k: np.array([number(k, i, r[k]) for i, r in enumerate(rows)]) for k in rows[0] if k is not None}


def log(source: Path, folder: Path, drive: str, rover: str, slope_deg: float | None = None, heading_deg: float | None = None,
        notes: str = "") -> Path:
    """A CSV of one real drive into logs/<drive>.parquet, marked as coming from the robot."""
    d = drives()[drive][0]
    out = folder / "logs" / f"{drive}.parquet"
    if out.exists():
        raise ValueError(f"{out} exists already; move it away to replace it")
    c = read_csv(source)
    if "t" in c and len(c["t"]) and abs(np.nanmax(c["t"]) - np.nanmin(c["t"]) - sum(s for *_, s in d.steps)) > 5.0:
        notes = (notes + " " if notes else "") + "WARNING: length differs from the program by more than 5 s"
    return fmt.write(out, c, {"source": "robot", "drive": drive, "rover": rover, "notes": notes, "original_file": source.name,
                              "slope_deg": d.slope_deg if slope_deg is None else slope_deg,
                              "heading_deg": d.heading_deg if heading_deg is None else heading_deg})


def status(folder: Path) -> dict:
    """What is measured, which drives are logged, and the next step. Reads only."""
    given = {f"{g}.{k}" for g, k, *_ in measure._given(json.loads((folder / "measurements.json").read_text(encoding="utf-8")))}
    wanted = [f"rover.{k}" for k in measure.ROVER] + [f"world.{k}" for k in measure.WORLD]
    logs, bad = {}, {}
    for name in drives():
        p = folder / "logs" / f"{name}.parquet"
        if p.exists():
            try:
                meta = fmt.read(p)[1]
                if meta["source"] == "robot":
                    logs[name] = meta
                else:
                    bad[name] = f"source is {meta['source']}, not robot"
            except (ValueError, OSError) as e:
                bad[name] = str(e)
    result = folder / "fit.json"
    fitted = json.loads(result.read_text(encoding="utf-8")) if result.exists() else {}
    trusted = fitted.get("trust") == "yes" and fitted.get("source") == ["robot"]
    missing = [n for n in drives() if n not in logs]
    files = {use: " ".join(str(folder / "logs" / f"{n}.parquet") for n, (_, u) in drives().items() if u == use) for use in ("fit", "check")}
    if "rover.mass_kg" not in given:
        step = "weigh the rover and fill in rover.mass_kg in measurements.json"
    elif missing:
        step = f"build the preset (python -m embr_twin rover build {folder / 'measurements.json'} --name NAME --write), then log: {', '.join(missing)}"
    elif not fitted:
        step = f"python -m embr_twin.calibration.fit --rover NAME --weighed KG --fit {files['fit']} --check {files['check']} --out {result}"
    elif trusted:
        step = "put the fitted friction, torque and drag into measurements.json, build the preset again and forecast its odds"
    else:
        step = f"the fit is not to be trusted ({fitted.get('trust')}); see ROADMAP.md A4"
    return {"measured": sorted(given), "still_estimated": [k for k in wanted if k not in given], "logged": sorted(logs), "missing_drives": missing,
            "unusable_logs": bad, "odds_are": "checked against real drives" if trusted else "simulator odds", "next": step}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="embr_twin field", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="do", required=True)
    n = sub.add_parser("new")
    n.add_argument("folder", type=Path)
    g = sub.add_parser("log")
    g.add_argument("csv", type=Path)
    g.add_argument("folder", type=Path)
    g.add_argument("--drive", required=True, choices=list(drives()))
    g.add_argument("--rover", required=True, help="which rover it was, for example the preset name")
    g.add_argument("--slope", type=float, metavar="DEG", help="measured slope; default: as in the program")
    g.add_argument("--heading", type=float, metavar="DEG", help="from straight up the slope, left is positive; default: as in the program")
    g.add_argument("--notes", default="")
    w = sub.add_parser("pages", help="write the pages in docs/january/ again after a change here")
    w.add_argument("folder", type=Path, nargs="?", default=Path(__file__).resolve().parents[2] / "docs" / "january")
    s = sub.add_parser("status")
    s.add_argument("folder", type=Path)
    a = ap.parse_args(argv)
    try:
        if a.do == "new":
            print("\n".join(map(str, new(a.folder))))
        elif a.do == "log":
            print(log(a.csv, a.folder, a.drive, a.rover, a.slope, a.heading, a.notes))
        elif a.do == "pages":
            a.folder.mkdir(parents=True, exist_ok=True)
            for name, page in PAGES.items():
                (a.folder / name).write_text(page(), encoding="utf-8")
        else:
            print(json.dumps(status(a.folder), indent=1))
    except (OSError, ValueError) as e:
        ap.exit(1, f"{e}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
