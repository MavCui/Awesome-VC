<!--
  DISABLED / HISTORICAL TEMPLATE — DO NOT ACTIVATE.
  This repository ships NO enabled scheduler for the radar. The snippets below are
  disabled examples only, kept so a human can wire their own cron / systemd /
  GitHub Actions deliberately. Nothing here is installed, enabled, or executed by
  this implementation.

  Contract:
    * Daily window:   fixed half-open [local prior day, as_of)
    * Weekly window:   fixed half-open [as_of-7d, as_of)
    * as_of is explicit; the runner NEVER calls now() to move the window.
    * Private store + reports live OUTSIDE the repo (~/.local/share/awesome-vc/).
    * Offline by default; live sources require --live AND per_source.<id>.enabled=true.
-->
# ---------------------------------------------------------------------------
# Daily radar — DISABLED example (uncomment + adapt to your own scheduler)
# ---------------------------------------------------------------------------
# 0 8 * * *  cd /path/to/awesome-vc && \
#    python -m radar daily --as-of $(date +\%F) \
#      --store ~/.local/share/awesome-vc/radar.sqlite3 \
#      --out   ~/.local/share/awesome-vc/out
#
# Notes:
#  * This cron line is NOT installed by this repo. Leave it commented.
#  * To use live sources, add --live AND set sources.per_source.<id>.enabled=true
#    in a config file passed via --config.
#  * Rate-limit 429 is recorded as rate_limited and retried, never as NOT FOUND.

# ---------------------------------------------------------------------------
# Weekly radar — DISABLED example (dedup aggregation in the durable store)
# ---------------------------------------------------------------------------
# 0 9 * * 1  cd /path/to/awesome-vc && \
#    python -m radar weekly --as-of $(date +\%F) \
#      --store ~/.local/share/awesome-vc/radar.sqlite3 \
#      --out   ~/.local/share/awesome-vc/out
#
# Notes:
#  * Weekly does NOT concatenate daily runs; it re-aggregates the 7-day window
#    from the durable store.
#  * Re-running the same (mode, as_of, timezone) is idempotent: the run is
#    flagged redelivered and no duplicate rows are created.
