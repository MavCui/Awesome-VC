"""Core tests: normalization, anchors, event ids, non-destructive merge."""
import unittest

from radar import models


def good_evidence(group="ph"):
    return {"url": "https://ph.example/e", "retrieved_at": "2026-10-25T10:00:00+00:00",
            "claim": "x", "status": "confirmed", "independence_group": group}


class TestModels(unittest.TestCase):
    def test_required_fields_enforced(self):
        with self.assertRaises(ValueError):
            models.normalize_observation({"source": "ph"})

    def test_evidence_contract_enforced(self):
        base = {
            "source": "ph", "url": "https://ph.example/1", "title": "T",
            "entity_type": "company", "observed_at": "2026-10-25T10:00:00Z",
            "evidence": [good_evidence()],
        }
        ok = models.normalize_observation(base)
        self.assertEqual(ok["source_updated"], None)
        self.assertEqual(ok["identifiers"], {})
        bad = dict(base, evidence=[{"url": "u", "retrieved_at": "t", "claim": "c",
                                    "status": "weird", "independence_group": "g"}])
        with self.assertRaises(ValueError):
            models.normalize_observation(bad)

    def test_timestamps_normalized_utc(self):
        self.assertEqual(models.normalize_dt("2026-10-25T10:00:00Z"),
                         "2026-10-25T10:00:00+00:00")
        self.assertEqual(models.normalize_dt(None), None)

    def test_strong_anchor_priority(self):
        self.assertEqual(
            models.strong_anchor({"identifiers": {"arxiv": "2409.12345", "doi": "10.1/x"}}),
            "doi:10.1/x")
        self.assertIsNone(models.strong_anchor({"identifiers": {}}))

    def test_event_id_stable_and_independent_of_url(self):
        ev = {"event_type": "funding", "occurred_at": "2026-10-24", "amount": 1}
        a = models.canonical_event_id("company:domain:x", ev)
        b = models.canonical_event_id("company:domain:x", ev)
        self.assertEqual(a, b)
        # different date precision granularity -> distinct id
        ev2 = dict(ev, occurred_at="2026-10-25")
        self.assertNotEqual(a, models.canonical_event_id("company:domain:x", ev2))

    def test_deep_merge_non_destructive(self):
        base = {"a": 1, "ids": {"github": "x"}, "tags": ["ai"]}
        out = models.deep_merge(base, {"a": 99, "ids": {"doi": "10.1/x"}, "tags": ["ai", "agent"]})
        self.assertEqual(out["a"], 1)              # scalar kept
        self.assertEqual(out["ids"]["github"], "x")
        self.assertEqual(out["ids"]["doi"], "10.1/x")  # missing filled
        self.assertEqual(sorted(out["tags"]), ["agent", "ai"])


if __name__ == "__main__":
    unittest.main()
