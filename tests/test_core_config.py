"""Core tests: safe offline defaults, deep merge, mode validation."""
import json
import os
import tempfile
import unittest

from radar import config


class TestConfig(unittest.TestCase):
    def test_defaults_offline_safe(self):
        cfg = config.default_config()
        self.assertEqual(cfg["mode"], "offline")
        self.assertEqual(cfg["timezone"], "Asia/Shanghai")
        # fixture source default-enabled, live sources default-disabled
        self.assertTrue(cfg["sources"]["per_source"]["fixture"]["enabled"])
        self.assertFalse(cfg["sources"]["default_enabled"])
        # paid pricing unknown -> must be null (blocked), not zero
        prices = cfg["budget"]["prices"]["model"]
        for key in ("input_per_1m_tokens", "output_per_1m_tokens"):
            self.assertIsNone(prices[key])
        self.assertEqual(cfg["research"]["llm_provider"], "none")

    def test_load_none_returns_defaults(self):
        self.assertEqual(config.load_config(), config.default_config())

    def test_user_config_deep_merge(self):
        fd, path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        try:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"mode": "offline", "budget": {"soft_pct": 90}}, fh)
            cfg = config.load_config(path)
            self.assertEqual(cfg["budget"]["soft_pct"], 90)
            # unspecified values retained from defaults
            self.assertEqual(cfg["budget"]["daily"]["requests"], 500)
            self.assertEqual(cfg["timezone"], "Asia/Shanghai")
        finally:
            os.unlink(path)

    def test_bad_mode_rejected(self):
        fd, path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        try:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"mode": "prod"}, fh)
            with self.assertRaises(ValueError):
                config.load_config(path)
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
