from datetime import datetime, timedelta, timezone

import pytest

from pph.group import rollup

NOW = datetime(2026, 10, 4, tzinfo=timezone.utc)


def offer(store, price, group_id="cpu-amd-5600", in_stock=True, mrp=None, image="", history=None, url=None, **kw):
    return dict({"store": store, "url": url or f"https://{store}.test/p", "title": f"AMD Ryzen 5 5600 ({store})", "price": price,
                 "mrp": mrp if mrp is not None else price, "in_stock": in_stock, "image": image, "brand": "AMD",
                 "category": "Processor/CPU", "model_key": "5600", "group_id": group_id, "specs": {"socket": "AM4"},
                 "history": history or [{"d": "2026-10-04", "p": price}]}, **kw)


def test_three_stores_one_row():
    row, = rollup([offer("mdcomputers", 13499), offer("primeabgb", 12999, mrp=16999), offer("vedantcomputers", 13299)], NOW)
    assert (row["group_id"], row["best_price"], row["best_store"], row["store_count"], row["any_stock"]) == \
           ("cpu-amd-5600", 12999, "primeabgb", 3, True)
    assert row["best_url"] == "https://primeabgb.test/p" and row["mrp"] == 16999
    assert [o["price"] for o in row["offers"]] == [12999, 13299, 13499]
    assert set(row["offers"][0]) == {"id", "store", "price", "in_stock", "url", "checked"}
    assert row["stores"] == ["primeabgb", "vedantcomputers", "mdcomputers"]
    assert (row["title"], row["brand"], row["category"], row["specs"], row["updated_at"]) == \
           ("AMD Ryzen 5 5600 (primeabgb)", "AMD", "Processor/CPU", {"socket": "AM4"}, NOW)


def test_in_stock_beats_cheaper_out_of_stock():
    row, = rollup([offer("a", 12000, in_stock=False), offer("b", 13299)], NOW)
    assert (row["best_price"], row["best_store"], row["any_stock"]) == (13299, "b", True)
    assert [o["store"] for o in row["offers"]] == ["b", "a"]


def test_mrp_comes_from_the_best_offer_only():
    row, = rollup([offer("a", 12999, mrp=12999), offer("b", 13500, mrp=29999)], NOW)
    assert row["mrp"] is None        # best offer has no discount; another store's mrp must not be borrowed


def test_mrp_dropped_when_implausible():
    assert rollup([offer("a", 1000, mrp=900)], NOW)[0]["mrp"] is None
    assert rollup([offer("a", 1000, mrp=7999)], NOW)[0]["mrp"] is None      # 87% "discount"
    assert rollup([offer("a", 1000, mrp=4000)], NOW)[0]["mrp"] == 4000      # 75% is allowed


def test_image_falls_back_to_any_member():
    row, = rollup([offer("a", 100), offer("b", 200, image="https://i.test/b.jpg")], NOW)
    assert row["image"] == "https://i.test/b.jpg"


def test_low_90d_is_min_of_all_history_points():
    h = [{"d": "2026-09-01", "p": 11000}, {"d": "2026-10-04", "p": 13000}]
    row, = rollup([offer("a", 13000, history=h), offer("b", 12500)], NOW)
    assert row["low_90d"] == 11000


def test_two_offers_same_store_count_once_and_keep_cheapest():
    row, = rollup([offer("a", 500, url="https://a.test/1"), offer("a", 450, url="https://a.test/2"), offer("b", 600)], NOW)
    assert row["store_count"] == 2
    assert [(o["store"], o["price"]) for o in row["offers"]] == [("a", 450), ("b", 600)]


def test_all_out_of_stock():
    row, = rollup([offer("a", 900, in_stock=False), offer("b", 800, in_stock=False)], NOW)
    assert (row["any_stock"], row["best_price"], row["best_store"]) == (False, 800, "b")


def test_separate_groups_and_empty_input():
    rows = rollup([offer("a", 1), offer("b", 2, group_id="other")], NOW)
    assert sorted(r["group_id"] for r in rows) == ["cpu-amd-5600", "other"]
    assert rollup([], NOW) == []


def hist(prices, end_day=4):
    """One point per day ending 2026-10-<end_day>, oldest first."""
    from datetime import date, timedelta
    end = date(2026, 10, end_day)
    return [{"d": (end - timedelta(days=len(prices) - 1 - i)).isoformat(), "p": p} for i, p in enumerate(prices)]


def test_offers_carry_id_and_checked_time():
    seen = datetime(2026, 10, 4, 1, tzinfo=timezone.utc)
    row, = rollup([offer("a", 100, _id="abc123", last_seen=seen)], NOW)
    assert row["offers"][0] == {"id": "abc123", "store": "a", "price": 100, "in_stock": True, "url": "https://a.test/p", "checked": seen}


def test_slugs():
    row, = rollup([offer("a", 100, brand="Cooler Master", category="PC Case/Chassis")], NOW)
    assert (row["category_slug"], row["brand_slug"]) == ("pc-case-chassis", "cooler-master")
    row, = rollup([offer("a", 100, brand=None)], NOW)
    assert row["brand_slug"] == ""


def test_drop_pct_needs_seven_days():
    row, = rollup([offer("a", 900, history=hist([1000] * 5 + [900]))], NOW)
    assert row["drop_pct"] == 0


def test_drop_pct_against_30_day_median():
    row, = rollup([offer("a", 900, history=hist([1000] * 9 + [900]))], NOW)
    assert row["drop_pct"] == 10.0
    row, = rollup([offer("a", 1100, history=hist([1000] * 9 + [1100]))], NOW)
    assert row["drop_pct"] == 0          # a rise is never negative


def test_drop_pct_uses_lowest_price_per_day_across_stores_and_ignores_old_points():
    a = offer("a", 800, history=hist([5000] * 40 + [1000] * 29 + [800]))      # the 5000s are older than 30 days
    b = offer("b", 1200, history=hist([1200] * 10))
    row, = rollup([a, b], NOW)
    assert row["drop_pct"] == 20.0


def test_drop_pct_zero_when_the_fall_is_implausible():
    # 27 Oct: a Rs 1,499 mouse showed -93% because an out-of-stock listing at Rs 20,465 filled its history
    a = offer("a", 1499, history=hist([1499] * 3))
    b = offer("b", 20465, in_stock=False, history=hist([20465] * 10))
    row, = rollup([a, b], NOW)
    assert row["drop_pct"] == 0
    row, = rollup([offer("a", 450, history=hist([1000] * 9 + [450]))], NOW)
    assert row["drop_pct"] == 55.0       # a real clearance price still counts


def test_drop_pct_zero_when_nothing_in_stock():
    row, = rollup([offer("a", 900, in_stock=False, history=hist([1000] * 9 + [900]))], NOW)
    assert row["drop_pct"] == 0


def test_spread_pct():
    assert rollup([offer("a", 900)], NOW)[0]["spread_pct"] == 0
    row, = rollup([offer("a", 900), offer("b", 1000), offer("c", 1100)], NOW)
    assert row["spread_pct"] == 14.3      # 900 against the median of the other two, 1050
    row, = rollup([offer("a", 900), offer("b", 1000, in_stock=False)], NOW)
    assert row["spread_pct"] == 0        # only in-stock offers are compared


def test_spread_over_sixty_percent_is_treated_as_a_mismatch():
    assert rollup([offer("a", 300), offer("b", 1000)], NOW)[0]["spread_pct"] == 0


def test_benchmark_attached_when_lookup_given():
    from pph.benchmarks import build_lookup
    look = build_lookup([{"bucket": "CPU", "brand": "AMD", "model": "Ryzen 5 5600", "score": 88.4, "percentile": 71, "rank": 60, "samples": 9}])
    row, = rollup([offer("a", 100)], NOW, look)
    assert row["benchmark"] == {"score": 88.4, "percentile": 71, "rank": 60, "total": 1, "model": "Ryzen 5 5600", "bucket": "CPU"}
    assert rollup([offer("a", 100)], NOW)[0]["benchmark"] is None


def test_facets_on_the_row():
    row, = rollup([offer("a", 100)], NOW)
    assert row["facets"] == {"series": "Ryzen 5", "socket": "AM4"}


def _week(price):
    return [{"d": f"2026-09-{d:02d}", "p": price} for d in range(24, 31)]


def test_amazon_prices_never_make_a_low_or_a_drop():
    row, = rollup([amazon(800, history=[{"d": "2026-10-01", "p": 500}]), offer("a", 1000, history=_week(1500))], NOW)
    assert row["best_store"] == "amazon" and row["low_90d"] == 1000 and row["drop_pct"] == 0


def test_a_drop_is_read_from_other_stores_only():
    row, = rollup([amazon(1200, history=_week(100)), offer("a", 1000, history=_week(1500))], NOW)
    assert row["best_store"] == "a" and row["drop_pct"] == round(500 / 1500 * 100, 1)


def test_a_product_only_amazon_sells_has_no_low():
    row, = rollup([amazon(800, history=_week(900))], NOW)
    assert row["low_90d"] is None and row["drop_pct"] == 0


def amazon(price, age_hours=1, **kw):
    at = None if age_hours is None else (NOW - timedelta(hours=age_hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return offer("amazon", price, price_at=at, **kw)


@pytest.mark.parametrize("age", [25, None])
def test_an_old_or_unconfirmed_amazon_price_is_blanked_and_goes_last(age):
    row, = rollup([amazon(800, age, image="https://m.media-amazon.com/a.jpg"), offer("a", 1000)], NOW)
    assert (row["best_store"], row["best_price"], row["image"]) == ("a", 1000, "")
    last = row["offers"][-1]
    assert (last["store"], last["price"], last["in_stock"], last["checked"]) == ("amazon", 0, False, None)


def test_a_part_only_amazon_sells_with_no_fresh_price_shows_none():
    row, = rollup([amazon(800, 25, mrp=1600, image="https://m.media-amazon.com/a.jpg")], NOW)
    assert (row["best_price"], row["any_stock"], row["mrp"], row["image"]) == (0, False, None, "")


def _ago(h): return (NOW - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")


def test_a_photo_the_api_gave_in_the_last_day_is_shown_without_a_price():
    row, = rollup([amazon(800, 25, image="https://m.media-amazon.com/a.jpg", image_at=_ago(2))], NOW)
    assert (row["best_price"], row["image"]) == (0, "https://m.media-amazon.com/a.jpg")
    assert row["offers"][0]["image_at"] == (NOW - timedelta(hours=2)).replace(tzinfo=None)


def test_a_photo_over_a_day_old_is_not_shown():
    row, = rollup([amazon(800, 25, image="https://m.media-amazon.com/a.jpg", image_at=_ago(25))], NOW)
    assert row["image"] == "" and row["offers"][0]["image_at"] is None


def test_an_out_of_stock_store_price_ranks_above_a_blank_amazon_one():
    row, = rollup([amazon(800, 25), offer("a", 1000, in_stock=False)], NOW)
    assert (row["best_store"], row["best_price"]) == ("a", 1000)


def test_a_price_under_a_day_old_is_shown_with_the_time_the_api_gave_it():
    row, = rollup([amazon(800, 23), offer("a", 1000)], NOW)
    assert (row["best_store"], row["best_price"], row["any_stock"]) == ("amazon", 800, True)
    assert row["offers"][0]["checked"] == (NOW - timedelta(hours=23)).replace(tzinfo=None)


def test_another_stores_photo_wins_over_amazons():
    a = amazon(800, image="https://m.media-amazon.com/a.jpg")
    assert rollup([a, offer("a", 1000, image="https://a.test/i.jpg")], NOW)[0]["image"] == "https://a.test/i.jpg"
    assert rollup([a, offer("a", 1000)], NOW)[0]["image"] == "https://m.media-amazon.com/a.jpg"


# --- 13 December 2026: bad store prices are hidden (price 0, like an unconfirmed Amazon price); the listing stays ---
def test_a_price_far_below_two_other_stores_is_hidden_and_not_the_lowest():
    [row] = rollup([offer("mdcomputers", 11500), offer("primeabgb", 12000), offer("flipkart", 3999)], NOW)
    assert row["best_price"] == 11500 and row["best_store"] == "mdcomputers"
    fk = next(o for o in row["offers"] if o["store"] == "flipkart")
    assert fk["price"] == 0 and fk["in_stock"] is True and row["offers"][-1]["store"] == "flipkart"
    assert row["store_count"] == 3


def test_a_cheap_price_with_only_one_other_store_is_kept():
    [row] = rollup([offer("primeabgb", 12000), offer("flipkart", 3999)], NOW)
    assert row["best_price"] == 3999


def test_a_price_over_three_times_the_other_stores_is_hidden():
    [row] = rollup([offer("elitehubs", 1000000, in_stock=False), offer("mdcomputers", 125000, in_stock=False)], NOW)
    assert row["best_price"] == 125000
    assert next(o for o in row["offers"] if o["store"] == "elitehubs")["price"] == 0


def test_a_placeholder_price_one_store_puts_on_many_products_is_hidden():
    offers = [offer("elitehubs", 1000000, group_id=f"gpu-{i}", in_stock=False) for i in range(10)]
    offers.append(offer("elitehubs", 54999, group_id="gpu-real", in_stock=False))
    rows = {r["group_id"]: r for r in rollup(offers, NOW)}
    assert rows["gpu-3"]["best_price"] == 0 and rows["gpu-3"]["offers"][0]["price"] == 0
    assert rows["gpu-real"]["best_price"] == 54999


def test_a_hidden_price_does_not_make_a_spread_or_a_low():
    [row] = rollup([offer("mdcomputers", 11500), offer("primeabgb", 12000), offer("flipkart", 3999, history=hist([3999] * 8))], NOW)
    assert row["low_90d"] == 11500 and row["spread_pct"] == 4.2


# --- 1 January 2027: an in-stock price is judged against other in-stock prices, one per store, never a placeholder ---
def _shown(row, store):
    return next(o for o in row["offers"] if o["store"] == store)["price"]


def test_an_in_stock_price_is_not_hidden_because_of_old_out_of_stock_prices():
    # RAM tripled in price: the store that still has it asks today's price, the others show what they last asked.
    [row] = rollup([offer("computech", 69999), offer("elitehubs", 10935, in_stock=False),
                    offer("elitehubs", 19700, in_stock=False, url="https://elitehubs.test/white")], NOW)
    assert (row["best_price"], row["best_store"], row["any_stock"]) == (69999, "computech", True)


def test_two_in_stock_stores_that_agree_are_shown_whatever_the_out_of_stock_ones_last_asked():
    [row] = rollup([offer("primeabgb", 28562), offer("pcstudio", 28900), offer("vishalperipherals", 4887, in_stock=False),
                    offer("vishalperipherals", 4887, in_stock=False, url="https://vishalperipherals.test/black")], NOW)
    assert (row["best_price"], _shown(row, "pcstudio")) == (28562, 28900)


def test_an_in_stock_price_is_still_hidden_when_far_from_the_other_in_stock_stores():
    [row] = rollup([offer("a", 1000), offer("b", 1050), offer("c", 3500), offer("d", 300)], NOW)
    assert (_shown(row, "c"), _shown(row, "d"), row["best_price"]) == (0, 0, 1000)


def test_one_store_listing_a_part_several_times_counts_once():
    dup = [offer("flipkart", 400, url=f"https://flipkart.test/{i}") for i in range(3)]
    [row] = rollup([offer("a", 1300), offer("b", 1000), *dup], NOW)
    assert _shown(row, "a") == 1300          # against 1000 and 400 it is not three times the middle


def test_a_placeholder_is_never_the_yardstick_for_another_store():
    fill = [offer("elitehubs", 1000000, group_id=f"gpu-{i}", in_stock=False) for i in range(10)]
    rows = {r["group_id"]: r for r in rollup(fill + [offer("elitehubs", 1000000, in_stock=False), offer("a", 50000, in_stock=False),
                                                   offer("b", 120000, in_stock=False)], NOW)}
    row = rows["cpu-amd-5600"]
    assert (_shown(row, "elitehubs"), _shown(row, "a"), _shown(row, "b")) == (0, 50000, 120000)


# --- shown text is tidied at roll-up only. An offer keeps its title and brand as the store sent them, because the group
# id is rebuilt from those whenever categories are re-read, and a tidied copy would move the part's address. ---
def test_a_title_a_store_sent_html_encoded_is_shown_decoded():
    [row] = rollup([offer("computech", 1499, title="Acme X1800S Wireless Keyboard &amp; Mouse Combo, 14 inch&nbsp; Tray &#8211; Black")], NOW)
    assert row["title"] == "Acme X1800S Wireless Keyboard & Mouse Combo, 14 inch Tray – Black"


@pytest.mark.parametrize("stored,shown", [("GIGABYTE", "Gigabyte"), ("Gigabyte", "Gigabyte"), ("Evm", "EVM"), ("EVM", "EVM"), ("ASUS", "ASUS")])
def test_a_brand_is_shown_spelled_one_way_whichever_store_named_it(stored, shown):
    [row] = rollup([offer("a", 999, brand=stored)], NOW)
    assert (row["brand"], row["brand_slug"]) == (shown, stored.lower())


def test_the_offer_itself_keeps_the_title_and_brand_it_was_stored_with():
    from pph.normalize import normalize
    from pph.normalize import recategorize
    for raw in ({"title": "Acme K55 Keyboard &amp; Mouse Combo &quot;Pro&quot; 27&#8243; Black", "price": 1499, "url": "https://x.test/a"},
                {"title": "EVM 512GB SATA 2.5 inch Internal SSD EVM25/512GB", "brand": "EVM", "price": 2999, "url": "https://x.test/b"},
                {"title": "AORUS GeForce RTX 5070 Ti Master 16GB Graphics Card", "brand": "AORUS", "price": 99999, "url": "https://x.test/c"}):
        o = normalize(raw, "x")
        assert recategorize(o["title"], o["category"], o["group_id"], o["brand"]) == (o["category"], o["group_id"])


# --- two in-stock stores far apart, and a lone in-stock price far below the rest ---
def test_when_two_in_stock_stores_disagree_wildly_the_other_stores_settle_it():
    [row] = rollup([offer("a", 50000), offer("b", 12000), offer("c", 50500, in_stock=False), offer("d", 49000, in_stock=False)], NOW)
    assert (_shown(row, "a"), _shown(row, "b"), row["best_price"], row["best_store"]) == (50000, 0, 50000, "a")


def test_a_lone_in_stock_price_far_below_what_the_others_last_asked_is_hidden():
    [row] = rollup([offer("a", 999), offer("c", 50500, in_stock=False), offer("d", 49000, in_stock=False)], NOW)
    assert _shown(row, "a") == 0 and row["best_price"] != 999
