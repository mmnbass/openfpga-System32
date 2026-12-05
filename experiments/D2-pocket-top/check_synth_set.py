#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""D2 Pocket top: static check of the SYNTHESIZABLE set (gen_d2.py files_synth.f). Text-level, not an elaboration.
For every file, after removing comments and the regions a Quartus build does not compile (`ifdef SIMULATION ... `else/`endif,
`ifndef SYNTHESIS ... , synthesis translate_off/on), it counts simulation-only constructs:
  $display/$write/$finish/$stop/$fatal/$error/$monitor/$strobe, $value$plusargs/$test$plusargs, $root, bind, $fopen.
$readmemh/$readmemb in an initial block is ROM/RAM initialisation (supported by Quartus; V2's CS_ROM = 1 images) and is
listed, not failed. Files of this repository (experiments/) FAIL on any finding; upstream files (references/), the
Analogue template and verbatim third-party files (*/third_party/: data_loader.sv's elaboration-time parameter $error
checks, proven on the Pocket in the Jaguar core) are reported only (Quartus ignores system tasks in synthesis; they are not ours to change).
Also fails if a testbench-only file (tb/, */sim/*, *_sim.*, M1 observer/checks, wc_watchdog, wc_v2_shim) is in the list.
Usage: check_synth_set.py <files_synth.f>"""
import re, sys
from pathlib import Path
SIMTASK = re.compile(r"\$(display|write|finish|stop|fatal|error|monitor|strobe|value\$plusargs|test\$plusargs|root|fopen)\b|^\s*bind\s", re.M)
MEMINIT = re.compile(r"\$readmem[hb]\b")
TB_ONLY = ("/tb/", "/sim/", "_sim.", "v2_sim_observer", "v2_sim_checks", "wc_watchdog", "wc_v2_shim", "dcfifo_sim")

def strip(text):
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"//(?!\s*synthesis).*", "", text)
    out, stack = [], []          # stack of (skip_this_branch) for nested `ifdef
    skipping = lambda: any(stack)
    tr_off = False
    for ln in text.splitlines():
        s = ln.strip()
        m = re.match(r"`(ifdef|ifndef)\s+(\w+)", s)
        if m:
            sim_branch = (m.group(1) == "ifdef" and m.group(2) == "SIMULATION") or (m.group(1) == "ifndef" and m.group(2) == "SYNTHESIS")
            syn_branch = (m.group(1) == "ifndef" and m.group(2) == "SIMULATION") or (m.group(1) == "ifdef" and m.group(2) == "SYNTHESIS")
            stack.append("sim" if sim_branch else "syn" if syn_branch else "")
            continue
        if s.startswith("`else") and stack:
            stack[-1] = {"sim": "syn", "syn": "sim"}.get(stack[-1], stack[-1]); continue
        if s.startswith("`elsif") and stack:
            stack[-1] = ""; continue
        if s.startswith("`endif") and stack:
            stack.pop(); continue
        if "synthesis translate_off" in s: tr_off = True; continue
        if "synthesis translate_on" in s: tr_off = False; continue
        if tr_off or "sim" in stack: continue
        out.append(ln)
    return "\n".join(out)

def main():
    lst = [Path(x) for x in Path(sys.argv[1]).read_text().split()]
    fail = 0; ours_ok = 0; upstream_hits = {}; meminit = []
    for f in lst:
        if any(t in str(f) for t in TB_ONLY):
            print(f"FAIL testbench-only file in the synthesizable set: {f}"); fail += 1; continue
        t = strip(f.read_text(errors="replace"))
        hits = [m.group(0).strip() for m in SIMTASK.finditer(t)]
        if MEMINIT.search(t): meminit.append(f.name)
        ours = "/experiments/" in str(f) and "/third_party/" not in str(f)
        if hits and ours:
            print(f"FAIL {f}: {sorted(set(hits))}"); fail += 1
        elif hits:
            upstream_hits[str(f)] = sorted(set(hits))
        elif ours:
            ours_ok += 1
    print(f"repository files clean: {ours_ok}; memory-initialisation ($readmem) files: {meminit}")
    for k, v in upstream_hits.items(): print(f"note (not ours, reported only): {k}: {v}")
    print(f"synth-set check: {'FAIL' if fail else 'PASS'} ({len(lst)} files, {fail} failing)")
    sys.exit(1 if fail else 0)

if __name__ == "__main__":
    main()
