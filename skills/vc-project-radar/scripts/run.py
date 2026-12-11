#!/usr/bin/env python3
"""Standalone root-resolving entry point for the packaged vc-project-radar skill."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _candidate_roots() -> list[Path]:
    here = Path(__file__).resolve().parent
    roots = [here.parent, here.parents[2] if len(here.parents) > 2 else here.parent]
    env = os.environ.get("AWESOME_VC_ROOT")
    if env:
        roots.insert(0, Path(env).expanduser().resolve())
    ordered: list[Path] = []
    for root in roots:
        root = root.resolve()
        if root not in ordered:
            ordered.append(root)
    return ordered


def main(argv=None) -> int:
    for root in _candidate_roots():
        if (root / "radar").is_dir():
            sys.path.insert(0, str(root))
            from radar import cli

            return cli.main(argv if argv is not None else sys.argv[1:])
    sys.stderr.write(
        "vc-project-radar: could not locate the packaged `radar` directory. "
        "Keep SKILL.md, radar/, config/ and scripts/ together in the skill zip, "
        "or set AWESOME_VC_ROOT.\n"
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
