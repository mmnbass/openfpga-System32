#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""check_pin_tolerant(), moved verbatim from experiments/WC-sim/gen_wc_v2.py (v0.3.0 O2-min step 4, docs/v0.3.0-o2-feasibility.md):
the production generator gen_d2.py calls it, and gen_wc_v2.py (a research simulation entry point) leaves the public tree."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]

STRAY = "?? rtl/cpu/v25/s80x86/generated/jt12.raw"   # left by WC-sim's first runs; the owner decides its fate

def check_pin_tolerant():
    """tools/check_upstream.py, except that the one known stray untracked file (never deleted here) is tolerated."""
    import subprocess
    rc = subprocess.run([sys.executable, "-B", str(ROOT / "tools" / "check_upstream.py")], capture_output=True, text=True)
    out = (rc.stdout + rc.stderr).strip()
    if rc.returncode == 0:
        print(out); return
    lines = [l for l in out.splitlines() if l.strip() and not l.startswith("FAIL s32: working tree modified")]
    if lines == [STRAY]:
        print("upstream pin OK except the known stray untracked file:", STRAY); return
    sys.exit("upstream pin check failed:\n" + out)
