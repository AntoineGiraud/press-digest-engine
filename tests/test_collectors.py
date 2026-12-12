from datetime import UTC, datetime

from press_digest.collectors.rss import compute_window_hours


def test_compute_window_hours() -> None:
    lundi = datetime(2026, 12, 14, 7, 0, tzinfo=UTC)
    mardi = datetime(2026, 12, 15, 7, 0, tzinfo=UTC)
    assert compute_window_hours(lundi) == 72
    assert compute_window_hours(mardi) == 24
