#!/usr/bin/env python3
"""Regenerate the checked-in, simulated example with the real offline runner."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from radar import runner
from radar.security import public_record

AS_OF = "2026-10-26"
SAMPLE_TIME = "2026-10-26T12:00:00+00:00"


def main():
    examples = ROOT / "examples"
    with (
        TemporaryDirectory(prefix="radar-sample-") as tmp,
        patch("radar.models.utcnow_iso", return_value=SAMPLE_TIME),
        patch("radar.sources._now_utc_iso", return_value=SAMPLE_TIME),
    ):
        result = runner.execute("daily", AS_OF, store_path=str(Path(tmp) / "sample.sqlite3"),
                                out_dir=str(Path(tmp) / "out"), now=SAMPLE_TIME)
        for ext in ("json", "html"):
            (examples / f"sample_report.{ext}").write_bytes(Path(result[ext]).read_bytes())

    fixture = json.loads((ROOT / "radar/tests/fixtures/fixture_observations.json").read_text(encoding="utf-8"))
    fixture["note"] = "SIMULATED SANITIZED SAMPLE — not live data."
    (examples / "fixture_offline.json").write_text(
        json.dumps(public_record(fixture), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print("Rebuilt example HTML, JSON and fixture with the offline runner.")


if __name__ == "__main__":
    main()
