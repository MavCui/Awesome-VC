#!/usr/bin/env python3
"""Generate the checked-in sanitized SAMPLE report from the offline fixture.

This writes examples/fixture_offline.json (simulated observations) and
examples/sample_report.{json,html} (the scrubbed public report). All data is
SIMULATED SANITIZED SAMPLE data — not live crawled data, not real contacts.
Run from repo root:  python3 examples/generate_sample.py
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests import _fakes
from radar import runner


def main():
    collab = _fakes.build_collab()
    here = os.path.dirname(os.path.abspath(__file__))
    # store/output must live OUTSIDE the repo (private state); use a temp dir.
    private = tempfile.mkdtemp(prefix="radar-sample-")
    res = runner.execute(
        "daily", "2026-10-26",
        collab=collab,
        store_path=os.path.join(private, "sample.sqlite3"),
        out_dir=os.path.join(private, "out"),
        now="2026-10-26T12:00:00+00:00",
    )
    # copy artifacts into examples/ with stable names
    report_dir = here
    sample_json = os.path.join(report_dir, "sample_report.json")
    sample_html = os.path.join(report_dir, "sample_report.html")
    with open(res["json"], encoding="utf-8") as f:
        data = json.load(f)
    data["meta"]["simulated_sample"] = True
    with open(sample_json, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n")
    from radar import report as rpt
    with open(sample_html, "w", encoding="utf-8") as f:
        f.write(rpt.render_html(data))
    # dump the fixture observations too (scrubbed: no contacts in git)
    col = collab.sources.collect(_fakes.DEFAULT_CFG,
                                _fakes.make_window("daily", "2026-10-26"), {},
                                collab.budget.BudgetLedger(_fakes.DEFAULT_CFG))
    scrubbed = _fakes.public_record(col["observations"])
    fixture = {
        "_label": "SIMULATED SANITIZED SAMPLE — offline fixture input, not live data; contacts redacted",
        "observations": scrubbed,
    }
    with open(os.path.join(report_dir, "fixture_offline.json"), "w", encoding="utf-8") as f:
        f.write(json.dumps(fixture, indent=2, ensure_ascii=False) + "\n")
    print("wrote", sample_json, sample_html, os.path.join(report_dir, "fixture_offline.json"))


if __name__ == "__main__":
    main()
