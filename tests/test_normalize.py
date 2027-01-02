import pytest
from pph.normalize import normalize, parse_price, brand_of, canonical_url


LATE = {"EVM", "Consistent", "Simmtronics", "Frontech", "Zebronics"}


def test_golden_parity(titles, golden):
    bad = []
    for row, want in zip(titles, golden):
        got = normalize(dict(title=row["title"], price=row["price"], mrp=row["mrp"], url="https://x.test/p"), row["store"])
        if want["rejected"]:
            if got is not None: bad.append((row["title"], "should be rejected", got["category"]))
            continue
        if got is None:
            bad.append((row["title"], "wrongly rejected", want["category"])); continue
        for k in ("title", "price", "mrp", "brand", "category", "model_key", "group_id", "specs"):
            # The one intended change since the port: a few "Generic" parts now name their brand (group id unchanged).
            if k == "brand" and want[k] == "Generic" and got[k] in LATE: continue
            if got[k] != want[k]: bad.append((row["title"], k, got[k], want[k]))
    assert not bad, f"{len(bad)} mismatches, first 15: {bad[:15]}"


@pytest.mark.parametrize("raw,want", [("₹1,23,499.00", 123499), ("Rs 4,999/-", 4999), (8999, 8999),
    ("call for price", 0), ("₹26,370 ₹43,349", 26370), ("99999", 0), (None, 0), (12999.5, 13000)])
def test_parse_price(raw, want): assert parse_price(raw) == want


def test_price_above_category_cap_is_rejected():
    assert normalize({"title": "Logitech G102 Gaming Mouse 8000 DPI", "price": "160024003200", "url": "u"}, "s") is None


def test_brand_is_canonical():
    assert brand_of("Asus Dual RTX 5060") == brand_of("ASUS DUAL RTX 5060") == "ASUS"
    assert brand_of("Zotac Gaming RTX 5070") == brand_of("ZOTAC GAMING RTX 5070") == "ZOTAC"


def test_store_supplied_brand_is_canonicalised():
    a = normalize({"title": "Zotac Gaming GeForce RTX 5070 Twin Edge", "price": 60000, "url": "u", "brand": "Zotac"}, "s")
    b = normalize({"title": "ZOTAC GAMING GeForce RTX 5070 Twin Edge", "price": 61000, "url": "u2", "brand": "ZOTAC"}, "s")
    assert a["brand"] == b["brand"] == "ZOTAC" and a["group_id"] == b["group_id"]


@pytest.mark.parametrize("a,b", [
    ("https://www.amazon.in/Some-Name/dp/B0ABCDEFGH/ref=sr_1_3?crid=1&qid=2", "https://www.amazon.in/dp/B0ABCDEFGH"),
    ("https://elitehubs.com/products/x?variant=1&utm_source=a", "https://elitehubs.com/products/x"),
    ("https://www.flipkart.com/n/p/itm123?pid=ABC&lid=Z&marketplace=F", "https://www.flipkart.com/n/p/itm123?pid=ABC"),
    ("HTTPS://MDComputers.in/product/abc#reviews", "https://mdcomputers.in/product/abc"),
    ("https://www.theitdepot.com/index.php?route=product/product&product_id=55&x=1", "https://www.theitdepot.com/index.php?route=product/product&product_id=55")])
def test_canonical_url(a, b): assert canonical_url(a) == b


def test_rejects_titleless_and_priceless():
    assert normalize({"price": 100, "url": "u"}, "s") is None
    assert normalize({"title": "AMD Ryzen 5 5600 Processor", "price": "call", "url": "u"}, "s") is None
    assert normalize({"title": "AMD Ryzen 5 5600 Processor", "price": 9999}, "s") is None  # no url


def test_output_shape():
    n = normalize({"title": "AMD Ryzen 5 5600 Processor", "price": "₹12,999", "mrp": "₹16,999", "url": "https://a.test/p?x=1", "image": "i"}, "elitehubs")
    assert set(n) == {"store", "url", "title", "price", "mrp", "in_stock", "image", "brand", "category", "model_key", "group_id", "specs"}
    assert (n["store"], n["price"], n["mrp"], n["category"], n["in_stock"], n["url"]) == ("elitehubs", 12999, 16999, "Processor/CPU", True, "https://a.test/p")


def test_late_brand_names_the_part_and_keeps_it_apart_from_other_2tb_drives():
    from pph.normalize import normalize
    o = normalize({"title": "EVM 2TB M.2 NVMe Internal SSD", "price": "29900", "url": "https://x.test/a"}, "mdcomputers")
    assert o["brand"] == "EVM"
    assert o["group_id"] == "ssd-2tb-evm"


@pytest.mark.parametrize("title,want", [
    # Flipkart's spec sheet at the end of a title names a chipset, not the maker of the thing sold
    ("Zorbes GPU Stand DDR2 1 GB NVIDIA Chipset 0 bit 0 MHz Graphics Card", ""),
    ("Nextar GPU Expansion Card Usb 3.0 PCI-E 1X to 16X Extender Riser Ver 009s Card GDDR4 16 GB NVIDIA Chipset 64 bit 120 MHz Graphics Card", ""),
    ("Mak World 4 Digi PC Motherboard Diagnostic Card AM2Socket XTX Intel B65 Chipset DDR2 Motherboard for Desktop", ""),
    ("Gadgetturbo gaming box headset for Ultra smooth vr gaming 3.6 GHz LGA 1156 1 Core Processor Designed for Desktop", ""),
    # "Core" alone is a product name, not Intel
    ("COCONUT Core 100M Gaming Cabinet, Mid ATX - Black", ""),
    ("Fractal Design Pop Air RGB Orange Core TG Clear Tint Case", ""),
    ("GS5 Pro Qylo Core X Limited Edition", ""),
])
def test_a_chip_maker_named_in_passing_is_not_the_brand(title, want):
    assert brand_of(title) == want


@pytest.mark.parametrize("title,want", [
    ("Intel Core i5-12400F Desktop Processor", "Intel"),
    ("Core i7 14700K Processor 20 Cores", "Intel"),
    ("INTEL 660P 2TB M.2 NVME Gen3 Internal Solid State Drive ( SSD )", "Intel"),
    ("nVIDIA PCI Express Multiplier Riser Card for Mining Device GDDR5 16 GB NVIDIA Chipset 64 bit 120 MHz Graphics Card", "NVIDIA"),
    ("ZOTAC Gaming GeForce RTX 4060 8GB GDDR6 Graphics Card", "ZOTAC"),
    ("Etzin NVIDIA 6 Port SATA 3 PCI Express Expansion Card(EPL-752PC) DDR2 1 GB NVIDIA Chipset 8 bit 60 MHz Graphics Card", "NVIDIA"),
    ("Dell Optiplex 7010 Core i5 3rd Gen 8GB RAM Desktop", "DELL"),
])
def test_a_chip_maker_that_makes_or_names_the_product_stays(title, want):
    assert brand_of(title).lower() == want.lower()


def test_an_mrp_below_the_price_is_not_an_mrp():
    # EliteHubs publishes compare-at prices below the price on sold-out prebuilt PCs (price 1,91,238, "MRP" 1,22,999)
    o = normalize({"title": "ArtisanX AG14 ( AMD Ryzen 5 7500F / NVIDIA RTX 5060 8GB / 32GB RAM DDR5 / 1TB M.2 NVME Gen4 SSD ) Custom PC",
                   "price": "191238.00", "mrp": "122999.00", "url": "https://elitehubs.com/products/a", "in_stock": False}, "elitehubs")
    assert (o["price"], o["mrp"]) == (191238, 191238)
    real = normalize({"title": "AMD Ryzen 5 5600 Processor", "price": "11999", "mrp": "16999", "url": "https://a.test/p"}, "elitehubs")
    assert (real["price"], real["mrp"]) == (11999, 16999)


def test_gamer_storm_is_deepcool():
    # DeepCool sells its PN-series power supplies as "Gamer Storm"
    assert brand_of("Gamer Storm PN750M 750 Watt 80 Plus Gold ATX 3.1 Power Supply") == "DeepCool"


def test_moza_is_a_brand():
    assert brand_of("MOZA SRP2 Racing Pedals") == "MOZA"



# 2 January 2027: unbranded pen drives sold far below what that much storage costs are fake-capacity drives
@pytest.mark.parametrize("title,price", [
    ("Orbit Z512 512 GB Pen Drive for Laptop USB 3.0 Metal Case", 990),
    ("Orbit R256 256 GB Pen Drive for Desktop Computer, Laptop", 664),
    ("Orbit M128 OTG 128 GB Pen Drive USB 3.0", 470),
    ("Orbit Dual Connector Flash Drive 2 TB Pen Drive", 11000),
])
def test_an_unbranded_pen_drive_priced_far_below_its_size_is_dropped(title, price):
    assert normalize({"title": title, "price": price, "url": "https://example.com/p/1"}, "flipkart") is None


@pytest.mark.parametrize("title,price", [
    ("Kingston DataTraveler Exodia 128GB Pen Drive", 725),        # a real brand at a real price
    ("SanDisk Ultra 128 GB Pen Drive USB 3.0", 520),             # a known brand on sale is not judged
    ("Orbit M128 128 GB Pen Drive USB 3.0", 780),                # unbranded but priced like the real thing
    ("Orbit M64 64 GB Pen Drive USB 2.0", 260),                  # small drives are not judged
    ("Orbit M32 Pen Drive USB 2.0", 150),                        # no size in the title
])
def test_other_pen_drives_stay(title, price):
    o = normalize({"title": title, "price": price, "url": "https://example.com/p/1"}, "flipkart")
    assert o and o["category"] == "Pen Drive"
