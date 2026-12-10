"""Read-only inventory of an EMBR checkout (current Cursor repo or a fresh clone).

Never modifies the repository: only git plumbing reads and file stats.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

from .common import sha256_file, utc_now

KINDS = {
    "mjcf_or_urdf": (".xml", ".urdf", ".xacro", ".mjcf"),
    "mesh": (".stl", ".obj", ".dae", ".glb", ".gltf", ".ply"),
    "cad": (".step", ".stp", ".sldasm", ".sldprt", ".iges", ".igs", ".x_t"),
    "raster": (".tif", ".tiff", ".ecw", ".jp2", ".npy", ".npz", ".asc", ".img"),
    "pointcloud": (".laz", ".las", ".copc"),
    "vector": (".geojson", ".gpkg", ".shp", ".kml", ".gdb"),
    "checkpoint": (".zip", ".pt", ".pth", ".onnx", ".pkl"),
    "notebook": (".ipynb",),
}
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".mypy_cache", ".pytest_cache", "dist", "build"}


def _git(root: Path, *args: str) -> str:
    p = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 else f"<git {' '.join(args)} failed: {p.stderr.strip()[:200]}>"


def audit(root: Path, hash_limit_mb: int = 50) -> dict:
    root = root.resolve()
    rep: dict = {"root": str(root), "at": utc_now(), "git": {}, "files": {k: [] for k in KINDS}, "lfs_pointers": [],
                 "large_files": [], "python_packages": [], "embr_local_sim": [], "frontend": [], "notes": []}
    if (root / ".git").exists():
        rep["git"] = {
            "head": _git(root, "rev-parse", "HEAD"), "branch": _git(root, "rev-parse", "--abbrev-ref", "HEAD"),
            "status_short": _git(root, "status", "--short")[:4000], "remotes": _git(root, "remote", "-v"),
            "log": _git(root, "log", "-15", "--format=%h %ci %an %s"), "branches": _git(root, "branch", "-a")[:3000],
            "stash": _git(root, "stash", "list")[:1000], "worktrees": _git(root, "worktree", "list"),
        }
    else:
        rep["notes"].append("not a git repository")
    for p in root.rglob("*"):
        if any(part in SKIP_DIRS for part in p.relative_to(root).parts):
            continue
        if not p.is_file():
            continue
        rel = str(p.relative_to(root))
        size = p.stat().st_size
        suffix = p.suffix.lower()
        for kind, exts in KINDS.items():
            if suffix in exts:
                entry = {"path": rel, "bytes": size}
                if size <= hash_limit_mb * 2**20:
                    entry["sha256"] = sha256_file(p)
                rep["files"][kind].append(entry)
        if size < 300 and suffix not in (".py", ".md"):
            try:
                if p.read_bytes().startswith(b"version https://git-lfs"):
                    rep["lfs_pointers"].append(rel)
            except OSError:
                pass
        if size > 50 * 2**20:
            rep["large_files"].append({"path": rel, "bytes": size})
        if p.name == "pyproject.toml":
            rep["python_packages"].append(rel)
            if "embr-local-sim" in p.read_text(errors="replace"):
                rep["embr_local_sim"].append(str(p.parent.relative_to(root)))
        if p.name == "package.json":
            rep["frontend"].append(rel)
    for k in rep["files"]:
        rep["files"][k].sort(key=lambda e: e["path"])
    if not rep["embr_local_sim"]:
        rep["notes"].append("embr-local-sim package not found: fetch upstream main (embr_autonomy/simulation/mujoco)")
    return rep


def to_markdown(rep: dict) -> str:
    out = [f"# Repository audit ({rep['at']})", "", f"Root: `{rep['root']}`", ""]
    g = rep.get("git") or {}
    if g:
        out += [f"- HEAD: `{g.get('head')}` on `{g.get('branch')}`", "", "```", g.get("status_short") or "(clean)", "```",
                "", "Recent commits:", "```", g.get("log", ""), "```"]
    out += ["", f"- embr-local-sim packages: {rep['embr_local_sim'] or 'none'}",
            f"- LFS pointers (content NOT present): {len(rep['lfs_pointers'])}",
            f"- Large files (>50 MB): {len(rep['large_files'])}", ""]
    for k, items in rep["files"].items():
        out.append(f"## {k} ({len(items)})")
        out += [f"- `{e['path']}` {e['bytes']} B" for e in items[:60]]
        if len(items) > 60:
            out.append(f"- ... {len(items) - 60} more")
        out.append("")
    if rep["notes"]:
        out += ["## Notes", *[f"- {n}" for n in rep["notes"]]]
    return "\n".join(out) + "\n"
