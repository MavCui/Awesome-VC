"""Pre-call budget ledger (module A).

Q_total = Q_discovery + sum(Q_search + Q_fetch + Q_model + Q_verification + Q_retry)
C       = sum(T_input*P_input + T_cache_read*P_cache_read
               + T_cache_write*P_cache_write + T_output*P_output)/1e6 + C_API

Consumers MUST bracket every network/model call with authorize()/settle():
  rid = ledger.authorize(stage, operation, estimated)   # worst-case upper bound
  ... call ...
  ledger.settle(rid, actual, status)                  # measured truth

Rules enforced:
- Missing (None) paid price  -> PriceNotConfigured: no free-agent claims.
- Configured price 0.0       -> explicitly free.
- Reserve over hardcap       -> BudgetExceeded (call blocked, incl. L0).
- Soft line (default 80%)    -> new L1/L2 entries blocked with BudgetSoftHold
                                (queue surfaces waiting_for_budget_release).
- worst-case output tokens are reserved before the call, not after.
"""

from __future__ import annotations

import uuid

COUNTERS = ("requests", "input_tokens", "output_tokens",
            "cache_read_tokens", "cache_write_tokens", "cost_usd")
TOKEN_COUNTERS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")
_OPERATION_PRICE_KEY = {
    "fetch": "fetch",
    "search": "search",
    "verification": "search",
    "retry": "search",
    "model": "model",
}


class BudgetError(Exception):
    pass


class PriceNotConfigured(BudgetError):
    """Paid operation has no configured price — blocked, never assumed free."""


class BudgetExceeded(BudgetError):
    """Reservation would cross the hardcap."""


class BudgetSoftHold(BudgetError):
    """Soft line reached; low-priority stages must wait for release."""


class ReservationNotFound(BudgetError):
    pass


class BudgetLedger:
    def __init__(self, config: dict, period: str = "daily"):
        if period not in ("daily", "weekly"):
            raise ValueError(f"unknown budget period: {period!r}")
        self.config = config or {}
        self.period = period
        b = self.config.get("budget", {})
        self.caps = dict(b.get(period, {}))
        self.soft_pct = float(b.get("soft_pct", 80))
        self.hold_stages = set(b.get("hold_stages", ["L1", "L2"]))
        self.prices = b.get("prices", {})
        self.used = {c: 0.0 for c in COUNTERS}
        self.reserved = {c: 0.0 for c in COUNTERS}
        self._bookings: dict[str, dict] = {}

    # ----- estimation -------------------------------------------------
    def _configured_cost(self, operation: str, est: dict) -> float:
        """Always derive cost from configured token/request rates.
        Supplied cost_usd can only ADD (e.g. verification fees), never
        lower or bypass the configured floor."""
        price_key = _OPERATION_PRICE_KEY.get(operation, "fetch")
        price = self.prices.get(price_key, {})
        if price_key == "model":
            per = self._need_price(price, "input_per_1m_tokens")
            out = self._need_price(price, "output_per_1m_tokens")
            cr = self._need_price(price, "cache_read_per_1m_tokens")
            cw = self._need_price(price, "cache_write_per_1m_tokens")
            cost = (
                est.get("input_tokens", 0) * per
                + est.get("output_tokens", 0) * out
                + est.get("cache_read_tokens", 0) * cr
                + est.get("cache_write_tokens", 0) * cw
            ) / 1_000_000
        else:
            usd = self._need_price(price, "usd_per_request")
            cost = est.get("requests", 0) * usd
        # Supplied cost_usd may add extra fees but never undercut the floor.
        extra = max(0.0, float(est.get("cost_usd", 0.0)))
        return cost + extra

    # Backward-compatible alias
    def _estimate_cost(self, operation: str, est: dict) -> float:
        return self._configured_cost(operation, est)

    @staticmethod
    def _need_price(price: dict, key: str) -> float:
        val = price.get(key)
        if val is None:
            raise PriceNotConfigured(f"price missing for {key}; refusing to assume free")
        return float(val)

    # ----- authorization ----------------------------------------------
    def authorize(self, stage: str, operation: str, estimated: dict | None = None) -> str:
        est = estimated or {}
        booking = {c: 0.0 for c in COUNTERS}
        booking["requests"] = float(est.get("requests", 0))
        for c in TOKEN_COUNTERS:
            booking[c] = float(est.get(c, 0))
        booking["cost_usd"] = self._estimate_cost(operation, est)
        booking["operation"] = operation

        projected = {c: self.used[c] + self.reserved[c] + booking[c] for c in COUNTERS}

        # Hardcap: block the call if the worst case would exceed any cap.
        for c in COUNTERS:
            cap = float(self.caps.get(c, 0) or 0)
            if projected[c] > cap:
                raise BudgetExceeded(
                    f"hardcap on {c}: projected {projected[c]:.2f} > cap {cap:.2f}")

        # Soft line: low-priority new work pauses until human release.
        if stage in self.hold_stages:
            over = [c for c in COUNTERS
                    if self.caps.get(c) and projected[c] >= float(self.caps[c]) * self.soft_pct / 100.0]
            if over:
                raise BudgetSoftHold(
                    f"soft line ({self.soft_pct}%) reached on {over}; "
                    f"waiting_for_budget_release for stage {stage!r}")

        rid = "res_" + uuid.uuid4().hex[:16]
        self._bookings[rid] = booking
        for c in COUNTERS:
            self.reserved[c] += booking[c]
        return rid

    # ----- settlement --------------------------------------------------
    def settle(self, reservation: str, actual: dict | None = None, status: str = "success") -> None:
        if reservation not in self._bookings:
            raise ReservationNotFound(reservation)
        booking = self._bookings.pop(reservation)
        # Release the worst-case reservation...
        for c in COUNTERS:
            self.reserved[c] -= booking[c]
        # ...and record measured truth. Actual cost derived from configured
        # prices (not supplied override); extra fees only add.
        act = actual or {}
        operation = booking.get("operation", "fetch")
        delta = {
            "requests": float(act.get("requests", 0)),
            "input_tokens": float(act.get("input_tokens", 0)),
            "output_tokens": float(act.get("output_tokens", 0)),
            "cache_read_tokens": float(act.get("cache_read_tokens", 0)),
            "cache_write_tokens": float(act.get("cache_write_tokens", 0)),
        }
        try:
            delta["cost_usd"] = self._configured_cost(operation, delta)
        except PriceNotConfigured:
            delta["cost_usd"] = 0.0
        for c in COUNTERS:
            self.used[c] += delta[c]

    # ----- reporting ----------------------------------------------------
    def summary(self) -> dict:
        remaining = {c: max(0.0, float(self.caps.get(c, 0) or 0) - self.used[c])
                     for c in COUNTERS}
        soft_hit = any(
            self.caps.get(c) and self.used[c] >= float(self.caps[c]) * self.soft_pct / 100.0
            for c in COUNTERS
        )
        hard_hit = any(
            self.caps.get(c) and self.used[c] > float(self.caps[c])
            for c in COUNTERS
        )
        return {
            "period": self.period,
            "caps": {c: float(self.caps.get(c, 0) or 0) for c in COUNTERS},
            "used": {c: round(self.used[c], 6) for c in COUNTERS},
            "reserved": {c: round(self.reserved[c], 6) for c in COUNTERS},
            "remaining": {c: round(remaining[c], 6) for c in COUNTERS},
            "soft_pct": self.soft_pct,
            "soft_exceeded": soft_hit,
            "hard_exceeded": hard_hit,
            "open_reservations": len(self._bookings),
        }
