"""Same product, different stores' titles -> one page. Real titles from the live catalogue (October 2026)."""
from pph.merge import codes, merge_map


def page(gid, title, price, category, brand):
    return {"group_id": gid, "title": title, "price": price, "category": category, "brand": brand}


def joined(*offers):
    return merge_map(list(offers))


def test_codes_skip_sizes_specs_and_certificates():
    assert codes("Crucial P3 Plus 1TB PCIe 4.0 3D NAND NVMe M.2 SSD (CT1000P3PSSD8)") == {"ct1000p3pssd8"}
    assert codes("Shoptron SN8025V12 DC Cooling Fan, 80x80x25mm, 12V 0.25A") == {"sn8025v12"}
    assert not codes("ANT ESPORTS MKWM2023 WIRELESS COMBO R-41211141, ETA-SD-20221009067") - {"mkwm2023"}
    assert not codes("ACER NITRO V15 [CI7-13620H/16GB/512GB SSD/15.6\"/8GB-RTX5050 GRAPHICS] 44000DPI LGA1155")


def test_same_ssd_from_three_stores_is_one_page():
    m = joined(page("ssd-crucial-1tb-2280-ct1000p3pssd8-p3-plus", "Crucial P3 Plus 1TB PCIe M.2 2280 SSD (CT1000P3PSSD8)", 16960, "SSD", "Crucial"),
               page("ssd-crucial-1tb-3d-ct1000p3pssd8-p3-plus", "Crucial P3 Plus 1TB PCIe 4.0 3D NAND NVMe M.2 SSD CT1000P3PSSD8", 15999, "SSD", "Crucial"),
               page("ssd-crucial-1tb-ct1000p3pssd8-p3-plus", "CRUCIAL P3 PLUS 1TB M.2 NVME PCIE GEN 4.0 INTERNAL SSD (CT1000P3PSSD8)", 17000, "SSD", "Crucial"))
    assert set(m) == {"ssd-crucial-1tb-2280-ct1000p3pssd8-p3-plus", "ssd-crucial-1tb-3d-ct1000p3pssd8-p3-plus"}
    assert set(m.values()) == {"ssd-crucial-1tb-ct1000p3pssd8-p3-plus"}


def test_short_model_name_needs_close_prices():
    a = page("power-supply-ant-esports-450-vs450l", "Ant Esports VS450L - 450 Watt Non-Modular Power Supply", 2000, "Power Supply", "Ant Esports")
    b = page("power-supply-ant-esports-vs450l", "Ant Esports VS450L SMPS", 2010, "Power Supply", "Ant Esports")
    assert joined(a, b) == {"power-supply-ant-esports-450-vs450l": "power-supply-ant-esports-vs450l"}
    assert joined(a, dict(b, price=2600)) == {}


def test_cards_with_different_memory_or_lines_stay_apart():
    g16 = page("gpu-a", "Gigabyte RTX 4060 Ti Gaming OC 16GB Graphic Card GV-N406TGAMING OC-16GD", 56022, "Graphics Card", "Gigabyte")
    g8 = page("gpu-b", "Gigabyte RTX 4060 Ti Gaming OC 8GB Graphic Card GV-N406TGAMING OC-8GD", 40501, "Graphics Card", "Gigabyte")
    elite = page("gpu-c", "Gigabyte AORUS GeForce RTX 4070 Ti ELITE 12G Graphic Card GV-N407TAORUS E-12GD", 99122, "Graphics Card", "Gigabyte")
    master = page("gpu-d", "Gigabyte AORUS GeForce RTX 4070 Ti MASTER 12G Graphic Card GV-N407TAORUS M-12GD", 79749, "Graphics Card", "Gigabyte")
    assert joined(g16, g8) == {} and joined(elite, master) == {}


def test_laptops_join_only_on_a_full_sku_with_the_same_config():
    a = page("lap-a", "LENOVO LOQ 83JE00U4IN [CI7-13700HX/16GB/1TB SSD/WIN11 HOME/15.6\"/8GB-RTX5060]", 187990, "Gaming Laptop", "Lenovo")
    b = page("lap-b", "LENOVO LOQ 83JE00U7IN [CI7-13700HX/16GB/1TB SSD/WIN11 HOME/15.6\"/8GB-RTX5050]", 140990, "Gaming Laptop", "Lenovo")
    c = page("lap-c", "Lenovo LOQ 83JE00U4IN Core i7 13700HX 16GB 1TB RTX 5060", 179990, "Gaming Laptop", "Lenovo")
    assert joined(a, b) == {}
    assert joined(a, c) == {"lap-c": "lap-a"}


def test_console_bundles_and_sizes_stay_apart():
    plain = page("ps-a", "SONY PS5 Console Digital (Slim) CFI-2008B01 1024 GB", 49990, "PlayStation", "Sony")
    cod = page("ps-b", "SONY PS5 Console Digital (Slim) CFI-2008B01 1 TB with Call of Duty Black OPS6", 49990, "PlayStation", "Sony")
    again = page("ps-c", "Sony PS5 Digital Slim Console CFI-2008B01 1TB", 50990, "PlayStation", "Sony")
    assert joined(plain, cod) == {}
    assert joined(plain, again) == {"ps-c": "ps-a"}


def test_different_brands_never_join():
    a = page("mon-a", "Samsung 27 inch Monitor LS27C310EAWXXL", 12100, "Monitor", "Samsung")
    b = page("mon-b", "Generic stand for LS27C310EAWXXL", 12000, "Monitor", "Generic")
    c = page("mon-c", "Acer 27 inch LS27C310EAWXXL", 12000, "Monitor", "Acer")
    assert joined(a, c) == {}
    assert joined(a, b) == {"mon-b": "mon-a"}     # a listing with no brand can join a branded one on a long code


# --- 8 December 2026 audit: listings that held different products ---
def test_kit_layouts_are_specs_not_part_codes():
    assert codes("ACER Predator Hermes RGB 32GB ( 16GBx2 ) DDR5 7200MHz RAM (Black) ( CL34 )") == set()
    assert codes("ADATA 32GB ( 32GBx1 ) 5600MHz R-DIMM DDR5 RAM ( CL46 )") == set()


def test_a_page_without_a_brand_cannot_bridge_two_brands():
    plain = page("ram-a", "32GB Kit HX2X16 DDR5 6000MHz Desktop RAM", 10000, "Memory/RAM", "Generic")
    acer = page("ram-b", "Acer Predator 32GB Kit HX2X16 DDR5 6000MHz RAM", 10200, "Memory/RAM", "Acer")
    corsair = page("ram-c", "Corsair Vengeance 32GB Kit HX2X16 DDR5 6000MHz RAM", 10100, "Memory/RAM", "Corsair")
    m = joined(plain, acer, corsair)
    target = lambda g: m.get(g, g)
    assert target("ram-b") != target("ram-c")


def test_ddr4_and_ddr5_versions_stay_apart():
    d4 = page("mb-a", "ASUS Prime B760M-A D4 Intel Motherboard", 11000, "Motherboard", "ASUS")
    d5 = page("mb-b", "Asus Prime B760M-A DDR5 B760 Motherboard", 11500, "Motherboard", "ASUS")
    d4b = page("mb-c", "ASUS Prime B760M-A DDR4 Intel Motherboard", 10900, "Motherboard", "ASUS")
    assert joined(d4, d5) == {}
    assert joined(d4, d4b) != {}


def test_power_supplies_of_different_wattage_stay_apart():
    a = page("psu-a", "Antec NE1300G M ATX 3.0 1300W 80 Plus Gold Power Supply", 16000, "Power Supply", "Antec")
    b = page("psu-b", "Antec NE1300G M ATX 3.0 SMPS 1000W 80 Plus Gold Power Supply", 15500, "Power Supply", "Antec")
    assert joined(a, b) == {}


def test_sensor_names_and_weights_are_specs_not_part_codes():
    assert codes("AULA SC800 TRI-MODE WIRELESS ULTRA-LIGHTWEIGHT GAMING MOUSE | 37GRAMS, PAW3395 Sensor") == set()
    assert codes("Logitech G502 X Plus with HERO 25K and PMW3389") == set()


def test_laptop_and_desktop_memory_stay_apart():
    lap = page("ram-a", "G.Skill Ripjaws 16GB (16GBx1) DDR4 3200MHz LAPTOP MEMORY F4-3200C22S-16GRS", 4000, "Memory/RAM", "G.Skill")
    desk = page("ram-b", "G.Skill Ripjaws V 16GB (16GBx1) DDR4 3200MHz Desktop RAM F4-3200C22S-16GRS", 4100, "Memory/RAM", "G.Skill")
    assert joined(lap, desk) == {}


def test_wifi_and_plain_boards_stay_apart():
    a = page("mb-a", "ASUS Prime Z790-P WIFI DDR5 Intel Motherboard 90MB1CJ0", 21000, "Motherboard", "ASUS")
    b = page("mb-b", "ASUS Prime Z790-P DDR5 Intel Motherboard 90MB1CJ0", 19500, "Motherboard", "ASUS")
    assert joined(a, b) == {}


def test_the_same_title_from_two_stores_is_one_page_even_without_a_part_code():
    # one store says the brand and one does not, so the ids differ ("elgato-elgato-..." against "elgato-...")
    a = page("acc-elgato-elgato-arm", "Elgato Solid Arm Auxiliary Holding Arm for Cameras, Lights and More", 2400, "Accessories", "Elgato")
    b = page("acc-elgato-arm", "ELGATO Solid Arm - Auxiliary Holding Arm for Cameras, Lights and more", 2500, "Accessories", "Generic")
    assert set(joined(a, b).items()) <= {("acc-elgato-elgato-arm", "acc-elgato-arm"), ("acc-elgato-arm", "acc-elgato-elgato-arm")}
    assert joined(a, b)


def test_a_short_or_branded_differently_same_title_does_not_join():
    a = page("m-a", "Gaming Mouse", 500, "Mouse", "Generic")
    b = page("m-b", "Gaming Mouse", 520, "Mouse", "Generic")
    c = page("p-a", "Racing Pedals Pro Set", 9000, "Gaming Accessories", "Moza")
    d = page("p-b", "Racing Pedals Pro Set", 9100, "Gaming Accessories", "Fanatec")
    e = page("x-a", "Fanatec CSL Pedals Load Cell Kit", 9000, "Gaming Accessories", "Fanatec")
    f = page("x-b", "Fanatec CSL Pedals Load Cell Kit", 30000, "Gaming Accessories", "Generic")
    assert joined(a, b) == {}
    assert joined(c, d) == {}
    assert joined(e, f) == {}


def test_different_sizes_of_a_bag_or_arm_stay_apart():
    a = page("acc-a", "TOMTOC DEFENDER-A14 LAPTOP BRIEFCASE 13 INCH-BLACK", 4000, "Accessories", "Tomtoc")
    b = page("acc-b", "TOMTOC DEFENDER-A14 LAPTOP BRIEFCASE 16 INCH-BLACK", 4400, "Accessories", "Tomtoc")
    c = page("acc-c", "Tomtoc Defender A14 Laptop Briefcase 16 inch Black", 4300, "Accessories", "Tomtoc")
    assert joined(a, b) == {}
    assert joined(b, c) != {}


def test_one_vr_headset_model_and_size_is_one_page():
    a = page("vr-a", "Meta Quest 3S 128GB All-in-One VR Headset White", 29990, "VR Headset", "Meta")
    b = page("vr-b", "META QUEST 3S 128GB Console Online Gaming Mixed Reality Headset - All-in-One Motion Controller", 30500, "VR Headset", "Meta")
    c = page("vr-c", "Meta Quest 3S 128GB Mixed Reality Headset", 29500, "VR Headset", "Meta")
    big = page("vr-d", "Meta Quest 3S 256GB Mixed Reality Headset", 39000, "VR Headset", "Meta")
    q3 = page("vr-e", "Meta Quest 3 128GB Mixed Reality Headset", 45000, "VR Headset", "Meta")
    m = joined(a, b, c, big, q3)
    target = lambda g: m.get(g, g)
    assert target("vr-a") == target("vr-b") == target("vr-c")
    assert len({target("vr-a"), target("vr-d"), target("vr-e")}) == 3


def test_vr_accessories_that_name_a_headset_do_not_join_it_or_each_other():
    dock = page("vr-b", "AMVR Charging Dock for Quest 3", 2600, "VR Headset", "Generic")
    strap = page("vr-c", "KIWI design Strap for Quest 3", 2500, "VR Headset", "Generic")
    both = page("vr-d", "Charging Dock for Meta Quest 3 and Quest 3S", 2500, "VR Headset", "Generic")
    q3s = page("vr-e", "Elite Strap for Meta Quest 3S with Battery", 2600, "VR Headset", "Generic")
    assert joined(dock, strap) == {}
    assert joined(both, q3s) == {}


def test_memory_of_different_speeds_stays_apart():
    # the id check splits a 5600 MHz kit off a 6000 MHz page; the join must not put it back
    a = page("ram-a", "Acme Fury Beast 32GB Kit KF560C36 DDR5 6000MHz Desktop RAM", 10000, "Memory/RAM", "Kingston")
    b = page("ram-b", "Acme Fury Beast 32GB Kit KF560C36 DDR5 5600MHz Desktop RAM", 9800, "Memory/RAM", "Kingston")
    assert joined(a, b) == {}


def test_a_mixed_page_does_not_join_through_a_title_only_some_of_its_listings_have():
    mixed = [page("t-a", "Acme Racing Cockpit Keyboard Tray", 9000, "Gaming Accessories", "Acme"),
             page("t-a", "Acme Racing Cockpit Wheel Deck Mount", 9100, "Gaming Accessories", "Acme")]
    other = page("t-b", "Acme Racing Cockpit Wheel Deck Mount", 9050, "Gaming Accessories", "Acme")
    assert merge_map(mixed + [other]) == {}
    same = [page("s-a", "Acme Racing Cockpit Wheel Deck Mount", 9000, "Gaming Accessories", "Acme")] * 2
    assert merge_map(same + [other])


def test_colours_of_one_product_still_join_by_title():
    page_a = [page("c-a", "Acme Racing Cockpit Wheel Deck Mount (Black)", 9000, "Gaming Accessories", "Acme"),
              page("c-a", "Acme Racing Cockpit Wheel Deck Mount (White)", 9000, "Gaming Accessories", "Acme")]
    other = page("c-b", "ACME Racing Cockpit Wheel Deck Mount ( Black )", 9050, "Gaming Accessories", "Generic")
    assert merge_map(page_a + [other])


# --- 9 December 2026: pages built from title words that hold two products ---
def listing(oid, store, gid, title):
    return {"id": oid, "store": store, "group_id": gid, "title": title}


def test_a_store_listing_two_products_on_one_page_splits_it():
    from pph.merge import split_map
    g = "ga-acme-cockpit-tray"
    m = split_map([listing(1, "s1", g, "Acme GT Cockpit Keyboard Tray"), listing(2, "s1", g, "Acme GT Cockpit PC Tray"),
                   listing(3, "s2", g, "ACME GT Cockpit Keyboard Tray"), listing(4, "s2", g, "ACME GT Cockpit PC Tray (Black)")])
    assert m == {1: g + "--keyboard", 2: g + "--pc", 3: g + "--keyboard", 4: g + "--pc"}


def test_the_plain_model_keeps_the_page_and_the_variant_moves_off():
    from pph.merge import split_map
    g = "ga-acme-formula-wheel"
    m = split_map([listing(1, "s1", g, "Acme Formula V2.5 Steering Wheel"), listing(2, "s1", g, "Acme Formula V2.5 X Steering Wheel"),
                   listing(3, "s2", g, "Acme Formula V2.5 Steering Wheel"), listing(4, "s2", g, "ACME Formula V2.5 X Steering Wheel")])
    assert m == {2: g + "--x", 4: g + "--x"}
    # on a page several stores sell, one store's two wordings of one part split nothing
    assert split_map([listing(1, "s1", g, "Acme Formula V2.5 Steering Wheel"), listing(2, "s1", g, "Acme Formula V2.5 Wheel TT Edition"),
                      listing(3, "s2", g, "Acme Formula V2.5 Steering Wheel")]) == {}


def test_colours_and_another_stores_wording_do_not_split_a_page():
    from pph.merge import split_map
    g = "ga-acme-seat"
    assert split_map([listing(1, "s1", g, "Acme GT Cockpit Seat (Black)"), listing(2, "s1", g, "Acme GT Cockpit Seat (White)"),
                      listing(3, "s2", g, "Acme GT Racing Cockpit Seat")]) == {}


def test_only_the_words_every_store_varies_split_a_page():
    from pph.merge import split_map
    g = "ga-acme-srp2"
    m = split_map([listing(1, "s1", g, "Acme SRP2 Clutch Pedal"), listing(2, "s1", g, "Acme SRP2 Racing Pedals"),
                   listing(3, "s2", g, "Acme SRP2 Racing Clutch Pedal"), listing(4, "s2", g, "Acme SRP2 Racing Pedals")])
    assert m == {1: g + "--clutch", 3: g + "--clutch"}


def test_a_split_is_the_same_next_time_and_does_not_join_back():
    from pph.merge import split_map
    g = "ga-acme-gs27q"
    first = [listing(1, "s1", g, "Acme GS27Q 27 Inch Gaming QHD Monitor"), listing(2, "s1", g, "Acme GS27Q X 27 Inch Gaming Monitor"),
             listing(3, "s2", g, "Acme GS27Q X 27 Inch Gaming Monitor"), listing(4, "s2", g, "Acme GS27Q 27 inch Gaming Monitor")]
    m = split_map(first)
    assert m == {2: g + "--x", 3: g + "--x"}    # "QHD" is one store's wording
    after = [dict(o, group_id=m.get(o["id"], o["group_id"])) for o in first]
    assert split_map(after) == {}
    # one store's next scrape puts its listings back on the plain id: they go back to the same pages
    rescraped = [dict(o, group_id=g) if o["store"] == "s1" else o for o in after]
    assert split_map(rescraped) == {2: g + "--x"}
    pages = [dict(o, category="Monitor", brand="Acme", price=20000) for o in after]
    assert merge_map(pages) == {}


# SSDs listed without the maker's part code ("Samsung 990 Pro 4TB M.2 NVMe Gen4 SSD") still name the product: brand,
# model number, line and size. December 2026 audit: the same 990 Pro had two pages ₹15,400 apart.
def ssd(gid, title, price, brand="Samsung"):
    return page(gid, title, price, "SSD", brand)


def test_ssd_without_part_code_joins_the_coded_page():
    m = joined(ssd("ssd-samsung-4tb-990-pro-v9p4t0bw", "Samsung 990 Pro 4Tb Nvme M.2 Gen 4.0 Internal Ssd (MZ-V9P4T0BW)", 80000),
               ssd("ssd-samsung-4tb-990-pro-v9p4t0bw", "SAMSUNG 990 PRO SSD 4TB - MZ-V9P4T0BW, BLACK", 89098),
               ssd("ssd-samsung-4tb-990-gen4-pro", "Samsung 990 Pro 4TB M.2 NVMe Gen4 SSD", 86199),
               ssd("ssd-samsung-4tb-990-gen4-pro", "SAMSUNG 990 Pro 4TB M.2 NVMe Gen4 Internal Solid State Drive (SSD)", 92999))
    assert m == {"ssd-samsung-4tb-990-pro-v9p4t0bw": "ssd-samsung-4tb-990-gen4-pro"}


def test_ssd_names_keep_lines_sizes_and_heatsinks_apart():
    pro = ssd("a", "Samsung 990 Pro 2TB M.2 NVMe Gen4 SSD", 48860)
    for other in ("SAMSUNG 990 EVO Plus 2TB M.2 NVMe SSD", "Samsung 990 Pro 4TB M.2 NVMe Gen4 SSD",
                  "Samsung 990 Pro 2TB M.2 NVMe Gen4 SSD (with Heatsink)", "Samsung 990 2TB PCIe 4.0 NVMe M.2 SSD"):
        assert joined(pro, ssd("b", other, 48000)) == {}, other


def test_ssd_name_join_needs_close_prices():
    a = ssd("a", "Samsung 990 Pro 1TB M.2 NVMe Gen4 SSD", 23398)
    assert joined(a, ssd("b", "Samsung 990 Pro 1Tb Nvme M.2 Internal Ssd", 24200))
    assert joined(a, ssd("b", "Samsung 990 Pro 1Tb Nvme M.2 Internal Ssd", 29299)) == {}


def test_ssd_pages_with_different_part_codes_do_not_join_by_name():
    red = ssd("a", "Samsung 500GB T7 Portable SSD (Red) MU-PC500R/WW", 5576)
    blue = ssd("b", "Samsung 500GB T7 Portable SSD (Blue) MU-PC500H/WW", 5821)
    assert joined(red, blue) == {}
    m2 = ssd("c", "ADATA Ultimate SU650 1TB M.2 SATA Internal SSD ASU650NS38-1TT-C", 16260, "Adata")
    sata = ssd("d", "ADATA Ultimate SU650 1TB SATA SSD ASU650SS-1TT-R", 15806, "Adata")
    assert joined(m2, sata) == {}


def test_sata_ssd_name_needs_its_form_factor():
    m2 = ssd("a", "CRUCIAL MX500 250GB M.2 SATA SATA 3 Solid State Drive ( SSD )", 2849, "Crucial")
    disk = ssd("b", "CRUCIAL MX500 250GB 2.5 SATA SATA 3 Solid State Drive (SSD)", 2899, "Crucial")
    vague = ssd("c", "CRUCIAL MX500 250GB SATA SSD", 2870, "Crucial")
    assert joined(m2, disk) == {} and joined(m2, vague) == {} and joined(disk, vague) == {}
    assert joined(disk, ssd("d", "Crucial MX500 250GB 2.5 inch SATA Internal SSD", 2950, "Crucial"))


def test_wd_colours_are_product_lines():
    blue = ssd("a", "Western Digital Blue SA510 1TB 2.5 inch SATA SSD", 7000, "Western Digital")
    red = ssd("b", "Western Digital Red SA510 1TB 2.5 inch SATA SSD", 7100, "Western Digital")
    assert joined(blue, red) == {}
    assert joined(blue, ssd("c", "WESTERN DIGITAL BLUE SA510 1TB 2.5 SATA INTERNAL SSD", 7050, "Western Digital"))


def test_ssd_name_needs_a_model_and_keeps_short_model_names():
    assert joined(ssd("a", "Zion 256GB 2.5 inch Internal SATA SSD", 3100, "Zion"),
                  ssd("b", "Zion 256GB 2.5 inch SATA Solid State Drive", 3150, "Zion")) == {}
    black = ssd("c", "Kingston 2TB XS1000 USB-A 3.2 Gen 2 External SSD SXS1000/2000GA", 28520, "Kingston")
    red = ssd("d", "Kingston 2TB XS1000 USB-A 3.2 Gen 2 External SSD SXS1000R/2000GA", 29140, "Kingston")
    assert joined(black, red) == {}


def test_a_pack_and_a_single_fan_stay_apart_even_with_one_code():
    # real Flipkart listings: the pack of 10 joined the single fan through their shared CF120-PWMX code (14 Dec 2026)
    single = page("fans-cooling-10-cf120", "Ledtrix CF120-PWMX Cooling Fan Cabinet Cooler", 593, "Fans & Cooling", "Generic")
    pack = page("fans-cooling-10-cf120-pk10", "Ledtrix CF120-PWMX (Pack of 10) Cooling Fan Cabinet Cooler", 571, "Fans & Cooling", "Generic")
    assert joined(single, pack) == {}


def test_laptop_and_desktop_memory_pages_stay_apart_even_with_one_code():
    desk = page("memory-ram-acme-16gb-5600mhz-ddr5-ac5600", "Acme 16GB DDR5 5600MHz RAM AC5600", 4000, "Memory/RAM", "Acme")
    lap = page("memory-ram-acme-16gb-5600mhz-ddr5-ac5600-sodimm", "Acme 16GB DDR5 5600MHz RAM AC5600 Laptop", 4100, "Memory/RAM", "Acme")
    assert joined(desk, lap) == {}


ARCTIC = {"fans-cooling-arctic-36-freezer--co", "fans-cooling-arctic-8a-freezer", "fans-cooling-arctic-8i-freezer"}


def test_an_old_address_goes_to_the_page_its_model_names():
    from pph.merge import better_redirects
    old = "fans-cooling-arctic-arctic-freezer-tower-air--8a-cpu"
    assert better_redirects({old: "fans-cooling-arctic-36-freezer--co"}, ARCTIC) == {old: "fans-cooling-arctic-8a-freezer"}


def test_an_old_address_already_on_its_model_or_naming_none_stays():
    from pph.merge import better_redirects
    r = {"fans-cooling-arctic-arctic-freezer-compact-air--8i-intel": "fans-cooling-arctic-8i-freezer",
         "fans-cooling-arctic-arctic-freezer": "fans-cooling-arctic-36-freezer--co"}
    assert better_redirects(r, ARCTIC) == {}


def test_an_old_address_never_jumps_to_an_unrelated_page_sharing_a_number():
    from pph.merge import better_redirects
    # "27" names the old monitor, but the keyboard page is made of words neither address has
    r = {"monitor-acme-27-ips-panel": "monitor-acme-24-va-panel"}
    assert better_redirects(r, {"monitor-acme-24-va-panel", "keyboard-zeta-27-tkl"}) == {}


def test_an_old_address_never_goes_to_a_page_that_is_not_live():
    from pph.merge import better_redirects
    old = "fans-cooling-arctic-arctic-freezer-tower-air--8a-cpu"
    assert better_redirects({old: "fans-cooling-arctic-36-freezer--co"}, {"fans-cooling-arctic-36-freezer--co"}) == {}


def test_an_old_address_keeps_the_product_line_it_shares_with_its_target():
    from pph.merge import better_redirects
    # "16gb" is a size the target lacks, but the plain X3 page drops the iChill line both addresses name
    r = {"graphics-card-acme-5080-x3--16gb-ichill": "graphics-card-acme-5080-x3-ichill"}
    assert better_redirects(r, {"graphics-card-acme-5080-x3-ichill", "graphics-card-acme-5080-x3--16gb"}) == {}


def test_an_old_address_keeps_the_part_number_and_wifi_it_shares_with_its_target():
    from pph.merge import better_redirects
    r = {"motherboard-acme-b760m-lga1700-pro-b760mp-wifi": "motherboard-acme-b760m-pro-b760mp-wifi",
         "memory-ram-acme-16gb-16gbx1-ax5c36-ddr5": "memory-ram-acme-16gb-ax5c36-cl36-ddr5"}
    live = {*r.values(), "motherboard-acme-b760m-lga1700-pro-b760mp", "memory-ram-acme-16gb-16gbx1-ddr5"}
    assert better_redirects(r, live) == {}


def test_an_old_address_from_a_title_word_page_goes_to_its_model():
    from pph.merge import better_redirects
    old = "pc-case-chassis-acme-acme-crystal-atx-mid-tower--x7"
    r = {old: "pc-case-chassis-acme-acme-crystal-atx-mid-tower"}
    assert better_redirects(r, {*r.values(), "pc-case-chassis-acme-x7-crystal"}) == {old: "pc-case-chassis-acme-x7-crystal"}


ACME_H = "pc-case-chassis-acme-"


def test_an_old_address_tied_between_two_pages_of_its_model_takes_the_one_with_no_extra_words():
    from pph.merge import better_redirects
    # "H7 Flow ATX" and "H7 Flow ATX RGB" share every word with the old address; the RGB page adds a word it never named.
    old = ACME_H + "acme-flow-mid-tower-atx-cabinet--e-h7"
    live = {ACME_H + "h7-flow--atx", ACME_H + "h7-flow--atx-rgb", ACME_H + "h5-flow--rgb"}
    assert better_redirects({old: ACME_H + "h5-flow--rgb"}, live) == {old: ACME_H + "h7-flow--atx"}


def test_an_old_address_tied_between_two_equally_good_pages_stays():
    from pph.merge import better_redirects
    old = ACME_H + "acme-flow-mid-tower-atx-cabinet--e-h7"
    live = {ACME_H + "h7-flow--atx-rgb", ACME_H + "h7-h5-flow--atx", ACME_H + "h5-flow--rgb"}
    assert better_redirects({old: ACME_H + "h5-flow--rgb"}, live) == {}
