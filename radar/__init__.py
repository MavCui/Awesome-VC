"""vc-project-radar core module (owner A).

Deterministic building blocks: config, time windows, budget ledger,
security primitives and the durable SQLite store. Python stdlib only.
Public surface is the frozen integration contract; do not change signatures
without organizer coordination.
"""

from . import budget, config, models, security, store, timewindows  # noqa: F401

__version__ = "0.1.0"
__all__ = ["config", "models", "timewindows", "budget", "security", "store"]
