from datetime import datetime, timezone

from tools.heartbeat import due

NOW = datetime(2026, 12, 4, 14, 0, tzinfo=timezone.utc)


def test_a_scrape_is_due_once_the_last_one_is_five_hours_old():
    assert due("2026-12-04T09:00:00Z", NOW, busy=False)


def test_a_newer_scrape_is_not_due():
    assert not due("2026-12-04T09:01:00Z", NOW, busy=False)


def test_nothing_starts_while_a_scrape_is_running_or_queued():
    assert not due("2026-12-03T08:00:00Z", NOW, busy=True)


def test_no_published_scrape_means_one_is_due():
    assert due(None, NOW, busy=False)
    assert due("", NOW, busy=False)


def test_an_unreadable_time_means_one_is_due():
    assert due("not a time", NOW, busy=False)
