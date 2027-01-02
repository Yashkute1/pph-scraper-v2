"""Turn a raw scraped listing into a clean offer: price, brand, category, model key, group id.

Pure functions, no I/O. The category rules in ``type_of`` and the data in
``_rules`` were ported from the retired Node scraper and are pinned by a golden
parity test (tests/test_normalize.py) - change them only with a test.
"""
import re
from functools import lru_cache
from urllib.parse import urlsplit, parse_qs

from ._rules import (BRANDS, BRAND_CANON, TYPE_RULES, PRICE_CAP, ACCESSORY_KW, KEY_STOP, KEY_VARIANT, KEY_AIB,
                     MB_CHIPSETS, M2_BY_TIER, JUNK_TITLE, NON_PC, GAME_TITLES, JUNK)

A = re.ASCII
_WS = re.compile(r"\s+")            # unicode-aware on purpose: collapses nbsp etc. like JS \s
_WSA = re.compile(r"\s+", A)
_DOTS = re.compile(r"\.{3,}|\u2026")
_NONALNUM = re.compile(r"[^a-z0-9]+")
_PRICE = re.compile(r"[0-9]{1,3}(?:[,\s][0-9]{2,3})+(?:\.[0-9]{1,2})?|[0-9]+(?:\.[0-9]{1,2})?")


@lru_cache(maxsize=None)
def _c(p, f):
    return re.compile(p, f | A)


def _s(p, s, f=0):
    return _c(p, f).search(s) is not None


def _round(n):
    return int(n + 0.5)


def parse_price(raw):
    """First price-like number in ``raw`` as whole rupees; 0 when there is none."""
    if raw is None or isinstance(raw, bool):
        return 0
    if isinstance(raw, (int, float)):
        return _round(raw) if raw == raw and abs(raw) != float("inf") else 0
    m = _PRICE.search(str(raw).strip())
    if not m:
        return 0
    n = float(re.sub(r"[,\s]", "", m.group(0)))
    if n in (99999, 999999):         # store "price unavailable" sentinels
        return 0
    return _round(n)


def _title_case(s):
    return re.sub(r"\b\w", lambda m: m.group(0).upper(), str(s).lower(), flags=A)


_LEADING = sorted((b for b in BRANDS if b not in {"INTEL", "AMD", "NVIDIA", "XPG", "WD", "WD BLACK"}), key=len, reverse=True)
# Makers whose name is also an ordinary word ("1 Terabyte SSD"): a brand only when the title starts with it.
_LEADING_ONLY = ("TERABYTE", "RAPOO")


# Flipkart's spec sheet at the end of a title ("... 16 GB NVIDIA Chipset 64 bit 120 MHz Graphics Card", "... AM2Socket XTX
# Intel B65 Chipset DDR2 Motherboard for Desktop", "... 3.6 GHz LGA 1156 1 Core Processor Designed for Desktop") names the
# category's chipset, not the maker of the riser, stand or headset being sold.
_CHIP_TAIL = re.compile(r"\s(?:g?ddr\d\w*\s+)?[\d.]+\s*[gm]b\s+\S+(?:\s+\S+)?\s+chipset\s+\d+\s*bit\b.*$"
                        r"|\s\S*socket\b.*\bchipset\b.*$|\s[\d.]+\s*ghz\b.{0,40}\b\d+\s+core processor designed for\b.*$", re.I | A)
# "Core" is Intel only as the name of its CPU line: "Core i5", "Core Ultra 7", "Core 2 Duo", "Core 5 120U"
_INTEL_CORE = re.compile(r" CORE (I[3579]|ULTRA|2 (DUO|QUAD)|M[357]|[3579] \d{3}|SOLO|DUO) ")


def brand_of(title):
    """Canonical brand found in ``title`` ('' when none)."""
    title = _CHIP_TAIL.sub("", str(title or ""))
    t = " " + _WSA.sub(" ", re.sub(r"[^A-Z0-9. ]+", " ", title.upper())) + " "
    # A title that starts with a maker names that maker: "Sony PlayStation 5 ... & Ant Esports Dock", "LG Ultragear ...
    # HP" and "Lenovo V15 ... Arctic Grey" are Sony, LG and Lenovo. Chip makers lead PC titles ("Intel i3 ... NVIDIA"),
    # and XPG and WD_Black are ADATA's and Western Digital's own lines, so those keep the list order.
    listed = next((BRAND_CANON.get(b) or _title_case(b) for b in BRANDS if " " + b + " " in t and (b != "CORE" or _INTEL_CORE.search(t))), "")
    for b in _LEADING:
        if t.startswith(" " + b + " "):
            lead = BRAND_CANON.get(b) or _title_case(b)
            return listed if lead.lower() == listed.lower() else lead    # same maker: keep the spelling ids use
    if not listed:
        listed = next((_title_case(b) for b in _LEADING_ONLY if t.startswith(" " + b + " ")), "")
    return listed


def buildScore(t):
    n = 0
    if _s(r"""(ryzen|core\s+i[3579]|core\s+ultra|threadripper|pentium|celeron|\bxeon\b|\bultra\s?[3579]\s?\d{3}k?\b|\bc?i[3579]-?\d{4,5}[a-z]{0,2}\b)""", t): n += 1
    if _s(r"""(\brtx\s?\d|\bgtx\s?\d|geforce|radeon|\brx\s?[5-9]\d{3}|arc\s+a\d)""", t): n += 1
    if _s(r"""(\bddr[45]\b|\d+\s?gb\s+ram|\bram\b)""", t): n += 1
    if _s(r"""(\bssd\b|\bnvme\b|\bhdd\b|\d+\s?tb\b)""", t): n += 1
    return n



# Flipkart appends its own spec sheet to some titles: "... DDR2 2 GB NVIDIA Chipset 0 bit 0 MHz Graphics Card" or
# "... 2 GB Servers Black SATA Internal Solid State Drive (SSD)". Sellers file drones, VR boxes and gimbals there, so
# the tail says nothing about what the item is. It is cut off and the head decides.
_FK_GPU = re.compile(r"\s+(?:g?ddr\d\w*\s+)?[\d.]+\s*[gm]b\s+[\w/&-]+(?:\s+[\w/&-]+)?\s+chipset\s+\d+\s*bit\s+[\d.]+\s*mhz\s+graphics card\b.*$")
_FK_SSD = re.compile(r"\s+[\d.]+\s*(?:gb|tb)\s+servers?\s+\w+\s+(?:sata|m\.2|pcie|nvme)\s+internal solid state drive\b.*$")
_JUNK_HEAD = (r"\bdrones?\b|\bgimbals?\b|stabili[sz]er|\bairplane\b|fighter jet|\brc\b|remote control (car|plane|toy)|\btoy\b|"
              r"\bquadcopter\b|selfie stick|\btripod\b|phone holder|\bfpv\b")
_RAM_SIZE = r"\b\d{1,3}\s?gb\s?\(\d+\s?x\s?\d+\s?gb\)|\b\d{1,3}\s?gb\b.{0,14}\b(ram|ddr\d|memory)\b|\b(ram|ddr\d)\b.{0,6}\b\d{1,3}\s?gb\b|\b\d{1,3}\s?gb\s?\/|\(\s?\d{1,3}\s?gb\b"
_DISK_SIZE = r"\b\d+\s?(gb|tb)\b.{0,16}\b(ssd|hdd|nvme|m\.2|hard dis[kc]|storage)\b|\b(ssd|hdd|nvme)\b.{0,6}\b\d+\s?(gb|tb)\b"
_CPU = (r"\b(ryzen\s?[3579]|core\s?2\s?(duo|quad)|\bdual core\b|\bquad core\b|\b(processor|cpu)\s+i[3579]\b|core[\s-]?(\(tm\)|™)?\s?i[3579]|\ba(4|6|8|10|12)[- ]\d{4}|core\s?ultra|\bultra\s?[3579]\s?\d{3}|xeon|threadripper|pentium|celeron|athlon|"
        r"\bc?i[3579][- ]?\d{3,5}[a-z]{0,3}\b|\bi[3579]\s?\d{1,2}(th|nd|rd|st)\s?gen)")
_SYSTEM = (r"gaming (pc|computer|desktop|rig)|desktop (pc|computer|tower|cpu)|\bpc build\b|custom pc|computer system|tower pc|mini pc|"
           r"micro pc|\bnuc\b|thinkcentre|optiplex|prodesk|elitedesk|veriton|all[- ]?in[- ]?one|\baio pc\b|\bpc\b.{0,12}\b(kit|combo|setup)\b|"
           r"combo kit|motherboard combo|\bcombo\b.{0,40}(core|i[3579]|ryzen|processor|cpu)|(core|i[3579]|ryzen|processor|cpu).{0,40}\bcombo\b|"
           r"assembled|pre-?assembled|pre-?built|full (pc )?setup|complete (pc|computer|setup|system)|workstation pc")
_PART_HEAD = (r"graphics card|graphic card|\bgpu\b|\bssd\b|\bnvme\b|\bram\b|memory|power supply|\bpsu\b|\bsmps\b|cabinet|\bcase\b|chassis|"
              r"cooler|\bfans?\b|monitor|keyboard|mouse|\bups\b|speaker|headset|webcam|hard (disk|drive)|\bhdd\b|motherboard")
_LAPTOP = r"\b(laptops?|notebooks?|chromebook|macbook)\b"
_MOBILE_CPU = (r"\br[3579]-\d{3}\b|\b[12]\d{2}(hx|h|u|v)\b|\b(c?i[3579][- ]?)?1[0-4]\d{2,3}\s?(hx|hs|h|u|p)\b|\bc?i[3579]-?\d{4,5}(hx|hs|h|u|p)\b|ryzen\s(ai\s)?[3579]\s\d{3}(?![\d/])\b|\b\d{4}h[qk]\b|\b(r[3579][- ]?)?[5-9]\d{3}(hx|hs|h|u)\b|\bultra\s?[3579][- ]?\d{3}(hx|h|v|u)\b|"
               r"\bcore\s?[3579][- ]?\d{3}[uh]\b|\b(ryzen ai|ai\s?[3579])\s?\d{3}\b|\b\d{3}hx\b")


_LAPTOP_MODELS = (r"\b(vivobook|zenbook|ideapad|thinkpad|thinkbook|yoga|legion|loq|nitro\s?v?|predator|helios|tuf (gaming )?[af]\d{2}|"
                  r"rog (zephyrus|strix g|flow)|strix g\d{2}|victus|omen (transcend|\d{2})|inspiron|\bxps\b|vostro|latitude|alienware m|aspire|swift|"
                  r"katana|cyborg|modern\s?\d{2}|prestige|stealth|raider|titan|vector|crosshair|sword|bravo|venture|thin (gf|a)\d{2}|gf63|gp\d{2}|gs\d{2}|"
                  r"galaxy book|macbook|surface (pro|laptop)|gram|zbook|probook|elitebook|envy|spectre|pavilion (plus|\d{2}|x360)|chromebook|"
                  r"dell g\d{2}|\bg1[56]\b|expertbook|creator|\bv1[456]\b)\b")


def _system(t):
    """A whole computer or a board + CPU + memory kit, not a single part."""
    if (_s(_LAPTOP, t) or _s(_LAPTOP_MODELS, t)) and not _s(r"all[- ]?in[- ]?one|\baio\b|desktop|tower|mini pc|\bnuc\b", t):
        return False
    if _s(_PART_HEAD, t[:40]) and not _s(_CPU, t[:40]) and not _s(r"gaming pc|desktop pc|custom pc|mini pc|\bcombo\b|\bkit\b", t[:40]):
        return False
    words = _s(_SYSTEM, t)
    ram, disk, cpu = _s(_RAM_SIZE, t), _s(_DISK_SIZE, t), _s(_CPU, t)
    # a part that says which computers it fits ("Desktop PC RAM", "Upgrade for Laptop, Desktop PC", "All in One PC's")
    if not cpu and _s(r"solid state|internal ssd|hard dis[kc] drive|\bu?dimm\b|so-?dimm|\b(pc|desktop|computer)\s+(ram|memory)\b|"
                      r"for (gaming |desktop )?(pc|computer|desktop|laptop)|all in one pc'?s|pc\d-\d{4,5}", t):
        return False
    kit = _s(r"motherboard|mainboard|\b[bhzq]\d{2,3}m?\b", t) and cpu and ram and _s(r"\bcombo\b|\bkit\b|assembled|\+|bundle", t)
    if _s(r"pre-?\s?built|custom pc|\bpc build\b|gaming pc|desktop pc|computer system", t) and ram and disk:
        return True
    whole = cpu and ram and (disk or _s(r"\binch screen\b|\d{2}\s?inch (screen|monitor|led)", t)) and _s(r"win(dows)?\s?1[01]|\bdos\b|ubuntu|linux|wi-?fi|\bhdmi\b|graphics|keyboard|\brtx\s?a?\d{4}|\brx\s?\d{4}|\bgtx\s?\d{3,4}|\b\d{4}\s?xt\b", t)
    lead = _s(r"gaming (pc|desktop|computer)|desktop (pc|computer|cpu|tower)|custom pc|mini pc|computer", t[:40])
    return bool(kit or (words and (ram or disk) and (cpu or lead)) or (words and cpu and lead) or whole)


# Console categories hold the consoles themselves and their official controllers; games go to Games and the rest
# (stands, covers, dust kits) to Gaming Accessories, wherever the general rules first put them.
_CONSOLE_ACC = re.compile(r"controller|dualsense|dualshock|joy-?con|gamepad|charging|charger|\bstand\b|cover|skin|sticker|\bcase\b|\bbag\b|"
                          r"headset|cable|\bfan\b|\bdock\b|wheel|joystick|\bgrip|thumb|remote|camera|\bvr\b|portal|plug|dust|mount|holder|"
                          r"\bfor (sony |the |your )?(ps[45]|playstation|xbox|nintendo|switch)|compatible|protector|screen guard|tempered|"
                          r"\bkit\b|\bssd\b(?!.{0,25}(console|all-?digital))|nvme|expansion card|memory card|battery|\bpad\b|pedal|yoke|cleaning|"
                          r"cooling|\bhub\b|adapter|accessor", A)
_GAME_HINT = re.compile(r"\bgame\b(?!\s*(controller|pad|chair|stand|console|card))|\bgames\b(?!\s*console)|edition|\(ps[45]\)|\| ?ps[45]|"
                        r"\bpegi\b|\bdlc\b|digital (code|key)|\bkey\b|code in a box|\bupgrade\b|game (cd|disc|chip)|\bcd\b|\bdisc\b(?! (edition|drive))", A)


def _console(t):
    """'PlayStation' / 'Xbox' / 'Nintendo' when the listing is the console itself (a bundle counts), else ''.
    The console must lead the title, and accessory words only count before a bundle marker ("& charging station")."""
    head = re.sub(r"^\W*(new |latest |original |genuine |sony |microsoft |playstation sony |gaming console:\s*)+", "", t.strip())
    head = re.sub(r"\(?games? not included\)?", " ", head)
    bare = re.fullmatch(r"(nintendo switch( 2| oled| lite)?|playstation ?5( slim| pro)?|ps ?5( slim| pro)?|xbox series [xs])\W*", re.sub(r"\([^)]*\)", " ", head).strip())
    if bare:
        return 'Nintendo' if 'switch' in head else 'Xbox' if 'xbox' in head else 'PlayStation'
    cut = re.search(r"\s(&|\+|with|bundle|combo)\s", head)
    pre = head[:cut.start()] if cut else head
    if _CONSOLE_ACC.search(re.sub(r"\b(ssd|nvme)\b", " ", pre)) or _s(r"headphone|earphone|\bmic\b|microphone|speaker|\bmonitor\b|tv box|retro|emulator|game (stick|box)|"
                                       r"faceplate|shell|plate|replacement|\bjeu\b|console edition|game chip|game card only|"
                                       r"(?<!console )(?<!video )\bgames?\b(?! console)|blu-?ray|\bcd\b|delivery|download|disc drive|\bdrive\b(?! combo)", pre):
        return ''
    if re.match(r"(playstation ?(®|\(r\))?\s?5|ps ?5)\b", head) and _s(r"\bconsole\b|\bslim\b|digital|disc|\bcfi-?\d{4}|\bpro\b|\d+\s?(gb|tb)\b", head):
        return 'PlayStation'
    if re.match(r"(playstation ?4|ps ?4)\b", head) and _s(r"\bconsole\b|\bslim\b|\bpro\b.{0,20}\d+\s?(gb|tb)|\d+\s?(gb|tb)\b", head):
        return 'PlayStation'
    if re.match(r"xbox (series [xs]|one [sx]?)\b", head) and _s(r"\bconsole\b|\d+\s?(gb|tb)\b|all-?digital|disc edition", head):
        return 'Xbox'
    if re.match(r"(nintendo\s+)?(sw\s+)?switch( 2| oled| lite)?\b|nintendo switch", head) and head.startswith(("nintendo", "switch")) \
            and _s(r"\bconsole\b|oled|\blite\b|\d+\s?gb\b|bundle|joy-?con", head):
        return 'Nintendo'
    return ''


# VR and AR headsets (and gear made for them) have their own section. Only titles the rules filed as gaming accessories,
# headsets or the catch-all move: "VirtualX VR12" gaming PCs, "Montech XR" cases and "Vision Pro" chairs stay put.
_VR = re.compile(r"\bvr\b|virtual reality|mixed reality|meta quest|\bquest [23]s?\b|\boculus\b|\bpsvr\d?\b|playstation vr|\bar glasses\b|\bxreal\b", A)
_VR_FROM = ("Gaming Accessories", "Headset", "Components")
# A gaming headset may list "PC/Mac/PS/VR" among what it works with, so a headset needs the product itself to be VR.
_VR_HEADSET = re.compile(r"\bvr (box|headset|glasses|goggles|viewer)\b|virtual reality|mixed reality|meta quest|\boculus\b|\bpsvr\d?\b|playstation vr", A)

# The section is for real headsets and their gear. A VR title that names none of these platforms is a no-name phone VR
# box (Flipkart lists them with fake processor, graphics card or RAM specs), which is not a PC product.
_VR_REAL = re.compile(r"\bmeta\b|\bquest\b|\boculus\b|\bpsvr\d?\b|\bps ?vr\d?\b|playstation vr|\bxreal\b|\brog\b|\bpico\b"
                      r"|\bvive\b|valve index|apple vision pro|\bpimax\b|\bviture\b|\brokid\b|\breverb g2\b|galaxy xr", A)


# Gear for a headset. 2 January 2027: the owner wants the VR section to hold headsets only, so docks, straps, cases and
# cables go with the other gaming accessories. A headset sold "with" a strap or a case is still the headset.
_VR_SPARE = re.compile(r"\b(camera adapter|adapter|cooling stand|joystick|thumb ?sticks?|replacement kit|lens (protector|cover)|face (cover|pad|cushion)"
                       r"|(head|elite|halo|comfort) ?strap|grips?|charging (dock|station|stand|base)|dock(ing station)?|(carry(ing)?|travel|storage) (case|bag)"
                       r"|(link|charging|usb) cable|battery pack|wall mount|(controller|headset) (stand|holder|hook))\b", A)
_VR_WITH = re.compile(r"(?<!compatible )(?<!works )(?<!use )\b(with|includes?|including|bundle)\b|\+|&", A)

_KEY_PART = re.compile(r"\bkeycaps?\b|\bkey ?set\b|\bswitch(es)? pack\b|\b(linear|tactile|clicky|mechanical|magnetic) switch(es)?\b"
                       r"|\b(graywood|panda|lynx) \w* ?switch(es)?\b|\blub(e|ed|ing|ricant)\b|\bswitch (opener|puller|lubricant)\b"
                       r"|\bkeyboard cable\b", A)
_KEY_FOR = re.compile(r"\bfor (custom |mechanical |gaming |all |most )*keyboards?\b|\b(mechanical |custom )?keyboards? (switch(es)?|keycaps?"
                      r"|cable|lub\w+|and keycap)\b", A)
_PHONE_MIC = re.compile(r"\b(lavalier|lavaliere|lapel|collar|clip[- ]?on|clip mic)\b|\bk ?(8|9|11|15|35)(\b|_)|\b(j13|q8|sx31)\b"
                        r"|\b(wireless|cordless)\b.{0,60}\b(mobiles?|smartphones?|phones?|type[- ]?c|usb[- ]?c|iphone|android|ios|lightning"
                        r"|youtube\w*|vlog\w*|reels?)\b", A)
_MIC_BRAND = re.compile(r"^\W*(rode|boya|maono|fifine|hollyland|hollyview|dji|sennheiser|shure|jbl|saramonic|comica|synco|godox|digitek"
                        r"|audio[- ]technica|samson|sony|zoom|akg|behringer|razer|hyperx|elgato|logitech|blue|zebronics|portronics|boat"
                        r"|ant esports|cosmic byte|claw|peoplelink|insta360|movo|deity)\b"
                        r"|\b(hollyland|saramonic|sennheiser|boya|comica|maono|fifine|shure|rode wireless|dji mic)\b", A)
_MIC_PC = re.compile(r"\bxlr\b|condenser|\bhandheld\b|\bsinging\b|\bstudio\b|\bsound ?card\b|\bboom arm\b|\bgooseneck\b|\bdesktop\b|\buhf\b"
                     r"|\b(pc|laptops?|computers?)\b|\bwired usb\b|\busb (condenser|desktop|gaming|computer|microphone|mic)\b|\bheadset mic\b"
                     r"|\bheadworn\b|\bconference\b", A)


# --- 2 January 2027: audit of Amazon-only listings ---
# 12,119 listings that only Amazon sells were read one by one; 1,248 were in the wrong category. These rules run last, each
# one guarded by the category the listing was wrongly given, so they cannot touch a listing filed anywhere else.
_CONSOLE = (r"\bps ?-?[345]\b|\bplay ?[-/]?station ?\d?\b|\bdual ?sense\b|\bdual ?shock\b|\bx-? ?box\b|\bbox series [sx]\b|\bnin-?tendo\b"
            r"|\bswitch (2|lite|oled)\b|\bsteam ?deck\b|\brog (xbox )?ally\b|\bjoy-?cons?\b|\blegion go\b")
_CONSOLE_GEAR = (r"\bstands?\b|\bdock(s|ing)?\b|\bcharging (station|base)\b|\bcase\b|\bcover\b|\bdust\b|\bskins?\b|\bstickers?\b|\b(face ?|cover |side )plates?\b"
                 r"|\bmounts?\b|\bthumb|\bgrips?\b|\bcard holder\b|\bbag\b|\bbackpack\b|\bpouch\b|\bsleeve\b|\bholder\b|\btower\b|\bcooling fan\b"
                 r"|\breplacement\b|\bshell\b|\borgani[sz]er\b|\bstorage\b|\bstrap\b|\bprotector\b|\bhook\b|\bkit\b|\brack\b|\bbracket\b")
# things that only mention a console among what they work with: cables, hubs, chargers, drive enclosures, mounts for a mini PC
_CONSOLE_PLAIN = (r"\bhubs?\b|\benclosure\b|\bhard (drive|disk)\b|\b(hdmi|vga|power|charging|usb|optical|aux|extension|type[- ]?c)( \S+){0,2} (cables?|cord)\b"
                  r"|\bextender\b|\bscrewdriver\b|\bmini pc\b|\bnas\b|tv-out|\badapter\b|\bcharger\b")
# a chair stays when it says it is for gaming, or comes from a brand or line that sells only gaming chairs
_CHAIR_GAMING = (r"\bgam(e|es|er|ers)\b|gaming|\brac(e|er|ing)\b|\be-?sports?\b|\bsimulator\b|\bcockpit\b|\bplayseat\b|\bmatchspel\b|\bcougar\b|\bcybeart\b"
                 r"|\bdxracer\b|\bsecret ?lab\b")
_CHAIR_PHRASE = (r"gam(ing|er|ers)[\s&/,|+-]*(and |& |or )?(style |office |computer |desk |racing |pc |ergonomic |floor )*(chair|seat|sofa|recliner)"
                 r"|\b(chair|seat)s? for gamers?\b|\brac(e|er|ing)\b|\be-?sports?\b|\bgaming (series|edition)\b|^\W*\S+ gaming\b|\bsimulator\b|\bcockpit\b"
                 r"|\bplayseat\b|\bmatchspel\b|\bcougar\b|\bcybeart\b|\bdxracer\b|\bsecret ?lab\b|\bvideo games?\b")
_CHAIR_USES = (r"\b(for|ideal for|perfect for|suitable for)\b[^|()]{0,70}\bgaming\b|/ ?gaming\b|\bgaming ?/|, ?gaming\b|\binflatable\b"
               r"|\bair (sofa|lounge|chair)\b|\blounger?\b|\bbean bag\b|\bstool\b")
_PHONE_USE = (r"\bandroid\b|\biphone\b|\bios\b|\bsmart ?phones?\b|\bmobile phones?\b|\bfor mobile\b|\byoutube, mobile\b|\bvlog\w*|\byoutubers\b|\bvideo recording\b"
              r"|\bfor youtube\b")
# a wired USB clip mic for a computer, a stage mic and a desk mic stay, whatever phones they also work with
_MIC_KEEP = (r"\bxlr\b|\bhandheld\b|\buhf\b|\bboom arm\b|\bsinging\b(?! youtube)|\busb (a )?(lavalier|lapel|microphone|computer|condenser)\b|\bcomputers?\b"
             r"|\brgb\b|\bspeakers?\b|\bgaming\b|\bdongle\b|\bpc (and|&) mac\b|\bcompatible with pc\b")


# 2 January 2027: what was left after the audits
_MIC_FOR_PC = (r"\busb\b|\bxlr\b|\bcondenser\b|\bsound ?card\b|\bconference\b|\bspeakerphone\b|\bbm-? ?800\b|\bpodcast\w*|\bmodmic\b"
               r"|\bfor (pc|computer|laptop|zoom)\b|\bgaming\b|\bstream\w*")
# these say what the mic is for, whatever else the title lists
_MIC_STAGE_OR_PHONE = (r"(?<![a-z0-9])ws ?858|\bselfie\b|\bwire?less (lavalier|lapel|handheld|karaoke)\b|\b(lavalier|lapel) wire?less\b|\blark\b"
                       r"|\bboya link\b|\buhf\b|\bwire?less (microphone|mic) system\b|\bbluetooth karaoke\b|\bkaraoke\b.{0,30}\bbluetooth\b"
                       r"|\bseiren bluetooth\b|\bon-?camera\b|\bwire?less bluetooth mic\b|\bmini wireless audio\b")
_MIC_NOT_PC = (r"\bi ?phone\b|\bbluetooth\b|\bwire?less\b|\bwirless\b|\bvlog\w*|\breport\w*|\bdslrs?\b|\b(lavalier|lapel|clip|collar)\b"
               r"|\bmike? with (dual )?speakers?\b|\bsinging mi(c|ke)\b")
_USB_POWER = r"\busb[- ]?c?\s*(type-c )?(charging|rechargeable|receivers?|charge)\b|\btype-c (receiver|charging)\b"
_BARE_GAMES = r"^(lego city undercover|red dead redemption|destruction all ?stars|grand theft auto v)\b"


def _leftovers(cat, low):
    """Listings the category audits left: returns the right category, or None to leave ``cat`` alone."""
    if cat == "Microphone":
        if _s(r"\bon the ear\b|\bover the ear\b", low):
            return "Headset"
        if _s(r"\d+ w bluetooth (home audio|tower|laptop/desktop) speaker$", low):
            return "Speakers"
        if _s(r"\bmic adapter\b|\bphantom power supply\b", low) and not _s(r"\b(kit|set)\b|\bmicrophone\b.*\bmic adapter\b", low):
            return "Accessories"
        # karaoke handhelds, stage systems, phone and camera mics; a USB, XLR or studio mic stays
        if _s(_MIC_STAGE_OR_PHONE, low) and not _s(r"\bconference\b|\bspeakerphone\b|\bteachers?\b|\bmodmic\b|\bgaming\b|\b(pc|computer|laptop)\b", low):
            return "Other"
        if _s(_MIC_NOT_PC, low) and not _s(_MIC_FOR_PC, re.sub(_USB_POWER, " ", low)):
            return "Other"
    if cat == "Components":
        if _s(r"\bcharging station\b|\bcharger box\b|\bvideo capture\b|\belgato hd60\b", low):
            return "Gaming Accessories"
        if _s(r"\bxpg (emix|precog)\b|rog ?delta ?ii\b", low):
            return "Headset"
        if _s(r"\bxpg infarex m\d", low):
            return "Mouse"
        if _s(r"\bxpg battle ?cruiser\b|\bzeb cora\b", low):
            return "PC Case/Chassis"
        if _s(r"\blaptop\b.{0,12}\bcooler\b|\bwind pal\b", low):
            return "Accessories"
        if _s(_BARE_GAMES, low):
            return "Games"
        if _s(r"\b360 meeting\b", low):
            return "Webcam"
        if _s(r"\bpg\d\d[a-z]{3,6}\b", low):
            return "Monitor"
        if _s(r"\bartisan zero\b", low):
            return "Mousepad"
        if _s(r"\bgoboult groove\b", low):
            return "Speakers"
        if _s(r"\bseagate one touch\b", low):
            return "HDD"
        if _s(r"\bfake call\b|\bthermoseal\b|: a [a-z ]{3,30} approach\b|\bisolated output\b|\bwall return\b", low):
            return "Other"
    if cat == "Accessories" and _s(r"\bswitch( 2| oled| lite)?\b", low) and _s(r"\bac adapter\b|\bwall charger\b|\bdecal\b|\bsticker\b", low):
        return "Gaming Accessories"
    if cat in ("Accessories", "Components") and _s(r"\bsecurity camera with\b|\bwireless charg(er|ing)\b.{0,80}\bsmartphones?\b|\bvlogging kit\b", low):
        return "Other"
    if cat == "Gaming Accessories" and _s(r"\b\d+ in 1 game collection\b", low):
        return "Games"
    if cat == "Keyboard" and _s(r"\bkeyboard\b.*\|.*\bgaming mouse$", low):
        return "Bundles"
    if cat == "Mouse" and _s(r"\bmouses?pads\b", low) and not _s(r"\b(with|and|\+|&)\b", low):
        return "Mousepad"
    if cat == "Speakers" and _s(r"\bbanana\b.{0,12}\bplugs?\b", low):
        return "Accessories"
    return None


_AZ_CONSOLE = r"\b(for|fit|compatible with)\b.{0,25}(\bxbox\b|\bx box\b|\bps ?[45]\b|\bps-5\b|\bplaystation\b|\bdual ?sense\b|\bdual ?shock\b|\bsteam deck\b|\bkinect\b|\bns v2\b)"
_AZ_SIM_RIG = r"\bfanatec\b|\bplayseat\b|\bmoza\b|\bsim racing\b|\bcockpit\b"
_AZ_CAPTURE = r"\bcapture (card|adapter|device)\b|\bvideo capture\b|\blive capture\b|\bezcap\d*\b"
_AZ_OFFICE_SEAT = (r"\boffice (desk |executive |stool )?chairs?\b|\boffice\b.*\boffice\b|\bdesk chairs?\b|\bexecutive\b|\bboss\b|\bsofa\b|\bpadded floor chair\b"
                r"|\bchair for (computer work|office)\b|\bvanity chair\b|\boffice\b.*\bwork from home\b|\boffice revolving\b")
_AZ_KB_SET = (r"\bcombo( set| kit)?( designed for gaming)?$|\bcombo\b.*\bmouse\b|\bmouse\b.*\bcombo\b|\b(wireless|gaming|backlit) combo\b|\bcombo (set|kit)\b|\bcombo keyboard$"
              r"|\bcombo\b.{0,45}\b(standard|tenkeyless) (laptop |gaming )?keyboard compatible with\b|\bkeyboard set\b|\bzebronics set\b|\bcompanion \d|\bjudwaa?\b|\b(dell|hp)\b.*\bkm\d{3,4}w?\b|\blogitech\b.*\bmk[- ]?\d{3}\b"
           r"|\bmouse (&|and) keyboard\b|\bkeyboard (&|and) mouse(?![a-z])")


def _az(cat, low):
    """The full read of every live title on 2 January 2027: what still sat in the wrong place."""
    if cat in ("Accessories", "Components", "Power Supply"):
        if _s(_AZ_SIM_RIG, low) or (cat == "Accessories" and _s(_AZ_CAPTURE, low)) or _s(r"\bgaming accessory kit$|\bgamepad$|\bgame battery$|\bmobile gaming$|^xbox\b.*\bcharge kit\b", low):
            return "Gaming Accessories"
        if _s(_AZ_CONSOLE, low) and not _s(r"\bhdmi\b|\benclosure\b|\btvs?\b(?!-out)|\b(laptop|monitor|pc|ups)s?\b|\bholder for gaming consoles\b", low):
            return "Gaming Accessories"
    if cat == "Accessories":
        if _s(r"\b\d ?tb\b.*\bpci express card\b|\bexternal solid state drive\b", low):
            return "SSD"
        if _s(r"\bcar aux\b|\bgimbal\b|\bstabilizer\b|\bvinyl record\b|\badapter for dvr\b|\bhikvision dvr\b|\bdish tv\b|\bmessenger bag\b|\bpassport holder\b"
              r"|\bsupervooc\b|\breplacement battery for\b.*\btablets?\b|\bfor \d.* camera$", low) or (
                _s(r"\bwireless (fast )?charg(er|ing)\b", low) and not _s(r"\bstand\b|\bhub\b|\bdock\b|\bmouse\b|\bpad\b|\bmonitor\b|\bkeyboard\b", low)):
            return "Other"
        if _s(r"\bups\b.*\bfor wi-?fi router\b|\brouter ?ups\b|\bpower backup for router\b", low):
            return "UPS"
        if _s(r"\bfwf\d{3} usb adapter\b|\blwd-\d+ usb adapter\b|\btenda u\d+ usb adapter\b|\barcher t\du\b|\busb\d{3}wf[i1]\b", low):
            return "Networking"
        if _s(r"\bethernet cable\b|\bnetwork(ing)? cable\b|\bbu?etooth \d\.\d usb usb adapter$", low) and not _s(r"\bhub\b|\bdock\b|\btester\b|\bcrimp|\borgani[sz]er\b|\bclips?\b|\bcoupler\b|\bholder\b", low):
            return "Networking"
        if _s(r"\bcpu fan for\b.*\blga\b", low):
            return "Fans & Cooling"
        if _s(r"\bwood cross\b|\bwooden blank\b", low):
            return "Other"
        if _s(r"\blan adapter\b", low) and not _s(r"\bhub\b|\bdock\b|\bin[- ]1\b", low) or _s(r"\bwi-?fi range extender\b|\b\d-bay nas\b|\bpoe switch\b|\bib-wua\b", low):
            return "Networking"
        if _s(r"\busb-c hub monitor\b|\b(va|ips) ?,.*\bfhd\b.*\b\d{2,3} ?hz\b", low):
            return "Monitor"
        if _s(r"condenser\b", low) and _s(r"\busb\b", low) and _s(r"\bmic", low) and not _s(r"\bphantom\b|\bpower supply\b", low):
            return "Microphone"
        if _s(r"\b(wired|wireless|bluetooth)( usb)? (standard|handheld|laptop-size|ergonomic) (laptop|desktop|gaming) keyboard\b|\bkeycaps wired gaming keyboard\b", low) and not _s(r"\bfolio\b|\bcover\b|^.{0,25}\bkeycaps?\b", low):
            return "Keyboard"
        if _s(r"\bwireless controller for pc\b", low):
            return "Gaming Accessories"
    if cat == "Components" and _s(r"\bsandisk professional \d+ ?gb\b", low):
        return "Pen Drive"
    if cat == "Components" and _s(r"\bdvd ezmaker\b", low):
        return "Gaming Accessories"
    if cat == "Accessories":
        if _s(r"\bsound card\b", low) and _s(r"\busb 7\.1\b", low) and not _s(r"\bcable\b", low):
            return "Components"
        if _s(r"^(\w+ )?\d+ ?(gb|tb) external ssd\b", low):
            return "SSD"
        if _s(r"\bboya by-m3d\b|\b12v converter with \d+w output\b|\bpanel mount smps\b|\bsmps \d+v panel mount\b", low):
            return "Other"
    if cat in ("Fans & Cooling", "Accessories") and _s(r"\bmesh front panel\b.*\bmid-tower( e-atx)?( pc case)?$", low):
        return "PC Case/Chassis"
    if cat == "Fans & Cooling":
        if _s(r"\bfan thinkpad\b|\btuf gaming (f\d{2}|fx\d{3})\b|\bfor dv\d \d{4}\b", low):
            return "Accessories"
        if _s(r"\bcubonic\b|\b(fun|mag)cooler\b|\bmobile (phone )?(gaming )?cool(er|ing)\b|\bred ?magic\b", low):
            return "Gaming Accessories"
        if _s(r"\b(laptop|notebook|notebook/laptop)\b.{0,30}\bcool(er|ing)\b|\bcooling pad\b|\bnotepal\b|\bu pal\b|\blaptop stand\b", low) and not _s(
                r"\bcpu cooler\b.*\btower\b|\btower\b.*\bcpu cooler\b|\bcase fans?\b|\baio\b|\bnot for laptop\b|\bcabinet fans?\b|\bcpu fan for\b.*\blga\b", low):
            return "Accessories"
    if cat == "Games":
        if _s(r"\bcharging station\b", low):
            return "Gaming Accessories"
        if _s(r"\bgaming headphones?\b", low):
            return "Headset"
        if _s(r"\brainbow magic\b|\bwhich will it be\b|\b\d+ gb with fifa$", low):
            return "Other"
    if cat == "Gaming Accessories":
        if _s(r"\bhdmi to vga\b|\bbungee\b|\brazer base station\b|\brazer dock pro\b|\bkeydial\b", low):
            return "Accessories"
        if _s(r"\bavermedia\b.*\b(mini-)?pcie\b|\brgb controller with led strip\b", low):
            return "Components"
        if _s(r"\bpower up bundle\b", low):
            return "Bundles"
        if _s(r"\bt\.flight u\.s\. air ?force edition wired gaming$", low):
            return "Headset"
        if _s(r"\bxbox 360 edition with game and\b|\bportable gaming device for kids\b", low):
            return "Other"
        if _s(r"\bconsole game \||\bgame cd \||\bgiochi per console\b", low):
            return "Games"
        if _s(r"\bgaming headphones?\b", low):
            return "Headset"
        if _s(r"\bone-?hand(ed)?\b.*\bkeyboard\b", low):
            return "Keyboard"
        if _s(r"\bpodcast equipment bundle\b", low):
            return "Microphone"
        if _s(r"\bgaming mouse( \(.*)?$", low):
            return "Mouse"
        if _s(r"\bps5 pro \d ?tb ssd console\b", low):
            return "PlayStation"
        if _s(r"\bsamsung remote controller$|\b(arm|compression) sleeves?\b|\btoiletry bag\b|\btic tac toe\b", low):
            return "Other"
    if cat == "Gaming Chair" and _s(r"\btrone rs1\b|\bracing simulator\b|\bcockpit\b", low):
        return "Gaming Accessories"
    # an office, boss or desk chair that only lists gaming among its uses, and sofas
    if cat == "Gaming Chair" and _s(_AZ_OFFICE_SEAT, low):
        first = re.search(r"\boffice (desk |executive |stool )?chairs?\b|\bdesk chairs?\b|\bexecutive\b|\bboss\b|\bsofa\b|\bfloor chair\b|\bvanity\b", low)
        named = re.search(r"\bgam(ing|er) chairs?\b|\bgaming (&|and|/) ?office chair\b|\bracing\b|\bgaming office chair\b|\bchair-gaming\b|\bgaming/(computer|office)\b", low)
        if not named or (first and first.start() < named.start() and not _s(r"\bracing\b|\bgaming office chair\b|^.{0,12}\bgaming chair\b", low)):
            return "Other"
    if cat == "Gaming Chair" and _s(r"\binflatable\b", low):
        return "Other"
    if cat == "Bundles" and _s(r"\b(backpack|duffel bag) and\b.*\bmouse\b", low) and not _s(r"\bkeyboard\b", low):
        return "Accessories"
    if cat == "Gaming Laptop" and _s(r"\baspire c2\d", low):
        return "Desktop PC"
    if cat == "Desktop PC" and _s(r"\bas15-\d", low):
        return "Gaming Laptop"
    # an HX chip is only ever sold inside a laptop
    if cat == "Processor/CPU" and _s(r"^hp\b.*\bprocessor model: \d{5}hx\b", low):
        return "Gaming Laptop"
    if cat == "Processor/CPU" and _s(r"\bcpu liqu?i?d cooler\b", low):
        return "Fans & Cooling"
    if cat == "HDD":
        if _s(r"\bas350\b", low):
            return "SSD"
        if _s(r"\bhdmi loop-out\b|\(2\.5/3\.5 inch hard drive disk hdd ssd\)", low):
            return "Accessories"
        if _s(r"^ruhza\b.*\(hdd\) \((digital sound|hdmi multi-viewer)\b", low):
            return "Other"
        if _s(r"(?<![\d.])\b0 gb (all in one|desktop|laptop)\b|\b1000 mb\b.*\bcloud storage\b", low):
            return "Other"
    if cat == "Power Supply" and _s(r"\bps-\d{4} 12 watts computer psu\b", low):
        return "Accessories"
    if cat == "Desktop PC" and _s(r"\bteleprompter\b", low):
        return "Gaming Accessories"
    if cat == "HDD" and _s(r"\btransparent\b.*\b2\.5 inch\b", low) and (_s(r"\bssd/hdd\b", low) or not _s(r"\b\d+ ?(tb|gb)\b", low)):
        return "Accessories"
    if cat == "Headset" and _s(r"\bheadphone amplifier\b|\bkitty ears\b", low) and not _s(r"\bkraken kitty\b|\bheadset (with|:)", low):
        return "Accessories"
    if cat == "Keyboard":
        if _s(r"\b4[- ]in[- ]1 mobile gam|\bconvert[eo]r (kit|for smartphone)\b", low):
            return "Gaming Accessories"
        if _s(r"\bfolio\b", low) or (_s(r"\blaptop keyboard\b", low) and len(re.findall(r"\b[a-z]{1,2}\d{3}[a-z]{0,2}\b|\b[a-z]\d{2}-\d{2}\b", low)) >= 4):
            return "Accessories"
        if _s(r"\bbarcode scanner\b", low) and not _s(r"\bkeyboard with\b", low):
            return "Other"
        if _s(r"\bai laptop \|", low):
            return "Gaming Laptop"
        # a keyboard sold with its mouse; a keyboard with a touchpad built in is still one keyboard
        if _s(r"\bkeycaps \d+ qty\b|\b\d+ keys\b.{0,20}\bdouble shot keycaps\b", low):
            return "Accessories"
        # a replacement keyboard for the inside of a laptop: the title is a list of laptop models
        if _s(r"\blaptop keyboard\b", low) and len(re.findall(r"\b\d{4}[a-z]\b|\b[a-z]{1,2}\d{3}(?:-\d{2})?\b", low)) >= 3:
            return "Accessories"
        if _s(r"^ultrazone (x55u|xps \d\d-\d{4})\b", low):
            return "Accessories"
        if _s(r"\bmkwm\d{4}\b|\bwk\d+\+wm\d+\b|\bdevastator (3|iii)\b|\binphic k2\+w1s\b|& ?wireless mouse combo\b|\bkeyboard &(amp;)? mouse\b|\bkeybaord mouse\b|^rapoo set\b"
              r"|\bkeyboard compatible with\b.*\bwith\b.{0,30}\b(optical|gaming) mouse\b", low):
            return "Bundles"
        if _s(_AZ_KB_SET, low) and not _s(r"\bkeycaps?\b|\bswitch(es)? (set|combo)\b|\btouchpad\b|\bstand combo\b", low):
            return "Bundles"
    if cat == "Memory/RAM" and _s(r"\b(tab|galaxy a\d+)\b.*\b\d+ ?gb ram \d+ ?gb rom\b", low):
        return "Other"
    if cat in ("Speakers", "Accessories") and _s(r"\bcar stereo\b", low):
        return "Other"
    if cat == "Microphone":
        if _s(r"\blavalier\b|\blapel\b", low) and not _s(r"\busb\b|\blaptop\b|\b(pc|computer|mac|windows)\b", low) or _s(r"\bteachers?\b|\bmv88\b", low):
            return "Other"
        if _s(r"\bkaroke\b|\bhandheld microphone kit\b|\bshort video\b", low) or (_s(r"\blavalier\b.*\bsmartphones\b|\blapel\b.*\byoutube\b", low) and not _s(r"\b(pc|mac|windows)\b", low)):
            return "Other"
    if cat == "Monitor" and _s(r"\bdrawing pen\b|\bpen display\b", low):
        return "Accessories"
    if cat == "Mouse" and _s(r"\bzowie g-sr\b", low):
        return "Mousepad"
    if cat == "Mouse" and _s(r"\bbungee\b|\bmouse dock\b|\bmouse charging dock\b|\bmouse autoclicker\b|^auto clicker\b|\bmode auto clicker\b", low):
        return "Accessories"
    if cat == "Mouse" and _s(r"\bkeyba?o[a]?rd and mouse\b", low):
        return "Bundles"
    if cat == "Mouse" and _s(r"^.{0,20}\bpowerplay\b", low):
        return "Mousepad"
    if cat == "Headset" and _s(r"\bneobuds\b|\bmarshall motif\b|\bportronics harmonics\b|\btune beam\b|\bintra-auricular\b|\bwi-c\d{3}\b|\btriggr kraken x4\b|\bbassbuds\b|\bedifier w320\b|\bconch theta\b|\bvibe clip\b|\btune 310c\b", low):
        return "Other"
    if cat == "Graphics Card":
        if _s(r"\btiny pc\b|^msi\b.*\bpowered by\b.{0,15}\band rtx\b|\bcore i\d \(\d+ gb\b.*\bwindows 1[01]\b", low):
            return "Desktop PC"
        if _s(r"\bquantum vector\b", low):
            return "Fans & Cooling"
        if _s(r"^compatible for\b.*\bzbook\b.*\bvideo card\b", low):
            return "Accessories"
    if cat == "Motherboard":
        if _s(r"^msi\b.*\bpowered by\b.{0,15}\band [bz]\d{3}\b", low):
            return "Desktop PC"
        if _s(r"\bbga\b.*\bmotherboard for laptop$", low):
            return "Accessories"
    if cat == "Monitor":
        if _s(r"^marshall monitor\b", low):
            return "Headset"
        if _s(r"\blenovo tab\b|\binteractive flat panel\b|\blg (32lm563|43lt340)", low):
            return "Other"
        if _s(r"\blian li\b.*\blcd kit\b", low):
            return "Accessories"
    if cat == "PC Case/Chassis" and _s(r"\badditional i/o kit\b", low):
        return "Accessories"
    if cat == "Memory/RAM" and _s(r"^colorful gt ?\d{3,4}k?\b", low):
        return "Graphics Card"
    if cat == "Memory/RAM" and _s(r"\banti-?virus\b", low):
        return "Other"
    if cat == "Mousepad":
        if _s(r"\bmechanical keyboard\b.*\bdesk mat bundle\b", low):
            return "Keyboard"
        if _s(r"\bwireless mouse matt\b", low):
            return "Mouse"
        if _s(r"\bvalet\b.*\btray\b", low):
            return "Other"
    if cat == "Networking":
        if _s(r"\bqda-|\brail kit\b|\bpedestal case\b", low) or (_s(r"\busb hub\b|\bpower adapter\b", low) and not _s(r"^(?!.{0,25}\bpower adapter\b).*\brouter\b|\bwith power adapter\b", low)):
            return "Accessories"
        if _s(r"\besim to nano sim\b", low):
            return "Other"
        if _s(r"\bbluetooth (audio|music) receiver\b|\baudio transmitter receiver\b|\bbluetooth adapter dongle for car\b|\bwireless receiver bt-", low):
            return "Accessories"
        if _s(r"\b0 gb all in one\b", low):
            return "Other"
        if _s(r"\bsurveillance syste|\ball in one pc's, (desktop|laptop)\b|\bdesktop, all in one pc's", low):
            return "HDD"
        if _s(r"\bgaming mouse$", low):
            return "Mouse"
    if cat == "Nintendo" and _s(r"\bcollector'?s edition\b", low):
        return "Games"
    if cat == "PC Case/Chassis" and _s(r"\b(mb|gb) ram/.*\bhard disk/", low):
        return "Desktop PC"
    if cat == "Pen Drive":
        if _s(r"\bmtoken cryptoid\b|^microsoft windows \d+\b|\b\d+tab usb flash drive\b", low):
            return "Other"
        if _s(r"\bwi-?fi 6 \+ bluetooth\b", low):
            return "Networking"
        if _s(r"\d+ w bluetooth home", low):
            return "Speakers"
    if cat == "Power Supply":
        if _s(r"\(without power supply\)", low):
            return "PC Case/Chassis"
        if _s(r"\b\d channel\b.*\bcamera\b|\bmetal case type power supply\b|\bsingle phase power supply\b", low):
            return "Other"
    if cat == "SSD":
        if _s(r"\bps5\b.*\bdualsense bundle\b", low):
            return "PlayStation"
        if _s(r"\(0 tb\)", low):
            return "Accessories"
        if _s(r"\b(5400|7200) ?rpm ssd$|\bwd\d0purz\b", low):
            return "HDD"
        if _s(r"\bprebuilt desktop pc\b", low):
            return "Desktop PC"
        if _s(r"\bthumb drive\b", low) and not _s(r"\bssd\b.*\bthumb drive\b|\bsolid state\b", low):
            return "Pen Drive"
        if _s(r"\boptane/", low):
            return "Gaming Laptop"
    if cat == "Speakers":
        if _s(r"\binternal\w* speakers?\b|\blaptop internal\w*\b.*\bspeakers?\b|\breplacement (internal|for)\b|\bspeaker with microphone for m a c\b|\bfull range assembly\b"
              r"|\bwireless control pod\b|\bwireless extender\b|\bmaxlapes\b|^\w+ laptop speaker (with|ideapad)\b|\bfor laptop personal computer\b", low):
            return "Accessories"
        if _s(r"\ball-in-one pc\b", low):
            return "Desktop PC"
        if _s(r"\bwebcam\b", low) and not _s(r"\b(for|with) webcams?\b", low):
            return "Webcam"
        if _s(r"\bcapacitive touch\b", low):
            return "Monitor"
        if _s(r"\busb omnidirectional microphone\b", low):
            return "Microphone"
        # a microphone with a small speaker in it (Flipkart ends these 'Microphone'), projectors and TVs
        if _s(r"\bws-?858\b|\bmic(rophone)? speaker\b|^.{0,45}\bmicrophone with\b.*\bspeaker\b|\bhome theater projector\b|\bled smart\b.*\btv\b", low) or (
                _s(r"\bmicrophone$", low) and _s(r"\bkaraoke\b|\bwireless\b|\bbluetooth\b", low)
                and not _s(r"\bconference\b|\bcomputer speakers\b|^(?!.{0,25}\bmicrophone\b).*\bspeakers?\b.*\bwith\b.{0,30}\bmicrophone$", low)):
            return "Other"
    if cat == "Thermal Paste":
        if _s(r"\bcontact sealing frame\b", low):
            return "Accessories"
        if _s(r"\bprocessor cooler$", low):
            return "Fans & Cooling"
        if _s(r"\bthermal paper\b", low) or (_s(r"\bcopper metal sheet\b", low) and not _s(r"\bthermal pad\b|\bheat ?sink\b|\bshim\b", low)):
            return "Other"
    if cat == "UPS":
        if _s(r"\bexpan(sion|ding) board\b", low) and not _s(r"\b\d+ ?va\b", low):
            return "Components"
        if _s(r"\bsolar pcu\b|\bups power supply control board\b", low):
            return "Other"
    if cat == "Webcam":
        if _s(r"\b(built-in|internal) web ?cam(era)?\b|\bwebcam\b.*\breplacement for\b", low):
            return "Accessories"
        if _s(r"\bvideo recorder\b", low):
            return "Other"
    return None


def _amazon_audit(cat, low):
    """The right category for a listing the Amazon-only audit found in the wrong one, or None to leave it where it is."""
    low = low.replace("\ufffd", " ")        # a few titles carry a broken character at the start
    head = low[:70]
    if cat == "Accessories":
        # furniture, gym gear, seat cushions, phone tripods, cameras and earphones are not PC accessories
        if _s(r"\bbean ?bag\b|\bpush[- ]?up (bars?|board|stand)\b|^.{0,30}\bfoot ?rest\b|\bsecurity camera\b|\b(coccyx|tailbone)\b|\bcollar clip mic\b"
              r"|\boffice chair (seat )?(cover|wheels|casters?|cushion)\b|\bseat cushion for office\b|\bgas lift cylinder\b"
              r"|\b(l[- ]shaped computer desk|gaming table|home/office desk)\b|\btripod stand with mobile phone\b", head):
            return "Other"
        if _s(r"\bearphones\b|\brevolving chair\b", low) \
                and not _s(r"\bcase\b|pouch|cover|adapter|splitter|holder|hook|\bmat\b|\bcable\b.{0,30}\bfor\b|\bstand\b.{0,40}\bear", head):
            return "Other"
        # gear for a console or its controllers, but not a cable, hub or charger that only works with one
        if not _s(r"\bcharger cable\b", low):
            if _s(_CONSOLE, low) and ((_s(_CONSOLE_GEAR, low) and not _s(_CONSOLE_PLAIN, low[:100]))
                                      or _s(r"\b(vertical|horizontal|side|desk) stand\b|\bcover plates\b|\bdock station\b|\bcontroller charg(er|ing)\b"
                                            r"|\bcharging port\b.{0,20}\bsocket\b|\bhdd caddy case\b", low[:110])):
                return "Gaming Accessories"
            # controller stands, gaming arm sleeves and sim-racing seats name no console
            if _s(r"\bcontroller (& |and )?(headset )?(holder )?stand\b|\bcontroller and headset holder\b|\bgaming (arm )?sleeves?\b"
                  r"|\bracing seat\b.{0,60}\bsimulator\b|\bdust cover\b.{0,40}\bfor console\b|\bp5 mount\b", low):
                return "Gaming Accessories"
        # real parts and peripherals whose titles mention a case, a stand, a cover or a heatsink
        if _s(r"\b(usb|external)\b.{0,20}\bsound card\b", low):
            return "Components"
        if _s(r"\b(ram|memory) (cooler|cooling|heat ?sink)\b", head):
            return "Fans & Cooling"
        if _s(r"\bflash drive\b|\bpen ?drive\b|\btype[- ]?c otg\b", head) and _s(r"\b\d+ ?gb\b", low) \
                and not _s(r"adapter|reader|\bcase\b|enclosure|cable|\bhub\b", head):
            return "Pen Drive"
        if _s(r"\b(vocal|conference|usb lavalier) microphone\b|\bmicrophone (for )?(pc|computer)\b", head):
            return "Microphone"
        if _s(r"\bnetwork switch\b|\bto rj45 (gigabit )?(ethernet )?network adapter\b", low[:80]):
            return "Networking"
        if _s(r"\b(usb|streaming) webcam\b", low[:85]):
            return "Webcam"
        if _s(r"\bspeakerphone\b|\bstudio monitor speakers\b", head):
            return "Speakers"
        if _s(r"\bwireless gaming mouse with\b", head):
            return "Mouse"
        if _s(r"\bpc case,|\be-atx pc case\b|\bmini-itx pc gaming case\b", low):
            return "PC Case/Chassis"
        if _s(r"\b[bhxz]\d{3}m pro-vdh\b|\bcrosshair x\d{3}e?\b.{0,30}\bboard\b", head):
            return "Motherboard"
        if _s(r"\b\d+ ?va\b.{0,10}\bups battery backup\b", head):
            return "UPS"
        if _s(r"\bsmps \(\d+ ?w\b", head):
            return "Power Supply"
        if _s(r"\bportable nvme ssd\b", head) and not _s(r"\benclosure only\b", low):
            return "SSD"
        if _s(r"\bkids gaming chair\b", head):
            return "Gaming Chair"
    if cat == "Bundles":
        # the owner keeps Bundles for keyboard and mouse sets; a board sold with its processor and RAM is a motherboard
        if _s(r"\bmotherboard\b|\bmboard\b|\b(msi|gigabyte|asus|asrock) [abxhz]\d{3}", low) and not _s(r"\bkeyboard\b.{0,80}\bmouse\b", head):
            return "Desktop PC" if _s(r"\bgraphics? card\b", low) else "Motherboard"
        if _s(r"\bi[3579] \d+th gen desktop processor with\b", head):
            return "Processor/CPU"
        if _s(r"^\W*gaming mouse combo\b", low):
            return "Mouse"
        if _s(r"\bwi-?fi ?(\+|&|and) ?bluetooth\b.{0,8}\badapter\b", head):
            return "Networking"     # "for keyboard, mouse, headset" is what it connects
        if _s(r"\bmouse pad & keyboard cleaning kit\b", low):
            return "Mousepad"
    if cat == "Keyboard":
        # stands, cases, loose switches, keycaps and O-rings for a keyboard
        if _s(r"\bkeyboard (stand|case|carrying|switches \()|\bo-ring\b.{0,40}\bkeyboard\b|\bkey(set|cap)\b.{0,40}\b(keycaps|upgrade set)\b"
              r"|\bcarrying case travel storage bag\b", low):
            return "Accessories"
        if _s(r"\bcontroller keyboard for\b|\bmini controller for xbox\b", low):
            return "Gaming Accessories"     # a chatpad that clips to a console controller
        # a keyboard sold with a mouse; a keyboard with its own touchpad or a converter for both is not a set
        if _s(r"\bmouse\b(?! ?(pad|mat|control|function))", low) and _s(r"\bkeyboard\b|\bgaming combo\b", low) \
                and _s(r"\bcombo\b|\bset\b|\bbundle\b|\bkeyboard (and|&|\+|with) .{0,40}\bmouse\b", low) \
                and not _s(r"\btouchpad\b|\bmouse conver", low):
            return "Bundles"
    # a keyboard and mouse set that the general rules read as a mouse, and a pack of mice read as a keyboard
    if cat == "Mouse" and _s(r"\bcombo mouse and\b.{0,40}\bkeyboard\b", low):
        return "Bundles"
    if cat == "Keyboard" and _s(r"\bmouse combo pack of \d\b", low) and not _s(r"\bkeyboard\b", low[:60]):
        return "Mouse"
    if cat == "Gaming Chair":
        if _s(r"\bhaptic\b.{0,30}\bcushion\b", low):
            return "Gaming Accessories"
        # office, study, executive, visitor and floor chairs
        if not _s(_CHAIR_GAMING, low):
            return "Other"
        # a chair that only lists gaming among its uses ("for Work/Study/Gaming"), and inflatable or lounge seats.
        # A real gaming chair says so as a phrase ("gaming chair", "office & gaming chair", "racing") or by its brand.
        if not _s(_CHAIR_PHRASE, low) and _s(_CHAIR_USES, low):
            return "Other"
        # lounge furniture sold as a gaming chair: couches, sleeper beds, lazy loungers and inflatable seats.
        # Floor rockers and folding gaming floor chairs stay.
        if _s(r"\bcouch\b|\bsleeper bed\b|\blazy (lounger?|chair|sofa)\b|\binflatable\b", low):
            return "Other"
    if cat == "Components":
        # beauty, furniture, cameras, lamps, glasses and books
        if _s(r"\bhair clip\b|\bblotting paper\b|\bsunscreen\b|\bfurniture\b|\bcat scratcher\b|\b(computer|driving) glasses\b|\bcctv\b|\bdigital camera\b"
              r"|\bdesk lamp\b|\brecliner\b|\bbackrest chair\b|\bclock insert\b|\bcollar mic\b|\bdocument tray\b|\bvirtual pet\b|\bmemoir\b"
              r"|\(\d(st|nd|rd|th) edition\)|\([^)]*\b(technology|series|book \d+)\)\s*$", low):
            return "Other"
        if _s(r"\busb-stick\b|\bjump ?drive\b|\bphoto stick\b", low) and _s(r"\d ?gb\b", low):
            return "Pen Drive"
        if _s(_CONSOLE, low) and _s(r"\bskin\b|\bscreen protector\b", low) or _s(r"\bhori\b.{0,20}\bwheel\b", low):
            return "Gaming Accessories"
        if _s(r"\bswitch \(code in box\)", low):
            return "Games"
        if _s(r"^\W*mother board\b", low):
            return "Motherboard"
        if _s(r"^\W*obsbot (tiny|meet)\b", low):
            return "Webcam"
        if _s(r"^\W*alfa network awus", low):
            return "Networking"
    if cat == "Desktop PC":
        # a board and processor kit for a desktop is not a desktop
        if _s(r"\bmotherboard (\+|combo)|\bwith [a-z]\d{2,3} motherboard\b", low) and not _s(r"monitor|cabinet|tower|windows 1\d pro", low):
            return "Motherboard"
        if _s(r"\bultrastar\b|\binternal hard drive\b", low):
            return "HDD"
        if _s(r"\bsata power cable\b", head):
            return "Accessories"
        if _s(r"\bconference system camera\b", head):
            return "Webcam"
        if _s(r"\bl-shaped desk\b", head):
            return "Other"
        if _s(r"\bdesktop processor \|.*\btray\b", low):
            return "Processor/CPU"
    if cat == "Fans & Cooling":
        if _s(_CONSOLE, low) and _s(r"\b(vertical|charging) stand\b", low):
            return "Gaming Accessories"
        # a PC fan runs on 12 V or 5 V: mains, duct, cabin, engine and industrial fans are not for a PC. Noctua's 12 V "Industrial PPC" is.
        if _s(r"\b(220|230|240) ?v(olts?)?\b|\b220/240vac\b|\bduct ventilation\b|\bexhaust/ventilation\b|\bventilation fan\b|\bcabin fan\b|\bmini fan\b"
              r"|\bengine cooling\b|\bfan blade\b|\bindustrial\b(?! ppc)|\brexnord\b", low) \
                and not _s(r"\b(5|12) ?v\b|\bpower supply\b|\bcpu cooler\b", low):
            return "Other"
        # cards, chips, cases and a drive that only mention their fans or cooling
        if _s(r"\brtx\W{0,3} ?\d{4}\b|\bgt ?\d{3}\b", head) and _s(r"\d ?gb|\dgd[345]", head):
            return "Graphics Card"
        if _s(r"\bcore i[3579][- ]\d{4}\w?\b.{0,40}\bwith (cpu|cooling) fan\b", low):
            return "Processor/CPU"
        if _s(r"\brack network cabinet\b", head):
            return "Networking"
        if _s(r"\batx pc cabinet\b|\bview \d+ tg\b|\btempered glass, water cooling support\b", low):
            return "PC Case/Chassis"
        if _s(r"\b\d+ ?tb m\.2\b.{0,30}\bssd\b", low):
            return "SSD"
        if _s(r"^\W*desktop pc power supply unit\b", low):
            return "Power Supply"
    if cat == "Games":
        if _s(r"\binternal hdd\b|\bhard disk drive\b", low):
            return "HDD"        # a spare drive for an Xbox 360
        if _s(r"\bwheel converter\b|\bps5 dualsense\b|\bfaceplates\b|\bsuitcase\b", low):
            return "Gaming Accessories"
        if _s(r"^\W*nintendo game & watch\b", low):
            return "Nintendo"
        if _s(r"\bdevice wall mount\b", low):
            return "Accessories"
    if cat == "Gaming Accessories":
        # memberships and shop codes, not a controller that "works with Game Pass"
        if _s(r"^.{0,15}\bgame pass\b|^.{0,15}\be-?shop\b|\bswitch online\b.{0,30}\bmembership\b", low):
            return "Games"
        if _s(r"\bliquid metal\b", head) and _s(r"thermal interface|w/m", low):
            return "Thermal Paste"
        if _s(r"\bm\.2\b.{0,40}\b(ssd|solid state drive)\b", low) and _s(r"\b\d+ ?[gt]b\b", head):
            return "SSD"
        if _s(r"\b(dynamic|podcast) microphone for\b", head):
            return "Microphone"
        if _s(r"^.{0,30}\bheadset with microphone\b", low):
            return "Headset"
        if _s(r"\bvideo game chairs\b", head):
            return "Gaming Chair"
        if _s(r"\bhdmi console\b|\bwith r36s gaming console\b|\bmang ?mi\b", low):
            return "Other"      # knock-off consoles
    if cat == "Networking":
        if _s(r"\bcollar mike\b", low):
            return "Other"
        if _s(r"^\W*desktop computer\b", low):
            return "Desktop PC"
        if _s(r"\bspeakerphone\b", head):
            return "Speakers"
    # "UPS" inside another word: warm-ups, sit-ups, dress ups
    if cat == "UPS" and _s(r"\b(warm|sit|push|touch|dress|hang|ball)[- ]ups\b|\bups wind ball\b|\babdominal\b|\bfurniture repair\b|\bled bulb with\b", low):
        return "Other"
    if cat == "Headset":
        if _s(r"\bheadphones? eye mask\b|\benamel pin\b|^\W*user's guide\b", low):
            return "Other"
        if _s(r"\bear ?pads? replacement\b|\breplaces microphone\b|\bheadphone splitter\b", head):
            return "Accessories"
        if _s(r"\bhead strap\b.{0,40}\bcase\b|\bheadset & dual controller stand\b", head):
            return "Gaming Accessories"
        if _s(r"\bgraphics card gt", head):
            return "Graphics Card"
        if _s(r"\busb flash drive\b", head):
            return "Pen Drive"
        if _s(r"^\W*epos expand \d+t?\b|\blaptop speaker\b", head):
            return "Speakers"
        if _s(r"\b4k usb webcam\b", head):
            return "Webcam"
    if cat == "HDD" and _s(r"\bdesktop computer\b.{0,60}\bi[3579]\b", head):
        return "Desktop PC"
    if cat == "Graphics Card" and _s(r"^\W*gaming desktop pc\b|\bveriton desktop\b", head):
        return "Desktop PC"
    if cat == "Gaming Laptop" and _s(r"\bgpu video card\b", low):
        return "Graphics Card"
    if cat == "Memory/RAM":
        # an adapter that puts laptop RAM in a desktop slot
        if _s(r"\bto desktop\b.{0,40}\badapter\b|\bram adapter\b|\bmemory (ram )?converter\b|\badapter card\b", low):
            return "Accessories"
        if _s(r"\bsolid state drive\b|\binternal ssd\b", low):
            return "SSD"
        if _s(r"^\W*raspberry pi\b", low):
            return "Components"
        if _s(r"\bthin client\b", head):
            return "Desktop PC"
        if _s(r"^\W*graphics card\b|\btesla [a-z]\d+\b.{0,60}\bgraphic", low):
            return "Graphics Card"
        if _s(r"^\W*gigabyte h ?\d{3} ?m", low):
            return "Motherboard"
    if cat == "Microphone":
        # karaoke mics with a speaker inside, and clip-on or wireless mics sold for phones and vlogging, real brands included
        if _s(r"\bkaraoke\b", low) and _s(r"\bwith speaker\b", low):
            return "Other"
        if _s(r"\blavalier\b|\blapel\b|\bcollar\b|\bclip[- ]?on\b|\bclip mic\b|\btie mic|\bwireless (microphone|mic|mike|lavalier)\b", low) \
                and _s(_PHONE_USE, low) and not _s(_MIC_KEEP, low):
            return "Other"
        # a mic for a camera, a CCTV recorder or a stage radio, and a telephone handset
        if _s(r"\bon-camera\b.{0,30}\bwired\b|\bphone handset\b|\bseries recorders\b|\bvhf wireless mic\b", low):
            return "Other"
        if _s(r"\bpop filter by\b|\bmic replacement\b|\bphantom power supply for\b", head):
            return "Accessories"
        if _s(r"\busb (external )?sound card\b", low[:90]) and not _s(r"condenser|\b(mic|microphone)\b.{0,40}\bsound card\b", low):
            return "Components"
        if _s(r"\bgaming headset\b", low[:80]):
            return "Headset"
        if _s(r"\bprocessor desktop\b", head):
            return "Desktop PC"
        if _s(r"\bstreaming camera\b", low):
            return "Webcam"
    if cat == "Monitor":
        # a cooler with a screen, studio monitors (speakers), whole PCs sold with a monitor, webcams "for a monitor"
        if _s(r"\bcpu (water |aio )?cool(er|ing)\b|\bdesktop cooling system\b", low[:90]):
            return "Fans & Cooling"
        if _s(r"\bstudio monitors?\b.{0,60}\b(tweeter|woofer|class d)\b|\b(woofer|multimedia) monitors\b", low):
            return "Speakers"
        if _s(r"^\W*desktop set\b|\baio, intel\b", low):
            return "Desktop PC"
        if _s(r"^.{0,15}\bwebcam (computer )?camera\b|\bcamera for computer monitor\b", low):
            return "Webcam"
        if _s(r"\bportable gaming station\b", low):
            return "Gaming Accessories"
    if cat == "Motherboard":
        # RAM, a case, a processor, a soundbar and a toy board that only mention a motherboard
        if _s(r"\b\d+ ?gb ddr\d \d+ ?mhz desktop ram\b|\bdesktop gaming memory\b", low):
            return "Memory/RAM"
        if _s(r"\brc car\b", head):
            return "Other"
        if _s(r"\bcomputer case\b", head):
            return "PC Case/Chassis"
        if _s(r"^\W*core i[3579] \d+th generation processor,", low):
            return "Processor/CPU"
        if _s(r"\bsubwoofer\b", low):
            return "Speakers"
        if _s(r"^\W*laptop motherboard\b", low):
            return "Accessories"
    if cat == "Mouse":
        if _s(r"\b(rat|rodent|mouse) trap\b|\blearner laptop\b", low):
            return "Other"
        if _s(r"\bmouse (micro switch|skates|feet|wrist rest|jiggler)\b|\bcase cover for\b", head):
            return "Accessories"
        if _s(r"\bcontroller compatible with ps5\b", head):
            return "Gaming Accessories"
    if cat == "Mousepad":
        if _s(r"\bbattle mat\b", head):
            return "Other"
        if _s(r"\blaptop skin\b", head) or (_s(r"\bmouse wrist rest\b", head) and not _s(r"mouse ?pad", low)):
            return "Accessories"
    if cat == "PC Case/Chassis":
        # "cabinet" the cupboard: locks, lights, desks and wooden stands
        if _s(r"\b(child|baby) safety\b|\bcabinet lights\b|\bstudy desk\b|\bwooden cpu cabinet\b|\bstorage cabinet\b|\bcleaning brush\b", head):
            return "Other"
        if _s(r"\bblower fan system\b", head):
            return "Fans & Cooling"
        if _s(r"^.{0,12}\bmotherboard compatible with\b", low):
            return "Motherboard"
    if cat == "Pen Drive":
        # voice recorders and spy cameras shaped like a pen drive, and sticks that sell an operating system
        if _s(r"\bvoice recorder\b|\bmini camera\b|\bbootable\b", head):
            return "Other"
        if _s(r"\borgani[sz]er (case|bag)\b", head):
            return "Accessories"
    if cat == "Power Supply":
        # bench, LED-strip, CCTV and industrial supplies do not fit a PC. "DC to DC SMPS" is a PC unit's design.
        if _s(r"\bvac to\b|\bmean ?well\b|\bvariable dc\b|\bindustrial\b|(?<!to )\bdc smps power supply\b|\bsmps (adapter|module)\b|\bcp ?plus\b"
              r"|\bstrip and module\b|\b(24|36|48) ?v \d+ ?a\b", low):
            return "Other"
        if _s(r"\btester?\b|\bmale to atx\b", low):
            return "Accessories"
    if cat == "Processor/CPU":
        if _s(r"\brog xbox ally\b", head):
            return "Desktop PC"     # a handheld gaming PC
        if _s(r"\b[bxz]\d{3}-[a-z] gaming wifi\b|\bprocessor motherboard\b", low):
            return "Motherboard"
    if cat == "Speakers":
        # bare drivers for DIY projects, car speakers and phone parts
        if _s(r"\d ?(ohms?|\u03c9)(?![a-z])|\bcoaxial car speaker\b|\bwoofer\b.{0,12}\bcar speaker\b|\bspeaker mesh\b", low) \
                and _s(r"\bdiy\b|\bpcs\b|\bwoofer\b|\binch\b|\bcar speaker\b|\bspeaker mesh\b|\brms\b", low):
            return "Other"
        if _s(r"\bspeaker stand\b|\bbanana(/speaker)? plugs\b|\bwireless usb extender\b", head):
            return "Accessories"
        if _s(r"\bcabinet cooling fan\b", head):
            return "Fans & Cooling"
        if _s(r"\bps4 controller\b", head):
            return "Gaming Accessories"
        if _s(r"^.{0,15}\bdynamic microphone\b", low):
            return "Microphone"
        if _s(r"\bvideo conferencing system\b|\bhd camera and speaker\b", head):
            return "Webcam"
    if cat == "SSD":
        if _s(r"\bssd conver?tor\b|\bextended transfer\b|\bssd to m2\b|\bto pcie x16 adapter\b|\bmsata ssd card\b", low):
            return "Accessories"
        if _s(r"^\W*asus [vs]\d{3} ?\(", low):
            return "Desktop PC"
    if cat == "Thermal Paste":
        # grease for 3D printers, plumbing, soldering and LED bulbs
        if _s(r"\b3d printers?\b|\bbambu\b|\bsealant for plumbing\b|\bsoldering\b|\bmcpcb led\b", low):
            return "Other"
        if _s(r"\bpaste guard\b|\bremover kits?\b|\bcleaning kit\b", head):
            return "Accessories"
        if _s(r"\bcpu (cooling )?fan with\b", head):
            return "Fans & Cooling"
    # worn, body and home-security cameras are not webcams
    if cat == "Webcam" and _s(r"\bcamcorder\b|\bbody cam\w*\b|\bwireless network camera\b|\bloop recording\b|\baction (built in )?camera\b", low):
        return "Other"
    return None


def type_of(title):
    """The site category for a listing title, or "Other" when it is not a PC product."""
    cat = _rules_console(title, _type_of(title))
    low = str(title).lower()
    if cat in _VR_FROM and (_VR_HEADSET if cat == "Headset" else _VR).search(low):
        gear = _VR_SPARE.search(low)
        if gear and not _VR_WITH.search(low[:gear.start()]) and not re.search(r"^.{0,40}\bvr (headset|box|glasses)\b", low):
            return "Gaming Accessories"
        return "VR Headset" if _VR_REAL.search(low) else "Other"
    # 13 December 2026: the owner dropped earbuds, TWS, neckbands and in-ear earphones from Headsets, SD/microSD/CF cards
    # from Pen drives (card readers stay) and karaoke mics from Microphones (USB, XLR and condenser mics stay)
    # 2 January 2027: the gaming-brand exception is gone (HyperX Cloud Earbuds, Logitech G333, ROG Cetra and Razer
    # Hammerhead are earphones too). "In-ear monitoring" is a feature of a headset, not an earphone.
    if cat == "Headset" and re.search(r"\b(ear ?buds?|buds|tws|true wireless|truly wireless|neckband|airdopes|air ?pods|ear ?pods"
                                      r"|ear ?phones?|in[- ]ear(?! monitoring)|iems?|linkbuds|hammerhead|rog cetra)\b|^\W*nothing ear\b", low) \
            and not re.search(r"\bover[- ]?(the[- ])?ear|\bon[- ]?(the[- ])?ear\b|\bheadband\b", low):
        return "Other"
    if cat == "Headset" and re.search(r"ancbuds|budstws", low):
        return "Other"      # TECHSCOPE writes its earbuds as one word: "ANCBUDSTWSFH"
    # 2 January 2027: earbuds whose titles dodge the words above: "EARPHONES_TYPE_C", "earohone", "Earburds"
    if cat == "Headset" and re.search(r"earphones?_|_earphones?|earohone|earphoner\b|earburds", low):
        return "Other"
    # --- 2 January 2027, recheck of every category after the audit: what was still at the cheap end ---
    # Flipkart ends a speaker's title with its type; "for PC Laptop" earlier in the title must not make it a laptop
    if cat == "Gaming Laptop" and re.search(r"\d ?w bluetooth [a-z/ -]{0,24}(home theatre|soundbar|speaker)s?\s*$", low):
        return "Speakers"
    # a phone collar mic that mentions Bluetooth is not a headset
    if cat == "Headset" and re.search(r"\b(collar|lavalier|lapel) (mic|microphone)\b", low[:70]) \
            and not re.search(r"head(set|phone)|ear(phone|bud)|neckband", low):
        return "Other"
    # an adapter that lists "Mouse, Keyboard, Printers" as what it connects
    if cat == "Keyboard" and re.search(r"\busb adapter\s*$", low) and not re.search(r"\bkeyboards?\b", low[:45]):
        return "Accessories"
    if cat == "Microphone" and re.search(r"\bguitar audio interface\b.*\badapter\b", low):
        return "Accessories"
    # an audio cable that Flipkart files under microphones
    if cat == "Microphone" and re.search(r"\b(aux|audio) adapter cable\b|\bjack aux\b", low[:70]):
        return "Accessories"
    # "offline mode" Steam downloads are shared accounts, not game keys; a plain download code is a game
    if cat == "Components" and re.search(r"\bdigital download\b", low):
        return "Other" if re.search(r"\boffline\b", low) else "Games"
    # short titles with no type word, which the catch-all kept as Components
    if cat == "Components":
        if re.search(r"\barc [ab]\d{3}\b", low):
            return "Graphics Card"
        if re.search(r"^\W*lian li o11 dynamic\b", low):
            return "PC Case/Chassis"
        if re.search(r"^\W*logitech m\d{3}\b", low):
            return "Mouse"
        if re.search(r"^\W*sony inzone h\d\b", low):
            return "Headset"
        if re.search(r"^\W*sandisk e\d\d \d+ ?[gt]b portable drive\b", low):
            return "SSD"
        if re.search(r"\(\d{4}x\d{4}\).*\b\d{2,3} ?hz\b", low):
            return "Monitor"
        if re.search(r"^\W*sony\b.*\bbundle 825 gb with\b", low):
            return "PlayStation"
        if re.search(r"\blavalier (mike|mic)\b|^\W*image processing using\b", low):
            return "Other"
    # a car or battery inverter is not a PC power supply
    if cat == "Power Supply" and re.search(r"\bdc to ac\b|\b(car|power|solar) inverter\b", low[:70]):
        return "Other"
    # --- 2 January 2027, second round: four groups the owner decided (tests/test_misfiled_categories.py) ---
    # keycap sets, loose switch packs, lube and keyboard tools are accessories. A keyboard that lists its keycaps or
    # switches still says "keyboard" on its own, outside phrases like "for mechanical keyboards" or "keyboard cable".
    if cat == "Keyboard" and _KEY_PART.search(low) and not re.search(r"\bkeyboards?\b", _KEY_FOR.sub(" ", low)) \
            and not re.search(r"\b(combo|mouse|\d{2,3} ?keys? (rgb|wired|wireless|mechanical|gaming))\b", low):
        return "Accessories"
    # audio mixers and mic interfaces are streaming gear, not microphones or PC parts
    if cat in ("Microphone", "Components") and re.search(r"\b(audio|streaming|dsp|sound) (mixer|interface|matrix)\b|\bmic interface\b"
                                                         r"|^\W*elgato wave xlr\b", low) \
            and not re.search(r"\b(microphone|mic) (kit|set|with|for)\b|condenser|karaoke", low):
        return "Gaming Accessories"
    if cat == "Components":
        # software keys, furniture, classroom and signage screens, smart glasses and blank discs are not PC parts
        if re.search(r"anti-?virus|\b(internet|total|plus) security\b|\blicen[sc]e via email\b|\bemail delivery\b|^\W*microsoft ?(windows|win|office|visio"
                     r"|project|365)\b|\bgaming desk\b|\binteractive flat panel\b|\bkiosk\b|\bwireless (presentation|conferencing) system\b"
                     r"|^\W*benq board\b|\b(smart|gaming) glasses\b|\bblank (cd|dvd)\b", low):
            return "Other"
        # presenters, drawing tablets and display adapters are accessories. Wacom and XP-Pen sell only pen tablets, pen
        # displays and their pens; j5create sells only adapters, docks and wireless display dongles.
        if re.search(r"\bpresentation remote\b|\blaser (professional )?presenter\b|^\W*(wacom|xp[- ]?pen)\b", low) \
                or (re.search(r"^\W*j5create\b", low) and not re.search(r"capture|meeting|webcam|camera", low)):
            return "Accessories"
        # gamepads, racing rigs and Elgato's camera arms and prompters are gaming and streaming gear
        if re.search(r"\bwired gaming pad\b|\bracing (experience )?simulator\b|\brace-driving seat\b|\bmasterhub\b"
                     r"|^\W*elgato\b.{0,30}\b(arm|clamp|promp?ter)\b", low):
            return "Gaming Accessories"
    # wireless clip-on mics for phones (the K8, K9 and K35 kind, sold for "mobile", "Type-C", "YouTube", "vlogging") are
    # phone accessories. Lavalier mics from audio and camera brands, and anything USB, XLR, condenser, studio, handheld or
    # for a PC, stay.
    if cat == "Microphone" and _PHONE_MIC.search(low) and not _MIC_BRAND.search(low) and not _MIC_PC.search(low):
        return "Other"
    # NZXT's H-series (H500, H510i) are cases, and i2cart's mouse + shortcut mousepad combos are sold as mice
    if re.search(r"^\W*nzxt h\d{3}[a-z]?\b", low) and cat in ("Motherboard", "Components", "Other components"):
        return "PC Case/Chassis"
    if re.search(r"\bmouse and keyboard shortcut mouse ?pad combo\b", low):
        return "Mouse"
    if cat == "PC Case/Chassis" and re.search(r"\b(?:panel|screen|display|lcd|riser|bracket|mount) kits? for\b", low):
        return "Accessories"    # "LCD Panel Kit for Ceres 500" fits a case; it is not one
    if cat == "Pen Drive" and re.search(r"\b(micro ?sd\w*|sd ?card|sdxc|sdhc|memory card|cf ?express|compact ?flash)\b", low) \
            and not re.search(r"pen ?drive|flash drive|card reader|\breader\b|solid state|\bssd\b", low):
        return "Other"
    if cat == "Microphone" and "karaoke" in low and not re.search(r"\busb\b|\bxlr\b|condenser|podcast|stream", low):
        return "Other"
    # A bare brand ("ZORBES", "Case Club") lands in the catch-all; it says nothing about what the product is.
    if cat == "Components" and len(re.findall(r"[a-z0-9]+", str(title).lower())) < 3:
        return "Other"
    # --- 2 January 2027: audit of Amazon-only listings --- (rules in _amazon_audit, tests in tests/test_misfiled_categories.py)
    cat = _amazon_audit(cat, low) or cat
    cat = _leftovers(cat, low) or cat
    cat = _az(cat, low) or cat
    # books about computers are not computers
    if re.search(r"comprehensive guide|\bpaperback\b|\bhardcover\b|\bkindle edition\b|\bebook\b|\bhandbook\b", str(title), re.I):
        return "Other"
    return cat


# Flipkart lists toys and gadgets with a made-up spec ending: "... 5.4 GHz sTR4 2 Core Processor Designed for Mobile" or
# "... AM1Socket ATX AMD 320 Chipset DDR2 Motherboard for Mobile". The ending says nothing; the start says what it is.
_FK_CPU = re.compile(r"\d+(\.\d+)? ghz \S+ \d+ core processor designed for (desktop|mobile|server|workstation|laptop)", A)
# Flipkart's RAM title: "<name> DDR3 2 GB (Dual Channel) Laptop|PC|Server ...". Sellers put VR viewers there too.
_FK_RAM = re.compile(r"\s+ddr\d\w*\s+[\d.]+\s*gb\s+(?:\((?:single|dual|quad) channel\)\s+)?(?:pc|laptop|server|desktop|mac)\b", A)
_FK_BOARD = re.compile(r"\S*socket (e-?atx |micro ?atx |mini ?itx |atx )?(amd |intel )?\S+ chipset ddr\d motherboard for (mobile|desktop|server)", A)
_COOLING_FAN = r"(cooling|cabinet|pwm|cpu|case|exhaust|motherboard|laptop|replacement) (cooling )?fan\b|\bfan cpu\b|\bcooling pad\b|laptop cooler\b|card cooler\b"
_TOWER = r"\b(mid|full|mini|micro)[- ]?tower\b|\batx (mid )?(tower|case|cabinet)|\bcabinet with\b|\bcase with\b|\bchassis\b|aquarium|\b\d fans?\b.{0,20}(included|pre-?installed)"


# Laptop lines that store titles name without saying "laptop": "ASUS ProArt P16 OLED, Ryzen AI 9 HX 370, RTX 5080".
_LAPTOP_LINE = re.compile(r"^.{0,40}\b(proart p\d{2}|proart px\d{2}|zenbook|vivobook|ideapad|thinkpad|thinkbook|legion (pro |slim )?[579]i?\b"
                          r"|\bloq\b|predator helios|rog (zephyrus|flow|strix (g|scar)\s?\d{2})|tuf (gaming )?[af]\d{2}|\bvictus\b|inspiron \d{2}"
                          r"|galaxy book|macbook|\bkatana\b|\bcyborg\b|stealth \d{2}|\braider\b|crosshair \d{2}|prestige \d{2}|\bzbook\b"
                          r"|probook|elitebook|omnibook|\bspectre\b|chromebook)")


def _first(rx, s):
    m = _c(rx, 0).search(s)
    return m.start() if m else -1


_BRAND_WORDS = re.compile(r"cooler master|cooler\s?master", re.I)


_BUNDLE_NOT = (r"\b(gaming|desktop|office) pc\b|\bdesktop computer\b|\bworkstation\b|\bcomplete setup\b|\bmonitor\b|\bcabinet\b"
               r"|\bsmps\b|\brtx\b|\bgtx\b|\bradeon\b|\brx ?\d{3,4}\b|\blaptops?\b|\bnuc\b|\bbarebone\b|\bm365\b|\binch\b|\bfhd\b"
               r"|\bwuxga\b|\bscreen\b|\bmodern 1[45]\b")
_BUNDLE_PARTS = (r"\bkeyboard\b(?! shortcut)", r"\bmouse\b(?! ?pad\b| mat\b)", r"\bheadset\b|\bheadphones?\b",
                 r"\bmouse ?pad\b|\bmouse mat\b", r"\busb hub\b|\b\d-?port (usb )?(3\.0 )?hub\b|\botg\b", r"\bbackpack\b|\bduffel bag\b")


def _bundle(t):
    """Bundles (added 13 December 2026): a CPU sold with a motherboard (RAM, fan or SSD often thrown in), or a set of three or
    more different peripherals. Built PCs, laptops and keyboard+mouse pairs are not bundles."""
    if _s(r"\b(gaming|desktop|office) pc\b|\bdesktop computer\b|\bcomplete setup\b|\bmonitor\b|\bcabinet\b", t):
        return False
    if not _s(_BUNDLE_NOT, re.sub(r"motherboard for (laptop|desktop|mobile|server)", "", t)) and not _LAPTOP_LINE.search(t) \
            and not _s(r"\bsupports?\b.{0,20}\b(i[3579]|core|ryzen|processors?)\b", t) \
            and _s(r"\b(combo|comboset|kit|bundle)\b|(?<!\d)\+|\+(?!\d)", t) \
            and _s(r"\b(processor|proccesser|core ?i[3579]|i[3579]|i[3579][- ]?\d{3,5}\w*|ryzen ?[3579]?|pentium|celeron|xeon|core duo)\b", t) \
            and _s(r"\b(motherboard|mother board|motherbord|mboard|mobo|[hbzx]\d{2,3}m?\w{0,4})\b", t):
        return True
    parts = [i for i, p in enumerate(_BUNDLE_PARTS) if _s(p, t)]
    if _s(r"\b(combo|comboset|bundle|kit)\b|\bset of \d\b|\b\d ?-?in ?-?1\b", t) and (
            len(parts) >= 3 or (len(parts) == 2 and _s(r"\bbundle\b", t) and parts != [0, 1])):
        return True
    return bool(_s(r"\b(backpack|duffel bag)\b.{0,10}\band\b.{0,60}\bmouse\b", t))

# --- 2 January 2027: knock-off retro consoles. The owner's check of the live site found about half of Gaming Accessories
# was no-name plug-and-play boxes and handhelds with thousands of copied games built in ("SUP 400 in 1", GS5 Pro, M8/M15/M22
# game sticks, R36S, X7M, 8-bit TV consoles). They are not PC parts and not real consoles, so they are dropped.
# _KNOCK_SURE is wording only those boxes use; _KNOCK_LOOSE is plain console wording, trusted only when no real maker is named.
_KNOCK_SURE = (r"\bgs5\b|gs5 ?pro|gspro5|\br36(s|xs?|h)?\b|\br36 ?(max|ultra|pro|plus)\b|\br35xs?\b|\bx7m\b|\brg3566\b|\bgames? ?stick\b|games?stick"
               r"|\bgamevision\b|\b(4k|hd|hdmi|tv|retro)\b.{0,30}\bgamings? ?s?stick\b|retrogaming|\bemulators?\b|\b\d{2,}\+? ?simulators?\b"
               r"|\bbrick game\b|\bpop station\b|\btv video gam"
               r"|\bretro (video |classic |handheld |portable |tv |4k |hd |hdmi |mini |arcade |old |new |super )*(games?|gaming|console|handheld|gamebox|gamepad)\b"
               r"|\b(in-?built|inbuilt|built-?in|builtin|pre-?loaded|pre-?installed|preinstall\w*) (\d+\+? )?(video |retro |classic |tv |different |hd )*games?\b"
               r"|\b\d{3,6}(,\d{3})?\+? ?(k ?\+ ?)?(video |retro |classic |preloaded |built-?in |inbuilt |preinstall\w* |hd |free )*games?\b"
               r"|\bsup\b.{0,40}\bgame|\bgame\b.{0,30}\bsup\b")
_KNOCK_COUNT = r"\b\d{3,6} ?-?in ?-?1\b|\d{3,4}1n1\b|\b\d{3,6} in one\b|\b(8|16|32) ?-?bit\b"      # "400 in 1", "9991n1", "8 bit": with a game word
_KNOCK_LOOSE = (r"\b(handheld|video|tv|wireless|4k|mini|pvp|psp) (gaming|game|video game|video gaming) (console|box|player)\b|\b(game|gaming) ?box\b"
                r"|\bvideo ?game (console|stick|box)\b|\bvideio game\b|\bgam(e|ing) console\W*$|\bhandheld gaming console\b|\bgame console\b"
                r"|\bgaming console\b.{0,20}\b(for kids|with (dual|two|2) )|\bgamezone\b|\b(tv|play|4k) console\b|\bconsole bundle\b"
                r"|\bvideo game\b.{0,30}\b(kids|edition)\b|\bgame player\b"
                r"|\b(\d+(\.\d+)?|na|games?) ?[gm]b with\b.{0,80}\b(mario|contra|tekken|games?|yes|multiple|racing|controllers?|plus|castlevania)\b"
                r"|\b(game|gaming|console)\b.{0,60}\b\d+ [gm]b with\b")
# gear and look-alikes that share the words: cases and screen guards for the handhelds, capture cards, wheels, board games, discs
_KNOCK_NOT = (r"screen (guard|protector)|tempered|protective|\b(carry(ing)?|travel|storage|hard|silicone) (case|bag|pouch)\b|\bcover\b|\bcase for\b"
              r"|charging (dock|station|stand)|\bboard game\b|\bgame (cd|disc)\b|keyboard|\bmouse\b|capture|steering|\bwheel\b|\bhotas\b|flight"
              r"|\bmonitor\b|projector")
_KNOCK_NOT_LOOSE = r"headset|headphone|earphone|\bcable\b|adapter|cabinet|pen ?drive|(flash|otg|hard) (disk )?drive|\bssd\b|pedal|\busb hub\b|chair"
# real consoles, handheld gaming PCs and the makers of real controllers
_KNOCK_REAL_LEAD = (r"^\W*(sony|microsoft|nintendo|valve|asus|lenovo|msi)\b|nintendo switch|\bswitch ?(2|lite|oled)\b|steam ?(deck|machine)|\bally\b"
                    r"|legion go|\bclaw\b|nex playground|thrustmaster|cosmic ?byte|rapoo|8bitdo")
_KNOCK_REAL = (r"nintendo|\bswitch ?(2|lite|oled)\b|\bxbox\b|playstation|\bps ?[345]\b|dualsense|dualshock|joy-?con|steam ?(deck|machine)|\bvalve\b"
               r"|\bally\b|legion go|\bclaw\b|nex playground|\bmeta\b|\bquest\b|\bsony\b|microsoft|thrustmaster|logitech|\brazer\b|cosmic ?byte"
               r"|rapoo|electro wolf|evofox|redgear|ant esports|gamesir|8bitdo|\bvr\b")


def _knockoff_console(t):
    """True for a no-name retro game box, game stick or handheld with copied games built in (see the comment above)."""
    body = re.split(r"\bcompatible with\b", t)[0]       # Flipkart's "Compatible with ... Gaming Console" tail is not the product
    if _s(_KNOCK_NOT, t[:140]):
        return False
    # a controller that only says which "TV video games" it plays is a controller; one with a console, a stick or games built in is not
    if _s(r"^.{0,45}\b(bluetooth|wireless|wired|gaming|mobile) (gaming |bluetooth |wireless )?(controller|gamepad)\b", t) \
            and not _s(r"\d{3,}\+? ?(in ?1|games)|\bgb with\b|emulator|console|\bstick\b|games? ?stick|built-?in|inbuilt", t):
        return False
    if _s(_KNOCK_SURE, body) or (_s(_KNOCK_COUNT, body) and _s(r"\b(video ?games?|tv games?|games?|gaming|console|cassettes?)\b", body)):
        return not _s(_KNOCK_REAL_LEAD, body[:120]) and not _console(t.strip())
    if _s(_KNOCK_REAL, t) or _s(_KNOCK_NOT_LOOSE, t):
        return False
    return bool(_s(_KNOCK_LOOSE, body))


def _misfile_sweep(t):
    """Listings the 17 November 2026 check of all 44,887 live titles found in the wrong place. These are head-noun rules:
    what a title is about decides, not a spec word further along ("cabinet with SMPS", "gaming headset with microphone",
    "speaker with SD card slot"). This is the highest-priority layer: it runs before _audit_fixes and the whole general chain, so a
    broad rule here can move correctly filed products. Every rule needs a negative control in tests/test_misfiled_categories.py, and
    a change here should be checked by replaying all live titles and reading each move that does not start from Components."""
    t = _BRAND_WORDS.sub(lambda m: m.group(0).replace(" ", ""), t)       # "cooler master" is a brand, not a cooler
    head = t[:90]
    laptopish = _s(r"laptop|notebook|chromebook|macbook|thin and light|ultrabook|vivobook|zenbook|ideapad|thinkpad|thinkbook|inspiron|\bxps\b|\baspire\b|\bswift\b|handheld|\bally\b|\blegion\b|\bnitro\b|\bvictus\b", t)
    has_rating = _s(r"\d(\.\d+)? ?k?va\b|\bkva\b", t)
    # --- 1 January 2027: a support that holds up a sagging graphics card is an accessory. Flipkart lists these with a
    # made-up "GDDR6X 1 GB NVIDIA Chipset 256 bit 0 MHz Graphics Card" tail; no card has 1 GB of GDDR6X, so that exact
    # tail is the tell. A case that has "GPU support" or a card that "supports 4K" is left alone.
    if _s(r"\bgddr6x 1 gb nvidia chipset 256 bit 0 mhz graphics card\b", t) \
            and _s(r"\b(gpu|graphics card)\b.{0,22}\b(support|pillar|holding)\b|\banti[- ]?(sag|bend)\b", head) \
            and not _s(r"\b(gtx|rtx|rx|arc|gt|quadro|hd|r[579]) ?-?[a-z]?\d{3,4}", t):
        return 'Accessories'
    # --- 2 January 2027 audit of the live site (1,832 listings in the wrong place; tests/test_misfiled_categories.py) ---
    if _knockoff_console(t):
        return 'Other'
    # --- 13 December 2026 audit of the live site (tests/test_misfiled_categories.py) ---
    # condition: refurbished, renewed and open-box returns are not new parts (sellers misspell it: rebfurbished,
    # rebsurbish, rebfirbished). Retailers' "Open Box OEM" CPUs are tray processors sold new, so they stay.
    if _s(r"\b(re-?furb\w*|reb[a-z]{0,2}urb\w*|rebfirb\w*|(semi-?)?renewed|pre-?owned|second ?hand)\b|\bopen ?box\b", t) \
            and not _s(r"\bopen ?box\b.{0,12}\boem\b", t):
        return 'Other'
    # Flipkart resellers relist one used i5-7500 mini PC thousands of times under a bracketed "[ABCD-LT]" code
    if _s(r"\[[a-z]{4}-lt\]", t):
        return 'Other'
    # a gamepad with its own HD display is a handheld game player, sold under Flipkart's "Gamepad" ending
    if _s(r"\bgamepad\W*$", t) and _s(r"\bhd (\d+(\.\d+)?\W{0,2} )?display\b", t) and not _s(r"\b(phone|mobile|controller)\b", t):
        return 'Other'
    # "Offline Permanent Activation" sells a login to someone else's game account, not a game
    if _s(r"\boffline (permanent |forever )?activation\b|\bpermanent activation\b", t):
        return 'Other'
    # digital signage (advertising standees, kiosks) is not a PC monitor
    if _s(r"\bdigital (standee|signage)\b|\bstandee\b.{0,20}\b(display|signage)\b|\bsignage (display|kiosk)\b|\bnon touch kiosk\b", t):
        return 'Other'
    # a dome, bullet or pet camera is a CCTV camera, whatever Flipkart's "Webcam" ending says
    if _s(r"\b(dome|bullet|pet|cctv) camera\b.{0,120}\bwebcam\b|\bbulletmic\b.{0,60}\bwebcam\b", t):
        return 'Other'
    # belt and chest bags and MagSafe phone chargers are not PC accessories
    if _s(r"\b(belt|chest|waist) bag\b", head) or (_s(r"\bmagsafe\b", t) and _s(r"\b(charger|car|phone mount)\b", t) and not _s(r"macbook|laptop", t)):
        return 'Other'
    # a box sold as a "voice changer device" is not a headset
    if _s(r"^.{0,40}\bvoice changer (device|box|gadget)\b", t):
        return 'Other'
    # mains-voltage and 18/24/48 V fans under Flipkart's cooler endings are panel, exhaust and machine fans; a PC fan runs on 12 V or 5 V
    if _s(r"cabinet cooler|all in one cooler|fan with heat sinks", t) and not _s(r"\b(12|5) ?v\b", t) \
            and _s(r"\b(110|220|230|240) ?v(olts?)? ?ac\b|\bac (axial |cooling |panel |exhaust )?fan\b|(?<![\d.])(18|24|48) ?v(olts?)?\b|\bdc ?(24|48) ?v\b", t):
        return 'Other'
    # Flipkart's laptop title: "<name> - (8 GB/256 GB SSD/<system>)". MacBooks and the Steam Deck go with laptops and handheld PCs.
    if _s(r" - \(\d+ gb/\d+ ?(gb|tb) (ssd|hdd|emmc)\b", t) and not _s(r"\baio\b|all[- ]in[- ]one|desktop|tower|mini pc|keyboard|\bmouse\b|monitor", t):
        return 'Gaming Laptop'
    if _s(r"^\W*(apple )?macbook (neo|air|pro)\b|^\W*(valve )?steam deck\b", t) and _s(r"\d+ ?(gb|tb)\b", t) \
            and not _s(r"\b(for|case|sleeve|cover|skin|adapter|charger|cable|dock|hub|stand|battery|keyboard|screen|protector|upgrade|compatible|grip|bag)\b", t[:60]):
        return 'Gaming Laptop'
    # all-in-one PCs, and brand desktops listed by spec sheet with a desktop-only processor (no U/H/P suffix), are desktops
    if _s(r"win(dows)? ?1[01]\b|\bw11\b", t) and _s(r"\d+ ?gb\b", t) and not _s(r"laptop|notebook|cooler|liquid|radiator|motherboard|\bcombo\b|\bkit\b", t) \
            and (_s(r"^.{0,25}\b(aio|all[- ]in[- ]one( pc)?)\b", t) or _s(r"^.{0,25}\bdesktop\b", t) and _s(r"\bi[3579]-\d{4,5}\b", t)
                 or _s(r"[\[(,]\s*(intel core |c)?i[3579]-1[0-4]\d00[fkt]?\b(?![a-z])", t)):
        return 'Desktop PC'
    # a motherboard sold "with" a named processor ("X99 motherboard with E5 2697") is a bundle
    fkb = _c(r"\S*socket\b.{0,40}\bchipset ddr\d motherboard for\b", 0).search(t)
    if fkb and _s(r"\bmotherboard with\b.{0,30}\b(e5[- ]\d{4}|xeon|i[3579][- ]\d{4})", t[:fkb.start()]):
        return 'Bundles'
    # racing cockpits and simulator seats are sim-racing gear, not gaming chairs; apart from one gaming chair, Next Level Racing
    # makes only cockpits and the stands and mounts that bolt onto them
    if (_s(r"\b(racing|driving|flight) (simulator|cockpit)s?\b|\bsimulator seat\b", head) and _s(r"\bseat\b|cockpit|gaming chair", t)
            and not _s(r"\bpc\b|ryzen|\bcore\b|\brtx\b|\bmat\b(?!.{0,8}combo)", t)) \
            or (_s(r"^\W*next level racing\b", t) and not _s(r"gaming chair", t)):
        return 'Gaming Accessories'
    # a case lighting controller is not a game controller
    if _s(r"^.{0,60}\b(a?rgb|lighting)\b.{0,25}\bcontroller\b", t) \
            and not _s(r"gaming|wired|wireless|bluetooth|gamepad|\bgame\b|joystick|mobile|xbox|\bps ?[345]\b|switch|\bfans?\b|monitor|keyboard|mouse"
                       r"|cabinet|\bcase\b|tower|chassis|\bcooler\b|\btv\b|\bstrip\b", t):
        return 'Components'
    # fan splitter cables, and replacement fans for inside a laptop or all-in-one, are accessories
    if _s(r"\bfan splitter\b", head) or (_s(r"\b(replacement|internal)\b.{0,25}\bcooling fan\b|\bcpu ?[+/] ?gpu cooling fan\b"
                                            r"|\bcpu (cooling )?fan (compatible )?for\b.{0,12}\b(hp|asus|ace ?r|dell|lenovo|ideacentre|aio)\b", head)
                                         and not _s(r"\b(stand|holder|tray)\b|\blga ?\d{3,4}\b|\bam[45]\b", t)):
        return 'Accessories'
    # Wi-Fi, Bluetooth and LAN dongles that Flipkart ends with "USB Adapter" are network adapters. The ending itself
    # ("USB Adapter", "Wired USB Lan Adapter compatible with ...") is template text, so the words before it decide.
    fka = _c(r"\b(usb adapter\W*$|(wired |wireless )?usb lan adapter compatible with\b)", 0).search(t)
    if fka and _s(r"\b(bt|bluetooth)\b.{0,12}\b(dongle|adapter|receiver)\b|\bdongle\b.{0,80}\bbluetooth\b|\bwireless\b|-bt\b|\b(usb )?lan card\b|\bethernet\b", t[:fka.start()] + ' ') \
            and not _s(r"audio|transmitter|\baux\b|headphone|headset|speaker|\bmic\b|microphone|keyboard|mouse|hdmi|display|gamepad|controller|\bcar\b|music|presenter|\bhub\b|charg", t):
        return 'Networking'
    # a microphone with a speaker built in is a microphone (a karaoke one is then dropped, as decided on 13 December 2026)
    if _s(r"\b(mic|mike|microphone) (with|&|and) ((an?|built-?in|inbuilt|dual|bluetooth|portable|hi fi) ){0,3}speakers?\b|\bkaraoke speaker mic\b|\bmic ?& ?speaker\b", t[:110]) \
            and not _s(r"^.{0,50}\b(party ?speaker|tower speaker|sound ?bar|home theatre|trolley)|camera|webcam|conference|headset|headphone|earphone", t):
        return 'Microphone'
    # a cabinet sold with its power supply fitted is a case: "ATX Office Cabinets with SM45 Power Supply", "M-ATX Case with SMPS"
    if _s(r"\b(m-?atx|micro-?atx|atx)\b (\w+ ){0,3}with (sm\d{2}|smps|\w+ power supply)\b|\bcabinets with \w+ power supply\b", head):
        return 'PC Case/Chassis'
    # replacement keyboards for the inside of a laptop (Flipkart: "Internal Laptop-size Laptop Keyboard") are spares
    if _s(r"\binternal laptop-size laptop keyboard\b", t):
        return 'Accessories'
    # household and office goods that borrow PC words: induction-cooker fans, megaphones, projectors (rated in lumens),
    # printers, ink and billing paper, phone cooling fans, DC motors, power inverters, CCTV camera supplies, window cameras
    if _s(r"\binduction (cooker|cooling)\b|\bmegaphone\b|\b\d+ ?(lm|lumens)\b|\bmultimedia projector\b|\b(inkjet|photo|thermal|ink) printers?\b"
          r"|\bsmart tank\b|\b(refill|sublimation) ink\b|\bink (bottle|cartridge)s?\b|\bbilling paper\b|\bmobile (phone )?(gaming )?(fan|cooler)\b"
          r"|\bmobile fan\b|\bdc motor\b|\bpower inverter\b|\bcamera for power supply\b|\bwindow camera\b", t):
        return 'Other'
    # laptop replacement CPU fans: Flipkart files them as "Cooling Fan Laptop Cooler"; they are laptop spares, not PC cooling
    if _s(r"\bcooling fan laptop cooler\W*$|^.{0,40}\blaptop (internal )?cpu cooling fan\b", t) and not _s(r"\b(pad|stand|holder|tray)\b", t):
        return 'Accessories'
    # accessories named after the part they fit
    if _s(r"\bsynchroni[sz]ation module\b|\bbending corrector\b|\bstrimer\b|\b0 ?tb pro-blade (station|transport)\b|\bpro-blade station\b", t):
        return 'Accessories'
    if _s(r"^.{0,30}\bqnap qm2-", t):
        return 'Networking'
    if _s(r"^.{0,30}\bg240 cloth\b|\bmouser pad\b", t):
        return 'Mousepad'
    if _s(r"^.{0,40}\bwireless mouse\b", t) and _s(r"\busb dongle\b", t) and not _s(r"\bkeyboard\b|\bcombo\b", t):
        return 'Mouse'
    # --- 13 December 2026, smaller junk ---
    # Flipkart resellers whose name leads the title sell pulled CPUs, RAM, drives, old office PCs and CPU+board+RAM
    # kits; their new fans, caddies and adapters stay
    if _s(r"^\W*(cpu ?wala|wnd|suryaasys|presolve|vistacpu|cpuhub|rentezy|gryfone|kingmate|kavtron)\b", t) \
            and not (_s(r"\b(caddy|fans?|cooler|heat ?sinks?|thermal|paste|adapter|enclosure|usb|cable|type ?c)\b", t[:70])
                     and not _s(r"\bcombo\b|\bkit\b|\+", t)):
        return 'Other'
    # counterfeit-looking brand names ("MlCRON" with a lower-case L, SMSNG, skhix) and a 2 TB "SSD" at Rs 255
    if _s(r"^\W*(mlcron|smsng|skhix|simtmtronics|samtronic|edgora)\b", t) or _s(r"^\W*stera\b.{0,140}\bsolid state\b", t):
        return 'Other'
    # i2cart "mouse with shortcut pad combo" listings end in Flipkart's mouse type; no keyboard in them
    if _s(r"\b(wired|wireless) ambidextrous (optical|laser|touch) (gaming )?mouse\W*$", t) and not _s(r"\bkeyboard\b", t):
        return 'Mouse'
    # games that name no platform the general rules know: release year, edition and delivery words. (The
    # MSM2 PS5 bundle stays in Other components; printers are dropped below.)
    if (_s(r"\(20[0-2]\d\)\W*$|\bdirector'?s cut\b|\bgame of the year edition\b|\bactivation code\b|\bdeluxe edition\b|\bvengeance edition\b"
           r"|\bfor xbox series s ?x\W*$|\bxbox 360\b|\bswitch \(20[0-2]\d\)", t) or _s(r"^\W*(lost soul aside|minecraft starter collection)\b", t)) \
            and not _s(r"\bconsole\b(?!-mail)|\b(controller|charg\w*|headset|stand|case|cable|adapter|seat|handheld|game box"
                       r"|game station|open source|sleeve|pouch|bag|cover|skin|grip)\b", t):
        return 'Games'
    # satellite dish LNBs, watch and earbud screen guards, drone cases, exam and
    # textbooks, fake AirPods
    if _s(r"\blnbf?\b|\bsatellite finder\b"
          r"|\bscreen guard for (noisefit|fossil|airpod|apple watch|smart ?watch)|\bdji (neo|mini|mavic|air)\b|\bpractice sets\b"
          r"|\bsolved papers\b|^\W*microwave devices and circuits\b|^\W*machine learning in\b|\bearipods\b", t):
        return 'Other'
    if _s(r"^\W*maxlapes back cover\b", t):
        return 'Accessories'
    # --- 13 December 2026, out-of-stock sweep ---
    # laser printers, MFPs, fax machines and MegaTank printers are office machines (kept in Other components by earlier
    # audits; the owner dropped them on 13 December 2026)
    if _s(r"\blaser (mfp|printers?)\b|\bmonochrome laser\b|\bfax machine\b|\bmegatank\b", t):
        return 'Other'
    # guitar, bass, tube and voice amplifiers and karaoke mixers
    if _s(r"\b(guitar|bass|tube|voice) amplifier\b|\bkaraoke (echo )?(sound )?mixer\b", t):
        return 'Other'
    # TV mainboards that Flipkart files as "Combo Motherboard" under a TV model code (Samsung UA43..., Panasonic TH-43...)
    if _s(r"\bcombo motherboard\W*$", t) and _s(r"\b(ua\d{2}[a-z]\w*|th-\d{2}\w*|\d{2}as\d{3}\w*|iff\d{2}\w*|panasonic|pan\.)", t):
        return 'Other'
    # barcode and thermal label rolls filed as thermal paste; satellite dish switches and meters filed as antenna rotators
    if _s(r"\bbarcode\b.{0,20}\blabel\b|\bthermal label\b|\blabel roll\b|\bantenna rotator\W*$|\bdiseqc\b|\bsatellite (db )?meter\b", t):
        return 'Other'
    if _bundle(t):
        return 'Bundles'
    # --- 11 December 2026 audit of the live site (tests/test_misfiled_categories.py) ---
    # books: user guides, owner's manuals and programming books matched "gaming laptop", "desktop" or "PC"
    if _s(r"^.{0,90}(\buser guide\b(?! included)|\bowner'?s manual\b|\btreatise\b|\bthrough projects\b|\blearn coding\b|\bcomplete (guide|manual)\b)", t):
        return 'Other'
    # toys and models: 1:12 miniature chairs, dollhouse furniture, plush cushions
    if _s(r"\b1:(6|12|24)\b|\bminiature\b|\bdollhouse\b|\baction figures?\b", head) \
            or (_s(r"\bplush\b|\bstuffed (animal|toy)\b", head) and not _s(r"\bchair\b|\bbean ?bag\b", head)):
        return 'Other'
    # chair parts and covers are accessories, not chairs (armrest pads already were)
    if _s(r"^.{0,40}\b(chair (arm )?(wheels?|casters?|arm covers?|covers?|slipcovers?)|arm ?rest pads?|arm covers?|slipcovers?)\b", t):
        return 'Accessories'
    # phone straps and charms, crypto wallets, pre-recorded music cards, glue, sewing kits, cleaning alcohol
    if _s(r"^.{0,40}\b(wrist ?strap|wristlet|phone charms?|finger ring lanyard)\b", t) \
            or _s(r"\bledger nano\b|\bcrypto(currency)? (hardware )?wallet\b|\bpre-?recorded\b|\bsongs in mp3\b", t) \
            or (_s(r"^.{0,60}\b(iso-?propyl|isopropyl|instant adhesive|glue|silicone (rubber )?adhesive|sewing kit|fashion designer kit|mannequins?)\b", t)
                and not _s(r"\bthermal\b", t)):
        return 'Other'
    # an empty box or organiser for pen drives is not a pen drive
    if _s(r"\b(pen ?drive|flash drive|usb drive|memory stick)s? (storage )?(box|organi[sz]er|holder)\b|\b(flash|pen) ?drive organi[sz]er case\b", t):
        return 'Other'
    # travel pouches and organiser bags are accessories, whatever they hold
    if _s(r"^.{0,60}\b(organi[sz]er bag|tech pouch|power bank pouch)\b", t):
        return 'Accessories'
    # laptop spares filed as whole laptops: thermal pads, internal webcams, Wi-Fi cards, speakers
    if _s(r"^.{0,40}\bthermal pads?\b", t):
        return 'Thermal Paste'
    if _s(r"^.{0,60}\b(wi-?fi ?\d?e? card|wireless network card)\b", t) and not _s(r"\bmotherboard\b|\+ ?wi-?fi", t):
        return 'Networking'
    if _s(r"^.{0,40}\b(laptop internal web ?cam(era)?|usb camera)\b|\ball-in-one camera\b|^.{0,40}\bglobal shutter\b.{0,30}\bcamera\b", t):
        return 'Webcam'
    if _s(r"^\W*speaker (for )?(thinkpad|dell|hp|lenovo|asus|acer|macbook|laptop)\b", t):
        return 'Accessories'
    if (_s(r"^.{0,40}\bcomputer speakers?\b", t) and not _s(r"\b(internal|motherboard|buzzer)\b", t)) or (_s(r"^.{0,60}\bhome theat(er|re)\b", t) and not _s(r"\bremote\b", t)):
        return 'Speakers'
    # a game's edition line on a Switch 2 title
    if _s(r"\b(standard|deluxe|digital|collector'?s?) edition\b.{0,20}\bswitch ?2\b", t) and not _s(r"\bconsole\b", t):
        return 'Games'
    # workstation graphics cards and a CPU cooler filed as desktop PCs
    if _s(r"^.{0,25}\brtx pro \d{4}\b", t):
        return 'Graphics Card'
    if _s(r"^((?!\bwith\b).)*\bcpu (air )?cooler\W*$", t):
        return 'Fans & Cooling'
    # Flipkart's drive spec line ("500 GB All in One PC's, Desktop, Surveillance Systems") is a drive, not a PC
    if _s(r"\b[1-9]\d* ?(gb|tb) all in one pc'?s\b", t) and not _s(r"\bdrive\b|\badapter\b|\bcard\b", t):
        return 'SSD' if _s(r"\bssd\b|solid state", t) else 'HDD'
    # --- 10 December 2026 audit of the live site (tests/test_misfiled_categories.py) ---
    # hair combs and dye sticks sold for grey-root "touch-ups" are not a UPS
    if _s(r"^.{0,90}\b(combs?|hair (colou?r|dye)|dye stick|grey root|root (cover|touch)|mirror set)\b", t) and not has_rating \
            and not _s(r"\bcable combs?\b|\bcombs? \d+ ?cm\b|\bsleeved\b", t):
        return 'Other'
    # "quick touch ups" on a cleaning product is not a UPS either
    if _s(r"\btouch[- ]?ups?\b", t) and _s(r"\b(toilet|cleaner|cleaning|brush|mop|wipes?|refills?)\b", t) and not has_rating \
            and not _s(r"uninterrupt|power (backup|supply)|\bbattery\b|\brouter\b", t):
        return 'Other'
    # a tube of thermal paste is thermal paste, whichever parts its title says it is for
    if _s(r"^.{0,50}\b(thermal|heat ?sink)\b.{0,25}\b(paste|grease|compound)\b", head) and not _s(r"^.{0,50}\b(cooler|aio|liquid|heat ?sink)\b.{0,40}\bwith\b", head):
        return 'Thermal Paste'
    # a spare fan for a graphics card is an accessory, not a card
    if _s(r"\bgraphics card replacement fans?\b|\b(gpu|vga) replacement fans?\b|^\W*for\b.{0,60}\bgraphics card\b.{0,20}\bfans?\b", head):
        return 'Accessories'
    # household goods that matched "cabinet" or "fan": bumper pads, candles, fridge liners, dusters
    if _s(r"^.{0,90}\b(bumper pads?|door stopper|scented candles?|candles?|refrigerator|fridge|duster|mop|liners? mats?)\b", t) and not _s(r"candle-?stick", t):
        return 'Other'
    # cabinet screws, front-panel USB ports and CPU stands are accessories, not cabinets
    if _s(r"\bscrew (set|kit)\b|\bstandoff kit\b|^.{0,40}\bmotherboard to usb\b|\brolling holder\b|\b(cpu|tower) (stand|trolley)\b|\bmainframe (storage|holder|stand)\b", head):
        return 'Accessories'
    # Wi-Fi antennas for M.2 cards are networking; M.2 adapters for Macs are drive accessories
    if _s(r"\b(wi-?fi|wireless|m\.?2|ngff|ipex\d?|mhf\d?)\b.{0,30}\bantennas?\b|\bantennas?\b.{0,30}\b(wi-?fi|m\.?2|ngff|ipex\d?|mhf\d?)\b", head) \
            and not _s(r"\bpcie?\b.{0,20}\bcard\b.{0,30}\bwith (dual |2 )?antennas?\b|\b(router|adapter|access point)\b", head):
        return 'Networking'
    if _s(r"\b(conversion|convertor|converter) (adapter|card)\b|\badapter for mac\b", head) and _s(r"\b(ssd|m\.?2|nvme|ngff|hdd|hard (disk|drive))\b", t):
        return 'Accessories'
    if _s(r"^\W*for (mac ?book|mac mini|imac)\b.{0,140}\b(adapter|converter)\b", t) and _s(r"\b(ssd|m\.?2|nvme|ngff)\b", t):
        return 'Accessories'
    # a spare board for a receipt printer is not a PC motherboard
    if _s(r"^.{0,30}\breplacement motherboard for\b.{0,80}\b(\d{2} ?mm|printers?|pos)\b|\breceipt printers?\b", t):
        return 'Other'
    # --- 8 December 2026 audit of the live site (tests/test_misfiled_categories.py) ---
    # garden, beach and plastic chairs, drawer cabinets with a USB port, and electronics-kit modules sold as a "PSU" are not PC parts
    if _s(r"^.{0,40}\b(plastic chairs?|beach chairs?)\b|\blawn (&|and) garden\b.{0,20}\bchair\b", head) and not _s(r"\b(gaming|office|ergonomic|racing) chair\b.{0,40}(recline|armrest|lumbar|headrest)", head):
        return 'Other'
    if _s(r"\bdrawers?\b.{0,40}\bcabinet\b|\bdrawer cabinet\b|\bchest drawers\b", head):
        return 'Other'
    if _s(r"^.{0,40}\b(bread ?board|black jack|ds1307|rtc i2c|tp4056|battery case|powerbank module)\b", head) and _s(r"\bpsu\b|power supply", t):
        return 'Other'
    if _s(r"^.{0,30}\b\d+ ?v \d+(\.\d+)? ?a ?power adapter\b|\bpower adapter for led strips?\b", head):
        return 'Other'
    # a UPS's battery or its power plug adapter is a spare, not a UPS
    if _s(r"^.{0,20}\bups battery\b|^.{0,40}\b(male|female) ?adapter\b", head) and not _s(r"\bmini ups\b|power backup for router", t):
        return 'Accessories'
    # a cleaning tool Flipkart lists under its processor title is not a PC part (as test_classify already says); LED strips, monitor arms and light bars, laptop bags, docks and covers, RAM heat spreaders and lights
    if _s(r"^.{0,80}\bcleaning tool\b.{0,60}\b\d+ ghz\b", t) and _FK_CPU.search(t):
        return 'Other'
    if _s(r"^.{0,30}\bled strips?\b", head) and not _s(r"\b(cabinet|case|tower)\b.{0,10}\bwith\b|\bfan\b", head):
        return 'Accessories'
    if _s(r"\b(monitor arms?|monitor light ?bar|screen ?bar)\b", head) and not _s(r"\bmonitor\b.{0,40}\b(works|compatible) with\b", head):
        return 'Accessories'
    if _s(r"^.{0,40}\blaptop (handbag|briefcase|bag|sleeve|backpack)\b|^.{0,40}\b(briefcase|handbag)\b", head) and not _s(r"\bcore ?(i[3579]|ultra)\b|\bryzen\b|\d+ ?gb\b.{0,20}\b(ssd|ram)\b", t):
        return 'Accessories'
    if _s(r"dock\b.{0,10}\bfor surface\b|\blcd screen back cover\b|\bback cover top cover\b", head):
        return 'Accessories'
    # a Surface type cover is a keyboard, not a laptop
    if _s(r"\bsurface pro \d+ (flex )?keyboard\b", head):
        return 'Keyboard'
    if _s(r"\bmemory module radiator\b|\bmemory lighting kit\b|\bram (heat ?sink|cooler|lighting)\b", head) and not _s(r"\b([4-9]|\d\d+) ?gb\b", head):    # Flipkart lists heat sinks as "1 GB"
        return 'Accessories'
    # a keyboard, mouse and headset set
    if _s(r"^.{0,40}\b3 in 1 mechanical kit\b", head):
        return 'Keyboard'
    # a barebone mini PC is a desktop, a handheld game player is a gaming accessory, whatever RAM words they carry
    if _s(r"\bbarebone\b", head) and _s(r"\bryzen\b|\bcore\b|\bintel\b|\bamd\b", head) and not _s(r"\bcase\b|\bchassis\b|\bcabinet\b", head):
        return 'Desktop PC'
    if _s(r"\bgamepad\b", t) and _s(r"\bdisplay\b", t) and _s(r"\bram chip\b", head):
        return 'Gaming Accessories'
    # a motherboard named by chipset whose title only lists its M.2 slot or board size
    if _s(r"^\W*mbd\b.{0,20}\b[abhxz]\d{2,3}\b|^.{0,30}\bbattle-ax [abhxz]\d{3}m?-[a-z]\b|^.{0,20}\bgigabyte [abhxz] ?\d{3}m?\b.{0,10}\bddr[345]\b.{0,10}\bmicro atx\s*$", t):
        return 'Motherboard'
    # drive accessories: heat sinks, coolers, convert/extension adapters, protective cases, enclosures, caddies, expansion cards
    if _s(r"\b(ssd|m\.?2|nvme|hdd|hard (disk|drive)|solid state)\b|hdd_ssd", t) and (
            (_s(r"^.{0,110}\b(heat ?sinks?|heats|ssd cooler|convert adapter|extension adapter|protective case|enclsure|enclosure|sata case|3\.5 inch case|"
                r"hard (drive|disk) (cover|casi\w*)|disk cover|for cd/dvd drive slot|tv tuner card|xpander|hyper m\.?2)\b", t[:130])
             and not _s(r"\b\d+ ?(gb|tb)\b", t) and not _s(r"without heat ?sink|\bfan\b", t[:130]))
            or _s(r"internal (solid state|hard disk)[^()]*\((hdd|ssd)\) \(.*\b(adapter|converter|ide|cd-rom|cable tester|heat ?sink)\b", t)
            or _s(r"internal solid state hybrid drive \(.*\bconverter\b", t)):
        return 'Accessories'
    # a NAS is networking storage, not a hard disk
    if _s(r"^\W*synology\b.{0,20}\b(diskstation|ds\d{3}\w*)\b", head):
        return 'Networking'
    # --- 4 December 2026 audit of the live site (tests/test_misfiled_categories.py) ---
    # desk, neck and table fans that run on USB are not PC parts
    if _s(r"\busb (dual head |twinbreeze )?fans?\b|\bneck fan\b|\b(table|desk|pedestal|ceiling|rechargeable|handheld) fan\b", head) \
            and not _s(r"\bcpu\b|case fan|\b(80|92|120|140) ?mm\b|cooling pad|laptop cool|radiator|cabinet|heat ?sink|graphics|\bgpu\b|\bpc fan\b", t):
        return 'Other'
    # a thermal pad is a thermal interface, not a fan
    if (_s(r"^.{0,60}\bthermal (silicone |conductive )?pads?\b", head)
            or _s(r"^.{0,60}\bthermal cooling pads?\b", head) and _s(r"\bw/?m\.?k\b|silicone pad", t)) and not _s(r"paste|compound|heat ?sink|\bcooler\b|\bssd\b|enclosure", t):
        return 'Thermal Paste'
    # a power cable or cable extension is an accessory; a power supply that comes with cables is not
    if _s(r"\b(psu|power supply)\b.{0,40}\b(cables?|extensions?)\b|\b12vhpwr\b.{0,40}\bcable\b|\bcable extensions?\b", head) \
            and not _s(r"80 ?\+|80 ?plus|modular|\batx\b|\bsmps\b|bronze|gold|platinum|titanium|\bwatts\b|psu with \d+ sata|power supply with|native cables|\bsata\b|molex|\bfan\b|\d+ ?a\b", t):
        return 'Accessories'
    # an 8-channel steel power supply is for CCTV cameras
    if _s(r"\b\d+ ?ch\b", head) and _s(r"power supply|\bsmps\b|\bpsu\b", head) and not _s(r"\batx\b|modular|80 ?(\+|plus)|gaming", t):
        return 'Other'
    # a "0 GB solid state drive" that is really an adapter, riser, hub or heat sink
    # ...or a "NA 128 GB" one, the store's placeholder size, whose details say it is an adapter or a memory card
    junk_size = _s(r"\b(n/?a |usb 3\.0 |na )?[01] gb\b|\b(n/?a|na) \d+ ?gb\b", head)
    if junk_size and _s(r"solid state drive \(ssd\) \(.*\b(adapter|heat ?sink|riser|hub|expansion|cooler|enclosure)\b", t):
        return 'Accessories'
    if junk_size and _s(r"solid state drive \(ssd\) \(.*\bmemory card\b", t):
        return 'Pen Drive'
    # a mouse sold with a mouse pad is a mouse
    if _s(r"\bmouse\b(?! ?(pad|mat|control))", t) and _s(r"mouse ?pad|mousepad|mouse mat", t) \
            and _s(r"combo|\bfree\b.{0,30}mouse ?pad|\bmouse (and|&|\+|with) (a |gaming )?(mouse ?pad|mousepad)", t) \
            and not _s(r"keyboard|\bfor (a |your )?(gaming |wireless |wired )?mouse\b|\bbungee\b", t):
        return 'Mouse'
    # Flipkart ends its mousepad listings with "Non Slip Base Mousepad", whatever the print shows (keycaps, a keyboard)
    if _s(r"non slip base( dual sided)? mousepad\s*$", t):
        return 'Mousepad'
    # an all-in-one or a prebuilt PC is a desktop, whatever RAM it lists
    if _s(r"\ball-in-one desktop\b|\bpre ?built pc\b|\) gaming tower\s*$", t) and not _s(r"\b(ram|memory) for\b|\bcover\b|\bstand\b|\bmount\b", t):
        return 'Desktop PC'
    # keyboard covers and laptop skins are accessories (keycap sets stay with keyboards, as decided earlier)
    if _s(r"^.{0,40}\b(keyboard cover|laptop skin|skin sticker)\b", head) and not _s(r"wireless|tri ?-?mode|\brgb\b|hot-?swap|\bknob\b|mouse ?pad|desk ?mat", t):
        return 'Accessories'
    # a console's hub, stand or cooling or charging station is a gaming accessory, unless the console comes with it
    if _s(r"^\W*(ps ?5|playstation ?5|xbox series [xs]|nintendo switch|switch 2)\b.{0,40}\b(hub|cooling station|charging station|stand|dock)\b", head) and not _console(t.strip()):
        return 'Gaming Accessories'
    # a webcam cover is an accessory; a CCTV camera is not a PC product
    if _s(r"^.{0,40}\b(webcam|camera) covers?\b", head):
        return 'Accessories'
    if _s(r"^.{0,40}\bcctv\b.{0,20}\bcamera\b", head):
        return 'Other'
    # a microphone cable is an accessory, a microphone that comes with one is not
    if _s(r"^.{0,40}\b(xlr|microphone|mic)\b.{0,30}\b(male to female|cable)\b", head) and not _s(r"\bwith\b.{0,15}\bcable|condenser|dynamic|vocal|usb mic|wireless", head):
        return 'Accessories'
    # a mini PC, Mac mini, NUC or assembled desktop is a desktop, whatever GPU or CPU it names
    if _s(r"^.{0,60}\b(mac mini|mini pc|mini gaming computers?|tiny desktop|nuc ?\d{0,2}|assembled desktop|ops-i\d)\b", head) \
            and not _s(r"cooler|\bcase\b|\bstand\b|mount|bracket|adapter|\bbag\b|cover|sleeve|\bdock\b|keyboard|ssd (for|upgrade)|ram for|memory for|\bcable\b|charger|protector|\bskin\b|compatible with|\bfor (mac|nuc|mini)|android|kitkat|tv box|\bbox\b|amlogic|allwinner|\bh616\b|streaming", head):
        return 'Desktop PC'
    # a titled memory module is RAM even when it says it fits a Dell XPS or a Legion desktop
    if _s(r"\bddr[345]\b", t) and _s(r"\b(u|so-?)?dimm\b|\bram\b|memory module", t) and _s(r"\b\d+ ?gb\b", t) \
            and not _s(r"\bssd\b|nvme|\bgddr|graphics|windows|processor|\bcpu\b|motherboard|\bcombo\b|inch screen|core ?i[3579]\b|ryzen [3579]|\bheat ?sink\b|\bcooler\b|\bnas\b|\bhdd\b|network attached|\d ?bay\b|android|kitkat|tv box", t):
        return 'Memory/RAM'
    # a Bluetooth unit with an AUX input and an SD card slot is a speaker even when the title never says so
    if _s(r"\baux (&|and) sd card\b", head) and _s(r"bluetooth", head) and not _s(r"headset|headphone|earphone|earbud|\bmic\b|neckband|pen ?drive|flash drive", head):
        return 'Speakers'
    # a real graphics card, even when the title mentions its fans or says it is for a desktop
    if _s(r"\b(gtx|rtx|rx|arc) ?a?\d{3,4}\b|\bgt ?-?\d{3,4}\b", head) and _s(r"\b\d+ ?gb\b", t) and _s(r"graphics card|\bgpu\b|gddr|video card", t) \
            and not _s(r"^.{0,45}\b(bracket|stand|riser|holder|back ?plate|water ?block|support|bridge)\b", t) \
            and not _s(r"[/ ]i[3579]-\d{4,5}|[/ ]r[3579]-\d{4}|\d ?gb ?\*\d|/\d+ ?gb ?\*|\bcable\b|\bmount\b|\bkit\b|adapter|laptop|\bcpu\b|core ?i[3579]|ryzen [3579]|\bssd\b|processor|motherboard|"
                       r"mini pc|tiny|assembled|windows|nvlink|extender|multiplier|\bfan (for|replacement)|replacement fan", t):
        return 'Graphics Card'
    # parts that go in a case: drive trays, brackets, back plates and casings; PCIe and USB expansion cards, hubs, PSU extenders
    if _s(r"\b(hdd|ssd|hard (drive|disk)|drive)\b.{0,12}\b(tray|bracket|back ?plate|casing|cage|bay)\b|\b(hard drive|hdd) back ?plate\b|\bhdd (modular )?bracket\b|\bcasing\b.{0,20}\b(hdd|ssd)\b", head) \
            and not _s(r"\b\d+ ?(gb|tb)\b.{0,15}\b(portable|external) (hard|ssd)|\bw/ ?tray\b|with tray|\b\d+ ?(gb|tb)\b.{0,30}\b(sas|sata)\b", head):
        return 'Accessories'
    if _s(r"\b(psu|power supply)\b.{0,15}\bextender\b|\bextender cable\b|expansion card|usb-c to (vga|hdmi)|multi-?port hub|breakout board", head) \
            and not _s(r"network|wi-?fi|ethernet|lan card|gigabit|qnap|thunderbolt", head):
        return 'Accessories'
    # not PC products: furniture, coin-cell batteries, and 12 V switching supplies sold for LED strips and CCTV ("Other" is dropped)
    if _s(r"study table|\bhutch\b|wooden.{0,20}\b(table|desk)\b|\b(coin|button) cell\b|\bcr ?2032\b|lithium (button|coin)", head):
        return 'Other'
    if _s(r"switching power supply|rain ?proof|weatherproof|regulated transformer|\bfor led\b|\bled (strip|driver|display|light|panel)|strip light|\bcnc\b|\bcctv\b", t) and _s(r"smps|power supply|regulated transformer", t) \
            and not _s(r"\batx\b|modular|80 ?plus|pcie|\bsata\b|molex|gaming|\bcpu\b|motherboard|\bups\b|uninterruptible|\bva\b|cabinet|\bcase\b|chassis|\bmouse\b|keyboard|"
                       r"optiplex|prodesk|elitedesk|thinkcentre|\bsff\b|desktop|\bdell\b|d-ell|\bhp\b|lenovo|\bpc\b|desktop computer|computer (case|power)", t):
        return 'Other'
    # a conference-room camera is a camera, not a microphone or a PC
    if _s(r"\b(conference|meeting|video[- ]conferenc\w*)( room)? (camera|cam)\b|\bptz\b.{0,30}camera", head) and not _s(r"\bheadset\b|\bmouse\b|\bkeyboard\b", head):
        return 'Webcam'
    # a PCIe card that holds NVMe drives is an accessory, not a motherboard or a fan
    if _s(r"^\W*(quad|dual|2|4) ?x? nvme\b.{0,20}\badapter\b|\bpcie? [345]\.0 x\d+ to \d ?x nvme", head):
        return 'Accessories'
    # a bare SSD or hard drive named by capacity is a drive, even when it says "for desktop" or "for PS4"
    if (_s(r"\bmsata\b.{0,60}\bssd\b|^\W*\w+ (sata |nvme |m\.2 )?ssd \d+ ?(gb|tb)\b", head)) \
            and not _s(r"enclosure|adapter|caddy|cable|reader|\bram\b|bracket|heat ?sink", head):
        return 'SSD'
    if _s(r"\b\d+ ?gb ?/ ?(5400|7200) ?rpm\b|\b\d+ ?(gb|tb)\b.{0,12}\b(5400|7200) ?rpm\b", head) and not _s(r"\bssd\b|\bram\b|ryzen|core ?i\d|\bcpu\b|enclosure|adapter|caddy", t):
        return 'HDD'
    # an external or portable SSD named by capacity is a drive, even when "casing" is in the title
    if _s(r"\b\d+ ?(gb|tb)\b.{0,15}\b(external|portable) (solid state drive|ssd)\b", head) and not _s(r"enclosure|enclousre|case for|adapter|caddy|\bcable\b|\bbag\b|pouch|cover", head):
        return 'SSD'
    # an enclosure or an M.2 carrier is an accessory, whatever drive it names ("SSD_&_HDD_ENCLOSURE" has no word break)
    if _s(r"enclosure|enclousre|\b(m\.?2|nvme)\b.{0,25}\b(pcie?|pci-e)\b.{0,10}\badapter\b", head) and not _s(r"\bnas\b|\bfans?\b|cooling|cooler|panel mount|exhaust", head):
        return 'Accessories'
    # a gaming headset whose title lost the word "headset": it ends in Wired, Wireless, Bluetooth or Gaming and talks about mic, drivers or battery
    if _s(r"\b(wired|wireless|bluetooth|gaming)( (with|without) (a )?mic(rophone)?)?\s*\)?\s*$", t) and _s(r"\bmic\b|surround|latency|\benc\b|\banc\b|drivers?\b|noise|playtime|pairing|h_phone|stylist|with microphone", t) \
            and not _s(r"\b(usb|desktop|condenser|studio mic|podcast|lavalier|gooseneck)\b.{0,20}microphone|microphone.{0,20}\b(gooseneck|stand|base)\b|condenser|charger|converter|adaptor|smps|power supply|\bups\b|\bvolt|\bxlr\b|lavalier|podcast|aux (&|and) sd card|\bstand\b|\bmouse\b|keyboard|game ?controller|gamepad|joystick|speakers?\b|\bcable\b|adapter|webcam|camera|soundbar", t):
        return 'Headset'
    # a PSP case or pouch is a gaming accessory
    if _s(r"\bpsp\b.{0,60}\b(case|bag|pouch|cover|charger|cable)\b|\b(case|bag|pouch|cover)\b.{0,50}\bpsp\b", head):
        return 'Gaming Accessories'
    # a loose UPS battery (sealed lead-acid, SMF, VRLA, LiFePO4, 18650) or its connector is an accessory; a UPS that lists a battery, a VA rating or a mini-UPS spec is not
    if _s(r"\bbattery\b", t[:130]) and _s(r"\b\d+(\.\d)? ?ah\b|\bsmf\b|\bvrla\b|lifepo4|18650", t[:130]) \
            and not _s(r"\d ?k?va\b|mini ups|\brouter\b|\binverter\b|\bonline ups\b|static converter|\bmah\b|\bcctv ups\b|power station", head[:70]):
        return 'Accessories'
    if _s(r"\bconnector for ups\b|^\W*battery (compatible|for) ", head):
        return 'Accessories'
    # things that go with a UPS, a speaker, a motherboard or a cabinet are accessories, not the thing itself
    if _s(r"\bups\b", t) and _s(r"wall mount|under desk|mount (for|bracket|kit)|bracket|splitter|rj ?50|usb to rj|control cable|iec ?320|\bc1[34]\b.{0,30}(cord|cable|adapter|splitter|converter)|power cord|extension", t) \
            and not has_rating and not _s(r"online|line[- ]interactive|double[- ]conversion|inverter|back-?ups|battery backup|tower model|rack-?mount model|\bw(att)?s?\b", t):
        return 'Accessories'
    if ((_s(r"\b(laptop|notebook|internal) speakers?\b|speakers? (left|right)", head) and _s(r"compatible|\bfits?\b|replacement|\bfor (lenovo|asus|hp|dell|acer|msi|apple)\b", t))
            or _s(r"\bshelf\b.{0,60}speakers?|speakers?.{0,40}\bshelf\b", head)) \
            and not _s(r"\bpc speakers?\b|computer speakers?|desktop speakers?|usb powered|bluetooth|\brgb\b|\baux\b", head):
        return 'Accessories'
    if _s(r"^.{0,40}\b(front panel|cpu cover|computer cover|pc cover|dust ?cover)\b", t) or _s(r"^.{0,15}\d+ ?pcs\b.{0,40}\b(connector|socket|port|interface)\b|(internal|motherboard) speaker\b.{0,40}(header|9 pin|usb)", t):
        return 'Accessories'
    if _s(r"\b(psu|power supply|atx)\b.{0,40}\b(splitter|synchroni[sz]er|extension)\b|\b(splitter|synchroni[sz]er)\b.{0,30}(psu|power supply)", head):
        return 'Accessories'
    if _s(r"\b(iec ?(320)?|c14|c13)\b.{0,50}\b(adapter|converter|splitter|cable|cord|plug)\b|\beuro 2 pin\b|\bextension (power )?cable\b|\bvga ?2 ?hdmi\b|\btv-?out cable\b", head):
        return 'Accessories'
    # an assembled desktop sold with a Flipkart spec list: "(8 GB RAM/Intel HD Graphics/500 GB Hard Disk/.../Windows 10"
    if _s(r"\(\s*\d+\s?gb\s?(ddr\d\s?/|(ddr\d\s?)?ram\s?/)", t) and _s(r"hard disk|ssd capacity|windows \d", t) and not laptopish \
            and not _s(r"\b1[1-8](\.\d)?[- ]?(inch(?! screen)|\")", t):
        return 'Desktop PC'
    if _s(r"^.{0,25}\bimac\b", t) and not _s(r"compatible|paste|cover|stand|sleeve", head):
        return 'Desktop PC'
    # a laptop named by its screen: "[N6000/4GB/128GB SSD/WIN11 HOME/13.3 INCH/INTEGRATED GRAPHICS"
    if _s(r"\b1[1-8](\.\d)?[- ]?(inch|\"|wuxga|wqxga)|\b1[1-8]\.\d\b", t) and _s(r"integrated graphics|windows|win ?1[01]|\bdos\b|\bssd\b|ryzen|\bcore\b|\bintel\b|\bamd\b|rtx ?\d|athlon|celeron", t) \
            and not _s(r"\baio\b|all[- ]?in[- ]?one|monitor|desktop|tower|mini pc|\bnuc\b|\binch screen\b|free ?sync|g-sync|adaptive ?sync|\bvesa\b|tablet|projector|\btv\b|sleeve|\bbag\b|\bskin\b|cover|charger|adapter|battery|screen (guard|protector)|"
                       r"\bstand\b|keyboard (cover|skin|protector|guard|for)|\bmouse\b|\bfan\b|cooler|\bdock|caddy|motherboard|upgrade kit|\bmm\b|jetdrive|server|optical bay", t):
        return 'Gaming Laptop'
    # a monitor with built-in speakers, or one sold "with stand", is a monitor
    m60 = re.sub(r"with (an? )?(ergo |adjustable |height adjustable )?stand|adjustable stand monitor|stand monitor", " ", t[:60])
    if _s(r"\badjustable stand monitor\b", head):
        return 'Monitor'
    if _s(r"\b\d{2}(\.\d)?[- ]?(inch|\"|\u2033|\u201d)|\b\d{2,3}(\.\d+)? ?cm\b", head) and _s(r"\b(va|ips|tn|oled|qled|led|mini[- ]?led) (backlit )?panel\b|\bmonitor\b", t) \
            and not _s(r"laptop|notebook|tablet|projector|\bpc speakers?\b|computer speakers?|soundbar|sound bar|\bmount\b|\bstand\b|\barm\b|cable|stage monitor|floor monitor", m60) \
            and not _s(r"pc set|computer set|desktop (pc|computer)|gaming pc|\bcore ?i[3579]|\bi[3579][- ]\d{3,5}|\bryzen\b|\d+ ?gb ram|\bcpu\b|monitor (light|bar)|screen ?bar|light ?bar", t):
        return 'Monitor'
    # a wheel or a pad with a built-in speaker is still a gaming accessory
    if _s(r"^.{0,60}\b(steering wheel|racing wheel|game ?pads?|game controller|joystick)\b", t) and not _s(r"headset|headphone|\bkeyboard\b", head):
        return 'Gaming Accessories'
    # a PC cabinet is a case whether or not it ships "with SMPS"
    if _s(r"\b(cabinet|chassis|computer case|pc case|gaming case|mid[- ]tower|masterbox)\b", head) and _s(r"\b(smps|psu|power supply)\b", t) \
            and not _s(r"^.{0,40}\b\d{3,4} ?w(att)?s?\b.{0,20}(smps|psu|power supply)|cabinet (fan|cooler)|\bfan\b|cpu cooler|air cooler|liquid cooler|cable|adapter|\bups\b|core ?i[3579]|ryzen|\d+ ?gb ram|\bddr[345]\b|\bssd\b|gaming pc|processor|\bcpu\b", t):
        return 'PC Case/Chassis'
    if _s(r"\b(masterbox|mid[- ]tower|full[- ]tower|computer cabinet|computer case|pc case|gaming cabinet)\b", head) and _s(r"side panel|tempered glass|front panel|airflow|\batx\b|usb|pre-installed", t) \
            and not _s(r"(cabinet|case) (fan|cooler)s?\b|\bcooling fan|\bfans?\b.{0,12}(only|pack)|cpu cooler|air cooler|liquid cooler|cable|adapter|\bups\b|motherboard (for|combo)", head) \
            and not _s(r"core ?i[3579]|ryzen|\d+ ?gb ram|\bddr[345]\b|\bssd\b|gaming pc|processor|\bcpu\b", t):
        return 'PC Case/Chassis'
    # drive accessories are not drives: caddies, trays, readers, adapters and enclosures that only mention SSD or HDD
    if _s(r"^.{0,70}\b(caddy|caddie|hdd tray|mounting tray|enclosure|docking|card reader|ssd reader|nvme reader|(hdd|ssd|sata|hard (drive|disk)) (adapter|converter)|"
          r"(usb|type-?c).{0,12}(to|->).{0,12}(sata|ide|m\.?2)|2nd (hdd|ssd) (bay|caddy)|optical bay|2\.5.{0,6}to 3\.5.{0,6}(bay|adapter|bracket|tray)|mounting (kit|bracket))\b|"
          r"^.{0,40}\b(m\.?2|ngff|ssd|nvme|sata)\b.{0,30}\bto\b.{0,40}\b(adapter|converter)\b", t) \
            and _s(r"\bssd\b|\bhdd\b|hard (drive|disk)|m\.?2|nvme|sata", t) and not _s(r"portable (ssd|hard)|external (ssd|hard)|\bnas\b", head):
        return 'Accessories'
    # a UPS is a UPS even when it says it protects a NAS
    if _s(r"^.{0,60}\b(ups|back-ups|uninterruptible)\b|\bonline ups\b|\b\d+ ?kva\b", head) and has_rating and not _s(r"splitter|\bcable\b|rack (shelf|mount)|\bmount\b", head):
        return 'UPS'
    # a conference or karaoke microphone is a microphone
    t_plain = re.sub(r"\(?\s*not an? speakers?\s*\)?", " ", t)
    mic_at, spk_at = _first(r"\b(microphones?|mic)\b", t_plain), _first(r"\bspeakers?\b|\bamplifier\b|\bsound ?bar\b", t_plain)
    if _s(r"\b(conference|karaoke|podcast|lavalier|collar)\b.{0,14}\b(microphones?|mic)\b", head) and (spk_at < 0 or mic_at < spk_at) \
            and not _s(r"(microphone|mic) (input|in|port|jack)\b|\bpa speaker\b|party|sound system|bluetooth speaker|\d+ ?w(att)?s? .{0,20}speaker|singing machine", t_plain) \
            and not _s(r"\bstand\b|\barm\b|camera|webcam|\bptz\b|without (a )?mic", head):
        return 'Microphone'
    # a speaker that takes an SD card or USB stick is a speaker; one that says speaker first is not a headset either
    if _s(r"^(?:(?!headset|headphone|earphone|earbud|monitor|laptop|webcam|controller|steering|keyboard|mouse|pen ?drive|flash drive|memory card|card reader|\btv\b|wall shelf|mount|chair|massage|adapter|converter|dongle|sound card).){0,80}"
          r"\b(speakers?|sound ?bar)\b", head) and not _s(r"(for|fit|compatible with|replacement|internal)\s.{0,30}\bspeakers?\b|\bspeakers? (for|compatible)\b.{0,30}(lenovo|asus|hp|dell|acer|msi)|\bmicrophone\b.{0,30}\bspeaker\b|\binch\b.{0,40}\bpanel\b|^\W*speakers?\b.{0,40}\b(lenovo|lenov|legion|y540|y7000|ideapad|pavilion|omen|nitro|predator|tuf|rog|vivobook|thinkpad|inspiron|latitude)\b", head):
        return 'Speakers'
    # a headset is a headset even when "microphone" is in the title
    if _s(r"^(?:(?!microphone|\bmic\b).){0,70}\b(headsets?|headphones?|over[- ]ear|over the ear)\b", head) \
            and not _s(r"(headsets?|headphones?) (stand|hook|holder|cable|adapter|splitter|cover|pads?|case|hanger)|speaker|\bvr\b|virtual reality|mixed reality|meta quest|\bquest \d|oculus|psvr|\bfor consoles?\b|mouse ?pad|\bjack\b|adapter|\bdac\b|\bmount\b|\bbundle\b|sound card|cable management", head):
        return 'Headset'
    # earphones and earbuds are headsets, not microphones or accessories, whether or not they say "mic"
    if _s(r"^.{0,60}\b(earphones?|earbuds?|ear ?buds|handsfree|neckband|in[- ]ear|on[- ]ear|buds)\b", head) \
            and not _s(r"replacement|\bcable\b|adapter|splitter|cover|\btips?\b|\bcase (for|compatible)|cotton|swab|cleaning|wax|speaker|\bmic(rophone)? only\b|\bmouse\b|keyboard|screen guard|tempered|protector|\bguard\b|glass", head):
        return 'Headset'
    # a USB, wireless or desktop microphone is a microphone; its stand, arm or cable is not
    head_ns = re.sub(r"\bno speakers?\b", " ", head)
    mic_m = _first(r"\b(microphones?|mic|mics?set)\b|\bmic(with|kit|rgb|set|usb)\b", head)
    if mic_m >= 0 and _s(r"\b(usb|condenser|wireless|wired|lavalier|lapel|handheld|studio|gaming|desktop|clip|recording|speech)\b", head[:mic_m + 12]) \
            and not _s(r"\bmic(rophone)?s? (stand|arm|boom|holder|clamp|tripod|pop|windscreen|shock|suspension|scissor)|(?<!with )(scissor|boom) arm|\bstand holder\b|sound ?card|audio adapter|usb adapter", head) \
            and not _s(r"headset|headphone|earphone|speakers?\b|webcam|camera|\bcable\b|adapter only|\bmouse\b|keyboard|\bfor (iphone|android|phone)\b|replacement|without (a )?mic|\btws\b|party|sound system", head_ns):
        return 'Microphone'
    # a Wi-Fi USB or PCIe adapter is networking gear
    if _s(r"wi[- ]?fi|wireless[- ]?n\d*|802\.11|(wireless|dual band).{0,40}\b(ac|ax)\d{3,4}\b|\b(ac|ax)\d{3,4}\b.{0,40}(wireless|dual band)|\d+ ?mbps|\bn\d{3}\b|ethernet adapter|to ethernet", head) and _s(r"\b(usb|pci(e| express)?|nano|mini)\b.{0,30}\b(adapter|dongle|card)\b|\b(adapter|dongle)\b", head) \
            and not _s(r"headset|speaker|mouse|keyboard|camera|\bhdmi\b|display|projector|\btv\b|audio|\baux\b|\bcar\b|bluetooth (receiver|transmitter)|\bcable\b|\bstand\b|\d+ ?w\b|charger|\bpower\b|with ethernet", head):
        return 'Networking'
    # a keyboard is a keyboard, unless the listing is for a part of one (keycaps, wrist rest, cover, stand)
    kb_at = _first(r"\bkeyboards?\b", t[:160])
    kb_pre = t[:kb_at + 8] if kb_at >= 0 else ""
    if kb_at >= 0 and kb_at <= 150 and _s(r"\b\d{2,3} keys\b|\b(mechanical|tkl|tenkeyless|hot[- ]?swap|tri[- ]?mode|wired|wireless|bluetooth|rgb|gaming|standard|membrane|numeric)\b", t[:160]) \
            and not _s(r"keycaps?,|keycaps? (set|for|only)|\bset of \d+ keycaps|\bpbt keycaps|wrist rest|palm rest|\bcover\b|\bskin\b|protector|\bstand\b|\btray\b|clean|puller|lube|stabili[sz]er|sticker|holder|\bdesk\b|\bmat\b|\bpad\b|\bmouse\b|\bcable\b", kb_pre) \
            and not _s(r"mouse ?pad|mousepad|desk ?mat|\bmat\b|shortcut|keycaps?,|keycaps? (set|for|only)|pbt keycaps|converter|adapter", head) \
            and not _s(r"keycaps?\b.{0,120}\bfor (mechanical )?keyboards?|\bkey set\b", t[:160]) \
            and not _s(r"\bfor (macbook|laptop|ipad|tablet)\b|\bkeycaps? set\b|\bcore ?i[3579]|ryzen|\d+ ?gb ram|\bssd\b|\bcpu\b|desktop (pc|computer)|speakers?\b|arm ?rest|cushion|\bchair\b|elbow", t[:160]):
        return 'Keyboard'
    # a gaming, office or executive chair is a chair; its arm pads, cover, wheels or cushion are not
    if _s(r"^.{0,60}\b(gaming|office|executive|ergonomic|racing|massage|revolving|swivel) chairs?\b", head) \
            and not _s(r"arm ?rest|\bpads?\b|cushion|\bcover\b|\bmat\b|wheels?|casters?|bean ?bag|gas (lift|cylinder)|lumbar|pillow|\bbag\b|\bfoam\b.{0,20}\bfilled\b|\bfor (gaming|office) chairs?\b|\bstand\b", head):
        return 'Gaming Chair'
    # a graphics card is a graphics card even when its title says DDR3/DDR4
    if (_s(r"graphics? card|graphic card|\bquadro\b|\bnvs ?\d{3}\b", head) or (_s(r"\bgt ?-?\d{3,4}\b", head) and _s(r"nvidia|gddr|pci ?express|geforce|\blp\b|low profile|\b\d+ ?gd\d", t))) \
            and not _s(r"laptop|notebook|desktop|\bpc\b|computer|assembled|\bfan\b|cooler|bracket|holder|stand|cable|riser|adapter|backplate|heat ?sink|(gpu|graphics card|vga) support|support (bracket|stand)|dimm|memory kit|\bkit\b", t) \
            and not (_FK_GPU.search(t) or _FK_SSD.search(t)):
        return 'Graphics Card'
    # a motherboard named by chipset code and board size, with no memory size or speed in the title
    if _s(r"\b[abhwxzq]\d{2,3}e?m?(-[a-z0-9]+)?\b|\btrx50\b|\bwrx90\b", head) and _s(r"\bddr[345]\b", head) \
            and (len(t.split()) <= 9 or _s(r"\b(micro ?atx|e?-?atx|mini[- ]itx|matx)\b|\baorus\b|\bpro ws\b|\bga-[a-z0-9]+|\bprime\b|\btuf\b|\bwifi|\bmoth[a-z]{3,8}\b|taichi|phantom gaming|steel legend|tomahawk|mortar", t)) \
            and not _s(r"\b\d+ ?gb\b|\bmhz\b|\bcl\d{2}\b|sodimm|dimm|\bram\b|memory|\bkit\b|\bcombo\b|processor|\bcpu\b", t):
        return 'Motherboard'
    # a fan is a fan whatever it is "for": the fan word comes before any case word
    fan_m = _c(r"\bfans?\b", 0).search(head)
    fan_at = fan_m.start() if fan_m else -1
    if fan_at >= 0 and not _s(r"motherboard|processor|\bram\b|\bkit\b|\bcombo\b|\+|\bgb\b|\bssd\b|graphics?|\bcard\b|core ?i[3579]|ryzen|\bi[3579]-?\d{3,5}|xeon|\bpc set\b|monitor|\b(cabinet|chassis|computer case|pc case|mid[- ]tower)\b", head[:fan_at]) and not _s(r"fan not (included|supplied|provided)|without (cpu )?(fan|cooler)|\bno (cpu )?(fan|cooler)\b|w/o (fan|cooler)|cooler not", t) and (_first(r"\b(cabinet|chassis|computer case|pc case|mid[- ]tower)\b", t) < 0 or fan_at < _first(r"\b(cabinet|chassis|computer case|pc case|mid[- ]tower)\b", t)) \
            and not _s(r"cooling pad|laptop stand|\bcase with\b|cabinet with|\b\d+ fans? (included|pre-?installed)|desk fan|table fan|ceiling|exhaust fan|kitchen|\bups\b|speaker|power supply|smps|graphics card|graphic card|fan card|\b(rtx|gtx|rx|arc) ?\d|\bpsu\b|\bwatts?\b|motherboard|\bfans? case\b|tempered glass|usb [23]\.\d|pre-?installed|\bmid[- ]tower|\b(micro ?atx|mini[- ]itx)\b|nvme|adapter|\bps[45]\b|playstation|xbox|nintendo|\bswitch\b|console|steam ?deck|\bbbq\b|wood stove|\bblower\b|aquarium|hair", head) \
            and (_first(r"\b(paste|grease|compound)\b", head) < 0 or fan_at < _first(r"\b(paste|grease|compound)\b", head)):
        return 'Fans & Cooling'
    # a water or liquid CPU cooler is cooling, not a processor
    if _s(r"\b(water|liquid|aio) cooler\b|\bcooler\b.{0,30}\b(aio|liquid|water|radiator)\b|masterliquid|\bcpu (water|liquid) cooler\b", head) and not _s(r"laptop|desktop pc|all[- ]?in[- ]?one pc|motherboard|\bups\b|\b(case|cabinet|chassis|mid[- ]tower)\b|paste|thermal|compound", head):
        return 'Fans & Cooling'
    # a CPU air cooler is cooling, not a processor: the cooler noun comes before any processor model
    if _s(r"^(?:(?!ryzen|core ?i[3579]|\bi[3579][- ]?\d{4,5}|xeon|athlon|pentium|celeron|threadripper|\bwith\b).){0,60}\b((cpu|processor)[- ](air )?cooler|air (tower )?cooler|tower cooler|heat ?sink fan)\b", t) \
            and not _s(r"laptop|desktop pc|motherboard|\bups\b|thermal paste", head):
        return 'Fans & Cooling'
    # thermal pads, adhesive and compound are thermal paste, not fans
    if _s(r"\bthermal (pads?|adhesive|compound|conductive|grease|paste)\b|thermal grizzly|duronaut|kryonaut|\bcpu paste\b|\b(silicone|sillicon|silicon) pad\b|thermal conductivity pad", head) and not _s(r"\bfan\b|cooler|laptop cooling|cooling pad with|\bpreapplied\b|pre-applied", head):
        return 'Thermal Paste'
    # accessories for a console are not games
    if _s(r"\b(xbox|ps[45]|playstation|nintendo|switch)\b.{0,60}\baccessor(y|ies)\b|\baccessor(y|ies)\b.{0,40}\b(xbox|ps[45]|playstation|nintendo|switch)\b|\bhandheld\b.{0,40}\b(game station|game console|console)\b|\bgame station\b", t[:140]) \
            and not _s(r"\bgames?\b.{0,20}(disc|cd|edition)|\bdisc\b|ryzen|\bcore\b|\bintel\b|\bultra [579]\b|snapdragon|msi claw|rog ally|legion go|steam ?deck", t[:140]):
        return 'Gaming Accessories'
    # keyboard-and-mouse sets are filed with keyboards
    if (_s(r"\bkeyboard\b.{0,40}\bmouse\b|\bmouse\b.{0,40}\bkeyboard\b|\b(keyboard|mouse)\b.{0,30}\bcombo\b|\bgaming combo\b(?=.*\bkeyboard\b)", head)
            or (_s(r"\bcombo\b", head) and _s(r"keyboard|keystrokes|\bkeys\b", t) and _s(r"\bmouse\b|\bdpi\b|optical", t))) \
            and not _s(r"mouse ?pad|\bmat\b|\bstand\b|\bcover\b|wrist|laptop (sleeve|bag)|\bhub\b|\bdock\b|tray|chair|\bdesk\b|shelf|organi[sz]er|holder|converter|\bcable\b|\bconnector\b|adapter|clean|bundle|core ?i[3579]|\bi[3579]-\d|\bram\b|\bssd\b|monitor|desktop computer", head):
        return 'Keyboard'
    return None


def _audit_fixes(t):
    """Listings the October 2026 live audit found in the wrong place; checked before the general rules."""
    # sixth sweep (27 October): things that only say they work with a laptop, desktop, motherboard or cabinet
    if _s(r"\b(pen ?drive|otg drive|flash drive)\b", t) and not _s(r"\d+\s?gb ram|ryzen|\bcore\s?i\d|\bi[3579]-\d{3,5}|windows 1\d|splitter|enclosure|casing|\bhub\b|reader|pendrive usb adapter|wi-?fi|bluetooth", t):
        return 'Pen Drive'
    if _s(r"^.{0,60}\b(usb|type[- ]?[ac])\b.{0,25}\b(converter|adapter|otg connector|hub)\b", t) and not _s(r"\d+\s?gb ram|ryzen|\bcore\s?i\d|monitor\b.{0,30}\d{2,3}\s?hz|graphics card|motherboard|"
            r"wi-?fi|wireless|bluetooth|\blan\b|ethernet|network|dongle|\bmbps\b|802\.11|archer|antenna|\bax\d{3,4}\b|dual band|\bmonitor\b|microphone|\bmic\b|headset|headphone|speaker|camera", t):
        return 'Accessories'
    if _s(r"^\W*speaker\b.{0,40}(legion|y540|y7000|ideapad|pavilion|omen|nitro|predator|tuf|rog|vivobook)|laptop (internal|replacement) speakers?\b|"
          r"internal speakers? (compatible )?for|speaker (compatible )?for (lenovo|asus|hp|dell|acer|msi)\b|speaker[- ]set[- ]left", t):
        return 'Accessories'
    if _s(r"\bsound ?bar\b", t) and not _s(r"\bmonitor\b.{0,30}\d{2,3}\s?hz|\btv\b|television|\bcore\s?i\d|ryzen|intel evo|\d+\s?gb\s?/\s?\d+\s?(gb|tb)|laptop\b.{0,20}(16|32)\s?gb", t):
        return 'Speakers'
    if _s(r"^\W*epos\b|\b(wired|usb-c|type-c) (earphones?|earbuds|headset)\b|\bchromebook certified\b", t) and not _s(r"laptop\b.{0,40}(ryzen|core|intel|\d+\s?gb ram)", t):
        return 'Headset'
    if _s(r"\bfor (nintendo )?switch\b|switch oled|\bns-\d{4}\b", t) and _s(r"\bkit\b|\bcase\b|accessor|\bgrip\b|cover|strap|sportwear|\bstand\b|kickstand|\bdock\b", t) \
            and not _s(r"\bgames?\b|edition|cartridge|game-key", t):
        return 'Gaming Accessories'
    if _s(r"\b(tv|android) box\b|mini pc box|android (tv|v?\d)|amlogic|allwinner|\bh616\b|kitkat", t) and not _s(r"video game|retro|gamepad|\bgames\b|game (box|stick)|console|wi-?fi adapter|dongle|ryzen|\bcore\s?i\d|laptop|\bloq\b", t):
        return 'Other'
    if _s(r"^.{0,40}\b\d+\s?(gb|tb)\b.{0,40}\bfor\b.{0,40}(all in one pc|desktop|surveillance|servers?|network attached)", t) and not _s(r"\bram\b|ddr\d|\bssd\b|solid state|nvme|m\.2|ryzen|\bcore\s?i\d", t):
        return 'HDD'
    if _s(r"motor driver|h-bridge|l298n|arduino|raspberry pi|breadboard|eeprom|programmer ch341|ch341a|bios writer|spi flash|hobby kit", t) \
            and not _s(r"camera|webcam|\bfan\b|cooling|case for|enclosure|microphone|\bmic\b|headset|cable|adapter|dongle|wi-?fi", t):
        return 'Other'
    if _s(r"diagnostic card|post card|debug card", t) and _s(r"motherboard|\bpc\b|\bpci", t):
        return 'Accessories'
    if _s(r"(keyboard|mouse).{0,40}\bcombo\b|\bcombo\b.{0,40}(keyboard|mouse)|\bgaming combo\b|\d in 1 combo\b", t) and _s(r"combo motherboard|motherboard$", t):
        return 'Keyboard'
    if _s(r"^.{0,60}\bprocessor\b.{0,40}\bcore\s?i[3579][- ]\d{3,5}|\bcore\s?i[3579][- ]\d{3,5}\b.{0,60}\bprocessor designed for", t) and not _s(r"\d+\s?gb (ddr\d )?ram|motherboard (kit|combo)|\+ ?\d+\s?gb", t):
        return 'Processor/CPU'
    if _s(r"\bcctv\b|\bled (signage|strip)|strip lights|\b\d+ ?channel\b.{0,30}power supply|\b(12|5|24) ?v(olt)? ?(dc)?\b.{0,20}\b\d+(\.\d+)? ?a(mp(ere)?s?)?\b|\b\d{2,4} ?ma\b|\bdc[- ]\d+(\.\d)?a\b|"
          r"piano|portable keyboards|industrial smps|\badaptor\b|5v5a", t) and _s(r"smps|power supply|power adapt(or|er)|\bpsu\b|\b\d+(\.\d+)? ?a(mp(ere)?s?)?\b.{0,15}adapt", t) \
            and not _s(r"\b80 ?plus\b|\batx\b|pcie|6\+2|modular|\b[4-9]\d0 ?w(att)?s?\b|\b1[0-9]{3} ?w|\bups\b|uninterruptible|\bfan\b|charging (station|dock)|dualsense|controller|"
                  r"racing|motion|wi-?fi|router|laptop|notebook|multi-?tips?|\bsound ?bar\b|motherboard|graphics card|enclosure|docking|\bhdd\b|hard drive", t):
        return 'Other'
    if _s(r"wall cabinet|multi[- ]?purpose cabinet|wardrobe|closet|double door|kitchen|\bbbq\b|wood stove|motion sensor (night )?light|\bnight lamp\b", t) \
            and not _s(r"chair|graphics card|geforce|\brtx\b|radeon|headset|keyboard|\bmouse\b", t):
        return 'Other'
    if _s(r"cabinet cooler|radiator cabinet cooler", t) and _s(r"\bfan\b|cooling", t):
        return 'Fans & Cooling'
    if _s(r"\bnas (computer )?case\b|small form factor .{0,20}case\b", t):
        return 'PC Case/Chassis'
    if _s(r"degreaser|stain remover|kitchen chimney|kitchen organi[sz]er|airtight|hair straightener|straightener comb|coat hanger|lens cleaning wipes|"
          r"badminton|cricut|vinyl permanent|doorbell|\b(dash|desk) ?(&|and)? ?(lap|desk)? ?.{0,10}usb .{0,20}fan\b|usb (dual head |twin ?breeze |rotatable )?fan\b.{0,40}(dash|desk|lap)", t):
        return 'Other'
    # a laptop named by its line, with a processor and no sign of a desktop
    if _LAPTOP_LINE.search(t) and _s(r"ryzen|core|intel|snapdragon|\bm[1-5]\b|ultra", t) \
            and not _s(r"desktop|tower|all[- ]?in[- ]?one|\baio\b|monitor\b(?!.{0,6}(stand|arm))|\bbag\b|sleeve|skin|cover|keyboard|charger|adapter|battery|screen guard|backpack|\bfan\b|cooler|cooling|"
            r"motherboard|\bmouse\b|2\d(\.\d)? inch screen", t):
        return 'Gaming Laptop'
    # a hard drive that says it is for a desktop PC
    if _s(r"internal hard (drive|disk)|\bhdd\b", t[:70]) and _s(r"\b\d+\s?(tb|gb)\b", t) and not _s(r"ryzen|core|\bi[3579]\b|snapdragon|ultra|laptop\b.{0,30}(windows|win\s?1\d)|enclosure|casing|case\b|dock|caddy|cable|"
                r"shock resistant|\bnas\b|network attached|diskstation", t):
        return 'HDD'
    # a monitor whose port list says "Headphone" or "Speaker" is still a monitor
    if _s(r"^.{0,60}\b(gaming |curved |ips |oled |4k |business )?monitor\b", t) and _s(r"\d{2}(\.\d)?\s?(inch|\"|cm)|\d{2,3}\s?hz", t) \
            and not _s(r"monitor (stand|arm|mount|light|riser|cable|adapter|bracket)|stand for|light ?bar|mounting|webcam|\bmic\b|microphone|headset with|"
                  r"pc set|computer set|desktop (pc|computer)|gaming pc|\bcore\s?i\d|\bi[3579][- ]\d{3,5}|\bryzen\b|\d+\s?gb ram|\bcpu\b", t):
        return 'Monitor'
    # panels named by size and panel type only ("Samsung Odyssey G5 ... (32 inch) Curved ... VA Panel ... Ports-HDMI,DP,Headphone")
    if _s(r"\d{2}(\.\d)?\s?inch\)?.{0,60}\b(va|ips|tn) panel\b", t) and not _s(r"laptop|notebook|\bcore\s?i\d|ryzen|\btv\b|television|tablet|projector", t):
        return 'Monitor'
    if _s(r"\b(rode|shure|audio-technica|blue yeti|hyperx quadcast|fifine|maono|boya)\b.{0,60}microphone|^.{0,50}\b(usb|condenser|studio|podcast|gaming|dynamic) (mic|microphone)\b", t) \
            and not _s(r"(mic|microphone) (stand|arm|holder|cable|pop filter|windscreen|foam|cover|clip|mount)\b|stand for (mic|microphone)|headset|headphone|earphone|webcam|speaker|\bcable\b", t[:60]):
        return 'Microphone'
    if _s(r"keyboard switches|(linear|tactile|clicky) switches|\bkeycaps?\b(?!.{0,20}keyboard)", t) and not _s(r"mechanical keyboard|gaming keyboard|\bkeyboard\b.{0,20}(with|rgb)", t):
        return 'Keyboard'
    if _s(r"liquid metal|thermal conductivity paste|conductonaut", t) and not _s(r"cooler|\bfan\b|graphics card|\bgpu\b|\brtx\b|laptop", t):
        return 'Thermal Paste'
    if _s(r"thrustmaster|hotas|flight (yoke|stick|throttle|pedals?)|rudder pedals|game ?stick\b|retro (game|gaming) console|tca (officer|captain)", t) and not _s(r"cover|stand for|mount for|headset|headphone", t):
        return 'Gaming Accessories'
    if _s(r"hdmi (splitter|switch|cable|extender)|displayport cable|^\W*\S+( \S+)? xlr (cable|cble)|\bdp cable|cable (set|combs?)|sleeved (extension )?cable|extension cable kit", t) \
            and not _s(r"monitor\b.{0,40}\d{2,3}\s?hz|\bcore\s?i\d|\bi[3579]-\d{3,5}|ryzen|\d+\s?gb (ddr\d )?ram", t):
        return 'Accessories'
    if _s(r"pro-?blade|ssd mag\b", t):
        return 'SSD'
    if _s(r"chair mat\b|mat for (rolling|office) chairs?", t):
        return 'Accessories'
    # a desktop SMPS ("SMPS 200W PS3 Power Supply | 20+4 Pin") is still a power supply, cord included or not
    if _s(r"\b(smps|power supply)\b", t[:80]) and _s(r"20\s?\+\s?4 ?pin|\batx\b", t) and not _s(r"cable|extension|adapter|convert|tester|bracket|cabinet|\bcase\b|tower|chassis", t[:80]):
        return 'Power Supply'
    if _s(r"power cord|power supply cable", t) and not _s(r"\bups\b.{0,20}(va|watt)|\d{3,4}\s?va|ps[345]|playstation|xbox|nintendo", t):
        return 'Accessories'
    # Flipkart desktop listings read like laptops: "(8 GB DDR3/500 GB/Windows 10 Pro/1 GB/18.5 Inch Screen"
    if _s(r"\b(1[89]|2[0-9])(\.\d)? inch screen\b", t) and not _s(r"laptop|notebook|\bthin and light\b|tablet", t):
        return 'Desktop PC'
    # Flipkart's "... 200 Watts Computer PSU with 2 SATA Cables" ending also lands on LED controllers, mains cords and CCTV
    # adapters; only a head that is itself a PC power supply keeps it in power supplies.
    m = re.search(r"\d+ watts (computer |gaming |server )?psu with \d+ sata cables", t, A)
    if m:
        head = t[:m.start()]
        if _s(r"\batx\b|80\s?\+|80 plus|bronze|gold|platinum|modular", head): return 'Power Supply'
        if _s(r"(power|mains|ac) (cable|cord|lead)|cable cord|power cable|vga cable|hdmi cable|video cable", head): return 'Accessories'
        if _s(r"\bled\b|cctv|dimmer|din rail|\bvdc\b|\d+\s?v(olt|alt)?s?\b|\d+(\.\d+)?\s?a(mp)?s?\b|adapt[eo]r|charger|transformer|controller|strip|rainproof|"
              r"panel mount|regulated|mean ?well|\blrs-|\bmdr-|converter|dc[- ]?dc|channel", head) \
                and not _s(r"\batx\b|80\s?\+|80 plus|bronze|gold|platinum|modular", head):
            return 'Other'
        return 'Power Supply'
    # Flipkart's "... Cabinet Compatible with Computer" ending on hooks, drawers and brushes
    m = re.search(r"\bcabinet compatible with (computer|gaming console)", t, A)
    if m and not _s(r"\batx\b|tower|gaming cabinet|airflow|tempered glass|\bargb\b|\brgb\b|\bitx\b|mesh|\bcase\b|pc cabinet", t[:m.start()]):
        head = t[:m.start()]
        if _s(r"\bmat\b|desk ?pad|mouse ?pad|workspace pad", head): return 'Mousepad'
        if _s(r"\bfan\b|cooler", head): return 'Fans & Cooling'
        return 'Accessories' if _s(r"keyboard|cleaning|brush", head) else 'Other'
    # parts and add-ons sold for a product, not the product
    if _s(r"anti[- ]?sag (bracket|support|stand)|vertical (gpu |graphics card )?(bracket|mount)( kit)?|gpu (support )?(holder|bracket|stand)|graphics card (holder|support bracket|bracket)|"
          r"upright gpu kit|\bnvlink\b|\bsli bridge|gpu bridge", t) \
            and not _s(r"gddr\d|\d+\s?gb\b.{0,20}graphics card|motherboard|tower|cabinet|\bcase\b|chassis", t):
        return 'Accessories'
    if _s(r"hard disk skin|hdd skin|(sata|sas) (data )?cable|hdd cable|ssd (adapter|bracket|mounting)|m\.?2 (nvme )?(adapter|converter)|nvme (adapter|converter)|"
          r"(ssd|hdd|nvme) (dock|enclosure|external case)|external case.{0,20}(hdd|ssd)|2\.5 to 3\.5", t) and not _s(r"\b\d+\s?(gb|tb)\b.{0,30}(internal|external) (ssd|hard)|portable ssd|external hard drive\b(?!.{0,10}(case|enclosure))", t):
        return 'Accessories'
    if _s(r"chair cover|gas lift (cylinder|replacement)|replacement.{0,20}gas (lift|cylinder)|chair (cylinder|wheels?|castors?)|armrest pads?|seat (cushion|slipcover)|cushion set", t) and not _s(r"^\W*\S+( \S+)? (gaming|office|ergonomic) chair\b(?!.{0,6}cover)", t) \
            and not _s(r"lumbar support|big and tall|executive (office )?chair|bis certified|\d+ years? warranty|tilt lock", t):
        return 'Accessories'
    if _s(r"screen guard|tempered glass|screen protector", t) and _s(r"earbud|airpods|watch|phone|mobile|tab\b|tablet", t):
        return 'Other'
    if _s(r"laptop speaker replacement|speaker replacement for|optical (splitter|adapter)|toslink", t):
        return 'Accessories'
    if _s(r"\bqsfp|\bsfp\+?\b.{0,20}(cable|module)|interconnect cable|dac cable", t):
        return 'Networking'
    if _s(r"replacement battery|laptop battery|battery for (hp|dell|lenovo|asus|acer)", t) and not _s(r"\bups\b|inverter", t):
        return 'Accessories'
    if _s(r"usb (2|3)\S* header|header (port|cable)|pci rear panel|power (sharing )?cable.{0,40}(atx|eps|pin)|\d+[- ]pin (male|female) to", t) and not _s(r"\bpsu\b.{0,10}with|power supply (unit|\d)", t[:40]):
        return 'Accessories'
    if _s(r"mouse.{0,15}keyboard combo|keyboard.{0,15}mouse combo", t) and _s(r"combo motherboard", t):
        return 'Keyboard'
    if _s(r"(bluetooth|wireless|wired) (headphones?|earphones?|neckband)|headphones?\b.{0,30}(sd card|fm)", t) and _s(r"sd card", t):
        return 'Headset'
    if _s(r"t-?1000s|ws281\d|pixel (led )?controller|led strip controller|dimmer|dimming controller", t) and not _s(r"\bfan|cooler|argb|\brgb\b.{0,20}(fan|cooler)", t):
        return 'Other'
    # workstation and bare graphics cards ("NVIDIA RTX PRO 6000 Blackwell Workstation Edition 96GB") are not PCs
    if not _FK_GPU.search(t) and _s(r"graphics? card|\bgpu\b|video card", t) and _s(r"gddr\d|\b\d{1,2}\s?gb\b|quadro|firepro|rtx (pro|a\d{3,4})", t) \
            and not _s(r"\b\d+\s?gb\s?(ram|ddr\d)|\bram\b|\bssd\b|\bhdd\b|windows|win ?1[01]|mini pc|\bnuc\b|gaming pc|desktop pc\s*(\||,|with)|laptop|notebook|motherboard|cooler|fan\b.{0,10}cool|holder|bracket\b(?! included)|riser|cable|\bstand\b|support|converter", t):
        return 'Graphics Card'
    if _s(r"desktop pc processor|\bprocessor\b.{0,20}\b\d+ core cpu", t) and _s(_CPU, t[:40]) and not _s(_RAM_SIZE, t):
        return 'Processor/CPU'
    # Flipkart's "... Cabinet with USB 2.0 and USB 3.0 Ports Compatible with Computer" ending on bins, pens and organisers
    m = re.search(r"cabinet with usb 2\.?\s?0( and usb 3\.?\s?0)? ports compatible with (computer|gaming console)", t, A)
    if m:
        head = t[:m.start()]
        if _s(r"\bmat\b|desk ?pad|mouse ?pad|workspace pad", head): return 'Mousepad'
        if _s(r"\bbin\b|\bbox\b|laser|\bpen\b|organi[sz]er|divider|presenter|clicker|remote|holder|\btray\b|multi ?purpose", head): return 'Other'
    m = _FK_CPU.search(t)
    if m:
        head = t[:m.start()]
        real = _s(r"ryzen|core\s?i[3579]|\bi[3579][- ]?\d{3,5}|core 2|xeon|pentium|celeron|athlon|threadripper|core\s?ultra", head)
        return 'Processor/CPU' if real else 'Gaming Accessories' if _s(r"\bvr\b|virtual reality|3d glasses", head) else 'Other'
    m = _FK_BOARD.search(t)
    if m:
        head = t[:m.start()]
        if _s(r"diagnostic|tester|analy[sz]er|debug card|post card", head): return 'Accessories'
        if _s(r"motherboard|\b[abhxz]\d{2,3}[a-z]?\b|\blga\b", head): return 'Motherboard'
        return 'Gaming Accessories' if _s(r"\bvr\b|virtual reality|3d glasses", head) else 'Other'
    # bare power supply circuit boards and 12 V adapters are electronics spares, not PC power supplies
    if _s(r"power supply (board|pcb|module|circuit)|smps (bare )?circuit|bare circuit|bread ?board power|\bpcb\b.{0,30}(smps|power supply)|"
          r"\d+\s?v(olts?)? \d+(\.\d+)?\s?a(mps?)?\b.{0,40}(dc )?(power )?(adapter|adaptor)|dc power (adapter|adaptor)|"
          r"(smps|power supply|adapter|adaptor|led driver).{0,60}(\b\d+(\.\d+)?\s?v\b[ ,]{0,3}\d+(\.\d+)?\s?a(mp)?\b|\b\d+(\.\d+)?\s?a(mp)?\b[ ,]{0,3}\d+(\.\d+)?\s?v\b|\d+v,\s?\d+v)|"
          r"(\b\d+(\.\d+)?\s?v\b[ ,]{0,3}\d+(\.\d+)?\s?a(mp)?\b|\b\d+(\.\d+)?\s?a(mp)?\b[ ,]{0,3}\d+(\.\d+)?\s?v\b).{0,60}(smps|power supply|adapter|adaptor|led driver)|"
          r"(smps|power supply).{0,40}(cctv|led strip|ro water|purifier)|led driver|\d+v\s?\d+\s?amp|\b\d+\s?ch(annel)? smps", t) and not _s(r"cooling fan|\bfan\b.{0,10}cooler|\bups\b|battery backup", t) \
            and not _s(r"\batx\b|\b[3-9]\d0\s?w(att)?\b|\b1\d{3}\s?w(att)?\b|80\s?\+|80 plus|modular|pcie|pci-e|6\+2|4\+4|bronze|gold", t):
        return 'Other'
    if _s(r"thermal (silicone |silicon |conductive |cunductive )?(pads?|putty)\b|conductive pad|\btg putty\b|fever patch", t) and not _s(r"laptop stand", t):
        return 'Thermal Paste'
    if _s(r"gaming (surface )?mat\b|gaminig mat|desk ?(pad|mat)\b|workspace mat|surface mat", t) and not _s(r"chair|cabinet with (fan|glass)", t[:30]):
        return 'Mousepad'
    cpu_first = _s(_CPU, t[:40]) and 0 <= t.find("processor") < t.find("fan")
    gpu_card = _s(r"\bgddr\d|\d+\s?gb\b.{0,30}(graphics|video) card|(graphics|video) card.{0,60}(\d+\s?gb|pci express|\d+ bit)", t)
    if _s(_COOLING_FAN, t) and not _s(_TOWER, t) and not _s(_RAM_SIZE, t) and not cpu_first and not gpu_card \
            and not _s(r"\bups\b|inverter|table fan|ceiling fan|pedestal|air purifier|neck fan|enclosure|thermal (paste|compound|grease)|power supply|\bpsu\b|\d{3}\s?w\b|"
                       r"\bps[2345]\b|playstation|xbox|nintendo|\bswitch\b|motherboard (combo|kit)|combo kit|\bkit\b.{0,40}(processor|\bi[3579]\b)", t):
        return 'Fans & Cooling'
    if _s(r"keyboard (cover|skin|protector)|webcam (privacy )?cover|camera privacy cover|privacy cover for|hard (drive|disk) (bay )?caddy|"
          r"2nd hard drive|hard disk case|hdd (enclosure|caddy)|ssd enclosure", t) \
            and not (_s(r"\bweb ?cam(era)?\b", t[:40]) and _s(r"\b(1080p|720p|2k|4k|qhd|fhd|full hd|microphone)\b", t)):
        return 'Accessories'
    if _s(r"\b\d+\s?(gb|tb)\b.{0,80}(all in one pc'?s|surveillance systems)", t) and _s(r"sata|internal|hard|\bhdd\b|\bintern", t):
        return 'SSD' if _s(r"\bssd\b|solid state", t) else 'HDD'
    if _s(r"\bnas\b.{0,30}(internal )?(hard (disk )?drive|\bhdd\b|\bssd\b|solid state)|(hard (disk|drive)|\bhdd\b).{0,30}\bnas\b|ironwolf|\bwd red\b|red pro\b.{0,40}hard", t) \
            and not _s(r"diskstation|\bbay\b|enclosure|\bds\d{3,4}|\bts-\d", t):
        return 'SSD' if _s(r"\bssd\b|solid state", t) else 'HDD'
    if _s(r"^\s*\S+\s+bluetooth speaker|\bbluetooth speaker\b.{0,30}(sd card|aux|stereo)", t):
        return 'Speakers'
    if _s(r"\bwebcam\b", t[:70]) and not _s(r"webcam cover|privacy cover for", t) and not _s(r"\bmonitor\b", t[:70]):
        return 'Webcam'
    if _s(r"\bmicrophone\s*$", t) and _s(r"\bmic\b|selfie|wireless", t):
        return 'Microphone'
    if _s(r"\b(intel )?(core )?i[3579]\s?\(?\d{4}\)?\b.{0,40}processor for (h\d{2}|[abhxz]\d{3}|lga|am\d)|processor for (h\d{2}|[abhxz]\d{3}) (board|chipset|motherboard)", t) \
            and not _s(_RAM_SIZE, t):
        return 'Processor/CPU'
    return None


# What the general rules could not place lands in "Components". These narrow rules look at that leftover pile only,
# so a listing the main rules already placed can never be moved by them. First match wins.
_NOT_PC = r"laptop|notebook|phone|\btablet\b|projector|\btv\b|printer"
_RESCUE = [
    # not PC products at all (car care, food, clothing, kitchen, adhesives, books, phone screen guards, order-entry rows); "Other" is dropped
    ('Other', r"car (scratch|paint|wash)|sticker (&|and) decal|vanilla|\bextract\b.{0,30}\bml\b|thermo gel|pain relief|solder(ing)? (paste|flux)|\brosin\b|\bbuzzer\b|rechargeable battery|emergency bulb|anti-?seize|lubricant|"
              r"power station|refrigerator|\bfridge\b|(food|vegetable|electric) chopper|loctite|\bacrylic\b.{0,20}adhesive|exam preparation|night ?dress|nighty|coin cell|waterproof glue|sealant|"
              r"photography (light )?reflector|\bgimbal\b|selfie (stick|gimbal)|led coasters?|guitar practice|iron-?on|\bnfc ?card\b|metal card|watch (travel )?(case|roll)|^\W*custom pc( product)?\b|"
              r"mobile repairing|chip level|prompt engineering|maintenance technician book|video course|boron nitride|mobile cleaning solution|automotive|"
              r"(screen guard|screen protector|tempered glass).{0,60}(redmi|realme|narzo|huawei|matepad|\bpad\b|phone|mobile|iphone|galaxy)", None, None),
    # more listings that are not PC products: order-entry rows, printer ink, craft-cutter blades, watches, tablets, projectors, recorders,
    # shop equipment, chemicals, books, cufflinks, gimbals, drinks bottles, floor mats, meanwell supplies, inverters
    ('Other', r"^\W*(beginners|matrix|starter|titanium|budget|office|gaming) pc \d\b|\bink\b.{0,20}\b(canon|hp|epson|brother)\b|^\W*asv ink|\bcircuit (deep-point|engraving|knife)|galaxy watch|\blenovo tab\b|"
              r"pixaplay|prejector|\bprojector\b|voice recorder|currency counter|note counter|\btvs msp\b|lamination machine|wd-40|rubbing alcohol|zero to mastery|cufflinks|sealing strip|anti-collision|"
              r"\bmeanwell\b|\blrs-\d|\bluminous\b|portuguese|\bhohem\b|isteady|hydrator|floor mat|steadymat|\bc clip\b", None, None),
    # games whose title lost the console word or carries only an edition or a year
    ('Games', r"\((day (1|one)|special|ace|standard|deluxe|limited|collector.s) edition\)|day (1|one) edition|\bedition \| (playstation|xbox|nintendo)|\bfor (ps5|xbox series x)\b|\(ps5\)\s*$|^\W*ps5 \w|"
              r"\b(xbox( 360)?|nintendo)\b[^|]{0,14}\(\d{4}\)|\bnintendo eshop\b|^\W*nintendo (princess|mario|zelda|pokemon)|\bastro bot\b|^\W*xbox 360\b", None,
     r"\bconsole\b|\bskin\b|decal|\bkit\b|\bcase\b|\bstand\b|charger|controller|headset|\bcable\b|adapter|hdmi|cooling|\bdock\b|\bgrip\b|\bbag\b|cover|\bfan\b|\bssd\b|\bdrive\b|\bcamera\b|\bmouse\b|keyboard|\d+ ?gb with|\bgs5\b|retro|game ?stick"),
    ('Fans & Cooling', r"\bacfan\d+|\bacfre\d+|hyper 212|\bak\d{3}\b|\barctic (f|p|bionix)\d{2}\b|freezer 4u|\bsst-ff\d+", None, None),
    ('Accessories', r"\bsst-ecm\d+|ear ?cushions?|lube (brush|combo kit)|switch opener|\bbracket\b|\btype ?-?c to \d ?x ?usb", None, None),
    ('PC Case/Chassis', r"^\W*circle (furious|elegantor|defender)\b|\bmeshify\b|fabric mood|\bdivider \d{3}\b|\bsst-(rc|ls|nb|pi)\d{2}", None, r"\bkit\b|accessor|side panel|riser|\bfilter\b|multibracket"),
    ('Graphics Card', r"\bgv-[nr]\d{3,4}|pci_e.{0,10}gddr", None, None),
    ('Processor/CPU', r"\b(core|ryzen)\b.{0,40}\bproces+or\b", None, None),
    ('Power Supply', r"^\W*antec cx\d{3}", None, None),
    ('Speakers', r"^\W*spk\b|\bedifier r\d{2}\b", None, None),
    ('Headset', r"headbug|tuf gaming h\d|\bearpods\b|\btune (beam|buds|\d)|nothing ear|edifier w\d{3}|logitech (zone vibe|h\d{3}|g733)|true wireless|linkbuds|on the ear|fone de ouvido|\bphilips (audio )?ta[eh]\d", None, None),
    ('Keyboard', r"aula hero 68|redragon k\d{3}|mechanical numpad|gaming combo kit", None, None),
    # 2 January 2027: case and desk add-ons that the general rules leave in the catch-all
    ('Accessories', r"\b(a?rgb|pwm and rgb|link system|powered universal) hub\b|\brgb convertor\b|\b(leds?|rgb|d-rgb|argb) strip\b|\bmesh kit\b|\bside panel\b"
                    r"|\blcd (screen |panel )?kit\b|\buniversal (lcd )?screen\b|\busb receiver\b|\bstylus\b|\btool ?kit\b|\bmultibracket\b", None,
     r"\bcontroller\b|keyboard|\bmouse\b(?!.{0,20}receiver)|monitor|\bfans?\b"),
    ('Fans & Cooling', r"\btubing\b|\bpush to connect fittings\b|\bpush connects\b.{0,20}\bfittings\b", None, None),
    ('Networking', r"network interface card|\busb-ac\d+|\bdeco m\d", None, None),
    ('Gaming Accessories', r"xscreen|(racing )?simulator wheel|driving force|racing gaming wheel|hand brake|chargeplay|(norzic|nitho).{0,20}charging station|dust[- ]?proof (silicone )?kit|vinyl skin|"
              r"\bbase station\b|razer (bungee|dock|power up)|gamevision|game ?stick|wireless console|\bplay console\b|\bcosmic byte ares\b", None, None),
    ('Gaming Chair', r"ergonomic gaming|retractable footrest|high back.{0,40}ergonomic|ergonomic revolving", None, None),
    ('Monitor', r"^\W*led \d{2}\b|\b\d{2}(\.\d)? ?-?inch\b.{0,30}(business|borderless|bezel|uwqhd)|\bmp341cq\b", None, None),
    ('Desktop PC', r"\b90xs\d{4}in\b", None, None),
    ('SSD', r"\bwd blue sa\d{3}|blue sa510|extreme portable e61", None, None),
    ('Memory/RAM', r"\b\d ?x ?\d{1,2} ?gb\b.{0,12}\b\d{4} ?mhz\b|\bcl\d{2}\b.{0,12}\b\d ?x ?\d{1,2} ?gb\b", None, r"\bssd\b|nvme|laptop"),
    # the last model-only listings: junk first, then brand and model families
    ('Other', r"^\W*j36 ultra|back rest with back support|tempered glass guard for|\btv remote\b|protective case for (na\b|designed)|pop up power outlet|ai wearable", None, None),
    ('Games', r"\bdead space\b|dragon.s dogma|sniper elite|atari 50|\bborderlands\b|retromix|\bwwe 2k\b|\btiebreak\b|\bremake\b", None, r"\bconsole\b.{0,20}(bundle|edition)|\bskin\b|\bcase\b"),
    ('SSD', r"\blegend (max )?\d{3}\b", None, None),
    ('Networking', r"wireless usb dongg?le|\bwireless usb dongle\b", None, None),
    ('Graphics Card', r"\bnvidia l\d{1,2}\b", None, None),
    ('Keyboard', r"^\W*rapoo set\b", None, None),
    ('Webcam', r"conferencecam|\bbcc950\b", None, None),
    ('Headset', r"audio[- ]technica (ath-)?m\d+", None, None),
    ('Monitor', r"\bqd ?-?oled\b|\bagon\b", r"\bhz\b", None),
    ('Gaming Accessories', r"ps4 camera|playtrek|\bps5 (console )?(middle )?skin\b|bulwark dock|mobile gaming combo|\bstratus\b", None, None),
    ('Accessories', r"\bcaddy\b|shock resistant|\b2\.5 inch (usb|c)\b|pro-reader|card reader|i/o kit|rail kit|cleaner and paste|pci ?express.{0,12}card|serial card|lpt card|polling rate booster|"
              r"laptop (full body )?skin|skin sticker", None, None),
    ('PC Case/Chassis', r"dual-chamber case|\bfans? case\b", None, None),
    # brand and model families that the general rules never learned (checked only on titles left in Components)
    ('Accessories', r"\bhdmi\b.{0,25}\b(mtr|meters?)\b|(laptop|notebook) (gaming )?cooler|cooling pad|\bcassing\b|(hdd|ssd) case\b|shock resistant case", None, None),
    ('Gaming Accessories', r"\b(switch|ps ?[45]|xbox|ally)\b.{0,50}\b(case|charger|grip|cover|dock)\b|gaming accessory kit|\b(case|cover)\b.{0,30}\b(switch|nintendo)\b", None, r"\bgames?\b.{0,12}\bswitch\s*$"),
    ('Games', r"\(switch\)|\bfor nintendo switch( 2)?\s*$|\bjeu console\b|nintendo sw switch|game switch ps5|^\W*1-2-switch|nintendo \d+ deluxe", None, None),
    ('PC Case/Chassis', r"\b(atx|itx|tg|tempered glass|mid-cube|micro|tower|\bcore tg)\b.{0,50}\bcase\b|\b(pa\d{3}|nv\d)\b.{0,60}\bcase\b|\b(mini[- ]?itx|micro[- ]?atx|matx|mid[- ]?tower|mi-tower|full[- ]tower|vertical)\b.{0,40}\bcase\b|\bcase\b.{0,40}\b(mini[- ]?itx|matx|tower)\b|\bmini[- ]?itx tower\b|\btower case\b",
     None, r"nintendo|switch|protective|travel|watch|compatible|controller|laptop|phone|\bps[45]\b|xbox|accessor|strip|sofa|chair|rotating|\bcooler\b|\bpsu\b"),
    ('Gaming Chair', r"\bcougar\b.{0,40}\bsofa\b|\bgaming sofa\b|\bsofa\b.{0,12}cgr-", None, None),
    ('Keyboard', r"^\W*(redragon|aula|evofox|ant esports|zebronics)\b.{0,60}\b(red|blue|brown|black|yellow) switch\b|\breaper switch\b", None, r"switch opener|nintendo"),
    ('SSD', r"\bspatium\b", None, None),
    ('Networking', r"^\W*(qnap|d-?link|netgear|ubiquiti|mikrotik|cisco)\b", None, r"\bcable\b|\bssd\b|\bram\b"),
    ('Networking', r"\b(smart|managed|poe|gigabit|giga)\b.{0,40}\bswitch\b|\bpatch panel\b|\bsfp\+?\b", None, r"nintendo|\bps[45]\b|xbox|kvm|\bhdmi\b"),
    ('Headset', r"^\W*marshall (major|minor|monitor|motif|mode)\b|\b(blackshark|hammerhead|razer kraken|barracuda)\b", None, None),
    ('Speakers', r"^\W*marshall (acton|emberton|kilburn|woburn|willen|stanmore|stockwell|tufton|uxbridge|heston)\b|\bspkrs?\b|\bnommo\b", None, None),
    ('Mouse', r"\b(mamba|basilisk|naga|cobra|zowie (ec|fk|za|s|u)\d)\b", None, r"\bpad\b|bungee|booster"),
    ('Mousepad', r"\b(gigantus|zowie (ptf|g-sr|p-sr))\b", None, None),
    ('Keyboard', r"\b(blackwidow|huntsman|ornata|cynosa|deathstalker)\b", None, None),
    ('Gaming Accessories', r"\b(razer wolverine|wolverine v\d|kishi|raiju)\b|\bgame ?box\b|\bx7m\b|\br36s\b|sonicbase|kj-game|micromini|\b\d+ ?gb with\b|game capture|live gamer|\bcam link\b", None, r"bundle|\bps5\b|playstation|\bsony\b|\bcable\b|hdmi|\bvga\b|adapter|\bcord\b|marvel"),
    ('PC Case/Chassis', r"\bmasterbox\b|\bfd-c[a-z]?-|rackmount case|\bcase only\b|\b(black|white|grey|gray|silver|red) case\b", None, r"accessor|side panel|\bkit\b|\bfans?\b|\bpsu\b|power supply"),
    ('Desktop PC', r"\bnuc\b|\bmini pc\b|tower desktop|consumer tower", None, None),
    ('Gaming Laptop', r"\((ultra ?\d|\w{1,3}-?\d{4,5}(u|h|hs|hx|p|g\d))[\w-]*/\d{1,2}/\d{3,4} ?gb/w1[01]\b", None, None),
    ('Motherboard', r"\b[abhwxzq]\d{2,3}e?m?\b", r"\b(tuf|prime|strix|aorus|mortar|tomahawk|gaming plus)\b", r"\bmouse\b|laptop|keyboard"),
    ('UPS', r"^\W*eaton\b|\bups\b", None, r"\bcable\b|mount|bracket"),
    ('Graphics Card', r"\bnvidia t\d{3,4}\b|\brtx a\d{3,4}\b", None, None),
    ('SSD', r"\bkc\d{3}\b", r"\b\d+ ?(gb|tb)\b", None),
    ('Memory/RAM', r"\b\d{1,3} ?gb\b", r"\(\d ?x ?\d{1,2} ?gb\)|\b(2133|2400|2666|3000|3200|3600|4000|4400|4800|5\d00|6\d00|7\d00|8\d00) ?mhz\b|\bd[345]\b|\bddr",
     r"\bssd\b|nvme|graphics|\bgpu\b|" + _NOT_PC + r"|micro ?sd|\bsd card|pen ?drive|flash ?drive|motherboard|\bcard\b|\busb\b|sata"),
    ('Power Supply', r"\b\d{3,4} ?w\b|power suppl|\bmwe\b|\bmpe-", r"\bpsu\b|power suppl|\bsfx\b|toughpower|\bsmps\b|crps|modular|bronze|\bgold\b|platinum", r"\bups\b|inverter|charger|adapter|" + _NOT_PC),
    ('Fans & Cooling', r"\bmasterfan\b|\bmasterair\b|\bmf\d{3}\b|\bliquid freezer\b|water cool|\bcooler\b|\bcoreliquid\b|\bkraken\b|\bfans?\b|^\W*arctic p\d{2}\b|\bag\d{3}\b|\bnf-[a-z]\d+",
     None, r"laptop|notebook|cooling pad|phone|keyboard|mouse|chair|desk|ceiling|hair|bulb|paste|screen|\bhub\b|racing|simulator|\bcase\b|\bpsu\b|power supply|modular|\bwatts?\b|headset|\bbuds?\b|earbuds?|bluetooth|combo|\bcable\b|adapter|splitter"),
    ('Pen Drive', r"flash ?drive|memory stick|dual drive|phone drive|datatraveler|\bpendrive\b", None, r"enclosure|reader|hub\b"),
    ('HDD', r"\b\d+ ?(tb|gb)\b", r"\bultrastar\b|my passport|my book|surveillance|7200 ?rpm|\bsas\b", r"\bssd\b|nvme|" + _NOT_PC),
    ('SSD', r"\b\d+ ?(tb|gb)\b", r"solid state|\bsu\d{3}\b|\blegend ?\d{3}|\bmp\d{3}\b|(wd|western digital) (green|blue|black|red) sata|aorus rgb|gen[345] pci", r"\bhdd\b|hard (disk|drive)|" + _NOT_PC),
    ('Monitor', r"\b\d{2}(\.\d)?[- ]?(inch|\"|”)|\b\d{2}\"", r"\b(ips|oled|qhd|uhd|hdr|sxga|display|flat panel)\b|\bled\b", r"laptop|tablet|tempered|guard|protector|mount|stand|\bcase\b|\btv\b|xbox|\bps\d|portable screen|\bcable\b"),
    ('Thermal Paste', r"thermal grizzly|noctua nt-h|\bthermal (paste|compound|pad)\b", None, None),
    ('Webcam', r"webcam|usb camera|\bptz\b|conference camera|\bbrio\b|kiyo|\bc9\d{2}e?\b|video bar", None, None),
    ('Mouse', r"\b(deathadder|viper|trackball|hyperion|triathlon|\bg402\b|mice|mouse)\b", None, r"\bpad\b|bungee|skates|booster|keyboard"),
    ('Mousepad', r"\b(goliathus|battleground|mp\d{3})\b", None, None),
    ('Keyboard', r"\bkeypad\b|\btkl\b|\b(cherry mx|outemu|gateron|kailh)\b|\bswitches\b|\bcombo set\b|\b(wireless|wired) combo\b|\bmk\d{3}\b|\bicon keys\b|\bkeyboard\b", None,
     r"switch opener|nintendo|switch 2|\bps\d|xbox|cable|cover|skin|puller"),
    ('Speakers', r"\b(amplifier|subwoofer|soundbar|sound ?bar|sound blaster|karaoke|srs-[a-z]{1,3}\d{2,3})\b", None, r"microphone|\bmic\b|headset|headphone|earphone"),
    ('Headset', r"(\b(wired|wireless|bluetooth)(?: (?:wired|gaming|bluetooth)){0,3}|\bgaming)\s*\)?\s*$|\b(ear ?buds?|bassbuds|buds|truly wireless|in ear|dual pairing|ehs61|hs\d{2}\b)",
     r"headphone|headset|earphone|ear ?buds?|\bbuds?\b|\bear\b|driver|\banc\b|\benc\b|playtime|\bmic\b|battery|bluetooth|\bwired\b|neckband|surround|noise|truly wireless|dual pairing|ehs61|hs\d{2}\b|\bant esports? h\d{3}\b|\bkun-h\d{3}\b",
     r"speaker|keyboard|\bmouse\b|adapter|dongle|receiver|cable|soundbar|controller|gamepad|camera|projector|\bfan\b|\bcase\b|charger|\bstand\b|\btv\b|watch|\bseat\b|chair|stratus|\bg\d{3}\b|\b(asus|msi|gigabyte|asrock|biostar|tuf|prime)\b.{0,30}\b[abhxz]\d{3}m?\b|motherboard"),
    ('Games', r"\((standard|deluxe|complete|ultimate|digital|physical|launch|day one)( edition)?\)|\(gold edition\)|\bdigital key\b|\(email delivery\)|\(not a cd\)|\| switch\s*$|for (playstation ?[45]|ps ?[45]|xbox( one| series)?|nintendo switch)\s*$",
     None, r"controller|cover|\bcase\b|\bstand\b|headset|cable|charger|\bdock\b|grip|skin|strap|adapter|\bbag\b|console|office|windows|microsoft|licen[sc]e|antivirus|upgrade"),
    ('Gaming Accessories', r"\b(game (console|station|stick)|gaming console|video game|retro|gs5 ?pro|inbuilt games|built-in (retro|classic|games)|capture (card|device|mini)|magnetic cover|giochi per console|xenoplay)\b",
     None, r"mouse|keyboard|headset|speaker"),
    ('Networking', r"wi-?fi|wireless[- ]n\b|802\.11|range extender|access point|ethernet|network adapter|\b(ac|ax|be)\d{3,4}\b|\d+ ?mbps", None, r"headset|speaker|mouse|keyboard|camera|watch|hdmi|\bcable\b|charger|\b\d+ ?w\b|" + _NOT_PC),
    ('Accessories', r"\b(cable|extender|extension|adapter|adaptor|dongle|converter|carrying case|hard shell)\b", None, None),
]


def _rescue_components(t):
    t = _BRAND_WORDS.sub(lambda m: m.group(0).replace(" ", ""), t)
    for cat, need, need2, no in _RESCUE:
        if _s(need, t) and (need2 is None or _s(need2, t)) and not (no and _s(no, t)):
            return cat
    return None


def _rules_console(title, cat):
    t = ' ' + _WS.sub(' ', _DOTS.sub(' ', str(title).lower())) + ' '
    if cat == 'Other':
        return cat
    con = _console(t)
    if con:
        return con
    if cat in ('PlayStation', 'Xbox', 'Nintendo'):
        # console categories list consoles only; controllers, official ones included, are accessories
        if _s(r"dualsense|dualshock|joy-?con|controller|gamepad", t):
            # "Switch 2 ... Console with Joy-Con 2" is the console; "controller for PS5 console" is not
            if _s(r"\bconsole\b", t) and not _s(r"(controller|gamepad|dualsense|joy-?con)\b.{0,40}\bfor\b|compatible with|\bfor (the )?(ps[345]|playstation|xbox|nintendo|switch)", t):
                return cat
            return 'Gaming Accessories'
        if _GAME_HINT.search(t) and not _s(r"controller|\bstand\b|cover|skin|dust|\bkit\b|yoke|wheel|pedal|headset|cable|charg|\bcase\b|\bbag\b|grip|mount|holder", t):
            return 'Games'
        if _s(r"\bssd\b|nvme|m\.2", t): return 'SSD'
        return 'Gaming Accessories'
    # a game that the general rules could not place ("PS5 Marvel's Wolverine", "UNTIL DAWN (PS5)")
    if cat == 'Components' and _s(r"\b(ps ?[345]|playstation ?[345]|xbox (series|one)|nintendo switch|switch 2)\b", t) and not _CONSOLE_ACC.search(t) \
            and not _s(r"hdmi|adapter|converter|capture|\bcard\b|monitor|\btv\b", t):
        return 'Games'
    if cat == 'Components':
        return _rescue_components(t) or cat
    return cat


def _type_of(title):
    t = ' ' + _WS.sub(' ', _DOTS.sub(' ', str(title).lower())) + ' '
    if _s(r"fidget|stress relief|(keyboard|switch|keycap|toy)\s?key ?chain|key ?chain\s?(toy|fidget)", t) and not _s(r"pen ?drive|flash drive|usb drive|memory stick", t):
        return 'Other'
    fix = _misfile_sweep(t) or _audit_fixes(t)
    if fix:
        return fix
    m = _FK_RAM.search(t)
    if m and _s(r"\bvr\b|virtual reality|3d glasses", t[:m.start()]):
        return 'Gaming Accessories'
    fk = _FK_GPU.search(t) or _FK_SSD.search(t)
    if fk:
        head = t[:fk.start()] + ' '
        if _s(r"\bvr\b|virtual reality|3d glasses", head): return 'Gaming Accessories'
        if _s(_JUNK_HEAD, head): return 'Other'
        gpu = r"\b(rtx|gtx|gt|rx|arc|geforce|radeon|quadro|vga|gpu|graphics|zotac|zt-|msi|asus|gigabyte|sapphire|powercolor|xfx|inno3d|palit|galax|colorful|zebronics|nextron|asrock|pny|evga|maxsun|yeston|biostar)\b|\b(gt|rx|gtx|rtx)?\s?-?\d{3,4}\b|\bgv-|dual-"
        if _s(r"(graphics?|gpu|card)\s+(cooler|fan)|cooling fan", head): return 'Fans & Cooling'
        if _s(r"graphics? card|\b(gt|gtx|rtx|rx)\s?-?\d{3,4}\b", head) and not _s(r"\bfan\b|cooler|cooling", head[:30]) and not _s(r"stand|holder|bracket|support|riser", head): return 'Graphics Card'
        if _s(r"\bfan\b|cooler|cooling", head): return 'Fans & Cooling'
        if _s(r"riser|splitter|expansion card|extender|\bstand\b|holder|bracket|adapter|converter|\bm\.2\b|nvme|\bssd\b", head): return 'Accessories'
        if fk.re is _FK_GPU:
            return 'Graphics Card' if _s(gpu, head) and not _s(r"\be\d{2,3}\b|stylus|\bpen\b", head) else 'Other'
        return _rules_type(head)
    if _s(r"diagnostic (card|tool|tester|analy[sz]er)|post card|debug card|\btester\b|analy[sz]er", t) and not _s(_CPU, t) and not _s(r"\bups\b|\bva\b", t): return 'Accessories'
    if _s(r"(mid|full|mini|micro|super)[- ]?tower|pc case|computer case|gaming case|atx case|\bcabinet\b(?!\s+(cooler|compatible|stand|support|fan))|\bchassis\b", t[:70]) \
            and not _s(r"cabinet (cooler|compatible)|display cabinet|\bheat ?sinks?\b|enclosure", t) \
            and not _s(r"cabinet (fans?|cooler|cooling|lock|handle|stand)|\bfans?\b.{0,20}cabinet|carrying|backpack|\bbag\b|cover|\bstand\b|clean|tv cabinet|kitchen|keyboard|mouse|speaker|\bups\b|bracket|holder|mount\b|riser", t[:60]) \
            and not _s(r"^\W*(\w+\W+){0,2}(cpu |case |cabinet )?(fans?|cooler)\b|\b(case|cabinet|pc|computer|chassis)\s+fans?\b|cooling fans?\b.{0,30}\b(for|pc)\b|\bfans?\b.{0,25}\bfor\b.{0,15}(pc |computer )?(case|cabinet)|\bmat\b|mouse ?pad|air duster|\bpsu\b|power supply|\bsmps\b", t) \
            and not _s(_CPU, t) and not _s(_RAM_SIZE, t):
        return 'PC Case/Chassis'
    if _s(r"thermal (conductive|paste|compound|grease)|grease paste|conductive grease|heat ?sink (paste|compound)", t[:60]) \
            and not _s(r"^\W*(\w+\W+){0,3}(cpu |air |liquid )?(cooler|fan)\b|processor|\bcpu\b.{0,6}(with|\+)|liquid|\baio\b", t[:40]):
        return 'Thermal Paste'
    if _s(r"\b\d{3,4}\s?w\b.{0,40}(80\s?\+|80 plus|bronze|gold|platinum|titanium|modular|\bsmps\b|\bpsu\b|power supply)|(80\s?\+|80 plus)\s?(bronze|gold|platinum|titanium).{0,40}\b\d{3,4}\s?w\b", t) \
            and not _s(r"cabinet|\bcase\b|chassis|\bups\b|\bcable\b|tester|\b\d{3,4}\s?va\b|gaming pc|desktop pc|\bnas\b|\bbay\b|rack|graphics card|motherboard", t) and not _s(_CPU, t):
        return 'Power Supply'
    if _s(r"^.{0,50}(stock fan|cpu fan|cooling fan|heat ?sink)", t) and not _s(r"graphics? card|\bssd\b|\bnvme\b|\bm\.2\b|solid state|\bddr\d|dimm|\bram\b|paste|compound|grease|ps[345]|playstation|xbox", t) \
            and not (_s(_CPU, t) and _s(_RAM_SIZE, t)):
        return 'Fans & Cooling'
    if _s(r"\b(ps[345]|playstation|xbox|nintendo)\b", t) and _s(r"cooling fans?|cooler|cooling (station|stand|system|dock)", t) \
            and not _s(r"^\W*sony|game (cd|disc)|games? cd|computer|\bpc\b|\bdvr\b|router|receiver|tv box|av cabinet", t):
        return 'Gaming Accessories'
    if _s(r"smart (led |qled |oled |google |android )?tv\b|\btelevision\b|\b(qled|oled|led) tv\b", t) and not _s(r"monitor|tv stick|tv box|console|nintendo|playstation|xbox|remote|projector", t):
        return 'Other'
    if _s(r"multifunction (printer|laser|inkjet)?|imageclass|laserjet|inkjet|ink tank|\bprinter\b", t) and not _s(r"3d printed|printer cable|\bfor\b.{0,10}printer", t): return 'Other'
    if _s(r"live streamer|streaming kit|stream(ing)? deck", t) and not _s(r"\bmic\b|microphone|headset|webcam|\bcam\b", t): return 'Gaming Accessories'
    if _s(r"\b(1[24]0|[89]0|200)\s?mm\b.{0,40}\b(argb|rgb|pwm|fans?)\b", t[:70]) and not _s(_CPU, t) and not _s(r"radiator|aio|liquid|cabinet|\bcase\b|tower|cooler|power supply|\bsmps\b|\bpsu\b", t[:50]):
        return 'Fans & Cooling'
    if _s(r"\bdock(ing)?\b.{0,30}(usb|type-?c|display|hdmi|station)|(usb|type-?c|thunderbolt).{0,30}\bdock(ing)?\b", t) and not _s(r"ps[345]|playstation|xbox|nintendo|controller|\bssd\b|enclosure|laptop\b.{0,10}(with|\+)|monitor|\binch\b", t):
        return 'Accessories'
    # Flipkart's headphone spec tail ("... RTL Chipset Bluetooth & Wired")
    if _s(r"\b\w+ chipset bluetooth|bluetooth (&|and) wired\s*$", t) and not _s(r"speaker|soundbar", t): return 'Headset'
    # Flipkart labels drives "... Internal Solid State Drive (SSD)" whatever their compatibility list says (NAS, servers)
    if _s(r"internal solid state drive \(ssd\)", t) and not _s(_CPU, t) and not _s(r"enclosure|caddy|adapter|heat ?sink|cooling pad|reader|\bdock", t): return 'SSD'
    # drives that only mention the PCs they fit ("... Hard Disk Drive ... All in One PC's, Desktop, Laptop")
    if _s(r"hard dis[kc] drive|\(hdd\)|\binternal hdd\b|\bexternal hdd\b", t) and not _s(_CPU, t) and not _s(r"\bssd\b.{0,20}(capacity|/)|win(dows)?\s?1[01]", t):
        return 'Accessories' if _s(r"caddy|enclosure|\bcase\b|docking|dock\b|cover only|adapter|converter", t) else 'HDD'
    # all-in-one PCs before laptops: a screen and a laptop-class CPU do not make a laptop
    if _s(r"all[- ]?in[- ]?one|\baio\b.{0,6}(pc|desktop|computer)|\b(pavilion|ideacentre|inspiron) aio\b", t) and _s(_CPU, t) \
            and not _s(r"cooler|liquid|water|printer|keyboard|mouse|speaker", t):
        return 'Desktop PC'
    # laptops named only by a mobile CPU code and their spec sheet ("DELL G15 ... 12500H - (16 GB/512 GB SSD/Windows 11 ...")
    if _s(_MOBILE_CPU, t) and (_s(_RAM_SIZE, t) or _s(_DISK_SIZE, t)) and (_s(r"win(dows)?\s?1[01]|\bdos\b|\d{2}(\.\d)?\s?(\"|inch|cm)|\bfhd\b|\bwuxga\b|\bips\b|\bhz\b|laptop", t) or _s(_LAPTOP_MODELS, t)) \
            and not _s(r"mini pc|\bnuc\b|desktop|tower|all[- ]?in[- ]?one|\baio\b|monitor|\bbarebone|motherboard|mainboard", t):
        return 'Gaming Laptop'
    # a laptop listing with its memory, storage and Windows ("Surface Pro ... (16 GB/512 GB SSD/Windows 11 Home) ... 2 in 1 Laptop")
    if (_s(_LAPTOP, t) or _s(_LAPTOP_MODELS + r"|surface pro|surface laptop", t)) and _s(_RAM_SIZE, t) and _s(_DISK_SIZE, t) \
            and _s(r"win(dows)?\s?1[01]|\bdos\b|macos|chrome ?os", t) and not _s(r"all[- ]?in[- ]?one|\baio\b|desktop|tower|mini pc|\bnuc\b|monitor", t):
        return 'Gaming Laptop'
    if _system(t):
        return 'Desktop PC'
    # memory "for laptop" and portable screens are not laptops
    if _s(r"\bddr[2345]l?\b|so-?dimm|\b\d+\s?gb\b.{0,20}\bram\b", t) and _s(_LAPTOP, t) and not _s(_CPU, t) \
            and not _s(r"win(dows)?\s?1[01]|\bssd\b|\binch\b|\bhz\b|motherboard|mainboard|mouse ?pad", t):
        return 'Memory/RAM'
    if _s(r"portable (gaming |touch ?screen |oled )?monitor|external monitor|travel monitor|monitor for laptop|laptop (screen )?monitor|second screen", t) \
            and not _s(_CPU, t) and not _s(r"\barm\b|mount|bracket|light ?bar|stand for|cleaner|privacy|cable\b|adapter|webcam", t):
        return 'Monitor'
    # a CPU named up front and called a processor is a processor, whatever board or chipset it says it fits
    if _s(_CPU, t[:48]) and _s(r"processor|\bcpu\b|\bapu\b", t) and not _s(_RAM_SIZE, t) \
            and not _s(r"\bcombo\b|\bkit\b|bundle|laptop|notebook|\binch\b|win(dows)?\s?1[01]|\bfhd\b|series (cpu|processor)|\b[abxzh]\d{3}[a-z]?\b.{0,30}(socket|series)", t) and not _s(_LAPTOP_MODELS, t) and not _s(r"motherboard|mainboard", t[:40]) \
            and not (_s(r"cooler|liquid|\baio\b|\bfan\b|heat ?sink", t) and not _s(r"(cooler|fan)[^,)]{0,15}not included|without (a )?(cooler|fan)", t)):
        return 'Processor/CPU'
    # a Ryzen "G" chip "with Radeon (RX) Vega graphics" names its built-in graphics, not a graphics card
    if _s(r"ryzen\s?[3579]\s?\d{4}ge?\b", t[:40]) and _s(r"with radeon( rx)?( vega)?( \d+)? graphics|with radeon (rx )?vega", t) \
            and not _s(_RAM_SIZE, t) and not _s(r"\bcombo\b|\bkit\b|bundle|laptop|notebook|motherboard|mainboard|\bssd\b", t):
        return 'Processor/CPU'
    return _rules_type(title)



# fmt: off
def _rules_type(title):
    t = ' ' + _WS.sub(' ', _DOTS.sub(' ', str(title).lower())) + ' '
    # mousepads FIRST (before the accessory list) so they get their own tab instead
    # of drowning in Accessories.
    if _s(r"""\bvr box\b|\bvr headset\b|virtual reality|\bpsvr\b|playstation vr|meta quest|\boculus\b""",t): return 'Gaming Accessories'
    if _s(r"""mouse ?pad|mouse ?mat|deskmat|deskspread|desk ?mat\b""",t) and not _s(r"""\bdpi\b|\d\s?buttons?\b""",t): return 'Mousepad'
    if _s(r"""\bmouse\b""",t) and _s(r"""\bdpi\b|\d\s?buttons?\b|side buttons?|silent click""",t) and not _s(r"""mouse (pad|mat)\b.{0,10}$""",t): return 'Mouse'
    # accessory words ("stand", "backpack", "palm rest") often describe a BUNDLED
    # extra ("monitor with stand", "laptop with backpack", "keyboard with wrist
    # rest") — only file under Accessories when the product itself isn't clearly
    # a device, or the accessory word LEADS the title.
    headAcc=_s(r"""keycap|keyboard switch|switch (set|puller)|stabilizer|wrist rest|palm rest|\bcover\b|\bskin\b|\bstands?\b|holder|\bbag\b|sleeve|cooling pad|riser|dust""",t[:30])
    acHit=any(k in t for k in ACCESSORY_KW) or _s(r"""\bstands?\b|\bmounts?\b""",t) or _s(r"""mounting (frame|kit|bracket|plate)""",t)
    deviceEvidence = ((_s(r"""\bkeyboard\b""",t) and _s(r"""mechanical|membrane|backlit|backlight|hot-?swap|\btkl\b|semi-?mech|anti-?ghost""",t))
        or (_s(r"""\bmouse\b""",t) and _s(r"""\bdpi\b|\d\s?buttons|side buttons?|silent click|optical|ergonomic""",t))
        or (_s(r"""webcam|web ?cam""",t) and _s(r"""1080|720|4k|auto ?focus|sensor|fps|\bmic\b""",t))
        or (_s(r"""\bmonitor\b""",t) and _s(r"""\d{2,3}\s?hz|fhd|qhd|uhd|ips|\d{3,4}x\d{3,4}""",t))
        or ((_s(r"""\b(laptop|notebook)\b""",t) or _s(r"""\bc?i[3579]-?\d{4,5}(hx|hs|h|u|k|kf)?\b""",t) or _s(r"""ryzen\s?[3579]\s?\d{4}|\br[3579]-?\d{4}u?\b""",t)) and _s(r"""\bssd\b|\bram\b|win\s?1[01]|\d+\s?gb\b|\brtx\b|\bgtx\b|\bhx\b""",t))
        or (_s(r"""\b\d{3,4}\s?x\s?\d{3,4}\b""",t) and _s(r"""\d{2,3}\s?hz""",t))
        or (not _s(r"""cable|extension|sleeved|diagnostic|post card|debug|clean|dust remover|heat ?sink|cooler|cooling|reader|enclosure|caddy|adapter|carrying|backpack|\bbag\b|panel mount|din rail|led driver|mean ?well|\bvalt\b|\bvolt\b|\bstand\b|holder|compatible with|bill fork""",t) and _s(r"""motherboard|mainboard|(mid|full|mini|micro)[- ]tower|\bcabinet\b|pc case|computer case|\bchassis\b|\bups\b|\b\d{3,4}\s?va\b|uninterrupt|power supply|\bpsu\b|internal (ssd|solid[- ]state)|\bnvme\b.{0,30}\b(ssd|solid[- ]state)""",t))
        or _s(r"""(mid|full|mini|micro|super)[- ]?tower|pc cabinet|gaming cabinet|pc case|computer case|sff computer case|\bchassis\b""",t[:50])
        or (_s(r"""\b\d{2}(\.\d{1,2})?\s?(inch|"|cm)""",t) and _s(r"""\b(ips|va|tn|oled|qhd|fhd|uhd|wqhd|\d{2,3}\s?hz|hdr\d*|full hd|quad hd|ultra hd|led backlit)\b""",t) and not _s(r"""\b(arm|mount|bracket|riser)\b""",t[:40])))
    if acHit and (headAcc or not deviceEvidence): return 'Accessories'
    # wifi/bluetooth dongles & NAS boxes -> Networking (before generic buckets)
    if _s(r"""(wi-?fi|wifi|802\.11|bluetooth).{0,60}(adapter|receiver|dongle)|\bax\d{4}\b.{0,60}(usb|adapter)""",t): return 'Networking'
    if _s(r"""\b(qnap|synology|asustor)\b""",t) and _s(r"""\bts-|\btl-|\bds\d|\bas\d|nas|\bbay\b""",t): return 'Networking'
    # cables are accessories, not "Components"
    if _s(r"""\b(hdmi|display ?port|dvi|vga|usb(-c)?|type-?c|aux|toslink|optical audio|cat ?[5-8]e?|ethernet|lan|patch)[\s-]{0,6}cable\b|\bcable\b.{0,14}\bmeters?\b|charging cable""",t): return 'Accessories'
    # custom-loop watercooling parts
    if _s(r"""\benclosure\b|\bcasing\b|(ssd|hdd|drive) case\b""",t): return 'Accessories'
    if _s(r"""usb.{0,20}\bhub\b|\bhub\b.{0,12}(usb|type-?c)""",t): return 'Accessories'
    if _s(r"""\b(usb(-c)?|type-?c|hdmi|vga|dvi|display ?port)\b.{0,24}adapter""",t) and not _s(r"""wi-?fi|wifi|bluetooth|802\.11""",t): return 'Accessories'
    if _s(r"""\bcharger\b""",t) and not _s(r"""car charger|travel|charging dock|charging station|controller""",t): return 'Accessories'
    if not _s(r"""graphics card|graphic card|\brtx\s?\d|\bgtx\s?\d|\bradeon rx""",t) and _s(r"""\bdistro\b|water ?block|\breservoir\b|pump[- ]?res|hydro x|hardline|soft tubing|\bfittings?\b.{0,10}mm""",t): return 'Fans & Cooling'
    if _s(r"""wave xlr|audio interface|\bgo xlr\b""",t): return 'Microphone'
    if _s(r"""next level racing|racing seat|\bnlr\b""",t): return 'Gaming Accessories'
    if (_s(r"""\b(case|cabinet|computer case) fans?\b""",t) or _s(r"""(cooling|dc|brushless) fans?\b.{0,20}(pc case|cabinet|cpu)|\bbrushless\b.{0,12}fan|\baxial\b.{0,24}cooling|cooling device""",t)) and not _s(r"""(mid|full|mini) tower|tempered glass|side panel""",t): return 'Fans & Cooling'
    if _s(r"""^.{0,40}(cpu cooler|air cooler|tower cooler|liquid cooler|aio cooler)""",t) and not _s(r"""\bssd\b|\bnvme\b|solid state""",t[:60]): return 'Fans & Cooling'
    # streaming gear & mobile-gaming add-ons
    if _s(r"""stream deck|capture device|chat link|green screen|key light|ring light|gaming trigger|\bpubg\b|\bbgmi\b""",t) and not _s(r"""graphics card|\bgpu\b|\bram\b|\bssd\b|processor|motherboard|\bmonitor\b""",t): return 'Gaming Accessories'
    # network gear that says "switch" (never Nintendo Switch)
    if _s(r"""(network|ethernet|gigabit|desktop|poe|managed|unmanaged|\d+[- ]?port) switch""",t) and not _s(r"""nintendo""",t): return 'Networking'
    # NAS boxes are network storage, not desktops
    if _s(r"""\bnas\b|network[- ]attached storage""",t): return 'Networking'
    # office/home items PC stores also sell — 'Other' is dropped by normalize()/regroup
    if _s(r"""\bprinter\b|photocopier|\bscanner\b|\btoner\b|ink (tank|cartridge)|air purifier|water purifier|\bhepa\b|vacuum cleaner|\bprojector\b|\btablet\b|smart ?watch|antivirus|extension board|surge (cube|protector)|spike guard|power strip|travel adapter|car charger|power bank|electricity sav|id card|pvc card|laser pointer|wireless presenter|\bpure air\b|\binverter\b|smart notebook|syncpen|\bsmart pen\b|digital notepad|writing (pad|tablet)""",t): return 'Other'
    # digital goods (subscriptions, gift cards, game-pass) are NOT physical games or consoles
    if _s(r"""game ?pass|membership|subscription|gift card|gift voucher|e-?gift|\btop.?up\b|live gold|psn (wallet|card|credit)|prepaid|redeem code|wallet code|digital code""",t) and not _s(r"""rog\s*(xbox\s*)?ally|steam ?deck|legion go|msi claw""",t): return 'Gaming Accessories'
    # Sim-racing / flight gear is console-compatible but a PC peripheral -> Gaming Accessories.
    if _s(r"""racing wheel|sim racing|\bpedals?\b|\bshifter\b|handbrake|cockpit|wheel base|wheel stand|\bhotas\b|flight stick|sidestick|\bjoystick\b|playseat|fanatec|\bmoza\b|sim hub|wheel add|gear ?shift|sequential shifter|wheel mount|racing clamp""",t): return 'Gaming Accessories'
    # cheap retro "game stick"/emulator boxes are NOT real consoles — keep them out of the brand tabs
    if not _s(r"""nintendo|switch lite|steam ?deck|rog\s*(xbox\s*)?ally|legion go|msi claw""",t) and _s(r"""game stick|retro gam(e|ing)|retro handheld|handheld gaming console|game system|play system|tv video game|\d{2,}\s?in\s?1\b.{0,24}games?|built[- ]?in (classic )?game|\d{3,}\s*(in|\+)?\s*(built|classic|retro|video)?\s*(video )?games?|game box|gamesoul|emulator""",t): return 'Gaming Accessories'
    # handheld gaming PCs (ROG Ally, Legion Go, Steam Deck) are PCs, not consoles
    if _s(r"""rog\s*(xbox\s*)?ally|legion go|steam ?deck|msi claw""",t) and not _s(r"""headset|headphone|earbud|\bcontroller\b|gamepad|mouse|keyboard|\bcase\b|\bskin\b|charger|\bdock\b|dongle|\bcable\b|\bgrip\b|\bstand\b|memory card|micro ?sd|upgrade kit|\bfor (the )?(rog|ally|steam ?deck|legion)\b|screen protector|tempered|\bssd\b|\bnvme\b|solid state|hard (disk|drive)""",t): return 'Gaming Laptop'
    # PS5/console disc drives & blu-ray add-ons are accessories, not the console itself
    if _s(r"""\bdisc drive\b|\bdisk drive\b|blu-?ray drive""",t) and _s(r"""ps5|playstation|xbox|console|blu-?ray""",t) and not _s(r"""hard dis[kc] drive|\bhdd\b""",t): return 'Gaming Accessories'
    if _s(r"""playstation portal|remote player|\bportal\b.*ps5|ps5.*\bportal\b""",t): return 'Gaming Accessories'
    # [r23] real Switch 2 hardware sold without the word "console" ("Online Game ...
    # 4K Dock, Joy-Con 2, GameChat") or with "Built-in GameChat" phrasing
    if _s(r"""nintendo\s+switch\s*2\b""",t) and _s(r"""\b(4k dock|4k hdr|hdr lcd|joy-?con 2|gamechat|tabletop|handheld modes?|256 ?gb)\b""",t) and not _s(r"""game (cd|disc|cartridge)\b|physical cartridge|cartridge edition|\bcase\b|\bcover\b|\bskin\b|protector|pouch|\bgrip\b|charg|\bstand\b|\bstrap\b|memory card|micro ?sd|\bfor (nintendo|switch)\b""",t): return 'Nintendo'
    if _s(r"""\bjoy.?cons?\b""",t) and not _s(r"""console|gamechat|4k dock|tabletop|\bswitch\b.{0,14}(oled|lite|console|2\b)""",t): return 'Gaming Accessories'
    # ── r17: physical console GAMES/discs — even when the title carries "console"
    # (edition label) or "gaming console" (compatibility blurb). Disc/cartridge media
    # words are the tell; real console SKUs never say "game cd/disc" or "physical cartridge".
    if (_s(r"""\b(ps[345]|playstation|xbox|nintendo)\b""",t)) and (_s(r"""\bgames?\s*(cd|disc|dvd)\b|\bgame\s*(cd|disc|dvd|cartridge)\b|\bphysical\s+(cartridge|cd|disc|games?)\b|\bcartridge\s+edition\b""",t)): return 'Games'
    # r17: console REPAIR / replacement parts are accessories, not the console itself.
    if (_s(r"""\b(ps[345]|playstation|xbox|nintendo)\b""",t)) and (_s(r"""\b(replacement|connector|socket|interface|ribbon|flex cable|hdmi port|charging port|power board|reader board|repair|faceplate|housing|shell case|conductive film|thumbstick module)\b""",t)): return 'Gaming Accessories'
    # r17: brand-squatting CLONES ("MICROMINI Nintendo Switch Lite ... Built-in
    # Controls", "620-in-1" retro boxes) borrow a real console name but are toys.
    if (_s(r"""\b(nintendo|ps[345]|playstation|xbox)\b""",t)) and (_s(r"""built-?in\s+(controls?\b|games?\b|classic\b)|\bmicromini\b|\b\d+\s?in\s?1\b|\b\d{3,}\s*(classic|retro|video|built-?in)?\s*games?\b|\bhandheld game console\b""",t)): return 'Gaming Accessories'
    # ── r18: multi-system retro EMULATOR clones ("GAMESOUL", "620-in-1", "open
    # source game console", "20+ emulator") squat the console tabs by listing every
    # platform as compatible. Real Sony/MS/Nintendo consoles never say these.
    if _s(r"""\bemulator\b|\bgamesoul\b|open source game console|retro (old )?(video )?game|revisit childhood|\d{2,}\s?\+?\s*(in\s?1|emulators?)\b|\d\s?\+?\s*emulators?\b|built-?in\s+(games|classic)""",t): return 'Gaming Accessories'
    if (_s(r"""\bconsole\b|handheld|game ?box|game ?stick|game ?player""",t)) and ((sum(_s(p,t) for p in (r"\bps[1-5]\b|playstation", r"\bxbox\b", r"\bnintendo\b|\bswitch\b")))>=2) and not _s(r"""\b(sony|microsoft)\b""",t[:32]): return 'Gaming Accessories'
    # r18b: console cases / pouches / screen-protectors / thumb-grips that merely
    # NAME a console are accessories (previously fell into the Components dump).
    if (_s(r"""\b(ps[45]|playstation|xbox|nintendo|joy-?cons?|dualsense|dualshock)\b|rog\s*(xbox\s*)?ally|steam ?deck|legion go""",t)) and (_s(r"""protective case|carrying case|carry case|travel case|hard case|storage case|silicone case|rugged (armor )?case|controller case|console case|\bcase for\b|\bcover\b|screen protector|screen guard|tempered glass|\bthumb ?grips?\b|grip caps?|analog caps?|carrying bag|controller skin|console skin|dust cover for|\bpouch\b""",t)): return 'Gaming Accessories'
    # Real consoles only (strict) — "PS5/Xbox compatible" peripherals must not count.
    if (_s(r"""playstation\s*[45]|\bps[45]\b|xbox\s*series\s*[sx]|xbox\s*one|nintendo\s*switch""",t)) and _s(r"""\bconsole\b|digital edition|\bslim\b|\boled\b|\blite\b|gaming console""",t) and not _s(r"""wheel|pedal|cover|skin|charg|cable|holder|\bstand\b|\bmount\b|grip|adapter|controller|headset|hub|tray|clamp|game add|external|expansion|memory card|micro ?sd|\bcase\b|protector|tempered|glass|screen guard|pouch|carry|sleeve|silicon|sticker|decal|\bwrap\b|thumb|remote player|\bportal\b""",t):
        if _s(r"""xbox""",t): return 'Xbox'
        if _s(r"""nintendo|switch""",t): return 'Nintendo'
        return 'PlayStation'
    # Physical games / discs for a console -> Games (CDs). Two nets: the literal word
    # "game", OR a known franchise ("Yakuza Kiwami 3 PS5 (2026)" has no word "game").
    if _s(r"""\b(ps[345]|playstation|xbox|nintendo)\b""",t) and not _s(r"""wheel|pedal|add-?on|hub|cockpit|\bstand\b|\bmount\b|\bsim\b|controller|gamepad|joystick|joy.?con|joypad|\bskin\b|\bcover\b|\bcase\b|\bgrip\b|charg|cable|headset|earbud|\bconsole\b|\bssd\b|memory card|micro ?sd|adapter|\bmic\b|webcam|monitor""",t) and (_s(r"""\b(game|games)\b""",t) or bool(GAME_TITLES.search(t)) or _s(r"""\bpegi\b|\besrb\b|(standard|deluxe|launch|day one|gold|ultimate|collector'?s|steelbook|definitive|anniversary) edition""",t)): return 'Games'
    if bool(GAME_TITLES.search(t)) and len(t.strip())<48 and not _s(r"""console|controller|headset|\bskin\b|\bcase\b|poster|figure|\bcable\b|\btoy\b""",t): return 'Games'
    # UPS before anything desktop-ish — "600VA UPS for Desktop PCs" is a UPS, not a PC.
    if (_s(r"""\bups\b|uninterruptible|line[- ]interactive|power backup|\b\d{3,4}\s?va\b""",t)) and not _s(r"""mouse|keyboard|headset|laptop bag|va panel|\bips\b|\bmonitor\b|curved|\bhz\b|\bms\b""",t): return 'UPS'
    # PSUs "for Desktop PC": power-supply words LEADING the title beat the prebuilt rule
    if _s(r"""^.{0,36}(\bsmps\b|\bpsu\b|power supply|\d{3,4}\s?watts?\b)""",t) and not _s(r"""\b(c?i[3579]-?\d|ryzen\s?[3579]|rtx|gtx)\b""",t[:36]): return 'Power Supply'
    # Motherboards before the prebuilt heuristic — spec-sheet titles ("H110, DDR4,
    # NVMe, supports i3/i5/i7") name many parts and would trip buildScore.
    if _s(r"""motherboard|mainboard|\bmobo\b""",t): return 'Motherboard'
    if _s(r"""\b(b[45678]\d0m?e?|x[5678]\d0e?|z[6789]\d0|h[567]\d0)(-[a-z]{1,2})?\b""",t) and _s(r"""wi-?fi|am[45]\b|lga\s?\d|\batx\b|micro-?atx|mini-?itx|q-release|pcie [45]\.0""",t) and not _s(r"""laptops?|notebooks?|\bram\b kit|\bssd\b|graphics card|\bpsu\b|power supply""",t): return 'Motherboard'
    # flash/memory cards live with pen drives, not the Components dump
    if _s(r"""micro ?sdx?c?\b|\bsd card\b|\bsdxc\b|\bsdhc\b|memory card|compact ?flash""",t): return 'Pen Drive'
    # earbuds/TWS/neckbands belong with headsets ("60HRS Playback" = audio tell)
    if _s(r"""earbud|\btws\b|neckband|airdopes|airpods|\bin-ear\b|\d+\s?hrs? playback""",t) and not _s(r"""speaker|soundbar|sound bar|party ?box""",t): return 'Headset'
    # [r21] "GAMING HEADSET ... with Mic" is a headset — the bare ' mic ' keyword must not win
    if _s(r"""headset|headphone""",t) and not _s(r"""\bmicrophone\b|condenser|\bxlr\b|boom arm|podcast mic""",t): return 'Headset'
    # chairs that don't literally say "gaming chair"
    if _s(r"""\bchair\b""",t) and not _s(r"""\bmat\b|cover|cushion for""",t): return 'Gaming Chair'
    # Accessories that merely mention laptop/notebook (adapter, mouse "for laptop",
    # sleeve, webcam...) aren't laptops.
    # components SOLD "for laptops" are components, not laptops:
    # laptop RAM / SODIMMs
    # external/portable drives ("for PC laptop Mac") are drives, not laptops
    if (_s(r"""\b(external|portable)\b.{0,16}\b(hdd|hard ?dis[kc]|hard ?drive)\b|\b(hdd|hard ?drive)\b.{0,10}\b(external|portable)\b""",t)) and not _s(r"""\bssd\b|solid state""",t): return 'HDD'
    if _s(r"""\b(external|portable)\b.{0,16}\bssd\b|\bssd\b.{0,12}\b(external|portable)\b|portable solid state""",t): return 'SSD'
    # all-in-one desktops (24-inch screen + laptop CPU) are desktops, not laptops/monitors
    if _s(r"""all[- ]?in[- ]?one|ideacentre aio|\bimac\b""",t) and not _s(r"""cooler|liquid|printer|print|scan""",t) and (_s(r"""\bc?i[3579]-?\d|\bryzen\b|celeron|pentium|core ultra|core i[3579]""",t) or not _s(r"""\bssd\b|\bnvme\b|solid state|\bram\b|\bddr\d?\b|\bhdd\b|hard drive|graphics|pen ?drive|flash drive""",t)): return 'Desktop PC'
    # [r21] mobile-CPU code + screen/OS evidence = laptop (bracket-spec store titles)
    if _s(r"""(\bc?i[3579]-?\d{4,5}(hx|hs|h|u|p)\b|\br[3579]-?\d{4}(hs|h|u)\b|\bcore\s?[3579]-?\d{3}[uvh]\b|\bultra\s?[3579]-?\d{3}v\b)""",t) and _s(r"""\b\d{2}(\.\d)?\s?("|\u201d|inch|cm)|win\s?1[01]\b|\bdos\b|ms ?office|ms24""",t) and not _s(r"""all[- ]?in[- ]?one|\baio\b|\bimac\b|desktop|tower|\bpc\b|monitor|\bprocessor\b|graphics card""",t): return 'Gaming Laptop'
    if _s(r"""\blaptop ram\b|\bnotebook ram\b|\blaptop memory\b|\bnotebook memory\b|(ram|memory) for (laptop|notebook)|\bsod?imm\b|so-?dimm|\bsdram\b|\bddr[2345]l?\b.{0,16}\bgb\b.{0,30}\b(laptops?|notebooks?)\b""",t) and not _s(r"""\bc?i[3579]-?\d|\bryzen\s?[3579]|core ultra|celeron|pentium|legion|\bloq\b|ideapad|thinkpad|vivobook|zenbook|victus|aspire|inspiron|\bhx\b|win\s?1[01]|\b1[0-9]th gen\b|\bcore\s?[3579]\b|\bnits\b|\b\d\.\d{1,2}\s?kg\b""",t): return 'Memory/RAM'
    # internal/NVMe SSDs listed as laptop/desktop-compatible (real laptops always
    # name a CPU — those are protected by the exclusion)
    if _s(r"""\b(internal|nvme|m\.2|sata) ssd\b|\bssd\b.{0,14}\b(internal|nvme|m\.2)\b""",t) and _s(r"""\b(laptops?|notebooks?)\b""",t) and not _s(r"""\bc?i[3579]-?\d|\bryzen\s?[3579]|\br[3579]-?\d{4}|core ultra|celeron|pentium|athlon|\bhx\b|win\s?1[01]|\b1[0-9]th gen\b|\bcore\s?[3579]\b|\bnits\b|\b\d\.\d{1,2}\s?kg\b""",t): return 'SSD'
    # pastes mentioning laptops ("HY510 ... for laptop CPU")
    if _s(r"""thermal (paste|compound|grease)|heat ?sink (compound|paste)""",t) and _s(r"""\b(laptops?|notebooks?)\b""",t): return 'Thermal Paste'
    # "mouse/keyboard/charger FOR laptop" is a peripheral, not a laptop — suppress
    # the laptop branch below and let the normal rules name the device itself.
    laptopCtx=_s(r"""\b(laptops?|notebooks?|chromebooks?|macbook)\b""",t) and _s(r"""\b(adapters?|chargers?|stylus|sleeves?|bags?|backpacks?|cooling pads?|docking|hubs?|mouse|mice|keyboards?|webcams?|speakers?|headsets?|headphones?|earphones?|mics?|microphones?|lavalier|collar|controllers?|gamepads?|joysticks?|tripods?|skins?|stickers?|tables?|desks?|locks?|pens?|ssds?|nvme|storage|hdds?|flash drives?|pen ?drives?|memory cards?|solid state|hard (disk|drive)s?|hybrid drives?|coolers?|hdmi|vga|converters?)\b""",t) and not _s(r"""\bc?i[3579]-?\d|\bryzen\s?[3579]|\br[3579]-?\d{4}u?|core ultra|\brtx\b|\bgtx\b|radeon|celeron|pentium|athlon|\bn\d{4}\b|win\s?1[01]|\b1[0-9]th gen\b|\bcore\s?[3579]\b|\bnits\b|\b\d\.\d{1,2}\s?kg\b""",t)
    # Laptops — even with a discrete GPU / mobile CPU — are laptops, not prebuilt desktops.
    # MUST run before the CPU+GPU prebuilt heuristic below or every gaming laptop becomes "Desktop PC".
    # \b\d{3,5}(hx|hs)\b catches mobile CPUs ("13620HX", "ULTRA9-290HX").
    if not laptopCtx and not _s(r"""\b(laptop|notebook) (processors?|cpus?)\b|(processor|cpu) for (laptop|notebook)""",t) and (_s(r"""\b(laptops?|notebooks?)\b""",t) or (_s(r"""\b(vivobook|zenbook|ideapad|thinkpad|thinkbook|legion|\bloq\b|nitro\s?v|predator\s?helios|tuf gaming [af]|rog zephyrus|rog strix g\d|rog flow|\bvictus\b|inspiron|\bxps\b|vostro|\baspire\b|swift\s?\d|\bkatana\b|cyborg|\bmodern\s?\d{2}|galaxy book|macbook|surface (pro|laptop|go|book)|lg gram|thin\s?1[3-8]|\bsword\b|\braider\b|titan\s?1[68]|crosshair\s?1[68]|stealth\s?1[468]|prestige\s?1[46]|creator\s?1[68]|zbook|probook|elitebook|\benvy\b|spectre|chromebook)\b""",t) and not _s(r"""\bmonitor\b|\bmouse\b|(mechanical|gaming|wired|wireless|rgb|membrane) keyboard|keyboard with|headset|headphone|earbud|\bcontroller\b|gamepad|webcam|\bmic\b|microphone|soundbar|pen ?drive|flash drive|\bssd\b|\bnvme\b|solid state|hard (disk|drive)""",t)) or _s(r"""(?<![a-z]-)\b\d{4,5}(hx|hs)\b|\b\d{3}hx\b""",t) or (_s(r"""\b(core\s?ultra\s?[3579]|core\s?i[3579]|ryzen\s?[3579])\b|\bcore\s?[3579]\b(?=.{0,20}(gen\b|\d{3}[hu]\b|processor))""",t) and _s(r"""\b\d{2}(\.\d)?\s*(inch|cm|")\b""",t) and _s(r"""\b(fhd|wuxga|wqxga|qhd|uhd|\d{2,3}\s?hz|ips|oled)\b""",t) and not _s(r"""\bmonitor\b|gaming pc|desktop pc""",t))): return 'Gaming Laptop'
    # AMD APUs ("Ryzen 5 8600G ... with Radeon Graphics") and any single processor are CPUs,
    # not GPUs or prebuilt PCs — integrated graphics must NOT trigger Desktop/GPU classification.
    if _s(r"""\bprocessor\b""",t) and _s(r"""(ryzen|core\s?i[3579]|core\s?ultra|athlon|threadripper|pentium|celeron|\bxeon\b|\bi[3579][- ]?\d{3,5}\b)""",t) and not _s(r"""(gaming|desktop) pc.{0,26}(with rgb|with \d+\s?gb|featuring|tower|cabinet|full set|complete set)|pre.?built|barebone|\bcombo\b|\bbundle\b|motherboard|mainboard|mini tower|\bcabinet\b""",t): return 'Processor/CPU'
    # Monitors that don't literally say "monitor" (e.g. "27 inch 4K UHD IPS display").
    if (_s(r"""\bmonitor\b""",t) and not _s(r"""speaker|soundbar|full set|complete set""",t)) or (_s(r"""\b\d{3,4}\s?x\s?\d{3,4}\b""",t) and _s(r"""\d{2,3}\s?hz""",t) and _s(r"""cd\/?m|ips|\bva\b|\btn\b|curved|\d ?ms\b""",t) and not _s(r"""laptop|notebook|\btv\b|television""",t)) or (_s(r"""\b\d{2}(\.\d)?\s*(inch|"|\u201d|cm)\b""",t) and _s(r"""\b(ips|va panel|tn panel|oled|qhd|uhd|wqhd|fhd|2k|4k|\d{2,3}\s?hz|curved|gaming display)\b""",t) and not _s(r"""laptop|notebook|\btv\b|television|tablet|projector|core\s?i|\bcore\s?[3579]\b|1[0-9]th gen|ryzen|processor""",t)): return 'Monitor'
    # RAM in hyphen/UDIMM forms the keyword rule misses ("DDR5-5600 UDIMM").
    if _s(r"""\b(ddr[345]-?\d|udimm|so-?dimm)\b""",t) and (_s(r"""\b\d{1,3}\s?gb\b""",t) or _s(r"""\bram\b|\bcl\d\d\b|mhz""",t)) and not _s(r"""\bssd\b|nvme|graphics|laptop|notebook|motherboard|mainboard""",t): return 'Memory/RAM'
    # CPUs bundled "with thermal paste (free)" are CPUs — decide by what LEADS the
    # title: a CPU model up front wins over a paste mention later on.
    if _s(r"""thermal (paste|compound|grease)|\bmx-?[46]\b|kryonaut""",t) and _s(r"""(ryzen\s?[3579]|core\s?i[3579]|core\s?ultra|\bi[3579][- ]?\d{3,5})""",t[:34]): return 'Processor/CPU'
    # paste/compound products (incl. "heat sink compound") — unless it's actually a
    # cooler or CPU that merely bundles paste (both handled above).
    if _s(r"""thermal (paste|compound|grease)|heat ?sink (compound|paste)|\bmx-?[46]\b|kryonaut""",t) and not _s(r"""cooler|freezer|aio|cooling fan|case fan|hyper\s?212|peerless|\bnh-[du]\b|\bfan\b""",t[:32]): return 'Thermal Paste'
    # speakers described as 'for Desktop PC' must not hit the prebuilt rule
    if _s(r"""\b(cabinet|mid tower|full tower|pc case|computer case)\b""",t) and _s(r"""\batx\b|\bitx\b|tempered|tower|side panel|\bchassis\b""",t) and not _s(r"""^.{0,30}\bfans?\b|laptop""",t): return 'PC Case/Chassis'
    if _s(r"""\bspeakers?\b|soundbar|sound bar""",t) and not _s(r"""speaker (stand|mount|wire|cable)|built-?in speaker|integrated speaker|touchpad|controller|gamepad""",t): return 'Speakers'
    # components whose TITLE LEADS with the part ("Crucial T500 ... SSD for Gaming
    # PC") must not be captured by prebuilt words in their compatibility text
    h40 = t[:42]
    if not _s(r"""\bc?i[3579]-?\d|\bryzen\b|core ultra|(?<!for )(gaming|desktop) pc|\btower\b""",h40):
        if _s(r"""graphics card|graphic card|\bgeforce\b|\brtx\s?\d|\bgtx\s?\d|\bradeon\b""",h40): return 'Graphics Card'
        if _s(r"""\bssd\b|\bnvme\b|\bm\.2\b|solid state""",h40): return 'SSD'
        if _s(r"""\bhdd\b|hard ?(disk|drive)""",h40): return 'HDD'
        if _s(r"""\bram\b|\bddr[2345]l?\b|\bdimm\b""",h40): return 'Memory/RAM'
    # peripherals sold "for Desktop PC" are peripherals — the prebuilt words in their
    # compatibility text must not capture them (only when NO cpu model is present)
    if not _s(r"""\bc?i[3579]-?\d|\bi[3579]\b|\bryzen\b|core ultra|celeron|pentium|xeon""",t):
        for pty,pkeys in [['Keyboard',['keyboard']],['Mouse',[' mouse']],['Webcam',['webcam','web cam']],['Microphone',['microphone','condenser mic','usb mic',' mic ']],['Headset',['headset','headphone','earphone']],['Speakers',['speaker','soundbar']],['Pen Drive',['pen drive','pendrive','flash drive','usb drive']]]:
            if any(k in t for k in pkeys): return pty
    hasCpu=_s(r"""(ryzen|core\s+i[3579]|core\s+ultra|threadripper|\bxeon\b|\bultra\s?[3579]\s?\d{3}k?\b|\bc?i[3579]-?\d{4,5}[a-z]{0,2}\b)""",t)
    hasGpu=_s(r"""(\brtx\s?\d|\bgtx\s?\d|geforce|radeon\s?rx(?!\s?vega)|\brx\s?[5-9]\d{3}|arc\s?a\d)""",t)
    # prebuilt detection BEFORE component matching: explicit words, CPU+GPU, or 3+ parts.
    # [r19] bare DDR DIMM/UDIMM modules ("DIMM Desktop PC Module") are RAM, not prebuilts
    if _s(r"""\b(u|so-?)?dimm\b(?!\s*slots?)""",t) and _s(r"""\bddr[2345]l?\b""",t) and not _s(r"""motherboard|mainboard""",t): return 'Memory/RAM'
    if _s(r"""(gaming pc\b(?! (processor|cpu|memory|module|ram|dimm))|desktop pc\b(?! (processor|cpu|memory|module|ram|dimm))|pre-?built|gaming desktop(?! (processor|cpu|memory|module|ram|dimm))|\bpc build\b|barebone|\bworkstation\b|super ?computer)""",t) or (hasCpu and hasGpu) or buildScore(t)>=3: return 'Desktop PC'
    for ty,keys in TYPE_RULES:
        if laptopCtx and ty=='Gaming Laptop': continue
        if any(k in t for k in keys): return ty
    return 'Components'
# fmt: on


def model_key(title):
    """Seller-stable key: model numbers, variant suffixes and (for GPUs/boards) the model line."""
    t = " " + _DOTS.sub(" ", str(title).lower()) + " "
    is_gpu = _s(r"\b(rtx|gtx|arc)\s*\d|\brx\s*\d{3,4}|\bgeforce\b|\bradeon\b", t)
    keep_aib = is_gpu or _s(r"\bmotherboard\b|\bmainboard\b|\b[abxzh]\d{3}e?m?\b", t)
    t = re.sub(r"(\d{3,4})\s*(ti|super|xtx|xt|gre)\b", r"\1\2", t, flags=A)
    t = re.sub(r"(\d+)\s*(gb|tb)\b", r"\1\2", t, flags=A)
    t = re.sub(r"\bddr\s*([2345])\b", r"ddr\1", t, flags=A)
    t = _NONALNUM.sub(" ", t)
    tk = [x for x in t.split(" ") if 2 <= len(x) <= 16 and (
        (keep_aib and x in KEY_AIB) or (x not in KEY_STOP and (_s(r"\d", x) or x in KEY_VARIANT)))]
    if is_gpu:
        tk = [x for x in tk if not _s(r"^\d{1,3}gb$", x) and not x.startswith("gddr")]
    return "-".join(sorted(set(tk)))[:90]


# Graphics chips sold with more than one memory size.
_MULTI_MEMORY = frozenset(["710", "730", "470", "570", "580", "2060super", "1050ti", "2060", "3050", "3060", "3080", "4060ti", "5060ti", "6500xt", "7600xt", "9060xt", "a770"])

# Key parts that say what size or kind a thing is, not which model it is: "120mm", "1tb", "16gb", "v2", "1080p", "ps5".
_VAGUE = re.compile(r"^(\d+(\.\d+)?(mm|cm|mb|gb|tb|kg|hz|mhz|ghz|rpm|mah|pcs|inch|ft|ml|mbps|gbps|db|w)|\d{1,3}g|v\d+|\d{3,4}p|[248]k"
                    r"|(19|20)\d\d|ps[1-5]|usb\d?|ddr\d|gddr\d|wifi\d|\d"
                    # memory kit layout, timings and speed name no model even with a brand: Acer's Pallas II and
                    # Vesta II are both "16gbx2 6000mhz cl30"
                    r"|\d+(gb|tb)x\d+|\d+x\d+(gb|tb)|cl\d{1,2}|\d{4,5}mts?)$")
# Words that describe the kind of product rather than name it, left out when a name is needed to tell parts apart.
_DESC = frozenset("""cpu gpu air cooler cooling liquid fan fans case cabinet chassis tower mid full atx matx itx eatx micro mini gaming gamer
    wireless wired bluetooth usb black white red blue grey gray silver pink green purple yellow orange rgb argb led mouse mice keyboard
    mechanical optical headset headphone headphones earphones earbuds mic microphone speaker speakers computer desktop laptop monitor
    edition series new original pack combo set kit cable adapter portable external internal solid state drive ssd hdd hard disk memory ram
    power supply psu modular fully semi bronze gold platinum titanium rated certified processor motherboard card graphics thermal paste
    compound grease chair office ergonomic adjustable heatsink heat sink single dual stand cover dust protective premium high quality
    compatible support supports universal multi purpose type pad mat large extended size inch display screen gamepad controller console
    accessories accessory wifi router network udimm dimm sodimm nvme sata gen light dark""".split())
# Sizes that read like model numbers: fan and radiator millimetres, screen lines.
_SIZE_NUMBERS = frozenset(["120", "140", "240", "280", "360", "420", "480", "720", "1080", "1440", "2160"])
# Without a brand these do not name a model either: memory kit specs ("16gbx2", "cl28", "6000mt"), which every maker's
# 32 GB DDR5-6000 CL28 kit shares, and short codes led by a digit ("02b"), which two makers print on different speakers.
_UNBRANDED_VAGUE = re.compile(r"^(\d+(gb|tb)x\d+|cl\d{1,2}|\d{4,5}mts?|\d[0-9a-z]{1,2})$")


def _vague_key(key, branded):
    """True when nothing in the key names a model: no part like "rm750" or "x870", and no bare number with a known brand."""
    for t in str(key or "").split("-"):
        if not t or _VAGUE.match(t) or (not branded and _UNBRANDED_VAGUE.match(t)):
            continue
        if re.search(r"[a-z]", t) and re.search(r"\d", t):
            return False
        if re.fullmatch(r"\d{3,5}", t) and t not in _SIZE_NUMBERS and (branded or len(t) >= 4):
            return False
    return True


def _name_words(title, brand, key=""):
    """Up to three words that name the product ("assassin", "kryonaut"), sorted so word order between stores does not matter.
    Part codes are left out: one store prints them and the next does not."""
    skip = set(_NONALNUM.sub(" ", str(brand or "").lower()).split()) | set(str(key).split("-"))
    out = []
    for w in _NONALNUM.sub(" ", str(title or "").lower()).split():
        if len(w) < 3 or w in KEY_STOP or w in _DESC or w in skip or re.search(r"\d", w) or w in out:
            continue
        out.append(w)
        if len(out) == 3:
            break
    return sorted(out)


def _card_memory(title, key=""):
    """["8gb"] for a card on a chip sold with more than one memory size (RTX 3050 6 GB and 8 GB are two products);
    [] otherwise, so other cards keep the page they had."""
    t = re.sub(r"(\d{3,4})\s*(ti|super|xtx|xt|gre)\b", r"\1\2", " " + _DOTS.sub(" ", str(title).lower()) + " ")
    t = re.sub(r"(\d+)\s*gb\b", r"\1gb", t)
    chip = re.search(r"\b(?:rtx|gtx|gt|rx|arc)\s*([a-z]?\d{3,4}(?:ti|super|xtx|xt|gre)?)\b", t)
    mem = re.search(r"\b(\d{1,2})gb\b", t)
    size = mem and mem.group(1) + "gb"
    return [size] if chip and mem and chip.group(1) in _MULTI_MEMORY and size not in str(key).split("-") else []


_BOARD_VARIANT = re.compile(r"\b([abhxzq]\d{3}m?)[- ](?!m\b)([a-z])\b(?!-?atx|\s+elt\b)")       # "B650M-H" and "B650M H"; "B860M A ELT" is Aorus Elite
_BOARD_WIFI = re.compile(r"\bwi-?fi")


def _board_variant(title, key=""):
    """["h610ms"] for "H610M-S": the letter after a chipset names a different board (H610M-B, -E, -G, -S). WiFi is
    a different board too ("PRIME B650M-A" and "PRIME B650M-A WIFI")."""
    low = str(title or "").lower()
    m = _BOARD_VARIANT.search(low)
    said = str(key).split("-")
    wifi = _BOARD_WIFI.search(low) and not any(x.startswith("wifi") for x in said)
    return ([m.group(1) + m.group(2)] if m else []) + (["wifi"] if wifi else [])


_PACK = re.compile(r"\b(?:(\d{1,2})|(dual|twin|triple|three|five))[- ]?packs?\b|\bpack of (\d{1,2})\b"
                   r"|\b(\d)[- ]fan pack|\b(\d) ?x ?1[24]0 ?mm\b")
_MARK = re.compile(r"pk\d{1,2}|sodimm|bionix|ichill")
_PACK_WORDS = {"dual": "2", "twin": "2", "triple": "3", "three": "3", "five": "5"}
# Line names a model key leaves out that make another product: ARCTIC BioniX P12 is not the P12, Inno3D's iChill X3 is
# not its X3, a Trident Z5 Neo kit is not a Trident Z5 kit, Lancer Blade is not Lancer, and an RGB kit is not the plain one.
# Lines named by a letter or a numeral after a word: Waterforce X and II, MSI's Gaming X and Gaming Z Trio
_LINE_PATTERNS = {"Fans & Cooling": ((r"\bwaterforce x\b", "wfx"),),
                  "Graphics Card": ((r"\bgaming x\b", "gamingx"), (r"\bgaming z\b", "gamingz")),
                  "Gaming Accessories": ((r"\bflight pack\b", "flightpack"),),
                  # headsets sold both wired and wireless under one model name; most others come one way only
                  "Headset": ((r"\b(?:h1|cloud iii|hs80)\b.*\bwireless\b", "wireless"),),
                  "PC Case/Chassis": ((r"\bdefine (?:mini )?([a-z0-9]{1,2})\b", "define"), (r"\bthe tower\b", "thetower"), (r"\btower \d{3}\b", "tower")),
                  "*": ((r"\bgen ?(?:ii|2)\b(?! usb)", "gen2"),)}
# "Gen II" names a newer model of a headset, mouse or keyboard; elsewhere "Gen 2" is USB 3.2 Gen 2 or PCIe
_GEN_CATS = ("Headset", "Mouse", "Keyboard", "Mousepad", "Microphone", "Speakers", "Gaming Chair", "Webcam")
_LINE_WORDS = {"Fans & Cooling": ("bionix", "slim", "ii", "iii", "ice"), "Graphics Card": ("ichill",), "Memory/RAM": ("neo", "blade", "rgb"),
               # board and case lines that share a chipset or a number: Z890 UD and AI TOP, B850M Gaming and Mortar,
               # MAG Shield and Pano 100R, Corsair 5000D and Frame 5000D, MasterFrame 700 and HAF 700
               "Motherboard": ("ud", "top", "mortar", "ace", "godlike", "formula", "legend", "edge", "unify", "hero", "apex",
                               "creator", "bomber", "lightning", "mixer"),
               "Gaming Accessories": ("hotas",),
               "PC Case/Chassis": ("air", "ceres", "divider", "shield", "vampiric", "pano", "frame", "masterframe", "haf", "special")}


def _distinct(title, category, brand, key):
    """Key parts for products one store-stable key would otherwise share (added 14 December 2026): a fan 3-pack is not one
    fan, laptop RAM is not desktop RAM, and two unbranded mice are not one product because both say "1000 DPI"."""
    low = " " + _DOTS.sub(" ", str(title or "").lower()) + " "
    said, out = set(str(key).split("-")), []
    m = _PACK.search(low)
    n = m and (m.group(1) or _PACK_WORDS.get(m.group(2) or "") or m.group(3) or m.group(4) or m.group(5))
    if m and m.group(5) and (category != "Fans & Cooling" or re.search(r"liquid|\baio\b|radiator|cpu cooler|air cooler", low)):
        n = None    # "3 x 120 mm" on a case or a CPU cooler counts the fans it comes with
    if n and n not in ("0", "1"):
        out.append("pk" + n)
    words = set(_NONALNUM.sub(" ", re.sub(r"open[- ](air )?frame|\bair[- ]?flow\b", " ", low)).split())    # an open-frame case is a style
    out += [w for w in _LINE_WORDS.get(category, ()) if w in words and w not in said]
    for rx, tok in _LINE_PATTERNS.get(category, ()) + (_LINE_PATTERNS["*"] if category in _GEN_CATS else ()):
        m = re.search(rx, low)
        tok = m and tok + (m.group(1) if m.groups() else "")      # "Define 7" -> "define7"
        if tok and tok not in said and tok not in out:
            out.append(tok)
    if category == "Memory/RAM" and re.search(r"\blaptop\b|\bso-?dimm\b|\bnotebook\b", low) and "sodimm" not in said:
        out.append("sodimm")
    only = [x for x in said if x]
    if str(brand or "Generic") == "Generic" and len(only) == 1 and re.search(r"\b" + re.escape(only[0]) + r"\s?dpi\b", low):
        first = next((w for w in _NONALNUM.sub(" ", low).split() if len(w) >= 3 and not re.search(r"\d", w)
                      and w not in KEY_STOP and w not in _DESC), "")
        if first and first not in said:
            out.insert(0, first)
    return out


def group_id(brand, mk, title, category):
    """Same part from any seller -> same id; different parts -> different ids."""
    key = _page_key(brand, mk, title, category)
    key = "-".join([key] + _distinct(title, category, brand, key))
    base = _NONALNUM.sub("-", (str(category or "") + "-" + str(brand or "") + "-" + key).lower()).strip("-")
    clean = re.sub(r"-?generic-?", "-", base, count=1).strip("-")
    return clean or _NONALNUM.sub("-", str(title or "").lower()).strip("-")[:48]


def _short_model(key, brand):
    """True for a branded model key of one or two letters and digits that names a model ("8a", "h6", "36"), not a size
    ("8g", "5")."""
    key = str(key or "")
    return (0 < len(re.sub(r"[^a-z0-9]", "", key, flags=re.I)) < 3 and str(brand or "Generic") != "Generic"
            and not all(_VAGUE.match(t) for t in key.split("-") if t))


def _first_name_word(title, brand, key):
    """The first word of a title that names the product ("freezer", "flow", "crystal"): no brand, size, kind or number."""
    skip = set(_NONALNUM.sub(" ", str(brand or "").lower()).split()) | set(str(key).split("-"))
    for w in _NONALNUM.sub(" ", str(title or "").lower()).split():
        if len(w) >= 3 and w not in KEY_STOP and w not in _DESC and w not in skip and not re.search(r"\d", w):
            return w
    return ""


def _page_key(brand, mk, title, category):
    """The model part of a page id, before the parts _distinct adds."""
    key = str(mk or "")
    if len(re.sub(r"[^a-z0-9]", "", key, flags=re.I)) < 3 or all(_VAGUE.match(t) for t in key.split("-") if t):
        # a code like "MX-4" or "Sonar-02" that the model key drops (its number is one or two digits)
        code = re.search(r"\b([a-z]{2,4})-(\d{1,2})\b", str(title or "").lower())
        if code and str(brand or "Generic") != "Generic":
            grams = re.search(r"\b(\d{1,3}) g\b", str(title or "").lower())     # "(2 g)" is the 2g tube
            if grams and not key:
                key = grams.group(1) + "g"
            key = "-".join(x for x in (code.group(1) + code.group(2), key) if x)
    if _short_model(key, brand):
        # a short model like "8A", "36" or "H6" with its first name word: "8a-freezer", "h6-flow" (14 December 2026).
        # Title words alone put the Freezer 8A, 8i and 36 on one page.
        first = _first_name_word(title, brand, key)
        if first:
            key = key + "-" + first
    if len(re.sub(r"[^a-z0-9]", "", key, flags=re.I)) < 3:
        words = _NONALNUM.sub(" ", _DOTS.sub(" ", str(title or "").lower())).split(" ")
        key = "-".join([x for x in words if len(x) >= 3 and x not in KEY_STOP][:6])
    elif _vague_key(key, str(brand or "Generic") != "Generic"):
        # "120mm" or "pro" alone would put every brand's 120 mm cooler or "Pro" keyboard on one page.
        key = "-".join([key] + _name_words(title, brand, key))
    if category == "Graphics Card":
        key = "-".join([key] + _card_memory(title, key))
    elif category == "Motherboard":
        key = "-".join([key] + _board_variant(title, key))
    return key


_BRAND_SLUGS = frozenset(_NONALNUM.sub("-", str(b).lower()).strip("-") for b in list(BRAND_CANON.values()) + list(BRANDS))
_SPEC_KINDS = (("ddr", re.compile(r"^(?:ddr|d)([345])$"), re.compile(r"\bddr\s?([345])\b|\bd([45])\b")),
               ("mhz", re.compile(r"^(\d{4})mhz$"), re.compile(r"\b(\d{4})\s?mhz\b")),
               ("watt", re.compile(r"^(\d{3,4})w$"), re.compile(r"\b(\d{3,4})\s?(?:w|watts?)\b")))


def _contradicts(title, category, gid, fresh, brand):
    """True when a stored id names another product than its own title: another brand, memory generation, speed or
    wattage, or a card's memory size left out. Ids are rewritten when pages join, so a wrong join is undone here."""
    prefix = _NONALNUM.sub("-", str(category or "").lower()).strip("-") + "-"
    if not gid.startswith(prefix) or not fresh.startswith(prefix):
        return False
    rest, mine = gid[len(prefix):], _NONALNUM.sub("-", str(brand or "").lower()).strip("-")
    if brand not in (None, "", "Generic") and mine and not rest.startswith(mine + "-"):
        # a branded listing under a page made from another brand's or no brand's title; if it is the same product
        # the part-code join puts it back
        other = next((b for b in _BRAND_SLUGS if b and rest.startswith(b + "-")), None)
        if not other or (not mine.startswith(other) and not other.startswith(mine)):
            return True
    elif brand in (None, "", "Generic"):
        # a stored id naming a brand the title no longer has ("Core" in a cabinet's name once made it Intel's)
        other = next((b for b in _BRAND_SLUGS if b and rest.startswith(b + "-")), None)
        named = " " + _NONALNUM.sub(" ", _CHIP_TAIL.sub("", str(title or "")).lower()) + " "
        if other and not fresh[len(prefix):].startswith(other + "-") and " " + other.replace("-", " ") + " " not in named:
            return True
    low, parts = str(title or "").lower(), gid.split("-")
    for _, in_id, in_title in _SPEC_KINDS:
        want = {m.group(1) for x in parts for m in [in_id.match(x)] if m}
        have = {a if isinstance(a, str) else (a[0] or a[1]) for a in in_title.findall(low)}
        if want and have and not (want & have):
            return True
    # a spec the title's own id carries but the stored id leaves out: a card's memory size, a board's memory generation
    kinds = {"Graphics Card": [r"\d{1,2}gb"], "Motherboard": [r"ddr[345]|d[45]", r"[abhxzq]\d{3}(m[a-z]|[a-ln-z])", r"wifi\w*"]}
    for kind in kinds.get(category, []):
        spec = [x for x in fresh.split("-") if re.fullmatch(kind, x)]
        if spec and not any(re.fullmatch(kind, x) for x in parts):
            return True
    return False


def recategorize(title, category, gid, brand=None):
    """Category and group id for a stored offer under the current rules: None when it is not a PC product any more.
    Usually only the category part of the id changes ("motherboard-..." to "desktop-pc-..."), so the rest stays as it was
    made. An id built from a vague key ("120mm", "pro") is made again, so unrelated parts stop sharing one page."""
    new = type_of(title)
    if new == "Other":
        return None
    if brand is not None:
        b = "Generic" if not brand or brand in _LATE_NAMES else brand
        mk = model_key(title)
        if len(re.sub(r"[^a-z0-9]", "", mk)) >= 3 and _vague_key(mk, b != "Generic"):
            fresh = group_id(b, mk, title, new)
            if fresh != gid:
                return new, fresh
        short = len(re.sub(r"[^a-z0-9]", "", mk)) < 3 and b != "Generic"     # keyed by the rules for short models
        if new == category and short:
            fresh = group_id(b, mk, title, new)
            if fresh != str(gid or "").split("--")[0]:
                return new, fresh       # a short model ("8A", "H6") once keyed on title words alone
        if new == category:
            fresh = group_id(b, mk, title, new)
            if fresh != gid and _contradicts(title, new, str(gid or ""), fresh, b):
                return new, fresh
            # a pack, laptop memory, a product line or an unbranded mouse's maker the stored id leaves out, or a pack or
            # line it names that the title does not: the listing sits on another product's page
            said = set(str(gid or "").split("--")[0].split("-"))     # a split page's "--" suffix names no product part
            extra = _distinct(title, new, b, _page_key(b, mk, title, new))
            marks = lambda ids: {x for x in ids if _MARK.fullmatch(x)}
            if fresh != gid and (any(x not in said for x in extra) or marks(said) - marks(fresh.split("-"))):
                return new, fresh
    if new == category:
        return category, gid
    old_prefix = _NONALNUM.sub("-", str(category or "").lower()).strip("-")
    new_prefix = _NONALNUM.sub("-", new.lower()).strip("-")
    gid = str(gid or "")
    return new, (new_prefix + gid[len(old_prefix):] if old_prefix and gid.startswith(old_prefix) else gid)


def specs_of(title, category):
    """Compatibility facts readable from the title (socket, RAM type, form factor, wattage)."""
    raw = str(title or "")
    t = " " + raw.lower() + " "
    specs = {}
    m = re.search(r"ryzen\s*[3579]\s*(\d)\d{3}", t, A)
    if "threadripper" in t:
        specs["socket"] = "sTR5" if _s(r"\b[79]\d{3}\b", t) else "sTRX4"
    elif m:
        specs["socket"] = "AM5" if m.group(1) >= "7" else "AM4"
    elif _s(r"core\s*ultra", t):
        specs["socket"] = "LGA1851"
    else:
        m = re.search(r"\bi[3579]-?\s*(\d{2})\d{2,3}", raw, A | re.I)
        if m:
            g = int(m.group(1))
            if 12 <= g <= 14: specs["socket"] = "LGA1700"
            elif g in (10, 11): specs["socket"] = "LGA1200"
            elif g in (8, 9): specs["socket"] = "LGA1151"
    cm = re.search(r"\b([ABXZHW]\d{3}E?|WRX\d0|TRX\d0)\b", raw, A | re.I)
    chip = cm.group(1).upper() if cm else None
    ref = MB_CHIPSETS.get(chip) if chip else None
    if ref:
        specs["chipset"] = chip
        specs.setdefault("socket", ref[0])
    if "ddr5" in t: specs["ram_type"] = "DDR5"
    elif "ddr4" in t: specs["ram_type"] = "DDR4"
    elif ref: specs["ram_type"] = ref[1]
    if _s(r"mini[- ]itx|\bitx\b|\b[abxzhw]\d{3}e?-i\b", t): specs["form_factor"] = "Mini-ITX"
    elif _s(r"micro[- ]atx|\bm[- ]?atx\b|matx|\b[abxzhw]\d{3}e?m\b", t): specs["form_factor"] = "Micro-ATX"
    elif _s(r"\be[- ]?atx\b", t): specs["form_factor"] = "E-ATX"
    elif _s(r"\batx\b", t): specs["form_factor"] = "ATX"
    elif category == "Motherboard": specs["form_factor"] = "ATX"
    if category == "Motherboard" and ref:
        ff = specs.get("form_factor")
        specs["ram_slots"] = 2 if ff == "Mini-ITX" else (8 if ff == "E-ATX" else 4)
        m2 = M2_BY_TIER.get(ref[2]) or 2
        specs["m2_slots"] = min(m2, 2) if ff == "Mini-ITX" else m2
        hi = ref[2] == "high"
        specs["pcie_x16"] = 1 if ff == "Mini-ITX" else ((2 if hi else 1) if ff == "Micro-ATX" else (3 if hi else 2))
    wm = re.search(r"(\d{3,4})\s*w(att)?\b", t, A)
    if wm and category == "Power Supply": specs["wattage"] = int(wm.group(1))
    tm = re.search(r"\btdp[:\s]*(\d{2,3})\s*w", t, A)
    if tm: specs["tdp"] = int(tm.group(1))
    return specs


_ASIN = re.compile(r"/(?:dp|gp/product)/([A-Z0-9]{10})")
_KEEP_QUERY = {"flipkart.com": ("pid",), "theitdepot.com": ("route", "product_id")}


def canonical_url(url):
    """One URL per listing: lower-case host, no tracking parameters, no fragment."""
    u = urlsplit(str(url or "").strip())
    host = u.netloc.lower()
    if "amazon." in host:
        m = _ASIN.search(u.path)
        if m:
            return f"https://{host}/dp/{m.group(1)}"
    out = f"{(u.scheme or 'https').lower()}://{host}{u.path}"
    for dom, keys in _KEEP_QUERY.items():
        if host.endswith(dom):
            q = parse_qs(u.query)
            kept = "&".join(f"{k}={q[k][0]}" for k in keys if k in q)
            if kept:
                out += "?" + kept
    return out


_LATE_BRANDS = (("EVM", "EVM"), ("CONSISTENT", "Consistent"), ("CONSISTEN", "Consistent"), ("SIMMTRONICS", "Simmtronics"), ("FRONTECH", "Frontech"), ("ZEBRONICS", "Zebronics"))
_LATE_NAMES = frozenset(name for _, name in _LATE_BRANDS)


def _late_brand(title):
    t = " " + re.sub(r"[^A-Z0-9]+", " ", str(title or "").upper()) + " "
    return next((name for key, name in _LATE_BRANDS if " " + key + " " in t), "")


def _canon_brand(raw_brand, title):
    if raw_brand and str(raw_brand).strip():
        rb = str(raw_brand).strip()
        return brand_of(rb) or BRAND_CANON.get(rb.upper()) or brand_of(title) or _title_case(rb)
    return brand_of(title)


_CAPACITY = re.compile(r"(\d+(?:\.\d+)?)\s*(tb|gb)\b", re.I)
FAKE_DRIVE_MIN_GB = 128          # smaller drives are cheap enough that price says nothing
FAKE_DRIVE_RUPEES_PER_GB = 4.5   # real 128 GB to 512 GB drives cost Rs 5.5 a GB and up (January 2027)
FAKE_DRIVE_RUPEES_PER_GB_1TB = 8 # 1 TB and larger pen drives are never cheap


# makers whose drives hold what they say, so a low price is a sale and not a sign (most are not in BRANDS)
_DRIVE_MAKERS = re.compile(r"\b(sandisk|kingston|samsung|sony|hp|transcend|lexar|silicon power|adata|crucial|pny|strontium|toshiba|kioxia|corsair"
                           r"|patriot|team ?group|zebronics|verbatim|evm|consistent|hikvision|hiksemi|netac|ant esports|acer|wd|western digital"
                           r"|seagate|lenovo|dell|philips|moserbaer|iball|amkette|portronics|simmtronics|frontech|kodak|lapcare|foxin|intex"
                           r"|biwin|addlink|dahua|imation|apacer|integral|emtec)\b", re.I)


def fake_capacity(title, category, price):
    """An unbranded pen drive priced far below what its stated size costs: the size printed on it is not real."""
    if category != "Pen Drive" or not price or brand_of(title) or _DRIVE_MAKERS.search(title):
        return False
    gb = max((float(n) * (1024 if u.lower() == "tb" else 1) for n, u in _CAPACITY.findall(title)), default=0)
    if gb < FAKE_DRIVE_MIN_GB:
        return False
    return price / gb < (FAKE_DRIVE_RUPEES_PER_GB_1TB if gb >= 1024 else FAKE_DRIVE_RUPEES_PER_GB)


def normalize(raw, store):
    """Raw adapter offer -> clean offer dict, or None when it is not a usable PC product."""
    if not raw:
        return None
    title = re.sub(r"^sponsored\s+", "", _WS.sub(" ", str(raw.get("title") or "")), flags=re.I).strip()
    if not title or len(title) < 6 or not _s(r"[a-z]{3}", title, re.I):
        return None
    if JUNK.search(title) or JUNK_TITLE.search(title) or NON_PC.search(title):
        return None
    price = parse_price(raw.get("price"))
    mrp_raw = raw.get("mrp")
    mrp = parse_price(mrp_raw if mrp_raw is not None else raw.get("price"))
    category = type_of(title)
    if category == "Other":
        return None
    if price > PRICE_CAP.get(category, 2500000):
        return None
    price, mrp = price or mrp, mrp or price
    mrp = max(mrp, price)        # a "compare-at" price below the price (EliteHubs on sold-out PCs) is not an MRP
    url = str(raw.get("url") or "").strip()
    if price <= 0 or not url:
        return None
    if fake_capacity(title, category, price):
        return None
    brand = _canon_brand(raw.get("brand"), title)
    if category == "PlayStation": brand = "Sony"
    elif category == "Xbox": brand = "Microsoft"
    elif category == "Nintendo": brand = "Nintendo"
    brand = brand or "Generic"
    mk = model_key(title)
    gid = group_id(brand, mk, title, category)
    # Brands added after launch name the part on the site but stay out of the group id, so existing part addresses keep working.
    if brand == "Generic":
        brand = _late_brand(title) or brand
    in_stock = raw.get("in_stock")
    return {
        "store": store, "url": canonical_url(url), "title": title, "price": price, "mrp": mrp,
        "in_stock": True if in_stock is None else bool(in_stock), "image": raw.get("image") or "",
        "brand": brand, "category": category, "model_key": mk,
        "group_id": gid, "specs": specs_of(title, category),
    }
