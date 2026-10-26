"""Core tests: baseline, idempotence, half-open filtering, backfill, weekly
dedup, ambiguity, source independence, nested merge, cursors/checkpoints."""
import os
import tempfile
import unittest

from radar import timewindows
from radar.store import RadarStore


def evidence(url, group):
    return {"url": url, "retrieved_at": "2026-10-25T10:00:00+00:00",
            "claim": "funding announced", "status": "confirmed",
            "independence_group": group}


def obs(source, native_id, title, identifiers, source_updated, **kw):
    return {
        "source": source,
        "native_id": native_id,
        "url": kw.get("url", f"https://{source}.example/{native_id}"),
        "title": title,
        "entity_type": kw.get("entity_type", "company"),
        "source_updated": source_updated,
        "source_published": kw.get("source_published"),
        "observed_at": "2026-10-25T12:00:00+00:00",
        "identifiers": identifiers,
        "payload": kw.get("payload", {}),
        "evidence": kw.get("evidence", [evidence(f"https://{source}.example/e", source)]),
        "tags": kw.get("tags", []),
        "primary_industry": kw.get("primary_industry"),
    }


class StoreTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "deep", "radar.sqlite3")
        self.store = RadarStore(self.path)
        self.window = timewindows.make_window("daily", "2026-10-26")  # [10-25, 10-26)+08
        self.week = timewindows.make_window("weekly", "2026-10-26")

    def tearDown(self):
        self.store.close()


class TestBaselineAndIdempotence(StoreTestBase):
    def test_first_run_baseline_then_idempotent(self):
        o1 = obs("ph", "100", "Acme Robotics", {"domain": "acme.example"},
                 "2026-10-25T02:00:00+00:00")
        r1 = self.store.process([o1], self.window)
        self.assertTrue(r1["baseline"])
        self.assertEqual(len(r1["new_discoveries"]), 1)

        r2 = self.store.process([o1], self.window)
        self.assertFalse(r2["baseline"])
        self.assertEqual(r2["new_discoveries"], [])
        self.assertEqual(r2["major_updates"], [])
        self.assertEqual(self.store.conn.execute("SELECT COUNT(*) c FROM observations").fetchone()["c"], 1)

    def test_source_advanced_major_update(self):
        o1 = obs("ph", "100", "Acme Robotics", {"domain": "acme.example"},
                 "2026-10-25T02:00:00+00:00")
        self.store.process([o1], self.window)
        # same source, newer source_updated and a new event
        o2 = obs("ph", "101", "Acme Robotics", {"domain": "acme.example"},
                 "2026-10-25T08:00:00+00:00",
                 payload={"events": [{"event_type": "funding", "occurred_at": "2026-10-25",
                                       "amount": 3_000_000, "currency": "USD"}]})
        r = self.store.process([o2], self.window)
        self.assertEqual(len(r["major_updates"]), 1)
        self.assertEqual(r["new_discoveries"], [])
        # the event was stored exactly once
        self.assertEqual(self.store.conn.execute("SELECT COUNT(*) c FROM events").fetchone()["c"], 1)


class TestWindowFiltering(StoreTestBase):
    def test_future_data_excluded(self):
        o_future = obs("ph", "200", "Future Co", {"domain": "future.example"},
                       "2026-10-27T00:00:00+00:00")  # after window end
        r = self.store.process([o_future], self.window)
        self.assertEqual(r["new_discoveries"], [])
        self.assertEqual(self.store.conn.execute("SELECT COUNT(*) c FROM entities").fetchone()["c"], 0)


class TestBackfill(StoreTestBase):
    def test_old_event_lands_in_backfill_bucket(self):
        o = obs("yc", "w25", "Acme Robotics", {"domain": "acme.example"},
                "2026-10-25T02:00:00+00:00",
                payload={"events": [{"event_type": "funding", "occurred_at": "2026-07-01",
                                     "occurred_precision": "day", "amount": 1_000_000}]})
        r = self.store.process([o], self.window)
        # event dated before window start -> historical backfill bucket
        kinds = [b["kind"] for b in r["historical_backfills"]]
        self.assertIn("event", kinds)
        # entity still discovered on first run
        self.assertEqual(len(r["new_discoveries"]), 1)


class TestWeeklyDedupAndEvents(StoreTestBase):
    def test_event_idempotent_across_daily_runs(self):
        ev = {"event_type": "funding", "occurred_at": "2026-10-24",
              "amount": 3_000_000, "currency": "USD"}
        o1 = obs("ph", "100", "Acme Robotics", {"domain": "acme.example"},
                 "2026-10-25T02:00:00+00:00", payload={"events": [ev]})
        o2 = obs("yc", "w25", "Acme Robotics", {"domain": "acme.example"},
                 "2026-10-25T03:00:00+00:00", payload={"events": [ev]})
        self.store.process([o1], self.window)
        # weekly window delivery must NOT concatenate daily duplicates
        r = self.store.process([o2], self.week)
        self.assertEqual(self.store.conn.execute("SELECT COUNT(*) c FROM events").fetchone()["c"], 1)
        # second source merged into the same entity
        ents = self.store.entities()
        self.assertEqual(len(ents), 1)
        self.assertEqual(len(ents[0]["evidence"]), 2)
        # both independence groups preserved as evidence
        groups = {e["independence_group"] for e in ents[0]["evidence"]}
        self.assertEqual(groups, {"ph", "yc"})
        # no new entity, but the second observation is a source_advanced update
        self.assertEqual(r["new_discoveries"], [])


class TestAmbiguity(StoreTestBase):
    def test_no_anchor_goes_pending(self):
        weak = obs("blog", "1", "Some Startup", {}, "2026-10-25T02:00:00+00:00")
        r = self.store.process([weak], self.window)
        self.assertEqual(r["new_discoveries"], [])
        self.assertEqual(len(r["pending"]), 1)
        self.assertEqual(r["pending"][0]["reason"], "ambiguous_identity")


class TestNestedMerge(StoreTestBase):
    def test_identifiers_fill_missing_scalars_kept(self):
        o1 = obs("ph", "100", "Acme Robotics", {"github": "acme/robot", "domain": "acme.example"},
                 "2026-10-25T02:00:00+00:00", tags=["ai"])
        self.store.process([o1], self.window)
        # second source shares github/domain anchors, adds DOI -> must resolve
        # existing entity via shared strong anchor (not priority-only splitting)
        o2 = obs("arxiv", "2409.12345", "Acme Robotics",
                 {"doi": "10.1234/new", "github": "acme/robot", "domain": "acme.example"},
                 "2026-10-25T04:00:00+00:00", tags=["agent"])
        self.store.process([o2], self.week)
        ents = self.store.entities()
        self.assertEqual(len(ents), 1, "shared anchor must merge into one entity")
        ent = ents[0]
        ids = self.store.conn.execute(
            "SELECT identifiers FROM entities WHERE entity_id=?",
            ("company:github:acme/robot",)).fetchone()
        import json
        ids = json.loads(ids["identifiers"])
        self.assertEqual(ids["github"], "acme/robot")
        self.assertEqual(ids["domain"], "acme.example")
        self.assertEqual(ids["doi"], "10.1234/new")
        self.assertEqual(sorted(ent["tags"]), ["agent", "ai"])


class TestCursorsCheckpointsCorrections(StoreTestBase):
    def test_cursor_roundtrip(self):
        self.store.set_cursor("arxiv", {"updated": "2026-10-25T00:00:00+00:00"})
        self.assertEqual(self.store.cursors(), {"arxiv": {"updated": "2026-10-25T00:00:00+00:00"}})

    def test_checkpoint_roundtrip(self):
        self.store.checkpoint("daily-2026-10-26", {"done": ["ph"], "failures": []})
        self.assertEqual(self.store.load_checkpoint("daily-2026-10-26")["done"], ["ph"])
        self.assertIsNone(self.store.load_checkpoint("missing"))

    def test_correct_whitelist(self):
        o1 = obs("ph", "100", "Acme Robotics", {"domain": "acme.example"},
                 "2026-10-25T02:00:00+00:00")
        self.store.process([o1], self.window)
        self.store.correct("company:domain:acme.example",
                            {"primary_industry": "fintech"}, "human review")
        ent = self.store.entities()[0]
        self.assertEqual(ent["primary_industry"], "fintech")
        with self.assertRaises(ValueError):
            self.store.correct("company:domain:acme.example", {"name": "evil"}, "x")


class TestNoAnchorHandling(StoreTestBase):
    def test_hn_observation_goes_pending_no_entity(self):
        # HN ID is source observation identity, not canonical project anchor
        hn = obs("hn", "12345", "New Project", {"hn": "12345"}, "2026-10-25T02:00:00+00:00")
        r = self.store.process([hn], self.window)
        self.assertEqual(r["new_discoveries"], [])
        self.assertEqual(len(r["pending"]), 1)
        self.assertEqual(r["pending"][0]["reason"], "ambiguous_identity")
        self.assertEqual(self.store.conn.execute("SELECT COUNT(*) c FROM entities").fetchone()["c"], 0)

    def test_arbitrary_no_id_record_pending(self):
        weak = obs("blog", "1", "Something", {}, "2026-10-25T02:00:00+00:00")
        r = self.store.process([weak], self.window)
        self.assertEqual(r["new_discoveries"], [])
        self.assertEqual(len(r["pending"]), 1)

    def test_partial_batch_rollback(self):
        # One good + one bad observation: good still lands, bad goes pending
        good = obs("ph", "100", "Acme Robotics", {"domain": "acme.example"},
                   "2026-10-25T02:00:00+00:00")
        weak = obs("blog", "1", "Something", {}, "2026-10-25T02:00:00+00:00")
        r = self.store.process([good, weak], self.window)
        self.assertEqual(len(r["new_discoveries"]), 1)
        self.assertEqual(len(r["pending"]), 1)
        self.assertEqual(self.store.conn.execute("SELECT COUNT(*) c FROM entities").fetchone()["c"], 1)


class TestDateComparisonsUTC(StoreTestBase):
    def test_offset_future_exclusion(self):
        # window end = 2026-10-26T00:00+08 = 2026-10-25T16:00Z
        # source_updated = 2026-10-25T17:00Z is AFTER end -> must be excluded
        future = obs("ph", "300", "Future Co", {"domain": "future.example"},
                     "2026-10-25T17:00:00+00:00")
        r = self.store.process([future], self.window)
        self.assertEqual(r["new_discoveries"], [])
        self.assertEqual(self.store.conn.execute("SELECT COUNT(*) c FROM entities").fetchone()["c"], 0)

    def test_offset_within_window_retained(self):
        # source_updated = 2026-10-25T10:00Z < end 16:00Z -> retained
        ok = obs("ph", "301", "Real Co", {"domain": "real.example"},
                 "2026-10-25T10:00:00+00:00")
        r = self.store.process([ok], self.window)
        self.assertEqual(len(r["new_discoveries"]), 1)


class TestPendingDurability(StoreTestBase):
    def test_pending_persists_across_runs(self):
        weak = obs("blog", "1", "Something", {}, "2026-10-25T02:00:00+00:00")
        r1 = self.store.process([weak], self.window)
        self.assertEqual(len(r1["pending"]), 1)
        # Second run: pending row still visible, not evaporated
        r2 = self.store.process([], self.window)
        self.assertEqual(len(r2["pending"]), 1)
        self.assertEqual(r2["pending"][0]["reason"], "ambiguous_identity")


if __name__ == "__main__":
    unittest.main()
