#!/usr/bin/env python3
"""a13_check.py --fit-rpt <ga2_d2.fit.rpt> --fit-log <fit.log> | --selftest: xfit (profile fx), LIB-A13 review r1 #5.

A13 (experiments/FX-profile/fx_fit_hold.sdc) gives the fitter a hold target on v2_muldiv's operand registers ma / mb, found by name
pattern. The fitter packs them into DSP input registers and duplicates them (~_Duplicate_N); a copy the pattern did not reach would get no
target. This check compares A13's LAST matched count in fit.log (the post-packing evaluation; the "FX: ... (N registers) (A13)" message)
with the number of distinct ma / mb nodes (originals and duplicates) that the fit report's "Fitter Netlist Optimizations" table lists as
"Packed Register". Equal: PASS. Different, either side missing, or zero: FAIL (exit 1). It reads text reports only; sign-off STA is
unaffected either way (a missed copy would reappear there as a hold failure).
"""
import re
import sys
from pathlib import Path

MSG = re.compile(r"FX: fitter hold target .* \((\d+) registers\) \(A13\)")
NODE = re.compile(r"\|s32_v60_fx:v60\|v2_core_fx:core\|v2_muldiv:md\|m[ab]\[\d+\](?:~_Duplicate_\d+)?$")


def a13_count(fit_log):
    c = [int(m.group(1)) for m in MSG.finditer(fit_log)]
    return c[-1] if c else None


def packed_nodes(fit_rpt):
    """distinct ma / mb node names (with duplicates) that the Fitter Netlist Optimizations table reports as Packed Register."""
    out = set()
    for line in fit_rpt.splitlines():
        f = [x.strip() for x in line.split(";")]
        if len(f) > 3 and f[2] == "Packed Register" and NODE.search(f[1]):
            out.add(f[1])
    return out


def check(fit_rpt, fit_log):
    """-> (ok, message)."""
    n, p = a13_count(fit_log), packed_nodes(fit_rpt)
    dup = sum(1 for x in p if "~_Duplicate_" in x)
    ok = n is not None and n > 0 and n == len(p)
    return ok, (f"A13 {'PASS' if ok else 'FAIL'}: fit.log last A13 count {n if n is not None else 'MISSING'}; fit report packed v2_muldiv "
                f"ma / mb nodes {len(p)} ({len(p) - dup} originals + {dup} duplicates)")


def selftest():
    row = lambda n, act: f"; core_top:ic|s32_core:core|s32_v60_fx:v60|v2_core_fx:core|v2_muldiv:md|{n} ; {act} ; Register Packing ; Timing optimization ; Q ; ; x ; AX ; ;"
    rpt = "\n".join([row("ma[0]", "Packed Register"), row("ma[0]", "Duplicated"), row("ma[0]~_Duplicate_1", "Packed Register"),
                     row("mb[3]", "Packed Register"), row("mp[0]", "Packed Register")])
    log = lambda n: f"Info: FX: fitter hold target 0.250 ns min delay clk_sys -> v2_muldiv ma / mb (2 registers) (A13)\nInfo: FX: fitter hold target 0.250 ns min delay clk_sys -> v2_muldiv ma / mb ({n} registers) (A13)\n"
    cases = [("match", rpt, log(3), True), ("fewer matched than packed", rpt, log(2), False), ("more matched", rpt, log(4), False),
             ("no A13 message", rpt, "Info: nothing\n", False), ("zero", "", log(0), False),
             ("duplicate not reported as packed", rpt.replace("ma[0]~_Duplicate_1 ; Packed Register", "ma[0]~_Duplicate_1 ; Deleted"), log(3), False),
             ("std hierarchy only", rpt.replace("s32_v60_fx:v60|v2_core_fx:core", "s32_v60:v60|v2_core:core"), log(3), False)]
    bad = 0
    for name, r, l, want in cases:
        ok, msg = check(r, l)
        good = ok == want
        bad += not good
        print(f"{'ok  ' if good else 'FAIL'}  selftest {name}: {msg}")
    print("A13 SELFTEST " + ("PASS" if not bad else f"FAIL ({bad})"))
    return 1 if bad else 0


def main(a):
    if a == ["--selftest"]:
        return selftest()
    if len(a) != 4 or a[0] != "--fit-rpt" or a[2] != "--fit-log":
        raise SystemExit(__doc__)
    ok, msg = check(Path(a[1]).read_text(errors="replace"), Path(a[3]).read_text(errors="replace"))
    print(msg)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
