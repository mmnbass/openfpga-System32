#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# System 32 release profile: the post-STA gates of the released build, run before the assembler (which runs only if they pass).
#   - the timing scripts of the source tree, in the released build's order: d2_timing.tcl (gate input), then d2_au_io.tcl and
#     d2_au3_io.tcl (informational);
#   - tools/d2_gate.py (fit, PLL, internal setup / hold / recovery / removal in all four corners);
#   - the release budget: ALMs <= 18,000 and M10K <= 302 (fit summary).
#
#   s32-rel-gate.sh
#
# Environment (from quartus-repro.yml): SRC, PROJECT_DIR, REVISION, REPORTS, CI_DIR, QENV (+ the Quartus image variables).
set -euo pipefail
cd "$SRC"
UP="$(realpath --relative-to="$PROJECT_DIR" .)"   # from the project directory back to the source root (/build in the container)
Q() { "$CI_DIR/quartus.sh" run "$QENV" "$SRC" "$PROJECT_DIR" "$@"; }
P=experiments/D2-pocket-top/pocket
Q quartus_sta -t "$UP/$P/d2_timing.tcl" "$REVISION" > "$REPORTS/d2_timing.log" 2>&1
Q quartus_sta -t "$UP/$P/d2_au_io.tcl" "$REVISION" > "$REPORTS/d2_au_io.log" 2>&1 || echo "d2_au_io.tcl: non-zero exit (informational)"
Q quartus_sta -t "$UP/$P/d2_au3_io.tcl" "$REVISION" > "$REPORTS/d2_au3_io.log" 2>&1 || echo "d2_au3_io.tcl: non-zero exit (informational)"
R="$REPORTS"
python3 -B tools/d2_gate.py --fit-rpt "$R/$REVISION.fit.rpt" --fit-summary "$R/$REVISION.fit.summary" --timing-log "$R/d2_timing.log" \
    --sta-summary "$R/$REVISION.sta.summary" --logs "$R/map.log" "$R/fit.log" "$R/sta.log" > "$R/d2_gate.txt" 2>&1
tail -5 "$R/d2_gate.txt"
python3 -I - "$R/$REVISION.fit.summary" <<'PY' | tee "$R/budget_gate.txt"
import re, sys
t = open(sys.argv[1]).read()
alm = int(re.search(r"Logic utilization \(in ALMs\) : ([\d,]+)", t).group(1).replace(",", ""))
m10k = int(re.search(r"Total RAM Blocks : ([\d,]+)", t).group(1).replace(",", ""))
ok = alm <= 18000 and m10k <= 302
print(f"BUDGET {'PASS' if ok else 'FAIL'}: ALMs {alm} (<= 18,000), M10K {m10k} (<= 302)")
sys.exit(0 if ok else 1)
PY
