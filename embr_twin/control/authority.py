"""One command authority for every interface (API, Viser viewer, scripts). Audit P0-03.

Exactly one source may move the rover at a time. The rules, all tested in tests/test_authority.py:
  * modes are `hold`, `auto`, `manual`. Only an explicit `set_mode` starts motion.
  * a manual command is a short-lived permission: it expires `ttl_s` after it was received, on the
    wall clock and on the simulation clock, whichever is first (deadman).
  * every mode change, e-stop, reset, fault and episode end starts a new generation and deletes the
    stored command. A client may send the generation it saw; an old one is refused.
  * e-stop latches through mode changes and episode resets. Releasing it leaves the rover in `hold`.
  * when an episode ends (goal, timeout, tip-over, fault) the rover holds until a reset.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Callable

MODES = ("hold", "auto", "manual")


class CommandRefused(ValueError):
    """The request was not accepted. `status` is the HTTP code the API returns."""

    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Decision:
    vx: float  # -1..1 of the rover limits
    wz: float
    source: str  # auto | manual | hold | estop | terminal
    reason: str
    generation: int


class CommandAuthority:
    def __init__(self, mode: str = "hold", ttl_s: float = 0.3, clock: Callable[[], float] = time.monotonic) -> None:
        self.ttl, self.clock = ttl_s, clock
        self.generation, self.estop, self.terminal = 0, False, None
        self._cmd = None
        self.mode = "hold"
        if mode != "hold":
            self.set_mode(mode)

    def _new_generation(self) -> None:
        self.generation += 1
        self._cmd = None

    def set_mode(self, mode: str) -> int:
        if mode not in MODES:
            raise CommandRefused(f"mode must be one of {', '.join(MODES)}", 400)
        if mode != "hold" and self.estop:
            raise CommandRefused("e-stop is latched; release it first")
        if mode != "hold" and self.terminal:
            raise CommandRefused(f"episode is over ({self.terminal}); reset first")
        self.mode = mode
        self._new_generation()
        return self.generation

    def submit(self, vx, wz, sim_t: float, generation: int | None = None) -> tuple[float, float]:
        """Store a manual command. Raises CommandRefused instead of silently correcting bad input."""
        if self.estop:
            raise CommandRefused("e-stop is latched")
        if self.terminal:
            raise CommandRefused(f"episode is over ({self.terminal}); reset first")
        if self.mode != "manual":
            raise CommandRefused("switch to manual mode first")
        if generation is not None and generation != self.generation:
            raise CommandRefused(f"stale generation {generation}, now {self.generation}")
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in (vx, wz)):
            raise CommandRefused("vx and wz must be numbers", 400)
        if not (math.isfinite(vx) and math.isfinite(wz)):
            raise CommandRefused("vx and wz must be finite", 400)
        c = (max(-1.0, min(1.0, float(vx))), max(-1.0, min(1.0, float(wz))))
        self._cmd = (*c, self.clock(), sim_t)
        return c

    def set_estop(self, on: bool) -> None:
        if on == self.estop:
            if on:
                self._new_generation()
            return
        self.estop, self.mode = on, "hold"
        self._new_generation()

    def end_episode(self, outcome: str) -> None:
        if self.terminal is None:
            self.terminal, self.mode = outcome, "hold"
            self._new_generation()

    def new_episode(self, mode: str = "hold") -> None:
        self.terminal, self.mode = None, "hold"
        self._new_generation()
        if mode != "hold" and not self.estop:
            self.set_mode(mode)

    def fresh(self, sim_t: float) -> bool:
        return (self._cmd is not None and self.clock() - self._cmd[2] <= self.ttl
                and 0.0 <= sim_t - self._cmd[3] <= self.ttl)

    def decide(self, sim_t: float, auto: Callable[[], tuple[float, float]]) -> Decision:
        """The one request to execute now. `auto` is only called when autonomy has authority."""
        g = self.generation
        if self.estop:
            return Decision(0.0, 0.0, "estop", "e-stop latched", g)
        if self.terminal:
            return Decision(0.0, 0.0, "terminal", self.terminal, g)
        if self.mode == "manual":
            if self.fresh(sim_t):
                return Decision(self._cmd[0], self._cmd[1], "manual", "fresh command", g)
            self._cmd = None
            return Decision(0.0, 0.0, "hold", "no fresh manual command", g)
        if self.mode == "auto":
            vx, wz = (float(v) for v in auto())
            if not (math.isfinite(vx) and math.isfinite(wz)):
                return Decision(0.0, 0.0, "hold", "nonfinite autonomous request", g)
            return Decision(max(-1.0, min(1.0, vx)), max(-1.0, min(1.0, wz)), "auto", "autonomy", g)
        return Decision(0.0, 0.0, "hold", "hold", g)

    def snapshot(self) -> dict:
        return {"mode": self.mode, "estop": self.estop, "terminal": self.terminal, "generation": self.generation}
