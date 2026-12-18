#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""cs_split.py <m1_cstore.hex> <out dir> [--depth N] [--lo L] [--nosplit]                                   (lib/u10, U12 M10K, fx only)
Writes the two $readmemh files of the fx control store built with CS_SPLIT = 1 (prof_derive.py USEQ_FX, v2_useq_fx):
  v2_cstore.hex     image words 0 .. L-1 (CS_INIT; byte-identical to the image when it has at most L words, i.e. every image to date)
  v2_cstore_hi.hex  image words L .. N-1, padded with zero words to N - L lines (CS_INIT_HI; zero words = the unwritten words of the
                    single-array store, which Quartus and Verilator initialise to 0)
--nosplit: the single-array store (CS_SPLIT = 0): v2_cstore.hex = the image unchanged, no _hi file.
Refuses an image longer than N words, a line that is not one hex word of the image's width, or L not a power of two / N > 2 L.
Verifies that the two files read back, concatenated, equal the image padded to N words, and prints both sha256 values.
Used by run_d2.sh (simulation); a synthesis flow for the fx profile writes the same two files into the project directory."""
import hashlib, sys
from pathlib import Path


def split(src, out, depth=3072, lo=2048, nosplit=False):
    lines = [l.strip() for l in Path(src).read_text().splitlines() if l.strip()]
    assert lines, "empty image"
    w = len(lines[0])
    assert all(len(l) == w and all(c in "0123456789abcdefABCDEF" for c in l) for l in lines), "not one hex word per line"
    assert len(lines) <= depth, f"image has {len(lines)} words, store depth {depth}"
    out = Path(out)
    if nosplit:
        (out / "v2_cstore.hex").write_bytes(Path(src).read_bytes())
        return {"v2_cstore.hex": hashlib.sha256((out / "v2_cstore.hex").read_bytes()).hexdigest()}
    assert lo & (lo - 1) == 0 and lo < depth <= 2 * lo, f"lo {lo} / depth {depth}"
    lo_l, hi_l = lines[:lo], lines[lo:] + ["0" * w] * (depth - max(lo, len(lines)))
    if len(lines) <= lo:
        (out / "v2_cstore.hex").write_bytes(Path(src).read_bytes())    # unchanged bytes (the pin / prepare hash of the image still holds)
    else:
        (out / "v2_cstore.hex").write_text("".join(l + "\n" for l in lo_l))
    (out / "v2_cstore_hi.hex").write_text("".join(l + "\n" for l in hi_l))
    rd = lambda n: [l.strip() for l in (out / n).read_text().splitlines() if l.strip()]
    a, b = rd("v2_cstore.hex"), rd("v2_cstore_hi.hex")
    assert len(a) <= lo and len(b) == depth - lo, (len(a), len(b))
    assert [int(x, 16) for x in a + ["0"] * (lo - len(a)) + b] == [int(x, 16) for x in lines + ["0"] * (depth - len(lines))], "read-back"
    return {n: hashlib.sha256((out / n).read_bytes()).hexdigest() for n in ("v2_cstore.hex", "v2_cstore_hi.hex")}


if __name__ == "__main__":
    a = sys.argv[1:]
    opt = lambda k, d: int(a[a.index(k) + 1]) if k in a else d
    r = split(a[0], a[1], opt("--depth", 3072), opt("--lo", 2048), "--nosplit" in a)
    for n, h in r.items():
        print(f"cs_split: {n} sha256 {h}")
