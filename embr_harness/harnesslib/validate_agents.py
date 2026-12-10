"""Validate .claude/agents/*.md and .claude/skills/*/SKILL.md against the documented
Claude Code frontmatter fields (checked against code.claude.com docs, 2026-12-04)
plus EMBR-specific safety rules (who may spawn, who may edit)."""
from __future__ import annotations

import re
from pathlib import Path

AGENT_KEYS = {"name", "description", "tools", "disallowedTools", "model", "permissionMode", "maxTurns",
              "autoCompactWindow", "skills", "mcpServers", "hooks", "memory", "background", "omitClaudeMd", "effort",
              "isolation", "color", "initialPrompt", "experimental"}
SKILL_KEYS = {"name", "description", "when_to_use", "argument-hint", "arguments", "disable-model-invocation",
              "user-invocable", "allowed-tools", "disallowed-tools", "model", "effort", "context", "agent",
              "background", "hooks", "paths", "shell", "metadata", "license", "compatibility"}
MODELS = {"sonnet", "opus", "haiku", "fable", "inherit"}
EFFORTS = {"low", "medium", "high", "xhigh", "max"}
PERM = {"default", "acceptEdits", "auto", "dontAsk", "plan", "manual"}  # bypassPermissions rejected on purpose
KNOWN_TOOLS = {"Read", "Write", "Edit", "Glob", "Grep", "Bash", "WebFetch", "WebSearch", "Agent", "Skill",
               "NotebookEdit", "TodoWrite", "TaskCreate", "TaskUpdate", "TaskList", "TaskGet", "SendMessage", "Monitor"}
WRITE_TOOLS = {"Write", "Edit", "NotebookEdit"}

# EMBR policy: only the chief delegates; verifier/researcher never edit product files.
POLICY = {
    "embr-chief": {"must_have": {"Agent"}, "must_not": set()},
    "embr-verifier": {"must_have": {"Read", "Bash"}, "must_not": {"Agent", "Edit", "Write", "NotebookEdit"}},
    "embr-researcher": {"must_have": {"WebSearch", "WebFetch"}, "must_not": {"Agent", "Bash"}},
    "embr-scientist": {"must_have": {"Read"}, "must_not": {"Agent"}},
    "embr-builder": {"must_have": {"Edit", "Bash"}, "must_not": {"Agent", "WebSearch"}},
    "embr-tester": {"must_have": {"Bash", "Edit"}, "must_not": {"Agent"}},
}


def parse_frontmatter(text: str) -> tuple[dict, str, list[str]]:
    errs: list[str] = []
    if not text.startswith("---\n"):
        return {}, text, ["missing YAML frontmatter starting with ---"]
    end = text.find("\n---", 4)
    if end < 0:
        return {}, text, ["unterminated frontmatter"]
    block, body = text[4:end], text[end + 4:].lstrip("\n")
    data: dict = {}
    key = None
    for raw in block.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        m = re.match(r"^([A-Za-z][\w-]*):\s*(.*)$", raw)
        if m and not raw.startswith(" "):
            key, val = m.group(1), m.group(2).strip()
            if val in ("", "|", ">"):
                data[key] = [] if val == "" else ""
            else:
                data[key] = val.strip('"').strip("'")
        elif key and raw.lstrip().startswith("- "):
            if not isinstance(data.get(key), list):
                data[key] = []
            data[key].append(raw.lstrip()[2:].strip().strip('"'))
        elif key and isinstance(data.get(key), str):
            data[key] = (data[key] + " " + raw.strip()).strip()
        elif key and data.get(key) == []:
            data[key] = raw.strip()
        else:
            errs.append(f"unparsed frontmatter line: {raw!r}")
    return data, body, errs


def tool_set(value) -> set[str]:
    if value is None:
        return set()
    items = value if isinstance(value, list) else [t.strip() for t in re.split(r",(?![^()]*\))", str(value))]
    return {re.sub(r"\(.*\)$", "", t).strip() for t in items if t.strip()}


def validate_agent(path: Path) -> list[str]:
    data, body, errs = parse_frontmatter(path.read_text())
    errs = [f"{path.name}: {e}" for e in errs]
    for req in ("name", "description"):
        if not data.get(req):
            errs.append(f"{path.name}: missing {req}")
    for k in set(data) - AGENT_KEYS:
        errs.append(f"{path.name}: unknown frontmatter key {k}")
    name = data.get("name", "")
    if ":" in name:
        errs.append(f"{path.name}: name may not contain ':'")
    if data.get("model") and data["model"] not in MODELS and not str(data["model"]).startswith("claude-"):
        errs.append(f"{path.name}: model {data['model']} not an alias or full id")
    if data.get("effort") and data["effort"] not in EFFORTS:
        errs.append(f"{path.name}: effort {data['effort']} invalid")
    if data.get("permissionMode") and data["permissionMode"] not in PERM:
        errs.append(f"{path.name}: permissionMode {data['permissionMode']} not allowed (never bypassPermissions)")
    if data.get("maxTurns") and not str(data["maxTurns"]).isdigit():
        errs.append(f"{path.name}: maxTurns must be integer")
    if data.get("isolation") and data["isolation"] != "worktree":
        errs.append(f"{path.name}: isolation must be 'worktree'")
    tools = tool_set(data.get("tools"))
    unknown = {t for t in tools if t not in KNOWN_TOOLS and not t.startswith("mcp__")}
    if unknown:
        errs.append(f"{path.name}: unknown tools {sorted(unknown)}")
    if "tools" not in data:
        errs.append(f"{path.name}: tools omitted -> inherits ALL tools incl. Agent; list tools explicitly")
    pol = POLICY.get(name)
    if pol:
        missing = pol["must_have"] - tools
        forbidden = pol["must_not"] & tools
        if missing:
            errs.append(f"{path.name}: policy requires tools {sorted(missing)}")
        if forbidden:
            errs.append(f"{path.name}: policy forbids tools {sorted(forbidden)}")
    if len(body.strip()) < 200:
        errs.append(f"{path.name}: system prompt body too short to define scope")
    return errs


def validate_skill(path: Path) -> list[str]:
    data, body, errs = parse_frontmatter(path.read_text())
    rel = f"{path.parent.name}/SKILL.md"
    errs = [f"{rel}: {e}" for e in errs]
    if not data.get("description"):
        errs.append(f"{rel}: description recommended (drives auto-loading)")
    for k in set(data) - SKILL_KEYS:
        errs.append(f"{rel}: unknown key {k}")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", path.parent.name):
        errs.append(f"{rel}: directory name should be lowercase-hyphenated")
    if len(body.strip()) < 200:
        errs.append(f"{rel}: body too short")
    return errs


def validate_all(root: Path) -> list[str]:
    errs: list[str] = []
    agents = sorted((root / ".claude" / "agents").glob("*.md"))
    if not agents:
        errs.append("no agents in .claude/agents")
    names = set()
    for a in agents:
        errs += validate_agent(a)
        names.add(parse_frontmatter(a.read_text())[0].get("name"))
    for required in POLICY:
        if required not in names:
            errs.append(f"required agent {required} missing")
    for s in sorted((root / ".claude" / "skills").glob("*/SKILL.md")):
        errs += validate_skill(s)
    return errs
