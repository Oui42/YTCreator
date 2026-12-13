"""TrendAnalyst pieces that need no database: clustering, dynamics, direction."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np

from app.agents import trends


def unit(*vals: float) -> np.ndarray:
    v = np.array(vals, dtype=np.float32)
    return v / np.linalg.norm(v)


def test_cluster_groups_similar_vectors() -> None:
    vecs = np.stack(
        [unit(1, 0.05, 0), unit(1, 0, 0.05), unit(0, 1, 0), unit(0.98, 0.1, 0), unit(0, 0.97, 0.1)]
    )
    groups = trends.cluster(vecs, threshold=0.9)
    assert sorted(sorted(g) for g in groups) == [[0, 1, 3], [2, 4]]
    assert trends.cluster(np.zeros((0, 3), dtype=np.float32)) == []


def test_dynamics_and_direction() -> None:
    now = datetime(2026, 12, 13, 12, tzinfo=UTC)
    dates = [now - timedelta(days=d) for d in (0, 1, 2, 3, 4, 20)]
    recent, previous_avg, series = trends.dynamics(dates, now)
    assert recent == 5 and round(previous_avg, 2) == round(1 / 3, 2)
    assert len(series) == trends.TREND_DAYS and sum(series) == 6 and series[-1] == 1
    assert trends.direction(5, 1 / 3) == "up"
    assert trends.direction(4, 0) == "new"
    assert trends.direction(1, 3) == "down"
    assert trends.direction(3, 3) == "flat"


def test_overlap() -> None:
    assert trends.overlap({1, 2, 3}, {2, 3, 4, 5}) == 2 / 3
    assert trends.overlap(set(), {1}) == 0.0
