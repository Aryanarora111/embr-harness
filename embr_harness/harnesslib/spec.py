"""Load and validate the protected gate specification (embr_harness/spec/gates.json)."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .common import SPEC_GATES, HarnessError, canonical_json, check_id, load_json, sha256_bytes

CHECK_TYPES = {"command", "metrics", "files", "pytest", "forbid_regex", "require_regex"}
OBJECTIVE_TYPES = CHECK_TYPES  # every check type is machine-evaluated
GATE_KEYS = {
    "id", "title", "feature", "phase", "depends_on", "priority", "inputs", "checks",
    "requires_verifier", "manual_review", "frozen_tests", "notes", "owner_role", "target_only",
}
CHECK_KEYS = {
    "id", "type", "cmd", "cwd", "timeout_s", "expect_exit", "metrics_file", "thresholds",
    "paths", "json_keys", "may_be_empty", "json_types", "json_patterns", "min_passed", "max_failed", "max_skipped",
    "glob", "pattern", "allow_files", "min_matches", "env",
}
JSON_TYPES = {"object": dict, "array": list, "string": str, "number": (int, float), "boolean": bool}


def load_spec(root: Path) -> dict[str, Any]:
    spec = load_json(root / SPEC_GATES)
    errors = validate_spec(spec)
    if errors:
        raise HarnessError("gates.json invalid:\n  " + "\n  ".join(errors))
    return spec


def gate_map(spec: dict) -> dict[str, dict]:
    return {g["id"]: g for g in spec["gates"]}


def gate_hash(gate: dict) -> str:
    """Hash of the acceptance definition. Any edit to a gate's checks reopens it."""
    return sha256_bytes(canonical_json(gate))


def _at_least_one(v: Any) -> bool:
    return type(v) is int and v >= 1


def _regex_errors(pattern: str) -> list[str]:
    try:
        re.compile(pattern)
    except re.error as exc:
        return [f"bad pattern {pattern!r}: {exc}"]
    return []


def _json_rule_errors(c: dict) -> list[str]:
    """The optional JSON rules must name a key that json_keys requires, or they would never be applied."""
    errs = []
    keys = set(c.get("json_keys", []))
    for rule in ("may_be_empty", "json_types", "json_patterns"):
        extra = set(c.get(rule, [])) - keys
        if extra:
            errs.append(f"{rule} names keys missing from json_keys: {sorted(extra)}")
    errs += [f"unknown JSON type {t!r}" for t in c.get("json_types", {}).values() if t not in JSON_TYPES]
    for pattern in c.get("json_patterns", {}).values():
        errs += _regex_errors(pattern)
    return errs


def validate_spec(spec: Any) -> list[str]:
    errs: list[str] = []
    if not isinstance(spec, dict):
        return ["spec must be an object"]
    if spec.get("schema_version") != 2:
        errs.append("schema_version must be 2")
    gates = spec.get("gates")
    if not isinstance(gates, list) or not gates:
        return errs + ["gates must be a non-empty list"]
    ids: set[str] = set()
    for g in gates:
        gid = g.get("id", "?")
        try:
            check_id(gid, "gate id")
        except HarnessError as exc:
            errs.append(str(exc))
        if gid in ids:
            errs.append(f"duplicate gate id {gid}")
        ids.add(gid)
        extra = set(g) - GATE_KEYS
        if extra:
            errs.append(f"{gid}: unknown keys {sorted(extra)}")
        for key in ("title", "depends_on", "priority", "checks"):
            if key not in g:
                errs.append(f"{gid}: missing {key}")
        if not isinstance(g.get("depends_on", []), list):
            errs.append(f"{gid}: depends_on must be list")
        if not isinstance(g.get("priority", 0), int):
            errs.append(f"{gid}: priority must be int")
        if g.get("target_only"):
            if not g.get("depends_on") or g.get("checks"):
                errs.append(f"{gid}: a target_only gate needs dependencies and no checks (its checks are never run)")
        elif not g.get("inputs"):
            errs.append(f"{gid}: needs inputs, or no code change could ever reopen it")
        checks = g.get("checks", [])
        if not isinstance(checks, list):
            errs.append(f"{gid}: checks must be list")
            continue
        if not g.get("target_only") and not any(c.get("type") in OBJECTIVE_TYPES for c in checks):
            errs.append(f"{gid}: needs at least one objective check (only target_only gates may aggregate)")
        cids: set[str] = set()
        for c in checks:
            cid = c.get("id", "?")
            if cid in cids:
                errs.append(f"{gid}: duplicate check id {cid}")
            cids.add(cid)
            t = c.get("type")
            if t not in CHECK_TYPES:
                errs.append(f"{gid}/{cid}: unknown type {t}")
                continue
            extra = set(c) - CHECK_KEYS
            if extra:
                errs.append(f"{gid}/{cid}: unknown keys {sorted(extra)}")
            if t in {"command", "metrics", "pytest"} and not isinstance(c.get("cmd"), str):
                errs.append(f"{gid}/{cid}: cmd string required")
            if t == "metrics":
                th = c.get("thresholds")
                if not isinstance(th, dict) or not th or not c.get("metrics_file"):
                    errs.append(f"{gid}/{cid}: metrics needs metrics_file and non-empty thresholds")
                else:
                    for k, rule in th.items():
                        if (not isinstance(rule, dict) or not set(rule) <= {"min", "max", "eq"} or not rule
                                or None in rule.values()):
                            errs.append(f"{gid}/{cid}: bad threshold rule for {k}")
            if t == "pytest" and not _at_least_one(c.get("min_passed")):
                errs.append(f"{gid}/{cid}: pytest needs integer min_passed >= 1")
            if t == "require_regex" and not _at_least_one(c.get("min_matches", 1)):
                errs.append(f"{gid}/{cid}: min_matches must be an integer >= 1")
            if t == "files" and not c.get("paths"):
                errs.append(f"{gid}/{cid}: files needs paths")
            if t == "files":
                errs += [f"{gid}/{cid}: {e}" for e in _json_rule_errors(c)]
            if t in {"forbid_regex", "require_regex"}:
                if not (c.get("glob") and c.get("pattern")):
                    errs.append(f"{gid}/{cid}: regex check needs glob and pattern")
                else:
                    errs += [f"{gid}/{cid}: {e}" for e in _regex_errors(c["pattern"])]
    for g in gates:
        for d in g.get("depends_on", []):
            if d not in ids:
                errs.append(f"{g.get('id')}: unknown dependency {d}")
    # cycle detection
    graph = {g.get("id"): list(g.get("depends_on", [])) for g in gates}
    state: dict[str, int] = {}

    def visit(n: str, stack: list[str]) -> None:
        if state.get(n) == 1:
            errs.append("cycle: " + " -> ".join(stack + [n]))
            return
        if state.get(n) == 2 or n not in graph:
            return
        state[n] = 1
        for d in graph[n]:
            visit(d, stack + [n])
        state[n] = 2

    for n in graph:
        visit(n, [])
    targets = spec.get("targets", {})
    if not isinstance(targets, dict) or not targets:
        errs.append("targets must map names to gate ids")
    else:
        for name, gid in targets.items():
            if gid not in ids:
                errs.append(f"target {name} -> unknown gate {gid}")
    return errs


def topo_order(spec: dict) -> list[str]:
    graph = {g["id"]: g["depends_on"] for g in spec["gates"]}
    order: list[str] = []
    seen: set[str] = set()

    def visit(n: str) -> None:
        if n in seen:
            return
        seen.add(n)
        for d in graph[n]:
            visit(d)
        order.append(n)

    for n in sorted(graph):
        visit(n)
    return order
