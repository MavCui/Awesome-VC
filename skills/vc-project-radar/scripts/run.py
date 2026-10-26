#!/usr/bin/env python3
"""Root-resolving entry point for the vc-project-radar skill.

This lets a host that symlinks the skill directory into ~/.claude/skills (or
similar) invoke the radar CLI without relying on the current working directory.
It locates the repository root (the parent of the `skills/` tree), puts it on
sys.path, and forwards all arguments to `python -m radar`.

Usage:
    python scripts/run.py daily --as-of 2026-10-26
    python scripts/run.py check-config
    python scripts/run.py registry
"""
from __future__ import annotations

import os
import sys


def _repo_root() -> str:
    # This file lives at <root>/skills/vc-project-radar/scripts/run.py
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.abspath(os.path.join(here, "..", "..", ".."))


def main(argv=None) -> int:
    root = _repo_root()
    if not os.path.isdir(os.path.join(root, "radar")):
        sys.stderr.write(
            "vc-project-radar: could not locate the repository root containing "
            "the `radar` package. Expected it above the skills/ directory.\n"
        )
        return 2
    sys.path.insert(0, root)
    from radar import cli  # noqa: E402  (path adjusted above)
    return cli.main(argv if argv is not None else sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
