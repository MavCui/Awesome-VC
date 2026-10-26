"""Fixed, half-open analysis windows (module A).

Windows are anchored on an explicit as_of — never on wall-clock now().
Daily window   = [local prior day 00:00, as_of local day 00:00)
Weekly window  = [as_of-7d local 00:00,  as_of local day 00:00)
lookback_start = window start - lookback_days (overlap for source sync).

Offsets are explicit in the returned RFC3339 strings. Future-dated source
data is excluded by the store (source_updated >= window end is dropped).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

WEEK_DAYS = 7
_DAILY_LOOKBACK_DEFAULT = 3


def _parse_as_of(as_of: str, tz: ZoneInfo) -> datetime:
    text = str(as_of).strip()
    # Date-only anchor: interpret as local date at midnight in the tz.
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        dt = datetime.strptime(text, "%Y-%m-%d")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    return dt.astimezone(tz)


def make_window(
    mode: str,
    as_of: str,
    timezone: str = "Asia/Shanghai",
    lookback_days: int = _DAILY_LOOKBACK_DEFAULT,
) -> dict:
    """Return {mode, as_of, timezone, start, end, lookback_start}.

    The interval is [start, end) — half open, end exclusive.
    Raises ValueError on unknown mode.
    """
    if mode not in ("daily", "weekly"):
        raise ValueError(f"unknown window mode: {mode!r}")
    tz = ZoneInfo(timezone)
    anchor = _parse_as_of(as_of, tz)
    # Boundary at local midnight of the as_of day (exclusive).
    end = anchor.replace(hour=0, minute=0, second=0, microsecond=0)
    span_days = 1 if mode == "daily" else WEEK_DAYS
    start = end - timedelta(days=span_days)
    lookback_start = start - timedelta(days=int(lookback_days))

    def iso(dt: datetime) -> str:
        return dt.isoformat(timespec="seconds")

    return {
        "mode": mode,
        "as_of": anchor.isoformat(timespec="seconds"),
        "timezone": timezone,
        "start": iso(start),
        "end": iso(end),
        "lookback_start": iso(lookback_start),
    }
