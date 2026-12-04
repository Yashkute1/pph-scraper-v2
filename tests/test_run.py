import json
from datetime import datetime

import mongomock
import pytest

from pph import run as R
from pph.adapters.common import EmptyListingError
from pph.fetch import BlockedError

NOW = datetime(2026, 10, 4, 3, 0)
CFG = {"adapter": "fake", "mode": "http", "base": "https://s.test", "delay": (0, 0)}


def raw(n): return {"title": f"Corsair Vengeance {n * 8}GB DDR5 RAM Kit", "price": 4000 + n, "url": f"https://s.test/p/{n}", "image": "i"}


def adapter(items, error=None):
    class A:
        @staticmethod
        def iter_offers(cfg, fetcher):
            yield from items
            if error: raise error
    return A


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setitem(R.STORES, "s", dict(CFG))
    monkeypatch.setattr(R, "OUT", tmp_path)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    for k in ("AMAZON_CREATORS_CREDENTIAL_ID", "AMAZON_CREATORS_CREDENTIAL_SECRET", "AMAZON_CREATORS_CREDENTIAL_VERSION",
              "AMAZON_PARTNER_TAG"):
        monkeypatch.delenv(k, raising=False)      # tests never reach the real API
    return tmp_path


def go(items, db, error=None, monkeypatch=None, **kw):
    R.ADAPTERS["fake"] = adapter(items, error)
    try:
        return R.scrape("s", db=db, now=NOW, fetcher=object(), **kw)
    finally:
        R.ADAPTERS.pop("fake")


def test_ok_run_writes_and_exits_zero(env):
    db = mongomock.MongoClient().pph_site
    code, run = go([raw(1), raw(2), {"title": "Sponsored", "price": 1, "url": "u"}], db)
    assert (code, run["status"], run["fetched"], run["written"]) == (0, "ok", 2, 2)
    assert db.offers.count_documents({}) == 2
    assert json.loads((env / "s.json").read_text())["status"] == "ok"


def test_dry_run_needs_no_database(env):
    code, run = go([raw(1)], None, dry_run=True)
    assert (code, run["status"], run["fetched"], run["written"]) == (0, "dry-run", 1, 0)


def test_fatal_block_is_reported_and_saves_what_was_fetched(env):
    db = mongomock.MongoClient().pph_site
    code, run = go([raw(1), raw(2)], db, error=BlockedError("u", 403, fatal=True))
    assert (code, run["status"], run["written"]) == (3, "blocked", 2)     # 3 = refused, retried elsewhere, not a failure


def test_store_that_does_not_answer_is_retried_not_failed(env):
    db = mongomock.MongoClient().pph_site
    code, run = go([], db, error=TimeoutError("Timeout"))
    assert (code, run["status"], run["written"]) == (3, "blocked", 0)
    assert "did not answer" in run["note"]


def test_a_program_error_is_a_failure_not_a_store_that_did_not_answer(env):
    class Error(Exception):          # what the browser library raises when its browser is missing
        pass
    db = mongomock.MongoClient().pph_site
    code, run = go([], db, error=Error("Executable doesn't exist"))
    assert (code, run["status"]) == (1, "failed")


def test_empty_listing_is_failed(env):
    db = mongomock.MongoClient().pph_site
    code, run = go([], db, error=EmptyListingError("u"))
    assert (code, run["status"], run["note"]) == (1, "failed", "no products found")


def test_crash_mid_run_is_partial_and_never_leaks_details(env):
    db = mongomock.MongoClient().pph_site
    go([raw(n) for n in range(10)], db)
    code, run = go([raw(n) for n in range(9)], db, error=RuntimeError("mongodb+srv://u:pw@host/x boom"))
    assert (code, run["status"], run["note"]) == (1, "partial", "RuntimeError")
    assert db.offers.find_one({"url": "https://s.test/p/9"})["missed_runs"] == 0
    assert "pw@host" not in (env / "s.json").read_text()


def test_time_budget_stops_the_run_as_incomplete(env):
    db = mongomock.MongoClient().pph_site
    go([raw(n) for n in range(10)], db)
    ticks = iter(range(0, 10000, 100))
    code, run = go([raw(n) for n in range(10)], db, time_budget=250, clock=lambda: next(ticks))
    assert run["status"] == "partial" and run["note"] == "time budget reached" and 0 < run["fetched"] < 10


def test_unknown_store_exits_2(env, capsys):
    assert R.main(["scrape", "nope"]) == 2


def test_missing_mongo_uri_exits_2_without_traceback(env, monkeypatch, capsys):
    monkeypatch.delenv("MONGO_URI", raising=False)
    assert R.main(["rollup"]) == 2
    assert "MONGO_URI" in capsys.readouterr().err


def test_safe_error_hides_connection_string():
    assert R.safe_error(Exception("mongodb+srv://user:pw@cluster0.example.mongodb.net/x failed")) == "Exception"


def test_summary_row_written_when_env_set(env, monkeypatch):
    f = env / "summary.md"; monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(f))
    go([raw(1)], None, dry_run=True)
    assert "| s | dry-run | 1 |" in f.read_text()


def test_rollup_command(env):
    db = mongomock.MongoClient().pph_site
    go([raw(1), raw(2)], db)
    code, out = R.rollup_cmd(db=db, now=NOW)
    assert code == 0 and out["products"] == 2 and json.loads((env / "rollup.json").read_text())["products"] == 2


def test_budget_raised_inside_the_adapter_is_a_clean_partial(env):
    from pph.fetch import TimeBudgetExceeded
    db = mongomock.MongoClient().pph_site
    go([raw(n) for n in range(10)], db)
    code, run = go([raw(n) for n in range(9)], db, error=TimeBudgetExceeded())
    assert (code, run["status"], run["note"], run["written"]) == (1, "partial", "time budget reached", 9)


def test_scrape_sets_the_fetcher_deadline(env):
    class F: deadline = None
    f = F(); R.ADAPTERS["fake"] = adapter([raw(1)])
    try: R.scrape("s", dry_run=True, now=NOW, fetcher=f, time_budget=600, clock=lambda: 50.0)
    finally: R.ADAPTERS.pop("fake")
    assert f.deadline == 650.0


def test_incomplete_feed_is_partial_and_keeps_fetched(env):
    from pph.adapters.common import IncompleteError
    db = mongomock.MongoClient().pph_site
    go([raw(n) for n in range(10)], db)
    code, run = go([raw(n) for n in range(9)], db, error=IncompleteError("u"))
    assert (code, run["status"], run["note"], run["written"]) == (1, "partial", "store stopped responding part-way", 9)


def test_health_flags_only_stores_without_a_recent_good_run(env):
    from datetime import timedelta
    db = mongomock.MongoClient().pph_site
    db.scrape_runs.insert_many([
        {"store": "a", "status": "ok", "started": NOW - timedelta(hours=3)},
        {"store": "b", "status": "ok", "started": NOW - timedelta(hours=40)},
        {"store": "b", "status": "blocked", "started": NOW - timedelta(hours=1)},      # a refusal is not a good run
        {"store": "c", "status": "ok", "started": NOW - timedelta(hours=20)},
        {"store": "c", "status": "blocked", "started": NOW - timedelta(hours=2)},      # blocked once, still fresh enough
    ])
    code, out = R.health_cmd(26, db=db, now=NOW, stores=["a", "b", "c", "never"])
    assert (code, out["stale"]) == (1, ["b", "never"])
    assert R.health_cmd(26, db=db, now=NOW, stores=["a", "c"]) [0] == 0


class OperationalError(Exception):
    """Stands in for pymysql's: the scraper tells errors apart by name and number."""


def unreachable_then(db, failures):
    calls = {"n": 0}

    def connect():
        calls["n"] += 1
        if calls["n"] <= failures:
            raise OperationalError(2003, "Can't connect to MySQL server on 'host' (Network is unreachable)")
        return db
    return connect, calls


def test_an_unreachable_database_is_waited_out_not_a_lost_scrape(env, monkeypatch):
    db = mongomock.MongoClient().pph_site
    connect, calls = unreachable_then(db, 2)
    monkeypatch.setattr(R, "_connect", connect)
    waits = []
    R.ADAPTERS["fake"] = adapter([raw(1), raw(2)])
    try:
        code, run = R.scrape("s", now=NOW, fetcher=object(), sleep=waits.append)
    finally:
        R.ADAPTERS.pop("fake")
    assert (code, run["status"], run["written"], calls["n"]) == (0, "ok", 2, 3)
    assert waits == [20, 40]


def test_a_scrape_the_database_never_accepts_is_saved_and_replayed(env, monkeypatch):
    connect, _ = unreachable_then(None, 99)
    monkeypatch.setattr(R, "_connect", connect)
    waits = []
    R.ADAPTERS["fake"] = adapter([raw(1), raw(2)])
    try:
        code, run = R.scrape("s", now=NOW, fetcher=object(), sleep=waits.append)
    finally:
        R.ADAPTERS.pop("fake")
    assert (code, run["status"]) == (1, "failed")
    assert run["note"] == "database: OperationalError 2003; scrape saved for replay"
    assert waits == list(R.WAITS)
    saved = env / "s-offers.json"
    assert len(json.loads(saved.read_text())["offers"]) == 2

    db = mongomock.MongoClient().pph_site
    code, run = R.replay_cmd(saved, db=db, now=NOW)
    assert (code, run["status"], run["written"]) == (0, "ok", 2)
    assert db.offers.count_documents({}) == 2
    assert not saved.exists()


def test_save_mode_never_connects_and_the_server_writes_it(env, monkeypatch):
    def connect():
        raise AssertionError("a saving scrape must not connect to the database")
    monkeypatch.setattr(R, "_connect", connect)
    R.ADAPTERS["fake"] = adapter([raw(1), raw(2)])
    try:
        code, run = R.scrape("s", now=NOW, fetcher=object(), save=True)
    finally:
        R.ADAPTERS.pop("fake")
    assert (code, run["status"], run["fetched"]) == (0, "saved", 2)
    saved = env / "s-offers.json"
    db = mongomock.MongoClient().pph_site
    code, run = R.replay_cmd(saved, db=db, now=NOW)
    assert (code, run["status"], run["written"]) == (0, "ok", 2)


def test_save_mode_still_reports_a_refusing_store(env, monkeypatch):
    monkeypatch.setattr(R, "_connect", lambda: (_ for _ in ()).throw(AssertionError("no database")))
    R.ADAPTERS["fake"] = adapter([], error=R.BlockedError("https://s.test/", 403, True))
    try:
        code, run = R.scrape("s", now=NOW, fetcher=object(), save=True)
    finally:
        R.ADAPTERS.pop("fake")
    assert (code, run["status"]) == (R.BLOCKED_EXIT, "blocked")


def test_other_database_errors_are_not_retried(env, monkeypatch):
    def connect():
        raise OperationalError(1064, "syntax")
    monkeypatch.setattr(R, "_connect", connect)
    waits = []
    R.ADAPTERS["fake"] = adapter([raw(1)])
    try:
        code, run = R.scrape("s", now=NOW, fetcher=object(), sleep=waits.append)
    finally:
        R.ADAPTERS.pop("fake")
    assert (code, run["note"], waits) == (1, "database: OperationalError 1064", [])
    assert not (env / "s-offers.json").exists()


def amazon_offer(asin): return {"title": f"Corsair Vengeance {asin} 16GB DDR5 RAM Kit", "price": 4000, "url": f"https://amazon.in/dp/{asin}", "image": "i"}


def test_amazon_scrape_uses_the_api_and_still_works_without_it(env, monkeypatch):
    import pph.amazon_api as A
    monkeypatch.setitem(R.STORES, "amazon", dict(CFG))
    seen = []
    def fake(offers, deadline=None):
        seen.append((len(offers), deadline))
        return [dict(o, price=1234) for o in offers], "api: 2 of 2 checked"
    monkeypatch.setattr(A, "enrich_from_env", fake)
    items = [amazon_offer("B000000001"), amazon_offer("B000000002")]
    R.ADAPTERS["fake"] = adapter(items)
    try:
        db = mongomock.MongoClient().pph_site
        code, run = R.scrape("amazon", db=db, now=NOW, fetcher=object(), clock=lambda: 1000.0)
    finally:
        R.ADAPTERS.pop("fake")
    assert (code, run["status"], seen) == (0, "ok", [(2, 1000.0 + R.API_SECONDS)])
    assert {d["price"] for d in db.offers.find()} == {1234}
    assert "api: 2 of 2 checked" in run["note"]

    def boom(offers, deadline=None): raise RuntimeError("secret-text")
    monkeypatch.setattr(A, "enrich_from_env", boom)
    R.ADAPTERS["fake"] = adapter(items)
    try:
        db = mongomock.MongoClient().pph_site
        code, run = R.scrape("amazon", db=db, now=NOW, fetcher=object())
    finally:
        R.ADAPTERS.pop("fake")
    assert (code, run["status"]) == (0, "ok")
    assert {d["price"] for d in db.offers.find()} == {4000}
    assert "RuntimeError" in run["note"] and "secret-text" not in run["note"]


def test_other_stores_never_call_the_api(env, monkeypatch):
    import pph.amazon_api as A
    monkeypatch.setattr(A, "enrich_from_env", lambda offers: pytest.fail("called"))
    monkeypatch.setattr(A, "discover_from_env", lambda *a, **k: pytest.fail("called"))
    code, run = go([raw(1)], mongomock.MongoClient().pph_site)
    assert (code, run["status"]) == (0, "ok")


def found_offer(asin, price=2500):
    """What API search hands back: an offer already normalized and confirmed."""
    from pph.normalize import normalize
    o = normalize({"title": f"Kingston Fury Beast {asin} 16GB DDR5 RAM", "price": price,
                   "url": f"https://www.amazon.in/dp/{asin}"}, "amazon")
    return dict(o, api=True, price_at="2026-10-04T03:00:00Z")


def amazon_run(monkeypatch, items, error=None, found=(), search_note="search: 2 found, 31 search calls", enriched=None):
    import pph.amazon_api as A
    monkeypatch.setitem(R.STORES, "amazon", dict(CFG, max_pages=12))
    asked = {}
    def discover(terms, skip=(), deadline=None, max_pages=None):
        asked.update(terms=list(terms), skip=set(skip), deadline=deadline, max_pages=max_pages)
        return list(found), search_note
    monkeypatch.setattr(A, "discover_from_env", discover)
    monkeypatch.setattr(A, "enrich_from_env", enriched or (lambda offers, deadline=None: (offers, "")))
    R.ADAPTERS["fake"] = adapter(items, error)
    try:
        db = mongomock.MongoClient().pph_site
        code, run = R.scrape("amazon", db=db, now=NOW, fetcher=object(), clock=lambda: 1000.0)
    finally:
        R.ADAPTERS.pop("fake")
    return code, run, db, asked


def test_api_search_keeps_amazon_going_when_its_pages_are_blocked(env, monkeypatch):
    from pph.stores import SEARCH_TERMS
    code, run, db, asked = amazon_run(monkeypatch, [], error=BlockedError("https://www.amazon.in/s", 503, True),
                                      found=[found_offer("B0FOUND001"), found_offer("B0FOUND002")])
    assert (code, run["status"]) == (0, "ok")
    assert sorted(d["url"] for d in db.offers.find()) == ["https://www.amazon.in/dp/B0FOUND001", "https://www.amazon.in/dp/B0FOUND002"]
    assert run["note"] == "pages blocked by store; search: 2 found, 31 search calls"
    assert asked == {"terms": SEARCH_TERMS, "skip": set(), "deadline": 1000.0 + R.DISCOVER_SECONDS, "max_pages": 10}


def test_amazon_still_counts_as_blocked_when_search_finds_nothing(env, monkeypatch):
    code, run, db, _ = amazon_run(monkeypatch, [], error=BlockedError("https://www.amazon.in/s", 503, True), search_note="")
    assert (code, run["status"]) == (R.BLOCKED_EXIT, "blocked")
    assert run["note"] == "blocked by store"


def test_scraped_and_searched_amazon_products_are_both_kept_and_never_asked_twice(env, monkeypatch):
    enriched = []
    def enrich(offers, deadline=None):
        enriched.extend(o["url"] for o in offers)
        return offers, "api: 1 of 1 checked"
    code, run, db, asked = amazon_run(monkeypatch, [amazon_offer("B000000001")], found=[found_offer("B0FOUND001")],
                                      search_note="search: 1 found, 31 search calls", enriched=enrich)
    assert (code, run["status"]) == (0, "ok")
    assert asked["skip"] == {"B000000001"}
    assert enriched == ["https://amazon.in/dp/B000000001"]          # search results are already confirmed
    assert db.offers.count_documents({}) == 2
    assert run["note"] == "api: 1 of 1 checked; search: 1 found, 31 search calls"


def test_a_quick_amazon_run_searches_only_as_many_pages_as_it_scrapes(env, monkeypatch):
    import pph.amazon_api as A
    monkeypatch.setitem(R.STORES, "amazon", dict(CFG, max_pages=12))
    asked = {}
    monkeypatch.setattr(A, "discover_from_env", lambda terms, skip=(), deadline=None, max_pages=None: (asked.update(max_pages=max_pages), ([], ""))[1])
    R.ADAPTERS["fake"] = adapter([], BlockedError("https://www.amazon.in/s", 503, True))
    try:
        R.scrape("amazon", dry_run=True, max_pages=2, fetcher=object())
    finally:
        R.ADAPTERS.pop("fake")
    assert asked == {"max_pages": 2}


def test_a_broken_search_never_fails_the_amazon_run(env, monkeypatch):
    import pph.amazon_api as A
    def boom(*a, **k): raise RuntimeError("secret-text")
    code, run, db, _ = amazon_run(monkeypatch, [amazon_offer("B000000001")])
    monkeypatch.setattr(A, "discover_from_env", boom)
    R.ADAPTERS["fake"] = adapter([amazon_offer("B000000001")])
    try:
        code, run = R.scrape("amazon", db=mongomock.MongoClient().pph_site, now=NOW, fetcher=object())
    finally:
        R.ADAPTERS.pop("fake")
    assert (code, run["status"]) == (0, "ok")
    assert "RuntimeError" in run["note"] and "secret-text" not in run["note"]
