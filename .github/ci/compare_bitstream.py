#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare a rebuilt Quartus .rbf with a released one, publishing only hashes and difference statistics (never the bytes).

    compare_bitstream.py --rebuilt <rbf> (--reference-zip <zip> --zip-sha256 <hex> --member <path> | --reference <file>)
                         [--reference-sha256 <hex>] [--reference-format rbf_r|rbf] [--expect-rbf-sha256 <hex>]
                         [--asm-rerun <rbf>] --out-json <file> --out-md <file>

- The released asset is checked against its pinned SHA-256 before anything else (zip and member). An .rbf_r is the .rbf with the
  bit order of every byte reversed (the openFPGA packaging step); it is turned back into an .rbf for the comparison, and the
  rebuilt .rbf is also reversed so both forms are reported.
- Identical: the verdict is IDENTICAL. Otherwise the differing byte ranges are listed by offset and length (adjacent differences
  closer than --merge bytes form one range), with the number of differing bits, and each range is placed in a coarse region
  (head: the first --edge bytes, tail: the last --edge bytes, body: the rest).
- --asm-rerun (optional; off in the public workflow by default): a second output of the same fitted database. The difference to
  the release is then classified only as INSIDE or OUTSIDE the byte ranges where the two outputs differ, with their offsets.
  The output is about this design's bitstream only: it states no conclusion about the tools. The rerun file is never published.
Exit status: 0 when the comparison ran (whatever the verdict), 2 when an input does not match its pinned hash or is unreadable.
"""
import argparse, hashlib, io, json, sys, zipfile
from pathlib import Path

REV = bytes(int(f"{b:08b}"[::-1], 2) for b in range(256))
sha = lambda b: hashlib.sha256(b).hexdigest()


def ranges(a, b, merge):
    """Differing byte ranges of two equal-length byte strings: [(offset, length, differing_bytes, differing_bits)]."""
    out, cur = [], None
    for i, (x, y) in enumerate(zip(a, b)):
        if x == y: continue
        bits = bin(x ^ y).count("1")
        if cur and i - (cur[0] + cur[1]) <= merge:
            cur[1] = i + 1 - cur[0]; cur[2] += 1; cur[3] += bits
        else:
            if cur: out.append(tuple(cur))
            cur = [i, 1, 1, bits]
    if cur: out.append(tuple(cur))
    return out


def region(off, length, size, edge):
    if off + length <= edge: return "head"
    if off >= size - edge: return "tail"
    return "body" if off >= edge and off + length <= size - edge else "spans"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rebuilt", required=True, type=Path)
    ap.add_argument("--reference-zip", type=Path); ap.add_argument("--zip-sha256"); ap.add_argument("--member")
    ap.add_argument("--reference", type=Path); ap.add_argument("--reference-sha256")
    ap.add_argument("--reference-format", choices=["rbf_r", "rbf"], default="rbf_r")
    ap.add_argument("--expect-rbf-sha256", help="the released build's own .rbf hash (its CI record), if known")
    ap.add_argument("--asm-rerun", type=Path)
    ap.add_argument("--merge", type=int, default=16); ap.add_argument("--edge", type=int, default=4096)
    ap.add_argument("--max-ranges", type=int, default=200)
    ap.add_argument("--out-json", required=True, type=Path); ap.add_argument("--out-md", required=True, type=Path)
    a = ap.parse_args()

    def refuse(msg): print("INPUT ERROR: " + msg); sys.exit(2)
    if a.reference_zip:
        z = a.reference_zip.read_bytes()
        if a.zip_sha256 and sha(z) != a.zip_sha256: refuse("reference zip does not match its pinned SHA-256")
        with zipfile.ZipFile(io.BytesIO(z)) as zf:
            try: ref = zf.read(a.member)
            except KeyError: refuse("member not in the reference zip")
    elif a.reference: ref = a.reference.read_bytes()
    else: refuse("no reference given")
    if a.reference_sha256 and sha(ref) != a.reference_sha256: refuse("reference bitstream does not match its pinned SHA-256")
    ref_rbf = ref.translate(REV) if a.reference_format == "rbf_r" else ref
    new = a.rebuilt.read_bytes()

    r = {"schema": "bitstream-compare-1",
         "reference": {"format": a.reference_format, "sha256": sha(ref), "bytes": len(ref), "as_rbf_sha256": sha(ref_rbf)},
         "rebuilt": {"rbf_sha256": sha(new), "rbf_r_sha256": sha(new.translate(REV)), "bytes": len(new)},
         "expected_rbf_sha256": a.expect_rbf_sha256,
         "expected_rbf_matches_reference": (a.expect_rbf_sha256 == sha(ref_rbf)) if a.expect_rbf_sha256 else None}
    if new == ref_rbf:
        r["verdict"] = "IDENTICAL"
    elif len(new) != len(ref_rbf):
        r["verdict"] = "DIFFERENT SIZE"
        r["common_prefix_bytes"] = next((i for i, (x, y) in enumerate(zip(new, ref_rbf)) if x != y), min(len(new), len(ref_rbf)))
    else:
        rg = ranges(new, ref_rbf, a.merge)
        r["verdict"] = "DIFFERENT"
        r["diff"] = {"ranges": len(rg), "differing_bytes": sum(x[2] for x in rg), "differing_bits": sum(x[3] for x in rg),
                     "first_offset": rg[0][0], "last_offset": rg[-1][0] + rg[-1][1] - 1,
                     "by_region": {k: sum(1 for x in rg if region(x[0], x[1], len(new), a.edge) == k) for k in ("head", "body", "tail", "spans")},
                     "list": [{"offset": o, "length": n, "differing_bytes": d, "differing_bits": b, "region": region(o, n, len(new), a.edge)}
                              for o, n, d, b in rg[:a.max_ranges]], "list_truncated": len(rg) > a.max_ranges}
    if a.asm_rerun:
        rr = a.asm_rerun.read_bytes()
        same = rr == new
        r["assembler_rerun"] = {"identical_to_first_run": same}
        if not same and len(rr) == len(new):
            vol = ranges(new, rr, a.merge)
            r["assembler_rerun"]["variable_ranges"] = [{"offset": o, "length": n} for o, n, _, _ in vol[:a.max_ranges]]
            if r["verdict"] == "DIFFERENT":
                inside = lambda o, n: any(v[0] <= o and o + n <= v[0] + v[1] for v in vol)
                unexpl = [x for x in r["diff"]["list"] if not inside(x["offset"], x["length"])]
                r["verdict"] = "DIFFERENT, INSIDE RERUN-VARIABLE RANGES" if not unexpl and not r["diff"]["list_truncated"] \
                    else "DIFFERENT, OUTSIDE RERUN-VARIABLE RANGES"
        elif r["verdict"] == "DIFFERENT":
            r["verdict"] = "DIFFERENT, NO RERUN-VARIABLE RANGES"

    a.out_json.write_text(json.dumps(r, indent=1) + "\n")
    md = [f"### Bitstream comparison: **{r['verdict']}**", "",
          f"- released ({a.reference_format}): `{r['reference']['sha256']}` ({r['reference']['bytes']:,} bytes); as .rbf `{r['reference']['as_rbf_sha256']}`",
          f"- rebuilt .rbf: `{r['rebuilt']['rbf_sha256']}` ({r['rebuilt']['bytes']:,} bytes); as .rbf_r `{r['rebuilt']['rbf_r_sha256']}`"]
    if a.expect_rbf_sha256:
        md.append(f"- the released build's recorded .rbf hash `{a.expect_rbf_sha256}` {'matches' if r['expected_rbf_matches_reference'] else 'DOES NOT match'} the released asset")
    if "diff" in r:
        d = r["diff"]
        md.append(f"- {d['ranges']} differing range(s), {d['differing_bytes']:,} bytes / {d['differing_bits']:,} bits, offsets "
                  f"0x{d['first_offset']:x}..0x{d['last_offset']:x}; by region {d['by_region']}")
    if "assembler_rerun" in r:
        md.append(f"- second output of the same database: {'same bytes' if r['assembler_rerun']['identical_to_first_run'] else 'bytes differ'}")
    a.out_md.write_text("\n".join(md) + "\n")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
