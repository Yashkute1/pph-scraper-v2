"""Join product pages that are the same product listed differently by different stores. Pure, no I/O.

Group ids come from the words in each title, so one store's "Crucial P3 Plus 1TB M.2 2280 SSD (CT1000P3PSSD8)" and
another's "CRUCIAL P3 PLUS 1TB NVME GEN 4.0 INTERNAL SSD (CT1000P3PSSD8)" get two pages. What they share is the
manufacturer's part code, and that is what joins them here, with checks that keep different products apart."""
import re
from collections import defaultdict
from statistics import median

_TOKEN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")    # slashes separate spec lists ("265k/32gb/1tb"), not codes
# Sizes, speeds, generations and platform names: they appear in many different products' titles.
_NOISE = re.compile(r"^(\d+(gb|tb|mb|mm|cm|hz|mhz|ghz|w|v|a|ah|mah|p|k|ms|inch|in|th|nd|rd|st|nm|rpm|pcs|ft|m|dpi|fps|mp|wh|whr|mt|mts|gbps|mbps|kbps)"
                    r"|\d+(x\d+)+[a-z]*|\d+(gb|tb)x\d+|\d{4,5}[a-z]{0,3}|lga\d+|am\d|fm\d\+?|(i\d)+|(r\d)+|ddr\d+|lpddr\d+|gddr\d+x?|pcie\d+|gen\d+x?\d*|usb\d+[a-z]?|wifi\d+e?|ps\d|rtx\d+[a-z]*|gtx\d+[a-z]*"
                    r"|rx\d+[a-z]*|win\d+|windows\d+|cl\d+|[a-z]\d{1,4}|\d{1,4}[a-z]{1,3}|[a-z]\d{1,3}[a-z]?|[a-z]{2}\d{1,2}[a-z]?)$")
# Processor, card and memory names written like codes ("ultra9-290hx", "ci7-13650hx", "rtx5070ti"): specs, not part numbers.
_SPEC = re.compile(r"^(ultra|ci|core|ryzen|rtx|gtx|rx|arc|ddr|lpddr|gddr|win|intel|amd|nvidia|geforce|radeon)\d"
                   r"|^r\d{8}$|^eta"
                   r"|^(paw|pmw|tpu)\d{3,4}|^\d+grams?$")
# (Indian BIS "R-41211141" and ETA certificate numbers cover a maker's whole range; mouse sensors and weights are
# shared by many models.)
# The chip a card, processor or board is built on. Two pages naming different chips are different products whatever
# part codes they share (a seller's code can cover a whole range).
_CHIP = {
    "Graphics Card": re.compile(r"\b(?:rtx|gtx|rx|arc)?\s?([a-z]?\d{3,4})\s?(ti super|ti|super|xtx|xt|gre)?\b"),
    "Processor/CPU": re.compile(r"\b(\d{4,5}(?:x3d|kf|ks|k|f|x|g|t)?)\b"),
    "Motherboard": re.compile(r"\b([abhxzq]\d{3}e?)(?:m|i)?\b"),
}
# Words inside a "code" that show it is a spec run together, not a part number ("6gb-rtx4050", "3770-processor").
# Checked per hyphen-separated part, so a real code that happens to contain "ssd" ("ct1000p3pssd8") is kept.
_WORDY = re.compile(r"(processor|gaming|series|edition|inch|black|white|generation|graphics|wireless|monitor|laptop|desktop"
                    r"|\d+(gb|tb|ghz|mhz)|(rtx|gtx|win)\d*|ssd|hdd|ram)$")
# Memory generation ("D4" on a board means DDR4) and power supply wattage: versions of one model that are different
# products, often sold under one part code.
_DDR = re.compile(r"\bddr\s?([345])\b|\bd([45])\b")
_DDR_CATS = {"Memory/RAM", "Motherboard"}
_LAPTOP_RAM = re.compile(r" (laptop|notebook|sodimm|so dimm) ")
_DESKTOP_RAM = re.compile(r" (desktop|udimm) |(?<!so) dimm ")
_WATT = re.compile(r"\b(\d{3,4})\s?(?:w|watts?)\b")
_COLOURS = frozenset("black white red blue grey gray silver pink green purple yellow orange graphite rose beige cream navy mint "
                     "lavender teal cyan brown maroon off".split())
_MHZ = re.compile(r"\b(\d{4})\s?(?:mhz|mt/?s)\b")
_CAPACITY = re.compile(r"\b(\d{2,4}|[1-8])\s?(gb|tb)\b")
# Card lines: two cards on the same chip from one brand are different products when their lines differ.
_LINES = ("aero", "eagle", "windforce", "aorus elite", "aorus master", "xtreme", "master", "elite", "gaming oc", "ventus", "suprim",
          "inspire", "shadow", "gaming x", "trio", "tuf", "strix", "prime", "dual", "proart", "twin edge", "amp", "trinity",
          "solid", "ichill", "x3", "pulse", "nitro", "hellhound", "red devil", "steel legend", "challenger", "phantom gaming",
          "fighter", "ex", "white", "low profile", "sff")
_CONSOLES = {"PlayStation", "Xbox", "Nintendo"}
_SCREEN = re.compile(r"\b(1[0-9]|2[0-9]|3[0-9])(?:\.\d)?\s?(?:inch|in)\b")
_CPU = re.compile(r"\b(?:c?i[3579]|ultra\s?[3579]|r[3579]|ryzen\s?[3579])\s?(\d{3,5}[a-z]{0,2})\b")
STRONG = 8              # a code this long is a manufacturer part number ("ct1000p3pssd8", "ls27b610eqwxxl")
SHORT = 6               # a shorter model name ("vs450l", "rm850i") also needs prices that agree
SHORT_PRICE = 1.15
MAX_PRICE = 1.5         # pages further apart than this are different products whatever their titles share


def codes(title):
    """Part codes in a title, hyphens removed: "CB-GK-16" -> "cbgk16"."""
    out = set()
    for tok in _TOKEN.findall(str(title or "").lower()):
        c = re.sub(r"[-/]", "", tok)
        digits, letters = sum(ch.isdigit() for ch in c), sum(ch.isalpha() for ch in c)
        if len(c) >= SHORT and digits >= 2 and letters >= 2 and not _NOISE.match(c) and not _SPEC.match(c) \
                and not any(_WORDY.match(part) for part in tok.split("-")):
            out.add(c)
    return out


def _distinct(cs):
    """Codes that are not part of another code: "ls34c650tawxx" and "ls34c650tawxxl" count once."""
    cs = sorted(cs, key=len, reverse=True)
    keep = []
    for c in cs:
        if not any(c in k for k in keep):
            keep.append(c)
    return keep


# Laptops and PCs share processor, card and memory names across many configurations; only a full SKU joins them.
_CONFIGURED = {"Gaming Laptop", "Desktop PC"}
# A headset model has no part code in most titles ("Meta Quest 3S 128GB"); the model name is the code. Sizes still
# keep 128 GB and 256 GB apart.
# ...but only for the headset itself: a strap, dock or cover "for Quest 3" names the headset it fits
_VR_PART = re.compile(r" (for|compatible|fits?|strap|dock|docking|stand|case|cover|charg\w*|lens|protector|cable|battery|controllers? only|grips?|holder) ")
_VR_MODEL = re.compile(r" (quest (?:pro|\d+s?)|ps ?vr ?2|playstation vr ?2|vision pro|pico \d+(?: ultra)?|vive (?:xr elite|focus vision|pro \d?)) ")
SKU = 10
# Words every SSD title may or may not carry. What is left names the product: brand, model number, line and size
# ("samsung 990 pro 4tb"). The "with heatsink" version keeps its words and so stays apart.
_SSD_FILLER = frozenset("m 2 m2 mz nvme ssd ssds internal solid state drive gen gen3 gen4 gen5 pcie pci express x2 x4 desktop "
                        "nand 3d tlc qlc 2280 form factor and".split())
_WD_LINE = re.compile(r" (wd|digital) (blue|black|green|red|purple) ")


def _wd_lines(low):
    """WD's colours are product lines (Blue SA510, Red SA500, Black SN850X), not finishes: keep them as words."""
    return _WD_LINE.sub(r" \1 wd\2 ", low)


_SSD_FORM = re.compile(r" m 2 | 2 5 (?:inch |in )?| msata ")


def ssd_name(title):
    """The product an SSD title names without its part codes, or None when the title is too vague to join on: no
    model number, no size, or a SATA drive that does not say M.2 or 2.5 inch (both are sold under one name)."""
    low = str(title or "").lower()
    cs = {c for c in codes(low) if len(c) >= STRONG}    # part numbers go; short model names ("xs1000") stay
    low = " ".join(t for t in _TOKEN.findall(low) if re.sub(r"[-/]", "", t) not in cs)
    low = " " + re.sub(r"[^a-z0-9]+", " ", low) + " "
    form = ""
    if " sata " in low:
        f = _SSD_FORM.search(low)
        if not f:
            return None
        form = "m2sata" if "m" in f.group() else "25sata"
        low = _SSD_FORM.sub(" ", low)
    low = _wd_lines(low)
    low = re.sub(r" (\d+) (gb|tb) ", r" \1\2 ", low)
    words = {w for w in low.split() if w not in _SSD_FILLER and w not in _COLOURS and not re.fullmatch(r"\d", w)}
    words.discard("sata")
    if form:
        words.add(form)
    size = {w for w in words if re.fullmatch(r"\d+(gb|tb)", w)}
    if not size or not any(re.search(r"\d", w) for w in words - size - {form}) or len(words) < 3:
        return None
    return " ".join(sorted(words))


def merge_map(offers):
    """{group_id: kept group_id} for pages that are the same product. offers: dicts with group_id, title, category,
    brand and price. A page whose own listings carry two unrelated codes is mixed already and joins nothing."""
    info = defaultdict(lambda: {"codes": defaultdict(int), "prices": [], "cat": None, "brand": None, "n": 0, "chips": set(),
                                 "caps": set(), "lines": set(), "bundle": set(),
                                 "ddr": set(), "watt": set(), "mhz": set(), "form": set(), "titles": defaultdict(int), "size": set(), "vr": set(), "names": defaultdict(int)})
    for o in offers:
        g = o.get("group_id")
        if not g or not o.get("price"):
            continue
        i = info[g]
        i["n"] += 1
        i["prices"].append(o["price"])
        i["cat"] = i["cat"] or o.get("category")
        b = o.get("brand") or "Generic"
        if b != "Generic":
            i["brand"] = b
        for c in codes(o.get("title")):
            i["codes"][c] += 1
        low = " " + re.sub(r"[^a-z0-9]+", " ", str(o.get("title") or "").lower()) + " "
        if len(low.split()) >= 3 and len(low.strip()) >= 15:
            i["titles"][" ".join(w for w in _wd_lines(low).split() if w not in _COLOURS)] += 1
        if o.get("category") == "SSD":
            nm = ssd_name(o.get("title"))
            if nm:
                i["names"][nm] += 1
        i["caps"] |= {_gb(n, u) for n, u in _CAPACITY.findall(low)}
        if o.get("category") in _CONFIGURED:
            i["caps"] |= {f"{n}in" for n in _SCREEN.findall(low)} | {f"cpu{c}" for c in _CPU.findall(low)}
        if o.get("category") == "VR Headset" and not _VR_PART.search(low):
            i["vr"] |= {re.sub(r"playstation vr ?2|ps ?vr ?2", "psvr2", m) for m in _VR_MODEL.findall(low)}
        if o.get("category") not in _CONFIGURED:
            # a 13 inch and a 16 inch bag, arm or monitor are different products even with one model code
            i["size"] |= set(_SCREEN.findall(low))
        if o.get("category") in _DDR_CATS:
            i["ddr"] |= {a or b for a, b in _DDR.findall(low)}
        if o.get("category") == "Motherboard":
            i["form"].add("wifi" if re.search(r" wi ?fi", low) else "plain")
        if o.get("category") == "Memory/RAM":
            i["mhz"] |= set(_MHZ.findall(low))
            i["form"] |= ({"laptop"} if _LAPTOP_RAM.search(low) else set()) | ({"desktop"} if _DESKTOP_RAM.search(low) else set())
        if o.get("category") == "Power Supply":
            i["watt"] |= set(_WATT.findall(low))
        if o.get("category") == "Graphics Card":
            i["lines"] |= {w for w in _LINES if f" {w} " in low}
        if o.get("category") in _CONSOLES:
            i["bundle"].add(_bundle(low))
        rx = _CHIP.get(o.get("category"))
        if rx:
            i["chips"] |= {"".join(m).replace(" ", "") for m in rx.findall(str(o.get("title") or "").lower())
                           if not re.fullmatch(r"(19|20)\d\d|\d{3}", m[0] if isinstance(m, tuple) else m)}
    by_code = defaultdict(list)
    for g, i in info.items():
        cs = _distinct(i["codes"])
        if len(cs) > 1 and len({c for c in cs if len(c) >= SHORT}) > 1 and i["n"] > 1:
            # more than one listing and more than one code: either a mixed page or a code plus a model name
            # ("rm850i" and "cp9020083"). Use only codes most of its listings agree on.
            cs = [c for c in cs if i["codes"][c] * 2 > i["n"]] or []
        i["mid"] = median(i["prices"])
        for c in cs:
            if i["cat"] in _CONFIGURED and (len(c) < SKU or sum(ch.isalpha() for ch in c) < 3):
                continue
            by_code[(i["cat"], c)].append(g)
        # the very same title at two stores is the same product even when it carries no part code: one store gave the
        # brand and the other did not, so their ids differ ("elgato-elgato-solid-arm" and "elgato-solid-arm")
        for t, n in i["titles"].items():
            if n * 2 <= i["n"]:
                continue    # a title only some of a page's listings have: the page may be mixed already
            by_code[(i["cat"], "title " + t)].append(g)
        for m in i["vr"]:
            by_code[(i["cat"], "vr " + m)].append(g)
        for t, n in i["names"].items():
            if n * 2 > i["n"]:
                by_code[(i["cat"], "name " + t)].append(g)

    parent = {}

    def find(g):
        while parent.get(g, g) != g:
            g = parent[g]
        return g

    members = defaultdict(set)
    for (cat, code), groups in sorted(by_code.items()):
        if len(groups) < 2:
            continue
        groups = sorted(groups)
        for g in groups[1:]:
            a, b = find(groups[0]), find(g)
            if a == b:
                continue
            # every brand already on either side, so a page with no brand cannot join two brands through itself
            brands = {info[x]["brand"].lower() for x in (members[a] or {a}) | (members[b] or {b}) if info[x]["brand"]}
            if len(brands) > 1:
                continue
            lo, hi = sorted([info[groups[0]]["mid"], info[g]["mid"]])
            name = code.startswith("name ")
            limit = MAX_PRICE if len(code) >= STRONG and not name else SHORT_PRICE
            if hi > lo * limit:
                continue
            ca = set().union(*(info[x]["chips"] for x in (members[a] or {a})))
            cb = set().union(*(info[x]["chips"] for x in (members[b] or {b})))
            if ca and cb and not (ca & cb):
                continue
            if name and _coded_apart(info, members[a] or {a}, members[b] or {b}):
                continue
            if _conflict(info, members[a] or {a}, members[b] or {b}, exact=cat in _CONFIGURED):
                continue
            # the whole joined page must stay within the price limit, so a chain cannot drift to another product
            ga = members[a] or {a}
            gb = members[b] or {b}
            if {base_id(x) for x in ga} & {base_id(x) for x in gb}:
                continue    # pages split apart on purpose (split_map) stay apart
            if {_id_marks(x) for x in ga} != {_id_marks(x) for x in gb}:
                continue    # a pack and a single, laptop and desktop memory: one part code, two products
            mids = [info[x]["mid"] for x in ga | gb]
            if max(mids) > min(mids) * MAX_PRICE:
                continue
            keep, drop = sorted([a, b], key=_keep_order)
            parent[drop] = keep
            members[keep] = ga | gb
            members.pop(drop, None)
    return {g: find(g) for g in parent if find(g) != g}


# id parts that normalize.group_id adds for a pack size or laptop memory ("-pk3", "-sodimm")
_ID_MARK = re.compile(r"pk\d{1,2}|sodimm")


def _id_marks(gid):
    return frozenset(x for x in base_id(gid).split("-") if _ID_MARK.fullmatch(x))


def _coded_apart(info, ga, gb):
    """Both sides' listings all carry part codes and none are shared: colour or form versions sold under one name
    (a red and a blue T7, an M.2 and a 2.5 inch SU650)."""
    def coded(gs):
        return all(info[x]["codes"] for x in gs), set().union(*(info[x]["codes"] for x in gs))
    (fa, ca), (fb, cb) = coded(ga), coded(gb)
    return fa and fb and not (ca & cb)


def _gb(n, unit):
    return int(n) * (1024 if unit == "tb" else 1)


def _bundle(low):
    """What a console comes with besides itself ("call of duty", "fortnite"); Astro's Playroom is on every PS5."""
    low = re.sub(r"astro s playroom|astros playroom|astro playroom", " ", low)
    m = re.search(r" with (?!\d)(.+?)(?: full game| voucher|$)", low) or re.search(r" ([a-z0-9 ]{3,30}?) bundle ", low)
    words = [w for w in (m.group(1).split() if m else []) if w not in {"the", "and", "yes", "game", "full", "slim", "console"}]
    return " ".join(words[:3])


def _conflict(info, ga, gb, exact=False):
    """Two sets of pages that read as different products: different capacities (8 GB vs 16 GB card, 825 GB vs 1 TB
    console), different card lines (Aero vs Gaming OC), or different console bundles."""
    def union(key, gs):
        return set().union(*(info[x][key] for x in gs))
    ca, cb = union("caps", ga), union("caps", gb)
    ka, kb = {x for x in ca if isinstance(x, int)}, {x for x in cb if isinstance(x, int)}
    if ka and kb and not (ka & kb):
        return True
    if exact and ca and cb:
        # a PC or laptop: one title may leave a spec out, but the sizes one lists must all be in the other, and the
        # processors and screens named must agree
        sa, sb = {x for x in ca if isinstance(x, int)}, {x for x in cb if isinstance(x, int)}
        if sa and sb and not (sa <= sb or sb <= sa):
            return True
        for kind in ("cpu", "in"):
            xa = {x for x in ca if isinstance(x, str) and (x.startswith(kind) if kind == "cpu" else x.endswith(kind))}
            xb = {x for x in cb if isinstance(x, str) and (x.startswith(kind) if kind == "cpu" else x.endswith(kind))}
            if xa and xb and not (xa & xb):
                return True
    for key in ("ddr", "watt", "mhz", "form", "size"):
        xa, xb = union(key, ga), union(key, gb)
        if xa and xb and not (xa & xb):
            return True
    la, lb = union("lines", ga), union("lines", gb)
    if la and lb and not (la & lb):
        return True
    ba, bb = union("bundle", ga), union("bundle", gb)
    if (ba or bb) and ba != bb:
        return True
    return False


def _keep_order(g):
    """The page that stays: one with a brand in its id before a generic one, then the shorter id, then alphabetical,
    so the same set of pages always keeps the same address."""
    return ("generic" in g, len(g), g)


def _words(title):
    out = set()
    for w in re.sub(r"[^a-z0-9]+", " ", str(title or "").lower()).split():
        if w in _COLOURS:
            continue
        out.add(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w)
    return frozenset(out)



SPLIT = "--"    # never made by group_id, whose ids join words with single hyphens


def base_id(gid):
    """The page a split listing came from: "ga-fanatec-cockpit-tray--keyboard" -> "ga-fanatec-cockpit-tray"."""
    return str(gid or "").split(SPLIT)[0]


def split_map(offers):
    """{offer id: group id} for listings to move because their page holds more than one product. A page built from title
    words can put a store's "Keyboard Tray" and "PC Tray", or "Gaming X" and "Gaming Z", on one page. When a store lists
    two titles on one page, the words its titles differ by (colours aside) name the products. Each listing goes to the page id plus the naming
    words its title has ("...-tray--keyboard"); a listing with none keeps the page. Listings already split are counted
    with their page, so the same listings always get the same ids. offers: dicts with id, store, group_id and title."""
    pages = defaultdict(list)
    for o in offers:
        if o.get("group_id"):
            pages[base_id(o["group_id"])].append(o)
    out = {}
    for base, listed in pages.items():
        by_store = defaultdict(set)
        for o in listed:
            by_store[o.get("store")].add(_words(o.get("title")))
        varied = [frozenset().union(*sets) - frozenset.intersection(*sets) for sets in by_store.values() if len(sets) > 1]
        # one store listing a part twice in two wordings ("TT", "57 inch" and "145 cm") is not two products: on a page
        # several stores sell, a word names a product only when two stores each list the part with and without it
        naming = {w for w in frozenset().union(*varied) if sum(w in v for v in varied) > 1} if len(by_store) > 1 else \
            set(varied[0]) if varied else set()
        for o in listed:
            key = sorted(_words(o.get("title")) & naming)[:3]
            new = base + (SPLIT + "-".join(re.sub(r"[^a-z0-9]", "", k) for k in key) if key else "")
            if new != o["group_id"]:
                out[o["id"]] = new
    return out


def better_redirects(redirects, live):
    """Old addresses sent to a sibling of the product they named: {old: page} for each one a live page fits better.

    A mixed page that splits can send its address to only one of the pages it became, and the addresses that already
    pointed at it follow. "...-freezer-tower-air--8a-cpu" then lands on the Freezer 36 page. A model word of the old
    address ("8a") that its target lacks picks the live page that has it, if that page:
    - is made of words from the old address and its target, so a shared number never sends a monitor to a keyboard;
    - keeps every model word and wifi/wireless the two share, so a part number or a Wi-Fi board is not dropped.
    A memory size ("16gb") names no model. A tie goes to the page with the fewest words the old address never named;
    a tie left after that changes nothing."""
    words = lambda gid: set(filter(None, gid.split("-")))
    model = lambda w: any(c.isdigit() for c in w) and not re.fullmatch(r"\d+(?:gb|tb|mb|gd)", w)
    kept = lambda w: any(c.isdigit() for c in w) or w in ("wifi", "wireless")
    by_word = defaultdict(set)
    for gid in live:
        for w in words(gid):
            if model(w):
                by_word[w].add(gid)
    out = {}
    for old, target in redirects.items():
        ow, tw = words(old), words(target)
        wanted = {w for w in ow - tw if model(w)}
        must = {w for w in ow & tw if kept(w)}
        seen = set().union(*(by_word.get(w, set()) for w in wanted)) if wanted else set()
        scored = sorted(((len(wanted & words(p)), len(ow & words(p)), -len(words(p) - ow)), p) for p in seen
                        if p != target and words(p) <= ow | tw and must <= words(p))
        if scored and (len(scored) == 1 or scored[-1][0] > scored[-2][0]):
            out[old] = scored[-1][1]
    return out
