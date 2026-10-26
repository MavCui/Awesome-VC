"""Configuration loading (module A).

Defaults are safe and fully offline: fixture source only, no live networks,
no paid pricing, no credentials. Live mode and paid adapters are explicit
opt-in through a user-supplied config file.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
_DEFAULT_FILE = _REPO_ROOT / "config" / "default.json"

_ALLOWED_MODES = ("offline", "live")


def _load_default_file() -> dict:
    with open(_DEFAULT_FILE, "r", encoding="utf-8") as fh:
        return json.load(fh)


def default_config() -> dict:
    """Deep copy of the safe offline default configuration."""
    return copy.deepcopy(_load_default_file())


def _deep_merge(base: dict, overlay: dict) -> dict:
    out = copy.deepcopy(base)
    for key, val in (overlay or {}).items():
        if isinstance(val, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], val)
        else:
            out[key] = copy.deepcopy(val)
    return out


def load_config(path: str | None = None) -> dict:
    """Load configuration merged onto safe defaults.

    path=None returns defaults. A JSON file path overrides values by deep
    merge. mode must be 'offline' (default) or 'live' (explicit opt-in).
    """
    cfg = default_config()
    if path:
        with open(path, "r", encoding="utf-8") as fh:
            user = json.load(fh)
        if not isinstance(user, dict):
            raise ValueError("config file must contain a JSON object")
        cfg = _deep_merge(cfg, user)
    if cfg.get("mode") not in _ALLOWED_MODES:
        raise ValueError(f"unknown mode: {cfg.get('mode')!r}")
    return cfg
