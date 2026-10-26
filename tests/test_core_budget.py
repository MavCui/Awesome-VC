"""Core tests: pre-call reservation, hardcap, soft hold, missing-price block, cost floor."""
import unittest

from radar.budget import (
    BudgetExceeded,
    BudgetLedger,
    BudgetSoftHold,
    PriceNotConfigured,
)


def _cfg(in_price=2.0, out_price=8.0, search_price=0.0,
         daily_requests=10, daily_output=1000, daily_cost=1.0):
    return {
        "budget": {
            "soft_pct": 80,
            "hold_stages": ["L1", "L2"],
            "daily": {
                "requests": daily_requests, "input_tokens": 1000, "output_tokens": daily_output,
                "cache_read_tokens": 1000, "cache_write_tokens": 1000, "cost_usd": daily_cost,
            },
            "weekly": {
                "requests": 100, "input_tokens": 0, "output_tokens": 0,
                "cache_read_tokens": 0, "cache_write_tokens": 0, "cost_usd": 5.0,
            },
            "prices": {
                "search": {"usd_per_request": search_price},
                "fetch": {"usd_per_request": 0.0},
                "model": {
                    "input_per_1m_tokens": in_price,
                    "output_per_1m_tokens": out_price,
                    "cache_read_per_1m_tokens": in_price,
                    "cache_write_per_1m_tokens": in_price,
                },
            },
        },
    }


class TestBudget(unittest.TestCase):
    def test_authorize_settle_records_usage(self):
        led = BudgetLedger(_cfg(in_price=0.0, out_price=0.0))
        rid = led.authorize("L0", "search", {"requests": 2})
        led.settle(rid, {"requests": 2})
        self.assertEqual(led.summary()["used"]["requests"], 2)

    def test_hardcap_blocks_over_reservation(self):
        led = BudgetLedger(_cfg())
        with self.assertRaises(BudgetExceeded):
            led.authorize("L0", "search", {"requests": 11})

    def test_worst_case_output_reserved_before_call(self):
        led = BudgetLedger(_cfg(in_price=0.0, out_price=0.0))
        rid = led.authorize("L0", "model", {"input_tokens": 100, "output_tokens": 800})
        self.assertEqual(led.summary()["reserved"]["output_tokens"], 800)
        led.settle(rid, {"input_tokens": 100, "output_tokens": 200})
        self.assertEqual(led.summary()["used"]["output_tokens"], 200)

    def test_soft_line_holds_l1_l2_only(self):
        led = BudgetLedger(_cfg(in_price=0.0, out_price=0.0))
        rid = led.authorize("L0", "model", {"output_tokens": 820})
        led.settle(rid, {"output_tokens": 820})
        with self.assertRaises(BudgetSoftHold):
            led.authorize("L1", "model", {"output_tokens": 1})
        rid2 = led.authorize("discovery", "search", {"requests": 1})
        led.settle(rid2, {"requests": 1})
        self.assertTrue(led.summary()["soft_exceeded"])

    def test_missing_price_blocks_zero_assumption(self):
        led = BudgetLedger(_cfg(in_price=None, out_price=None))
        with self.assertRaises(PriceNotConfigured):
            led.authorize("L0", "model", {"output_tokens": 100})

    def test_weekly_period_caps(self):
        led = BudgetLedger(_cfg(), period="weekly")
        with self.assertRaises(BudgetExceeded):
            led.authorize("L0", "search", {"requests": 101})


class TestCostFloor(unittest.TestCase):
    def test_supplied_zero_cost_cannot_bypass_token_rates(self):
        # 2/M in + 8/M out; 1000 each => .010 floor
        led = BudgetLedger(_cfg())
        rid = led.authorize("L0", "model",
                            {"input_tokens": 1000, "output_tokens": 1000, "cost_usd": 0.0})
        self.assertEqual(led.summary()["reserved"]["cost_usd"], 0.01)
        led.settle(rid, {"input_tokens": 1000, "output_tokens": 1000})
        self.assertEqual(led.summary()["used"]["cost_usd"], 0.01)

    def test_mixed_cache_tokens_priced(self):
        led = BudgetLedger(_cfg())
        rid = led.authorize("L0", "model",
                            {"input_tokens": 100, "cache_read_tokens": 200,
                             "cache_write_tokens": 50, "output_tokens": 100})
        # (100*2 + 200*2 + 50*2 + 100*8)/1e6 = (200+400+100+800)/1e6 = .0015
        self.assertAlmostEqual(led.summary()["reserved"]["cost_usd"], 0.0015)

    def test_null_price_blocked_despite_supplied_cost(self):
        led = BudgetLedger(_cfg(in_price=None, out_price=None))
        with self.assertRaises(PriceNotConfigured):
            led.authorize("L0", "model", {"output_tokens": 100, "cost_usd": 0.0})


if __name__ == "__main__":
    unittest.main()
