"""All MySQL / MariaDB access (Hostinger). Same behaviour as store_db.py, which does the same for MongoDB.

Tables: offers (one row per store listing), products (the site's one row per part, rebuilt by the roll-up),
product_facets and product_stores (the part's filter values and stores, so the site can filter and count without
reading JSON), scrape_runs, benchmarks and legacy_redirects. Lists and objects are stored as JSON text.

The roll-up builds fresh copies of the three product tables and swaps them in with one RENAME, so the site never
reads a half-written catalogue."""
import json
from collections import defaultdict
import re
from datetime import datetime, timedelta
from urllib.parse import unquote, urlsplit

from .benchmarks import build_lookup
from .group import AMAZON, AMAZON_MAX_AGE, rollup
from .merge import better_redirects, merge_map, split_map
from .normalize import fake_capacity, recategorize
from .store_db import BATCH, DELETE_AFTER, MISSED_LIMIT, _history, gate, offer_id  # noqa: F401  (shared rules)

SIZE_BUDGET = int(2.5 * 1024 ** 3)       # Hostinger gives each database 3 GB

OFFER_COLS = ["id", "store", "url", "title", "price", "mrp", "in_stock", "image", "brand", "category", "model_key",
              "group_id", "specs", "history", "last_seen", "first_seen", "missed_runs", "price_at", "image_at"]
PRODUCT_COLS = ["group_id", "title", "brand", "category", "category_slug", "brand_slug", "image", "best_price",
                "best_store", "best_url", "mrp", "any_stock", "store_count", "stores", "offers", "low_90d", "updated_at",
                "specs", "facets", "drop_pct", "spread_pct", "benchmark"]
JSON_PRODUCT = {"stores", "offers", "specs", "facets", "benchmark"}

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS offers (
      id CHAR(24) NOT NULL PRIMARY KEY, store VARCHAR(32) NOT NULL, url VARCHAR(2048) NOT NULL, title VARCHAR(1000) NOT NULL,
      price INT NOT NULL, mrp INT NULL, in_stock TINYINT(1) NOT NULL DEFAULT 1, image VARCHAR(2048) NOT NULL DEFAULT '',
      brand VARCHAR(120) NULL, category VARCHAR(64) NULL, model_key VARCHAR(191) NULL, group_id VARCHAR(191) NULL,
      specs TEXT NULL, history MEDIUMTEXT NULL, last_seen DATETIME NULL, first_seen DATETIME NULL, missed_runs INT NOT NULL DEFAULT 0,
      KEY store_missed (store, missed_runs), KEY store_seen (store, last_seen), KEY group_id (group_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
    """CREATE TABLE IF NOT EXISTS products (
      group_id VARCHAR(191) NOT NULL PRIMARY KEY, title VARCHAR(1000) NOT NULL, brand VARCHAR(120) NULL, category VARCHAR(64) NULL,
      category_slug VARCHAR(64) NOT NULL DEFAULT '', brand_slug VARCHAR(120) NOT NULL DEFAULT '', image VARCHAR(2048) NOT NULL DEFAULT '',
      best_price INT NOT NULL, best_store VARCHAR(32) NOT NULL, best_url VARCHAR(2048) NOT NULL DEFAULT '', mrp INT NULL,
      any_stock TINYINT(1) NOT NULL, store_count INT NOT NULL, stores TEXT NOT NULL, offers MEDIUMTEXT NOT NULL, low_90d INT NULL,
      updated_at DATETIME NOT NULL, specs TEXT NULL, facets TEXT NULL, drop_pct DOUBLE NOT NULL DEFAULT 0, spread_pct DOUBLE NOT NULL DEFAULT 0,
      benchmark TEXT NULL,
      KEY cat_popular (category_slug, any_stock, store_count, best_price), KEY cat_price (category_slug, any_stock, best_price),
      KEY cat_brand (category_slug, brand_slug, any_stock, store_count), KEY popular (any_stock, store_count, best_price),
      KEY deals_drop (any_stock, drop_pct), KEY deals_spread (any_stock, spread_pct)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
    """CREATE TABLE IF NOT EXISTS product_facets (
      group_id VARCHAR(191) NOT NULL, k VARCHAR(32) NOT NULL, v VARCHAR(120) NOT NULL,
      PRIMARY KEY (group_id, k), KEY kv (k, v)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
    """CREATE TABLE IF NOT EXISTS product_stores (
      group_id VARCHAR(191) NOT NULL, store VARCHAR(32) NOT NULL, PRIMARY KEY (group_id, store), KEY store (store)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
    """CREATE TABLE IF NOT EXISTS scrape_runs (
      id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY, store VARCHAR(32) NOT NULL, started DATETIME NOT NULL, finished DATETIME NULL,
      status VARCHAR(16) NOT NULL, fetched INT NOT NULL DEFAULT 0, written INT NOT NULL DEFAULT 0, previous_count INT NOT NULL DEFAULT 0,
      note VARCHAR(255) NOT NULL DEFAULT '', KEY store_started (store, started)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
    """CREATE TABLE IF NOT EXISTS benchmarks (
      id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY, bucket VARCHAR(16) NULL, `rank` INT NULL, doc TEXT NOT NULL, KEY bucket_rank (bucket, `rank`)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
    """CREATE TABLE IF NOT EXISTS group_redirects (
      old_id VARCHAR(191) NOT NULL PRIMARY KEY, group_id VARCHAR(191) NOT NULL, created DATETIME NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
    """CREATE TABLE IF NOT EXISTS legacy_redirects (
      old_id VARCHAR(64) NOT NULL PRIMARY KEY, group_id VARCHAR(191) NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci""",
    # added October 2026: marks the run that last counted an offer as missed, so a resent statement cannot count it twice
    "ALTER TABLE offers ADD COLUMN IF NOT EXISTS aged_at DATETIME NULL",
]


def _ipv4(host, port):
    """The host's IPv4 address. GitHub's runners have no IPv6 route, and connecting to the host's IPv6 address fails
    with "Network is unreachable" (errno 101, MySQL error 2003); the name is kept when it has no IPv4 address."""
    import socket
    try:
        return socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)[0][4][0]
    except (OSError, IndexError):
        return host


def connect(url, waits=(5, 15, 30), sleep=None):
    """mysql://user:password@host:3306/database -> a pymysql connection that commits each statement. A refused or
    unreachable server (2003) is tried again after each of `waits` seconds."""
    import time
    import pymysql
    u = urlsplit(url)
    port = u.port or 3306
    for attempt in range(len(waits) + 1):
        try:
            return pymysql.connect(host=_ipv4(u.hostname, port), port=port, user=unquote(u.username or ""),
                                   password=unquote(u.password or ""), database=u.path.lstrip("/"), charset="utf8mb4",
                                   autocommit=True, connect_timeout=20, cursorclass=_retry_cursor(), read_timeout=600,
                                   write_timeout=600)
        except pymysql.err.OperationalError as e:
            if (e.args[0] if e.args else None) != 2003 or attempt == len(waits):
                raise
            (sleep or time.sleep)(waits[attempt])


def _iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ") if isinstance(d, datetime) else d


def _json(v):
    return json.dumps(v, default=_iso, ensure_ascii=False, separators=(",", ":"))


def _rows(cur, sql, args=None):
    cur.execute(sql, args)
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


MAX_STMT = 512 * 1024        # bytes per statement; shared hosts often reset connections that send very large packets
GONE = 2006                  # "server has gone away": the statement could not be sent, so it never ran
LOST = (2013, 2055)          # connection lost during a statement: it may have run, so only statements safe to repeat are resent
_REPEATABLE = re.compile(r"^\s*(SELECT|REPLACE|DELETE|CREATE|ALTER|DROP|SHOW|INSERT IGNORE)\b|ON DUPLICATE KEY UPDATE|"
                         r"^\s*UPDATE offers SET in_stock=0|aged_at<|^\s*UPDATE offers o JOIN recat_work", re.I)


def _reopen(conn):
    """Make sure the connection is open, opening it again if the server dropped it. Does what ping(reconnect=True)
    did before PyMySQL 1.2 deprecated it: a refused new connection raises OperationalError for the caller to wait out."""
    import pymysql
    try:
        conn.ping(False)
    except pymysql.err.Error:
        conn.connect()


def _retry_cursor():
    """A cursor that reopens a connection the host has dropped and sends the statement again. Error 2006 is always
    retried: the statement was never delivered. A connection lost during a statement (2013, 2055) is retried only for
    statements that give the same result when run twice (reads, upserts, deletes, the guarded aging update); a plain
    INSERT such as the run record is never resent."""
    import pymysql

    class RetryCursor(pymysql.cursors.Cursor):
        max_stmt_length = MAX_STMT

        def execute(self, query, args=None, _tries=4):
            for attempt in range(_tries):
                try:
                    return super().execute(query, args)
                except pymysql.err.OperationalError as e:
                    code = e.args[0] if e.args else None
                    again = code == GONE or (code in LOST and _REPEATABLE.search(query or ""))
                    if not again or attempt == _tries - 1:
                        raise
                    import time
                    time.sleep(2 * (attempt + 1))
                    try:
                        _reopen(self.connection)
                    except pymysql.err.OperationalError:
                        if attempt == _tries - 2:
                            raise                # the host is still refusing: let the caller wait longer
                        time.sleep(10)
    return RetryCursor


def _many(cur, sql, rows):
    for i in range(0, len(rows), BATCH):
        cur.executemany(sql, rows[i:i + BATCH])


def ensure_indexes(db):
    with db.cursor() as cur:
        for s in SCHEMA:
            cur.execute(s)
        _add_amazon_times(cur)


def _add_amazon_times(cur):
    """Add the columns for when the Amazon API confirmed a price and when it was last asked. The first time only, an
    Amazon price seen in the last day counts as confirmed then, so the site does not go blank before the first refresh."""
    cur.execute("SELECT COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'offers'")
    have = {r[0] for r in cur.fetchall()}
    if "api_tried" not in have:
        cur.execute("ALTER TABLE offers ADD COLUMN IF NOT EXISTS api_tried DATETIME NULL")
    if "image_at" not in have:
        cur.execute("ALTER TABLE offers ADD COLUMN IF NOT EXISTS image_at DATETIME NULL")
    if "price_at" not in have:
        cur.execute("ALTER TABLE offers ADD COLUMN IF NOT EXISTS price_at DATETIME NULL")
        cur.execute("UPDATE offers SET price_at=last_seen WHERE store=%s AND price_at IS NULL AND last_seen >= UTC_TIMESTAMP() - INTERVAL 24 HOUR", (AMAZON,))


def _time(s):
    """A "YYYY-MM-DDTHH:MM:SSZ" text (as the scrape file carries it) as a naive UTC datetime."""
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ") if isinstance(s, str) else s


def _confirmed(o, old, started):
    """An Amazon offer as it is stored. A price the API did not answer for never replaces what it did confirm; one it
    answered for without a price loses the confirmation. An answer older than what the server has since heard is
    ignored. Photos are kept only when the API gave them."""
    if o.get("api"):
        at = _time(o.get("price_at"))
        heard = [t for t in ((old or {}).get("price_at"), (old or {}).get("api_tried")) if t]
        if not heard or max(heard) <= (at or started):
            return dict(o, price_at=at, image=o.get("image") or "", image_at=_time(o.get("image_at")) if o.get("image") else None)
    if old is None:
        return dict(o, price_at=None, image="", image_at=None)
    return dict(o, price=old["price"], mrp=old["mrp"], in_stock=bool(old["in_stock"]), price_at=old["price_at"], image=old["image"],
                image_at=old.get("image_at"))


def _upsert_offers(cur, rows):
    cols = ", ".join(OFFER_COLS)
    marks = ", ".join(["%s"] * len(OFFER_COLS))
    update = ", ".join(f"{c}=VALUES({c})" for c in OFFER_COLS if c not in ("id", "first_seen"))
    _many(cur, f"INSERT INTO offers ({cols}) VALUES ({marks}) ON DUPLICATE KEY UPDATE {update}", rows)


def offer_row(oid, o):
    return [oid, o["store"], o["url"], o["title"], o["price"], o.get("mrp"), 1 if o.get("in_stock", True) else 0, o.get("image") or "",
            o.get("brand"), o.get("category"), o.get("model_key"), o.get("group_id"), _json(o.get("specs") or {}),
            _json(o.get("history") or []), o.get("last_seen"), o.get("first_seen") or o.get("last_seen"), int(o.get("missed_runs") or 0),
            _time(o.get("price_at")), _time(o.get("image_at"))]


def write_store(db, store, offers, now, blocked, started=None, note="", complete=True):
    """See store_db.write_store: the same gate, the same aging, the same run record."""
    ensure_indexes(db)
    unique = {}
    for o in offers:
        oid = offer_id(store, o["url"])
        if oid not in unique or o["price"] < unique[oid]["price"]:
            unique[oid] = o
    with db.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM offers WHERE store=%s AND missed_runs<%s", (store, MISSED_LIMIT))
        previous = cur.fetchone()[0]
        ok, status = gate(len(unique), previous, blocked)
        if ok and not complete:
            ok, status = False, "partial"
        run = {"store": store, "started": started or now, "finished": now, "status": status, "fetched": len(unique),
               "written": 0, "previous_count": previous, "note": note}
        if unique and status != "failed":
            kept = {r["id"]: r for r in _rows(cur, "SELECT id, history, price, mrp, in_stock, image, price_at, image_at, api_tried, group_id FROM offers WHERE store=%s", (store,))}
            existing = {i: r["history"] for i, r in kept.items()}
            day = now.strftime("%Y-%m-%d")
            rows = []
            for oid, o in unique.items():
                if store == AMAZON:
                    o = _confirmed(o, kept.get(oid), started or now)
                old = json.loads(existing[oid]) if existing.get(oid) else []
                doc = dict(o, last_seen=now, first_seen=now, missed_runs=0,
                           history=_history(old, day, o["price"], o.get("in_stock", True), store))
                rows.append(offer_row(oid, doc))
            _upsert_offers(cur, rows)
            run["written"] = len(rows)
            # a rule change gave a part a new id: its old page address sends shoppers on (the roll-up drops the
            # redirect again if another store still lists the part under the old id)
            _many(cur, "REPLACE INTO group_redirects (old_id, group_id, created) VALUES (%s,%s,%s)",
                  sorted({(kept[oid]["group_id"], o["group_id"], now) for oid, o in unique.items()
                          if oid in kept and kept[oid].get("group_id") and o.get("group_id") and kept[oid]["group_id"] != o["group_id"]}))
        if ok:
            # Every offer this run saw now has last_seen = now, so "unseen" is everything older for this store.
            unseen = "store=%s AND (last_seen IS NULL OR last_seen<%s)"
            # The server keeps confirming Amazon offers the scrape no longer meets: those are neither marked out of
            # stock nor deleted while their price is confirmed.
            stale = lambda age: (" AND (price_at IS NULL OR price_at<%s)", (now - age,)) if store == AMAZON else ("", ())
            day_old, day_args = stale(AMAZON_MAX_AGE)
            gone_old, gone_args = stale(DELETE_AFTER)
            # A part this run saw at a new address: the store moved it, and the old address now answers 404. It goes now
            # instead of lingering as a dead "Check store" link for the 14 days an unseen offer is kept.
            seen = sorted({o["group_id"] for o in unique.values() if o.get("group_id")})
            for i in range(0, len(seen), BATCH):
                part = seen[i:i + BATCH]
                cur.execute(f"DELETE FROM offers WHERE {unseen}{day_old} AND group_id IN ({', '.join(['%s'] * len(part))})", (store, now, *day_args, *part))
            cur.execute(f"UPDATE offers SET missed_runs=missed_runs+1, aged_at=%s WHERE {unseen} AND (aged_at IS NULL OR aged_at<%s)", (now, store, now, now))
            cur.execute(f"UPDATE offers SET in_stock=0 WHERE {unseen} AND missed_runs>=%s{day_old}", (store, now, MISSED_LIMIT, *day_args))
            cur.execute(f"DELETE FROM offers WHERE {unseen} AND last_seen<%s{gone_old}", (store, now, now - DELETE_AFTER, *gone_args))
        cur.execute("INSERT INTO scrape_runs (store, started, finished, status, fetched, written, previous_count, note) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                    (store, run["started"], now, status, run["fetched"], run["written"], previous, (note or "")[:255]))
    return run


def stale_stores(db, stores, now, hours):
    cutoff = now - timedelta(hours=hours)
    with db.cursor() as cur:
        out = []
        for s in stores:
            cur.execute("SELECT MAX(started) FROM scrape_runs WHERE store=%s AND status='ok'", (s,))
            last = cur.fetchone()[0]
            if not last or last < cutoff:
                out.append(s)
        return out


def read_offers(db):
    """Offers in the shape group.rollup expects (the same as a MongoDB document)."""
    with db.cursor() as cur:
        rows = _rows(cur, "SELECT id, store, url, title, price, mrp, in_stock, image, brand, category, group_id, specs, history, last_seen, price_at, image_at FROM offers")
    for r in rows:
        r["_id"] = r.pop("id")
        r["in_stock"] = bool(r["in_stock"])
        r["specs"] = json.loads(r["specs"]) if r["specs"] else {}
        r["history"] = json.loads(r["history"]) if r["history"] else []
    return rows


def read_benchmarks(db):
    with db.cursor() as cur:
        cur.execute("SELECT doc FROM benchmarks")
        return [json.loads(r[0]) for r in cur.fetchall()]


def product_row(r):
    return [_json(r.get(c)) if c in JSON_PRODUCT else (1 if r.get(c) else 0) if c == "any_stock" else r.get(c) for c in PRODUCT_COLS]


def write_products(db, rows):
    """Build the three product tables beside the live ones, then swap them in with one atomic RENAME."""
    ensure_indexes(db)
    with db.cursor() as cur:
        for t in ("products", "product_facets", "product_stores"):
            cur.execute(f"DROP TABLE IF EXISTS {t}_new")
            cur.execute(f"DROP TABLE IF EXISTS {t}_old")
            cur.execute(f"CREATE TABLE {t}_new LIKE {t}")
        _many(cur, f"INSERT INTO products_new ({', '.join(PRODUCT_COLS)}) VALUES ({', '.join(['%s'] * len(PRODUCT_COLS))})",
              [product_row(r) for r in rows])
        _many(cur, "INSERT INTO product_facets_new (group_id, k, v) VALUES (%s,%s,%s)",
              [[r["group_id"], str(k)[:32], str(v)[:120]] for r in rows for k, v in (r.get("facets") or {}).items() if v not in (None, "")])
        _many(cur, "INSERT IGNORE INTO product_stores_new (group_id, store) VALUES (%s,%s)",
              [[r["group_id"], s] for r in rows for s in r.get("stores") or []])
        cur.execute("RENAME TABLE products TO products_old, products_new TO products, product_facets TO product_facets_old, "
                    "product_facets_new TO product_facets, product_stores TO product_stores_old, product_stores_new TO product_stores")
        for t in ("products", "product_facets", "product_stores"):
            cur.execute(f"DROP TABLE IF EXISTS {t}_old")


def size_bytes(db):
    with db.cursor() as cur:
        cur.execute("SELECT COALESCE(SUM(data_length + index_length), 0) FROM information_schema.TABLES WHERE table_schema = DATABASE()")
        return int(cur.fetchone()[0])


def trim_history(db, keep=30):
    with db.cursor() as cur:
        cur.execute("SELECT id, history FROM offers")
        rows = [(json.dumps(json.loads(h)[-keep:], separators=(",", ":")), i) for i, h in cur.fetchall() if h and len(json.loads(h)) > keep]
        _many(cur, "UPDATE offers SET history=%s WHERE id=%s", rows)


def clear_amazon_history(db):
    """Empty every stored Amazon price history. Irreversible, so it runs only when asked for by name."""
    with db.cursor() as cur:
        cur.execute("UPDATE offers SET history=NULL WHERE store=%s AND history IS NOT NULL AND history<>'[]'", (AMAZON,))
        return {"cleared": cur.rowcount}


def recategorize_offers(db, now):
    """Apply the current category rules to every stored offer, so a rule fix reaches the site at the next roll-up
    instead of store by store. Offers that are no longer PC products are removed. A part whose id changes keeps its
    old address working: the site sends it on to the new one."""
    with db.cursor() as cur:
        cur.execute("SELECT id, title, category, group_id, brand, price, store FROM offers")
        rows = cur.fetchall()
        changed, gone, moved = {}, [], {}
        fanned = defaultdict(lambda: defaultdict(int))
        live = []
        for oid, title, cat, gid, brand, price, store in rows:
            r = recategorize(title, cat, gid, brand or "Generic")
            if r is None or fake_capacity(title, r[0], price):     # no longer a PC product, or a fake-capacity pen drive
                gone.append((oid,))
                continue
            if r != (cat, gid):
                changed[oid] = r
                if r[1] != gid:
                    outs = fanned[gid]
                    outs[r[1]] += 1
                    moved[gid] = min(outs, key=lambda x: (-outs[x], x))     # most of its listings, not the last one read
            live.append({"id": oid, "title": title, "category": r[0], "group_id": r[1], "brand": brand, "price": price, "was": gid,
                         "store": store})
        # a page built from title words that holds two products ("Keyboard Tray" and "PC Tray"): one page each
        split = split_map(live)
        if split:
            left, went = defaultdict(int), defaultdict(lambda: defaultdict(int))
            for o in live:
                new = split.get(o["id"])
                if new:
                    went[o["group_id"]][new] += 1
                    changed[o["id"]] = (o["category"], new)
                    if o["was"] != new:
                        moved[o["was"]] = new
                    o["group_id"] = new
                else:
                    left[o["group_id"]] += 1
            # a page none of whose listings stayed sends its address to the biggest of the pages it became
            for gid, outs in went.items():
                if not left.get(gid):
                    moved[gid] = min(outs, key=lambda x: (-outs[x], x))
        # the same product listed by several stores under different titles: one page, the others redirect to it
        joined = merge_map(live)
        for o in live:
            keep = joined.get(o["group_id"])
            if keep:
                changed[o["id"]] = (o["category"], keep)
                moved[o["was"]] = keep
                if o["group_id"] != o["was"]:
                    moved[o["group_id"]] = keep
        changed = [(c, g, oid) for oid, (c, g) in changed.items()]
        if changed:
            # One joined UPDATE instead of a round trip per offer: a regrouping can touch thousands of rows and the
            # database is far from the runner. A plain table, so a reconnect in between does not lose it.
            cur.execute("DROP TABLE IF EXISTS recat_work")
            cur.execute("CREATE TABLE recat_work (id CHAR(24) NOT NULL PRIMARY KEY, category VARCHAR(64), group_id VARCHAR(191)) "
                        "DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci")
            _many(cur, "INSERT IGNORE INTO recat_work (category, group_id, id) VALUES (%s,%s,%s)", changed)
            cur.execute("UPDATE offers o JOIN recat_work r ON r.id = o.id SET o.category = r.category, o.group_id = r.group_id")
            cur.execute("DROP TABLE recat_work")
        ids = [g[0] for g in gone]
        for i in range(0, len(ids), 1000):
            part = ids[i:i + 1000]
            cur.execute("DELETE FROM offers WHERE id IN (%s)" % ",".join(["%s"] * len(part)), part)
        _many(cur, "REPLACE INTO group_redirects (old_id, group_id, created) VALUES (%s,%s,%s)",
              [(old, new, now) for old, new in moved.items() if old and new and old != new])
        # an address that was sent on and is now a product again needs no redirect
        cur.execute("DELETE r FROM group_redirects r JOIN offers o ON o.group_id = r.old_id")
        # old -> new -> newer: send the old address straight to the live page
        for _ in range(5):
            cur.execute("UPDATE group_redirects r JOIN group_redirects n ON n.old_id = r.group_id SET r.group_id = n.group_id "
                        "WHERE r.old_id <> n.group_id")
            if not cur.rowcount:
                break
        # a page that split sent its address, and those sent to it, to one of its parts: an address naming another
        # part's model goes there instead
        cur.execute("SELECT old_id, group_id FROM group_redirects")
        sent = dict(cur.fetchall())
        cur.execute("SELECT DISTINCT group_id FROM offers")
        better = better_redirects(sent, {g for (g,) in cur.fetchall()})
        _many(cur, "UPDATE group_redirects SET group_id=%s WHERE old_id=%s", [(new, old) for old, new in better.items()])
    return {"recategorized": len(changed), "removed": len(gone), "redirects": len(moved), "merged": len(joined)}


def write_rollup(db, now):
    """See store_db.write_rollup: rebuild the products from current offers; keep the old ones if there are none."""
    ensure_indexes(db)
    try:
        benchmarks = build_lookup(read_benchmarks(db))
    except Exception:
        benchmarks = None
    fixed = recategorize_offers(db, now)
    rows = rollup(read_offers(db), now, benchmarks)
    out = {"products": len(rows), "skipped": False, "bytes": None, "trimmed": False, **fixed}
    if not rows:
        out["skipped"] = True
        return out
    write_products(db, rows)
    try:
        out["bytes"] = size_bytes(db)
        if out["bytes"] > SIZE_BUDGET:
            trim_history(db)
            out["trimmed"] = True
    except Exception:
        pass
    return out
