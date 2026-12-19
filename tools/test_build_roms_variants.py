#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Checks of build_roms.py's SegaSonic English restoration images (GAMES["sonic"]["variants"]).

    python3 -I tools/test_build_roms_variants.py [<sonic.zip>]

Without a ROM set: the table checks and the refusals, on synthetic data (patch_main's tested-image check is pointed at the synthetic
image). With the user's own sonic.zip: the real images, their SHA-256 and that only the main image changes. No ROM data in this file.
"""
import hashlib
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("build_roms", os.path.join(HERE, "build_roms.py"))
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)

fails = []


def check(cond, what):
    print(("PASS " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


g = b.GAMES["sonic"]
v = g["variants"]
lo, hi = g["protected"]
size = g["images"]["main"][1]

# 1. tables: every patch in range, non-empty, disjoint within a variant, outside the protection window; English and Robotnik disjoint
for kind, (title, patches, sha) in v.items():
    spans = [set(range(o, o + len(bytes.fromhex(h)))) for o, h in patches]
    union = set().union(*spans)
    check(all(len(bytes.fromhex(h)) > 0 and o + len(bytes.fromhex(h)) <= size for o, h in patches), f"{kind}: patches non-empty, in range")
    check(sum(map(len, spans)) == len(union), f"{kind}: patches disjoint")
    check(not union & set(range(lo, hi)), f"{kind}: protection window untouched")
    check(len(sha) == 64 and sha != g["images"]["main"][2], f"{kind}: own expected SHA-256")
en = {a for o, h in b._SONIC_EN for a in range(o, o + len(bytes.fromhex(h)))}
rb = {a for o, h in b._SONIC_ROBOTNIK for a in range(o, o + len(bytes.fromhex(h)))}
check(not en & rb, "English and Robotnik edits are disjoint (independent features)")
check(dict(b._SONIC_EN_EGGMAN).keys() == dict(b._SONIC_EN_ROBOTNIK).keys() == {0x9579A}, "the two water lines differ at 0x9579A only")
# the Ray record correction: the record at 0x957EA is [pattern, bank, x, size] = 9f28 8800 0130 0020, as Sonic's at 0x95792
ray = dict(b._SONIC_EN)[0x957EA]
check(bytes.fromhex(ray)[:8] == bytes.fromhex(dict(b._SONIC_EN)[0x95792]), "Ray's caged-line record (kind 0x1A) equals Sonic's (kind 0xF) (corrected cheat)")

# 2. refusals on synthetic data
synth = bytes(range(256)) * (size // 256)
real_sha = g["images"]["main"][2]
img, why = b.patch_main("sonic", synth, v["en_main"][1])
check(img is None and "not the tested" in why, "refused: main image other than the tested one")
g["images"]["main"] = (g["images"]["main"][0], size, hashlib.sha256(synth).hexdigest())   # pretend the synthetic image is the tested one
try:
    img, why = b.patch_main("sonic", synth, v["en_main"][1])
    check(img is not None and len(img) == size, "accepted: tested main image")
    check(sum(x != y for x, y in zip(img, synth)) <= sum(len(bytes.fromhex(h)) for _, h in v["en_main"][1]), "only patched bytes change")
    for o, h in v["en_main"][1]:
        d = bytes.fromhex(h)
        if img[o:o + len(d)] != d:
            check(False, f"patch at {o:#x} applied")
            break
    else:
        check(True, "every patch applied at its offset")
    check(img[:0x80000][0x20000:] == synth[:0x80000][0x20000:], "mirror copies of the first chip untouched")
    for bad, what in [([(lo + 2, "00")], "protection window"), ([(0x100, "0000"), (0x101, "00")], "overlap"),
                      ([(size - 1, "0000")], "past the end"), ([(0x100, "")], "empty patch"),
                      ([(-2, "0000")], "negative offset")]:
        img, why = b.patch_main("sonic", synth, bad)
        check(img is None, f"refused: {what}")
finally:
    g["images"]["main"] = (g["images"]["main"][0], size, real_sha)

# 3. with the user's set: real images
if len(sys.argv) > 1:
    found = b.scan([sys.argv[1]])
    imgs, missing, wrong = b.build("sonic", found)
    check(imgs is not None and not missing and not wrong, "sonic built with its variants")
    if imgs:
        for kind in b.ORDER:
            check(hashlib.sha256(imgs[kind]).hexdigest() == g["images"][kind][2], f"sonic_{kind}.bin unchanged (tested SHA-256)")
        for kind, (_, _, sha) in v.items():
            check(hashlib.sha256(imgs[kind]).hexdigest() == sha, f"sonic_{kind}.bin SHA-256")
        imgs2, _, _ = b.build("sonic", found, variants=False)
        check(list(imgs2) == list(b.ORDER), "--no-variants: only the four images")
        again, _, _ = b.build("sonic", found)
        check(all(again[k] == imgs[k] for k in imgs), "deterministic: a second build is byte-identical")
        # a variant that does not come out as expected refuses the whole set, and the normal command writes no file of it
        import contextlib, io, tempfile
        title, patches, sha = v["enr_main"]
        v["enr_main"] = (title, patches, "0" * 64)
        try:
            none, _, wrong = b.build("sonic", found)
            check(none is None and any("sonic_enr_main.bin" in w for w in wrong), "a failing variant refuses the whole set")
            with tempfile.TemporaryDirectory() as out:
                with contextlib.redirect_stdout(io.StringIO()):
                    rc = b.main([sys.argv[1], "--out", out, "--game", "sonic"])
                check(rc != 0 and os.listdir(out) == [], "build_roms.py writes no file of a refused set")
        finally:
            v["enr_main"] = (title, patches, sha)
print(f"{'FAILED' if fails else 'ALL PASS'} ({len(fails)} failures)")
sys.exit(1 if fails else 0)
