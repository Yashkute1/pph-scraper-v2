"""Collapse per-store offers into one ready-to-serve row per part. Pure, no I/O."""
import html
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import median

from .benchmarks import match as match_benchmark
from .facets import facets_of

AMAZON = "amazon"          # no price history, low or drop is ever built from this store's prices
AMAZON_MAX_AGE = timedelta(hours=24)     # an Amazon price older than this is not shown
MAX_DISCOUNT = 0.85      # a bigger "discount" is almost always a mismatched or fake MRP
DROP_MIN_DAYS = 7        # no "price dropped" claim until a week of history exists
DROP_WINDOW = 30
MAX_DROP = 60            # a bigger fall is almost always another part's price in the history, not a deal
MAX_SPREAD = 60          # stores further apart than this are almost always two different parts grouped together
# Bad store prices (13 December 2026) are hidden: the offer stays, with no price, and is never the lowest.
TOO_LOW = 0.5            # under half the median of two or more other stores' prices
TOO_HIGH = 3.0           # over three times the median of the other stores' prices
PLACEHOLDER_MIN = 500000     # one store putting the same price this high on ...
PLACEHOLDER_GROUPS = 10      # ... this many different products is a placeholder (EliteHubs' Rs 10,00,000 cards)


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", str(s or "").lower()).strip("-")


def _drop_pct(members, best, now):
    if not best.get("in_stock") or best["store"] == AMAZON:
        return 0
    since = (now - timedelta(days=DROP_WINDOW)).strftime("%Y-%m-%d")
    per_day = {}
    for o in members:
        if o["store"] == AMAZON:
            continue
        for h in o.get("history") or []:
            if h.get("p") and h.get("d", "") > since:
                per_day[h["d"]] = min(h["p"], per_day.get(h["d"], h["p"]))
    if len(per_day) < DROP_MIN_DAYS:
        return 0
    mid = median(per_day.values())
    pct = round((mid - best["price"]) / mid * 100, 1)
    return pct if 0 < pct <= MAX_DROP else 0


def _spread_pct(offers):
    live = [o["price"] for o in offers if o.get("in_stock") and o["price"]]
    if len(live) < 2:
        return 0
    mid = median(live[1:])                               # offers are sorted, so live[0] is the best price
    pct = round((mid - live[0]) / mid * 100, 1)
    return pct if 0 < pct <= MAX_SPREAD else 0


def _rank(o):
    """In stock first, then cheapest; an offer with no price to show goes after every priced one."""
    return (0 if o.get("in_stock") else 1, 0 if o["price"] else 1, o["price"])


def _utc(t):
    """A time as naive UTC, from a datetime or "YYYY-MM-DDTHH:MM:SSZ"; None when there is none."""
    if isinstance(t, str):
        try:
            t = datetime.fromisoformat(t.replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(t, datetime):
        return None
    return t.astimezone(timezone.utc).replace(tzinfo=None) if t.tzinfo else t


def _current(o, now):
    """The offer as it may be shown now. An Amazon price counts only for a day after the API confirmed it; after that,
    or without a confirmation, it has no price and no stock claim, and no photo unless the API gave one in the last day."""
    if o["store"] != AMAZON:
        return o
    at = _utc(o.get("price_at"))
    pic = _utc(o.get("image_at"))
    pic = pic if pic and _utc(now) - pic <= AMAZON_MAX_AGE else None
    if at and _utc(now) - at <= AMAZON_MAX_AGE:
        return dict(o, last_seen=at, image_at=pic or at)
    # no price to show; a photo the API gave in the last day still may be
    return dict(o, price=0, mrp=None, in_stock=False, image=o.get("image") if pic else "", image_at=pic, last_seen=None)


_WS = re.compile(r"\s+")
# One way to write a brand that stores spell differently, or that a sub-brand stands for (AORUS is stored as GIGABYTE).
_SPELLING = {"GIGABYTE": "Gigabyte", "EVM": "EVM"}


def _hide(o):
    return dict(o, price=0, mrp=None, history=[], price_hidden=True)


def _guard(members, placeholders=frozenset()):
    """Blank prices that are a store's placeholder or far from what the other stores ask for the same part.

    The yardstick is one price per other store (its cheapest in-stock listing, else its cheapest), never a placeholder.
    A price a store asks for a part it has in stock is measured against the other stores that have it in stock: when a
    part's price has moved a long way, the prices out-of-stock listings last showed say nothing about today's. With too
    few in-stock stores to tell, every store's price is used, but only to settle which of two that disagree is wrong, or
    to catch a lone price that is far too low. A lone in-stock price above the rest is left alone."""
    placeholder = lambda x: (x["store"], x["price"]) in placeholders
    per_store = {}
    for x in members:
        if x["price"] and not placeholder(x) and (x["store"] not in per_store or _rank(x) < _rank(per_store[x["store"]])):
            per_store[x["store"]] = x
    out = []
    for o in members:
        everyone = [x["price"] for s, x in per_store.items() if s != o["store"]]
        stocked = [x["price"] for s, x in per_store.items() if s != o["store"] and x.get("in_stock")]
        low = high = True
        if not o.get("in_stock") or not o["price"]:
            others = everyone
        elif len(stocked) >= 2:
            others = stocked
        elif stocked:
            apart = max(o["price"], stocked[0]) > min(o["price"], stocked[0]) * TOO_HIGH
            others = everyone if apart else []
        else:
            others, high = everyone, False
        mid = median(others) if others else 0
        bad = o["price"] and (placeholder(o)
                              or (low and len(others) >= 2 and o["price"] < mid * TOO_LOW)
                              or (high and others and o["price"] > mid * TOO_HIGH))
        out.append(_hide(o) if bad else o)
    return out


def _row(gid, members, now, benchmarks=None, placeholders=frozenset()):
    members = _guard([_current(o, now) for o in members], placeholders)
    per_store = {}
    for o in members:                                   # cheapest in-stock offer per store
        cur = per_store.get(o["store"])
        if cur is None or _rank(o) < _rank(cur):
            per_store[o["store"]] = o
    offers = sorted(per_store.values(), key=_rank)
    best = offers[0]
    mrp = best.get("mrp") or 0
    if not (mrp > best["price"] and 1 - best["price"] / mrp <= MAX_DISCOUNT):
        mrp = None
    tracked = [o for o in members if o["store"] != AMAZON and not o.get("price_hidden")]
    points = [h["p"] for o in tracked for h in (o.get("history") or []) if h.get("p")]
    return {
        # shown text is tidied here, never in the stored offer: its group id is rebuilt from the title and brand as stored
        "group_id": gid, "title": _WS.sub(" ", html.unescape(best["title"])).strip(), "brand": _SPELLING.get(str(best.get("brand") or "").upper(), best.get("brand")),
        "category": best.get("category"),
        # another store's photo wins; Amazon's is used only when there is no other (the site loads it from Amazon)
        "image": next((o["image"] for o in sorted([best] + offers + members, key=lambda o: o["store"] == AMAZON) if o.get("image")), ""),
        "best_price": best["price"], "best_store": best["store"], "best_url": best["url"], "mrp": mrp,
        "any_stock": any(o.get("in_stock") for o in offers), "store_count": len(offers),
        "stores": [o["store"] for o in offers],
        "offers": [{"id": o.get("_id"), "store": o["store"], "price": o["price"], "in_stock": bool(o.get("in_stock")),
                    "url": o["url"], "checked": o.get("last_seen"),
                    **({"image_at": o.get("image_at")} if o["store"] == AMAZON else {})} for o in offers],
        "low_90d": min(points + [o["price"] for o in tracked], default=None), "updated_at": now, "specs": best.get("specs") or {},
        "category_slug": slug(best.get("category")), "brand_slug": slug(best.get("brand")),
        "drop_pct": _drop_pct(members, best, now), "spread_pct": _spread_pct(offers),
        "benchmark": match_benchmark(best["title"], best.get("category"), benchmarks),
        "facets": facets_of(best["title"], best.get("category"), best.get("specs")),
    }


def rollup(offers, now, benchmarks=None):
    groups = defaultdict(list)
    for o in offers:
        if o.get("group_id") and o.get("price"):
            groups[o["group_id"]].append(o)
    seen = defaultdict(set)
    for g, m in groups.items():
        for o in m:
            if o["store"] != AMAZON and o["price"] >= PLACEHOLDER_MIN:
                seen[(o["store"], o["price"])].add(g)
    placeholders = frozenset(k for k, gs in seen.items() if len(gs) >= PLACEHOLDER_GROUPS)
    return [_row(g, m, now, benchmarks, placeholders) for g, m in groups.items()]
