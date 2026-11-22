"""External signal layer.

An optional, attach-only evidence layer that sits between ``store.process``
and enrichment. It never creates entities and never participates in the three
buckets; it only adds cross-platform signals to entities that already exist.

Currently one provider is implemented: the ``last30days`` engine (MIT,
schema 1.4). It runs as a subprocess over a pinned JSON contract, with a
clean HOME, an environment allowlist, and a keyless lane whitelist.
"""

from . import last30days  # noqa: F401

select_candidates = last30days.select_candidates
collect = last30days.collect
status = last30days.status
build_plan = last30days.build_plan

__all__ = ["last30days", "select_candidates", "collect", "status", "build_plan"]
