"""HMAC signing of verification records.

The key lives OUTSIDE the repository (default ~/.embr-harness/keys/). Claude Code's
sandbox only allows writes inside the project, and the provided settings deny
reads of this directory, so a sandboxed agent cannot mint a valid record.
This is tamper-resistance under the documented configuration, not cryptographic
proof against a user or an unsandboxed process with full access.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from pathlib import Path

from .common import HarnessError, canonical_json


def harness_home() -> Path:
    return Path(os.environ.get("EMBR_HARNESS_HOME", Path.home() / ".embr-harness")).expanduser()


def repo_key_id(root: Path) -> str:
    return hashlib.sha256(str(root.resolve()).encode()).hexdigest()[:16]


def key_path(root: Path) -> Path:
    return harness_home() / "keys" / f"{repo_key_id(root)}.key"


def load_key(root: Path, create: bool = False) -> bytes | None:
    path = key_path(root)
    if path.exists():
        try:
            return bytes.fromhex(path.read_text().strip())
        except (OSError, ValueError) as exc:
            raise HarnessError(f"Cannot read signing key {path}: {exc}") from exc
    if not create:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    key = secrets.token_bytes(32)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(key.hex())
    return key


def sign(record: dict, key: bytes) -> dict:
    body = {k: v for k, v in record.items() if k != "hmac"}
    out = dict(body)
    out["hmac"] = hmac.new(key, canonical_json(body), hashlib.sha256).hexdigest()
    return out


def signature_ok(record: dict, key: bytes | None) -> bool:
    if key is None or "hmac" not in record:
        return False
    body = {k: v for k, v in record.items() if k != "hmac"}
    expected = hmac.new(key, canonical_json(body), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, str(record["hmac"]))
