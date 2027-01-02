"""Category rules, pinned with real store titles that were filed in the wrong place before October 2026."""
import pytest

from pph.normalize import type_of

CASES = [
    # whole computers and board + CPU + memory kits are not motherboards, processors or graphics cards
    ("Nimbus Gaming Desktop PC with AMD Ryzen 5 5600 processor, 32GB DDR4 RAM, 512GB NVMe SSD, B450 motherboard and 650W 80+ Bronze power supply", "Desktop PC"),
    ('Acme H61 Motherboard Combo Kit: Core i3 3rd Gen, 4GB DDR3 RAM, CPU Fan', "Motherboard"),  # Bundles until 2 January 2027: Bundles holds only keyboard and mouse sets
    ("CPU WALA Core i5 8500 Combo Kit + 16GB DDR4 RAM 8th Gen CPU LGA1151Socket Micro-ATX Intel H310 Chipset DDR4 Motherboard for Desktop", "Other"),  # Flipkart reseller junk, 13 Dec 2026
    ("ShopSmart Core™ i7-2600 Quad Core Processor [JWO-N5] Core™ i7 - 2600 Processor | Gaming PC | RGB-Majesty-N5 (8 GB RAM/Intel UHD 2000 Graphics/1 TB HDD)", "Desktop PC"),
    ("SymX RS3 ( Intel i5 12400F / NVIDIA RTX 3050 8GB / 16GB RAM DDR4 / 500GB M.2 NVME Gen4 SSD ) Custom PC Build ( For Flight Simulator & Racing", "Desktop PC"),
    ("Magnus | i7 14700K/32GB 6000Mhz RGB DDR5/ RTX 5070 Ti 16GB/1TB M.2 SSD", "Desktop PC"),
    ("HP Z2 G13 700W,INTEL CORE I7-14700 5.40G 33MB 20 C,32GB (1X32GB),512GB PCIE M.2 SSD + 1TB 7200RPM SATA,NVIDIA RTX A4000 16 GB,DVD", "Desktop PC"),
    ("HP PAVILION AIO PC,INTEL CORE I7 13700T,27 INCH FHD 3 SIDED MICRO-EDGE DISPLAY/16GB RAM/1TB SSD/WIN 11/MSO", "Desktop PC"),
    # ...but a part that says which PCs it fits stays a part
    ("Core i3-4170 (i3 4th generation) 3.70 Ghz desktop processor for LGA 1150 socket desktop Pc (supports H81 motherboard)", "Processor/CPU"),
    ("Intel (R) Core(TM) i5-10400F 10th Gen Desktop Processor 6 CORES/ 12 Threads 2.9 GHz (UP to 4.3 GHZ) Without Processor Graphics", "Processor/CPU"),
    ("Intel Core i5 14600K desktop processor (no CPU cooler fan included), LGA1700 socket, 14 cores 20 threads, up to 5.3 GHz", "Processor/CPU"),
    ("AMD A8-9600 Bristol Ridge Quad-Core 3.1 GHz Socket AM4 65W AMD Radeon R7 Graphics Desktop Processor AD9600AGABBOX", "Processor/CPU"),
    ("Acme 8GB DDR4 2400MHz PC4-19200 non-ECC UDIMM, desktop computer RAM, 288-pin memory module upgrade", "Memory/RAM"),
    ("AX650 256GB internal SSD, 2.5 inch SATA III solid state drive with 3D NAND flash, upgrade for laptop and desktop PC", "SSD"),
    ("MSI S270 240 GB All in One PC's, Desktop, Laptop, Network Attached Storage, Servers Black SATA III Internal Solid State Drive (SSD) (SPATIUM S270 SATA)", "SSD"),
    ("ASROCK X570S PG RIPTIDE AMD RYZEN 5000 SERIES CPU(SOCKET AM4)", "Motherboard"),
    ("Sapphire Nitro+ B850M WiFi AMD B850 Chipset Micro-ATX Gaming Motherboard, AM5 Socket, DDR5 256GB up to 8000 MHz — Supports Ryzen 9000/8000/7000 Series", "Motherboard"),
    ("ANTEC Atom B650 650W 80+ Bronze Non Modular ATX Power Supply", "Power Supply"),
    # laptops named only by their chip and spec sheet, and 2-in-1s, are laptops
    ("DELL G15 Intel Core i5 12th Gen 12500H - (8 GB/512 GB SSD/Windows 11 Home/4 GB Graphics/NVIDIA GeForce RTX 3050)", "Gaming Laptop"),
    ("HP Omen Intel Core i5 7th Gen 7300HQ - (8 GB/1 TB HDD/128 GB SSD/Windows 10 Home/4 GB Graphics/NVIDIA GeForce GTX 1050)", "Gaming Laptop"),
    ("ACER NITRO V16S AI NH.QZYSI.001 [R7-260/16GB/1TB SSD/WIN11 HOME/16.0\"/8GB-RTX5060 GRAPHICS/1 YEAR(S)/BLACK]", "Gaming Laptop"),
    ("ASUS VIVOBOOK FLIP CORE I5 12TH GEN - (16 GB/512 GB SSD/WINDOWS 11 HOME) TP3402ZA-LZ511WS 2 IN 1 LCD LAPTOP (14 INCH, QUIET BLUE)", "Gaming Laptop"),
    ("MICROSOFT Surface Pro 12\" Core 8 with Microsoft 365 for 6 Months* Snapdragon X Plus - (16 GB/512 GB SSD/Windows 11 Home) Surface Pro 2 in 1 Laptop", "Gaming Laptop"),
    ("CRUCIAL 8GB DDR4-3200MHZ LAPTOP CL22 RAM CB8GS3200", "Memory/RAM"),
    ("Arzopa Z3FC 40.89 cm (16 inch) Quad HD IPS Panel Monitor (2.5K QHD Portable Gaming Monitor for Laptop 106% sRGB IPS Display USB-C & HDMI)", "Monitor"),
    # Flipkart's made-up spec tails ("... DDR2 2 GB NVIDIA Chipset 0 bit 0 MHz Graphics Card")
    ("flyx E88 Pro 4K Elite Drone with Smart Sensor & Precision Gyro Hold DDR2 2 GB NVIDIA Chipset 0 bit 0 MHz Graphics Card", "Other"),
    ("Gimora M1 Professional 3-Axis Gimbals Stabilizer for Smartphone Video Recording DDR5 2 GB AMD/ATI Chipset 0 bit 0 MHz Graphics Card", "Other"),
    ("Fyntra 3D VR Glasses For Android Mobile Phones DDR5 2 GB AMD/ATI Chipset 0 bit 0 MHz Graphics Card", "Other"),
    ("LipiWorld VER011-PRO Riser Card 10 Capacitors PCI-E 1X to 16X Riser Card GDDR4 16 GB NVIDIA Chipset 64 bit 120 MHz Graphics Card", "Accessories"),
    ("GIGABYTE GV-N3050WF2OCV2-6GD GDDR6 6 GB NVIDIA Chipset 96 bit 1477 MHz Graphics Card", "Graphics Card"),
    ("ZOTAC ZT-T20600H-10M GDDR6 6 GB NVIDIA Chipset 192 bit 1680 MHz Graphics Card", "Graphics Card"),
    ("ZEB ZEBRONICS GT730 4GD3 Graphic Card with Heatsink and Fan GDDR3 4 GB NVIDIA Chipset 64 bit 1333 MHz Graphics Card", "Graphics Card"),
    ("Electronic Spices FD5010U12S 12V 0.22AMP for hd7350 For Raedon AMD graphic card cooler cooling fan GDDR5X 1 GB AMD Radeon Chipset 64 bit 6000 MHz Graphics Card", "Fans & Cooling"),
    ("Blaupunkt BH71 Moksha Hybrid ANC 360 Spatial Audio with Head Tracking I RTL Chipset Bluetooth & Wired", "Headset"),
    ("Acme white thermal grease, conductive paste for cooling CPU, GPU and chipset, 10G", "Thermal Paste"),
    # words that mean something else in a product title
    ("320GB 2.5 Inch Internal Hard Disk Drive, High-Speed Storage Drive Compatible for Desktop, Laptop and Computer Systems", "HDD"),
    ("Acme 128GB M.2 SATA SSD 2280, internal solid state drive, 520MB/s read, laptop desktop upgrade", "SSD"),
    ("Portronics SoundDrum P Wireless with 6-7 hrs Playback Time, Handsfree Calling, 20 W Bluetooth Speaker", "Speakers"),
    ("ASUS GeForce RTX 3090 EKWB 24GB Nvidia Graphic Card With Water Block", "Graphics Card"),
    ("Samsung Odyssey G5 68.58 cm (27 inch) Quad HD LED Backlit VA Panel with HDR10, Height Adjustable Stand, Flat Gaming Monitor (LS27CG510EWXXL)", "Monitor"),
    ("MSI MAG Forge 320R Airflow Mid-Tower PC Case - ATX Capacity, RTX 40 GPU Support, ARGB Fans, Magnetic Dust Filters, Tempered Glass", "PC Case/Chassis"),
    ("ACME 3500X ARGB dual chamber PC case, mid-tower ATX, panoramic tempered glass, works with reverse connection motherboard", "PC Case/Chassis"),
    ("Acme Sunbeam 120mm ARGB PC case fan, 22 LEDs, 9-blade design, hydraulic bearing, 800-2200 RPM PWM", "Fans & Cooling"),
    ("Acme internal replacement cooling fan for CPU/GPU, HP Omen 15-AX and Pavilion 15-BC, laptop cooler", "Accessories"),
    ("Foxin 600W Uninterrupted Power Supply System FPS 1001 - 1000VA 220 V Line-interactive Rack-mount Model UPS with Overload Protection 3 Outlet", "UPS"),
    ("LIAN LI Strimer Plus V2 24-Pin ARGB Motherboard Extension Cable", "Accessories"),
    ("Mechanical Keyboard Switch Keycap Keychain | Pastel Color Acrylic Keyring with Clicky Keyboard Switch | Portable Stress Relief Fidget Toy", "Other"),
    ("KEXIN 32GB USB Flash Drive 5 Pack, Swivel USB 2.0 Memory Stick Thumb Drive with Keychain Design, Portable Pen Drives for PC, Laptop", "Pen Drive"),
    ("Nintendo Switch 2 Choose Your Game Bundle, 256GB Console with Joy-Con 2, 7.9-inch 1080p HDR Display, Up to 120 fps, 4K TV output", "Nintendo"),
    ("Taiko No Tatsujin Rhythm Festival PS5 Game CD | Drum-Based Rhythm Music Game | Best PS5 Game for Rhythm Fans", "Games"),
]


@pytest.mark.parametrize("title,want", CASES, ids=[c[0][:40] for c in CASES])
def test_category(title, want):
    assert type_of(title) == want


def test_recategorize_swaps_only_the_category_part_of_the_id():
    from pph.normalize import recategorize
    pc = "CHIST Gaming Desktop PC with Ryzen 5 5600 AMD processor, 32GB DDR4 RAM, 512GB NVMe SSD and B450 motherboard"
    assert recategorize(pc, "Motherboard", "motherboard-chist-5600-b450") == ("Desktop PC", "desktop-pc-chist-5600-b450")
    assert recategorize("MSI B550M-A Pro Motherboard", "Motherboard", "motherboard-msi-b550m") == ("Motherboard", "motherboard-msi-b550m")
    assert recategorize("flyx E88 Pro 4K Drone DDR2 2 GB NVIDIA Chipset 0 bit 0 MHz Graphics Card", "Motherboard", "x") is None


def _gid(title, store="amazon"):
    from pph.normalize import normalize
    o = normalize({"title": title, "price": "2999", "url": "https://x.test/" + title[:10]}, store)
    return o and o["group_id"]


@pytest.mark.parametrize("a,b", [
    # Real listings that shared one product page because their only model-like words were sizes or "pro".
    ("DEEPCOOL ASSASSIN IV 120MM CPU AIR COOLER", "DEEPCOOL Gamma Archer 120mm Single Tower CPU Air Cooler"),
    ("Enter WIRED MECHANICAL KEYBOARD PHOENIX PRO WITH RGB", "ROCCAT Vulcan TKL Pro PC Gaming Keyboard, Linear Switches"),
    ("Hogwarts Legacy | Standard Edition| PlayStation 5 (PS5) 2023", "Sonic Frontiers PS5 Game CD | Sonic Frontiers PlayStation 5"),
    ("Kingston Dual Portable 1TB USB 3.2 Gen 2 SSD", "SANDISK 1TB EXTREME PORTABLE SSD"),
    ("CORSAIR Dominator Platinum 16GB (8GB x 2) 3200MHz DDR4 RAM", "Corsair Vengeance RGB RS 16GB (2 x 8GB) 3200MHz DDR4 RAM"),
    ("Dyazo Plus Transparent Wireless Mouse", "LAPCARE Trendy Plus Ergonomic Optical Mouse"),
    # 27 Oct audit: two makers' E-02B speakers, and kits whose key was only their size, speed and timings
    ("TERABYTE KUBIX E-02B 2 W Laptop/Desktop Speaker", "Nimbus E-02B multimedia USB speakers for desktop, compact wired pair"),
    ("Viper Elite 5 RGB White 32GB (16GBx2) 6000MHz CL28 DDR5 RAM", "Vengeance RGB 32GB (16GBx2) 6000MHz CL28 DDR5 RAM"),
    ("Patriot Viper Venom 32GB (16GBx2) DDR5 6000MHz CL28 RAM", "Patriot Viper Elite 5 RGB 32GB (16GBx2) DDR5 6000MHz CL28 RAM"),
])
def test_vague_keys_no_longer_merge_different_products(a, b):
    assert _gid(a) and _gid(b) and _gid(a) != _gid(b)


@pytest.mark.parametrize("a,b", [
    ("Seagate Expansion Desktop 4TB external hard drive", "SEAGATE EXPANSION 3.5 DESKTOP 4TB EXTERNAL HDD"),
    ("MSI MAG Forge 130A AirFlow ARGB ATX Mid Tower Cabinet", "MSI Mag Forge 130A Airflow Auto RGB ATX Cabinet"),
    ("Intel Core Ultra 7 265K Desktop Processor", "Intel Core Ultra 7 265K Processor"),
    ("AMD Ryzen 5 3400G Processor with Radeon Vega 11 Graphics", "Amd Ryzen 5 3400G With Radeon Rx Vega 11 Graphics"),
])
def test_the_same_product_still_matches_across_stores(a, b):
    assert _gid(a) == _gid(b, "flipkart")


def test_a_bare_brand_is_not_a_product():
    from pph.normalize import type_of
    assert type_of("ZORBES") == "Other" and type_of("Case Club") == "Other"
    assert type_of("Playseat Seatslider") != "Other" and type_of("Elden Ring") == "Games"
    assert type_of("Mastering Rundll32.exe: A Comprehensive Guide to Windows System Management") == "Other"


def test_rollup_regroups_an_offer_whose_id_was_vague():
    from pph.normalize import recategorize
    t = "DEEPCOOL ASSASSIN IV 120MM CPU AIR COOLER"
    cat, gid = recategorize(t, "Fans & Cooling", "fans-cooling-deepcool-120mm", "Deepcool")
    assert cat == "Fans & Cooling" and gid != "fans-cooling-deepcool-120mm" and "assassin" in gid
    # a clear model number is left alone
    assert recategorize("MSI B550M PRO-VDH Motherboard", "Motherboard", "motherboard-msi-b550m", "MSI") == ("Motherboard", "motherboard-msi-b550m")


@pytest.mark.parametrize("title,want", [
    # found in the wrong category by the October 2026 live audit
    ("VirtuCraft VR Goggles with Wide Field of View 5.4 GHz sTR4 2 Core Processor Designed for Mobile", "Other"),
    ("Altivus E88 Pro HD Drone with Hover Stability 2.4 GHz AM4 4 Core Processor Designed for Workstation", "Other"),
    ("markif E88 SMOOTH FLYING DRONE FOR KIDS AM1Socket ATX AMD 320 Chipset DDR2 Motherboard for Mobile", "Other"),
    ("ZEBRONICS H61-NVM2P-i3-4GB LGA 1155Socket ATX Intel H61 Chipset DDR3 Motherboard for Desktop", "Motherboard"),
    ("5V 2A Power Supply Board (PCB) (220V AC to 5V DC SMPS Power Supply PCB Circuit)", "Other"),
    ("CARE CASE 12V 2A DC Power Adapter,Powers Supply,Charge,TFT Pin SMPS for PC,LCD Monitor,TV,LED Strip", "Other"),
    ("Corsair RM750e ATX 3.1 Gold Fully Modular White SMPS", "Power Supply"),
    ("ACME COOLINGS cooling fan for desktop computer cabinet, 120mm 5Inch, 2000RPM 12V, 4Pin motherboard connector", "Fans & Cooling"),
    ("Sparewave GPU TUF Gaming FX505 FX566 FX705 Laptop Cooling Fan Laptop Cooler", "Accessories"),
    ("Corsair 4000D Airflow Mid Tower ATX Case with 2 Cooling Fans", "PC Case/Chassis"),
    ("Acme vertical stand compatible with PS5, has a cooling fan and a controller charging station", "Gaming Accessories"),
    ('H61 ATX Motherboard Combo Kit with Core i3 3220 3rd Gen Processor | 4GB DDR3 RAM | Free CPU Cooling Fan', "Motherboard"),  # Bundles until 2 January 2027: Bundles holds only keyboard and mouse sets
    ("SURADI Extended Desk Pad for Comfortable Use Setup GAMINIG MAT Cabinet with USB 2.0 and USB 3.0 Ports", "Mousepad"),
    ("Acme thermal putty, thermal interface material that is electrically non-conductive, for GPU modding", "Thermal Paste"),
    ("Toshiba N300 4TB 7200 RPM NAS Hard Drive", "HDD"),
    ("Western Digital 4TB WD Red SA500 NAS 3D NAND Internal SSD Solid State Drive", "SSD"),
    ("Synology Diskstation DS425 Plus 4-Bay NAS Enclosure", "Networking"),
    ("drivenova d320n 320 GB All in One PC's, Desktop, Laptop, Surveillance Systems Black SATA Intern...", "HDD"),
    ("GUGGU Bluetooth Speaker Support SD Card/Aux With Stereo Sound H219 10 W Bluetooth Laptop/Desktop Speaker", "Speakers"),
    ("RAYA Keyboard Cover for Samsung Galaxy Book 4 Pro 360 16 inch Keyboard Skin", "Accessories"),
    ("Acme Studio P5 webcam, professional 1080P Hd laptop camera with a monitor & tripod mount", "Webcam"),
    ("Orlov Executive 2K QHD Webcam with Dual Mic & Privacy Cover for Laptop & PC", "Webcam"),
    ("AOC CU34V5CWBK 34 Inch Curved Webcam Monitor", "Monitor"),
    ("Intel i3 (3240) 3rd Gen Processor for H61 Chipset Motherboards 3.4 GHz LGA 1155 Socket 2 Cores Desktop Processor", "Processor/CPU"),
    # 2 January 2027: a wireless mic with a selfie stick was pinned here as a microphone; phone mics are now removed
    ("TekBud ESP32 WiFi Bluetooth Dual Core Development Board 0.24 GHz LGA1700 2 Core Processor Designed for Desktop", "Other"),
    ("PreSolve i3-6100 Processor 3.7 GHz LGA 1151 2 Core Processor Designed for Desktop", "Other"),  # Flipkart reseller junk, 13 Dec 2026
    ("LipiWorld PCI 4 Digit PC Motherboard Analyser Diagnostic Card Tester AM1Socket ATX AMD 320 Chipset DDR2 Motherboard for Desktop", "Accessories"),
    ("12V 1A Switch Mode Power Supply- (SMPS)", "Other"),
    ("Electronic Spices Multi Volts Multi-Purpose SMPS Power Supply (24V,12V,5V,3.3V 1amp)", "Other"),
    ("sky enterprise shop ESD BIN PP BOX SIZE H300XL200XW100 MM BOX Cabinet with USB 2.0 Ports Compatible with Computer", "Other"),
    ("Acme MG08 16TB 3.5 inch internal hard disk for NAS and server", "HDD"),
    ("FINGERS FirstClass-E9 MicroATX Cabinet with USB 2.0 and USB 3.0 Ports Compatible with Computer", "PC Case/Chassis"),
    ("ASUS ROG STRIX Arion NVME M.2 SSD Enclosure Cabinet with USB 2.0 and USB 3.0 Ports Compatible with Computer", "Accessories"),
    ("Nimbus premium power supply, silent 120mm fan, flat long cables, 32A on 12V, PCIe 6+2, CPU 4+4, 4 x SATA, 2 x MOLEX, RGB", "Power Supply"),
    ("GT 1030 4G DDR4 Gaming Graphics Card, 64 Bit 2100MHz PCI Express 3.0 x4 Video Card with Cooling Fan", "Graphics Card"),
    ("Core i3 4th Gen Desktop Processor, 2.9 GHz to 3.8 GHz, LGA 1150 Socket, 2 Cores 4 Threads, 3/4MB Cache, with Cooling Fan", "Processor/CPU"),
    ("DooBuy E97379-001 Core i3/i5/i7 Socket 1150/1155/1156 4-Pin Connector CPU Cooler Cooling Fan Processor Cooler", "Fans & Cooling"),
])
def test_audit_finds(title, want):
    assert type_of(title) == want


@pytest.mark.parametrize("title,want", [
    # consoles in their own category, games in Games, the rest in Gaming Accessories (October 2026 search check)
    ("Sony PlayStation®5 Digital Edition (slim) Console Video Game", "PlayStation"),
    ("Playstation Sony PS5 Pro 2TB SSD Gaming Console Play Station 5", "PlayStation"),
    ("Sony PlayStation®5 Digital Edition (slim) Console & PowerA Twin Charging Station for PS5 Wireless Controllers", "PlayStation"),
    ("MICROSOFT Xbox Series S 512 GB", "Xbox"),
    ("Xbox Series X 1TB Disc Edition, 4K Resolution with 120FPS, High Performance SSD 1024 GB with Wiresless Gaming Controller", "Xbox"),
    ("NINTENDO Switch Lite Portable Gaming Console for TV & Handheld Play Built-in Controllers", "Nintendo"),
    ("NINTENDO Switch 2 Gaming Console | The Ultimate 3-in-1 Gaming Powerhouse| Next Version | Play:TV, Tabletop or Handheld", "Nintendo"),
    ("Nintendo Switch 2", "Nintendo"),
    ("NVIDIA RTX Pro 6000 Blackwell Max-Q Workstation Edition 96GB Graphics Card", "Graphics Card"),
    ("AMD FirePro W4300 4GB Workstation Graphic Card", "Graphics Card"),
    ("Intel Core i7 12700F desktop PC processor, 12 Gen, 12 core CPU, 25MB cache, up to 4.9 GHz, LGA", "Processor/CPU"),
    ("ROG NUC 16 Gaming Mini PC, AI Desktop | Ultra 9 290HX Plus, RTX 5080 GPU", "Desktop PC"),
    ("PS5 Marvel's Wolverine", "Games"),
    ("UNTIL DAWN (PS5)", "Games"),
    ("PS5 Cricket 26 | ps5 playstation games Blu-ray Disc | PS5 Sports Game", "Games"),
    ("Call of Duty Black Ops Cold War Xbox Game | Optimized for Xbox Series X & Xbox Series S", "Games"),
    ("PS5 Slim console faceplate with RGB light and cooling vents, replacement side plates", "Gaming Accessories"),
    ('Bolt Dust Proof Kit for PS5 Slim, Set of Plugs', "Gaming Accessories"),  # Accessories until 2 January 2027: console gear is gaming gear
    ("TMG Dust Proof Kit Compatible with Xbox Series X Console", "Gaming Accessories"),
    ("KingSpec XG7000 2TB NVMe SSD PCIe 4.0-7400MB/s Read Speed, M.2 2280 Internal SSD, Compatible with Gaming PC, Laptop, PS5 Console", "SSD"),
    ("RAZER Kraken X for Console Wired Gaming Headphones With Mic ( Pc / Mac / Xbox / PS4 / PS5 )", "Headset"),  # Gaming Accessories until 2 January 2027: the A to Z read
])
def test_consoles(title, want):
    assert type_of(title) == want


@pytest.mark.parametrize("title,want", [
    # third sweep, 20 Oct 2026
    ("ZEBRONICS ZEB-ZS500 500 Watts Computer PSU with 3 SATA Cables", "Power Supply"),
    ("Antec Atom V450 450 Watts Gaming PSU with 3 SATA Cables", "Power Supply"),
    ("NIMBUS gold power supply, 3X SATA connectors, power cable of 1.2m 450 Watts Computer PSU with 3 SATA Cables", "Power Supply"),
    ("Mean Well SMPS, 48 Valt, 1.1 AMP, LRS-50-48, panel mount 50 Watts Computer PSU with 0 SATA Cables", "Other"),
    ("BALRAMA Led Controller T1000S With Sd Card 60 Watts Computer PSU with 3 SATA Cables", "Other"),
    ("skarsh Power Cable Desktops PC and Printers Monitor SMPS Power Cable Mains Power Cable 1000 Watts Computer PSU with 2 SATA Cables", "Accessories"),
    ("Sgt Wall Mounted Wooden Hook Rack / Coat Hanger Wall Mounted Wooden Hook Rack / Coat Hanger Cabinet Compatible with Computer", "Other"),
    ("Senvox World Map Keyboard Desk Mat | Large Extended Mouse Pad with Non-Slip Base Desk Mat Cabinet Compatible with Computer", "Mousepad"),
    ("LIAN LI GB-001 Anti Sag Bracket For Graphics Card", "Accessories"),
    ("ACME Pro WS TRX50 WiFi AMD TRX50 workstation motherboard (CEB) with PCIe 5.0 x16 and multi-GPU support", "Motherboard"),
    ("ACME Frame 4500X ARGB mid-tower PC case with panoramic glass, GPU anti-sag, room for dual 360mm radiators", "PC Case/Chassis"),
    ("Acme gaming chair cover, stretch fabric, for revolving chair, turquoise", "Accessories"),
    ("Acme RAVEN gaming office chair, ergonomic computer chair, linkage armrests, footrest that folds, class 3 gas lift", "Gaming Chair"),
    ("Zodiac Screen Guard for Universal Neo Earbud Nano Glass 100.577", "Other"),
    ("ULTRAZONE Laptop Speaker Replacement for Acer Aspire A515-51 51G A315-53 53G 1 W Laptop/Desktop Speaker", "Accessories"),
    ("NILIX Professional Computer Cleaning Tool for CPU Processor 0 GHz AM2 1 Core Processor Designed for Laptop, Desktop", "Other"),
    ("HP HS04 41Wh Laptop Battery Compatible with Laptops | 14.8V 2670mAh 4-Cell | Replacement Battery 4 Cell Laptop Battery", "Accessories"),
    ("SYARA Wireless Gaming Sports Headphones Stereo With SD Card & 5-6h Battery BackupQH143 Bluetooth", "Headset"),
    ("ANTEC Prizm 140mm ARGB Cabinet Fans and LED Controller ( Dual Pack )", "Fans & Cooling"),
    ("Etzin SAS Cable 0.4 m SATA Cable III 6Gbps Straight HDD SDD Data Cable", "Accessories"),
    ("WD Elements 6 TB External Hard Disk Drive (HDD) 5 GB/s, USB 3.0 Cable, Compatible with Windows", "HDD"),
    ("MSI EdgeXpert QSFP High-Speed Networking Cable", "Networking"),
])
def test_third_sweep(title, want):
    assert type_of(title) == want


@pytest.mark.parametrize("title,want", [
    # fourth sweep, 20 Oct 2026
    ("Rode NT-USB Mini USB Microphone", "Microphone"),
    ("Wifton USB RGB Condenser Microphone with Adjustable Stand for Podcasting Gaming Singing Microphone", "Microphone"),
    ("CAPLIC XLR Cable for Condenser Microphone Balanced 3 Pin for Studio Amplifier Mixer Speaker Cabinets", "Accessories"),
    ("GLORIOUS Panda Tactile Switches X36 Unlubed (GLO-SWT-HPANDA)", "Accessories"),  # Keyboard until 2 January 2027: keycap sets and switch packs are accessories
    ("HYPERX Pudding Keycaps Double Shot PBT (Pink)", "Accessories"),  # Keyboard until 2 January 2027: keycap sets and switch packs are accessories
    ("Acme liquid metal paste for desktop, 1.0 gram", "Thermal Paste"),
    ("ASUS ROG Matrix Platinum GeForce RTX 5090 OC 30th-Anniversary Edition Gaming Graphics Card, 32GB GDDR7, PCIe 5.0, 512-bit, Liquid Metal Cooling", "Graphics Card"),
    ("THRUSTMASTER T-598 Direct Drive Wheel For Playstation & PC", "Gaming Accessories"),
    ("Acme T-Flight gaming headset - Air Force edition", "Headset"),
    ("CADYCE 5X1 HDMI SWITCH 4K@60HZ WITH REMOTE & CHANGE OVER BUTTON. CA-5HDS PLUS", "Accessories"),
    ("ACME A1 desktop CPU, 3.2GHz Core i3-3470, DDR3 RAM 8GB, SSD 128GB, set with RGB gaming keyboard, mouse and speakers, HDMI cable", "Desktop PC"),
    ("SANDISK PROFESSIONAL 2TB PRO-BLADE TRANSPORT,SDPM2NB-002T-GBAND", "SSD"),
    ("Samsung 27\" Odyssey G5 Fast IPS Gaming Monitor | QHD 2560 x 1440 | 180 Hz | 1ms | Ports-DP,HDMI,Headphone", "Monitor"),
    ("Samsung Odyssey G5 80.0 cm (32 inch) Curved Quad HD LED Backlit VA Panel with HDR10, 1000R curvature, Ports-HDMI,DP,Headphone", "Monitor"),
    ("Bitsweb White Gaming PC Set with 22 Inch LED Monitor, Core i3 Processor, 8GB RAM, 256GB SSD", "Desktop PC"),
    ("Apple iMac M4 (16 GB Unified/256 GB SSD/macOS Sequoia/24 Inch Screen/MWUU3HN/A)", "Desktop PC"),
    ("FPS-500S SMPS, 200W PS3 power supply, 20+4 pin, 4+4 CPU connector, low noise", "Power Supply"),
    ("Geonix Optima R5 Mid Tower PC Cabinet with 200W in-Built SMPS, Micro-ATX & Mini-ITX, 240mm GPU Support", "PC Case/Chassis"),
    ("Acme Voltedge 450W power supply, desktop ATX SMPS, 8cm fan, 20+4 pin ATX, includes 1.2M power cord", "Power Supply"),
    ("Ranz Power Cord 1.5 m Power Supply Cable for CPU & UPS", "Accessories"),
    ('Varaha Neer BIS Certified Office,Study Chair | 5 Year Warranty| Curved Armrest & Smart Tilt Locking System| Class 4 Gas Lift', "Other"),  # Gaming Chair until 2 January 2027: office and study chairs are dropped
    ("Office Chair Mat for Hardwood Floor, Desk Rug for Rolling Chair, Computer Gaming Chair Mat", "Accessories"),
    ("ishield doorbell HomeView 7 Elite HD Webcam 480p, with Microphone, Night vision", "Other"),
    ("BALRAMA Standard 15-pin VGA Cable Male to Male VGA Video Cable TV PC Computer Monitor 300 Watts Computer PSU with 2 SATA Cables", "Accessories"),
])
def test_fourth_sweep(title, want):
    assert type_of(title) == want


@pytest.mark.parametrize("title", [
    "LIAN LI O11D EVO Upright GPU Kit ( Black )",
    "MSI GeForce RTX NVLink GPU Bridge",
    "PNY NVIDIA NVLINK 2-SLOT BRIDGE FOR RTX A6000 A5000 A100 RTXA6000NVLINK-KIT (2-SLOT)",
])
def test_gpu_add_ons_are_accessories(title):
    assert type_of(title) == "Accessories"


def test_mic_with_xlr_cable_is_a_mic():
    assert type_of("Urban Infotech BM-800 Condenser Mic with XLR Cable Shock Mount and Foam Cap Microphone") == "Microphone"
    assert type_of("HYPERX XLR Cable Male-to-Female, 3 Pin, 10-Foot ( Black )") == "Accessories"


@pytest.mark.parametrize("title,want", [
    # fifth sweep, 21 Oct 2026
    ("Playstation 5 DualSense Wireless Remote for Sony ps5 Console Disc |Digital Edition Precision Bluetooth Gamepad", "Gaming Accessories"),
    ("Nintendo Switch 2 Choose Your Game Bundle, 256GB Console with Joy-Con 2, 7.9-inch 1080p HDR Display", "Nintendo"),
    ("GIGABYTE Geforce RTX 5070 Ti Gaming pci_e_x16 OC 16G Graphics Card, 16GB 256-Bit GDDR7, GV-N507TGAMING OC-16GD Video Card", "Graphics Card"),
    ("ASUS ProArt P16 OLED (2025), AMD Ryzen AI 9 HX 370, RTX 5080-16GB,64GB RAM, 2TB SSD, 16\"/40.64cm Touchscreen, 4K, 120Hz,Windows 11", "Gaming Laptop"),
    ("Apple 13-inch MacBook Air M5 chip with 10 core CPU and 8 core GPU, 16GB, 512GB SSD - Midnight", "Gaming Laptop"),
    ("Acme 2 TB internal hard drive HDD, 3.5 inch SATA 6 Gb/s, 5400 RPM, 256 MB cache, for computer desktop PC", "HDD"),
    ("ULTRAZONE CPU Cooling Fan Dell Inspiron 15-5575, Inspiron 15-3583 Cooling Fan Laptop Cooler", "Accessories"),
    ("MSI X299 Raider DDR4 Intel Motherboard", "Motherboard"),
    ("DELL Inspiron 24 Core i5 (8 GB DDR4/512 GB SSD/Windows 11 Home/23.8 Inch Screen/Inspiron 5420) with MS Office", "Desktop PC"),
    ("DiskStation DS920+ NAS 64TB (4x16TB HDD, 20GB DDR4 RAM) Network Attached Storage Drive (4 Bay)", "Networking"),
])
def test_fifth_sweep(title, want):
    assert type_of(title) == want


@pytest.mark.parametrize("title,want", [
    # 27 October live audit: things that only say they work with a laptop, desktop, motherboard or cabinet
    ("SanDisk SDCZ73-032G-I35 32 Pen Drive Compatible with Laptop, Desktop Computer USB 2.0, USB 3.0 Metal Case", "Pen Drive"),
    ("EVM EVMPD/16GB 16 GB OTG Drive Compatible with Desktop Computer, Laptop USB 2.0 Metal Case", "Pen Drive"),
    ("ACME ATC1 converter, USB Type A to Type C, USB 3.0, plug and play, for laptops and smartphones", "Accessories"),
    ("Speaker for Legion Y7000 Y540 Y540-15ICH laptop, replacement internal speaker", "Accessories"),
    ("Acme SPU12T soundbar, Bluetooth, 12W RMS, USB powered 2.0 stereo sound bar, compact desktop soundbar for PC and laptop", "Speakers"),
    ("epos C1 High-Fidelity USB-C Crystal-Clear Audio,Noise Reduction,Chromebook Certified Wired", "Headset"),
    ("HG WORLD Dobe 14-IN-1 Sportwear NS-0125 For Switch OLED, V2 Console, All in One Gaming Accessory Kit", "Gaming Accessories"),
    ("ROCKTECH 4K Mini PC Box with 2.4G/5.0G Dual WiFi,H616 Quad - Android v4.4 (KitKat), NITEL, H616, 4 GB DDR3, 32 GB 10 Mini PC", "Other"),
    ("AtoZ Mart L298N Dual H-Bridge Motor Driver Module 5V-35V 2A Output AM1Socket SSI MEB Intel Q670 Chipset DDR2 Motherboard for Desktop", "Other"),
    ("KAVTRON 1st Gen Processor in-tel Core i3-550 3.2GHz for H55 Motherboard LGA-1156 3.2 GHz LGA 1156 1 Core Processor Designed for Desktop, Laptop", "Other"),  # Flipkart reseller junk, 13 Dec 2026
    ('A CONNECT Z Wired Combo Keyboard Mouse for Office and Study Combo Motherboard', "Bundles"),  # Keyboard until 2 January 2027: keyboard and mouse sets go in Bundles
    ("Frontech 8 Channel CCTV Power Supply, 12V DC Output, Metal Body, Long Input Range AC 150~275V, Efficient Power Adapter for DVR, CCTV Camera & Security", "Other"),
    ("Darahs Adaptor Power Supply Cord for Stage Piano's/Portable Keyboards/Piaggero Digital Worldwide Adaptor", "Other"),
    ("TEASER Multi-Purpose Wall Cabinet, 35 x 45 cm, Double Door, Grey with Orange Handles.", "Other"),
    ("Black Air BBQ/ Wood Stove 12V DC 23000 RPM Blower Fan with adjustable speed controller Fan with Heat Pipes Cabinet Cooler", "Other"),
    ("Cubonic x Memo DL03 FrostEdge Compact Design Wired Cooling & Turbo Airflow Fan with Radiator Cabinet Cooler", "Gaming Accessories"),  # Fans & Cooling until 2 January 2027: the A to Z read
    # and what those rules must leave alone
    ("TP-Link Archer TX20U Plus AX1800 Dual Antennas High Gain USB Adapter", "Networking"),
    ("MSI GeForce RTX 5070 World of Warcraft Midnight Light OC Edition 12GB Nvidia Graphic Card", "Graphics Card"),
    ("Logitech G435 Blue and Raspberry Wireless Gaming Headset With Mic 981-001063", "Headset"),
    ("Dell UltraSharp U2424H 24\"FHD IPS 120Hz 5ms USB-C Hub Monitor", "Monitor"),
    ("H55 Computer Motherboard Professional M.2 NGFF LGA 1156 Slot DDR3 8 Channel Memory 4 Phase Power Supply Gaming Motherboard", "Motherboard"),
    ("Resident Evil Requiem Standard Edition for Nintendo Switch 2 Games | Switch 2 Physical Games Cartridge | Survival Horror Action Ad", "Games"),
    ("Mini UPS Pro 12V 3A with Power Adapter | 6X 2600 mAh Battery | 12+ Hours Backup | Power Backup Supports Jio, Airtel and All 12V up", "UPS"),
])
def test_sixth_sweep(title, want):
    assert type_of(title) == want


def test_a_title_that_starts_with_a_maker_names_that_maker():
    from pph.normalize import brand_of
    assert brand_of("Sony PlayStation®5 Digital Edition (slim) Console Video Game & Ant Esports Dock5 RGB") == "Sony"
    assert brand_of("Lenovo V15 laptop, 16GB RAM, 512GB SSD, AMD Ryzen 5 7520U, 15.6 inch, DOS, grey") == "Lenovo"
    assert brand_of("Intel Core i3 12100F with NVIDIA RTX 3050 custom PC") == "NVIDIA"   # chip makers keep the list order
    assert brand_of("GIGABYTE B860M AORUS ELITE WIFI6E MOTHERBOARD") == "GIGABYTE"           # same maker: id spelling kept


@pytest.mark.parametrize("title,want", [
    # 27 Oct audit: drives and add-ons "for laptop" or "for Steam Deck" were filed as laptops
    ("OEM Samsun 256GB M.2 PCI-e NVMe SSD GEN 4X4 Internal Solid State Drive 30mm 2230 Form Factor M Key Steam Deck", "SSD"),
    ("Acme M.2 2230 NVMe SSD 1TB, Gen3x4 PCIe 3.0, internal solid state hard drive, fits Steam Deck & Surface Pro", "SSD"),
    ("Seagate FIRECUDA 500 GB Laptop Silver, White SATA Internal Solid State Hybrid Drive (ST500CP)", "SSD"),
    ("Acme 512GB 2.5 inch SATA solid state drive, for laptop and desktop, three years warranty", "SSD"),
    ("Acme 1TB 5400RPM notebook hard drive (2.5 inch), SATA 6.0 GB/s, 8MB", "HDD"),
    ("TOSHIBA MQ01ABF050 500GB 5400 RPM 8MB Cache 2.5 7mm SATA 3.0GB/s internal notebook hard drive", "HDD"),
])
def test_laptop_drives_are_drives(title, want):
    from pph.normalize import type_of
    assert type_of(title) == want


@pytest.mark.parametrize("title", [
    "ANT ESPORTS NC280 RGB Gaming Notebook Cooler",
    "Honeywell 3in1 HDMI to VGA, 3.5mm Audio Jack & Micro USB Port, 1080p@60Hz HDMI Resolution, VGA Resolution for Laptop",
])
def test_laptop_add_ons_are_not_laptops(title):
    from pph.normalize import type_of
    assert type_of(title) != "Gaming Laptop"


def test_laptops_that_list_their_ssd_are_still_laptops():
    from pph.normalize import type_of
    assert type_of("Acer Travellite Ryzen 3 5400U, 8 GB RAM, 256 GB SSD, DOS, Black UN.36WSI.00B") == "Gaming Laptop"
    assert type_of('ASUS ROG Strix G16 G614PR-RV032WS [R9-8940HX/16GB/1TB SSD/WIN11 Home+MSO/16.0"/12GB-RTX5070TI Graphics]') == "Gaming Laptop"


def test_terabyte_names_the_maker_only_at_the_start():
    # its E-02B speaker came out on five pages once "02b" alone stopped grouping unbranded parts
    from pph.normalize import brand_of
    ids = {_gid(t, "flipkart") for t in ["TERABYTE E-02B 4 W Laptop/Desktop Speaker", "TERABYTE KUBIX E-02B (USB powered) Laptop/Desktop Speaker",
                                          "TERABYTE \u2122 E-02B 2.0 Multimedia Computer Speakers"]}
    assert len(ids) == 1 and next(iter(ids)).startswith("speakers-terabyte-")
    assert _gid("Orbit E-02B wired USB desktop speakers for multimedia, set of two") not in ids
    assert brand_of("Generic 1 Terabyte NVMe SSD") != "Terabyte"


# --- 8 December 2026: a stored id that contradicts its own title is made again, so a wrongly joined page splits ---
@pytest.mark.parametrize("title,cat,stored,brand", [
    ("ACER Predator Hermes RGB 32GB ( 16GBx2 ) DDR5 7200MHz RAM (Black) ( CL34 )", "Memory/RAM", "memory-ram-g-skill-16gbx2-32gb-3600mhz-ddr4", "Acer"),
    ("G.Skill Trident Z5 RGB 32GB (16GBx2) DDR5 6000MHz RAM (Matte Black) F5-6000J3636F16GX2-TZ5RK", "Memory/RAM", "memory-ram-g-skill-16gbx2-32gb-3600mhz-ddr4", "G.Skill"),
    ("Asus Prime B760M-A DDR5 B760 Motherboard", "Motherboard", "motherboard-asus-b760m-ddr4-prime", "ASUS"),
    ("Antec NE1300G M ATX 3.0 SMPS 1000W 80 Plus Gold Power Supply", "Power Supply", "power-supply-antec-1300w-ne1300g", "Antec"),
    ("ASUS Dual GeForce RTX 3050 6GB Nvidia Graphic Card", "Graphics Card", "graphics-card-asus-3050-dual", "ASUS"),
])
def test_recategorize_splits_a_page_that_names_another_product(title, cat, stored, brand):
    from pph.normalize import recategorize
    new_cat, gid = recategorize(title, cat, stored, brand)
    assert new_cat == cat and gid != stored and gid == _gid(title)


@pytest.mark.parametrize("title,cat,stored,brand", [
    ("Crucial P3 Plus 1TB PCIe 4.0 3D NAND NVMe M.2 SSD CT1000P3PSSD8", "SSD", "ssd-crucial-1tb-ct1000p3pssd8-p3-plus", "Crucial"),
    ("ASUS Dual GeForce RTX 4060 OC 8GB Graphics Card", "Graphics Card", "graphics-card-asus-4060-dual", "ASUS"),
    ("Corsair Vengeance LPX 32GB (16GBX2) DDR4 3600MHz C18RAM - Black", "Memory/RAM", "memory-ram-corsair-16gbx2-32gb-3600mhz-c18ram-ddr4", "Corsair"),
    ("ASUS TUF Gaming B760M-Plus D4 Intel Motherboard", "Motherboard", "motherboard-asus-b760m-d4-plus-tuf", "ASUS"),
])
def test_recategorize_keeps_a_page_that_fits_its_title(title, cat, stored, brand):
    from pph.normalize import recategorize
    assert recategorize(title, cat, stored, brand) == (cat, stored)


def test_cards_sold_with_two_memory_sizes_get_two_pages():
    assert _gid("ASUS Dual GeForce RTX 3050 6GB Nvidia Graphic Card") != _gid("ASUS Dual GeForce RTX 3050 8GB Nvidia Graphic Card")
    assert _gid("ASUS Dual GeForce RTX 4060 Ti 8GB Graphic Card") != _gid("ASUS Dual GeForce RTX 4060 Ti 16GB Graphic Card")
    # a card sold with one memory size keeps the page it had
    assert _gid("ASUS Dual GeForce RTX 4060 OC 8GB Graphics Card") == _gid("ASUS Dual GeForce RTX 4060 OC Graphics Card")


def test_branded_kits_need_a_name_not_just_their_layout_and_timings():
    assert _gid("Acer Predator Pallas II 32GB (16GBx2) 6000MHz CL30 DDR5 RAM") != _gid("ACER Predator Vesta II 32GB ( 16GBx2 ) 6000MHz DDR5 RAM (Black) ( CL30 )")


def test_a_branded_listing_leaves_a_page_without_its_brand():
    from pph.normalize import recategorize
    t = "G.Skill Ripjaws 16GB (16GBx1) DDR4 3200MHz LAPTOP MEMORY"
    assert recategorize(t, "Memory/RAM", "memory-ram-16gb-3200-ddr4-zm16gud320", "G.Skill") == ("Memory/RAM", _gid(t))


def test_more_cards_sold_with_two_memory_sizes():
    assert _gid("MSI GEFORCE GT 730 4GB GRAPHIC CARD") != _gid("MSI GeForce GT 730 OC 2GB Nvidia Graphic Card")
    assert _gid("GIGABYTE Radeon RX 570 Gaming 4GB AMD Graphics Card") != _gid("GIGABYTE Radeon RX 570 Gaming 8GB AMD Graphic Card")


def test_a_board_leaves_a_page_whose_id_names_no_memory_generation():
    from pph.normalize import recategorize
    t = "ASUS TUF Gaming B760M-Plus DDR5 Intel Motherboard"
    assert recategorize(t, "Motherboard", "motherboard-asus-b760m-plus-tuf", "ASUS") == ("Motherboard", _gid(t))


def test_board_variant_letters_are_different_boards():
    assert _gid("MSI Pro H610M-B EX DDR4 Intel Motherboard") != _gid("MSI Pro H610M-S DDR4 Intel Motherboard")
    assert _gid("Asus Prime B760M-A DDR5 B760 Motherboard") != _gid("Asus Prime B760M-K DDR5 Motherboard")
    from pph.normalize import recategorize
    t = "MSI PRO H610M-G DDR4 Motherboard"
    assert recategorize(t, "Motherboard", "motherboard-msi-ddr4-h610m-pro", "MSI") == ("Motherboard", _gid(t))


def test_wifi_and_plain_versions_of_a_board_are_different_boards():
    assert _gid("ASUS PRIME B650M-A WIFI DDR5 AMD Motherboard") != _gid("ASUS PRIME B650M-A DDR5 AMD Motherboard")


def test_a_board_variant_letter_after_a_space_is_the_same_board_as_after_a_hyphen():
    assert _gid("GIGABYTE B650M H DDR5 AMD Motherboard") == _gid("GIGABYTE B650M-H DDR5 AMD Motherboard")
    assert _gid("GIGABYTE B650M H DDR5 AMD Motherboard") != _gid("GIGABYTE B650M K DDR5 AMD Motherboard")
    assert _gid("Asus ROG STRIX B760 I GAMING WIFI DDR5 Motherboard") != _gid("Asus ROG STRIX B760 F GAMING WIFI DDR5 Intel Motherboard")
    assert _gid("MSI PRO H610M E DDR4 LGA 1700Socket Micro-ATX Intel H610 Chipset DDR4 Motherboard for Desktop").endswith("-h610me")
    # Gigabyte's short name for Aorus Elite is "B860M A ELT": the A is not a variant letter
    assert "b860ma" not in _gid("Gigabyte B860M Aorus Elite WiFi6E ICE LGA 1851 mATX Motherboard B860M A ELT WF6E ICE")


def test_a_board_id_says_wifi_once():
    from pph.normalize import group_id
    assert group_id("Gigabyte", "b860m-ds3h-wifi6e", "Gigabyte B860M DS3H WIFI6E Motherboard", "Motherboard") == "motherboard-gigabyte-b860m-ds3h-wifi6e"
    assert group_id("ASUS", "b650m-plus-tuf", "ASUS TUF B650M-Plus WiFi Motherboard", "Motherboard") == "motherboard-asus-b650m-plus-tuf-wifi"


def test_a_card_id_says_its_memory_once():
    from pph.normalize import group_id
    assert group_id("MSI", "3050-8gb-ventus", "MSI RTX 3050 Ventus 8GB Graphics Card", "Graphics Card") == "graphics-card-msi-3050-8gb-ventus"


def test_a_stored_id_naming_a_brand_the_title_no_longer_has_is_remade():
    from pph.normalize import recategorize
    # "Core" in a cabinet's name used to make it Intel's
    t = "COCONUT Core 100M Gaming Cabinet, Mid ATX - Black"
    assert recategorize(t, "PC Case/Chassis", "pc-case-chassis-intel-100m-coconut", "Generic") == ("PC Case/Chassis", "pc-case-chassis-100m")


def test_a_spaced_m_is_the_board_size_not_a_variant():
    from pph.normalize import _board_variant
    assert _board_variant("Gigabyte B550 M AORUS Elite AM4 Motherboard") == []
    assert _board_variant("Biostar H310 M.2 Motherboard") == []
    assert _board_variant("ASUS PRIME B650M-A Motherboard") == ["b650ma"]


# 14 December 2026: pages that mixed two products (fan pack sizes, product lines left out of the key, laptop and
# desktop RAM, RGB and plain kits, unbranded mice keyed only on DPI or a short code)
@pytest.mark.parametrize("a,b", [
    ('ARCTIC P12 120mm Non-RGB Cabinet Fan (Black) (Single Pack)', 'ARCTIC P12 Non-RGB 120mm Cabinet Fan ( Black ) ( Five Pack )'),
    ('ARCTIC P12 120mm Non-RGB Cabinet Fan (Black) (Single Pack)', 'ARCTIC BioniX P12 A-RGB 3-Pack 120mm PWM Fan With Daisy Chain Cabinet fan'),
    ('ARCTIC P14 PWM PST ARGB 140mm CPU Cabinet Fan ( Black )', 'Arctic BioniX P14 ARGB White 140mm 3-Pack Cabinet Fan'),
    ('INNO3D GeForce RTX 5070 Ti X3 OC 16GB Nvidia Graphic Card', 'INNO3D GeForce RTX 5070 Ti Ichill X3 OC 16GB Nvidia Graphic Card'),
    ('Archer Tech Wireless Gaming Mouse 3 Connectivity 1000 DPI, RGB, 7 Programable Buttons Ergonomic Touch Gaming Mouse', 'Consistent Nova Wired Mouse | Ergonomic Design | 1000 DPI | Optical Sensor'),
    ('KITECH M100 Wired Ambidextrous Optical Mouse', 'Rapoo M100 Silent Wireless Mouse - Green'),
    ('Kingston Value 32GB 5600MHz CL46 DDR5 Laptop RAM', 'Kingston Value Series 32GB 5600MHz CL46 DDR5 RAM'),
    ('Corsair Vengeance 16GB 5600MHz CL40 DDR5 RAM', 'CORSAIR Vengeance RGB 16GB ( 16GB x 1 ) 5600MHz DDR5 RAM ( Black ) ( CL40 )'),
    ('G.Skill Trident Z5 Neo RGB 32GB (16GBx2) 6000MHz CL30 DDR5 RAM', 'G.SKILL Trident Z5 RGB 32GB ( 16GBx2 ) 6000MHz DDR5 RAM ( CL30 )'),
    ('ADATA XPG LANCER BLADE 16GB DDR5 6000Mhz CL30 Desktop Memory AX5U6000C3016G-SLABBK', 'ADATA XPG LANCER RGB 16GB 6000MHZ CL30 DDR5 RAM AX5U6000C3016G-CLARBK'),
    ('ACER Predator Vesta II 32GB ( 16GBx2 ) 6000MHz DDR5 RAM (Black) ( CL30 )', 'ACER Predator Vesta II RGB 32GB ( 16GBx2 ) 6000MHz DDR5 RAM ( Black ) ( CL30 )'),
])
def test_mixed_pages_split_into_their_products(a, b):
    assert _gid(a) and _gid(b) and _gid(a) != _gid(b)


@pytest.mark.parametrize("a,b", [
    ('INNO3D GeForce RTX 5070 Ti X3 OC 16GB Nvidia Graphic Card', 'Inno3D Rtx 5070 Ti X3 OC 16Gb GDDR7 Graphics Card'),
    ('G.Skill Trident Z5 Neo RGB 32GB (16GBx2) 6000MHz CL30 DDR5 RAM', 'G.SKILL Trident Z5 Neo RGB 32GB ( 16GBx2 ) 6000MHz DDR5 RAM ( CL30 )'),
    ('Rapoo M100 Silent Wireless Mouse - Green', 'Rapoo M100 Silent Wireless Mouse (Blue)'),
    ('Kingston Value 32GB 5600MHz CL46 DDR5 Laptop RAM', 'KINGSTON Value 32GB ( 32GB x 1 ) 5600MHz DDR5 Laptop RAM ( CL46 )'),
    ('Corsair Vengeance 16GB 5600MHz CL40 DDR5 RAM', 'Corsair Vengeance DDR5 16GB 5600MHz CL40 Black Desktop Memory CMK16GX5M1B5600Z40'),
    ('ACER Predator Vesta II RGB 32GB ( 16GBx2 ) 6000MHz DDR5 RAM ( Black ) ( CL30 )', 'Acer Predator Vesta II RGB Series 32GB (16GBx2) DDR5 6000MHz CL30 Desktop Ram (Black)'),
    ('ARCTIC BioniX P12 A-RGB 3-Pack 120mm PWM Fan With Daisy Chain Cabinet fan', 'ARCTIC BioniX P12 A-RGB 3-Pack 120mm PWM Fan With Daisy Chain Cabinet fan (White)'),
])
def test_colour_and_wording_still_share_a_page(a, b):
    assert _gid(a) == _gid(b, "flipkart")


# 14 December 2026: a listing already stored on a mixed page moves at the roll-up, not only when its store is scraped again
@pytest.mark.parametrize("title,cat,stored,brand", [
    ("ARCTIC BioniX P12 A-RGB 3-Pack 120mm PWM Fan With Daisy Chain Cabinet fan", "Fans & Cooling", "fans-cooling-arctic-120mm-p12--rgb", "Arctic"),
    ("Kingston Value 32GB 5600MHz CL46 DDR5 Laptop RAM", "Memory/RAM", "memory-ram-kingston-32gb-5600mhz-cl46-ddr5-value", "Kingston"),
    ("INNO3D GeForce RTX 5070 Ti Ichill X3 OC 16GB Nvidia Graphic Card", "Graphics Card", "graphics-card-inno3d-5070ti-inno3d-x3--oc", "Inno3D"),
    ("Consistent Nova Wired Mouse | Ergonomic Design | 1000 DPI | Optical Sensor", "Mouse", "mouse-1000", "Generic"),
])
def test_recategorize_moves_a_listing_off_a_mixed_page(title, cat, stored, brand):
    from pph.normalize import recategorize
    new_cat, gid = recategorize(title, cat, stored, brand)
    assert new_cat == cat and gid != stored


def test_recategorize_leaves_a_single_fan_on_its_page():
    from pph.normalize import recategorize
    stored = _gid("ARCTIC P12 120mm Non-RGB Cabinet Fan (Black) (Single Pack)")
    assert recategorize("ARCTIC P12 120mm Non-RGB Cabinet Fan (Black) (Single Pack)", "Fans & Cooling", stored, "Arctic") == ("Fans & Cooling", stored)


@pytest.mark.parametrize("a,b", [
    ("Gigabyte Z890 UD DDR5 Intel Motherboard", "Gigabyte Z890 AI TOP DDR5 Intel Motherboard"),
    ("MSI B850M GAMING WIFI AMD Motherboard", "MSI MAG B850M MORTAR WIFI Motherboards"),
    ("MSI MEG X870E ACE MAX AM5 ATX Motherboard", "MSI MEG X870E GODLIKE MAX AM5 E-ATX Motherboard"),
    ("ASROCK Z590 Steel Legend DDR4 Intel Motherboard", "ASROCK Z590 OC Formula DDR4 Intel Motherboard"),
    ("MSI B760M Bomber WIFI DDR5 Intel Motherboard", "MSI B760M Gaming Wifi DDR5 Intel Motherboard"),
    ("ASROCK Z890 Lightning WIFI DDR5 Intel Motherboard", "ASROCK Z890 Live Mixer WIFI DDR5 Intel Motherboard"),
    ("MSI MAG Shield 100R ARGB ATX Mid Tower Cabinet (Black)", "MSI MAG PANO 100R PZ ARGB ATX Black Mid Tower Case"),
    ("Corsair 5000D Tempered Glass E-ATX White Mid Tower Case", "Corsair FRAME 5000D E-ATX WORKSTATION Modular Mid-Tower PC Case (Black)"),
    ("COOLER MASTER MasterFrame 700 Open Air Frame EATX Mid Tower Cabinet (Black)", "COOLER MASTER HAF 700 FULL-TOWER E-ATX CABINET"),
    ("ARCTIC P12 PWM PST 120MM CABINET FAN BLACK", "ARCTIC P12 Slim 120mm PST PWM Non-RGB Cabinet Fans (Black)"),
])
def test_line_names_split_boards_cases_and_fans(a, b):
    assert _gid(a) and _gid(b) and _gid(a) != _gid(b)


@pytest.mark.parametrize("a,b", [
    ("MSI MAG B850M MORTAR WIFI AMD Motherboard", "MSI MAG B850M Mortar WiFi Motherboards"),
    ("MSI MAG PANO 100R PZ ARGB ATX MID TOWER CASE (WHITE)", "MSI MAG PANO 100R PZ White ARGB ATX Mid Tower Case"),
    # an open-frame case is a style, not Corsair's Frame line
    ("THERMALTAKE Core P5 Ti ATX Mid Tower Cabinet (Space Grey)", "Thermaltake Core P5 Ti Tempered Glass Open Frame Computer Case"),
    # "3-Fan Pack" and "3x 120mm" are triple packs too
    ("THERMALTAKE CT120 EX ARGB REVERSE PC COOLING FAN, BLACK (3-FAN PACK)", "THERMALTAKE CT120 EX ARGB Cabinet Fan ( Black ) ( Triple Pack )"),
])
def test_line_names_keep_one_page_per_board_or_case(a, b):
    assert _gid(a) == _gid(b, "flipkart")


def test_recategorize_ignores_a_split_suffix_when_looking_for_a_line_name():
    from pph.normalize import recategorize
    t = "ARCTIC P12 Slim 120mm PST PWM Non-RGB Cabinet Fans (Black) (Single Pack)"
    assert recategorize(t, "Fans & Cooling", "fans-cooling-arctic-120mm-p12--pst-rgb-slim", "Arctic") == ("Fans & Cooling", _gid(t))


def test_three_x_120mm_is_a_triple_pack_and_joins_the_3_pack_by_its_code():
    from pph.merge import merge_map
    a = "Lian Li UNI FAN SL Wireless 3x 120mm Fan Kit White (12SL1W3W)"
    b = "LIAN LI UNI FAN SL120 WIRELESS 3 PACK WHITE 12SL1W3W"
    assert _gid(a).endswith("-pk3") and _gid(b, "flipkart").endswith("-pk3")
    m = merge_map([{"group_id": _gid(a), "title": a, "price": 9900, "category": "Fans & Cooling", "brand": "Lian Li"},
                   {"group_id": _gid(b, "flipkart"), "title": b, "price": 9200, "category": "Fans & Cooling", "brand": "Lian Li"}])
    assert len(m) == 1


@pytest.mark.parametrize("title", [
    "ANT ESPORTS 511 AIR 5F MID TOWER (E-ATX/ATX/M-ATX/M-ITX) BLACK CABINET (2x120mm, 3x140mm fans)",
    "ARCTIC LIQUID FREEZER III PRO 360 - AIO CPU COOLER, 3 X 120 MM WATER COOLER",
])
def test_fans_counted_in_a_case_or_cooler_are_not_a_pack(title):
    assert "-pk" not in _gid(title)


# --- 14 December 2026, second pass: short model names and the last category leftovers ---
@pytest.mark.parametrize("a,b", [
    ("Arctic Freezer 8A Compact AMD Air CPU Cooler", "Arctic Freezer 8i Compact Intel Air CPU Cooler"),
    ("ARCTIC Freezer 8A Single Tower CPU Air Cooler", "Arctic Freezer 36 A-RGB CPU Cooler - Black"),
    ("NZXT H6 Flow ATX Mid Tower Cabinet (Black)", "NZXT H5 Flow ATX Mid Tower Cabinet (White)"),
    ("ANT ESPORTS Crystal X2 ARGB ATX Mid Tower Cabinet (Black)", "Ant Esports Crystal XL ARGB (ATX) Mid Tower Cabinet (Black)"),
    ("ANT ESPORTS Crystal X2 ARGB ATX Mid Tower Cabinet (Black)", "Ant Esports Crystal X4 Argb Atx Mid Tower Cabinet (Grey)"),
    ("GIGABYTE AORUS WATERFORCE II 360 LIQUID CPU COOLER", "Gigabyte Aorus Waterforce X 360 ARGB CPU Liquid Cooler"),
    ("GIGABYTE Aorus Waterforce II 360 ARGB 360mm CPU Liquid Cooler ( Black )", "GIGABYTE AORUS Waterforce II 360 ICE 360mm ARGB CPU Liquid Cooler (White)"),
    ("MSI Radeon RX 6800 XT Gaming Z Trio 16GB AMD Graphic Card", "MSI RX 6800 XT Gaming X Trio 16GB AMD Graphic Card"),
])
def test_short_model_names_get_their_own_pages(a, b):
    assert _gid(a) and _gid(b) and _gid(a) != _gid(b)


@pytest.mark.parametrize("a,b", [
    ("NZXT H6 Flow ATX Mid Tower Cabinet (Black)", "NZXT H6 Flow (ATX) Mid Tower Cabinet (Black)"),
    ("Arctic Freezer 36 A-RGB CPU Cooler - Black", "Arctic Freezer 36 A-RGB CPU Cooler - White"),
    ("ANT ESPORTS Crystal X2 ARGB ATX Mid Tower Cabinet (Black)", "ANT ESPORTS Crystal X2 ARGB ATX Mid Tower Cabinet (White)"),
])
def test_short_model_names_still_share_a_page_across_colours_and_stores(a, b):
    assert _gid(a) == _gid(b, "flipkart")


@pytest.mark.parametrize("title,want", [
    ("Nzxt H510 Elite (Matte White)", "PC Case/Chassis"),
    ("Nzxt H510I (Matte Black)", "PC Case/Chassis"),
    ("i2cart Stylish USB Mouse and Keyboard Shortcut Mousepad Combo for Computer RMS1177 Wired Ambidextrous Optical Mouse", "Mouse"),
])
def test_last_category_leftovers(title, want):
    from pph.normalize import type_of
    assert type_of(title) == want


def test_techscope_earbuds_are_not_headsets():
    from pph.normalize import type_of
    assert type_of("TECHSCOPE ANCBUDSTWSFH@019 Bluetooth") == "Other"
    assert type_of("TECHSCOPE FHANCBUDSTWS@1 Bluetooth") == "Other"


def test_recategorize_moves_a_short_model_off_a_title_word_page():
    from pph.normalize import recategorize
    t = "Arctic Freezer 8i Compact Intel Air CPU Cooler"
    assert recategorize(t, "Fans & Cooling", "fans-cooling-arctic-arctic-freezer-compact-air", "Arctic") == ("Fans & Cooling", _gid(t))


def test_recategorize_keeps_a_split_page_of_a_listing_with_no_model():
    # the roll-up's "--" suffix names no product part: the listing stays on the split page it was given
    from pph.normalize import group_id, recategorize
    t = "Acme GT Racing Cockpit PC Tray"
    g = group_id("Acme", "", t, "Gaming Accessories") + "--pc"
    assert recategorize(t, "Gaming Accessories", g, "Acme") == ("Gaming Accessories", g)


def test_a_gram_size_is_not_a_short_model_name():
    # "8g" names a size: the MX-4 and MX-6 8 g tubes must not share a page through it
    assert _gid("Arctic MX-4 8g Premium Performance Thermal Paste") != _gid("Arctic MX-6 8g Premium Performance Thermal Paste")


def test_recategorize_moves_a_paste_keyed_by_its_size_alone():
    from pph.normalize import recategorize
    t = "Arctic MX-4 8g Premium Performance Thermal Paste"
    assert recategorize(t, "Thermal Paste", "thermal-paste-arctic-arctic-premium-performance-thermal-paste", "Arctic") == ("Thermal Paste", _gid(t))


def test_a_paste_size_written_with_a_space_shares_the_page():
    assert _gid("ARCTIC MX-7 (2 g) - Ultimate Performance Thermal Paste") == _gid("ARCTIC MX-7 2g Thermal Paste without MX Cleaner", "flipkart")


# --- 14 December 2026, third pass: the last mixed pages (real store titles) ---
@pytest.mark.parametrize("a,b", [
    ("Asus TUF Gaming H1 Gaming Headset", "ASUS TUF Gaming H1 Wireless Headset"),
    ("Asus TUF Gaming H1 Gaming Headset", "Asus TUF Gaming H1 Gen II Headset with Mic"),
    ("Fractal Design Define C (ATX) Mid Tower Cabinet Solid (Black)", "Fractal Design Define 7 (E-ATX) Mid Tower Cabinet (Black)"),
    ("Cougar MX600 Air ARGB White E-ATX Mid Tower Case", "Cougar MX600 RGB Full Tower Cabinet (Black)"),
    ("THRUSTMASTER T-16000M WW FCS", "Thrustmaster T-16000M FCS HOTAS Controller Worldwide Version - Flight & Space"),
    ("THRUSTMASTER T-16000M WW FCS", "THRUSTMASTER T-16000M FCS FLIGHT PACK"),
    ("Thrustmaster T-16000M FCS HOTAS Controller Worldwide Version - Flight & Space", "THRUSTMASTER T-16000M FCS FLIGHT PACK"),
])
def test_last_mixed_pages_split(a, b):
    assert _gid(a, "computec") != _gid(b, "computec")


@pytest.mark.parametrize("a,b", [
    ("ASUS TUF Gaming H1 Wireless Headset", "ASUS TUF Gaming H1 2.4 GHz Wireless+Bluetooth Gaming Headphone ( Black )"),
    ("Cougar MX600 Air ARGB White E-ATX Mid Tower Case", "Cougar MX600 Air ARGB Black E-ATX Mid Tower Case"),
    ("THRUSTMASTER T-16000M FCS FLIGHT PACK", "THRUSTMASTER T.16000M FCS Flight Pack Flight Game Controller Joystick PC"),
])
def test_last_mixed_pages_keep_one_page_per_product(a, b):
    assert _gid(a, "computec") == _gid(b, "computec")


def test_usb_gen_2_is_not_a_model_generation():
    assert _gid("Acme X9 1TB USB 3.2 Gen 2 Portable SSD", "computec") == _gid("Acme X9 1TB USB 3.2 Portable SSD", "computec")


def test_a_rapoo_mouse_and_a_kitech_mouse_with_one_model_name_stay_apart():
    assert _gid("KITECH M20 Wired Ambidextrous Optical Mouse", "flipkart") != _gid("RAPOO M20 Ambidextrous Optical Mouse", "flipkart")
    assert _gid("RAPOO M20 Ambidextrous Optical Mouse", "flipkart") == _gid("RAPOO M20 Wireless Mouse, 2.4 GHz with USB Nano Receiver", "computec")


@pytest.mark.parametrize("a,b", [
    ("Logitech G733 Lightspeed RGB Gaming Headset - Black", "LOGITECH G733 LIGHTSPEED WIRELESS RGB HEADPHONES BLACK"),
    ("Ant Value Chassis VM10 Compact Air-Flow Cabinet Black", "Ant Value VM10 Gaming Cabinet Black"),
])
def test_wireless_only_headsets_and_airflow_cases_keep_one_page(a, b):
    assert _gid(a, "computec") == _gid(b, "computec")


def test_thermaltake_lines_with_one_number_stay_apart():
    assert _gid("THERMALTAKE Divider 500 Snow ARGB ATX Mid Tower Cabinet (White)", "computec") != \
        _gid("Thermaltake Ceres 500 TG ARGB Snow White E-ATX Mid Tower Case", "computec")
    assert _gid("THERMALTAKE The Tower 500 EATX Mid Tower Cabinet (Black)", "computec") != \
        _gid("THERMALTAKE View 500 EATX Mid Tower Cabinet (Black)", "computec")


def test_thermaltake_tower_and_view_with_one_number_stay_apart():
    assert _gid("THERMALTAKE Tower 300 MATX Micro Tower Cabinet ( Black )", "computec") != \
        _gid("THERMALTAKE View 300 MX ARGB EATX Mid Tower Cabinet (Black)", "computec")
    assert _gid("Thermaltake Tower 600 Bubble Pink Mid Tower Cabinet", "computec") != \
        _gid("THERMALTAKE View 600 TG EATX Full Tower Cabinet ( Mint Strawberry )", "computec")


def test_a_kit_for_a_case_is_an_accessory():
    from pph.normalize import type_of
    assert type_of("Thermaltake LCD Panel Kit for Ceres 500 PC Chassis") == "Accessories"
    assert type_of("Thermaltake Ceres 500 TG ARGB Snow White E-ATX Mid Tower Case") == "PC Case/Chassis"
