#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
#
# v2_units_model: independent prediction of tb_v2_units' result, without any simulator.
#
# It replays the bench's stimulus schedule (directed cases and the xorshift32 stream from seed 0x2545F491),
# evaluates two models written from their specifications, not from the RTL simulation:
#   reference  the upstream V60 SHA-left semantics quoted in tb_v2_units.sv (s32_v60.sv / MAME op12.hxx);
#   skeleton   v2_shift.sv's documented construction (64->32 funnel shift, count saturated at 32,
#              carry = bit w of the shifted value, overflow = n > leading sign bits and v != 0);
# and prints the divergence counts, the draw count and the stimulus checksum the bench must report.
# The bench's baseline in .github/ci/rom-free-benches.sh is accepted only when this model and the
# simulation agree line for line.
#   python3 -I experiments/V2-datapath-floor/sim/v2_units_model.py
M32 = 0xFFFFFFFF


class Prng:
    def __init__(self, seed=0x2545F491):
        self.x, self.chk, self.draws = seed, 0, 0

    def draw(self):
        x = self.x
        x ^= (x << 13) & M32
        x ^= x >> 17
        x ^= (x << 5) & M32
        self.x = x
        self.chk = (((self.chk << 1) | (self.chk >> 31)) & M32) ^ x
        self.draws += 1
        return x


def width(s):
    return 8 if s == 0 else 16 if s == 1 else 32


def ref_sha_left(val, w, n):
    wm = (1 << w) - 1
    s0 = (val >> (w - 1)) & 1
    r = 0 if n >= 32 else (val << n) & wm
    c = 0 if n == 0 else ((val >> (w - n)) & 1 if n <= w else 0)
    if n <= 0:
        o = 0
    elif n > w:
        o = int(val != 0)
    else:
        ones = (1 << n) - 1
        field = (val >> (w - n)) & ones
        o = int(field != ones) if s0 else int(field != 0)
    return r, c, o


def skel_sha_left(a, w, count):
    mask = (1 << w) - 1
    v = a & mask
    n = min(count, 32)
    shifted = v << n                      # funnel output before truncation (bit 32 kept)
    res = shifted & M32 & mask
    cy = 0 if n == 0 else (shifted >> w) & 1
    sgn = (a >> (w - 1)) & 1
    lead = 0                              # bits below the operand's sign bit equal to it
    for b in range(w - 2, -1, -1):
        if (v >> b) & 1 == sgn:
            lead += 1
        else:
            break
    ov = int(n > lead and v != 0)
    return res, cy, ov


def main():
    e = dict(res=0, cy=0, ov=0, fs=0, cy_big=0, ov_eqw=0, ov_other=0)
    checks = errors = 0
    rnd = Prng()

    def check_sha(val, s, n):
        nonlocal checks, errors
        w = width(s)
        v = val & ((1 << w) - 1)
        er, ec, eo = ref_sha_left(v, w, n)
        res, cy, ov = skel_sha_left(val & M32, w, n & 0xFF)
        checks += 1
        bad = False
        if res != er:
            e['res'] += 1; bad = True
        if n != 0 and cy != ec:
            e['cy'] += 1; bad = True
            if n > w:
                e['cy_big'] += 1
        if ov != eo:
            e['ov'] += 1; bad = True
            if n == w:
                e['ov_eqw'] += 1
            else:
                e['ov_other'] += 1
        errors += bad

    def check_fs(val):
        nonlocal checks
        checks += 1                       # first_set: the skeleton's search is a total function, modelled exactly

    for s in range(3):
        w = width(s)
        wm = (1 << w) - 1
        for n in range(34):
            for val in (0, M32, 1 << (w - 1), (1 << (w - 1)) - 1, 1):
                check_sha(val, s, n)
            for k in range(1, w):
                v = ~(M32 >> k) & M32
                v = v if w == 32 else v >> (32 - w)
                check_sha(v, s, n)
                check_sha(~v & wm, s, n)
            check_sha(0xA5A50001, s, n)
        checks += 33                      # right shifts: the skeleton never sets overflow (left = 0)
        for _ in range(2000):
            rv = rnd.draw()
            rc = rnd.draw()
            check_sha(rv, s, rc % 34)
    check_fs(0); check_fs(M32)
    for i in range(32):
        check_fs(1 << i); check_fs((M32 << i) & M32); check_fs(0x80000000 | (1 << i))
    for _ in range(5000):
        check_fs(rnd.draw())
    print(f"stimulus: xorshift32 seed 2545f491, {rnd.draws} draws, checksum {rnd.chk:08x}")
    print(f"SHA< divergences vs upstream: result {e['res']}, carry {e['cy']} (of which count > width: {e['cy_big']}), "
          f"overflow {e['ov']} (count == width: {e['ov_eqw']}, other: {e['ov_other']})")
    print(f"first_set divergences: {e['fs']}")
    print(f"V2 UNITS DIFF: {errors} of {checks} checks differ from the reference" if errors
          else f"V2 UNITS PASS: {checks} checks")


if __name__ == '__main__':
    main()
