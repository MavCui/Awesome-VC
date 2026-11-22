"""Command-line interface for the VC project radar (module C).

Subcommands
-----------
  daily / weekly   run a fixed-window scan (offline fixture by default; --live
                   required for real network sources).
  replay           re-render a previously checkpointed run offline.
  correct          apply a non-destructive correction to an entity.
  signal           on-demand external signals for one existing entity.
  registry         list source adapters and their declared status.
  check-config     resolve config and show provider/budget status (no secrets).
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from . import runner


def _json_print(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True))


def _read_patch(arg: str | None) -> dict:
    if not arg:
        return {}
    if arg.startswith("@"):
        with open(arg[1:], "r", encoding="utf-8") as f:
            return json.load(f)
    return json.loads(arg)


def _list_registry() -> list:
    """Read-only listing of source adapters from radar/registry/*.json.

    Tolerant: if B has not yet populated the directory, returns an empty list
    and the CLI reports honestly. Never edits these files.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    reg_dir = os.path.join(here, "registry")
    rows: list = []
    if not os.path.isdir(reg_dir):
        return rows
    for name in sorted(os.listdir(reg_dir)):
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(reg_dir, name), "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as exc:  # pragma: no cover - defensive
            rows.append({"source": name, "status": "unreadable", "error": str(exc)})
            continue
        if isinstance(data, list):
            rows.extend(data)
        else:
            rows.append(data)
    return rows


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="radar", description="VC early-stage project radar")
    sub = p.add_subparsers(dest="cmd", required=True)

    def add_run(sp):
        sp.add_argument("--as-of", required=True, help="fixed date YYYY-MM-DD (local tz)")
        sp.add_argument("--timezone", default=None)
        sp.add_argument("--config", default=None)
        sp.add_argument("--store", default=None, help="override store sqlite path")
        sp.add_argument("--out", default=None, help="override report output dir")
        sp.add_argument("--live", action="store_true",
                        help="enable live network sources (default offline fixture)")

    add_run(sub.add_parser("daily", help="daily fixed-window scan"))
    add_run(sub.add_parser("weekly", help="weekly 7-day scan (dedup in store)"))

    rp = sub.add_parser("replay", help="re-render a checkpointed run offline")
    rp.add_argument("--run-id", required=True)
    rp.add_argument("--config", default=None)
    rp.add_argument("--out", default=None)
    rp.add_argument("--store", default=None, help="override store sqlite path")

    cp = sub.add_parser("correct", help="correct an entity non-destructively")
    cp.add_argument("--entity-id", required=True)
    cp.add_argument("--reason", required=True)
    cp.add_argument("--patch", default=None, help='JSON string or @file.json')
    cp.add_argument("--config", default=None)
    cp.add_argument("--store", default=None, help="override store sqlite path")

    sg = sub.add_parser("signal", help="on-demand external signals for one existing entity")
    sg.add_argument("--entity-id", required=True)
    sg.add_argument("--as-of", required=True, help="fixed date YYYY-MM-DD (local tz)")
    sg.add_argument("--days", type=int, default=7, help="half-open lookback window [as_of-days, as_of)")
    sg.add_argument("--timezone", default=None)
    sg.add_argument("--config", default=None)
    sg.add_argument("--store", default=None, help="override store sqlite path")
    sg.add_argument("--out", default=None, help="override signal output dir")

    sub.add_parser("registry", help="list source adapters and status")
    sub.add_parser("check-config", help="resolve config and show provider/budget status")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)

    if args.cmd in ("daily", "weekly"):
        result = runner.execute(
            mode=args.cmd,
            as_of=args.as_of,
            timezone=args.timezone,
            config_path=args.config,
            store_path=args.store,
            out_dir=args.out,
            live=args.live,
        )
        _json_print(result)
        return 0

    if args.cmd == "replay":
        result = runner.replay(args.run_id, out_dir=args.out, config_path=args.config,
                               store_path=args.store)
        _json_print(result)
        return 0

    if args.cmd == "correct":
        patch = _read_patch(args.patch)
        result = runner.correct(args.entity_id, patch, args.reason,
                               config_path=args.config, store_path=args.store)
        _json_print(result)
        return 0

    if args.cmd == "signal":
        result = runner.signal_entity(
            entity_id=args.entity_id,
            as_of=args.as_of,
            days=args.days,
            timezone=args.timezone,
            config_path=args.config,
            store_path=args.store,
            out_dir=args.out,
        )
        _json_print(result)
        return 0

    if args.cmd == "registry":
        rows = _list_registry()
        if not rows:
            print("(no registry entries yet; source adapters are registered by module B)")
        else:
            for r in rows:
                print(json.dumps(r, ensure_ascii=False, sort_keys=True))
        return 0

    if args.cmd == "check-config":
        from . import runner as _r
        collab = _r._default_collab()
        cfg = collab.config.load_config(None) or {}
        research = cfg.get("research") or {}
        budget = cfg.get("budget") or {}
        shown = {
            "mode": cfg.get("mode"),
            "timezone": cfg.get("timezone"),
            "lookback_days": cfg.get("lookback_days"),
            "store_path": "~/" + os.path.relpath(
                os.path.expanduser(cfg.get("store", {}).get("path", "~/.local")),
                os.path.expanduser("~"),
            ),
            "output_dir": "~/" + os.path.relpath(
                os.path.expanduser(cfg.get("output", {}).get("dir", "~/.local")),
                os.path.expanduser("~"),
            ),
            "search_provider": research.get("search_provider"),
            "llm_provider": research.get("llm_provider"),
            "daily_budget": budget.get("daily"),
            "weekly_budget": budget.get("weekly"),
        }
        sig = ((cfg.get("signals") or {}).get("last30days") or {})
        shown["signals"] = {
            "enabled": bool(sig.get("enabled")),
            "engine_dir": sig.get("engine_dir"),
            "schema_version": sig.get("schema_version"),
            "lanes": sig.get("lanes"),
            "isolation": sig.get("isolation"),
            "consent": sig.get("consent"),
        }
        _json_print(shown)
        return 0

    return 2


if __name__ == "__main__":
    sys.exit(main())
