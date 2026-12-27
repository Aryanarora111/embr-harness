#!/usr/bin/env python3
"""Install the EMBR V5 harness into an existing EMBR-AutoBot git checkout.

Safe by default:
  * dry run unless --apply;
  * never overwrites a file that differs (lists conflicts and copies nothing);
  * refuses main/master unless --allow-main (install on a work branch);
  * an existing CLAUDE.md or .claude/settings.json is never replaced: the EMBR versions are
    written beside them and you merge (or pass --merge-claude-md to append one import line);
  * appends missing lines to .gitignore only with --apply.

Usage:
  python3 install_v5.py --repo ~/code/EMBR-AutoBot            # dry run
  python3 install_v5.py --repo ~/code/EMBR-AutoBot --apply    # install
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parent
SKIP_NAMES = {"install_v5.py", "README_START_HERE.md", "FINAL_INDEPENDENT_REVIEW.md",
              "README.md", ".gitignore", ".gitattributes"}  # repo-only files
SKIP_PARTS = {"__pycache__", ".pytest_cache", "runs", ".git", ".github", ".venv", "media", "docs", "node_modules", "dist"}
# The dashboard and `embr_twin field` read these, so they go along although the other documents stay here.
KEEP_DOCS = {"forecasts", "corridor", "january"}
SIDE_BY_SIDE = {  # existing file in repo -> where the EMBR version goes instead
    "CLAUDE.md": "embr_harness/CLAUDE_EMBR.md",
    ".claude/settings.json": ".claude/settings.embr-proposed.json",
}
IMPORT_LINE = "@embr_harness/CLAUDE_EMBR.md"


def git(repo: Path, *args: str) -> str:
    r = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def kit_files() -> list[Path]:
    out = []
    for f in KIT.rglob("*"):
        rel = f.relative_to(KIT)
        parts = rel.parts[2:] if rel.parts[0] == "docs" and rel.parts[1:2] and rel.parts[1] in KEEP_DOCS else rel.parts
        if not f.is_file() or f.name in SKIP_NAMES or SKIP_PARTS & set(parts):
            continue
        if rel.parts[0] in {".git"} or f.suffix == ".zip":
            continue
        out.append(rel)
    return sorted(out)


def plan(repo: Path) -> dict:
    new, identical, conflicts, side = [], [], [], []
    for rel in kit_files():
        src, dst = KIT / rel, repo / rel
        if any(p.is_symlink() for p in [dst, *dst.parents] if repo in p.parents):
            conflicts.append(f"{rel} (symlink in path)")
            continue
        if not dst.exists():
            new.append((rel, rel))
        elif dst.is_file() and dst.read_bytes() == src.read_bytes():
            identical.append(rel)
        elif str(rel) in SIDE_BY_SIDE:
            alt = Path(SIDE_BY_SIDE[str(rel)])
            alt_dst = repo / alt
            if alt_dst.exists() and alt_dst.read_bytes() != src.read_bytes():
                conflicts.append(f"{alt} (exists and differs)")
            elif not alt_dst.exists():
                side.append((rel, alt))
        else:
            conflicts.append(str(rel))
    return {"new": new, "identical": identical, "conflicts": conflicts, "side": side}


def gitignore_missing(repo: Path) -> list[str]:
    wanted = [ln for ln in (KIT / "embr_harness" / "gitignore.snippet").read_text().splitlines()
              if ln.strip() and not ln.startswith("#")]
    gi = repo / ".gitignore"
    have = set(gi.read_text().splitlines()) if gi.exists() else set()
    return [ln for ln in wanted if ln not in have]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", required=True, help="root of your EMBR-AutoBot git checkout")
    ap.add_argument("--apply", action="store_true", help="copy files (default is a dry run)")
    ap.add_argument("--allow-main", action="store_true", help="allow installing while main/master is checked out")
    ap.add_argument("--merge-claude-md", action="store_true",
                    help=f"append '{IMPORT_LINE}' to an existing CLAUDE.md (once)")
    a = ap.parse_args(argv)

    repo = Path(a.repo).expanduser().resolve()
    if not (repo / ".git").exists():
        print(f"error: {repo} is not a git repository root", file=sys.stderr)
        return 2
    if repo == KIT or KIT in repo.parents or repo in KIT.parents:
        print("error: install into a separate repository, not into or around the kit folder", file=sys.stderr)
        return 2
    branch = git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    if branch in ("main", "master") and not a.allow_main:
        print(f"error: '{branch}' is checked out. Create a work branch first, e.g.\n"
              f"  git -C {repo} switch -c embr/v5-harness", file=sys.stderr)
        return 2
    if not (repo / "embr_autonomy" / "simulation" / "mujoco").is_dir():
        print("warning: embr_autonomy/simulation/mujoco not found; is this the EMBR-AutoBot repository?")
    if git(repo, "status", "--porcelain"):
        print("note: the repository has uncommitted changes; the installer will not touch them, "
              "but commit or stash first so the install is a clean diff.")

    p = plan(repo)
    gi = gitignore_missing(repo)
    print(f"repo: {repo} (branch {branch or 'unknown'})")
    print(f"{len(p['new'])} new, {len(p['identical'])} identical, {len(p['side'])} side-by-side, "
          f"{len(p['conflicts'])} conflicts, {len(gi)} .gitignore lines to add")
    for rel, alt in p["side"]:
        print(f"SIDE-BY-SIDE: {rel} exists; EMBR version goes to {alt}")
    for c in p["conflicts"]:
        print(f"CONFLICT: {c}")
    if p["conflicts"]:
        print("No files copied. Resolve conflicts (or use a fresh checkout) and re-run.")
        return 1
    if not a.apply:
        print("Dry run only. Re-run with --apply to install.")
        return 0

    for rel, dst_rel in p["new"] + p["side"]:
        dst = repo / dst_rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if str(dst_rel) == SIDE_BY_SIDE["CLAUDE.md"]:
            # imports resolve relative to the importing file, which now lives in embr_harness/
            dst.write_text((KIT / rel).read_text().replace("@embr_harness/CONSTITUTION.md", "@CONSTITUTION.md"))
        else:
            shutil.copy2(KIT / rel, dst)
        if dst.suffix in (".py",) and dst.parent.name in ("hooks",):
            dst.chmod(0o755)
    if gi:
        gpath = repo / ".gitignore"
        prefix = "" if not gpath.exists() or gpath.read_text().endswith("\n") else "\n"
        with gpath.open("a") as fh:
            fh.write(prefix + "\n# EMBR harness (install_v5.py)\n" + "\n".join(gi) + "\n")
    claude_md = repo / "CLAUDE.md"
    if any(str(rel) == "CLAUDE.md" for rel, _ in p["side"]):
        text = claude_md.read_text()
        if a.merge_claude_md and IMPORT_LINE not in text:
            with claude_md.open("a") as fh:
                fh.write(("" if text.endswith("\n") else "\n") + "\n" + IMPORT_LINE + "\n")
            print(f"appended '{IMPORT_LINE}' to CLAUDE.md")
        elif IMPORT_LINE not in text:
            print(f"ACTION: add the line '{IMPORT_LINE}' to your CLAUDE.md (or re-run with --merge-claude-md).")
    if any(str(rel) == ".claude/settings.json" for rel, _ in p["side"]):
        print("ACTION: merge .claude/settings.embr-proposed.json into .claude/settings.json by hand. "
              "The harness guard hook, sandbox and deny rules only apply once merged.")
    print("Installed without overwriting anything. Next:\n"
          "  git status && git diff --stat\n"
          "  python3 embr_harness/harness.py env\n"
          "  python3 embr_harness/harness.py validate\n"
          "  python3 -m pytest -q embr_harness/tests embr_harness/reference/tests")
    return 0


if __name__ == "__main__":
    sys.exit(main())
