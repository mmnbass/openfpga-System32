#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""build_roms.py: make the ROM images of the Sega System 32 core for Analogue Pocket (mmnbass.System32) from your own MAME ROM sets.

    python3 build_roms.py --out <SD card>/Assets/segas32/common  <MAME set> [<MAME set> ...]

<MAME set> is a .zip file or a folder. Supported sets (MAME names):

  ga2, ga2u, ga2j              Golden Axe: The Revenge of Death Adder (World Rev B, US Rev A, Japan)
  spidman, spidmanu, spidmanj  Spider-Man: The Videogame (World, US Rev A, Japan)
  sonic, sonicp                SegaSonic The Hedgehog (Japan rev. C, Japan prototype); from sonic also sonic_en_main.bin and
                               sonic_enr_main.bin, the English restoration (a reconstruction from rev. C's unused English dialogue
                               graphics, with Eggman or with the Western Robotnik graphics; not a dump of an official release)
  alien3, alien3u, alien3j     Alien3: The Gun (World, US Rev A, Japan); also <set>_eeprom.bin, the set's factory EEPROM (calibrated
                               guns), used by the core only while the set has no save; optional (without it: an erased-EEPROM start)
  svf, svfo, svs,              Super Visual Football: European Sega Cup (Rev A, and the original svfo), Super Visual Soccer:
  jleague, jleagueo            Sega Cup (US, Rev A), The J.League 1994 (Japan, Rev A), The J.League 1994 (Japan)
  darkedge, darkedgej          Dark Edge (World, Japan)
  brival, brivalj              Burning Rival (World, Japan)
  dbzvrvs                      Dragon Ball Z: V.R. V.S. (Japan, Rev A)

Merged, split and non-merged sets all work: every ROM part is found by its CRC32, whatever the file is called, so give the tool every
zip you have for a game (a SPLIT regional set needs its parent zip as well: ga2.zip, spidman.zip).

For each game whose parts are all present the tool writes four images (main, tiles, sprites, sound) named as the core's Game files
expect (<set>_main.bin, <set>_tiles.bin, <set>_sprites.bin, <set>_sound.bin). Before writing it checks the length and the CRC32 of
every part's actual contents, and afterwards the SHA-256 of every finished image that has been tested on hardware (a set not yet
tested on hardware is built from the MAME set definition alone, and the tool says so). Nothing is written for a game unless all
four images match. Missing or wrong parts are listed by name, size and CRC32.

  --game <set>          build only this set   (default: every game whose parts are all present; an error if none is)
  --force               replace existing image files in --out (default: refuse)
  --no-variants         do not make the SegaSonic English restoration images

Layouts: the upstream core's MRA files (references/s32 releases/: Golden Axe ... (US, Rev A).mra and Spider-Man The Videogame.mra; the
sets added in v0.4.0 from their own upstream MRA files, part names and sizes from MAME segas32.cpp),
rom index 4 = main, 6 = tiles, 9 = sprites, 5 = sound. Exit status: 0 = all requested images written and verified, 1 = parts missing or
wrong, 2 = usage. Needs only Python 3.8+. No ROM data is contained in this file.
"""
import argparse
import hashlib
import os
import sys
import zipfile
import zlib
from pathlib import Path

# A layout is a list of steps, concatenated: ("part", crc) appends that part whole; ("inter", width, [(crc, map), ...]) interleaves parts
# MRA-style: output words of `width` bits; in a map, the digit at position i from the RIGHT is the part's byte (digit - 1) that goes to
# output byte i (0 = no byte from this part).
def _rep(step, n):
    return [step] * n

GAMES = {
    "ga2u": {
        "title": "Golden Axe: The Revenge of Death Adder (US, Rev A)",
        "sets": "ga2u (a split set also needs its parent ga2)",
        "parts": {  # crc: (MAME name, size)
            0x87182FEA: ("epr-14960a.ic17", 0x20000), 0xAB787CF4: ("epr-14957a.ic8", 0x20000),
            0x7293D5C3: ("epr-15146a.ic18", 0x40000), 0x0DA61782: ("epr-15145a.ic9", 0x40000),
            0x4781D4CB: ("epr-14945.ic36", 0x10000), 0xFD4D4B86: ("mpr-14944.ic35", 0x100000),
            0x24D40333: ("mpr-14943.ic34", 0x100000), 0xA89B0E90: ("mpr-14942.ic24", 0x100000),
            0x75050D4A: ("mpr-14948.ic14", 0x200000), 0xB53E62F4: ("mpr-14947.ic5", 0x200000),
            0x152C716C: ("mpr-14949.ic32", 0x200000), 0xFDB1A534: ("mpr-14951.ic30", 0x200000),
            0x33BD1C15: ("mpr-14953.ic28", 0x200000), 0xE42684AA: ("mpr-14955.ic26", 0x200000),
            0x15FD0026: ("mpr-14950.ic31", 0x200000), 0x96F96613: ("mpr-14952.ic29", 0x200000),
            0x39B2AC9E: ("mpr-14954.ic27", 0x200000), 0x298FCA50: ("mpr-14956.ic25", 0x200000),
        },
        "images": {
            "main": (_rep(("part", 0x87182FEA), 4) + _rep(("part", 0xAB787CF4), 4)
                     + _rep(("inter", 16, [(0x7293D5C3, "01"), (0x0DA61782, "10")]), 2),
                     0x200000, "72b2bbc22b3df2d15f9fca9626e0e6cf2c34f79c5a4d15f0718938bedcec2dfa"),
            "tiles": ([("inter", 16, [(0x75050D4A, "01"), (0xB53E62F4, "10")])],
                      0x400000, "55f80c6e7675826dbb74e470e319672ab46fed98839ad6fd6a2377da8a0242d5"),
            "sprites": ([("inter", 64, [(0x152C716C, "00000021"), (0xFDB1A534, "00002100"), (0x33BD1C15, "00210000"), (0xE42684AA, "21000000")]),
                         ("inter", 64, [(0x15FD0026, "00000021"), (0x96F96613, "00002100"), (0x39B2AC9E, "00210000"), (0x298FCA50, "21000000")])],
                        0x1000000, "b21be8a2f47aab2f3a253ea68a96478e5bb43dec8715cd8ce4b3ed52836ca35b"),
            "sound": (_rep(("part", 0x4781D4CB), 16) + [("part", 0xFD4D4B86), ("part", 0x24D40333), ("part", 0xA89B0E90)],
                      0x400000, "b19dffa4b9376952df5f10f59f40958fb58a2aa05238438b4933607b634b4268"),
        },
    },
    "spidman": {
        "title": "Spider-Man: The Videogame (World)",
        "sets": "spidman",
        "parts": {
            0xD900219C: ("epr-14307.ic13", 0x20000), 0x64379DC6: ("epr-14306.ic7", 0x20000),
            0x8A746C42: ("epr-14281.ic14", 0x20000), 0x3C8148F7: ("epr-14280.ic6", 0x20000),
            0x25AEFAD6: ("epr-14285.ic35", 0x40000), 0x760542D4: ("mpr-14284.ic31", 0x80000),
            0xC863A91C: ("mpr-14283.ic26", 0x80000), 0xEA20979E: ("mpr-14282.ic22", 0x80000),
            0x490F95A1: ("mpr-14291-s.ic38", 0x100000), 0x38570582: ("mpr-14289-s.ic29", 0x100000),
            0xA144162D: ("mpr-14290-s.ic34", 0x100000), 0x3188B636: ("mpr-14288-s.ic25", 0x100000),
            0xCE59231B: ("mpr-14299-h.ic36", 0x100000), 0x2745C84C: ("mpr-14298-h.ic32", 0x100000),
            0x29CB9450: ("mpr-14297-h.ic27", 0x100000), 0x9D8CBD31: ("mpr-14296-h.ic23", 0x100000),
            0x29591F50: ("mpr-14295-h.ic37", 0x100000), 0xFA86B794: ("mpr-14294-h.ic33", 0x100000),
            0x52899269: ("mpr-14293-s.ic28", 0x100000), 0x41F71443: ("mpr-14292-s.ic24", 0x100000),
        },
        "images": {
            "main": (_rep(("part", 0xD900219C), 4) + _rep(("part", 0x64379DC6), 4)
                     + _rep(("inter", 16, [(0x8A746C42, "01"), (0x3C8148F7, "10")]), 4),
                     0x200000, "a0211f216c7380e6a40580745625eaea06cad2ff033fd7a02704074d719d6db9"),
            "tiles": ([("inter", 32, [(0x490F95A1, "0001"), (0x38570582, "0010"), (0xA144162D, "0100"), (0x3188B636, "1000")])],
                      0x400000, "768d4fe9e2e57df3912d8950d979a8e74b724f1db38f6bec798993888733f5dd"),
            "sprites": ([("inter", 64, [(0xCE59231B, "00000001"), (0x2745C84C, "00000010"), (0x29CB9450, "00000100"), (0x9D8CBD31, "00001000"),
                                        (0x29591F50, "00010000"), (0xFA86B794, "00100000"), (0x52899269, "01000000"), (0x41F71443, "10000000")])],
                        0x800000, "72746d1c815e81fd1d3ab62605fa3250e395cedc1d2647ac3d47a2821ce7adeb"),
            "sound": (_rep(("part", 0x25AEFAD6), 4) + _rep(("part", 0x760542D4), 2) + _rep(("part", 0xC863A91C), 2) + _rep(("part", 0xEA20979E), 2),
                      0x400000, "e9ab7793764fad5fa03a17b7801a2cd415b516cb6ad4db0f91df1e2c048536dc"),
        },
    },
}
GAMES["sonic"] = {
    "title": "SegaSonic The Hedgehog (Japan, rev. C)",
    "sets": "sonic",
    "parts": {
        0x25E3C27E: ("epr-15787c.ic17", 0x20000), 0xEFE9524C: ("epr-15786c.ic8", 0x20000),
        0x65B06C25: ("epr-15781c.ic18", 0x40000), 0x2DB66FD2: ("epr-15780c.ic9", 0x40000),
        0x0FE7422E: ("epr-15785.ic36", 0x40000), 0x42F06714: ("mpr-15784.ic35", 0x100000),
        0xE4220EEA: ("mpr-15783.ic34", 0x100000), 0xCF56B5A0: ("mpr-15782.ic33", 0x100000),
        0x4378F12B: ("mpr-15789.ic14", 0x100000), 0xA6ED5D7A: ("mpr-15788.ic5", 0x100000),
        0xC69D51B1: ("mpr-15790.ic32", 0x200000), 0x1006BB67: ("mpr-15792.ic30", 0x200000),
        0x8672B480: ("mpr-15794.ic28", 0x200000), 0x95B8011C: ("mpr-15796.ic26", 0x200000),
        0x42217066: ("mpr-15791.ic31", 0x100000), 0x75BAFE55: ("mpr-15793.ic29", 0x100000),
        0x7F3DAD30: ("mpr-15795.ic27", 0x100000), 0x013C6CAB: ("mpr-15797.ic25", 0x100000),
    },
    "images": {
        "main": (_rep(("part", 0x25E3C27E), 4) + _rep(("part", 0xEFE9524C), 4)
                 + _rep(("inter", 16, [(0x65B06C25, "01"), (0x2DB66FD2, "10")]), 2),
                 0x200000, "80de6ab3f66e400f207d2cf120b364ae9b9469eead3c774e674b71861498ff60"),
        "tiles": ([("inter", 16, [(0x4378F12B, "01"), (0xA6ED5D7A, "10")]), ("fill", 0x200000, 0xFF)],
                  0x400000, "2c743d749f47298014b66ad755f2a07acd07c2789f8cb1b61b65655ed1fab9ef"),
        "sprites": ([("inter", 64, [(0xC69D51B1, "00000021"), (0x1006BB67, "00002100"), (0x8672B480, "00210000"), (0x95B8011C, "21000000")]),
                     ("inter", 64, [(0x42217066, "00000021"), (0x75BAFE55, "00002100"), (0x7F3DAD30, "00210000"), (0x013C6CAB, "21000000")]),
                     ("fill", 0x400000, 0xFF)],
                    0x1000000, "c98f4d6afb292919f7fcbac1682829a19a6c40ebd4219e620c6db713348cda4d"),
        "sound": (_rep(("part", 0x0FE7422E), 4) + [("part", 0x42F06714), ("part", 0xE4220EEA), ("part", 0xCF56B5A0)],
                  0x400000, "1c38973d757e0c1a1cc1efeef5a3fb366bd5b52f5e87c27b204cafbd4586d982"),
    },
}
# The prototype: every ROM but one differs; tile and sprite ROMs are byte-wide (MAME: ROM_LOAD32_BYTE at offsets 0, 2, 1, 3 and
# ROM_LOAD64_BYTE at 0-7), 2 MB of tiles (the image's upper half is filled FF, as in the retail set) and 8 MB of sprites.
# Its SHA-256 values are the images tested on hardware with core 0.2.0.
GAMES["sonicp"] = {
    "title": "SegaSonic The Hedgehog (Japan, prototype)",
    "sets": "sonicp",
    "parts": {
        0xDA05DCBB: ("sonpg0.bin", 0x20000), 0xC57DC5C5: ("sonpg1.bin", 0x20000),
        0xA7DA7546: ("sonpd0.bin", 0x40000), 0xC30E4C70: ("sonpd1.bin", 0x40000),
        0x569C8D4B: ("sonsnd0.bin", 0x40000), 0xF4FA5A21: ("sonsnd1.bin", 0x100000),
        0xE1BD45A5: ("sonsnd2.bin", 0x100000), 0xCF56B5A0: ("sonsnd3.bin", 0x100000),
        0x445E31B9: ("sonscl0.bin", 0x80000), 0x3D234181: ("sonscl1.bin", 0x80000),
        0xA5DE28B2: ("sonscl2.bin", 0x80000), 0x7CE7554B: ("sonscl3.bin", 0x80000),
        0xCEEA18E3: ("sonobj0.bin", 0x100000), 0x6BBC226B: ("sonobj1.bin", 0x100000),
        0xFCD5EF0E: ("sonobj2.bin", 0x100000), 0xB99B42AB: ("sonobj3.bin", 0x100000),
        0xC7EC1456: ("sonobj4.bin", 0x100000), 0xBD5DA27F: ("sonobj5.bin", 0x100000),
        0x313C92D1: ("sonobj6.bin", 0x100000), 0x3784C507: ("sonobj7.bin", 0x100000),
    },
    "images": {
        "main": (_rep(("part", 0xDA05DCBB), 4) + _rep(("part", 0xC57DC5C5), 4)
                 + _rep(("inter", 16, [(0xA7DA7546, "01"), (0xC30E4C70, "10")]), 2), 0x200000, "e8f35ebe3c8934185d303ffca86a35bf5b90ba324365ba8837c7172b8ce262e3"),
        "tiles": ([("inter", 32, [(0x445E31B9, "0001"), (0xA5DE28B2, "0010"), (0x3D234181, "0100"), (0x7CE7554B, "1000")]),
                   ("fill", 0x200000, 0xFF)], 0x400000, "04aa47d8f4cbb5868220cd8039d2a6ee6fbc437d2b3d1822f6fd8ff1bd9ab1ec"),
        "sprites": ([("inter", 64, [(0xCEEA18E3, "00000001"), (0x6BBC226B, "00000010"), (0xFCD5EF0E, "00000100"), (0xB99B42AB, "00001000"),
                                    (0xC7EC1456, "00010000"), (0xBD5DA27F, "00100000"), (0x313C92D1, "01000000"), (0x3784C507, "10000000")])],
                    0x800000, "4dd0d687ae4d70cb1ca361d28760b26296bc1fa125438d3f40cc2e25a67f5de9"),
        "sound": (_rep(("part", 0x569C8D4B), 4) + [("part", 0xF4FA5A21), ("part", 0xE1BD45A5), ("part", 0xCF56B5A0)], 0x400000, "e2b3f6ec21ab9a6c1ae16e5a7c6a0f89b4992ba1235bc3e146ebe5892907fc41"),
    },
}
ORDER = ("main", "tiles", "sprites", "sound")

# Restored-English variants of SegaSonic The Hedgehog (Japan, rev. C): RECONSTRUCTIONS, not dumps of an international release. The
# rev. C program ROM contains finished but unused English dialogue graphics and Western ("SatAM") Robotnik graphics; these byte edits
# point the game's own tables and code at them. The findings are Ryou's, published on SUDDEN DESU ("Segasonic the Hedgehog - Debug
# Tools and So Much More", 2020-11-06, https://sudden-desu.net/entry/segasonic-the-hedgehog-stage-select-and-debug-tools/): the edits are the values of the
# article's "English Patch" and "Robotnik Patch" MAME cheats, applied as MAME applies them to the program
# region (little-endian; mw = 2 bytes, md = 4, mb = 1), with one correction: Ray's caged line is message box kind 0x1A, the 8-byte
# record [sprite, palette, width, height] at 0x957EA of message_box_kinds (0x9571A), so like Sonic's (0xF) and Mighty's (0x1B) its
# width and height go to 0x957EE / 0x957F0 (the cheat writes 0x957EF / 0x957F1, which leaves the record broken and Ray's line
# unreadable in MAME). The main image IS MAME's program region (same
# SHA-256), so every offset below is both the MAME region offset and the image offset; as with the cheat, only that copy changes
# (the mirror copies of the 128 KB chips stay as they are). Only the main image differs: a variant's other images are the parent's
# files. A variant is built only from a parent main image with the tested SHA-256 and must give its own expected SHA-256.
_SONIC_EN = [  # English dialogue boxes: how to play, Eggman's lines (intro x3, Icy Isle, Volcanic Vault, Desert Dodge, Trap Tower, ending)
    (0x85DF5, "5000"), (0x95762, "589f008830012000"), (0x95772, "909f200a30011800909f200a30011800f89f700a7800"),
    (0x95792, "289f008830012000"), (0x9579C, "0088"), (0x957A0, "3800489f008830013800"),
    (0x957BA, "709f008830012000809f008830012000b8a1008830012000789f008830012000709f00883001"),
    (0x957EA, "289f008830012000289f008830012000"),
]
_SONIC_EN_EGGMAN = [(0x9579A, "309f")]      # "Can you escape from Eggman's island of traps?"
_SONIC_EN_ROBOTNIK = [(0x9579A, "409f")]    # "Can you escape from Robotnik's island of traps?"
_SONIC_ROBOTNIK = [  # Robotnik graphics: between-stage cutscene, drop-down booth, control room, game over, credits, ending, map
    (0x0235F, "f0af"), (0x02366, "508b"), (0x12B46, "908b"),
    (0x12C35, "28b130b138b198b1a0b1a8b1b0b1b8b1c0b1c8b1d0b1d8b1e0b1e8b1f0b1"), (0x14057, "00b0"), (0x1405E, "1092"),
    (0x1426D, "00b008b010b018b020b028b030b038b040b000b048b050b058b060b068b070b078b080b0"), (0x1BE67, "a52a1700"),
    (0x1D302, "5898"), (0x1D731, "98af"), (0x1D738, "a012"), (0x1D959, "98af"), (0x1D95D, "a0af"), (0x1D961, "a8af"),
    (0x1D965, "b0af"), (0x1D969, "b0af"), (0x1DA6E, "0001"), (0x1DA75, "90af"), (0x1DA7C, "9012"), (0x95C18, "5e231700"),
    (0x96197, "88b0"), (0x9619E, "700b"), (0x961B1, "b3"), (0x9624C, "88b0"), (0x96253, "700b"), (0x96266, "b3"),
    (0x9635E, "88b0"), (0x96367, "700b"), (0x9637A, "b3"), (0x963D0, "88b0"), (0x963DD, "c0b0"), (0x9649A, "88b0"),
    (0x964A4, "700b"), (0x96C21, "f0b0800b"), (0x96C2D, "f8b0800b"), (0x96C39, "00b1800b"), (0x96C45, "08b1800b"),
    (0x96C51, "10b1800b"), (0x96C5D, "18b1800b"), (0x96C69, "20b1800b"), (0x96CB1, "d09f"),
]
# The restored-English images are extra images of the set "sonic" (written, checked and replaced together with its four images):
# kind -> (title, patches, expected SHA-256); file <set>_<kind>.bin. Built from the set's finished main image only.
GAMES["sonic"]["variants"] = {
    "en_main": ("SegaSonic the Hedgehog (English Restoration)", _SONIC_EN + _SONIC_EN_EGGMAN,
                "ac8dad206f08bcadf39f40305d00e444561ba4a4a8972b9c3d3b36fd55677c56"),
    "enr_main": ("SegaSonic the Hedgehog (English Restoration, SatAM Robotnik)",
                 _SONIC_EN + _SONIC_EN_ROBOTNIK + _SONIC_ROBOTNIK,
                 "722008c99f7054a70688d1d5e29a1ca9a943dcf0b731f80bc2526ca1ec8d48da"),
}
# never patched: the program ROM bytes the core's SegaSonic level-load responder reads (its stage order table)
GAMES["sonic"]["protected"] = (0x2638, 0x2678)


def patch_main(game, main, patches):
    """(the main image with `patches` applied, None) or (None, why); `main` must be the set's tested main image."""
    g = GAMES[game]
    if hashlib.sha256(main).hexdigest() != g["images"]["main"][2]:
        return None, "the main image it is made from is not the tested one"
    b, seen = bytearray(main), set()
    lo, hi = g.get("protected", (0, 0))
    for off, hx in patches:
        data = bytes.fromhex(hx)
        span = set(range(off, off + len(data)))
        if not data or off < 0 or off + len(data) > len(b) or span & seen or span & set(range(lo, hi)):
            return None, f"patch at {off:#x}: empty, out of range, overlapping another or in the protected window"
        seen |= span
        b[off:off + len(data)] = data
    return bytes(b), None


def _clone(parent, name, title, swap, main_sha):
    """A regional set: the parent's layout with its program ROM parts replaced (swap = {parent crc: (crc, MAME name)}). Its tile, sprite
    and sound images are the parent's (same parts, same tested SHA-256); main_sha = the SHA-256 of its main image as tested on
    hardware (Pocket, sn3 build, 2026-11-24)."""
    p = GAMES[parent]
    def sub(x):
        if isinstance(x, tuple): return tuple(sub(y) for y in x)
        if isinstance(x, list): return [sub(y) for y in x]
        return swap[x][0] if isinstance(x, int) and x in swap else x
    parts = {(swap[c][0] if c in swap else c): ((swap[c][1], sz) if c in swap else (n, sz)) for c, (n, sz) in p["parts"].items()}
    images = dict(p["images"]); steps, size, _ = p["images"]["main"]; images["main"] = (sub(steps), size, main_sha)
    GAMES[name] = {"title": title, "sets": f"{name} (a split set also needs its parent)", "parts": parts, "images": images}


_clone("ga2u", "ga2", "Golden Axe: The Revenge of Death Adder (World, Rev B)",
       {0x87182FEA: (0xD9CD8885, "epr-14961b.ic17"), 0xAB787CF4: (0x0BE324A3, "epr-14958b.ic8"),
        0x7293D5C3: (0xC477A9FD, "epr-15148b.ic18"), 0x0DA61782: (0x1BB676EA, "epr-15147b.ic9")}, "871d43dff2276de15b920452c37fd87312dbe285e3d6db7c15a340593e39c2e9")
_clone("ga2u", "ga2j", "Golden Axe: The Revenge of Death Adder (Japan)",
       {0x87182FEA: (0xF1929177, "epr-14959.ic17"), 0xAB787CF4: (0xEACAFE94, "epr-14946.ic8"),
        0x7293D5C3: (0x0FFB8203, "epr-14941.ic18"), 0x0DA61782: (0x3B5B3084, "epr-14940.ic9")}, "48dc1f01b28b3c79fad8c3c2c011777217804a19292cf59650484076ea6438c2")
_clone("spidman", "spidmanu", "Spider-Man: The Videogame (US, Rev A)",
       {0xD900219C: (0x7F1BD28F, "epr-14303a.ic13"), 0x64379DC6: (0xD954C40A, "epr-14302a.ic7")}, "eff4e531e2b8ac02a9299710ddcc9efd81c1984ae5abae319316f842b7c7d874")
_clone("spidman", "spidmanj", "Spider-Man: The Videogame (Japan)",
       {0xD900219C: (0x403CCDC9, "epr-14287.ic13"), 0x64379DC6: (0x5C2B4E2C, "epr-14286.ic7")}, "1e891489743ce5613ee3d9347656a369d32082f538b25e314b774d599f216385")


# Sets added in v0.4.0 (the fx bitstream). Generated from the upstream MRA files (layouts, CRC32) and MAME segas32.cpp (part names,
# sizes). Every SHA-256 below is that of the image the set was tested with on hardware (2026-12-15 to 2026-12-17).
GAMES["svf"] = {
    "title": "Super Visual Football: European Sega Cup (Rev A)",
    "sets": "svf",
    "untested": False,
    "parts": {
        0x1F383B00: ("epr-16872a.ic17", 0x20000), 0xF7061BD7: ("epr-16871a.ic8", 0x20000), 0x9198CA9F: ("epr-16865.ic18", 0x80000),
        0x201A940E: ("epr-16864.ic9", 0x80000), 0x74431350: ("epr-16866.ic36", 0x20000), 0x7055E859: ("mpr-16779.ic35", 0x100000),
        0xFEEDAECF: ("mpr-16778.ic34", 0x100000), 0x14B5D5DF: ("mpr-16777.ic24", 0x100000), 0x4608EFE2: ("mpr-16784.ic14", 0x100000),
        0x042EABE7: ("mpr-16783.ic5", 0x100000), 0x51F775CE: ("mpr-16785.ic32", 0x200000), 0xDEE7A204: ("mpr-16787.ic30", 0x200000),
        0x6B6C8AD3: ("mpr-16789.ic28", 0x200000), 0x4F7236DA: ("mpr-16791.ic26", 0x200000), 0x578A7325: ("mpr-16860.ic31", 0x200000),
        0xD79C3F73: ("mpr-16861.ic29", 0x200000), 0x00793354: ("mpr-16862.ic27", 0x200000), 0x42338226: ("mpr-16863.ic25", 0x200000),
    },
    "images": {
        "main": (_rep(("part", 0x1F383B00), 4) + _rep(("part", 0xF7061BD7), 4) + [("inter", 16, [(0x9198CA9F, "01"), (0x201A940E, "10")])],
                 0x200000, "cf90e75ad423e487ab796b29f043036fbd3815650af74ae469a1dca41c050064"),
        "tiles": ([("inter", 16, [(0x4608EFE2, "01"), (0x042EABE7, "10")])],
                 0x200000, "7f7531ce6d5e42628785b4f5ed00e2000aedb2681f37ef704312c503a9a0dc02"),
        "sprites": ([("inter", 64, [(0x51F775CE, "00000021"), (0xDEE7A204, "00002100"), (0x6B6C8AD3, "00210000"), (0x4F7236DA, "21000000")])] + [("inter", 64, [(0x578A7325, "00000021"), (0xD79C3F73, "00002100"), (0x00793354, "00210000"), (0x42338226, "21000000")])],
                 0x1000000, "0bce558a4b6a2a996710a904073c51328993739c608ed0ac88f1fb568bfe28bd"),
        "sound": (_rep(("part", 0x74431350), 8) + [("part", 0x7055E859)] + [("part", 0xFEEDAECF)] + [("part", 0x14B5D5DF)],
                 0x400000, "080e6191dff3ccfea82a9cedae2d8e77b2a3effa2d9dab510ca0cfed12f5f2c1"),
    },
}
GAMES["svs"] = {
    "title": "Super Visual Soccer: Sega Cup (US, Rev A)",
    "sets": "svs (a split set also needs its parent svf)",
    "untested": False,
    "parts": {
        0xE1C0C3CE: ("epr-16883a.ic17", 0x20000), 0x1161BBBE: ("epr-16882a.ic8", 0x20000), 0x9198CA9F: ("epr-16865.ic18", 0x80000),
        0x201A940E: ("epr-16864.ic9", 0x80000), 0x47AA4EC7: ("epr-16868.ic36", 0x40000), 0x7055E859: ("mpr-16779.ic35", 0x100000),
        0xFEEDAECF: ("mpr-16778.ic34", 0x100000), 0x14B5D5DF: ("mpr-16777.ic24", 0x100000), 0x4608EFE2: ("mpr-16784.ic14", 0x100000),
        0x042EABE7: ("mpr-16783.ic5", 0x100000), 0x51F775CE: ("mpr-16785.ic32", 0x200000), 0xDEE7A204: ("mpr-16787.ic30", 0x200000),
        0x6B6C8AD3: ("mpr-16789.ic28", 0x200000), 0x4F7236DA: ("mpr-16791.ic26", 0x200000), 0x578A7325: ("mpr-16860.ic31", 0x200000),
        0xD79C3F73: ("mpr-16861.ic29", 0x200000), 0x00793354: ("mpr-16862.ic27", 0x200000), 0x42338226: ("mpr-16863.ic25", 0x200000),
    },
    "images": {
        "main": (_rep(("part", 0xE1C0C3CE), 4) + _rep(("part", 0x1161BBBE), 4) + [("inter", 16, [(0x9198CA9F, "01"), (0x201A940E, "10")])],
                 0x200000, "00cf937cc81df119545c44fdf36fc75a4947fc418cb4d18609fb91aeab0fbd25"),
        "tiles": ([("inter", 16, [(0x4608EFE2, "01"), (0x042EABE7, "10")])],
                 0x200000, "7f7531ce6d5e42628785b4f5ed00e2000aedb2681f37ef704312c503a9a0dc02"),
        "sprites": ([("inter", 64, [(0x51F775CE, "00000021"), (0xDEE7A204, "00002100"), (0x6B6C8AD3, "00210000"), (0x4F7236DA, "21000000")])] + [("inter", 64, [(0x578A7325, "00000021"), (0xD79C3F73, "00002100"), (0x00793354, "00210000"), (0x42338226, "21000000")])],
                 0x1000000, "0bce558a4b6a2a996710a904073c51328993739c608ed0ac88f1fb568bfe28bd"),
        "sound": (_rep(("part", 0x47AA4EC7), 4) + [("part", 0x7055E859)] + [("part", 0xFEEDAECF)] + [("part", 0x14B5D5DF)],
                 0x400000, "d67ca2320d77383cc6132766d3ed5de3796dfa8770738f2f802b73498de53ba2"),
    },
}
GAMES["jleague"] = {
    "title": "The J.League 1994 (Japan, Rev A)",
    "sets": "jleague (a split set also needs its parent svf)",
    "untested": False,
    "parts": {
        0xB399AC47: ("epr-16782a.ic17", 0x20000), 0xE6D80225: ("epr-16781a.ic8", 0x20000), 0xE8694626: ("epr-16776.ic18", 0x80000),
        0xE81E2C3D: ("epr-16775.ic9", 0x80000), 0x47AA4EC7: ("epr-16868.ic36", 0x40000), 0x7055E859: ("mpr-16779.ic35", 0x100000),
        0xFEEDAECF: ("mpr-16778.ic34", 0x100000), 0x14B5D5DF: ("mpr-16777.ic24", 0x100000), 0x4608EFE2: ("mpr-16784.ic14", 0x100000),
        0x042EABE7: ("mpr-16783.ic5", 0x100000), 0x51F775CE: ("mpr-16785.ic32", 0x200000), 0xDEE7A204: ("mpr-16787.ic30", 0x200000),
        0x6B6C8AD3: ("mpr-16789.ic28", 0x200000), 0x4F7236DA: ("mpr-16791.ic26", 0x200000), 0xD08A2D32: ("mpr-16786.ic31", 0x200000),
        0xCD9D3605: ("mpr-16788.ic29", 0x200000), 0x2EA75746: ("mpr-16790.ic27", 0x200000), 0x9F416072: ("mpr-16792.ic25", 0x200000),
    },
    "images": {
        "main": (_rep(("part", 0xB399AC47), 4) + _rep(("part", 0xE6D80225), 4) + [("inter", 16, [(0xE8694626, "01"), (0xE81E2C3D, "10")])],
                 0x200000, "eae550f3dd3189f5f2c8befb7a21ecab2602656b1f42c9e09f729070422b35a9"),
        "tiles": ([("inter", 16, [(0x4608EFE2, "01"), (0x042EABE7, "10")])],
                 0x200000, "7f7531ce6d5e42628785b4f5ed00e2000aedb2681f37ef704312c503a9a0dc02"),
        "sprites": ([("inter", 64, [(0x51F775CE, "00000021"), (0xDEE7A204, "00002100"), (0x6B6C8AD3, "00210000"), (0x4F7236DA, "21000000")])] + [("inter", 64, [(0xD08A2D32, "00000021"), (0xCD9D3605, "00002100"), (0x2EA75746, "00210000"), (0x9F416072, "21000000")])],
                 0x1000000, "c9142296e670ec283d8d39bbb36cdf3f5a6ff7e54d2c5fe2878a3cd5a3e9de20"),
        "sound": (_rep(("part", 0x47AA4EC7), 4) + [("part", 0x7055E859)] + [("part", 0xFEEDAECF)] + [("part", 0x14B5D5DF)],
                 0x400000, "d67ca2320d77383cc6132766d3ed5de3796dfa8770738f2f802b73498de53ba2"),
    },
}
GAMES["jleagueo"] = {
    "title": "The J.League 1994 (Japan)",
    "sets": "jleagueo (a split set also needs its parent svf)",
    "untested": False,
    "parts": {
        0xF0278944: ("epr-16782.ic17", 0x20000), 0x7DF9529B: ("epr-16781.ic8", 0x20000), 0xE8694626: ("epr-16776.ic18", 0x80000),
        0xE81E2C3D: ("epr-16775.ic9", 0x80000), 0x47AA4EC7: ("epr-16868.ic36", 0x40000), 0x7055E859: ("mpr-16779.ic35", 0x100000),
        0xFEEDAECF: ("mpr-16778.ic34", 0x100000), 0x14B5D5DF: ("mpr-16777.ic24", 0x100000), 0x4608EFE2: ("mpr-16784.ic14", 0x100000),
        0x042EABE7: ("mpr-16783.ic5", 0x100000), 0x51F775CE: ("mpr-16785.ic32", 0x200000), 0xDEE7A204: ("mpr-16787.ic30", 0x200000),
        0x6B6C8AD3: ("mpr-16789.ic28", 0x200000), 0x4F7236DA: ("mpr-16791.ic26", 0x200000), 0xD08A2D32: ("mpr-16786.ic31", 0x200000),
        0xCD9D3605: ("mpr-16788.ic29", 0x200000), 0x2EA75746: ("mpr-16790.ic27", 0x200000), 0x9F416072: ("mpr-16792.ic25", 0x200000),
    },
    "images": {
        "main": (_rep(("part", 0xF0278944), 4) + _rep(("part", 0x7DF9529B), 4) + [("inter", 16, [(0xE8694626, "01"), (0xE81E2C3D, "10")])],
                 0x200000, "8899059414660964210f93bcccc331d5380439ae381b5231edb732bc745a37ee"),
        "tiles": ([("inter", 16, [(0x4608EFE2, "01"), (0x042EABE7, "10")])],
                 0x200000, "7f7531ce6d5e42628785b4f5ed00e2000aedb2681f37ef704312c503a9a0dc02"),
        "sprites": ([("inter", 64, [(0x51F775CE, "00000021"), (0xDEE7A204, "00002100"), (0x6B6C8AD3, "00210000"), (0x4F7236DA, "21000000")])] + [("inter", 64, [(0xD08A2D32, "00000021"), (0xCD9D3605, "00002100"), (0x2EA75746, "00210000"), (0x9F416072, "21000000")])],
                 0x1000000, "c9142296e670ec283d8d39bbb36cdf3f5a6ff7e54d2c5fe2878a3cd5a3e9de20"),
        "sound": (_rep(("part", 0x47AA4EC7), 4) + [("part", 0x7055E859)] + [("part", 0xFEEDAECF)] + [("part", 0x14B5D5DF)],
                 0x400000, "d67ca2320d77383cc6132766d3ed5de3796dfa8770738f2f802b73498de53ba2"),
    },
}
GAMES["darkedge"] = {
    "title": "Dark Edge (World)",
    "sets": "darkedge",
    "untested": False,
    "parts": {
        0xC0BDCEEB: ("epr-15246.ic8", 0x80000), 0x08CA5F11: ("epr-15243.ic36", 0x20000), 0xFFB7D917: ("mpr-15242.ic35", 0x100000),
        0x8ECCC4FE: ("mpr-15241.ic34", 0x100000), 0x867D59E8: ("mpr-15240.ic24", 0x100000), 0x185B308B: ("mpr-15248.ic14", 0x80000),
        0xBE21548C: ("mpr-15247.ic5", 0x80000), 0x2B4371A8: ("mpr-15249.ic32", 0x200000), 0xEFE2D689: ("mpr-15251.ic30", 0x200000),
        0x8356ED01: ("mpr-15253.ic28", 0x200000), 0xFF04A5B0: ("mpr-15255.ic26", 0x200000), 0xC5CAB71A: ("mpr-15250.ic31", 0x200000),
        0xF8885FEA: ("mpr-15252.ic29", 0x200000), 0x7765424B: ("mpr-15254.ic27", 0x200000), 0x44C36B62: ("mpr-15256.ic25", 0x200000),
    },
    "images": {
        "main": (_rep(("part", 0xC0BDCEEB), 2) + [("fill", 0x100000, 0xFF)],
                 0x200000, "f92458e7601b5768828da5441a9f30124c663a7787787ac82990d406c4ed559c"),
        "tiles": ([("inter", 16, [(0x185B308B, "01"), (0xBE21548C, "10")])],
                 0x100000, "f05a1935b02c8ba359ee324c067663a75e6460ffbecf3e6b5df351914090413e"),
        "sprites": ([("inter", 64, [(0x2B4371A8, "00000021"), (0xEFE2D689, "00002100"), (0x8356ED01, "00210000"), (0xFF04A5B0, "21000000")])] + [("inter", 64, [(0xC5CAB71A, "00000021"), (0xF8885FEA, "00002100"), (0x7765424B, "00210000"), (0x44C36B62, "21000000")])],
                 0x1000000, "153d1c8fca95087ada16d6d08c972c95ac653259ee2379baff224ec110b25198"),
        "sound": (_rep(("part", 0x08CA5F11), 8) + [("part", 0xFFB7D917)] + [("part", 0x8ECCC4FE)] + [("part", 0x867D59E8)],
                 0x400000, "85bfcdf6cffc6278436a943a8fed773e27bb744824e19d2ac735b63a36028632"),
    },
}
GAMES["darkedgej"] = {
    "title": "Dark Edge (Japan)",
    "sets": "darkedgej (a split set also needs its parent darkedge)",
    "untested": False,
    "parts": {
        0x0DB138CB: ("epr-15244.ic8", 0x80000), 0x08CA5F11: ("epr-15243.ic36", 0x20000), 0xFFB7D917: ("mpr-15242.ic35", 0x100000),
        0x8ECCC4FE: ("mpr-15241.ic34", 0x100000), 0x867D59E8: ("mpr-15240.ic24", 0x100000), 0x185B308B: ("mpr-15248.ic14", 0x80000),
        0xBE21548C: ("mpr-15247.ic5", 0x80000), 0x2B4371A8: ("mpr-15249.ic32", 0x200000), 0xEFE2D689: ("mpr-15251.ic30", 0x200000),
        0x8356ED01: ("mpr-15253.ic28", 0x200000), 0xFF04A5B0: ("mpr-15255.ic26", 0x200000), 0xC5CAB71A: ("mpr-15250.ic31", 0x200000),
        0xF8885FEA: ("mpr-15252.ic29", 0x200000), 0x7765424B: ("mpr-15254.ic27", 0x200000), 0x44C36B62: ("mpr-15256.ic25", 0x200000),
    },
    "images": {
        "main": (_rep(("part", 0x0DB138CB), 2) + [("fill", 0x100000, 0xFF)],
                 0x200000, "9d1df4901b31a333928c8a12a50b52e1ddc8be0428f28838ebefac2ff6e92c9b"),
        "tiles": ([("inter", 16, [(0x185B308B, "01"), (0xBE21548C, "10")])],
                 0x100000, "f05a1935b02c8ba359ee324c067663a75e6460ffbecf3e6b5df351914090413e"),
        "sprites": ([("inter", 64, [(0x2B4371A8, "00000021"), (0xEFE2D689, "00002100"), (0x8356ED01, "00210000"), (0xFF04A5B0, "21000000")])] + [("inter", 64, [(0xC5CAB71A, "00000021"), (0xF8885FEA, "00002100"), (0x7765424B, "00210000"), (0x44C36B62, "21000000")])],
                 0x1000000, "153d1c8fca95087ada16d6d08c972c95ac653259ee2379baff224ec110b25198"),
        "sound": (_rep(("part", 0x08CA5F11), 8) + [("part", 0xFFB7D917)] + [("part", 0x8ECCC4FE)] + [("part", 0x867D59E8)],
                 0x400000, "85bfcdf6cffc6278436a943a8fed773e27bb744824e19d2ac735b63a36028632"),
    },
}
GAMES["brival"] = {
    "title": "Burning Rival (World)",
    "sets": "brival",
    "untested": False,
    "parts": {
        0x138141C0: ("epr-15722.ic8", 0x20000), 0x4FF40D39: ("epr-15723.ic18", 0x80000), 0x3FF8A052: ("epr-15724.ic9", 0x80000),
        0xEA1407D7: ("epr-15725.ic36", 0x20000), 0x8A8388C5: ("mpr-15627.ic35", 0x100000), 0x83306D1E: ("mpr-15626.ic34", 0x100000),
        0x3CE82932: ("mpr-15625.ic24", 0x100000), 0x2C8DD96D: ("mpr-15629.ic14", 0x200000), 0x58D4CA40: ("mpr-15628.ic5", 0x200000),
        0xB6CF2F05: ("mpr-15637.ic32", 0x200000), 0x70F2EB2B: ("mpr-15635.ic30", 0x200000), 0x005DFED5: ("mpr-15633.ic28", 0x200000),
        0xC35E2F21: ("mpr-15631.ic26", 0x200000), 0xD81CA97B: ("mpr-15636.ic31", 0x200000), 0xB0C6C52A: ("mpr-15634.ic29", 0x200000),
        0x8476E52B: ("mpr-15632.ic27", 0x200000), 0xBF7DD2F6: ("mpr-15630.ic25", 0x200000),
    },
    "images": {
        "main": (_rep(("part", 0x138141C0), 8) + [("inter", 16, [(0x4FF40D39, "01"), (0x3FF8A052, "10")])],
                 0x200000, "8e044b47b120d2185c8a31e719addc26c24d30789bcb38335f8d5f319453f280"),
        "tiles": ([("inter", 16, [(0x2C8DD96D, "01"), (0x58D4CA40, "10")])],
                 0x400000, "1ed43ae87b1672e4b656d1e364ce37558a0a45de8939d02555ba34a8e08c8d02"),
        "sprites": ([("inter", 64, [(0xB6CF2F05, "00000021"), (0x70F2EB2B, "00002100"), (0x005DFED5, "00210000"), (0xC35E2F21, "21000000")])] + [("inter", 64, [(0xD81CA97B, "00000021"), (0xB0C6C52A, "00002100"), (0x8476E52B, "00210000"), (0xBF7DD2F6, "21000000")])],
                 0x1000000, "59947e243f219aefe1b33b7e3eab2edda6aecbcca35680928005bf06749564bc"),
        "sound": (_rep(("part", 0xEA1407D7), 8) + [("part", 0x8A8388C5)] + [("part", 0x83306D1E)] + [("part", 0x3CE82932)],
                 0x400000, "3adfcea57e7508e95fadd5b99fb86b61f2608cff8979b0741f9888c0e2cd5cd3"),
    },
}
GAMES["brivalj"] = {
    "title": "Burning Rival (Japan)",
    "sets": "brivalj (a split set also needs its parent brival)",
    "untested": False,
    "parts": {
        0x0D182D78: ("epr-15720.ic8", 0x20000), 0x4FF40D39: ("epr-15723.ic18", 0x80000), 0x3FF8A052: ("epr-15724.ic9", 0x80000),
        0xEA1407D7: ("epr-15725.ic36", 0x20000), 0x8A8388C5: ("mpr-15627.ic35", 0x100000), 0x83306D1E: ("mpr-15626.ic34", 0x100000),
        0x3CE82932: ("mpr-15625.ic24", 0x100000), 0x2C8DD96D: ("mpr-15629.ic14", 0x200000), 0x58D4CA40: ("mpr-15628.ic5", 0x200000),
        0xB6CF2F05: ("mpr-15637.ic32", 0x200000), 0x70F2EB2B: ("mpr-15635.ic30", 0x200000), 0x005DFED5: ("mpr-15633.ic28", 0x200000),
        0xC35E2F21: ("mpr-15631.ic26", 0x200000), 0xD81CA97B: ("mpr-15636.ic31", 0x200000), 0xB0C6C52A: ("mpr-15634.ic29", 0x200000),
        0x8476E52B: ("mpr-15632.ic27", 0x200000), 0xBF7DD2F6: ("mpr-15630.ic25", 0x200000),
    },
    "images": {
        "main": (_rep(("part", 0x0D182D78), 8) + [("inter", 16, [(0x4FF40D39, "01"), (0x3FF8A052, "10")])],
                 0x200000, "035847b2edd8d65d7f839b9306e1a4f8487609a6835170779dc02ea7c4158cae"),
        "tiles": ([("inter", 16, [(0x2C8DD96D, "01"), (0x58D4CA40, "10")])],
                 0x400000, "1ed43ae87b1672e4b656d1e364ce37558a0a45de8939d02555ba34a8e08c8d02"),
        "sprites": ([("inter", 64, [(0xB6CF2F05, "00000021"), (0x70F2EB2B, "00002100"), (0x005DFED5, "00210000"), (0xC35E2F21, "21000000")])] + [("inter", 64, [(0xD81CA97B, "00000021"), (0xB0C6C52A, "00002100"), (0x8476E52B, "00210000"), (0xBF7DD2F6, "21000000")])],
                 0x1000000, "59947e243f219aefe1b33b7e3eab2edda6aecbcca35680928005bf06749564bc"),
        "sound": (_rep(("part", 0xEA1407D7), 8) + [("part", 0x8A8388C5)] + [("part", 0x83306D1E)] + [("part", 0x3CE82932)],
                 0x400000, "3adfcea57e7508e95fadd5b99fb86b61f2608cff8979b0741f9888c0e2cd5cd3"),
    },
}
GAMES["dbzvrvs"] = {
    "title": "Dragon Ball Z: V.R. V.S. (Japan, Rev A)",
    "sets": "dbzvrvs",
    "untested": False,
    "parts": {
        0x7B9BC6F5: ("epr-16543", 0x80000), 0x6449AB22: ("epr-16542a", 0x80000), 0x1D61D836: ("epr-16541", 0x40000),
        0xB6F9BB43: ("mpr-16540", 0x100000), 0x38C26418: ("mpr-16539", 0x100000), 0x4D402C31: ("mpr-16538", 0x100000),
        0x51748BAC: ("mpr-16545", 0x100000), 0xF6C93DFC: ("mpr-16544", 0x100000), 0x96F4BE31: ("mpr-16546", 0x200000),
        0x00377F59: ("mpr-16548", 0x200000), 0x168E8966: ("mpr-16550", 0x200000), 0xA31DAE31: ("mpr-16552", 0x200000),
        0x50D328ED: ("mpr-16547", 0x200000), 0xA5802E9F: ("mpr-16549", 0x200000), 0xDEDE05FC: ("mpr-16551", 0x200000),
        0xC0A43009: ("mpr-16553", 0x200000),
    },
    "images": {
        "main": ([("part", 0x7B9BC6F5)] + [("part", 0x6449AB22)] + [("fill", 0x100000, 0xFF)],
                 0x200000, "c02add0b7cbe4970296f0458591fbc16f6621b04e9eba79b16965687d289261d"),
        "tiles": ([("inter", 16, [(0x51748BAC, "01"), (0xF6C93DFC, "10")])],
                 0x200000, "5af55903d2015e421bb1649a1d7888f676045990d39415b7f8b09aa50b1df72e"),
        "sprites": ([("inter", 64, [(0x96F4BE31, "00000021"), (0x00377F59, "00002100"), (0x168E8966, "00210000"), (0xA31DAE31, "21000000")])] + [("inter", 64, [(0x50D328ED, "00000021"), (0xA5802E9F, "00002100"), (0xDEDE05FC, "00210000"), (0xC0A43009, "21000000")])],
                 0x1000000, "01923bc1f5aba4eb1e0e45c5afb176a0f0d8c82a9c494bb504c043d65a9b83ee"),
        "sound": (_rep(("part", 0x1D61D836), 4) + [("part", 0xB6F9BB43)] + [("part", 0x38C26418)] + [("part", 0x4D402C31)],
                 0x400000, "ffd780dd6324d8a9e78068b1627f3ffbe9a94f2de60f60f8639838a362424c97"),
    },
}

# svfo (no upstream MRA): MAME's ROM_START( svfo ) = svf with the two program EPROMs ic17 / ic8 of the original revision
_clone("svf", "svfo", "Super Visual Football: European Sega Cup",
       {0x1F383B00: (0x654D8C95, "epr-16872.ic17"), 0xF7061BD7: (0xE0D0CAC0, "epr-16871.ic8")}, "1d9f2b29a69094e03047d612205a3880ef633e402306b66ff51f02c01eb85af8")


def scan(sources):
    """{crc32 of the actual bytes: (bytes, where)} for every file in the given zips / folders (zips inside folders too)."""
    found = {}
    def add(data, where):
        found.setdefault(zlib.crc32(data) & 0xFFFFFFFF, (data, where))
    def zip_(path):
        with zipfile.ZipFile(path) as z:
            for i in z.infolist():
                if not i.is_dir():
                    try:
                        add(z.read(i), f"{path}:{i.filename}")
                    except (zipfile.BadZipFile, zlib.error, RuntimeError) as e:
                        print(f"warning: cannot read {path}:{i.filename}: {e}", file=sys.stderr)
    for s in sources:
        p = Path(s).expanduser()
        if p.is_dir():
            for f in sorted(p.rglob("*")):
                if f.is_file():
                    if zipfile.is_zipfile(f):
                        zip_(f)
                    else:
                        add(f.read_bytes(), str(f))
        elif p.is_file() and zipfile.is_zipfile(p):
            zip_(p)
        elif p.is_file():
            add(p.read_bytes(), str(p))
        else:
            sys.exit(f"error: {s}: no such file or folder")
    return found


def interleave(width, parts):
    n = width // 8
    srcs = []
    for data, m in parts:
        m = m.rjust(n, "0")
        k = sum(c != "0" for c in m)
        srcs.append((data, k, [(i, int(c) - 1) for i, c in enumerate(reversed(m)) if c != "0"]))
    words = {len(d) // k for d, k, _ in srcs}
    if len(words) != 1:
        raise ValueError("interleaved parts of different lengths")
    w = words.pop()
    out = bytearray(w * n)
    for data, k, pairs in srcs:
        for ob, pb in pairs:
            out[ob::n] = data[pb::k]
    return bytes(out)


def _alien3(name, title, sets, ic17, ic8, ic36, main_sha, sound_sha):
    """Alien3: The Gun (MAME segas32.cpp ROM_START alien3 / alien3u / alien3j): two 256 KiB program EPROMs each loaded twice, the
    1 MiB data pair byte-interleaved; sound program loaded four times, then three 1 MiB sample ROMs; tiles / sprites as Golden Axe.
    ic17 / ic8 / ic36 = (crc, MAME name) of the set's own program and sound-program EPROMs; main_sha / sound_sha = the SHA-256 of the
    set's main / sound image tested on hardware (2026-11-29, Alien3 test build 0.2.0-a3t7); tiles and sprites are the
    same in all three sets."""
    shared = {
        0xA6FADABE: ("mpr-15855.ic18", 0x80000), 0xD1AEC392: ("mpr-15854.ic9", 0x80000),
        0x2EB64C10: ("mpr-15858.ic35", 0x100000), 0x915C56DF: ("mpr-15857.ic34", 0x100000), 0xA5EF4F1F: ("mpr-15856.ic24", 0x100000),
        0x9D36B645: ("mpr-15863.ic14", 0x200000), 0x9E277D25: ("mpr-15862.ic5", 0x200000),
        0x58207157: ("mpr-15864.ic32", 0x200000), 0x9C53732C: ("mpr-15866.ic30", 0x200000),
        0x62D556E8: ("mpr-15868.ic28", 0x200000), 0xD31C0400: ("mpr-15870.ic26", 0x200000),
        0xDD64F87B: ("mpr-15865.ic31", 0x200000), 0x8CF9CB11: ("mpr-15867.ic29", 0x200000),
        0xDD4B137F: ("mpr-15869.ic27", 0x200000), 0x58EB10AE: ("mpr-15871.ic25", 0x200000),
    }
    parts = {ic17[0]: (ic17[1], 0x40000), ic8[0]: (ic8[1], 0x40000), ic36[0]: (ic36[1], 0x40000), **shared}
    GAMES[name] = {"title": title, "sets": sets, "parts": parts, "untested": False, "images": {
        "main": (_rep(("part", ic17[0]), 2) + _rep(("part", ic8[0]), 2) + [("inter", 16, [(0xA6FADABE, "01"), (0xD1AEC392, "10")])],
                 0x200000, main_sha),
        "tiles": ([("inter", 16, [(0x9D36B645, "01"), (0x9E277D25, "10")])], 0x400000,
                  "3dd8379d78f0e71d6ccc9c8720859a76e1f5121a87b2a836a24dc49cf484fb99"),
        "sprites": ([("inter", 64, [(0x58207157, "00000021"), (0x9C53732C, "00002100"), (0x62D556E8, "00210000"), (0xD31C0400, "21000000")]),
                     ("inter", 64, [(0xDD64F87B, "00000021"), (0x8CF9CB11, "00002100"), (0xDD4B137F, "00210000"), (0x58EB10AE, "21000000")])],
                    0x1000000, "80eca287d0b327f5bcc80aebbfd8baf14c1fe767bf724617295a766e6f47953e"),
        "sound": (_rep(("part", ic36[0]), 4) + [("part", 0x2EB64C10), ("part", 0x915C56DF), ("part", 0xA5EF4F1F)], 0x400000, sound_sha),
    }, "eeprom": (0x6E1D9DF3, "93c45_eeprom.ic76", "f00aca084db796c1490d86151ac835bbbc9270eb6102c71af5bbaf50de55f901")}
    # the factory EEPROM dump in MAME's set (ROM_REGION16_BE "mainpcb:eeprom"; same in all three) and the SHA-256 of the
    # <set>_eeprom.bin made from it (word order swapped), tested on hardware


_alien3("alien3", "Alien3: The Gun (World)", "alien3",
        (0xAC4591AA, "epr-15943.ic17"), (0xA1E1D0EC, "epr-15942.ic8"), (0x91B55BD0, "epr-15859a.ic36"),
        "e68fa35023c79654682f58db673d7bd3066d4048221f937abbd44af0d40f549a", "529bfdb413ffd0c8642fd3933956a0b9db059f4c4674d61ddf1a67f074b899f8")
_alien3("alien3u", "Alien3: The Gun (US, Rev A)", "alien3u (a split set also needs its parent alien3)",
        (0xBF8C257F, "epr-15941.ic17"), (0x8840B51E, "epr-15940a.ic8"), (0x91B55BD0, "epr-15859a.ic36"),
        "ba748302dfd40dfb956478e04d8e63aa2fc7563479272b8cfbb742c824da5109", "529bfdb413ffd0c8642fd3933956a0b9db059f4c4674d61ddf1a67f074b899f8")
_alien3("alien3j", "Alien3: The Gun (Japan)", "alien3j (a split set also needs its parent alien3)",
        (0xE970603F, "epr-15861.ic17"), (0x9AF0D996, "epr-15860.ic8"), (0x7EEDA800, "epr-15859.ic36"),
        "7148a2e461ca3d5aee691dcf06c45d0a1c483e6a80200b5e377be331de73d502", "0f343be337a89188c8d8f1f2514beae4072bbc4769af9872aed0fa101099e9b5")


def build(game, found, variants=True):
    g = GAMES[game]
    missing, wrong = [], []
    for crc, (name, size) in g["parts"].items():
        if crc not in found:
            missing.append(f"  {name}  ({size:,} bytes, CRC32 {crc:08x})")
        elif len(found[crc][0]) != size:
            wrong.append(f"  {name}: {found[crc][1]} has {len(found[crc][0]):,} bytes, expected {size:,}")
    if missing or wrong:
        return None, missing, wrong
    imgs = {}
    for kind in ORDER:
        steps, size, sha = g["images"][kind]
        b = bytearray()
        for st in steps:
            b += (found[st[1]][0] if st[0] == "part" else bytes([st[2]]) * st[1] if st[0] == "fill"
                  else interleave(st[1], [(found[c][0], m) for c, m in st[2]]))
        if len(b) != size or (sha is not None and hashlib.sha256(b).hexdigest() != sha):
            wrong.append(f"  {game}_{kind}.bin: the finished image does not match the tested image (sha256 {hashlib.sha256(b).hexdigest()})")
        imgs[kind] = bytes(b)
    for kind, (title, patches, sha) in (g.get("variants", {}).items() if variants and not wrong else ()):
        b, why = patch_main(game, imgs["main"], patches)
        got = hashlib.sha256(b).hexdigest() if b is not None else None
        if b is None or got != sha:
            wrong.append(f"  {game}_{kind}.bin ({title}): " + (why or f"the finished image does not match the expected image (sha256 {got})"))
        else:
            imgs[kind] = b
    return (None if wrong else imgs), missing, wrong


def main(argv=None):
    ap = argparse.ArgumentParser(description="Make the Sega System 32 (mmnbass.System32) ROM images from your own MAME ROM sets.")
    ap.add_argument("sources", nargs="+", help="MAME set .zip files or folders (any of: " + ", ".join(sorted(GAMES)) + ")")
    ap.add_argument("--out", required=True, help="output folder, normally <SD card>/Assets/segas32/common")
    ap.add_argument("--game", choices=sorted(GAMES), help="build only this game")
    ap.add_argument("--force", action="store_true", help="replace existing image files")
    ap.add_argument("--no-variants", action="store_true", help="do not make the SegaSonic English restoration images (sonic_en_main.bin, sonic_enr_main.bin)")
    a = ap.parse_args(argv)
    found = scan(a.sources)
    games = [a.game] if a.game else list(GAMES)
    out = Path(a.out).expanduser()
    done, rc = [], 0
    for game in games:
        g = GAMES[game]
        imgs, missing, wrong = build(game, found, not a.no_variants)
        have = sum(c in found for c in g["parts"])
        if imgs is None:
            own = [c for c in g["parts"] if not any(c in o["parts"] for n, o in GAMES.items() if n != game)]
            if not a.game and not any(c in found for c in own):
                continue                                       # none of this set's own parts was given (at most parts it shares): skip it quietly
            rc = 1
            print(f"{g['title']}: NOT built ({have} of {len(g['parts'])} parts found; MAME set {g['sets']})")
            if missing:
                print(" missing parts:\n" + "\n".join(missing))
            if wrong:
                print(" wrong parts:\n" + "\n".join(wrong))
            continue
        out.mkdir(parents=True, exist_ok=True)
        kinds = list(imgs)                                     # ORDER, then the set's variant images (if any)
        targets = [out / f"{game}_{k}.bin" for k in kinds]
        clash = [t for t in targets if t.exists()]
        if clash and not a.force:
            print(f"{g['title']}: NOT written: {', '.join(t.name for t in clash)} already present in {out} (use --force to replace them)")
            rc = 1
            continue
        for k, t in zip(kinds, targets):
            tmp = t.with_name(t.name + ".tmp")
            tmp.write_bytes(imgs[k])
            os.replace(tmp, t)
            if t.read_bytes() != imgs[k]:
                sys.exit(f"error: {t} did not read back correctly")
        done.append(game)
        if "eeprom" in g:
            crc, name, esha = g["eeprom"]
            t = out / f"{game}_eeprom.bin"
            if crc not in found:
                print(f"  note: {game}: the set's factory EEPROM ({name}, CRC32 {crc:08x}) was not found, {t.name} not written: a new"
                      f" installation then starts like a board with an erased EEPROM (calibrate the guns in the operator menu's GUN ADJUSTMENT)")
            elif t.exists() and not a.force:
                print(f"  note: {t.name} already present in {out}: kept (use --force to replace it)")
            else:
                raw = found[crc][0]
                if len(raw) != 128:
                    sys.exit(f"error: {found[crc][1]}: {len(raw)} bytes, expected 128")
                img = bytes(x for i in range(0, 128, 2) for x in (raw[i + 1], raw[i]))   # MAME ROM_REGION16_BE -> the core's (MAME nvram) word order
                if hashlib.sha256(img).hexdigest() != esha:
                    sys.exit(f"error: {t.name}: does not match the tested factory EEPROM image (sha256 {hashlib.sha256(img).hexdigest()})")
                tmp = t.with_name(t.name + ".tmp")
                tmp.write_bytes(img)
                os.replace(tmp, t)
                if t.read_bytes() != img:
                    sys.exit(f"error: {t} did not read back correctly")
                print(f"  {t.name} ({len(img)} bytes): the set's factory EEPROM, used only while the set has no save")
        if g.get("untested"):
            print(f"  note: {game} is built from the MAME set definition; its main image has no hardware-tested SHA-256 yet "
                  f"(sha256 {hashlib.sha256(imgs['main']).hexdigest()})")
        print(f"{g['title']}: written and verified: " + ", ".join(f"{t.name} ({len(imgs[k]):,} bytes)" for k, t in zip(kinds, targets)))
        for k, (title, _, _) in g.get("variants", {}).items():
            if k in imgs:
                print(f"  {game}_{k}.bin: {title}: a reconstruction from the {game} set, not a dump of an official release "
                      "(English text, the original Japanese voices)")
    if not done and rc == 0:
        print("No game built: none of the given files contains a ROM part of a supported set (" + ", ".join(sorted(GAMES)) + ").")
        rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
