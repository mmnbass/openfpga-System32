#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare the rebuilt project's Quartus summaries with the released build's.

    compare_reports.py --reports <dir> --revision <rev> [--reference <dir>] --out-json <file> --out-md <file>

- <reference>/<rev>.{map,fit,sta}.summary are the released build's own summaries. Each summary is compared line by line after
  removing the one per-run field, the date and time in the "... Status : Successful - <date>" line. Any other difference
  (resources, slacks, TNS, the Quartus version) is listed.
- No run-time data: these summaries describe the design only; tool timings and machine data are never reported.
Exit 0 always when the inputs could be read; the verdict is in the outputs.
"""
import argparse, json, re, sys
from pathlib import Path

STATUS = re.compile(r"^(.* Status : \w+) - .*$")


def norm(text):
    return [STATUS.sub(r"\1", l.rstrip()) for l in text.splitlines() if l.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reports", required=True, type=Path); ap.add_argument("--revision", required=True)
    ap.add_argument("--reference", type=Path)
    ap.add_argument("--out-json", required=True, type=Path); ap.add_argument("--out-md", required=True, type=Path)
    a = ap.parse_args()
    r, md = {"schema": "report-compare-1", "summaries": {}}, ["### Report comparison", ""]
    if a.reference:
        for kind in ("map", "fit", "sta"):
            ref, new = a.reference / f"{a.revision}.{kind}.summary", a.reports / f"{a.revision}.{kind}.summary"
            if not ref.is_file(): r["summaries"][kind] = "no reference"; continue
            if not new.is_file(): r["summaries"][kind] = "MISSING in this run"; md.append(f"- {kind}.summary: MISSING"); continue
            x, y = norm(ref.read_text(errors="replace")), norm(new.read_text(errors="replace"))
            diff = [{"reference": p, "rebuilt": q} for p, q in zip(x, y) if p != q]
            if len(x) != len(y): diff.append({"reference": f"{len(x)} lines", "rebuilt": f"{len(y)} lines"})
            r["summaries"][kind] = "IDENTICAL" if not diff else {"different_lines": len(diff), "lines": diff[:100]}
            md.append(f"- {kind}.summary: " + ("identical (status time stamp excluded)" if not diff else f"{len(diff)} line(s) differ"))
            for d in diff[:12]: md.append(f"  - `{d['reference']}` -> `{d['rebuilt']}`")
    a.out_json.write_text(json.dumps(r, indent=1) + "\n"); a.out_md.write_text("\n".join(md) + "\n"); print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
