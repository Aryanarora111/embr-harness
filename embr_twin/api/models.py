"""Pydantic models: the contract of the mission-control backend (knowledge/13_BACKEND_API.md).

The OpenAPI schema generated from these is committed at embr_autonomy/twin/web/src/api/schema.json
(`python -m embr_twin.api.app --export-schema`), and the frontend types are generated from that file.
"""
from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SCHEMA_VERSION = 1
HELD_OUT_FROM = 5_000_000  # seeds from here on are reserved for one-time claims, never for interactive use
Provenance = Literal["SIM_STATE", "SENSOR", "MEASURED", "SOURCE", "COMPUTED", "ILLUSTRATIVE", "UNKNOWN", "UNAVAILABLE"]
Mode = Literal["hold", "manual", "classical", "baseline", "ppo", "sac", "hybrid"]
Seed = Annotated[int, Field(ge=0, lt=HELD_OUT_FROM, strict=True)]
Finite = Annotated[float, Field(allow_inf_nan=False)]
XY = tuple[Finite, Finite]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Envelope(Strict):
    value: float | list[float | None] | None
    unit: str
    provenance: Provenance
    source: str
    t: float | None = None

    @model_validator(mode="after")
    def _unknown_is_null(self):
        if self.provenance in ("UNKNOWN", "UNAVAILABLE") and self.value is not None:
            raise ValueError("an UNKNOWN or UNAVAILABLE value must be null")
        return self


class Labelled(Strict):
    """A block of numbers that share one provenance."""

    provenance: Provenance
    source: str
    t: float | None = None


# ---- scenarios ------------------------------------------------------------------------------
class Start(Strict):
    mode: Literal["sampled", "fixed"] = "sampled"
    E: Finite | None = None
    N: Finite | None = None
    yaw_deg: Annotated[float, Field(ge=-360, le=360, allow_inf_nan=False)] | None = None

    @model_validator(mode="after")
    def _fixed_has_a_place(self):
        if (self.mode == "fixed") != (self.E is not None and self.N is not None):
            raise ValueError("a fixed start needs E and N; a sampled start has neither")
        return self


class Goal(Strict):
    mode: Literal["sampled", "fixed", "none"] = "sampled"
    x: Finite | None = None
    y: Finite | None = None

    @model_validator(mode="after")
    def _fixed_has_a_place(self):
        if (self.mode == "fixed") != (self.x is not None and self.y is not None):
            raise ValueError("a fixed goal needs x and y; other modes have neither")
        return self


class PlacedHotspot(Strict):
    x: Finite
    y: Finite
    peak_c: Annotated[float, Field(ge=30, le=1000)]
    sigma_m: Annotated[float, Field(ge=0.05, le=2)]
    buried: bool = False


class PlacedObstacle(Strict):
    kind: Literal["rock", "log", "tree"]
    x: Finite
    y: Finite
    size_m: Annotated[float, Field(ge=0.08, le=3, description="rock diameter, log diameter or trunk diameter")]
    length_m: Annotated[float, Field(ge=0.5, le=15, description="log length or tree height")] | None = None
    yaw_deg: Annotated[float, Field(ge=-360, le=360)] = 0.0

    @model_validator(mode="after")
    def _length(self):
        if (self.kind == "rock") != (self.length_m is None):
            raise ValueError("logs and trees need length_m; rocks have none")
        return self


class RandomParameter(Strict):
    """Overrides one distribution of the scene prior. A normal with bounds is clipped, not truncated."""

    name: str
    distribution: Literal["uniform", "normal", "fixed"]
    source: Annotated[str, Field(min_length=3, max_length=300)]
    low: Finite | None = None
    high: Finite | None = None
    mean: Finite | None = None
    sd: Annotated[float, Field(ge=0, allow_inf_nan=False)] | None = None
    value: Finite | None = None

    @model_validator(mode="after")
    def _fields(self):
        need = {"uniform": ("low", "high"), "normal": ("mean", "sd"), "fixed": ("value",)}[self.distribution]
        may = need + (("low", "high") if self.distribution == "normal" else ())
        for k in ("low", "high", "mean", "sd", "value"):
            v = getattr(self, k)
            if k in need and v is None:
                raise ValueError(f"{self.name}: a {self.distribution} distribution needs {k}")
            if k not in may and v is not None:
                raise ValueError(f"{self.name}: {k} does not belong to a {self.distribution} distribution")
        if self.low is not None and self.high is not None and self.low > self.high:
            raise ValueError(f"{self.name}: low is above high")
        return self


class ScenarioSpec(Strict):
    """What a client sends. The backend adds version, status and time."""

    id: Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{2,47}$")]
    title: Annotated[str, Field(min_length=3, max_length=120)]
    description: Annotated[str, Field(max_length=1000)] = ""
    task: Literal["drive", "search"]
    terrain_id: str
    prior: str
    rover: str
    start: Start = Start()
    goal: Goal = Goal()
    hotspot_count: Annotated[int, Field(ge=0, le=6)] | None = None
    hotspots: Annotated[list[PlacedHotspot], Field(max_length=6)] = []
    obstacles: Annotated[list[PlacedObstacle], Field(max_length=60)] = []
    friction_zones: Annotated[list[Any], Field(max_length=0, description="not supported by the physics world yet")] = []
    sensor_degradation: dict[Literal["gnss_outage"], bool] = {}
    random_parameters: Annotated[list[RandomParameter], Field(max_length=40)] = []
    search_area: tuple[Finite, Finite, Finite, Finite] | None = None
    time_budget_s: Annotated[float, Field(ge=30, le=3600)] = 150.0


class Scenario(ScenarioSpec):
    schema_version: int
    version: int
    status: str
    origin: Literal["built_in", "user"]
    created_utc: str | None = None


# ---- requests -------------------------------------------------------------------------------
class SessionRequest(Strict):
    scenario: str
    scenario_version: Annotated[int, Field(ge=1)] | None = None
    seed: Seed = 1
    controller: Mode = "hold"
    speed: Annotated[float, Field(ge=0.25, le=8)] = 1.0


class ControlRequest(Strict):
    mode: Mode
    speed: Annotated[float, Field(ge=0.25, le=8)] | None = None


class CampaignRequest(Strict):
    scenario: str
    scenario_version: Annotated[int, Field(ge=1)] | None = None
    n: Annotated[int, Field(ge=1, le=500)]
    controllers: Annotated[list[Literal["classical", "baseline", "ppo", "sac", "hybrid"]], Field(min_length=1, max_length=2)]
    seed_base: Seed = 2_000_000

    @model_validator(mode="after")
    def _range(self):
        if self.seed_base + self.n > HELD_OUT_FROM:
            raise ValueError(f"seeds from {HELD_OUT_FROM} on are reserved for held-out evaluation")
        if len(set(self.controllers)) != len(self.controllers):
            raise ValueError("controllers must differ")
        return self


class EpisodeRequest(Strict):
    scenario: str
    scenario_version: Annotated[int, Field(ge=1)] | None = None
    seed: Seed = 1
    controller: Literal["classical", "baseline", "ppo", "sac", "hybrid"] = "classical"


# ---- live state -----------------------------------------------------------------------------
class RockPose(Strict):
    index: int
    pos_enu: tuple[float, float, float]
    quat_wxyz: tuple[float, float, float, float]


class RobotBlock(Labelled):
    pos_enu: tuple[float | None, float | None, float | None]
    quat_wxyz: tuple[float | None, float | None, float | None, float | None]
    vel_body: tuple[float | None, float | None, float | None]
    wheel_angle_rad: dict[str, float | None]
    moved_rocks: list[RockPose]


class EstimateBlock(Labelled):
    x: float | None
    y: float | None
    yaw: float | None
    sigma_m: float | None


class ControlBlock(Strict):
    mode: Literal["hold", "manual", "auto"]
    controller: str
    source: str | None
    reason: str | None
    generation: int
    paused: bool
    last_teleop_seq: int | None


class SupervisorBlock(Strict):
    estop: bool
    fault: str | None
    reason: str | None
    terminal: str | None
    interventions: Envelope


class LidarBlock(Labelled):
    valid: bool
    fault: str | None
    ranges_m: list[float | None]
    angles_rad: list[float | None]
    max_range_m: float | None


class ThermalBlock(Labelled):
    temps_c: list[float | None]
    angles_rad: list[float | None]
    ranges_m: list[float | None]


class SensorsBlock(Strict):
    lidar: LidarBlock
    thermal: ThermalBlock
    probe_state: str


class Track(Strict):
    key: str
    x: float
    y: float
    sigma_m: float | None
    temp_c: float | None
    sightings: int | None = None
    active: bool = False


class TracksBlock(Labelled):
    candidates: list[Track]
    registered: list[Track]
    unconfirmed: list[Track]
    repeats: list[Track]


class MissionBlock(Strict):
    state: str
    reason: str | None
    done: bool
    area: list[float]
    provenance: Provenance
    source: str


class RouteBlock(Labelled):
    status: str | None
    goal: tuple[float, float] | None
    goal_kind: str | None
    path: list[tuple[float, float]]


class StateMessage(Strict):
    type: Literal["state"]
    schema_version: int
    session_id: str
    seq: int
    tick: int
    t: float
    robot: RobotBlock
    estimate: EstimateBlock
    control: ControlBlock
    supervisor: SupervisorBlock
    sensors: SensorsBlock
    tracks: TracksBlock
    mission: MissionBlock | None
    route: RouteBlock
    values: dict[str, Envelope]


class Event(Strict):
    seq: int
    t: float
    kind: Literal["session", "mode", "estop", "fault", "rearm", "intervention", "mission", "detection", "probe",
                  "episode"]
    text: str


class EventsMessage(Strict):
    type: Literal["events"]
    schema_version: int
    items: list[Event]


class CoverageMessage(Labelled):
    type: Literal["coverage"]
    schema_version: int
    area: list[float]
    cell_m: float
    nx: int
    ny: int
    seen: str = Field(description="one character per cell, 1 = looked at; row 0 is the south edge")


class TruthHotspot(Strict):
    x: float
    y: float
    z: float
    peak_c: float
    sigma_m: float
    buried: bool


class DebugTruthMessage(Labelled):
    """Hidden state of the simulated world. Sent only to clients that ask for it."""

    type: Literal["debug_truth"]
    schema_version: int
    label: str
    hotspots: list[TruthHotspot]
    estimate_error_m: float | None
    ground_friction: float | None
    touching: list[str]


class SessionInfo(Strict):
    session_id: str
    scenario: str
    scenario_version: int
    title: str
    task: str
    seed: int
    controller: str
    rover: str
    state: str
    speed: Envelope
    terrain_id: str
    ws: str
    events: list[Event]


# ---- client messages ------------------------------------------------------------------------
Stick = Annotated[float, Field(ge=-1, le=1, allow_inf_nan=False)]


class TeleopMessage(Strict):
    type: Literal["teleop"]
    left: Stick
    right: Stick
    seq: Annotated[int, Field(ge=0, strict=True)]
    generation: int | None = None


class SimpleMessage(Strict):
    type: Literal["pause", "resume", "step", "estop"]


class DebugTruthRequest(Strict):
    type: Literal["debug_truth"]
    on: bool


class ClientMessage(BaseModel):
    message: Annotated[TeleopMessage | SimpleMessage | DebugTruthRequest, Field(discriminator="type")]
