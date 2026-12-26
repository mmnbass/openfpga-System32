#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""M1.1 microcode and decode tables for V2: the V60 F1/F2 front end, MOV.W
with register, #quick and #imm32 operands, BR8, NOP and HALT (loaded through
V2's control-store / table write ports).

Front end (docs/v2-m1.1-plan.md §3):
  disp     poll decode-ready (ucond 27) with IMM_OFS 1, i.e. the opcode and
           the format byte were queued and settled in the previous cycle;
           dispatch (NXT 5, IMM_OFS 1). The dispatch latches the fields, the
           format byte (ifl) and the instruction-start PC (ipc).
  operand  poll decode-ready with IMM_OFS 0 and the operand's MODM_SEL;
           CALL a one-word stub that mode-dispatches (NXT 6) with the same
           fields; the mode routine of every supported mode is one RETURN
           word, which leaves the latched descriptor (ucond 14 register
           direct, 21 immediate, 26 quick) and the latched register (mreg)
           for the caller. Operand 2 always starts at window offset 0,
           because operand 1's specifier is consumed first.
  MOV.W    CONSUME 2 (opcode, format byte); F1 / F2 and D by ucond 24 / 25.
           F2 D=1: source specifier (modm ifl[6]) -> R[ifl[4:0]].
           F2 D=0: R[ifl[4:0]] -> destination specifier (modm ifl[6]).
           F1: source (modm ifl[6]) -> T0; destination (modm ifl[5]) <- T0.
  BR8      ipc + sign-extended byte 1 -> REDIRECT (M1.1e).
  ALU      (M1.2) ADD.W 0x84, SUB.W 0xAC, CMP.W 0xBC, AND.W 0xA4, in the same
           forms as MOV.W: operand 1 is the source a (A bus), operand 2 the
           destination b, read (B bus), operated on (b op a), written back
           (not CMP), flags by the operation's FLAG_UPD mask (ADD/SUB/CMP: Z S
           OV CY; AND: Z S OV, CY unchanged). One execute word per form; a
           #quick value is masked in the word before and bypassed (FWD_EN).
           CMP also takes an immediate operand 2 (both references agree it
           is a value, nothing is written); ADD/SUB/AND to an immediate trap
           immdest (the references disagree).
  GETPSW   (M1.2) 0xF7, modm 1 (opcode bit 0, MODM_SEL 3): the PSW -> R[n].
Every lookup word repeats the fields of the lookup it dispatches on (a
stalled word re-reads the tables with its own fields); v2_sim_checks
enforces this and the other timing rules.

Traps (self-loops; the bench reports which and where):
  trap          an opcode outside the subset (V2-unsupported)
  trap_mode     an addressing mode outside the subset, including the modm 1
                groups 6/7 (the references disagree there)
  trap_immdest  MOV.W to an immediate destination: the references disagree
                (upstream RTL stores to the immediate taken as an address,
                v60_ref discards); a decision is pending

TEST-ONLY variant (--smc-test): adds one memory destination, register
indirect [Rn] (modm 0, 0x60|r) for F2 D=0 only (MOV.W Rs, [Rn]: a word store
through MAR/MDR), so that self-modifying-code programs can store into
queued instruction bytes (review C2-1). It is not M1.3: no other memory form,
and [Rn] as a source is not supported. The normal M1.1 microcode traps it.

--smc-merged (with --smc-test): the store's bus word also jumps to the decode
poll (BUS_OP and NXT in one word), the tightest schedule (review C2 round 2).

Usage: m1_m11_microcode.py <out-dir> [--smc-test [--smc-merged]]
Writes m1_cstore.hex, m1_dispatch.hex, m1_mode.hex, m1_symbols.txt.
"""
# release/s32-v1 microcode union (Michael 2026-11-19, decision 2: "the conservative univ U SP3 U SP4 microcode union, not P1.2"):
#   three-way merge of the universal builder (univ/u1b f71ca46, pin univ) and the Spider-Man builder (sm/spidaudio1-4p-divu 53c909c =
#   SpidPlay3 d28cfc4 + SP4 1755e85 / 53c909c), base sm/spidman 6a4026a. The five univ x SP3 conflicts are resolved exactly as P1.0
#   (docs/p1-unified-microcode.md section 1: R1 / R3 / R4 / R5 / R6 the universal routine, R2 SP3's sp3_dvs_d0; both routines of each
#   pair stay in the image, SP3's REMU routine renamed g_remub_sp). Without SP4 this source rebuilds P1.0's merged image byte for byte
#   (1,723 words, cstore 611e11e3...). SP4 adds two conflicts: R7 MUL.W F2 D = 1 keeps GA2Play3's mul_d1 (SP4-M's sp4_mul_d1 stays
#   in the image, unreached; both equal MAME with identical cycles on every vector); SP4-R REMU.W (dispatch 0x55) uses SP3's REMU
#   routine (g_remub_sp), the routine SP4 validated at word size. DIVU.W F2 D = 1 (SP4 sp4_divu_d1) merged without conflict.
#   Evidence (stored MAME results, no MAME run): docs/release-s32-v1.md.

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[0] / "V2-datapath-floor" / "sim"))
from microasm import word, A, ALU, RES, CW_W, write_hex, cond  # noqa: E402

WR = {"GPR": 1, "TEMP": 2, "PRIV": 3, "PSW": 4, "MAR": 6, "MDR": 7}
C_REGDIR, C_IMM, C_QUICK, C_F1, C_D, C_READY = 14, 21, 26, 24, 25, 27
C_TAG = 23                               # R4b (S-D): ea_desc[11], the TEMPORARY PC-relative tag (docs/r4-movea-pcrel-plan.md 5.5); RTL name "deferred"
MS_ZERO, MS_B6, MS_B5, MS_OP0 = 0, 1, 2, 3   # MODM_SEL
# M1.2 ALU operations: name -> (opcode, ALU op, writes operand 2, FLAG_UPD {cy, ov, s, z})
ALU_OPS = {"addw": (0x84, ALU["ADD"], True, 0b1111), "subw": (0xAC, ALU["SUB"], True, 0b1111),
           "cmpw": (0xBC, ALU["SUB"], False, 0b1111), "andw": (0xA4, ALU["AND"], True, 0b0111)}
T0 = 0                                   # temp: an operand value in flight
C_PRIV, C_ZERO = 16, 6                   # R2b: privileged instruction at EL != 0; result (res_q) is zero
# R2b regID predicate: res = (q + LDPR_ADD) AND LDPR_MASK is zero exactly for the register IDs 2..5
LDPR_ADD, LDPR_MASK = 30, 28
LDPR_IDS = (2, 3, 4, 5)                  # L1SP, L2SP, L3SP, SBR (plan section 3a)


_NO_CHECKS = False
_NO_COMPACT = False                                      # tools that need the uncompacted layout set this (b3_reach.py)
# MC-compact (experiments/MC-compact): exactly cycle-equivalent packing after compact(), OFF by default (images unchanged).
# Selected by env GA2_MC_PACK=<mode> (so every tool that imports build() inherits it) or main()'s --mc-pack=<mode>; see mc_pack.py.
import os as _os
_PACK = _os.environ.get("GA2_MC_PACK", "")


def check_tables(sym, dtab, mtab, smc_test):
    """Builder self-assertions (plan sections 10 #1, 10 #1 dependency and 11 #3, 11 note 5)."""
    if _NO_CHECKS:                                      # TEST-ONLY mutant runs that bypass the assertions (m1_r3b_mutants.py)
        return
    trap, tmode = sym["trap"], sym["trap_mode"]
    if smc_test:
        # variant isolation, keyed on smc_test alone: no JMP, and /abs is not a mode (MOV.W R0,/abs
        # must not become a store through [Rn])
        assert dtab[0xD6] == trap and dtab[0xD7] == trap, "smc_test: D6/D7 must stay trap"
        assert mtab[0x0F3] == tmode, "smc_test: mtab[0x0F3] must stay trap_mode"
        assert mtab[0x0F2] == tmode, "smc_test: mtab[0x0F2] must stay trap_mode (R4b variant isolation)"
        assert "jmp" not in sym, "smc_test: no JMP routine"
        # R3b: MOVEA is not dispatched in --smc-test builds ([Rn] is a descriptor that is neither register nor
        # immediate there: movea.b [Rn], R would read it as /abs and load a bogus address)
        assert dtab[0x40] == trap, "smc_test: dtab[0x40] must stay trap (R3b variant isolation)"
        return
    assert dtab[0xD6] == sym["jmp"] and dtab[0xD7] == sym["jmp"], "production: D6 / D7 = jmp (B3: modm 1 added)"
    assert mtab[0x0F3] == (0x14C << 12) | sym["mret"], "production: mtab[0x0F3] (both fields)"
    assert mtab[0x0F2] == (0x88C << 12) | sym["mret"], "production: mtab[0x0F2] (R4b disp32[PC]: base 2, disp32, not register / immediate, tag bit 11)"
    # R3b: MOVEA's "neither register nor immediate" test identifies /abs only while /abs is the only memory descriptor
    assert (dtab[0x40] & 0xFFF) == sym["movea"], "production: dtab[0x40] = movea"
    # uniqueness: among supported (non-trapping) entries, 0x0F3 is the only one that is neither
    # register direct (desc bit 0) nor immediate (bit 1)
    odd = [i for i, v in mtab.items() if (v & 0xFFF) not in (trap, tmode)
           and not (((v >> 12) & 1) or ((v >> 12) & 2))]
    # R4b: the memory descriptors are /abs (0x14C) and disp32[PC] (0x88C); B1 adds modm 1 [Rn+] (0x210) and [-Rn] (0x410) for every register
    # (bit 4 = the TEMPORARY register-based-memory-mode tag, read only by ucond 22)
    ipc_ = [0x0F8, 0x0F9] if "mpi" in sym else []          # SP3-B: [d8 / d16[PC]] (absent only in the TEST-ONLY sm3_ipc_off build)
    am6_ = list(range(0xC0, 0xE0)) if _AM else []           # S3-A: [d32[Rn]] is a memory descriptor
    am7_ = [0x0FA, 0x0FB, 0x0FC, 0x0FD, 0x0FE] if _AM else []   # S3-A: [d32[PC]], [abs], the three PC double displacements
    assert odd == list(range(0x00, 0xC0)) + am6_ + [0x0F0, 0x0F1, 0x0F2, 0x0F3] + ipc_ + am7_ + list(range(0x100, 0x160)) + list(range(0x180, 0x1E0)), f"production: non-register non-immediate entries {odd}"   # R-play1: 0x80..0xBF are memory descriptors, 0xC0..0xDF carry the immediate bit
    assert {i: mtab[i] >> 12 for i in (0x0F2, 0x0F3)} == {0x0F3: 0x14C, 0x0F2: 0x88C}, "production: memory descriptors {0x0F3: 0x14C, 0x0F2: 0x88C}"
    assert all(mtab[0x180 + r] >> 12 == 0xA10 and mtab[0x1A0 + r] >> 12 == 0xC10 for r in range(32)), "production: [Rn+] / [-Rn] descriptors"
    assert all(mtab[0x1C0 + r] >> 12 == 0x830 and all(mtab[g + r] >> 12 == {0x80: 0x1D4, 0xA0: 0x1D8, 0xC0: 0x1DC if _AM else 2}[g] and (mtab[g + r] & 0xFFF) == sym["mdd"] for g in (0x80, 0xA0, 0xC0)) for r in range(32)), "production: index-prefix / mdd descriptors (R-play1: [d8[Rn]] 0x1D4, [d16[Rn]] 0x1D8, [d32[Rn]] bit 1)"
    # R-post1: in bank 0 only the [d16[Rn]] entries are "register direct" (the index-base REGDIR branches rely on it); every bank-0 entry with bit 0 or 1 that is
    # not #q / #imm runs `mdd`
    assert sorted(i for i in range(0x100) if (mtab[i] >> 12) & 1) == [], "R-play1: no bank-0 entry is register direct (the R-post1 [d16[Rn]] bit 0 is gone)"
    assert all((mtab[i] & 0xFFF) == sym["mdd"] for i in range(0x80, 0xE0)), "R-post1: bank-0 indirect entries run mdd"
    assert all([mtab[r] >> 12, mtab[0x20 + r] >> 12, mtab[0x40 + r] >> 12, mtab[0x60 + r] >> 12] == [0x014, 0x018, 0x01C, 0x010] for r in range(32)), \
        "production: d8/d16/d32[Rn] / [Rn] descriptors"
    assert sorted(i for i, v in mtab.items() if (v & 0xFFF) not in (trap, tmode) and (v >> 16) & 1) == list(range(0x00, 0xC0)) + am6_ + [0x0F0, 0x0F1] + ipc_ + am7_ + list(range(0x100, 0x160)) + list(range(0x180, 0x1E0)), \
        "production: descriptor bit 4 exactly on the register-based memory entries (SM1: + d8[PC] / d16[PC]; SP3-B: + [d8 / d16[PC]])"
    if ipc_:
        assert [mtab[0x0F8], mtab[0x0F9]] == [(0x1D4 << 12) | sym["mdd"], (0x1D8 << 12) | sym["mdd"]], "SP3-B: F8 / F9 = [d8 / d16[Rn]]'s descriptors and routine (mdd -> mpi)"
    assert {i: mtab[i] >> 12 for i in (0x0F0, 0x0F1)} == {0x0F0: 0x094, 0x0F1: 0x098}, "SM1: d8[PC] / d16[PC] = bit 4, AGU base 2 (ipc), 8 / 16-bit displacement, untagged"
    # GETPSW (modm 1) classifier: no modm-1 entry is immediate, so an immediate can never reach its trailing trap (equivalent mutants, plan 11 #1);
    # [Rn+] / [-Rn] fall to its `jmp trap_mode`
    assert all(not ((v >> 12) & 2) for i, v in mtab.items() if i >= 0x100 and (v & 0xFFF) not in (trap, tmode)), \
        "production: an immediate modm-1 entry"


def check_tag(p, sym, mtab, smc_test, mut=None):
    """R4b builder assertions for the S-D tag (docs/r4-movea-pcrel-plan.md 5.5): the descriptor bit 11 (ea_desc[11] = micro-condition 23)
    appears on exactly one supported mode-table entry (0x0F2) in production builds and on none in --smc-test builds; condition 23 is
    branched on by exactly two words in production (the jmp guard -> trap_mode, the movea branch -> movea_pcrel), each preceded in its
    routine by an operand() call, and by none in --smc-test builds; no word could consume the descriptor's base / size / step bits
    (DEC_EA, AGU_*, MAR_LD, an AGU RES_SEL, CONSUME 9-11)."""
    if _NO_CHECKS:
        return
    from microasm import FIELDS
    f = lambda wd, k: (wd >> FIELDS[k][0]) & ((1 << FIELDS[k][1]) - 1)
    trap, tmode = sym["trap"], sym["trap_mode"]
    tagged = sorted(i for i, v in mtab.items() if (v & 0xFFF) not in (trap, tmode) and (v >> 12) & 0x800)
    c23 = [ix for ix, w_ in enumerate(p) if f(w_, "NXT") == 2 and (f(w_, "COND") | (f(w_, "COND_HI") << 4)) == C_TAG]
    live = [ix for ix, w_ in enumerate(p) if f(w_, "DEC_EA") or any(f(w_, k) for k in ("AGU_BASE", "AGU_OFF", "AGU_IDX", "AGU_STEP", "MAR_LD"))
            or f(w_, "RES_SEL") in (RES["AGU"], RES["AGUSTEP"]) or 9 <= f(w_, "CONSUME") <= 11]
    starts0 = sorted((a, n) for n, a in sym.items())
    owner = lambda ix: [n for a, n in starts0 if a <= ix][-1]
    bad = [(ix, owner(ix)) for ix in live if not ((_FU and owner(ix) == "fxk_dd") or owner(ix).startswith(("ea0", "ea1")) or owner(ix).endswith("_di") or owner(ix).startswith(("movcu", "cmpc", "m32_md")) or owner(ix) in ("irq_core", "src1_imm", "movea_c23", "jsr_rb2", "gf_imm") or owner(ix) in ("movea_rb", "movea_c23_b", "movea_f1_rb", "src0_imm", "movea_f1_idx", "movea_f1_idx_b", "jsr_x"))]
    assert not bad, f"B2: DEC_EA / AGU words outside the ea0 / ea1 subroutines and movea_rb: {bad}"
    if smc_test:
        assert not live, f"smc_test: DEC_EA words {live}"
    if smc_test:
        assert tagged == [] and c23 == [], f"smc_test: tagged entries {tagged} / condition-23 words {c23} (must be none)"
        return
    assert tagged == [0x0F2] + ([0x0FC, 0x0FD, 0x0FE] if _AM else []) + list(range(0x100, 0x160)) + list(range(0x180, 0x1E0)), f"production: tagged (bit 11) supported entries {[hex(i) for i in tagged]}, expected 0x0F2, the [Rn+] / [-Rn] and the index-prefix entries"
    starts = sorted((a, n) for n, a in sym.items())
    names = {a: n for n, a in sym.items()}
    got = []
    for ix in c23:
        r = [n for a, n in starts if a <= ix][-1]
        assert f(p[ix], "CPOL") == 0, f"condition-23 word {ix} ({r}) has inverted polarity"
        assert (_FU and r.startswith("ea0f") and r.endswith("_rb")) or r in ("ea0_rb", "ea1_rb", "ea0_idx_rb", "ea1_idx_rb", "movea_rb", "movea_c23_b", "movea_c23_rb", "movea_f1_rb", "jsr_rb", "sm_mvf1x_rb", "m32_md_ea0_rb", "m32_md_ea1_rb") or any(f(p[j], "NXT") == 3 and names.get(f(p[j], "JADDR"), "").startswith("mstub") for j in range(sym[r], ix)), \
            f"condition-23 word {ix} in {r} is not preceded by an operand() call"
        got.append((r, names.get(WIDE.get(ix, f(p[ix], "JADDR")))))       # M32-M1: a target above 4,095 is held in WIDE
    sm_rb = [] if (mut or {}).get("sm_mvf1x_norb") or (mut or {}).get("rp3_idx_anybase") else [("sm_mvf1x_rb", "trap_mode")]   # SM1: movea F1 indexed register-based base
    fu_ = [(r, t) for r, t in got if r.startswith("ea0f")]           # U12 fu: one per fused rb region (its targets are wide, resolved after this check)
    assert sorted(r for r, _ in fu_) == (["ea0f4_rb", "ea0f_d1_rb", "ea0f_f1_rb"] if _FU and not smc_test else []), f"fu: condition-23 words {fu_}"
    got = [x for x in got if x not in fu_]
    assert sorted(got) == sorted([("ea0_idx_rb", "trap_mode"), ("ea0_rb", "ea0_step"), ("ea1_idx_rb", "trap_mode"), ("ea1_rb", "ea1_step"), ("jmp", "jmp_ea"), ("jsr_normal", "jsr_pc"), ("jsr_rb", "trap_mode"), ("jsr_x", "jsr_xb"), ("movea", "movea_pcrel"),
                           ("movea_c23_rb", "trap_mode"), ("movea_f1", "movea_f1_pc"), ("movea_f1_idx", "movea_f1_idx_b"), ("movea_f1_rb", "movea_f1_idx"), ("movea_rb", "movea_c23")] + sm_rb
                           + ([("m32_md_ea0_rb", "m32_md_ea0_st")] if _MD and not smc_test else [])), f"condition-23 words {got}"


def check_ldpr(p, sym, dtab, fix, start, chk_start, end):
    """R2b builder self-assertions (plan sections 3, 9 #2, 9 #6): the regID predicate, isolation from the
    SMC [Rn] store path, the SBR file entry, and the dispatch-table flag."""
    from microasm import FIELDS
    f = lambda wd, k: (wd >> FIELDS[k][0]) & ((1 << FIELDS[k][1]) - 1)
    # (1) the regID predicate, from the emitted RCONST fields, exhaustively over q = 0..15
    add, msk = f(p[chk_start], "RCONST"), f(p[chk_start + 1], "RCONST")
    assert f(p[chk_start], "ALU_OP") == ALU["ADD"] and f(p[chk_start + 1], "ALU_OP") == ALU["AND"]
    assert f(p[chk_start - 1], "RCONST") == 15 and f(p[chk_start - 1], "ALU_OP") == ALU["AND"]
    for q in range(16):
        zero = (((q & 15) + add) & 0xFFFFFFFF & msk) == 0
        assert zero == (q in LDPR_IDS), f"LDPR regID predicate wrong at q={q}"
        # the quick byte actually seen by hardware is 0xE0|q: mreg = byte & 31 must equal q (the file entry)
        assert ((0xE0 | q) & 31) == q
    # (2) no FLAG_UPD, no bus/MAR/MDR traffic, no GPR write anywhere in the routine
    for i in range(start, end):
        assert f(p[i], "FLAG_UPD") == 0 and f(p[i], "BUS_OP") == 0, f"LDPR word {i}: flag update or bus op"
        assert f(p[i], "WR_DST") in (0, WR["TEMP"], WR["PRIV"]), f"LDPR word {i}: unexpected write target"
    privw = [i for i in range(start, end) if f(p[i], "WR_DST") == WR["PRIV"]]
    assert len(privw) == 1 and f(p[privw[0]], "WR_ASEL") == 3, "LDPR: exactly one privileged write, WR_ASEL = 3"
    # (3) isolation from the test-only [Rn] store path: no jump from the routine into dst / dst_reg / store code
    for i, name in fix:
        if start <= i < end:
            assert name in ("trap_priv", "trap_mode", "trap_regid", "disp", "ld_f2", "ld_s", "ld_i") or name.startswith("mstub"), \
                f"LDPR references {name}"
    # (4) dispatch: the privileged flag only on dtab[0x12]
    assert (dtab[0x12] >> 12) & 0x80 and (dtab[0x12] & 0xFFF) == sym["ldpr"], "dtab[0x12] = ldpr with the privileged flag"
    assert sorted(op for op, v in dtab.items() if (v >> 12) & 0x80) in ([0x12], [0x02, 0x12]), "only LDPR (and S3-C STPR) is privileged"


def check_movea(p, sym, dtab, mtab, fix, start, end, smc_test):
    """R3b builder self-assertions (plan sections 5, 6): the routine is the 9-word sketch, writes exactly one GPR with
    WR_ASEL = 1, has no FLAG_UPD, bus or privileged traffic, jumps only to the dispatch loop or the mode trap (never to the
    SMC [Rn] store path), and only dtab[0x40] is dispatched to it."""
    from microasm import FIELDS
    f = lambda wd, k: (wd >> FIELDS[k][0]) & ((1 << FIELDS[k][1]) - 1)
    if smc_test:
        assert "movea" not in sym and start == end, "smc_test: no MOVEA routine"
        assert all(v != sym.get("movea") for v in dtab.values())
        return
    assert end - start == 13, f"MOVEA routines (abs: 11 words, movea_pcrel: 2 words) are 13 words (is {end - start})"
    for i in range(start, end):
        assert f(p[i], "FLAG_UPD") == 0 and f(p[i], "BUS_OP") == 0, f"MOVEA word {i}: flag update or bus op"
        assert f(p[i], "WR_DST") in (0, WR["GPR"]), f"MOVEA word {i}: unexpected write target"
    gw = [i for i in range(start, end) if f(p[i], "WR_DST") == WR["GPR"]]
    pc0 = sym["movea_pcrel"]
    assert len(gw) == 2 and all(f(p[i], "WR_ASEL") == 1 for i in gw), "MOVEA: exactly two GPR writes (abs, pcrel), WR_ASEL = 1 (the format-byte register)"
    ga = [i for i in gw if i < pc0]
    gp = [i for i in gw if i >= pc0]
    assert len(ga) == 1 and len(gp) == 1, "MOVEA: one GPR write in each of the abs routine and movea_pcrel"
    assert f(p[ga[0]], "IMM_LD") == 1 and f(p[ga[0]], "IMM_OFS") == 1 and f(p[ga[0]], "IMM_SZ") == 2 and f(p[ga[0]], "CONSUME") == 5, \
        "MOVEA: the address is the 32-bit field at +3 (IMM_OFS 1, IMM_SZ 2), CONSUME 5"
    g = p[gp[0]]
    assert (f(g, "IMM_LD"), f(g, "IMM_OFS"), f(g, "IMM_SZ"), f(g, "CONSUME")) == (1, 1, 2, 5) and f(g, "ALU_OP") == ALU["ADD"], \
        "MOVEA pcrel: ipc + the 32-bit field at +3 (IMM_OFS 1, IMM_SZ 2, ADD), CONSUME 5"
    assert f(g, "ASEL") == A["PC"] and f(g, "BSEL") == A["IMM"] and f(g, "FLAG_UPD") == 0, "MOVEA pcrel: ASEL = PC (ipc), BSEL = IMM, no FLAG_UPD"
    assert sym["movea_pcrel"] == end - 2, "movea_pcrel is the last two words of the MOVEA block"
    for i, name in fix:
        if start <= i < end:
            assert name in ("trap_mode", "disp", "movea_pcrel", "movea_f1", "movea_rb", "movea_c23") or name.startswith("mstub"), f"MOVEA references {name}"
    assert [op for op, v in dtab.items() if (v & 0xFFF) == sym["movea"]] == [0x40, 0x42, 0x44], "only dtab[0x40 / 0x42 / 0x44] dispatch movea"
    assert (dtab[0x42] & 0xFFF) == sym["movea"] and (dtab[0x44] & 0xFFF) == sym["movea"], "B3: dtab[0x42] / dtab[0x44] = movea (size1 = half / word)"
    assert mtab[0x1F3] == sym["trap_mode"], "F3 with m = 1 stays trap_mode"


def self_check():
    """All 8 option combinations satisfy the assertions (plan section 11 note 5)."""
    for st in (False, True):
        for sm in (False, True):
            for rn in (False, True):
                build(st, sm, rn)

# ---- C1 slice 1 (research/c1-slice1, 2026-11-19): three switches of the P1.2 experimental builder, ported onto the release union. With C1_GEN unset
# this file builds the pinned release image byte for byte (pin rel). Only `var`, `dbcc` and `cv` exist here; P1.2's mul / div / addc / bit / sh are
# NOT ported. Each switch only replaces a branch to a trap, or adds a dispatch entry for an opcode that trapped.
# ---- fit/s32-dmap SN (SegaSonic integration, 2026-11-23): this file is research/v60-sonic-cpu1's builder (e9ca4da: S1 to S3-C, indexed JSR, MOVCFU)
# plus the release's HALT word (17ac6bc). As on the release, the switch set is selected ONLY by an explicit builder argument, recorded in the
# microcode pin's `args`: `--arith=mul,div` (the v0.1.0 image, byte for byte) or `--gen=<comma list>` (any subset of the ported switches). An
# ambient C1_GEN or MC_PACK_BUDGET makes the builder refuse; the pack search budget is the argument `--pack-budget=<n>`. The arguments are read
# here, at import, because the switch-derived constants below are module level; a tool that imports this file gets the release default (no switch).
import os as _c1os
import sys as _c1sys
if "C1_GEN" in _c1os.environ or "MC_PACK_BUDGET" in _c1os.environ:
    raise SystemExit("refusing: C1_GEN / MC_PACK_BUDGET is set in the environment; this builder takes --arith=mul,div or --gen=<list>, and --pack-budget=<n>")
ARITH_ARG = "--arith=mul,div"
GEN_PREFIX = "--gen="
BUDGET_PREFIX = "--pack-budget="
_C1GEN = set()
if __name__ == "__main__":
    for _a in _c1sys.argv[2:]:
        if _a.startswith("--arith"):
            if _a != ARITH_ARG:
                raise SystemExit(f"refusing: {_a!r}: the only arithmetic selector is {ARITH_ARG!r}")
            _C1GEN |= {"mul", "div"}
        elif _a.startswith(GEN_PREFIX):
            _C1GEN |= set(_a[len(GEN_PREFIX):].split(",")) - {""}
        elif _a.startswith(BUDGET_PREFIX):
            _c1os.environ["MC_PACK_BUDGET"] = str(int(_a[len(BUDGET_PREFIX):]))   # read by mc_pack.py in this process only
# ---- V60 completion stage S1 (research/v60-s1): `mul`, `div`, `addc` = P1.1 / P1.2's shared arithmetic routine g_mulg (multiply, divide, remainder,
# ADDC / SUBC in every operand form). P1.2's bit and shift families are NOT ported (S2).
# ---- V60 completion stage S2 (research/v60-s2): `bit` = SET1 / CLR1 / NOT1 on g_mulg (P1.2's bit core); `sh` = P1.2's generic shift / rotate path
# (every SHL / SHA / ROT form that trapped; ROTC in all three sizes, so ROTC.H; the ROT zero-count fix).
# ---- V60 completion stage S3-A (research/v60-s3): `am` = the nine missing addressing modes ([d32[Rn]], [d32[PC]], [abs], their indexed forms through the
# existing index-base lookup, d8 / d16 / d32[d8 / d16 / d32[PC]]) and MOVEA from [Rn+], [-Rn], dd32[Rn]. Only mode-table entries that trapped, one trap
# branch of the indirect lookup and one trap branch of MOVEA are retargeted: no word of a form that already executes changes.
# ---- V60 completion stage S3-B (research/v60-s3): integer forms, one switch per group: `rv` RVBIT; `sf` SETF with any condition source and the
# register-field form; `xc` XCH in the two-specifier format with a memory first operand; `pp` PUSH / POP with bank-1 memory operands; `gp` GETPSW to
# memory; `js` JSR to a double-displacement target; `up` UPDPSW in the single-specifier format. Each only retargets a trap branch or fills a trap entry.
assert _C1GEN <= {"var", "dbcc", "cv", "mul", "div", "addc", "bit", "sh", "am", "rv", "sf", "xc", "pp", "gp", "js", "up", "ld", "st", "jx", "mf", "bs", "cc", "a3", "fx", "sq", "fu", "ff", "fs", "dc", "bf", "bi", "sb", "mx", "jr", "tk", "cr",
                  "md", "ux", "cd", "mv", "ff2", "ff3"}, f"C1_GEN: not ported: {_C1GEN}"
# ---- Multi 32 gate M1 (research/m32-m1, experiments/M32-M1/m1-forms.md): three switches for the forms OutRunners executes that trapped; they belong
# to the Multi 32 profile (`--gen` without jx, bs, cc, plus these) and to no released argument set. Every one only fills a trapping dispatch entry or
# retargets a trap branch; with all three off this file builds every earlier image byte for byte (null-build proof in the record).
#   md  MOV.D (3F): 64-bit move, F1 / F2, register pairs Rn:Rn+1 and memory operands (autoincrement / decrement step 8, index scale 8)
#   ux  DIVUX with a register or memory divisor (F2 D=1) and DIVUX Rs, Rn (F2 D=0, register pair; a3's DIVX Rs, Rn frame, unsigned)
#   cd  MOVCD.B / .H with unequal lengths (MAME opMOVSTRD*: min(len1, len2) elements; R28 / R27 from each operand's own length)
_MD, _UX, _CD = ("md" in _C1GEN), ("ux" in _C1GEN), ("cd" in _C1GEN)
_MV = "mv" in _C1GEN   # lib/m32 (OutRunners, gate M2): MOVEA Format II with a tagged source (index / double displacement / stepped) via ea0
assert not _MV or "am" in _C1GEN, "mv relies on ea0's full tagged set (dd32, PC bases: am)"
assert not _UX or "a3" in _C1GEN, "ux reuses a3's DIVX Rs, Rn loop and exit (dsr_*)"
assert not _CD or "mf" in _C1GEN, "cd relies on mc_parse clearing T15 (mf)"
assert not _MD or "cv" in _C1GEN, "md uses the generic ea0 / ea1 readers"
_AM = "am" in _C1GEN
_S3B = {k: k in _C1GEN for k in ("rv", "sf", "xc", "pp", "gp", "js", "up")}
assert not any(_S3B.values()) or "cv" in _C1GEN, "S3-B groups use the cv store path"
# ---- V60 completion stage S3-C (research/v60-s3): privileged registers, microcode only (no RTL). `ld` = LDPR with any source operand and the register ID
# from any operand, IDs 0-9 and 15-28 (the existing #imm32 / #quick 2-5 path executes the same words as before: only its trap branches are retargeted);
# `st` = STPR (02) for IDs 0-9 and 15 by a compare chain (the privileged read address is a microcode constant). Reserved IDs 10-14, IDs above 28 and,
# for STPR, IDs 16-28 trap `regid`: a conservative policy, not established architecture (experiments/V60-S3C/README.md).
_S3C = {k: k in _C1GEN for k in ("ld", "st")}
_CC = "cc" in _C1GEN          # string compare CMPC.B / CMPC.H (58 / 5A, sub-opcode 0): experiments/V60-CC
_A3 = "a3" in _C1GEN          # Alien3: census 1 DIVUX with a #imm32 divisor (B6 F2 D=1, mode F4; alien3 0x40995 divux #0x64, R0); COIN ASSIGNMENTS DIVX Rs, Rn (A6 F2 D=0, 0x0A528C)
_BS = "bs" in _C1GEN          # bit-string moves MOVBSU / MOVBSD (5B, sub-opcodes 8 / 9): experiments/V60-BS
_MF = "mf" in _C1GEN          # SegaSonic CPU step 2: MOVCFU (.B / .H): MOVCU, then the rest of the destination filled with R26
_FX = "fx" in _C1GEN          # lib/fx (build profile fx only; never in the release arguments): SKPCD.H, SCHCU.H, CALL, RET #q in the forms the fx games execute: experiments/FX-profile
assert not _FX or ("cc" in _C1GEN and "mf" in _C1GEN), "fx extends the end of the string sub-opcode chain (mf, cc)"
_CR = _FX or "cr" in _C1GEN   # lib/ana, profile std2 (the std-family successor: Arabian Fight; 2026-12-18): CALL and RET #q ALONE, the fx group's two routines unchanged
                              # (cr without fx emits them at the same place in the program; with fx, cr changes nothing)
_SQ = "sq" in _C1GEN          # lib/u10 U12 step 1 (fx profile only, with the fx sequencer v2_core_fx SEQ_FX = 1; never in the release arguments):
                              # instruction-boundary sequencing: the dispatch word holds on decode-ready itself (no poll) and jumps to irq_entry
                              # (its JADDR) when an interrupt is pending (no per-routine stubs); `jmp("disp")` without side effects becomes the
                              # dispatch-on-exit form (NXT 1, CPOL 1, IMM_OFS 1). Images without `sq` are unchanged (null build).
assert not _SQ or "fx" in _C1GEN, "sq belongs to the fx profile"
_FU = "fu" in _C1GEN          # lib/u10 U12 step 2 (fx profile only; never in the release arguments): fused operand-1 paths. g_gen's F2 D=1 and F1
                              # sources read operand 1 inline (no `call src0` / `call ea0`, no empty returns), g_i1 calls a fused ea0; the stepped
                              # modes [Rn+] / [-Rn] are told apart by one shift and two XORs instead of chk_hi3 chains. All of it is placed after
                              # every other routine (labels ea0f*, branch-only: WIDE_LABELS), so no earlier word or label moves.
assert not _FU or "fx" in _C1GEN, "fu belongs to the fx profile"
_FF = "ff" in _C1GEN          # lib/u13 U13 (fx profile only, with v2_core_fx SEQ_FF = 1; never in the release arguments): fast forms. After compaction
                              # and packing, 8-word aligned template blocks are appended and the dispatch entries of the covered opcodes get
                              # {ffm[6:0], ffb[8:0]} in bits 39:24 (README section 16; v2_decode_fx). Without ff nothing changes (null build).
assert not _FF or {"fx", "sq", "fu"} <= _C1GEN, "ff belongs to the fx profile and needs sq and fu"
_FS = "fs" in _C1GEN          # lib/u13 U13 stage 2c (README 16.10): fast forms of the one-operand short format (INC / DEC / TEST, routine g_i1; v2_decode_fx
                              # key 1 = opcode >= 0xC0: mode byte = byte 1, modm = opcode bit 0). Appended after every ff word; without fs nothing changes.
assert not _FS or "ff" in _C1GEN, "fs extends ff"
_DC = "dc" in _C1GEN          # lib/ana (v0.5.0 analog profile `ana` only; never in the release arguments): ADDDC / SUBDC (59, sub-opcodes 0 / 1, format
                              # VIIc) on the datapath's BCD unit (experiments/ANA-profile). The routine is placed after every other routine (labels dcx*,
                              # branch-only: WIDE_LABELS); its dispatch stub dc_stub follows the fx stubs. Images without `dc` are unchanged (null build).
assert not _DC or "fx" in _C1GEN, "dc belongs to the ana profile (fx base)"
_BF = "bf" in _C1GEN          # lib/ana: EXTBFS / EXTBFZ (5D, sub-opcodes 8 / 9, format VIIb) with the bit operand [Rn](Rx) (the driving sets' census form),
                              # placed as dc (routine bfx* after every other routine, stub bf_stub after dc_stub, 0x5D's interrupt stub allocated last).
assert not _BF or "fx" in _C1GEN, "bf belongs to the ana profile (fx base)"
_BI = "bi" in _C1GEN          # lib/ana: INSBFR (5D, sub-opcode 0x18, format VIIc) into the bit operand [Rn](Rx): reached from bfx's sub-opcode check
assert not _BI or "bf" in _C1GEN, "bi extends bf (the 5D routine)"
_SB = "sb" in _C1GEN          # lib/ana: SCH0BSU (5B, sub-opcode 0, format VIIb) on the bit operand [Rn](Rx): 0x5B dispatches to sb_stub, which sends every
                              # other sub-opcode to movbs (bs) unchanged
assert not _SB or {"fx", "bs"} <= _C1GEN, "sb belongs to the ana profile and shares 0x5B with bs"
_MX = "mx" in _C1GEN          # lib/ana: MULX / MULUX (86 / 96, format II) into a register pair: stubs mx_stub / mux_stub after sb_stub, routines
                              # mlx / mlux after every other routine (branch-only labels, WIDE_LABELS); memory (quad-word) destinations and F1 trap `mode`
assert not _MX or "fx" in _C1GEN, "mx belongs to the ana profile (fx base)"
_JR = "jr" in _C1GEN          # lib/ana: JSR [Rn+] (E9, modm 1, autoincrement): jsr_x's first mode check goes to jrx (after every other routine) instead of jsr_dd;
                              # jrx sends every other group on to jsr_dd unchanged
assert not _JR or {"fx", "js"} <= _C1GEN, "jr belongs to the ana profile and extends jsr_x's js path"
_TK = "tk" in _C1GEN          # lib/ana: task switching (Slip Stream): CHLVL (4B), STTASK (FC / FD), LDTASK (01), and ONE general stack-bank switch (tk_bksw)
                              # used by them, by RETIS (every bank change; without tk only "no change" and ISP -> L0SP) and by the IRQ entry (without tk, IS 0
                              # with EL != 0 traps `mode`; tk also clears EL on entry from IS 1). Three hook words after every other routine (branch-only
                              # labels tk_hook*, WIDE_LABELS); the routines are appended after packing (before ff) and the hooks retargeted, so the
                              # 4,096-word limit of the compacted, unpacked program is not touched; every image without tk is unchanged (null build)
assert not _TK or {"fx", "ld", "st"} <= _C1GEN, "tk belongs to the ana profile and reads the slots through st_tree"
_FF2 = "ff2" in _C1GEN        # lib/m32 U15 (the U13 fast-form method extended; enabled in the m32 profile only, profile-neutral content): fast forms of
                              # MULU.W (95) and SHA.W (BD) with register operands (slots 0 / 1) and MOVS.HW (1C) with a D = 1 memory source (slots 3-6),
                              # and a general entry for BD (ff2_sha_g: g_sha's checks, then a short #imm8 path). Appended after every ff / fs word;
                              # without ff2 nothing changes (null build). experiments/M32-profile/README.md, "ff2".
assert not _FF2 or {"ff", "fs", "sh"} <= _C1GEN, "ff2 extends ff / fs and uses the sh group's generic shift paths"
_FF3 = "ff3" in _C1GEN        # lib/m32 U16 (approved by the primary 2026-12-18; m32 only, profile-neutral content): fast forms of MOV.B / .H / .W (09 / 1B /
                              # 2D) with a MEMORY DESTINATION (F2 D = 0: [Rn], [Rn+], [-Rn], d8 / d16[Rn]). They need the ST decoder (41-bit dispatch
                              # entries: experiments/M32-profile/m32_derive.py DEC / CFX): ffst = bit 40, the store slots in the block after ffb's.
                              # Appended after every ff / fs / ff2 word; without ff3 nothing changes (null build). M32-profile/README.md, "ff3".
assert not _FF3 or {"ff", "fs"} <= _C1GEN, "ff3 extends ff (FF_MEM, the MOV templates)"
_JX = "jx" in _C1GEN          # SegaSonic CPU step 1: JSR with an index prefix on any direct base (register-based, d8 / d16[PC], /abs)
assert not any(_S3C.values()) or "cv" in _C1GEN, "S3-C uses the generic operand readers and the cv store path"
LDPR_INVALID = 0xE0007C00                 # bit n set: register ID n is reserved (10-14) or invalid (29-31)
STPR_IDS = (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 15)
_S1 = bool(_C1GEN & {"mul", "div", "addc", "bit"})
_SH = "sh" in _C1GEN                                    # P1.2: the missing shift / rotate forms fall through to the generic path (sg_*)
_CV = "cv" in _C1GEN                                    # P1.2: the missing MOVS / MOVT forms



def build(smc_test=False, smc_merged=False, reset_native=False, mut=None):
    """mut: TEST-ONLY in-memory LDPR mutants (m1_r2b_mutants.py); None (the default) builds the production image."""
    global _NO_CHECKS
    mut = mut or {}
    _NO_CHECKS = bool(mut.get("mv_no_checks"))
    p, sym, fix = [], {}, []

    def at(name):
        assert name not in sym, f"duplicate microcode label {name}"   # U1 merge: a second definition used to win silently
        sym[name] = len(p)

    def w(**f):
        f.setdefault("SIZE_SEL", 2)                     # word
        f.setdefault("BE_MODE", 1)                      # all four byte lanes
        p.append(word(**f))

    SQ_UNSAFE = ("WR_DST", "FLAG_UPD", "REDIRECT", "BUS_OP", "MAR_LD", "MD_START", "IRQ_ACK", "CONSUME", "IMM_LD", "IMM_OFS", "DEC_EA", "MODM_SEL")

    def jmp(name, **f):                                 # jump to a symbol (fixed up later)
        fix.append((len(p), name))
        if _SQ and name == "disp" and not smc_test and not any(f.get(k) for k in SQ_UNSAFE):
            p.append(word(NXT=1, CPOL=1, IMM_OFS=1, **f))   # U12 sq: dispatch-on-exit (v2_core_fx dispatches here when the pipeline is quiet)
            return
        p.append(word(NXT=1, **f))

    def br(c, name, pol=0):                             # conditional jump on ucond c
        fix.append((len(p), name))
        p.append(word(NXT=2, CPOL=pol, **cond(c)))

    def call(name, **f):
        fix.append((len(p), name))
        p.append(word(NXT=3, **f))

    def poll(ofs, msel):                                # wait for decode-ready
        here = len(p)
        if here < 4096:
            p.append(word(NXT=2, CPOL=1, JADDR=here, IMM_OFS=ofs, MODM_SEL=msel, **cond(C_READY)))
        else:                                           # A3 (wide pre-compaction addresses): the self-loop through the fix-up list
            fix.append((here, here))
            p.append(word(NXT=2, CPOL=1, IMM_OFS=ofs, MODM_SEL=msel, **cond(C_READY)))

    def operand(msel):                                  # look up the specifier at the head
        poll(0, msel)
        call(f"mstub{msel}", IMM_OFS=0, MODM_SEL=msel)

    # ---- reset: redirect the queue to 0, then decode ----
    # reset_native (S0, real GA2 code): no redirect; decode from the fetch
    # queue's own reset address 0xFFFFFFF0, the V60 reset PC
    at("reset")
    if not reset_native:
        w(ASEL=A["CONST"], RCONST=0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], REDIRECT=1)
        p.extend([word()] * 3)                          # the redirect takes effect in E3
    # ---- opcode dispatch ----
    at("disp")
    if _SQ and not smc_test:                            # U12 sq: the dispatch word holds on decode-ready itself; JADDR = the interrupt entry
        fix.append((len(p), "irq_entry"))
        p.append(word(NXT=5, IMM_OFS=1))
    else:
        poll(1, MS_ZERO)
        p.append(word(NXT=5, IMM_OFS=1))

    # ---- mode-dispatch stubs and the common mode routine ----
    for msel in (MS_B6, MS_B5, MS_OP0):
        at(f"mstub{msel}")
        p.append(word(NXT=6, IMM_OFS=0, MODM_SEL=msel))
    at("mret")
    p.append(word(NXT=4))

    # ---- HALT, NOP ----
    # HALT (research/v60-halt, RO2 hardware P081935 U005): wait while no eligible interrupt is pending (ucond 10 = irq_pending: the IRQ line with
    # PSW.IE set, or NMI), then fall through into NOP: consume the 1-byte HALT and dispatch the next instruction, whose dispatch stub takes the
    # interrupt with ipc = HALT + 1 (upstream s32_v60 S_HALT: wake on NMI or IRQ & IE, resume at PC + 1, the interrupt is taken before it executes).
    # Without an eligible interrupt this word loops on itself (a conditional self-branch, not a trap).
    at("halt")
    p.append(word(NXT=2, CPOL=1, JADDR=sym["halt"], **cond(10)))
    at("nop")
    p.append(word(CONSUME=1))
    jmp("disp")
    if _MD and not smc_test:                             # md: MOV.D's dispatch target below 4,096 (the routine itself is placed last: WIDE_LABELS m32_)
        at("g_movd")
        jmp("m32_md")

    # ---- MOV.W ----
    at("movw")
    p.append(word(CONSUME=2))                            # opcode + format byte
    br(C_F1, "movw_f1")
    br(C_D, "movw_d1")
    # F2 D=0: R[ifl[4:0]] -> destination specifier
    w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)
    operand(MS_B6)
    jmp("dst")
    at("movw_d1")                                       # F2 D=1: source specifier -> R[ifl[4:0]]
    operand(MS_B6)
    br(C_REGDIR, "src_reg_to_fld")
    br(C_QUICK, "src_quick_to_fld")
    br(C_IMM, "trap_mode", pol=1)                       # R1b guard: /abs (neither register nor #q nor #imm) is not a value
    if mut.get("pc_third_c23"):                         # TEST-ONLY mutant: a third condition-23 consumer
        br(C_TAG, "trap_mode")
    w(IMM_LD=1, IMM_OFS=1, IMM_SZ=2, CONSUME=5, ASEL=A["IMM"], ALU_OP=ALU["PASSA"],
      RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=1)  # #imm32
    jmp("disp")
    at("src_reg_to_fld")
    w(RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"],
      WR_DST=WR["GPR"], WR_ASEL=1, CONSUME=1)
    jmp("disp")
    at("src_quick_to_fld")
    w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, CONSUME=1, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=15,
      ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=1)
    jmp("disp")
    at("movw_f1")                                       # F1: source -> T0 -> destination
    operand(MS_B6)
    br(C_REGDIR, "src_reg_to_t0")
    br(C_QUICK, "src_quick_to_t0")
    br(C_IMM, "trap_mode", pol=1)                       # R1b guard (as movw_d1)
    w(IMM_LD=1, IMM_OFS=1, IMM_SZ=2, CONSUME=5, ASEL=A["IMM"], ALU_OP=ALU["PASSA"],
      RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)
    jmp("f1_dst")
    at("src_reg_to_t0")
    w(RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"],
      WR_DST=WR["TEMP"], TADDR=T0, CONSUME=1)
    jmp("f1_dst")
    at("src_quick_to_t0")
    w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, CONSUME=1, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=15,
      ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)
    at("f1_dst")
    operand(MS_B5)
    # destination: T0 -> the specifier (register direct only; immediates trap)
    at("dst")
    br(C_REGDIR, "dst_reg")
    if smc_test:                                        # TEST-ONLY: [Rn] word store
        br(C_IMM, "trap_immdest")
        w(RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"], CONSUME=1)
        w(TADDR=T0, ASEL=A["RT"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"])
        p.extend([word()] * 3)
        if smc_merged:
            jmp("disp", BUS_OP=2, BUS_SIZE=3)           # store and jump to decode in one word
        else:
            p.append(word(BUS_OP=2, BUS_SIZE=3))        # the last word: then straight to decode
            jmp("disp")
    br(C_IMM, "trap_immdest")                           # R1b: an immediate destination ...
    jmp("trap_mode")                                    # ... else (/abs, memory modes) trap_mode
    at("dst_reg")
    w(TADDR=T0, ASEL=A["RT"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"],
      WR_DST=WR["GPR"], WR_ASEL=3, CONSUME=1)
    jmp("disp")

    # ---- M1.2: ADD.W / SUB.W / CMP.W / AND.W ----
    for n, (opc, aop, writes, fmask) in ALU_OPS.items():
        def exe(dst_sel, **f):                          # the execute word: b (B bus) op a (A bus) -> operand 2
            w(ALU_OP=aop, RES_SEL=RES["ALU"], FLAG_UPD=fmask,
              **({"WR_DST": WR["GPR"], "WR_ASEL": dst_sel} if writes else {}), **f)
        quick_mask = dict(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, CONSUME=1, ASEL=A["IMM"], BSEL=A["CONST"],
                          RCONST=15, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])     # no write: bypassed
        at(n)
        p.append(word(CONSUME=2))                        # opcode + format byte
        br(C_F1, f"{n}_f1")
        br(C_D, f"{n}_d1")
        # F2 D=0: a = R[ifl[4:0]] -> T0; b = the destination specifier
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)
        operand(MS_B6)
        jmp(f"{n}_dst")
        at(f"{n}_d1")                                   # F2 D=1: a = the source specifier, b = R[ifl[4:0]]
        operand(MS_B6)
        br(C_REGDIR, f"{n}_d1_reg")
        br(C_QUICK, f"{n}_d1_quick")
        br(C_IMM, "trap_mode", pol=1)                   # R1b guard (value source)
        exe(1, IMM_LD=1, IMM_OFS=1, IMM_SZ=2, CONSUME=5, ASEL=A["IMM"], BSEL=A["RB"], RB_SEL=1)
        jmp("disp")
        at(f"{n}_d1_reg")
        exe(1, RA_SEL=3, ASEL=A["RA"], RB_SEL=1, BSEL=A["RB"], CONSUME=1)
        jmp("disp")
        at(f"{n}_d1_quick")
        w(**quick_mask)
        exe(1, ASEL=A["RES"], FWD_EN=1, RB_SEL=1, BSEL=A["RB"])
        jmp("disp")
        at(f"{n}_f1")                                   # F1: a = source -> T0; b = destination
        operand(MS_B6)
        br(C_REGDIR, f"{n}_f1_reg")
        br(C_QUICK, f"{n}_f1_quick")
        br(C_IMM, "trap_mode", pol=1)                   # R1b guard (value source)
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=2, CONSUME=5, ASEL=A["IMM"], ALU_OP=ALU["PASSA"],
          RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)
        jmp(f"{n}_f1_dst")
        at(f"{n}_f1_reg")
        w(RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"],
          WR_DST=WR["TEMP"], TADDR=T0, CONSUME=1)
        jmp(f"{n}_f1_dst")
        at(f"{n}_f1_quick")
        w(**dict(quick_mask, WR_DST=WR["TEMP"], TADDR=T0))
        at(f"{n}_f1_dst")
        operand(MS_B5)
        at(f"{n}_dst")                                  # b = operand 2 (T0 holds a)
        br(C_REGDIR, f"{n}_dst_reg")
        if writes:
            br(C_IMM, "trap_immdest")                   # immediate destination: the references disagree
            jmp("trap_mode")                            # R1b: anything else (/abs) is a mode trap
        else:                                           # CMP: an immediate operand 2 is a value
            br(C_QUICK, f"{n}_dst_quick")
            br(C_IMM, "trap_mode", pol=1)               # R1b guard (value operand 2)
            exe(0, TADDR=T0, ASEL=A["RT"], IMM_LD=1, IMM_OFS=1, IMM_SZ=2, CONSUME=5, BSEL=A["IMM"])
            jmp("disp")
            at(f"{n}_dst_quick")
            w(**quick_mask)
            exe(0, TADDR=T0, ASEL=A["RT"], BSEL=A["RES"], FWD_EN=1)
            jmp("disp")
        at(f"{n}_dst_reg")
        exe(3, TADDR=T0, ASEL=A["RT"], RB_SEL=3, BSEL=A["RB"], CONSUME=1)
        jmp("disp")

    # ---- M1.2: GETPSW (0xF7, modm 1 = opcode bit 0) to a register ----
    at("getpsw")
    p.append(word(CONSUME=1))                            # opcode; the specifier is byte 1
    operand(MS_OP0)
    br(C_REGDIR, "getpsw_reg")
    br(C_IMM, "trap_immdest")                           # an immediate destination
    jmp("gp_mem" if _S3B["gp"] and not smc_test else "trap_mode")   # R1b: anything else is a mode trap; S3-B gp: a memory destination
    at("getpsw_reg")
    w(ASEL=A["PSW"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=3, CONSUME=1)
    jmp("disp")

    # ---- R1b: JMP /abs (D6 F3 a0 a1 a2 a3): PC <- the little-endian word at start + 2 ----
    # Production tables only (variant isolation, plan section 10 #1): with smc_test the routine is not
    # emitted, dtab[0xD6] stays trap and mtab[0x0F3] stays trap_mode. Register direct and immediates
    # trap_mode (the C_REGDIR guard is defensive: only D7 could reach it and D7 is not dispatched).
    if not smc_test:
        at("jmp")
        p.append(word(CONSUME=1))                        # opcode; the specifier is byte 0 of the window
        if mut.get("pc_jmp_guard_early"):                # TEST-ONLY mutant: the guard BEFORE the lookup reads the previous instruction's descriptor
            br(mut.get("pc_jmp_cond", C_TAG), "trap_mode", pol=mut.get("pc_jmp_pol", 0))
        operand(MS_OP0)
        br(C_REGDIR, "trap_mode")
        br(C_IMM, "trap_mode")
        br(22, "jmp_ea")                                 # B3: register-based memory (d[Rn], [Rn], dd[Rn], indexed, ...): the target is the effective address (ea0)
        if not mut.get("pc_no_jmp_guard") and not mut.get("pc_jmp_guard_early"):
            br(mut.get("pc_jmp_cond", C_TAG), "jmp_ea", pol=mut.get("pc_jmp_pol", 0))      # B3: jmp d32[PC] likewise (was a mode trap after R4b)
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=2, CONSUME=5, ASEL=A["IMM"], ALU_OP=ALU["PASSA"],
          RES_SEL=RES["ALU"], REDIRECT=1)
        p.extend([word()] * 3)                          # the redirect takes effect in E3
        jmp("disp")

    if not smc_test:
        at("jmp_ea")
        call("ea0")
        p.extend([word()] * 3)
        w(ASEL=A["MAR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], REDIRECT=1)
        p.extend([word()] * 3)
        jmp("disp")

    # ---- BR8: ipc + sign-extended disp8 ----
    # The word consumes the instruction's two bytes, as every instruction
    # does, so by E1 the fetch head has moved past them: the PC source must be
    # the instruction-start PC (ipc), not the head (the redirect then
    # discards the queue anyway).
    at("br8")
    w(IMM_LD=1, IMM_OFS=1, IMM_SZ=0, IMM_SX=1, ASEL=A["PC"], BSEL=A["IMM"],
      ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], REDIRECT=1, CONSUME=2)
    p.extend([word()] * 3)                              # the redirect takes effect in E3
    jmp("disp")

    # ---- traps ----
    for t in ("trap", "trap_mode", "trap_immdest"):
        at(t)
        p.append(word(NXT=1, JADDR=sym[t]))

    # R2b: the new trap kinds and the LDPR routine are appended after every existing word, so no existing
    # control-store address (and no existing dispatch / mode table entry except dtab[0x12]) moves
    for t in ("trap_priv", "trap_regid"):
        at(t)
        p.append(word(NXT=1, JADDR=sym[t]))

    # ---- R2b: LDPR #imm32, #q (0x12; format II; plan docs/r2-ldpr-plan.md section 3) ----
    # PrivilegedRegister(q) <- the 32-bit immediate, q in {2, 3, 4, 5} (L1SP, L2SP, L3SP, SBR); flags and every
    # other register unchanged. Present in every build (production and --smc-test): it does not touch the
    # test-only [Rn] store path (self-checked below). `mut` knobs are TEST-ONLY mutants (never set by default).
    at("ldpr")
    ldpr_start = len(p)
    if not mut.get("no_priv_check"):
        br(C_PRIV, "trap_priv")                          # privileged instruction at EL != 0 (dtab privileged flag)
    _ld = _S3C["ld"] and not smc_test                    # S3-C ld: the four trap branches below lead to the general forms; no word is added or removed here
    if not mut.get("no_f1_guard"):
        br(C_F1, "ld_f2" if _ld else "trap_mode", pol=1)   # format I encodings (byte 1 bit 7 = 0): out of scope; S3-C: the register-field format
    p.append(word(CONSUME=2))                            # opcode + format byte
    operand(MS_B6)
    if not mut.get("no_src_imm_guard"):
        br(C_IMM, "ld_s" if _ld else "trap_mode", pol=1)   # the source must be an immediate ...; S3-C: any source
    if not mut.get("no_src_quick_guard"):
        br(C_QUICK, "ld_s" if _ld else "trap_mode")      # ... and not #q (OI-3: MAME history-dependent); S3-C: the quick value
    w(IMM_LD=1, IMM_OFS=mut.get("imm_ofs", 1), IMM_SZ=mut.get("imm_sz", 2), CONSUME=mut.get("imm_consume", 5),
      ASEL=A["IMM"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0,
      **({"FLAG_UPD": mut["flag_upd_imm"]} if "flag_upd_imm" in mut else {}))
    operand(MS_B5)
    if not mut.get("no_regid_quick_guard"):
        br(C_QUICK, "ld_i" if _ld else "trap_mode", pol=1)   # the register ID must be #q (OI-5: register / memory regID); S3-C: any ID operand
    # regID check: res = ((q & 15) + 30) & 28 is zero exactly for q = 2..5; result-only ALU words, chained
    # through the result bypass (no temp, no FLAG_UPD)
    w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=15,
      ALU_OP=ALU["AND"], RES_SEL=RES["ALU"],
      **({"FLAG_UPD": mut["flag_upd_q"]} if "flag_upd_q" in mut else {}))
    ldpr_chk_start = len(p)
    w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=mut.get("id_add", LDPR_ADD), ALU_OP=ALU["ADD"],
      RES_SEL=RES["ALU"], **({"FLAG_UPD": mut["flag_upd_add"]} if "flag_upd_add" in mut else {}))
    w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=mut.get("id_mask", LDPR_MASK), ALU_OP=ALU["AND"],
      RES_SEL=RES["ALU"], **({"FLAG_UPD": mut["flag_upd_and"]} if "flag_upd_and" in mut else {}))
    p.extend([word()] * 2)                               # res_q is registered: the branch issues 3 words after the result word
    if not mut.get("no_id_check"):
        br(C_ZERO, "ld_i" if _ld else "trap_regid", pol=1)   # nonzero: not one of the IDs 2..5; S3-C: the general ID check
    w(TADDR=T0, ASEL=A["RT"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=mut.get("wr_dst", WR["PRIV"]),
      WR_ASEL=mut.get("wr_asel", 3), RCONST=mut.get("wr_rconst", 0),
      CONSUME=mut.get("final_consume", 1),               # the #q byte
      **({"FLAG_UPD": mut["flag_upd_wr"]} if "flag_upd_wr" in mut else {}))
    jmp("disp")
    ldpr_end = len(p)

    # ---- R3b: MOVEA.B /abs, Rn (0x40; Format I [manual naming], V2 F2, d = 1; plan docs/r3-movea-plan.md section 5) ----
    # Rn <- the 32-bit EFFECTIVE ADDRESS of the /abs source (not the contents at that address): the full word, no sign or
    # zero extension, no byte masking; no memory access; flags and every other register unchanged; length 7.
    # Production tables only (variant isolation, as JMP): in --smc-test builds the routine is not emitted and
    # dtab[0x40] stays trap, because [Rn] there is a descriptor that is neither register nor immediate. Guards (all
    # trap `mode`): Format II (V2 C_F1 set), d = 0 (C_D clear), source Rn (C_REGDIR), source #q / #imm (C_IMM).
    # `mut` mv_* knobs are TEST-ONLY mutants (m1_r3b_mutants.py); never set by default.
    movea_start = len(p)
    if not smc_test or mut.get("mv_smc_dispatch"):
        at("movea")
        p.append(word(CONSUME=mut.get("mv_fmt_consume", 2)))     # opcode + format byte
        if not mut.get("mv_no_f1_guard"):
            br(C_F1, "movea_f1")                                 # Format II (byte 1 bit 7 set): B1, only with a [-Rn] destination (else trap `mode` there)
        if not mut.get("mv_no_d_guard"):
            br(C_D, "trap_mode", pol=1)                          # d = 0: the register is operand 1 (illegal source)
        operand(MS_B6)
        if not mut.get("mv_no_regdir_guard"):
            br(C_REGDIR, "trap_mode")                            # source Rn
        if not mut.get("mv_no_imm_guard"):
            br(C_IMM, "trap_mode")                               # source #q / #imm
        br(22, "movea_rb")                                       # B2: register-based memory (d[Rn], [Rn], [Rn+], [-Rn]; descriptor bit 4) -> movea_rb (DEC_EA)
        if not mut.get("pc_no_branch"):
            br(mut.get("pc_cond", C_TAG), "movea_pcrel", pol=mut.get("pc_pol", 0))   # R4b: the tagged descriptor (disp32[PC]) -> the PC-relative word
        imm = dict(IMM_LD=1, IMM_OFS=mut.get("mv_imm_ofs", 1), IMM_SZ=mut.get("mv_imm_sz", 2),
                   CONSUME=mut.get("mv_consume", 5), ASEL=A["IMM"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        if mut.get("mv_imm_sx"):
            imm["IMM_SX"] = 1
        if mut.get("mv_mask8"):
            imm.update(ALU_OP=ALU["ZEXT"], SIZE_SEL=3, RCONST=0)   # result zero-extended from a byte (size = RCONST[1:0] = 0)
        wr = dict(WR_DST=mut.get("mv_wr_dst", WR["GPR"]), WR_ASEL=mut.get("mv_wr_asel", 1))
        if mut.get("mv_wr_asel") == 0:
            wr["RCONST"] = mut.get("mv_rconst", 0)
        if "mv_flag_upd" in mut:
            wr["FLAG_UPD"] = mut["mv_flag_upd"]
        if mut.get("mv_nowrite"):                                # the value goes to a temp: no GPR write
            w(**dict(imm, WR_DST=WR["TEMP"], TADDR=T0))
        elif mut.get("mv_dup"):                                  # the same GPR write twice
            w(**dict(imm, WR_DST=WR["TEMP"], TADDR=T0))
            p.extend([word()] * 3)
            wd = word(SIZE_SEL=2, BE_MODE=1, TADDR=T0, ASEL=A["RT"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], **wr)
            p.extend([wd, wd])
        elif mut.get("mv_transient"):                            # a constant, then the address: two GPR events
            w(ASEL=A["CONST"], RCONST=7, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=1)
            w(**dict(imm, **wr))
        elif mut.get("mv_value_read"):                           # the v60_ref defect: load the byte AT the address
            w(**dict(imm, WR_DST=WR["MAR"]))
            w(BUS_OP=1, BUS_SIZE=1)
            p.extend([word()] * 4)
            w(ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], **wr)
        else:
            w(**dict(imm, **wr))                                 # the address, no flag update
        if not mut.get("mv_no_disp_jmp"):
            jmp("disp")
        # ---- R4b: MOVEA.B disp32[PC], Rn (Format I d = 1; plan docs/r4-movea-pcrel-plan.md section 5.4) ----
        # Rn <- ipc + disp32 (ipc = the address of the instruction's FIRST byte, as BR8 uses it): one execute word, no flag update, no bus.
        # `pc_*` knobs are TEST-ONLY mutants (m1_r4b_mutants.py); never set by default.
        if not mut.get("pc_no_pcrel"):
            at("movea_pcrel")
            pcimm = dict(IMM_LD=1, IMM_OFS=mut.get("pc_imm_ofs", 1), IMM_SZ=mut.get("pc_imm_sz", 2), ASEL=A["PC"], BSEL=A["IMM"],
                         ALU_OP=ALU["SUB"] if mut.get("pc_sub") else ALU["ADD"], RES_SEL=RES["ALU"])
            if mut.get("pc_swap"):
                pcimm.update(ASEL=A["IMM"], BSEL=A["PC"])
            if mut.get("pc_base0"):
                pcimm.update(ASEL=A["ZERO"])
            if mut.get("pc_imm_sx"):
                pcimm["IMM_SX"] = 1
            pcwr = dict(WR_DST=mut.get("pc_wr_dst", WR["GPR"]), WR_ASEL=mut.get("pc_wr_asel", 1))
            if mut.get("pc_wr_asel") == 0:
                pcwr["RCONST"] = mut.get("pc_rconst", 0)
            if "pc_flag_upd" in mut:
                pcwr["FLAG_UPD"] = mut["pc_flag_upd"]
            pcc = mut.get("pc_consume", 5)
            if mut.get("pc_addk"):                                   # wrong base: start + k (the sum, then + k through the result bypass)
                w(**pcimm)
                w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=mut["pc_addk"], ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], CONSUME=pcc, **pcwr)
            elif mut.get("pc_mask"):                                 # result zero-extended from 8 / 16 bits
                w(**pcimm)
                w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["ZEXT"], SIZE_SEL=3, RCONST={8: 0, 16: 1}[mut["pc_mask"]], RES_SEL=RES["ALU"], CONSUME=pcc, **pcwr)
            elif mut.get("pc_nowrite"):
                w(**dict(pcimm, CONSUME=pcc, WR_DST=WR["TEMP"], TADDR=T0))
            elif mut.get("pc_dup"):
                w(**dict(pcimm, WR_DST=WR["TEMP"], TADDR=T0))
                p.extend([word()] * 3)
                wd = word(SIZE_SEL=2, BE_MODE=1, TADDR=T0, ASEL=A["RT"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], CONSUME=pcc, **pcwr)
                p.extend([wd, wd])
            elif mut.get("pc_transient"):
                w(ASEL=A["CONST"], RCONST=7, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=1)
                w(**dict(pcimm, CONSUME=pcc, **pcwr))
            elif mut.get("pc_value_read"):                           # the v60_ref defect: load the byte AT the address
                w(**dict(pcimm, WR_DST=WR["MAR"]))
                w(BUS_OP=1, BUS_SIZE=1)
                p.extend([word()] * 4)
                w(ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], CONSUME=pcc, **pcwr)
            elif mut.get("pc_dummy_read"):                           # an extra bus READ of the target whose result is discarded
                w(**dict(pcimm, WR_DST=WR["MAR"]))
                w(BUS_OP=1, BUS_SIZE=1)
                p.extend([word()] * 4)
                w(**dict(pcimm, CONSUME=pcc, **pcwr))
            elif mut.get("pc_dummy_store"):                          # an extra bus WRITE (a store of a constant to the target)
                w(**dict(pcimm, WR_DST=WR["MAR"]))
                w(ASEL=A["CONST"], RCONST=5, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"])
                p.extend([word()] * 3)
                w(BUS_OP=2, BUS_SIZE=3)
                w(**dict(pcimm, CONSUME=pcc, **pcwr))
            else:
                w(**dict(pcimm, CONSUME=pcc, **pcwr))                # the address ipc + disp32, no flag update
            if not mut.get("pc_no_disp_jmp"):
                jmp("disp")
            if mut.get("pc_dec_ea_word"):                            # TEST-ONLY: a word that would make the 0x88C base/size/step bits live
                p.append(word(DEC_EA=1))
    movea_end = len(p)

    # ====================================================================================================================
    # B1 (CPU batch 1: the ladder forms after R4; production builds only; docs/ga2-bringup-roadmap.md). Exploratory standard: the S0
    # lock-step against upstream is the check; no per-form plan. Operand modes added: [Rn+] (bank 1, 0x80|r) and [-Rn] (bank 1, 0xA0|r),
    # descriptors 0x210 / 0x410 (bit 4 is the TEMPORARY "register-based memory mode" tag: it is read only by ucond 22, and nothing here
    # uses DEC_EA, an AGU field or CONSUME 9-11, so the descriptor's other bits stay dead). The mode routine is the common RETURN word.
    # ====================================================================================================================
    if not smc_test:
        def chk_hi3(ofs, grp, target, pad0=None, sh=5):
            """trap `target` unless (the byte at window offset ofs) >> 5 == grp (the mode byte's top three bits / DBcc's sub-opcode).
            R-post1: pad0 = fields for the first of the two wait words (a temp write that costs no cycle; its result is not tested)."""
            w(IMM_LD=1, IMM_OFS=ofs, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=sh, SH_OP=6, RES_SEL=RES["SHIFT"])   # R-post3: sh = 6 tests the top two bits
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=grp, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
            if pad0:
                w(**pad0)
                p.append(word())
            else:
                p.extend([word()] * 2)                   # res_q is registered: the branch issues 3 words after the result word
            br(C_ZERO, target, pol=1)

        # R-post1: the `mdd` flag T15 also marks an index-prefix BASE lookup (ea0 / ea1 indexed, movea indexed), set and cleared inside existing
        # wait words (no added cycle), so that a bank-0 [d16[Rn]] base returns from `mdd` (its descriptor has bit 0: routed by the REGDIR branch
        # that no bank-0 entry took before) while [d8[Rn]] / [d32[Rn]] bases (descriptor bit 1) still trap `mode`.
        T15_SET = dict(ASEL=A["CONST"], RCONST=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=15)
        T15_CLR = dict(ASEL=A["ZERO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=15)

        def reg_to_temp(t):                              # T[t] <- R[mode-byte register]
            w(RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=t)

        def mar_from_temp(t):
            w(TADDR=t, ASEL=A["RT"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"])

        def mdr_from_temp(t):
            w(TADDR=t, ASEL=A["RT"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"])

        def bus(op, size):                               # one bus word; the pipeline then waits for the access (data_busy)
            p.append(word(BUS_OP=op, BUS_SIZE=size))

        def mdr_to_temp(t):                              # read data -> T[t] (consumer must be >= 3 words after the bus word)
            w(ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=t)

        def inc_reg_from_temp(t, k):                     # R[mode-byte register] <- T[t] + k
            w(TADDR=t, ASEL=A["RT"], BSEL=A["CONST"], RCONST=k, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=3)

        # second operand's lookup one byte in (operand 1 is a one-byte specifier): the lookup words repeat IMM_OFS 1 (v2_sim_checks)
        at("mstub1o5")
        p.append(word(NXT=6, IMM_OFS=1, MODM_SEL=MS_B5))

        def operand_o1_b5():
            poll(1, MS_B5)
            call("mstub1o5", IMM_OFS=1, MODM_SEL=MS_B5)

        # ---- MOV.B [Rn+], [Rm+] (09, manual Format II / V2 F1 with both modm bits 1): the first real data-memory read and write ----
        # Both operands are validated before any side effect (R[op2] and R[op1] are read, nothing is written, until both bytes are
        # known to be [Rn+]): lookup op1, lookup op2 (one byte in), then the effects, then a second lookup of op1 so that the
        # mode-byte register is op1's for its autoincrement. Same-register operands ([Rn+],[Rn+]) are not supported / not tested
        # (the references disagree, OI-4). Flags unchanged.
        at("movb")
        p.append(word(CONSUME=2))                        # opcode + format byte
        br(C_F1, "trap_mode", pol=1)                     # only the F1 (two-specifier) form
        operand(MS_B6)
        chk_hi3(0, 4, "trap_mode")                       # op1 must be [Rn+]
        reg_to_temp(1)                                   # T1 = the source address
        operand_o1_b5()
        chk_hi3(1, 4, "trap_mode")                       # op2 must be [Rm+]
        reg_to_temp(3)                                   # T3 = the destination address
        p.extend([word()] * 3)
        inc_reg_from_temp(3, 1)                          # R[op2] += 1 (mode-byte register = op2)
        mar_from_temp(1)
        p.append(word())
        bus(1, 1)                                        # byte read at [T1]
        p.extend([word()] * 4)
        mdr_to_temp(0)                                   # T0 = the byte
        p.extend([word()] * 3)
        mar_from_temp(3)
        mdr_from_temp(0)
        p.extend([word()] * 2)
        bus(2, 3 if mut.get("b1_movb_wr_word") else 1)   # byte write at [T3] (TEST-ONLY mutant: a word store, no lane merging)
        operand(MS_B6)                                   # mode-byte register = op1 again
        inc_reg_from_temp(1, 1)                          # R[op1] += 1
        w(CONSUME=2)                                     # both one-byte specifiers
        jmp("disp")

        # ---- DBR Rn, disp16 (C6, byte 1 = 101 rrrrr; Format VI): Rn <- Rn - 1 (32 bits, as MAME); if Rn != 0: PC <- start + sext(disp16),
        # else PC <- start + 4. Flags unchanged. The other DBcc sub-opcodes (byte 1 bits 7:5 != 101) trap `opcode`.
        at("dbr")
        chk_hi3(1, 5, "db_tree" if "dbcc" in _C1GEN else "trap")
        at("db_yes")                                     # C1: a label only (no word): where the taken DBcc joins DBR
        w(RB_SEL=1, BSEL=A["RB"], ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=1)     # Rn <- Rn - 1 (res_q: the new value)
        p.extend([word()] * 2)
        br(C_ZERO, "dbr_fall")
        w(IMM_LD=1, IMM_OFS=2, IMM_SZ=1, IMM_SX=1, ASEL=A["PC"], BSEL=A["IMM"], ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], REDIRECT=1, CONSUME=4)
        p.extend([word()] * 3)                           # the redirect takes effect in E3
        jmp("disp")
        at("dbr_fall")
        w(CONSUME=4)
        jmp("disp")
        if "dbcc" in _C1GEN:
            # ---- P1.2: the other 13 DBcc (C6 / C7, byte 1 = sss rrrrr). MAME opDBxx: Rn <- Rn - 1 always; branch if the condition holds and Rn != 0.
            # Reached only from the sub-opcode checks of DBR / TB / DBNE that used to trap, so those three keep their words and cycles.
            # Conditions from the PSW (ucond 2 Z, 3 CY, 4 S, 5 OV); C7 is the complement (dispatch fmt[8], ucond 17).
            def db_node(k, zero):
                w(IMM_LD=1, IMM_OFS=1, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=5 + k, SH_OP=6, RES_SEL=RES["SHIFT"])
                w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
                p.extend([word()] * 2)
                br(C_ZERO, zero)
            at("db_tree")
            db_node(2, "db_0xx")
            db_node(1, "db_10x")
            db_node(0, "db_6")
            br(2, "db_T")                                    # 7 LE / GT: Z or (S xor OV)
            at("db_6")                                       # 6 LT / GE: S xor OV
            br(4, "db_6s")
            br(5, "db_T")
            jmp("db_F")
            at("db_6s")
            br(5, "db_F")
            jmp("db_T")
            at("db_10x")
            db_node(0, "db_4")
            jmp("trap")                                      # sub-opcode 5 never arrives here (DBR / TB)
            at("db_4")                                       # 4 N / P
            br(4, "db_T")
            jmp("db_F")
            at("db_0xx")
            db_node(1, "db_00x")
            db_node(0, "db_2")
            br(3, "db_T")                                    # 3 NH / H: CY or Z
            at("db_2")                                       # 2 E / NE
            br(2, "db_T")
            jmp("db_F")
            at("db_00x")
            db_node(0, "db_0")
            br(3, "db_T")                                    # 1 L / NL
            jmp("db_F")
            at("db_0")                                       # 0 V / NV
            br(5, "db_T")
            jmp("db_F")
            at("db_T")
            br(17, "db_no")
            jmp("db_yes")
            at("db_F")
            br(17, "db_yes")
            at("db_no")
            w(RB_SEL=1, BSEL=A["RB"], ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=1)
            jmp("dbr_fall")

        # ---- MOVEA.B <src>, [-Rn] (Format II / V2 F1; B1): [-Rn] <- the 32-bit EFFECTIVE ADDRESS of the source (/abs or disp32[PC]), as a word store:
        # R[op2] <- R[op2] - 4 (the autodecrement of a word operand), then a word store at the new R[op2]. Reached from `movea` after
        # CONSUME 2 with the format byte's bit 7 set. Sources Rn / #q / #imm / [Rn+] / [-Rn] and destinations other than [-Rn] trap `mode`
        # before any side effect. Flags unchanged.
        at("movea_f1")
        operand(MS_B6)
        br(C_REGDIR, "trap_mode")
        br(C_IMM, "trap_mode")
        br(22, "movea_f1_rb")
        br(C_TAG, "movea_f1_pc")
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=2, CONSUME=5, ASEL=A["IMM"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)   # T0 <- /abs
        jmp("movea_f1_dst")
        at("movea_f1_pc")
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=2, CONSUME=5, ASEL=A["PC"], BSEL=A["IMM"], ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)  # T0 <- ipc + disp32
        jmp("movea_f1_dst")
        at("movea_f1_rb")                                # B2: register-based memory source: T0 <- its effective address (DEC_EA); stepped modes trap
        br(23, "trap_mode" if mut.get("rp3_idx_off") else "movea_f1_idx")   # R-post3: the tagged class -> the /abs(Rx) check (was trap `mode`)
        poll(4, MS_ZERO)
        w(DEC_EA=1, IMM_LD=1, IMM_OFS=0, RA_SEL=3, ASEL=A["RA"], RES_SEL=RES["AGU"], WR_DST=WR["TEMP"], TADDR=T0, CONSUME=10)
        at("movea_f1_dst")
        operand(MS_B5)                                   # operand 2 (operand 1's bytes are consumed)
        # B2: any memory destination (the B1 [-Rn] case included): the word store goes through the shared ea1 subroutine (the table's size2 = word)
        br(C_REGDIR, "trap_mode")
        br(C_IMM, "trap_mode")
        call("ea1")
        p.append(word())
        mdr_from_temp(T0)
        p.extend([word()] * 2)
        bus(2, 3)                                        # word store at the destination
        jmp("disp")
        # MOVEA.H / MOVEA.W (42 / 44): only the Format II (F1) form, through the same path; other forms trap `mode`
        at("movea_hw")
        p.append(word(CONSUME=2))
        br(C_F1, "movea_f1")
        jmp("trap_mode")

        # ---- RETIS #q (FA, short format, modm 0): PC <- [SP]; PSW' <- [SP+4]; SP <- SP + 8 + q (the frame-destroy count, 4 bits); then the PSW
        # write, which switches the stack when the stack bank changes (IS 1 -> 0 or, while IS = 0, EL changes): the old SP is saved to its
        # bank register (ISP = privileged 0, L0SP..L3SP = 1..4) and R31 loads the new bank's. Supported inline: no bank change (PSW bits 28, 25, 24
        # equal), and the boot's ISP -> L0SP switch (old IS = 1, new IS = 0, new EL = 0). WITHOUT tk any other bank change traps `mode` BEFORE any
        # architectural effect (the stack reads are the only side effects); WITH tk it goes to tk_rt (the general bank switch tk_bksw, ANA2 #5).
        # Only #q operands (others trap `mode`). Flags: the new PSW.
        at("retis")
        p.append(word(CONSUME=1))                        # opcode; the specifier is byte 0 of the window
        operand(MS_OP0)
        br(C_QUICK, "retis_q")
        jmp("trap_mode")
        at("retis_q")
        w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, CONSUME=1, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=15,
          ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)                 # T1 = q
        w(ASEL=A["SP"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"])          # MAR <- SP
        p.extend([word()] * 2)
        bus(1, 3)                                        # T2 <- the return PC = [SP]
        p.extend([word()] * 4)
        mdr_to_temp(2)
        w(ASEL=A["CONST"], RCONST=4, BSEL=A["SP"], ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"])   # MAR <- SP + 4
        p.extend([word()] * 2)
        bus(1, 3)                                        # T3 <- the new PSW = [SP+4]
        p.extend([word()] * 4)
        mdr_to_temp(3)
        w(ASEL=A["RT"], TADDR=1, BSEL=A["SP"], ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"])         # SP + q
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=8, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=4)   # T4 = SP + q + 8
        # b = ((PSW >> 24) & 0x13) -> T5 (old: IS, EL), a = ((T3 >> 24) & 0x13) -> T6 (new)
        w(ASEL=A["PSW"], BSEL=A["CONST"], RCONST=24, SH_OP=6, RES_SEL=RES["SHIFT"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=0x13, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=5)
        w(ASEL=A["RT"], TADDR=3, BSEL=A["CONST"], RCONST=24, SH_OP=6, RES_SEL=RES["SHIFT"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=0x13, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=6)
        p.extend([word()] * 3)
        # case 1: a == b: no bank change (IS, EL as they are)
        w(ASEL=A["RT"], TADDR=5, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])                    # (one temp read port: b through the result bypass)
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=6, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
        p.append(word())
        p.append(word())
        br(C_ZERO, "retis_same")
        # case 2: old IS = 1 and a == 0 (new IS = 0, EL = 0): ((b >> 4) ^ 1) | a == 0
        w(ASEL=A["RT"], TADDR=5, BSEL=A["CONST"], RCONST=4, SH_OP=6, RES_SEL=RES["SHIFT"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=7)
        p.extend([word()] * 3)
        w(ASEL=A["RT"], TADDR=7, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=6, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"])
        p.append(word())
        p.append(word())
        br(C_ZERO, "retis_isp")
        jmp("tk_hook_rt" if _TK and not smc_test else "trap_mode")   # tk: every other bank change through the general switch
        at("retis_same")
        w(ASEL=A["RT"], TADDR=4, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=31)       # SP <- SP + 8 + q
        jmp("retis_fin")
        at("retis_isp")
        w(ASEL=A["RT"], TADDR=4, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["PRIV"], WR_ASEL=0, RCONST=0)        # ISP <- SP + 8 + q
        w(ASEL=A["RP"], RCONST=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=8)                  # T8 = L0SP
        p.extend([word()] * 3)
        w(ASEL=A["RT"], TADDR=8, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=31)        # SP <- L0SP
        at("retis_fin")
        w(ASEL=A["RT"], TADDR=3, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["PSW"])                              # PSW <- the popped PSW
        w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], REDIRECT=1)                                    # PC <- the popped PC
        p.extend([word()] * 3)                           # the redirect takes effect in E3
        jmp("disp")

        # ---- JSR /abs (E8 F3 a0 a1 a2 a3; short format, modm 0): SP <- SP - 4; word store of the return address (start + 6) at [SP]; PC <- the
        # little-endian word at start + 2. Other operand modes (Rn, #q / #imm, disp32[PC], everything else) trap `mode` before any effect.
        # Flags unchanged.
        at("jsr")
        p.append(word(CONSUME=1))                        # opcode; the specifier is byte 0 of the window
        # B3: the modm-0 indirect modes [d8 / d16 / d32[Rn]] (mode bytes 0x80..0xDF, byte >> 5 = 4 / 5 / 6; the table routine `mdd` returns only while T15 = 1):
        # target = the word at Rn + disp
        poll(0, MS_ZERO)
        chk_hi3(0, 4, "jsr_n1")
        w(ASEL=A["CONST"], RCONST=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=15)
        jmp("jsr_ig0")
        at("jsr_n1")
        chk_hi3(0, 5, "jsr_n2")
        w(ASEL=A["CONST"], RCONST=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=15)
        jmp("jsr_ig1")
        at("jsr_n2")
        chk_hi3(0, 6, "jsr_normal")
        w(ASEL=A["CONST"], RCONST=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=15)
        jmp("jsr_ig2")
        at("jsr_normal")
        operand(MS_OP0)
        br(C_REGDIR, "trap_mode")
        br(C_IMM, "trap_mode")
        br(22, "jsr_rb")                                 # B3: register-based memory (d8 / d16 / d32[Rn], [Rn]): the target is its effective address
        br(C_TAG, "trap_mode" if mut.get("pl_jsr_tag_off") else "jsr_pc")                              # R-play1: disp32[PC] (was trap `mode`)
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=2, CONSUME=5, ASEL=A["IMM"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)   # T1 = the target
        w(ASEL=A["PC"], BSEL=A["CONST"], RCONST=6, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)             # T0 = ipc + 6
        at("jsr_tail")
        w(ASEL=A["CONST"], RCONST=4, BSEL=A["SP"], ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"])          # MAR <- SP - 4
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=31)  # SP <- SP - 4 (bypass)
        p.append(word())
        mdr_from_temp(T0)
        p.extend([word()] * 2)
        bus(2, 3)                                        # word store of the return address at [SP]
        w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], REDIRECT=1)       # PC <- the target
        p.extend([word()] * 3)                           # the redirect takes effect in E3
        jmp("disp")
        at("jsr_rb")                                     # modm-0 register-based target; stepped modes (also tagged 23) trap; T0 = ipc + 1 + header length by the mode group
        br(23, "trap_mode")
        poll(4, MS_ZERO)
        chk_hi3(0, 0, "jsr_g1")
        w(ASEL=A["PC"], BSEL=A["CONST"], RCONST=3, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)      # d8[Rn]: 1 + 2
        jmp("jsr_rb2")
        at("jsr_g1")
        chk_hi3(0, 1, "jsr_g2")
        w(ASEL=A["PC"], BSEL=A["CONST"], RCONST=4, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)      # d16[Rn]: 1 + 3
        jmp("jsr_rb2")
        at("jsr_g2")
        chk_hi3(0, 2, "jsr_g3")
        w(ASEL=A["PC"], BSEL=A["CONST"], RCONST=6, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)      # d32[Rn]: 1 + 5
        jmp("jsr_rb2")
        at("jsr_g3")
        if not mut.get("sm_jsr_no_g7_guard"):
            # SM1: group 7 (d8 / d16[PC], bit 4) is not [Rn]: its return address differs -> trap. SP3-C: group 7 goes to sp3_jsr_g7 (below), which
            # gives F0 / F1 their own return addresses (the Level 1 census executes jsr d16[PC]).
            chk_hi3(0, 3, "trap_mode" if mut.get("sp3c_jsr_off") else "sp3_jsr_g7")
        w(ASEL=A["PC"], BSEL=A["CONST"], RCONST=2, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)      # [Rn]: 1 + 1
        jmp("jsr_rb2")
        if not mut.get("sm_jsr_no_g7_guard") and not mut.get("sp3c_jsr_off"):
            # ---- SP3-C: JSR d8[PC] / d16[PC] (E8 F0 / F1; MAME opJSR: target = ipc + sext(disp) (ReadAMAddress), return address = ipc + 1 + the specifier
            # length = ipc + 3 / ipc + 4). Only F0 / F1 (mode byte >> 3 == 0x1E; F8 / F9 [d8 / d16[PC]] keep trapping here); bit 0 = d16. The target comes from
            # jsr_rb2's DEC_EA word (descriptor base ipc, as every d8 / d16[PC] consumer).
            at("sp3_jsr_g7")
            chk_hi3(0, 0x1E, "trap_mode", sh=3)
            w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
            p.extend([word()] * 2)
            br(C_ZERO, "sp3_jsr_p16", pol=1)
            w(ASEL=A["PC"], BSEL=A["CONST"], RCONST=4 if mut.get("sp3c_jsr_len") else 3, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)   # d8[PC]: 1 + 2
            jmp("jsr_rb2")
            at("sp3_jsr_p16")
            w(ASEL=A["PC"], BSEL=A["CONST"], RCONST=3 if mut.get("sp3c_jsr_len") else 4, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)   # d16[PC]: 1 + 3
            jmp("jsr_rb2")
        for g_, (isz_, dlen_) in enumerate(((0, 3), (1, 4), (2, 6))):            # d8 / d16 / d32 indirect: instruction length 3 / 4 / 6
            at(f"jsr_ig{g_}")
            p.extend([word()] * 3)
            operand(MS_OP0)                              # the lookup returns through `mdd` (T15 = 1) with mreg = the base register
            w(ASEL=A["ZERO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=15)
            poll(4, MS_ZERO)
            w(IMM_LD=1, IMM_OFS=1, IMM_SZ=isz_, IMM_SX=1, RA_SEL=3, ASEL=A["RA"], BSEL=A["IMM"], ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"])
            w(ASEL=A["PC"], BSEL=A["CONST"], RCONST=dlen_, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)
            p.extend([word()] * 2)
            p.append(word(BUS_OP=1, BUS_SIZE=3))
            p.extend([word()] * 4)
            w(ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
            w(CONSUME=dlen_ - 1)
            p.extend([word()] * 3)
            jmp("jsr_tail")
        at("jsr_rb2")
        w(DEC_EA=1, IMM_LD=1, IMM_OFS=0, RA_SEL=3, ASEL=A["RA"], RES_SEL=RES["AGU"], WR_DST=WR["TEMP"], TADDR=1, CONSUME=10)     # T1 = the target
        if _JX and not smc_test and not mut.get("jx_no_fix"):
            # jx: the third wait word becomes a branch on fmt[8] (ucond 17), which only the E9 dispatch entry sets: an indexed JSR that came through
            # jsr_rb (below, jsr_xi) leaves to its fix-up. Never taken for E8, where it costs the same one word as the wait word it replaces.
            p.extend([word()] * 2)
            br(17, "jsr_xfix")
        else:
            p.extend([word()] * 3)
        jmp("jsr_tail")

        # ---- PUSH #q (EE, short format, modm 0): SP <- SP - 4; word store of q (4 bits, zero-extended) at [SP]. Flags unchanged.
        # Other operands trap `mode` (EF = modm 1 is not dispatched).
        at("push")
        p.append(word(CONSUME=1))                        # opcode; the specifier is byte 0 of the window
        operand(MS_OP0)
        br(C_QUICK, "push_q")
        jmp("push_x")                                    # R-post1: was trap `mode`; push_x accepts #imm32 only
        at("push_q")
        w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, CONSUME=1, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=15,
          ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)
        at("push_tail")
        w(ASEL=A["CONST"], RCONST=4, BSEL=A["SP"], ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"])          # MAR <- SP - 4
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=31)  # SP <- SP - 4 (bypass)
        p.append(word())                                 # T0 is readable four words after its write
        mdr_from_temp(T0)
        p.extend([word()] * 2)
        bus(2, 3)                                        # word store at [SP]
        jmp("disp")


        # ====================================================================================================================
        # B2 (CPU batch 2; production builds only). Exploratory standard (docs/ga2-bringup-roadmap.md): the S0 lock-step is the check.
        # Descriptor tags (both TEMPORARY): bit 4 (ucond 22) = register-based memory (d8/d16/d32[Rn], [Rn], [Rn+], [-Rn]); bit 11 (ucond 23) =
        # disp32[PC] (0x0F2, R4b) or, together with bit 4, a stepped mode ([Rn+] = 0xA10, [-Rn] = 0xC10). Operand sizes come from the dispatch
        # table (SIZE_SEL 0 = size1, 1 = size2; BUS_SIZE 0 = the word's size), so one routine serves b / h / w.
        # Subroutines: ea0 / ea1 (the memory operand's effective address -> MAR via DEC_EA, header consumed, [Rn+] / [-Rn] written back),
        # src0 (operand 1 value -> T0, zero-extended: register, #quick, #imm, memory). Same-register stepped operands: not supported (OI-4).
        # ====================================================================================================================
        def pad(n):
            p.extend([word()] * n)

        at("mstub0")                                      # B2: a lookup in the modm-0 table regardless of the instruction (the indexed base specifier)
        p.append(word(NXT=6, IMM_OFS=0, MODM_SEL=MS_ZERO))

        def ret(**f):
            p.append(word(NXT=4, **f))

        def ea_sub(s):
            nm = f"ea{s}"
            at(nm)
            br(22, f"{nm}_rb")
            at(f"{nm}_plain")
            poll(4, MS_ZERO)                              # the whole header (<= 5 bytes) is queued
            w(DEC_EA=1, IMM_LD=1, IMM_OFS=0, RA_SEL=3, ASEL=A["RA"], RES_SEL=RES["AGU"], WR_DST=WR["MAR"], CONSUME=10, SIZE_SEL=s)
            ret()
            at(f"{nm}_rb")
            br(23, f"{nm}_step")
            jmp(f"{nm}_plain")
            at(f"{nm}_step")                              # [Rn+] (mode byte >> 5 = 4) or [-Rn] (5)
            chk_hi3(0, 4, f"{nm}_pre")
            w(DEC_EA=1, RA_SEL=3, ASEL=A["RA"], RES_SEL=RES["AGU"], WR_DST=WR["MAR"], SIZE_SEL=s)                           # post-increment: EA = Rn, then Rn += size
            w(DEC_EA=1, RA_SEL=3, ASEL=A["RA"], RES_SEL=RES["AGUSTEP"], WR_DST=WR["GPR"], WR_ASEL=3, SIZE_SEL=s, CONSUME=10)
            ret()
            at(f"{nm}_pre")
            chk_hi3(0, 5, f"{nm}_idx")                    # the index prefix (mode byte >> 5 = 6) shares the stepped-class tags
            w(DEC_EA=1, RA_SEL=3, ASEL=A["RA"], RES_SEL=RES["AGUSTEP"], WR_DST=WR["MAR"], SIZE_SEL=2 if mut.get("rp_pdec_step") else s)   # pre-decrement: EA = Rn - size
            w(DEC_EA=1, RA_SEL=3, ASEL=A["RA"], RES_SEL=RES["AGUSTEP"], WR_DST=WR["GPR"], WR_ASEL=3, SIZE_SEL=s, CONSUME=10)
            ret()

            # indexed: T5 = Rx << size (AGU fields, not the descriptor: the prefix's mreg is Rx), then the base specifier (modm-0 table; register-based
            # or disp32[PC] / abs; no register direct / immediate / stepped base): T6 = base + disp (DEC_EA), MAR = T6 + T5
            at(f"{nm}_idx")
            chk_hi3(0, 6, f"{nm}_dd", pad0=T15_SET if mut.get("rp_play_t15_set") else None)   # mode byte >> 5 = 0 / 1 / 2: double displacement (bank 1); R-play1: T15 is no longer set (the [d16[Rn]] base is an ordinary indirect lookup, mdd_i)
            w(RB_SEL=3, AGU_BASE=5, AGU_OFF=0, AGU_IDX=1, RES_SEL=RES["AGU"], WR_DST=WR["TEMP"], TADDR=5, CONSUME=1, SIZE_SEL=s)
            operand(MS_ZERO)
            br(C_REGDIR, "trap_mode")                                  # (R-play1: no bank-0 base is register direct any more; the branch word stays, so the cycle count of every other indexed form is unchanged)
            br(C_IMM, "trap_mode")
            br(22, f"{nm}_idx_rb")
            at(f"{nm}_idx_go")
            poll(4, MS_ZERO)
            w(DEC_EA=1, IMM_LD=1, IMM_OFS=0, RA_SEL=3, ASEL=A["RA"], RES_SEL=RES["AGU"], WR_DST=WR["TEMP"], TADDR=6, CONSUME=10, SIZE_SEL=s)
            w(**({} if mut.get("rp_idx_no_t15_clr") else T15_CLR))     # R-post1: T15 <- 0 in the first wait word
            pad(2)
            w(ASEL=A["RT"], TADDR=6, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=5, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"])
            ret()
            at(f"{nm}_idx_rb")
            br(23, "trap_mode")
            jmp(f"{nm}_idx_go")
            # double displacement dd8 / dd16 / dd32 [Rn] (bank 1, mode byte 0x00..0x5F): EA = [Rn + disp1] + disp2, both displacements of the group's size.
            # W1: MAR <- Rn + disp1 (DEC_EA; the mode byte and disp1 consumed); word read of the pointer; W2a: load disp2 (DEC_EA with IMM_OFS 7 = offset 0 after
            # the consume; CONSUME 11 takes its bytes), W2b: MAR <- MDR + imm (the AGU, base MDR, offset = the latched disp2)
            at(f"{nm}_dd")
            poll(7, MS_ZERO)                              # up to 9 header bytes
            w(DEC_EA=1, IMM_LD=1, IMM_OFS=0, RA_SEL=3, ASEL=A["RA"], RES_SEL=RES["AGU"], WR_DST=WR["MAR"], CONSUME=10, SIZE_SEL=s)
            if mut.get("rp_dd_no_t15_clr"):
                p.append(word())
            else:
                w(**T15_CLR)                              # R-post1: T15 <- 0 (set by the ea_idx check words) in the wait word
            p.append(word(BUS_OP=1, BUS_SIZE=3))
            pad(4)
            w(DEC_EA=1, IMM_LD=1, IMM_OFS=7, RA_SEL=3, ASEL=A["RA"], RES_SEL=RES["AGU"], WR_DST=WR["TEMP"], TADDR=6, CONSUME=11, SIZE_SEL=s)
            w(AGU_BASE=7, AGU_OFF=1, RES_SEL=RES["AGU"], WR_DST=WR["MAR"])
            ret()

        ea_sub(0)
        ea_sub(1)

        at("src0")                                        # operand 1 (bank by ifl[6]) -> T0, zero-extended to its size
        operand(MS_B6)
        at("src0_b")                                      # S3-B: entry for a caller that has already looked the specifier up (a label only, no word)
        br(C_REGDIR, "src0_reg")
        br(C_QUICK, "src0_q")
        br(C_IMM, "src0_imm")
        call("ea0")
        if _BS:
            at("src0_rd")                                 # bs: a label only (no word): the size-1 read at MAR -> MDR (and T0), then RETURN
        p.append(word())
        p.append(word(BUS_OP=1, BUS_SIZE=0, SIZE_SEL=0))
        pad(4)
        w(ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0, SIZE_SEL=0)
        ret()
        at("src0_reg")
        w(RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["ZEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0, CONSUME=1)
        ret()
        at("src0_q")
        w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, CONSUME=1, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=15, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"],
          WR_DST=WR["TEMP"], TADDR=T0)
        ret()
        at("src0_imm")
        poll(4, MS_ZERO)                                  # mode byte + up to 4 immediate bytes
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=3, SIZE_SEL=0, CONSUME=1, ASEL=A["IMM"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)
        w(IMM_SZ=3, SIZE_SEL=0, CONSUME=9)
        ret()

        at("mdd")                                         # bank-0 0x80..0xDF (memory-indirect modes): a RETURN as it was only inside a movcu length lookup / jsr (T15 = 1)
        w(ASEL=A["RT"], TADDR=15, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "mdd_i")                               # R-play1: T15 = 0, an ordinary operand: [d8[Rn]] / [d16[Rn]] are memory operands (below), [d32[Rn]] traps `mode`
        p.append(word(NXT=4))

        # ---- R-play1: [d8[Rn]] / [d16[Rn]] (bank-0 mode bytes 0x80..0xBF) as ORDINARY memory operands (EA = the word at Rn + sext(disp)): the lookup routine reads the pointer P and
        # leaves MDR = P - sext(disp). The two mode-table descriptors (0x1D4 / 0x1D8: register-based memory, bit 4; AGU base 7 = MDR; displacement size 8 / 16) make every
        # consumer's ea0 / ea1 / movea DEC_EA word compute MDR + sext(disp) = P, and consume the mode byte and the displacement exactly as for d8 / d16[Rn]. Consumers that look up
        # with T15 = 1 (jsr, the movcu length) never get here and ignore the descriptor.
        def mdd_i_body(sz):
            sx = 0 if mut.get("pl_mdd_zx") else 1
            w(IMM_LD=1, IMM_OFS=1, IMM_SZ=sz, IMM_SX=sx, RA_SEL=3, ASEL=A["RA"], BSEL=A["IMM"], ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"])      # MAR = Rn + sext(disp)
            pad(2)
            p.append(word(BUS_OP=1, BUS_SIZE=3))                       # the pointer
            pad(4)
            if mut.get("pl_mdd_nobias"):
                p.append(word())
            else:
                w(IMM_LD=1, IMM_OFS=1, IMM_SZ=sz, IMM_SX=sx, ASEL=A["IMM"], BSEL=A["MDR"], ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"])             # MDR = P - sext(disp) (SUB is b - a)
            pad(3)
            ret()

        at("mdd_i")
        poll(4, MS_ZERO)
        chk_hi3(0, 4, "mdd_i1")
        mdd_i_body(1 if mut.get("pl_mdd_d8_as_d16") else 0)
        at("mdd_i1")
        if not mut.get("pl_mdd_d32"):
            chk_hi3(0, 5, "trap_mode" if mut.get("sm3_ipc_off") else "mpi")      # SP3-B: not [d16[Rn]] -> mpi (was trap `mode`)
        mdd_i_body(0 if mut.get("pl_mdd_d16_as_d8") else 1)

        # ---- SP3-B: [d8[PC]] / [d16[PC]] (bank-0 mode bytes F8 / F9, PC displacement indirect; MAME am1/am2 PCDisplacementIndirect8/16, upstream v60_ref.py
        # decode_am group 7 reg 0x18 / 0x19): EA = the word at ipc + sext(disp). The same scheme as [d8 / d16[Rn]] above, with the base ipc instead of Rn. F8 / F9 use
        # [d8 / d16[Rn]]'s descriptors (0x1D4 / 0x1D8, base MDR) AND its table routine `mdd` (a new routine target would add mode-table address bits: HW-001 /
        # mc_pack.keep_table_bits), so a lookup goes mdd -> mdd_i -> (not group 4 / 5) mpi: only F8 / F9 (mode byte >> 3 == 0x1F; group 6 traps here as before),
        # bit 0 selects the displacement size; the pointer P is read at ipc + sext(disp) and MDR = P - sext(disp), so every consumer's DEC_EA word yields P and
        # consumes the mode byte + displacement. Behind an index prefix the same entries serve [d8 / d16[PC]](Rx).
        # NOTE: a lookup with T15 = 1 returns from `mdd` before this point (movcu register length: a length byte F8 / F9 now reads R24 / R25 as MAME does,
        # lenop & 0x1F; it trapped before). jsr never sets T15 for group 7 (jsr_g3 traps after the pointer read).
        if not mut.get("sm3_ipc_off"):
            at("mpi")
            chk_hi3(0, 0x1F, "md32" if _AM else "trap_mode", sh=3)        # S3-A: bank-0 group 6 = [d32[Rn]] -> md32 (was trap `mode`)
            w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])    # mode-byte bit 0: F9 = d16
            pad(2)
            br(C_ZERO, "mpi16", pol=1)
            for nm_, sz_ in (("mpi8", 0), ("mpi16", 1)):
                at(nm_)
                isz_ = (1 - sz_) if mut.get("sm3_ipc_sizeswap") else sz_
                sx_ = 0 if mut.get("sm3_ipc_zx") else 1
                base_ = dict(RA_SEL=3, ASEL=A["RA"]) if mut.get("sm3_ipc_base_rn") else dict(ASEL=A["PC"])
                w(IMM_LD=1, IMM_OFS=1, IMM_SZ=isz_, IMM_SX=sx_, BSEL=A["IMM"], ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"], **base_)   # MAR = ipc + sext(disp)
                pad(2)
                p.append(word(BUS_OP=1, BUS_SIZE=3))                   # the pointer
                pad(4)
                if mut.get("sm3_ipc_nobias"):
                    p.append(word())
                else:
                    w(IMM_LD=1, IMM_OFS=1, IMM_SZ=isz_, IMM_SX=sx_, ASEL=A["IMM"], BSEL=A["MDR"], ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"])   # MDR = P - sext(disp)
                pad(3)
                ret()

        if _AM:
            # ---- S3-A: [d32[Rn]] (bank-0 0xC0..0xDF; MAME am DisplacementIndirect32): the [d8 / d16[Rn]] scheme at 32 bits. Reached from mdd -> mdd_i -> mpi's
            # group check (so T15 = 1 lookups, jsr indirect and the movcu register length, return from `mdd` before, as they did). Descriptor 0x1DC = register-based
            # memory, AGU base MDR, 32-bit displacement: every consumer's DEC_EA word yields the pointer P and consumes the mode byte + 4.
            at("md32")
            mdd_i_body(2)
            # ---- S3-A: [d32[PC]] (FA; PCDisplacementIndirect32) and [abs] (FB; DirectAddressDeferred): EA = the word at ipc + disp32 / at abs32. Same bias scheme and
            # descriptor. A lookup with T15 = 1 (the movcu register length) traps `mode` as before.
            at("mpx")
            w(ASEL=A["RT"], TADDR=15, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            pad(2)
            br(C_ZERO, "mpx_go")
            jmp("trap_mode")
            at("mpx_go")
            poll(4, MS_ZERO)
            w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])    # mode-byte bit 0: FB = [abs]
            pad(2)
            br(C_ZERO, "mpx_abs", pol=1)
            for nm_, base_ in (("mpx_pc", dict(ASEL=A["PC"], BSEL=A["IMM"], ALU_OP=ALU["ADD"])), ("mpx_abs", dict(ASEL=A["IMM"], ALU_OP=ALU["PASSA"]))):
                at(nm_)
                w(IMM_LD=1, IMM_OFS=1, IMM_SZ=2, RES_SEL=RES["ALU"], WR_DST=WR["MAR"], **base_)                                  # MAR = ipc + disp32 / abs32
                pad(2)
                p.append(word(BUS_OP=1, BUS_SIZE=3))                   # the pointer
                pad(4)
                w(IMM_LD=1, IMM_OFS=1, IMM_SZ=2, ASEL=A["IMM"], BSEL=A["MDR"], ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"])   # MDR = P - disp32
                pad(3)
                ret()

        # ---- C1 (compaction): ONE shared front end for the generic two-operand families. The operation is not in the routine address but in the dispatch-table
        # fmt: fmt[9] (ucond 18) = read-modify-write kind, and the operation id in (ucond 17, 19, 20) = fmt[8], fmt[10], fmt[11] = id bits 0, 1, 2:
        #   write-only (ucond 18 = 0): 0 MOV / MOVZ, 1 NOT, 2 RVBYT;   read-modify-write (ucond 18 = 1): 0 ADD, 1 SUB, 2 CMP, 3 AND, 4 OR, 5 XOR.
        # Only the one-word "execute" slots differ per operation; each slot is a small decision tree on the id bits whose leaves jump straight on.
        GF_WO = {0: ("PASSA", 0, True), 1: ("NOT", 0b0111, True), 2: (None, 0, True)}
        GF_RMW = {0: ("ADD", 0b1111, True), 1: ("SUB", 0b1111, True), 2: ("SUB", 0b1111, False), 3: ("AND", 0b0111, True), 4: ("OR", 0b0111, True), 5: ("XOR", 0b0111, True)}
        assert GF_RMW == _GF_RMW and GF_WO[0] == _GF_WO0, "U13 ff: the fast-form templates' copy of g_gen's execute table differs (LIB-U13 review r1 #5)"

        def gf_exe(kind, i):
            an, fm, wr = (GF_WO if kind == "wo" else GF_RMW)[i]
            if an is None:                                # RVBYT: a shifter-unit result, no flags
                return dict(SH_OP=5, BSEL=A["CONST"], RCONST=0, FLAG_UPD=0, SIZE_SEL=1, RES_SEL=RES["SHIFT"]), wr
            return dict(ALU_OP=ALU[an], FLAG_UPD=fm, SIZE_SEL=1, RES_SEL=RES["ALU"]), wr

        def gf_tree(kind, site, leaf):
            """emit the decision tree for one execute slot: leaf(exe, writes) -> the fields of the slot's word for that operation; every leaf word jumps to `target`"""
            tag = f"gf_{site}_{kind}"
            ids = sorted((GF_WO if kind == "wo" else GF_RMW))
            if kind == "wo":
                br(19, f"{tag}2")
                br(17, f"{tag}1")
                order = {0: f"{tag}0", 1: f"{tag}1", 2: f"{tag}2"}
                seq = [0, 1, 2]
            else:
                br(20, f"{tag}h")
                br(19, f"{tag}l23")
                br(17, f"{tag}1")
                seq = None
            def emit(i, lab):
                at(lab)
                ex, wr = gf_exe(kind, i)
                f_, tgt = leaf(ex, wr)
                jmp(tgt, **f_)
            if kind == "wo":
                for i in (0, 1, 2):
                    emit(i, f"{tag}{i}")
            else:
                emit(0, f"{tag}0")
                at(f"{tag}l23")
                br(17, f"{tag}3")
                emit(2, f"{tag}2")
                emit(3, f"{tag}3")
                emit(1, f"{tag}1")
                at(f"{tag}h")
                br(17, f"{tag}5")
                emit(4, f"{tag}4")
                emit(5, f"{tag}5")

        _FUON = _FU and not smc_test
        at("g_gen")
        p.append(word(CONSUME=2))                         # opcode + format byte
        br(C_F1, "ea0f_f1" if _FUON else "gf_f1")         # U12 fu: the fused operand-1 entries (placed at the end)
        br(C_D, "ea0f_d1" if _FUON else "gf_d1")
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["ZEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)     # F2 D=0: T0 <- R[fld1]
        operand(MS_B6)
        jmp("gf_dst")
        at("gf_d1")                                       # F2 D=1: source specifier -> R[fld1]
        call("src0")
        if _FUON:
            at("gf_d1_j")                                 # U12 fu: ea0f_d1 joins here (T0 = operand 1)
        pad(3)
        br(18, "gf_d1_rmw")
        gf_tree("wo", "a", lambda ex, wr: (dict(TADDR=T0, ASEL=A["RT"], WR_DST=WR["GPR"], WR_ASEL=1, BE_MODE=0, **ex), "disp"))
        at("gf_d1_rmw")
        gf_tree("rmw", "a", lambda ex, wr: (dict(TADDR=T0, ASEL=A["RT"], RB_SEL=1, BSEL=A["RB"], BE_MODE=0, **ex, **({"WR_DST": WR["GPR"], "WR_ASEL": 1} if wr else {})), "disp"))
        at("gf_f1")                                       # F1: source -> T0, then operand 2
        call("src0")
        if _FUON:
            at("gf_f1_j")                                 # U12 fu: ea0f_f1 joins here
        operand(MS_B5)
        at("gf_dst")
        br(C_REGDIR, "gf_dreg")
        br(C_IMM, "gf_imm")
        call("ea1")
        p.append(word())
        br(18, "gf_mem_rmw")
        gf_tree("wo", "b", lambda ex, wr: (dict(TADDR=T0, ASEL=A["RT"], WR_DST=WR["MDR"], **ex), "gf_wo_wr"))
        at("gf_wo_wr")
        pad(2)
        p.append(word(BUS_OP=2, BUS_SIZE=3 if mut.get("b2_mov_wr_word") else 0, SIZE_SEL=1))   # TEST-ONLY mutant: a word store, no lane merging
        jmp("disp")
        at("gf_mem_rmw")
        p.append(word(BUS_OP=1, BUS_SIZE=0, SIZE_SEL=1))
        pad(4)
        gf_tree("rmw", "b", lambda ex, wr: (dict(TADDR=T0, ASEL=A["RT"], BSEL=A["MDR"], **ex, **({"WR_DST": WR["MDR"]} if wr else {})), "gf_rmw_wr" if wr else "disp"))
        at("gf_rmw_wr")
        pad(2)
        p.append(word(BUS_OP=2, BUS_SIZE=0, SIZE_SEL=1))
        jmp("disp")
        at("gf_dreg")
        br(18, "gf_dreg_rmw")
        gf_tree("wo", "c", lambda ex, wr: (dict(TADDR=T0, ASEL=A["RT"], WR_DST=WR["GPR"], WR_ASEL=3, BE_MODE=0, CONSUME=1, **ex), "disp"))
        at("gf_dreg_rmw")
        gf_tree("rmw", "c", lambda ex, wr: (dict(TADDR=T0, ASEL=A["RT"], RB_SEL=3, BSEL=A["RB"], BE_MODE=0, CONSUME=1, **ex, **({"WR_DST": WR["GPR"], "WR_ASEL": 3} if wr else {})), "disp"))
        # an immediate / #quick operand 2: a value only for CMP (rmw id 2; both references agree, M1.2), otherwise an immediate destination
        at("gf_imm")
        br(18, "trap_immdest", pol=1)
        br(19, "trap_immdest", pol=1)
        br(17, "trap_immdest")
        br(20, "trap_immdest")
        br(C_QUICK, "gf_dq")
        poll(4, MS_ZERO)
        exc, _ = gf_exe("rmw", 2)
        w(TADDR=T0, ASEL=A["RT"], BSEL=A["IMM"], IMM_LD=1, IMM_OFS=1, IMM_SZ=3, CONSUME=1, **exc)
        w(IMM_SZ=3, SIZE_SEL=1, CONSUME=9)
        jmp("disp")
        at("gf_dq")
        w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, CONSUME=1, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=15, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
        w(TADDR=T0, ASEL=A["RT"], BSEL=A["RES"], FWD_EN=1, **exc)
        jmp("disp")

        # ---- movea: register-based memory source (d8/d16/d32[Rn], [Rn]): Rn <- the effective address (DEC_EA), no bus access. Stepped modes trap.
        at("movea_rb")
        br(23, "movea_c23")
        poll(4, MS_ZERO)
        w(DEC_EA=1, IMM_LD=1, IMM_OFS=0, RA_SEL=3, ASEL=A["RA"], RES_SEL=RES["AGU"], WR_DST=WR["GPR"], WR_ASEL=1, CONSUME=10)
        jmp("disp")
        # d8/d16/d32[Rn](Rx) (index prefix 0xC0|x in modm 1, then the base specifier in the modm-0 table): Rn <- base + disp + Rx (scale 1: movea.b).
        # [Rn+] / [-Rn] (also tagged 11 + 4) trap `mode`.
        at("movea_c23")
        chk_hi3(0, 6, "movea_dd", pad0=T15_SET if mut.get("rp_play_t15_set") else None)                        # R-post1: not an index prefix -> movea_dd (was trap `mode`); R-play1: T15 is no longer set
        w(RB_SEL=3, AGU_BASE=5, AGU_OFF=0, AGU_IDX=1, RES_SEL=RES["AGU"], WR_DST=WR["TEMP"], TADDR=1, CONSUME=1, SIZE_SEL=0)    # T1 = Rx << size1 (b / h / w); the index byte is consumed
        operand(MS_ZERO)
        br(C_REGDIR, "trap_mode")                        # (R-play1: no bank-0 base is register direct; word kept for the cycle count)
        br(C_IMM, "trap_mode")
        br(22, "movea_c23_rb")                           # register-based base: stepped modes (also tagged 23) trap; abs / d[PC] bases go straight on
        jmp("movea_c23_b")
        at("movea_c23_rb")
        br(23, "trap_mode")
        at("movea_c23_b")
        poll(4, MS_ZERO)
        w(DEC_EA=1, IMM_LD=1, IMM_OFS=0, RA_SEL=3, ASEL=A["RA"], RES_SEL=RES["AGU"], WR_DST=WR["TEMP"], TADDR=T0, CONSUME=10)    # T0 = base + disp
        w(**({} if mut.get("rp_c23_no_t15_clr") else T15_CLR))         # R-post1: T15 <- 0 in the first wait word
        pad(2)
        w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=1)
        jmp("disp")
        # R-post1: MOVEA dd16[Rn], Rf (the 0x1018A2 trap): Rf <- the word at (Rn + sext disp1) + sext disp2 (MAME am2DoubleDisplacement16), through the
        # shared ea0 double-displacement path; only the 16-bit group (mode byte >> 5 = 1); dd8 / dd32 and the stepped modes still trap `mode`.
        at("movea_dd")
        w(**T15_CLR)                                     # (set by movea_c23's check words)
        if not mut.get("rp_mdd_anygroup"):
            if mut.get("rp3_dd8_off"):
                chk_hi3(0, 1, "trap_mode")                   # R-post2 behaviour: dd16 only
            elif mut.get("rp3_dd_hi"):
                chk_hi3(0, 0, "trap_mode", sh=7)             # TEST-ONLY mutant: top bit only (dd32 accepted)
            else:
                chk_hi3(0, 0, "movea_dd_go" if _AM else "trap_mode", sh=6)   # R-post3: mode byte >> 6 == 0, i.e. dd8 or dd16; S3-A: dd32[Rn], [Rn+], [-Rn] and the PC double displacements take the same ea0 path (was trap `mode`)
        if mut.get("rp_mdd_nodref"):                     # TEST-ONLY: EA = Rn + disp1 (no pointer read, no disp2)
            poll(4, MS_ZERO)
            w(DEC_EA=1, IMM_LD=1, IMM_OFS=0, RA_SEL=3, ASEL=A["RA"], RES_SEL=RES["AGU"], WR_DST=WR["GPR"], WR_ASEL=1, CONSUME=10)
            w(CONSUME=2)
            jmp("disp")
        else:
            at("movea_dd_go")
            call("ea0")
            pad(3)
            w(ASEL=A["MAR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=1)
            jmp("disp")
        # ---- Bcc disp8 (60-6F except 6A = br8): taken -> ipc + sext(disp8); else the two bytes are consumed. cc = opcode[3:0] (layout 0).
        at("bcc")
        br(1, "bcc_t")
        p.append(word(CONSUME=2))
        jmp("disp")
        at("bcc_t")
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=0, IMM_SX=1, ASEL=A["PC"], BSEL=A["IMM"], ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], REDIRECT=1, CONSUME=2)
        pad(3)
        jmp("disp")

        # ---- Bcc disp16 (70-7F; 7A = BR): taken -> ipc + sext(disp16); else the three bytes are consumed.
        at("bcc16")
        poll(2, MS_ZERO)
        br(1, "bcc16_t")
        p.append(word(CONSUME=3))
        jmp("disp")
        at("bcc16_t")
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=1, IMM_SX=1, ASEL=A["PC"], BSEL=A["IMM"], ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], REDIRECT=1, CONSUME=3)
        pad(3)
        jmp("disp")

        # ---- BSR disp16 (48): SP <- SP - 4; word store of ipc + 3 at [SP]; PC <- ipc + sext(disp16)
        at("bsr")
        poll(2, MS_ZERO)
        w(ASEL=A["PC"], BSEL=A["CONST"], RCONST=3, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=1, IMM_SX=1, CONSUME=3, ASEL=A["PC"], BSEL=A["IMM"], ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
        w(ASEL=A["CONST"], RCONST=4, BSEL=A["SP"], ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"])
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=31)
        p.append(word())
        mdr_from_temp(T0)
        pad(2)
        bus(2, 3)
        w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], REDIRECT=1)
        pad(3)
        jmp("disp")

        # ---- RSR (CA): PC <- [SP]; SP <- SP + 4
        at("rsr")
        w(ASEL=A["SP"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"], CONSUME=1)
        pad(2)
        bus(1, 3)
        pad(4)
        mdr_to_temp(T0)
        w(ASEL=A["CONST"], RCONST=4, BSEL=A["SP"], ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=31)
        pad(2)
        w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], REDIRECT=1)
        pad(3)
        jmp("disp")

        # ---- SHL / ROT (count = operand 1, a signed byte: positive left; value = a register operand 2): F2 D=1 only, other forms trap `mode`
        for nm_, shop_ in (("g_shl", 0), ("g_rot", 2)):
            at(nm_)
            p.append(word(CONSUME=2))
            br(C_F1, ("rot_f1" if not mut.get("p3_no_rot_f1") else "trap_mode") if nm_ == "g_rot" else
               ("shl_f1" if not (mut.get("p6_no_shl_f1") or mut.get("sm_shl_nof1")) else "trap_mode"))      # GA2Play3: ROT F1 with a memory operand 2; GA2Play6 / SM1: SHL F1 likewise (U1 merge: one routine, shl_f1)
            br(C_D, f"{nm_}_d1")
            jmp("g_shl_d0" if nm_ == "g_shl" else ("trap_mode" if mut.get("sm_rot_nod0") else "sm_rot_d0"))      # R-post1: SHL F2 D=0 (register count) -> g_shl_d0; SM1: ROT likewise -> sm_rot_d0
            at(f"{nm_}_d1")
            call("src0")
            pad(3)
            if _SH and nm_ == "g_rot":                   # P1.2: MAME opROTB/H/W clear CY for a zero count (the rotator gives bit 0 of the value); as sm_rot_d0 does
                w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["ZEXT"], SIZE_SEL=3, RCONST=0, RES_SEL=RES["ALU"])
                pad(2)
                br(C_ZERO, "rot_d1z")
            # the shifter supplies CY / OV; its Z / S are 32-bit, so S and Z come from a size-masked ALU pass of the shifted value (result bypass)
            w(RA_SEL=1, ASEL=A["RA"], TADDR=T0, BSEL=A["RT"], SH_OP=shop_, RES_SEL=RES["SHIFT"], FLAG_UPD=0b1100, SIZE_SEL=1)
            w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], FLAG_UPD=0b0011, SIZE_SEL=1, WR_DST=WR["GPR"], WR_ASEL=1, BE_MODE=0)
            jmp("disp")

        # ---- GA2Play3: ROT F1 <count>, <memory> (89 / 8B / 8D; 076B30 rot.h #8, 2E58[R25](R27)): operand 2 (size2) rotated by the signed count, flags as the
        # register form (CY / OV from the shifter, S / Z from the size-masked result). A register operand 2 traps `mode`, an immediate one `immdest`.
        # GA2Play6: SHL F1 <count>, <memory> (A9 / AB / AD; 10B887 shl.b #FF, 73[R20], the same routine at 105302 / 10879F / 10E6C2 for the other characters;
        # the GA2Play5 hardware freeze readout: TRAP trap_mode at 10B887) is the same routine with the logical shifter op (SH_OP 0, as g_shl_d1), emitted as its own copy.
        for f1nm_, f1op_ in (("rot_f1", 0 if mut.get("p3_rot_f1_shl") else 2), ("shl_f1", 2 if mut.get("p6_shl_f1_rot") else 1 if mut.get("p6_shl_f1_sha") else 6 if mut.get("sm_shl_f1_shr") else 0)):
            at(f1nm_)
            call("src0")
            operand(MS_B5)
            br(C_REGDIR, "sg_dreg" if _SH else "trap_mode")
            br(C_IMM, "trap_immdest")
            call("ea1")
            p.append(word())
            p.append(word(BUS_OP=1, BUS_SIZE=0, SIZE_SEL=1))
            pad(4)
            if _SH and f1nm_ == "rot_f1":                # P1.2: the zero count, as above; the unchanged value is stored back as MAME does
                w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["ZEXT"], SIZE_SEL=3, RCONST=0, RES_SEL=RES["ALU"])
                pad(2)
                br(C_ZERO, "rot_f1z")
            w(ASEL=A["MDR"], TADDR=T0, BSEL=A["RT"], SH_OP=f1op_, RES_SEL=RES["SHIFT"],
              FLAG_UPD=0 if f1nm_ == "shl_f1" and mut.get("p6_shl_f1_nocyov") else 0b1100, SIZE_SEL=1)
            w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], FLAG_UPD=0 if f1nm_ == "shl_f1" and mut.get("p6_shl_f1_nosz") else 0b0011, SIZE_SEL=1, WR_DST=WR["MDR"])
            pad(2)
            if not (f1nm_ == "shl_f1" and (mut.get("p6_shl_f1_nostore") or mut.get("sm_shl_f1_nostore"))):
                p.append(word(BUS_OP=2, BUS_SIZE=3 if mut.get("p3_rot_f1_wword" if f1nm_ == "rot_f1" else "p6_shl_f1_wword") else 0, SIZE_SEL=1))
            jmp("disp")

        # ---- MOVCU.H (5A, format VIIa): copy min(len1, len2) halfwords from the first operand's address to the second's; R28 <- src + 2 i,
        # R27 <- dst + 2 i (MAME opMOVSTRUH; flags unchanged). Operands: two memory addresses (register-based / abs / d[PC] modes via ea0 / ea1), each
        # followed by a length byte; only immediate lengths (bit 7 clear) are supported, a register length traps `mode` before any effect.
        # T1 = src pointer, T3 = dst pointer, T2 / T4 = the remaining lengths; one halfword per iteration (bus read, then bus write).
        def chk_bit7(target):
            w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=7, SH_OP=6, RES_SEL=RES["SHIFT"])
            pad(2)
            br(C_ZERO, target, pol=1)

        def lenget(nm, k):
            """T[k] <- the length byte at the window head: an immediate (bit 7 clear), or R[byte & 31] (bit 7 set; the register is found by a
            modm-0 lookup of the byte, whose bank-0 0x80..0x9F entries run `mdd`: a RETURN only while the movcu flag T15 is 1, else trap `mode`)"""
            tag = f"{nm}_L{k}"
            w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=7, SH_OP=6, RES_SEL=RES["SHIFT"])
            pad(2)
            br(C_ZERO, tag + "_reg", pol=1)
            w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, CONSUME=1, ASEL=A["IMM"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=k)
            jmp(tag + "_end")
            at(tag + "_reg")
            w(ASEL=A["CONST"], RCONST=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=15)
            pad(3)
            operand(MS_ZERO)
            w(RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=k, CONSUME=1)
            w(ASEL=A["ZERO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=15)
            at(tag + "_end")

        at("mc_parse")                                   # MOVCU / MOVCD operand parsing (the sizes come from the dispatch table, so one copy serves .b and .h)
        operand(MS_B6)
        br(C_REGDIR, "trap_mode")
        br(C_IMM, "trap_mode")
        call("ea0")
        pad(3)
        w(ASEL=A["MAR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)           # T1 = src address
        poll(0, MS_ZERO)
        lenget("mcp", 2)
        operand(MS_B5)
        br(C_REGDIR, "trap_mode")
        br(C_IMM, "trap_mode")
        call("ea1")
        pad(3)
        w(ASEL=A["MAR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=3)           # T3 = dst address
        poll(0, MS_ZERO)
        lenget("mcp", 4)
        if _MF and not mut.get("mf_no_t15clr"):
            w(**T15_CLR)                                 # mf: T15 <- 0 in the first of the two wait words (no cycle): the copy loop below reads T15 as "then fill"
            pad(1)
        else:
            pad(2)
        ret()

        def movcu_routine(nm, bsz, step):
            at(nm)
            for sub_, tgt_ in ((8, f"{nm}_u"), (9, f"{nm}_d")):          # sub-opcode = byte 1 & 0x1F: 8 MOVCU, 9 MOVCD; the others (CMPC, MOVCF, MOVCS, ...) trap `opcode`
                w(IMM_LD=1, IMM_OFS=1, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=0x1F, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
                w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=sub_, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
                pad(2)
                br(C_ZERO, tgt_)
            jmp("skp_chk")                               # R-post1: was trap `opcode`; skp_chk accepts SKPCU.H (5A, sub-opcode 0x1A) only
            for down in (False, True):
                movcu_body(nm + ("_d" if down else "_u"), bsz, step, down)

        def fu_mc_loop(lab, ex):
            """U12 fu: MOVCU's upward element step in 21 words instead of 34 (T1 / T3 source / destination pointers, T2 / T4 lengths left). Both length
            tests issue back to back with the source MAR word and their branches follow (each tests the word 3 before it); the pointer and count
            updates fill the four words between the destination MAR word and the write (LIB-U12 review r1 #9: was "two"); no temp is read within 4 words after a bus word, nor within
            3 words of its own write; the loop jump is the fifth word after the write (the first temp read is the sixth, as before). Exit: `ex`."""
            at(lab)
            w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RT"], TADDR=4, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            mar_from_temp(1)
            br(C_ZERO, ex)                                   # len1 exhausted (tests the T2 word)
            br(C_ZERO, ex)                                   # len2 exhausted (tests the T4 word)
            p.append(word(BUS_OP=1, BUS_SIZE=0, SIZE_SEL=0))
            pad(4)
            mar_from_temp(3)
            for t_ in (1, 3):
                w(AGU_BASE=6, TADDR=t_, AGU_OFF=3, RES_SEL=RES["AGU"], WR_DST=WR["TEMP"], SIZE_SEL=0)     # pointer += element size
            for t_ in (2, 4):
                w(TADDR=t_, BSEL=A["RT"], ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
            p.append(word(BUS_OP=2, BUS_SIZE=0, SIZE_SEL=0))
            pad(4)
            jmp(lab)

        def movcu_body(nm, bsz, step, down):
            at(nm)
            p.append(word(CONSUME=2))
            call("mc_parse")                             # T1 = src address, T2 = len1, T3 = dst address, T4 = len2 (shared by the four variants)
            if down:
                # MOVCD (descending copy): len1 == len2 only (else trap `mode` before any effect). T5 / T6 = one past the last element of each
                # string; each iteration pre-decrements both, copies one element and counts T2 down. R28 / R27 <- the first elements - one step
                # (MAME opMOVSTRDH with dest = len: base + (len - dest - 1) * size).
                w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
                w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=4, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
                pad(2)
                br(C_ZERO, f"{nm}_eq")
                jmp("m32_cd" if _CD else "trap_mode")    # cd: unequal lengths (was trap `mode`)
                at(f"{nm}_eq")
                br(17, f"{nm}_hf")                        # fmt[8] (ucond 17) = halfword elements (MOVCU.H / MOVCD.H): the byte count doubles
                for hf_ in (False, True):
                    if hf_:
                        at(f"{nm}_hf")
                    for tb_, tw_ in ((1, 5), (3, 6)):
                        w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
                        if hf_:
                            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=2, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"])
                        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=tb_, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"])
                        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=tw_)
                    if not hf_:
                        jmp(f"{nm}_stp")
                at(f"{nm}_stp")
                pad(3)
                at(f"{nm}_loop")
                w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
                pad(2)
                br(C_ZERO, f"{nm}_done")
                for t_ in (5, 6):
                    w(AGU_BASE=6, TADDR=t_, AGU_OFF=4, RES_SEL=RES["AGU"], WR_DST=WR["TEMP"], SIZE_SEL=0)         # pointer -= element size
                pad(2)
                mar_from_temp(5)
                p.append(word())
                p.append(word(BUS_OP=1, BUS_SIZE=0, SIZE_SEL=0))
                pad(4)
                mar_from_temp(6)
                pad(2)
                p.append(word(BUS_OP=2, BUS_SIZE=0, SIZE_SEL=0))
                pad(5)
                w(TADDR=2, BSEL=A["RT"], ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
                pad(3)
                jmp(f"{nm}_loop")
                at(f"{nm}_done")
                for tr_, rg_ in ((5, 28), (6, 27)):
                    w(AGU_BASE=6, TADDR=tr_, AGU_OFF=4, RES_SEL=RES["AGU"], WR_DST=WR["TEMP"], SIZE_SEL=0)    # base - one element (in place)
                    pad(3)
                    w(ASEL=A["RT"], TADDR=tr_, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=rg_)
                    pad(1)
                if _CD:
                    # cd: T15 = 1 marks the unequal-length entry (m32_cd; mc_parse leaves T15 = 0 for the equal one): R28 / R27 += T7 / T8 =
                    # (len1 - min) / (len2 - min) elements in bytes (MAME: base + (len - dest - 1) * size), then T15 <- 0
                    w(ASEL=A["RT"], TADDR=15, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
                    pad(2)
                    br(C_ZERO, "disp")
                    for ta_, tr_, rg_ in ((7, 5, 28), (8, 6, 27)):
                        w(ASEL=A["RT"], TADDR=ta_, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
                        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=tr_, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=rg_)
                    w(**T15_CLR)
                jmp("disp")
                return
            # mf: the second wait word after each length test reads the flag T15 (a result-only word: no cycle); `done`'s wait word, three words later
            # on either exit, branches on it to the fill (MOVCFU sets T15 before entering the loop; mc_parse clears it for every variant).
            def flag_():
                if _MF:
                    pad(1)
                    w(ASEL=A["RT"], TADDR=15, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
                else:
                    pad(2)
            if _FU and not smc_test:
                fu_mc_loop(f"{nm}_loop", f"{nm}_dn")     # U12 fu: the fused element step; MOVCFU has its own copy (movcu_fu_loop), so no fill test here
                at(f"{nm}_dn")                           # R28 <- the source end, R27 <- the destination end (flags unchanged)
                w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=28)
                w(ASEL=A["RT"], TADDR=3, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=27)
                jmp("disp")
                return_to_done = True
            else:
                return_to_done = False
            if not return_to_done:
              at(f"{nm}_loop")
              w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
              flag_()
              br(C_ZERO, f"{nm}_done")
              w(ASEL=A["RT"], TADDR=4, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
              flag_()
              br(C_ZERO, f"{nm}_done")
              mar_from_temp(1)
              p.append(word())
              p.append(word(BUS_OP=1, BUS_SIZE=0, SIZE_SEL=0))             # halfword read at the source pointer
              pad(4)
              mar_from_temp(3)
              pad(2)
              p.append(word(BUS_OP=2, BUS_SIZE=0, SIZE_SEL=0))             # halfword write at the destination pointer (MDR still holds the data)
              pad(5)                                           # a temp read right after a bus word during its data_busy stall returns stale data (found B2)
              for t_ in (1, 3):
                  w(AGU_BASE=6, TADDR=t_, AGU_OFF=3, RES_SEL=RES["AGU"], WR_DST=WR["TEMP"], SIZE_SEL=0)         # pointer += element size (size1 of the table)
                  pad(1)
              for t_ in (2, 4):
                  w(TADDR=t_, BSEL=A["RT"], ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
                  pad(1)
              pad(1)
              jmp(f"{nm}_loop")
            at(f"{nm}_done")
            w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=28)
            if _MF and not mut.get("mf_no_fill"):
                br(C_ZERO, "movcu_f_fill", pol=1)            # mf: T15 != 0 (MOVCFU) -> the fill; never taken for MOVCU, where it costs the wait word it replaces
            else:
                pad(1)
            w(ASEL=A["RT"], TADDR=3, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=27)
            jmp("disp")


        movcu_routine("movcu", 0, 0)                     # MOVCU / MOVCD, .B (58) and .H (5A): one routine, the element size is the table's size1 (fmt[8] marks .H)
        if _MF:
            # ---- mf: MOVCFU.B / .H (58 / 5A, sub-opcode 0x0A; MAME opMOVSTRU*(fill)): copy min(len1, len2) elements upward exactly as MOVCU (the shared parse
            # and copy loop), R28 <- the source end; then the remaining len2 - copied destination elements <- the fill character (R26, element size);
            # R27 <- the destination end. Flags unchanged. Reached from the last sub-opcode check (sch_chk), which trapped `opcode`.
            # T1 source pointer, T2 / T4 remaining lengths, T3 destination pointer, T15 = 1 while the instruction runs (cleared at the end).
            at("movcu_f_chk")
            w(IMM_LD=1, IMM_OFS=1, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=0x1F, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=0x0A, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
            pad(2)
            br(C_ZERO, "cmpc_chk" if _CC else "trap", pol=1)          # cc: the last check goes on to CMPC's (a zero-cycle retarget)
            p.append(word(CONSUME=2))
            call("mc_parse")
            w(**T15_SET)
            pad(1)
            jmp("movcu_fu_loop" if (_FU and not smc_test) else "movcu_u_loop")   # U12 fu: MOVCFU's own copy of the fused loop (placed at the end)
            at("movcu_f_fill")                               # from movcu_u_done's branch: R28 is written; T3 / T4 = the destination pointer / elements left
            w(RA_SEL=0, RCONST=mut.get("mf_fillreg", 26), ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"])     # MDR <- R26 (kept over the loop)
            at("movcu_f_loop")
            w(ASEL=A["RT"], TADDR=2 if mut.get("mf_cnt_t2") else 4, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            pad(2)
            br(C_ZERO, "movcu_f_fin")
            mar_from_temp(1 if mut.get("mf_dst_src") else 3)
            pad(2)
            p.append(word(BUS_OP=2, BUS_SIZE=0, SIZE_SEL=0))             # element write at the destination pointer
            pad(5)
            w(TADDR=4, BSEL=A["RT"], ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
            pad(1)
            w(AGU_BASE=6, TADDR=3, AGU_OFF=3, RES_SEL=RES["AGU"], WR_DST=WR["TEMP"], SIZE_SEL=0)             # pointer += element size
            pad(1)
            jmp("movcu_f_loop")
            at("movcu_f_fin")
            w(ASEL=A["RT"], TADDR=3, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=27)
            w(**T15_CLR)
            jmp("disp")

        if _CC:
            # ---- cc: CMPC.B / CMPC.H (58 / 5A, sub-opcode 0; MAME opCMPSTRB / opCMPSTRH (0, 0), upstream s32_v60 S_STR_*): compare the first
            # min(len1, len2) elements unsigned. First difference: S = (element 1 > element 2), Z = 0. None: S = (len1 > len2), Z = (len1 == len2).
            # R28 = len1 + i * size, R27 = len2 + i * size, i = the index of the difference (or min(len1, len2)) -- MAME and upstream agree (lengths, not
            # addresses). CY and OV unchanged. Operands / lengths: mc_parse (T1 / T3 addresses, T2 / T4 lengths, immediate or register lengths).
            # T5 / T6 = len1 / len2 + elements compared * size (R28 / R27 at either exit), T7 = element 1, then element 1 - element 2.
            def cc_flags(kind):                                  # Z / S only (FLAG_UPD = s, z), from a word-size constant: -1 S, 1 neither, 0 Z
                if kind == "gt":
                    w(ASEL=A["CONST"], RCONST=1, ALU_OP=ALU["NEG"], RES_SEL=RES["ALU"], FLAG_UPD=0b0011, SIZE_SEL=2)
                elif kind == "lt":
                    w(ASEL=A["CONST"], RCONST=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], FLAG_UPD=0b0011, SIZE_SEL=2)
                else:
                    w(ASEL=A["ZERO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], FLAG_UPD=0b0011, SIZE_SEL=2)
            at("cmpc_chk")
            w(IMM_LD=1, IMM_OFS=1, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=0x1F, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
            pad(2)
            br(C_ZERO, "fxk_chk" if _FX and not smc_test else "trap", pol=1)      # sub-opcode != 0 (CMPCF, CMPCS, MOVCFD, ...): trap `opcode` as before; fx: SKPCD.H's check (a zero-cycle retarget)
            p.append(word(CONSUME=2))
            call("mc_parse")
            for ts_, td_ in ((2, 5), (4, 6)):
                w(ASEL=A["RT"], TADDR=ts_, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
                w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=td_)
            at("cmpc_loop")
            w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            pad(2)
            br(C_ZERO, "cmpc_end")
            w(ASEL=A["RT"], TADDR=4, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            pad(2)
            br(C_ZERO, "cmpc_end")
            mar_from_temp(1)
            p.append(word())
            p.append(word(BUS_OP=1, BUS_SIZE=0, SIZE_SEL=0))             # element 1 (operand 1)
            pad(4)
            w(ASEL=A["MDR"], ALU_OP=ALU["ZEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=7)
            mar_from_temp(3)
            p.append(word())
            p.append(word(BUS_OP=1, BUS_SIZE=0, SIZE_SEL=0))             # element 2 (operand 2)
            pad(4)
            w(ASEL=A["MDR"], ALU_OP=ALU["ZEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=7, ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])   # T7 = element 1 - element 2 (SUB = B - A)
            pad(2)
            br(C_ZERO, "cmpc_eq")
            w(ASEL=A["RT"], TADDR=7, BSEL=A["CONST"], RCONST=31, SH_OP=6, RES_SEL=RES["SHIFT"])              # negative (element 1 < element 2)?
            pad(2)
            br(C_ZERO, "cmpc_gt")
            at("cmpc_lt")
            cc_flags("lt")
            jmp("cmpc_fin")
            at("cmpc_gt")
            cc_flags("gt")
            jmp("cmpc_fin")
            at("cmpc_eq")
            for t_ in (1, 3, 5, 6):
                w(AGU_BASE=6, TADDR=t_, AGU_OFF=3, RES_SEL=RES["AGU"], WR_DST=WR["TEMP"], SIZE_SEL=0)         # += element size
                pad(1)
            for t_ in (2, 4):
                w(TADDR=t_, BSEL=A["RT"], ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
                pad(1)
            pad(1)
            jmp("cmpc_loop")
            at("cmpc_end")                                       # min(len1, len2) elements equal: the lengths decide (T2 != 0: len1 > len2)
            w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            pad(2)
            br(C_ZERO, "cmpc_e2")
            jmp("cmpc_gt")
            at("cmpc_e2")
            w(ASEL=A["RT"], TADDR=4, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            pad(2)
            br(C_ZERO, "cmpc_z")
            jmp("cmpc_lt")
            at("cmpc_z")
            cc_flags("eq")
            at("cmpc_fin")
            for tr_, rg_ in ((5, 28), (6, 27)):
                w(ASEL=A["RT"], TADDR=tr_, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=rg_)
            jmp("disp")

        if _BS:
            # ---- bs: MOVBSU / MOVBSD (5B, sub-opcode 8 / 9; MAME opMOVBSU / opMOVBSD, upstream s32_v60 S_BS_MOV*): copy `len` bits from the bit
            # string at operand 1 to the bit string at operand 2, upward from the first bit (MOVBSU) or downward from the last (MOVBSD). Format VIIb:
            # opcode, sub-opcode, operand 1, a length byte (immediate 0..127, or bit 7 set: R[byte & 31]), operand 2. A bit operand is a byte base
            # address and a signed bit offset: d8 / d16 / d32[Rn] (base Rn, offset = the displacement), [Rn] (offset 0), and the double displacements
            # [d[Rn]]d (base = the word at Rn + d1, offset = d2). Every other mode traps `mode` before any register or memory write; the other 5B
            # sub-opcodes trap `opcode` as before. The bit at offset o is bit (o & 7) of the byte at base + floor(o / 8).
            # As the references, the copy is bit by bit on a cached source byte and a cached destination byte: the source byte is read when the
            # string enters it, the destination byte is read when the string enters it and written when the string leaves it or ends. R28 / R27 <-
            # the source / destination byte address of the last bit copied (unchanged when len = 0). Flags unchanged.
            # T1 / T2 source byte address / bit offset, T13 / T14 destination, T8 bits left, T9 / T10 the cached bytes, T11 the step (+1 / -1),
            # T12 0 / -1 (MOVBSD), T5 = -3, T7 scratch. The advance leaves the offsets un-normalised (-1 or 8 = "the string left the byte").
            # No word selects a result-mux input, shifter operation or ALU operation that the image did not use before (the shifter's arithmetic
            # shift by the count -3 in T5 gives offset >> 3; the bit-field unit is not used), so no constant control-store bit starts to vary for it.
            def bs_out(to):                                  # result != 0: the offset T[to] is outside 0..7
                w(ASEL=A["RT"], TADDR=to, BSEL=A["CONST"], RCONST=3, SH_OP=6, RES_SEL=RES["SHIFT"])

            def bs_norm_rd(ta, to, tb):                      # address += offset >> 3 (signed), offset &= 7, read the byte there -> T[tb]
                w(ASEL=A["RT"], TADDR=to, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
                w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=5, SH_OP=6 if mut.get("bs_shr_logical") else 1, RES_SEL=RES["SHIFT"])
                w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=ta, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
                w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"])
                w(ASEL=A["RT"], TADDR=to, BSEL=A["CONST"], RCONST=7, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
                call("src0_rd")
                w(ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=tb)

            at("movbs")
            w(IMM_LD=1, IMM_OFS=1, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])          # sub-opcode bit 0: 1 = MOVBSD
            w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["NEG"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=12)                             # T12 = 0 / -1
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=11)   # T11 = +1 / -1
            w(IMM_LD=1, IMM_OFS=1, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=0x1E, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=mut.get("bs_sub", 8), ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
            pad(2)
            br(C_ZERO, "trap", pol=1)                        # not sub-opcode 8 / 9
            p.append(word(CONSUME=2))
            operand(MS_B6)
            call("bs_op")                                    # MDR = base 1, MAR = base 1 + offset 1
            poll(0, MS_ZERO)
            w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, CONSUME=1, ASEL=A["IMM"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=8)   # T8 = the length byte
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=7, SH_OP=6, RES_SEL=RES["SHIFT"])
            w(ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)                                      # T1 = base 1
            w(ASEL=A["MDR"], BSEL=A["MAR"], ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=2)                         # T2 = offset 1
            fix.append((len(p), "bs_li"))                    # br(C_ZERO, bs_li) that also addresses T8: the register file's index (RIDX) is the temp
            p.append(word(NXT=2, CPOL=0, TADDR=0 if mut.get("bs_ridx_prev") else 8, **cond(C_ZERO)))   # read launched by the word BEFORE the indexed word
            if not mut.get("bs_no_reglen"):
                w(TADDR=8, RIDX=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])                           # bit 7: T8 = R[T8 & 31]
            at("bs_li")
            operand(MS_B5)
            call("bs_op")                                    # MDR = base 2, MAR = base 2 + offset 2
            w(ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=13)                                     # T13 = base 2
            w(ASEL=A["CONST"], RCONST=3, ALU_OP=ALU["NEG"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=5)                            # T5 = -3 (the shift count)
            w(ASEL=A["MDR"], BSEL=A["MAR"], ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=14)                        # T14 = offset 2
            for to_ in (2, 14):                              # MOVBSD starts at the last bit: offset += len - 1 (T12 = -1), else + 0
                w(TADDR=8, BSEL=A["RT"], ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"])
                w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=12, ALU_OP=ALU["PASSA" if mut.get("bs_d_nomask") else "AND"], RES_SEL=RES["ALU"])
                if not mut.get("bs_d_noadj_dst" if to_ == 14 else "bs_d_noadj_src"):
                    w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=to_, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
                else:
                    pad(1)
            # the source enters the loop one byte "behind" (address - 1, offset 8..15), so that the loop's own byte-entry step reads its first byte
            w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=5, SH_OP=1, RES_SEL=RES["SHIFT"])
            w(BSEL=A["RES"], FWD_EN=1, ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
            w(ASEL=A["RT"], TADDR=8, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])                                                          # len = 0: nothing to do
            w(ASEL=A["RT"], TADDR=2, BSEL=A["CONST"], RCONST=7, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=8, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=2)
            br(C_ZERO, "bs_drd", pol=1)
            at("bs_done")
            jmp("disp")

            at("bs_w")                                       # write the destination byte (it is complete, or the string ended in it)
            w(ASEL=A["RT"], TADDR=10, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"])
            mar_from_temp(13)
            w(ASEL=A["RT"], TADDR=8, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])                                                          # bits left?
            if mut.get("bs_no_write"):
                pad(1)
            else:
                p.append(word(BUS_OP=2, BUS_SIZE=0, SIZE_SEL=0))
            pad(1)
            br(C_ZERO, "bs_done")
            pad(3)                                           # no temp read in the five words after the bus word
            at("bs_drd")                                     # the destination enters a byte: normalise, read it
            bs_norm_rd(13, 14, 10)
            at("bs_top")
            bs_out(2)                                        # has the source left its byte?
            w(ASEL=A["RT"], TADDR=13, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=mut.get("bs_r27", 27))   # R27 <- the destination byte address (in a wait word)
            pad(1)
            br(C_ZERO, "bs_cp")
            bs_norm_rd(1, 2, 9)
            at("bs_cp")                                      # T10 bit (T14) <- T9 bit (T2): T10 ^= (((T10 >> T14) ^ (T9 >> T2)) & 1) << T14
            w(ASEL=A["RT"], TADDR=10, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=14, SH_OP=6, RES_SEL=RES["SHIFT"])
            w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=7)
            w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=mut.get("bs_r28", 28))    # R28 <- the source byte address
            w(ASEL=A["RT"], TADDR=9, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=2, SH_OP=6, RES_SEL=RES["SHIFT"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=7, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=mut.get("bs_mask", 1), ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=14, SH_OP=0, RES_SEL=RES["SHIFT"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=10, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
            w(ASEL=A["RT"], TADDR=11, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])                                                          # advance: both offsets += step, bits left -= 1
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=14, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
            if mut.get("bs_no_count"):
                pad(1)
            else:
                w(TADDR=8, BSEL=A["RT"], ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
            w(ASEL=A["RT"], TADDR=11, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=2, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
            bs_out(14)                                       # has the destination left its byte?
            w(ASEL=A["RT"], TADDR=8, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])                                                           # ... is the string over?
            pad(1)
            if mut.get("bs_no_cross_wr"):
                pad(1)
            else:
                br(C_ZERO, "bs_w", pol=1)                    # left the byte: write it
            br(C_ZERO, "bs_top", pol=1)                      # bits left, same destination byte
            jmp("bs_w")                                      # the string ended inside the byte

            at("bs_op")                                      # one bit operand, looked up by the caller: MDR = the byte base, MAR = base + bit offset
            w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=7, SH_OP=6, RES_SEL=RES["SHIFT"])                  # mode byte bit 7
            w(RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"])                                       # MDR = R[mode register] (the base of a displacement mode), in a wait word
            pad(1)
            br(C_ZERO, "trap_mode", pol=1)                   # bank 0: indirect / PC / abs groups; bank 1: stepped, indexed
            br(22, "trap_mode", pol=1)                       # not register-based memory: register direct (bank 1 group 3)
            jmp("ea0")                                       # MAR = the mode's ordinary effective address (a double displacement leaves its pointer in MDR); returns to the caller

        # ---- SETF #cc, <dst byte> (47, Format II): dst <- 1 if condition cc (the operand's low nibble, evaluated on the current flags) else 0.
        # cc = 2 b + k: base condition b (OV, CY, Z, CY|Z, S, true, S^OV, (S^OV)|Z), inverted when k = 1 (as the Bcc condition table). The condition value is
        # built by a binary tree on cc's bits, then the byte goes through the g_mov destination path. Only a #quick cc (others trap `mode`).
        at("g_setf")
        p.append(word(CONSUME=2))
        br(C_F1, "sf_ok1")
        if not mut.get("pl_setf_nod1"):
            br(C_D, "sf_ok1")                                # R-play1: SETF #cc, Rf (F2 D=1; 065DC4 setf #4, R14) -> the condition byte to R[fld1]
        jmp("sf_d0" if _S3B["sf"] else "trap_mode")          # S3-B sf: F2 D=0 (the condition code is R[fld1], the specifier the destination)
        at("sf_ok1")
        operand(MS_B6)
        br(C_QUICK, "sf_ok2")
        jmp("sf_nq" if _S3B["sf"] else "trap_mode")          # S3-B sf: a condition code that is not #quick (register, immediate, memory)
        at("sf_ok2")
        w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, CONSUME=1, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=15, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)   # T1 = cc
        pad(3)

        def sf_bit(k, target):                           # branch to `target` when bit k of T1 is set
            w(ASEL=A["RT"], TADDR=1, BSEL=A["CONST"], RCONST=1 << k, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
            pad(2)
            br(C_ZERO, target, pol=1)

        at("sf_tree")
        sf_bit(3, "sf_b4")                               # b = cc >> 1, bits (b2 b1 b0) = cc bits 3..1
        sf_bit(2, "sf_b2")
        sf_bit(1, "sf_b1")
        # b = 0 (OV)
        br(5, "sf_one")
        jmp("sf_zero")
        at("sf_b1")                                      # b = 1 (CY)
        br(3, "sf_one")
        jmp("sf_zero")
        at("sf_b2")
        sf_bit(1, "sf_b3")
        br(2, "sf_one")                                  # b = 2 (Z)
        jmp("sf_zero")
        at("sf_b3")                                      # b = 3 (CY | Z)
        br(3, "sf_one")
        br(2, "sf_one")
        jmp("sf_zero")
        at("sf_b4")
        sf_bit(2, "sf_b6")
        sf_bit(1, "sf_b5")
        br(4, "sf_one")                                  # b = 4 (S)
        jmp("sf_zero")
        at("sf_b5")                                      # b = 5 (true)
        jmp("sf_one")
        at("sf_b6")
        sf_bit(1, "sf_b7")
        br(4, "sf_s1")                                   # b = 6 (S ^ OV)
        br(5, "sf_one")
        jmp("sf_zero")
        at("sf_s1")
        br(5, "sf_zero")
        jmp("sf_one")
        at("sf_b7")                                      # b = 7 ((S ^ OV) | Z)
        br(2, "sf_one")
        br(4, "sf_s1")
        br(5, "sf_one")
        jmp("sf_zero")
        at("sf_one")
        w(ASEL=A["CONST"], RCONST=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=2)
        jmp("sf_fin")
        at("sf_zero")
        w(ASEL=A["CONST"], RCONST=0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=2)
        at("sf_fin")
        pad(3)
        w(ASEL=A["RT"], TADDR=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=2, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)          # T0 = the condition byte (0 / 1)
        if _S3B["sf"]:
            # S3-B sf: wait, wait, F1 branch becomes wait, F1 branch, D branch. The F1 path executes wait, branch, jump (three words, as before) and
            # the D=1 path wait, branch, branch, then its write word (as before); F2 D=0 falls through to the destination specifier.
            pad(1)
            br(C_F1, "sf_f1_w")
            br(C_D, "sf_wr1")
            operand(MS_B6)
            pad(1)
            jmp("s3_wo")
            at("sf_f1_w")
            jmp("sf_f1_tail")
        else:
            pad(2)
            br(C_F1, "sf_f1_tail")                           # R-play1: the last wait word became this branch (same cycle count for F1)
        at("sf_wr1")
        jmp("disp", TADDR=T0, ASEL=A["RT"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], SIZE_SEL=2 if mut.get("pl_setf_word") else 1, BE_MODE=0, WR_DST=WR["GPR"], WR_ASEL=1)     # F2 D=1: R[fld1].b <- the condition byte
        at("sf_f1_tail")
        operand(MS_B5)
        jmp("gf_dst")
        if _S3B["sf"]:
            at("sf_d0")
            w(RA_SEL=1, ASEL=A["RA"], BSEL=A["CONST"], RCONST=15, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)      # T1 = R[fld1] & 15
            pad(3)
            jmp("sf_tree")
            at("sf_nq")
            call("src0_b")                                   # T0 = the condition operand (register, immediate, memory), consumed
            pad(3)
            w(ASEL=A["RT"], TADDR=T0, BSEL=A["CONST"], RCONST=15, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)                               # T1 = cc
            pad(3)
            jmp("sf_tree")
        if any(_S3B.values()) or _S3C["st"]:
            # ---- S3-B shared write-only tail: the specifier has been looked up, T0 holds the value: register destination, or memory through the cv store
            at("s3_wo")
            br(C_REGDIR, "gf_c_wo0")
            br(C_IMM, "trap_immdest")
            jmp("cv_mem")
        if _S3B["rv"]:
            # ---- S3-B rv: RVBIT (08; MAME opRVBIT): destination byte <- the source byte with its bits reversed (the shifter's op 4); flags unchanged
            rvb = dict(BSEL=A["CONST"], RCONST=0, SH_OP=4, RES_SEL=RES["SHIFT"])
            at("g_rvbit")
            p.append(word(CONSUME=2))
            br(C_F1, "rv_f1")
            br(C_D, "rv_d1")
            w(RA_SEL=1, ASEL=A["RA"], WR_DST=WR["TEMP"], TADDR=T0, **rvb)                                    # F2 D=0: T0 = rev(R[fld1])
            operand(MS_B6)
            pad(1)
            jmp("s3_wo")
            at("rv_d1")                                                                                      # F2 D=1: <src> -> R[fld1]
            call("src0")
            pad(3)
            w(ASEL=A["RT"], TADDR=T0, **rvb)
            jmp("disp", ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], SIZE_SEL=1, BE_MODE=0, WR_DST=WR["GPR"], WR_ASEL=1)
            at("rv_f1")
            call("src0")
            pad(3)
            w(ASEL=A["RT"], TADDR=T0, WR_DST=WR["TEMP"], **rvb)
            operand(MS_B5)
            pad(1)
            jmp("s3_wo")
        if _S3B["gp"]:
            # ---- S3-B gp: GETPSW to memory (F6, and F7 with a bank-1 memory operand): the PSW word through the cv store (dispatch sizes = word)
            at("gp_mem")
            w(ASEL=A["PSW"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)
            jmp("cv_mem")
        if _S3B["xc"]:
            # ---- S3-B xc: XCH.B / .H / .W in the two-specifier format with a MEMORY first operand (MAME opXCHB/H/W): both operands are read, then written
            # swapped. A register first operand in this format still traps `mode` (its register number is gone once the second specifier is at the head).
            at("xch_f1")
            operand(MS_B6)
            br(C_REGDIR, "trap_mode")
            br(C_IMM, "trap_mode")
            call("ea0")
            p.append(word())
            p.append(word(BUS_OP=1, BUS_SIZE=0, SIZE_SEL=0))
            pad(4)
            w(ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)             # T0 = operand 1
            w(ASEL=A["MAR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=2)              # T2 = its address
            operand(MS_B5)
            br(C_REGDIR, "xf_reg")
            br(C_IMM, "trap_immdest")
            call("ea1")
            p.append(word())
            p.append(word(BUS_OP=1, BUS_SIZE=0, SIZE_SEL=1))
            pad(4)
            w(ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)              # T1 = operand 2
            w(TADDR=T0, ASEL=A["RT"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"])
            pad(2)
            p.append(word(BUS_OP=2, BUS_SIZE=0, SIZE_SEL=1))                                                   # operand 2 <- operand 1
            pad(5)
            at("xf_wr1")
            w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"])
            w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"])
            pad(2)
            p.append(word(BUS_OP=2, BUS_SIZE=0, SIZE_SEL=0))                                                   # operand 1 <- operand 2
            jmp("disp")
            at("xf_reg")
            w(RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)     # T1 = R[mreg]
            pad(3)
            w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=3, CONSUME=1, SIZE_SEL=1, BE_MODE=0)   # R[mreg] <- operand 1
            jmp("xf_wr1")
        if _S3B["js"]:
            # ---- S3-B js: JSR dd8 / dd16 / dd32[Rn] (E9, bank 1): target = the effective address ([Rn + d1] + d2, through ea0); return address = ipc + 4 / 6 / 10.
            # [Rn+], [-Rn] and an index prefix on a base other than disp32[PC] still trap `mode`.
            at("jsr_dd")
            for g_, ln_ in ((0, 4), (1, 6), (2, 10)):
                chk_hi3(0, g_, f"jsr_dd{g_ + 1}" if g_ < 2 else "trap_mode")
                w(ASEL=A["PC"], BSEL=A["CONST"], RCONST=ln_, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)
                if g_ < 2:
                    jmp("jsr_dd_go")
                    at(f"jsr_dd{g_ + 1}")
            at("jsr_dd_go")
            call("ea0")
            pad(3)
            w(ASEL=A["MAR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)              # T1 = the target
            pad(3)
            jmp("jsr_tail")
        if _S3B["up"]:
            # ---- S3-B up: UPDPSW.W / .H in the single-specifier format: D=0: v = R[fld1], m = the specifier; D=1: v = the specifier, m = R[fld1]
            at("up_f2")
            br(C_D, "up_d1")
            call("src0")                                                                                       # T0 = m
            pad(3)
            w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)    # T1 = m
            w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)   # T0 = v = R[fld1]
            pad(1)
            jmp("up_go")
            at("up_d1")
            call("src0")                                                                                       # T0 = v
            w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)    # T1 = m = R[fld1]
            pad(1)
            jmp("up_go")

        if _S3C["ld"]:
            # ---- S3-C ld: LDPR (12) general forms. T0 = the value (operand 1, a word; a memory source loads the VALUE, as the upstream RTL does), T1 = the
            # register ID (operand 2, a word). ld_chk: the ID must be below 32 and not reserved / invalid (bit T1 of LDPR_INVALID clear), else trap `regid`;
            # then privileged[T1] <- T0 through the temp-indexed write address. Only the shadow slot is written: R31 never moves.
            mv_ = dict(ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            at("ld_s")                                                                                         # F1, a source that is not #imm (looked up)
            call("src0_b")
            call("src1")
            jmp("ld_chk")
            at("ld_i")                                                                                         # F1, #imm source in T0; the ID specifier is looked up
            call("src1_b")
            jmp("ld_chk")
            at("ld_f2")
            p.append(word(CONSUME=2))
            br(C_D, "ld_d1")
            call("src0")                                                                                       # D=0: value = R[fld1], ID = the specifier
            pad(3)
            w(ASEL=A["RT"], TADDR=T0, **mv_)
            w(ASEL=A["RES"], FWD_EN=1, WR_DST=WR["TEMP"], TADDR=1, **mv_)                                      # T1 = the ID
            w(RA_SEL=1, ASEL=A["RA"], WR_DST=WR["TEMP"], TADDR=T0, **mv_)                                      # T0 = R[fld1]
            jmp("ld_chk")
            at("ld_d1")
            call("src0")                                                                                       # D=1: value = the specifier, ID = R[fld1]
            w(RA_SEL=1, ASEL=A["RA"], WR_DST=WR["TEMP"], TADDR=1, **mv_)
            at("ld_chk")
            assert LDPR_INVALID == ((7 << 19) | 31) << 10
            w(ASEL=A["CONST"], RCONST=7, **mv_)
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=19, SH_OP=0, RES_SEL=RES["SHIFT"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=mut.get("s3c_ld_or", 31), ALU_OP=ALU["OR"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=10, SH_OP=0, RES_SEL=RES["SHIFT"])            # the bitmap of reserved / invalid IDs
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1, SH_OP=6, RES_SEL=RES["SHIFT"])                  # >> ID (count = its low byte)
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
            pad(2)
            if not mut.get("s3c_ld_no_bitmap"):
                br(C_ZERO, "trap_regid", pol=1)
            w(ASEL=A["RT"], TADDR=1, BSEL=A["CONST"], RCONST=mut.get("s3c_ld_range", 5), SH_OP=6, RES_SEL=RES["SHIFT"])   # ID >> 5: zero for 0..31
            pad(2)
            if not mut.get("s3c_ld_no_range"):
                br(C_ZERO, "trap_regid", pol=1)
            w(ASEL=A["RT"], TADDR=1 if mut.get("s3c_ld_val_id") else T0, **mv_)                                # the value ...
            w(ASEL=A["RES"], FWD_EN=1, TADDR=T0 if mut.get("s3c_ld_idx_t0") else 1, **mv_)                     # ... carried one word while rt_data <- T1 (the index)
            w(ASEL=A["RES"], FWD_EN=1, TADDR=1, RIDX=1, WR_DST=WR["GPR" if mut.get("s3c_ld_gpr") else "PRIV"], **mv_)   # privileged[T1] <- the value
            jmp("disp")
        if _S3C["st"]:
            # ---- S3-C st: STPR (02): destination word <- privileged[ID], ID = operand 1 (a word). The privileged read address is a microcode constant, so
            # the ID is compared with each supported one (a pipelined chain: every word tests one ID and branches on the result three words back) and the
            # matching one-word reader returns the slot in T0. Anything else traps `regid`. The slot is read, never the live stack pointer.
            mv_ = dict(ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            at("g_stpr")
            if not mut.get("s3c_st_no_priv"):
                br(C_PRIV, "trap_priv")
            p.append(word(CONSUME=2))
            br(C_F1, "st_f1")
            br(C_D, "st_d1")
            w(RA_SEL=1, ASEL=A["RA"], WR_DST=WR["TEMP"], TADDR=T0, **mv_)                                      # F2 D=0: ID = R[fld1], destination = the specifier
            pad(2)
            call("st_tree")
            operand(MS_B6)
            pad(1)
            jmp("s3_wo")
            at("st_d1")                                                                                        # F2 D=1: ID = the specifier, destination = R[fld1]
            call("src0")
            pad(2)
            call("st_tree")
            pad(3)
            jmp("disp", ASEL=A["RT"], TADDR=T0, WR_DST=WR["GPR"], WR_ASEL=1, **mv_)
            at("st_f1")                                                                                        # two specifiers
            call("src0")
            pad(2)
            call("st_tree")
            operand(MS_B5)
            pad(1)
            jmp("s3_wo")
            at("st_tree")
            ids_ = STPR_IDS
            for i_ in range(len(ids_) + 3):
                f_ = dict(ASEL=A["RT"], TADDR=T0, BSEL=A["CONST"], RCONST=ids_[i_], ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"]) if i_ < len(ids_) else {}
                if i_ >= 3:
                    fix.append((len(p), f"st_r{ids_[i_ - 3]}"))
                    p.append(word(NXT=2, CPOL=0, SIZE_SEL=2, BE_MODE=1, **cond(C_ZERO), **f_))
                else:
                    w(**f_)
            jmp("trap_regid")
            for k_ in ids_:
                at(f"st_r{k_}")
                ret(ASEL=A["RP"], RCONST=mut.get("s3c_st_rd", {}).get(k_, k_), WR_DST=WR["TEMP"], TADDR=T0, SIZE_SEL=2, BE_MODE=1, **mv_)

        # ====================================================================================================================
        # B3 (CPU batch 3): ROTC.W, MULU.W, TEST1, XCHW (production builds only; same exploratory standard).
        # ====================================================================================================================
        # ---- ROTC.W #count, Rn (9D, F2 D=1, register destination only): rotate through carry (33 bits). count > 0: that many left rotations
        # through CY (ADDC v + v + CY: carry out = bit 31); count < 0 with |count| <= 33: 33 - |count| left rotations (the same rotation, MAME's
        # right rotate); other negative counts trap `mode`; count = 0: CY <- 0. OV <- 0, S / Z from the result, CY from the last rotation.
        at("g_rotc")
        p.append(word(CONSUME=2))
        br(C_F1, "trap_mode")
        br(C_D, "rotc_d1")
        jmp("trap_mode")
        at("rotc_d1")
        call("src0")                                     # T0 = the count byte
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)      # T1 = the value (R[fld1])
        pad(3)
        w(ASEL=A["RT"], TADDR=0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "rotc_zero")
        w(IMM_LD=0, ASEL=A["RT"], TADDR=0, BSEL=A["CONST"], RCONST=7, SH_OP=6, RES_SEL=RES["SHIFT"])        # count >> 7: the sign
        pad(2)
        br(C_ZERO, "rotc_pos")                           # zero: positive
        # negative: m = 256 - count (byte NEG); iterations = 33 - m (must be >= 0)
        br(17, "rotc_negb")                              # R-post1: ROTC.B (fmt[8]): a 9-bit ring, iterations = 9 - m
        w(ASEL=A["RT"], TADDR=0, ALU_OP=ALU["NEG"], SIZE_SEL=3, RCONST=0, RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=31, ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"])      # 31 - m
        at("rotc_neg2")
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=2, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"])        # + 2
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=2)    # T2 = 33 - m
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=31, SH_OP=6, RES_SEL=RES["SHIFT"])               # sign of 33 - m
        pad(2)
        br(C_ZERO, "rotc_loop_start", pol=0)             # non-negative: go
        jmp("trap_mode")
        at("rotc_negb")
        w(ASEL=A["RT"], TADDR=0, ALU_OP=ALU["NEG"], SIZE_SEL=3, RCONST=0, RES_SEL=RES["ALU"])
        jmp("rotc_neg2", ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=7, ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"], SIZE_SEL=2, BE_MODE=1)      # 7 - m (+ 2 = 9 - m)
        at("rotc_pos")
        w(ASEL=A["RT"], TADDR=0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=2)    # T2 = count
        pad(3)
        at("rotc_loop_start")
        pad(2)
        at("rotc_loop")
        w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "rotc_fin")
        w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["ADDC"], FLAG_UPD=0b1000, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"],
          SIZE_SEL=2 if mut.get("rp_rotc_word") else 1)                                                                                      # T1 = 2 T1 + CY; CY <- the top bit (R-post1: size2)
        w(TADDR=2, BSEL=A["RT"], ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        pad(4)
        jmp("rotc_loop")
        at("rotc_fin")
        w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=1, SIZE_SEL=1, BE_MODE=0)   # R <- T1; OV 0, S, Z (R-post1: size2 lanes)
        jmp("disp")
        at("rotc_zero")                                  # count 0: CY <- 0, S / Z / OV from the (unchanged) value
        w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], FLAG_UPD=0b1111, RES_SEL=RES["ALU"], SIZE_SEL=1)
        jmp("disp")

        # ---- MULU.W <src>, Rn (95, F2 D=1, register destination): Rn <- low 32 bits of Rn * src (unsigned); Z, S from the low word, OV = (the high
        # word != 0); CY unchanged. Other forms trap `mode`.
        def mulu_tail(tag, rb_sel, wr_asel, consume, signed=0):
            w(ASEL=A["RT"], TADDR=T0, RB_SEL=rb_sel, BSEL=A["RB"], MD_START=1, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], **({"MD_SIGNED": 1} if signed else {}))
            pad(5)
            here_ = len(p)
            p.append(word(NXT=2, CPOL=1, JADDR=here_, **cond(9)))     # wait while the multiplier is busy
            w(ASEL=A["MDLO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
            w(ASEL=A["MDHI"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=2)
            pad(3)
            w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=wr_asel, CONSUME=consume)
            w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            pad(2)
            br(C_ZERO, "disp")                           # high word zero: OV stays 0
            w(ASEL=A["PSW"], BSEL=A["CONST"], RCONST=4, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"], WR_DST=WR["PSW"])      # OV <- 1
            jmp("disp")

        if _S1:
            # ==== V60 S1 (from P1.1 / P1.2): the multiply family on the generic operand machinery =====================================
            # One routine for MUL / MULU .B .H .W in every operand form (F2 D=1, F2 D=0, F1; register or memory destination). The operand handling is
            # g_gen's (src0, the specifier lookup, ea1, the memory read and gf_rmw_wr's store); one shared core does the multiply and the flags.
            # Dispatch fmt: sizes as usual; fmt[8] (ucond 17) = byte, fmt[10] (ucond 19) = word, fmt[11] (ucond 20) = signed.
            # MAME opMULB / H / W, opMULUB / UH / UW: operand 2 <- the low size bits of the product of the size-extended operands; Z S from it;
            # OV = (the product above the size) != 0 (b / h: bits 31..size of the 32-bit product; w: the high word); CY unchanged.
            at("g_mulg")
            p.append(word(CONSUME=2))
            br(C_F1, "mg_f1")
            br(C_D, "mg_d1")
            w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)     # F2 D=0: T0 = R[fld1] (the multiplier)
            operand(MS_B6)
            at("mg_dst")
            br(C_REGDIR, "mg_dreg")
            br(C_IMM, "trap_immdest")
            call("ea1")
            p.append(word())
            p.append(word(BUS_OP=1, BUS_SIZE=0, SIZE_SEL=1))                                                    # read operand 2
            pad(4)
            mdr_to_temp(1)
            call("ar_core")
            jmp("gf_rmw_wr", ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], SIZE_SEL=1, WR_DST=WR["MDR"])
            at("mg_dreg")
            w(RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
            call("ar_core")
            jmp("disp", ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], SIZE_SEL=1, BE_MODE=0, WR_DST=WR["GPR"], WR_ASEL=3, CONSUME=1)
            at("mg_d1")
            call("src0")
            pad(3)
            w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
            call("ar_core")
            jmp("disp", ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], SIZE_SEL=1, BE_MODE=0, WR_DST=WR["GPR"], WR_ASEL=1)
            at("mg_f1")
            call("src0")
            operand(MS_B5)
            jmp("mg_dst")
            # the cores: in T0 = operand 1, T1 = operand 2 (both raw); out T1 = the result (its low size bits are written by the caller), Z S OV set
            at("ar_core")
            br(18, "dv_core")                                                                                   # fmt[9]: the divide / remainder family
            at("mg_core")
            br(20, "mg_sg")
            for sg_ in (0, 1):
                if sg_:
                    at("mg_sg")
                ex_ = ALU["SEXT" if sg_ else "ZEXT"]
                w(ASEL=A["RT"], TADDR=T0, ALU_OP=ex_, SIZE_SEL=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
                if "addc" in _C1GEN:                                                                            # P1.2: ADDC / SUBC = fmt[8] and fmt[10] both set; the test sits in wait words,
                    br(19, f"mg_q{sg_}")                                                                        # so no multiply pays for it
                    pad(2)
                    at(f"mg_j{sg_}")
                else:
                    pad(3)
                w(ASEL=A["RT"], TADDR=1, ALU_OP=ex_, SIZE_SEL=0, RES_SEL=RES["ALU"])
                w(ASEL=A["RT"], TADDR=T0, BSEL=A["RES"], FWD_EN=1, MD_START=1, MD_SIGNED=sg_, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"])
                if not sg_:
                    jmp("mg_wait")
            at("mg_wait")
            pad(5)
            here_ = len(p)
            p.append(word(NXT=2, CPOL=1, JADDR=here_, **cond(9)))                                               # wait while the multiplier is busy
            w(ASEL=A["MDLO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
            w(ASEL=A["MDHI"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=2)
            pad(3)
            w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, SIZE_SEL=1, RES_SEL=RES["ALU"])      # Z S from the sized result, OV <- 0
            br(19, "mg_ovw")
            br(17, "mg_ovb")
            jmp("mg_ovt", ASEL=A["RT"], TADDR=1, BSEL=A["CONST"], RCONST=16, SH_OP=6, RES_SEL=RES["SHIFT"], SIZE_SEL=2, BE_MODE=1)
            at("mg_ovb")
            jmp("mg_ovt", ASEL=A["RT"], TADDR=1, BSEL=A["CONST"], RCONST=8, SH_OP=6, RES_SEL=RES["SHIFT"], SIZE_SEL=2, BE_MODE=1)
            at("mg_ovw")
            w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            at("mg_ovt")
            w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            pad(2)
            br(C_ZERO, "mg_ret")
            w(ASEL=A["PSW"], BSEL=A["CONST"], RCONST=4, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"], WR_DST=WR["PSW"])  # OV <- 1
            at("mg_ret")
            ret()
            if "addc" in _C1GEN:
                # ---- P1.2 ADDC / SUBC core (MAME opADDCB/H/W, opSUBCB/H/W): operand 2 <- operand 2 +/- operand 1 +/- CY at the instruction's size; all four flags.
                for sg_, an_ in ((0, "ADDC"), (1, "SUBC")):
                    at(f"mg_q{sg_}")
                    br(17, f"ac_core{sg_}")
                    jmp(f"mg_j{sg_}")                                                                           # a word multiply: back in step
                    at(f"ac_core{sg_}")
                    pad(1)
                    w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
                    w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1, ALU_OP=ALU[an_], FLAG_UPD=0b1111, SIZE_SEL=1, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
                    jmp("bt_ret")
            # ---- P1.1 divide / remainder core. Dispatch fmt: fmt[9] (ucond 18) = this family, fmt[8] (ucond 17) = REM, fmt[11] (ucond 20) = signed.
            # MAME opDIVB/H/W, opDIVUB/UH/UW, opREMB/H/W, opREMUB/UH/UW: the result starts as operand 2; a nonzero divisor replaces it by the size-wide
            # quotient / remainder; signed DIV of the most negative value by -1 leaves it and sets OV; Z S from the result; OV = 0 otherwise; CY unchanged.
            # Signed DIV by -1 is done as a sized NEG: it gives the quotient and exactly that OV, without a size-dependent constant.
            at("dv_core")
            if "bit" in _C1GEN:
                br(19, "bt_core")                                                                               # fmt[10] with fmt[9]: the bit family
            br(20, "dv_sg")
            w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["ZEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
            pad(2)
            br(C_ZERO, "dv_keep")                                                                               # divisor 0
            w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["ZEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"])
            w(ASEL=A["RT"], TADDR=T0, BSEL=A["RES"], FWD_EN=1, MD_START=1, MD_SIGNED=0, ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"])
            jmp("dv_wait")
            at("dv_sg")
            w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["SEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
            pad(2)
            br(C_ZERO, "dv_keep")
            br(17, "dv_sgo")                                                                                    # REM: no -1 case (MAME: OV = 0)
            w(BSEL=A["RT"], TADDR=T0, ALU_OP=ALU["INC"], RES_SEL=RES["ALU"])
            pad(2)
            br(C_ZERO, "dv_m1")                                                                                 # divisor == -1
            at("dv_sgo")
            w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["SEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"])
            w(ASEL=A["RT"], TADDR=T0, BSEL=A["RES"], FWD_EN=1, MD_START=1, MD_SIGNED=1, ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"])
            at("dv_wait")
            pad(5)
            here_ = len(p)
            p.append(word(NXT=2, CPOL=1, JADDR=here_, **cond(9)))                                               # wait while the divider is busy
            br(17, "dv_rem")
            w(ASEL=A["MDLO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
            jmp("dv_fl")
            at("dv_rem")
            w(ASEL=A["MDHI"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
            at("dv_fl")
            pad(3)
            at("dv_keep")
            w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, SIZE_SEL=1, RES_SEL=RES["ALU"])      # Z S from the sized result, OV <- 0
            ret()
            if "bit" in _C1GEN:
                # ---- P1.2 bit core: SET1 / CLR1 / NOT1 <bit>, <word> in every operand form. fmt[9] and fmt[10] = this family; fmt[8] (ucond 17) = CLR1,
                # fmt[11] (ucond 20) = NOT1. MAME opSET1 / opCLR1 / opNOT1: CY <- the bit (number mod 32) before the change, Z <- not CY; S, OV unchanged.
                at("bt_core")
                w(ASEL=A["RT"], TADDR=T0, BSEL=A["CONST"], RCONST=31, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
                pad(3)
                w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
                w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=T0, SH_OP=6, RES_SEL=RES["SHIFT"])
                w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["AND"], FLAG_UPD=0b0001, RES_SEL=RES["ALU"])
                w(ASEL=A["RES"], FWD_EN=1, BSEL=A["ZERO"], ALU_OP=ALU["SUB"], FLAG_UPD=0b1000, RES_SEL=RES["ALU"])
                w(ASEL=A["CONST"], RCONST=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
                w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=T0, SH_OP=0, RES_SEL=RES["SHIFT"])
                w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=2)      # T2 = 1 << bit
                br(17, "bt_clr")
                br(20, "bt_not")
                pad(1)
                w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
                w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
                jmp("bt_ret")
                at("bt_not")
                pad(1)
                w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
                w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
                jmp("bt_ret")
                at("bt_clr")
                pad(2)
                w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["NOT"], RES_SEL=RES["ALU"])
                w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
            at("bt_ret")                                                                                        # shared return tail of the ADDC / SUBC and bit cores
            pad(2)
            ret()
            at("dv_m1")
            w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["NEG"], FLAG_UPD=0b0111, SIZE_SEL=1, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
            pad(2)
            ret()

        if _SH:
            # ==== P1.2: the generic shift / rotate path =========================================================================================
            # Every form the form-at-a-time routines (g_shl, g_rot, g_sha, g_shah) do not implement falls through to here instead of trapping; ROTC is
            # dispatched here outright. The operand handling is g_mulg's, word for word; sh_core does the operation: in T0 = the count operand (raw),
            # T1 = the value (raw); out T1 = the result (the caller writes its low size bits), flags set. The kind is in the dispatch fmt:
            # fmt[10] (ucond 19) = rotate, fmt[11] (ucond 20) = SHA / ROTC; ROTC also carries fmt[8] = byte, fmt[9] (ucond 18) = word (the ring length).
            # SHL / SHA / ROT use the same shifter words as the existing forms, so every form of an instruction behaves alike.
            at("g_shg")
            p.append(word(CONSUME=2))
            br(C_F1, "sg_f1")
            br(C_D, "sg_d1")
            at("sg_d0")
            w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)     # F2 D=0: T0 = R[fld1] (the count)
            operand(MS_B6)
            at("sg_dst")
            br(C_REGDIR, "sg_dreg")
            br(C_IMM, "trap_immdest")
            call("ea1")
            p.append(word())
            p.append(word(BUS_OP=1, BUS_SIZE=0, SIZE_SEL=1))                                                    # read operand 2
            pad(4)
            mdr_to_temp(1)
            call("sh_core")
            jmp("gf_rmw_wr", ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], SIZE_SEL=1, WR_DST=WR["MDR"])
            at("sg_dreg")
            w(RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
            call("sh_core")
            jmp("disp", ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], SIZE_SEL=1, BE_MODE=0, WR_DST=WR["GPR"], WR_ASEL=3, CONSUME=1)
            at("sg_d1")
            call("src0")
            pad(3)
            w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
            call("sh_core")
            jmp("disp", ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], SIZE_SEL=1, BE_MODE=0, WR_DST=WR["GPR"], WR_ASEL=1)
            at("sg_f1")
            call("src0")
            operand(MS_B5)
            jmp("sg_dst")
            at("sg_d0m")                                                                                        # from a D=0 routine after its own specifier lookup
            w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)
            jmp("sg_dst")

            at("sh_core")
            br(20, "sh_k1")
            br(19, "sh_rot")
            for nm_, op_ in (("sh_shl", 0), ("sh_rot2", 2)):                                                    # SHL; ROT with a non-zero count
                at(nm_)
                w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
                jmp("sh_wr", ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=T0, SH_OP=op_, RES_SEL=RES["SHIFT"], FLAG_UPD=0b1100, SIZE_SEL=1)
            at("sh_wr")                                                                                         # entered by a jump WORD that is itself the shifter word (result bypass)
            w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], FLAG_UPD=0b0011, SIZE_SEL=1, WR_DST=WR["TEMP"], TADDR=1)
            pad(2)
            ret()
            at("sh_rot")                                                                                        # MAME opROTB/H/W: a zero count clears CY
            w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["ZEXT"], SIZE_SEL=3, RCONST=0, RES_SEL=RES["ALU"])
            pad(2)
            br(C_ZERO, "sh_cnt0")
            jmp("sh_rot2")
            at("sh_cnt0")                                                                                       # the value unchanged; CY = OV = 0, S Z from it
            w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], FLAG_UPD=0b1111, SIZE_SEL=1, RES_SEL=RES["ALU"])
            ret()
            at("rot_d1z")
            jmp("disp", RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], FLAG_UPD=0b1111, SIZE_SEL=1, RES_SEL=RES["ALU"])
            at("rot_f1z")
            jmp("gf_rmw_wr", ASEL=A["MDR"], ALU_OP=ALU["PASSA"], FLAG_UPD=0b1111, SIZE_SEL=1, RES_SEL=RES["ALU"], WR_DST=WR["MDR"])
            at("sh_k1")
            br(19, "rc_core")
            # SHA (the g_shah scheme): OV from a pass with count - 1, CY from the pass with count, S Z from the size-masked result
            w(TADDR=T0, BSEL=A["RT"], ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
            pad(3)
            w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=T0, SH_OP=1, RES_SEL=RES["SHIFT"], FLAG_UPD=0b0100, SIZE_SEL=1)
            w(TADDR=T0, BSEL=A["RT"], ALU_OP=ALU["INC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
            pad(3)
            w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            jmp("sh_wr", ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=T0, SH_OP=1, RES_SEL=RES["SHIFT"], FLAG_UPD=0b1000, SIZE_SEL=1)
            # ---- ROTC, every size and count (MAME opROTCB/H/W): count > 0: that many left rotations through CY; count < 0: -count right rotations,
            # done as the equivalent number of left ones on the ring of size + 1 bits (the smallest L >= 1 with L = count + k * ring); count = -128:
            # nothing rotates (MAME's int8 negation leaves -128, so its loop does not run) and CY is kept; count = 0: CY <- 0. OV <- 0, S Z from the value.
            at("rc_core")
            w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["SEXT"], SIZE_SEL=3, RCONST=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])       # T0 = the count, sign-extended
            pad(2)
            br(C_ZERO, "sh_cnt0")
            w(ASEL=A["RT"], TADDR=T0, BSEL=A["CONST"], RCONST=31, SH_OP=6, RES_SEL=RES["SHIFT"], SIZE_SEL=2)               # its sign
            pad(2)
            br(C_ZERO, "rc_pos")
            w(ASEL=A["RT"], TADDR=T0, BSEL=A["CONST"], RCONST=25, SH_OP=0, RES_SEL=RES["SHIFT"], SIZE_SEL=2)               # count << 25: zero only for -128
            pad(2)
            br(C_ZERO, "rc_fin")
            w(TADDR=T0, BSEL=A["RT"], ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])                            # x = count - 1 (< 0)
            pad(3)
            at("rc_mod")                                                                                                   # x += ring until x >= 0
            br(17, "rc_ring9")
            br(18, "rc_ring33")
            w(ASEL=A["CONST"], RCONST=17, BSEL=A["RT"], TADDR=T0, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
            jmp("rc_sgn")
            at("rc_ring9")
            w(ASEL=A["CONST"], RCONST=9, BSEL=A["RT"], TADDR=T0, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
            jmp("rc_sgn")
            at("rc_ring33")
            w(ASEL=A["CONST"], RCONST=31, BSEL=A["RT"], TADDR=T0, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=2, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)
            pad(1)
            at("rc_sgn")                                                                                                   # the sign of x, read back from T0 (no result bypass across the jumps)
            pad(2)
            w(ASEL=A["RT"], TADDR=T0, BSEL=A["CONST"], RCONST=31, SH_OP=6, RES_SEL=RES["SHIFT"], SIZE_SEL=2)
            pad(2)
            br(C_ZERO, "rc_mod", pol=1)                                                                                    # still negative
            w(TADDR=T0, BSEL=A["RT"], ALU_OP=ALU["INC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])                            # L = x + 1
            pad(1)
            at("rc_pos")
            pad(2)
            at("rc_loop")                                                                                                  # T0 = the left rotations still to do
            w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            pad(2)
            br(C_ZERO, "rc_fin")
            w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["ADDC"], FLAG_UPD=0b1000, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], SIZE_SEL=1)   # T1 = 2 T1 + CY; CY <- the top bit
            w(TADDR=T0, BSEL=A["RT"], ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
            pad(2)
            jmp("rc_loop")
            at("rc_fin")
            w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, SIZE_SEL=1, RES_SEL=RES["ALU"])                 # OV 0, S, Z; CY from the last rotation
            ret()

        if _CV:
            # ==== P1.2: the missing MOVS / MOVT forms (MAME opMOVSBH/BW/HW, opMOVTHB/WB/WH) ==========================================================
            # The value is converted in T0 (MOVS: sign-extended from size1; MOVT: that, truncated to size2 with OV = the discarded bits are not the
            # sign extension, other flags unchanged); a register destination is written in place, a memory one through g_gen's MOV store.
            mt_ov = dict(ALU_OP=ALU["TRUNC"], FLAG_UPD=0b0100, SIZE_SEL=1, RES_SEL=RES["ALU"])
            at("movs_f1r")                                                                                      # MOVS F1 <src>, Rn
            w(TADDR=T0, ASEL=A["RT"], ALU_OP=ALU["SEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"])
            jmp("disp", ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], SIZE_SEL=1, BE_MODE=0, WR_DST=WR["GPR"], WR_ASEL=3, CONSUME=1)
            at("movs_d0m")                                                                                      # MOVS Rf, <memory> (F2 D=0)
            br(C_IMM, "trap_immdest")
            w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["SEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)
            at("cv_mem")
            call("ea1")
            p.append(word())
            jmp("gf_b_wo0")
            at("mt_f2")
            br(C_D, "mt_d1")
            w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["SEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"])                       # MOVT Rf, <register | memory> (F2 D=0)
            w(ASEL=A["RES"], FWD_EN=1, WR_DST=WR["TEMP"], TADDR=T0, **mt_ov)
            operand(MS_B6)
            pad(1)
            br(C_REGDIR, "gf_c_wo0")
            br(C_IMM, "trap_immdest")
            jmp("cv_mem")
            at("mt_d1")                                                                                         # MOVT <src>, Rf (F2 D=1)
            call("src0")
            pad(3)
            w(TADDR=T0, ASEL=A["RT"], ALU_OP=ALU["SEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"])
            jmp("disp", ASEL=A["RES"], FWD_EN=1, BE_MODE=0, WR_DST=WR["GPR"], WR_ASEL=1, **mt_ov)
            at("mt_f1r")                                                                                        # MOVT F1 <src>, Rn
            w(TADDR=T0, ASEL=A["RT"], ALU_OP=ALU["SEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"])
            jmp("disp", ASEL=A["RES"], FWD_EN=1, BE_MODE=0, WR_DST=WR["GPR"], WR_ASEL=3, CONSUME=1, **mt_ov)


        at("g_mulu")
        p.append(word(CONSUME=2))
        br(C_F1, "trap_mode")
        br(C_D, "mulu_d1")
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)     # F2 D=0: T0 = R[fld1]; the specifier is the register destination
        operand(MS_B6)
        br(C_REGDIR, "mulu_d0_reg")
        jmp("trap_mode")
        at("mulu_d0_reg")
        mulu_tail("d0", 3, 3, 1)
        at("mulu_d1")
        call("src0")
        pad(3)
        mulu_tail("d1", 1, 1, 0)

        # ---- TEST1 <bit>, <value> (87, F1): CY <- bit (op1 mod 32) of op2, Z <- not CY; other flags unchanged. Operand 2: register or memory word.
        at("g_test1")
        p.append(word(CONSUME=2))
        br(C_F1, "t1_f1")
        br(C_D, "t1_d1")
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=0)      # F2 D=0: the bit number is R[fld1], operand 2 the specifier
        operand(MS_B6)
        jmp("t1_lk")
        at("t1_d1")                                      # F2 D=1: the bit number is the specifier, operand 2 is R[fld1]
        call("src0")
        pad(2)
        w(ASEL=A["RT"], TADDR=0, BSEL=A["CONST"], RCONST=31, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])     # mod 32
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
        jmp("t1_go")
        at("t1_f1")
        call("src0")                                     # T0 = the bit number
        operand(MS_B5)
        at("t1_lk")
        w(ASEL=A["RT"], TADDR=0, BSEL=A["CONST"], RCONST=31, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])     # mod 32 (x86 / upstream shift semantics)
        br(C_REGDIR, "t1_reg")
        br(C_IMM, "trap_mode")
        call("ea1")
        p.append(word())
        p.append(word(BUS_OP=1, BUS_SIZE=0, SIZE_SEL=1))
        pad(4)
        w(ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1, SIZE_SEL=1)
        jmp("t1_go")
        at("t1_reg")
        w(RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1, CONSUME=1)
        at("t1_go")
        pad(3)
        w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=0, SH_OP=6, RES_SEL=RES["SHIFT"])        # value >> bit
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["AND"], FLAG_UPD=0b0001, RES_SEL=RES["ALU"])     # Z <- (bit == 0)
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["ZERO"], ALU_OP=ALU["SUB"], FLAG_UPD=0b1000, RES_SEL=RES["ALU"])               # CY <- bit (0 - bit borrows)
        jmp("disp")

        # ---- XCHW Rf, <reg | memory> (45, F2 D=0 or 1): the register field and the specifier swap words. Other forms trap `mode`.
        # GA2Play3: XCH.B (41, 063E64 xch.b R0, 90[R20]) shares the routine (dispatch size1 = byte): the register writes are size1-masked (BE_MODE 0, SIZE_SEL 0; for
        # .W size1 = word, so every lane is written as before), so the upper bytes of the registers stay (MAME SETREG8).
        xb_wr = {} if mut.get("p3_xchb_fullwr") else dict(SIZE_SEL=0, BE_MODE=0)
        at("g_xchw")
        p.append(word(CONSUME=2))
        br(C_F1, "xch_f1" if _S3B["xc"] else "trap_mode")
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)      # T0 = R[fld1]
        operand(MS_B6)
        br(C_REGDIR, "xchw_reg")
        at("xchw_mem")                                   # GA2Play8: XCH.H with a memory operand enters here (xchh_mem), T0 = R[fld1] already set
        br(C_IMM, "trap_mode")
        call("ea0")
        p.append(word())
        p.append(word(BUS_OP=1, BUS_SIZE=0, SIZE_SEL=0))
        pad(4)
        w(ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)             # T1 = the memory word
        w(TADDR=T0, ASEL=A["RT"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"])
        pad(2)
        p.append(word(BUS_OP=2, BUS_SIZE=0, SIZE_SEL=0))                                                  # memory <- R[fld1]
        pad(5)
        w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=1, **xb_wr)    # R[fld1] <- the old memory word
        jmp("disp")
        at("xchw_reg")
        w(RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)     # T1 = R[mreg]
        pad(3)
        w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=3, CONSUME=1, **xb_wr)    # R[mreg] <- T0
        w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=1, **xb_wr)               # R[fld1] <- T1
        jmp("disp")

        # ---- IRQ entry (B3): reached from the per-routine dispatch stubs (see the end of build) when the interrupt line is pending with PSW.IE set; ipc is the
        # interrupted (not yet started) instruction. As upstream s32_v60 S_EXC_PUSH1.. / MAME v60_do_irq: newpsw = PSW with EL 0, bits 29, 27, 18, 17, 16
        # cleared and 31, 28 (IS) set; the stack switches to the interrupt stack when IS was 0; push the old PSW, push the return PC (ipc); PC <- the word at
        # (SBR & ~0xFFF) + 4 * (irq_vector + 0x40). WITHOUT tk (every image but ana): EL must be 0 (IS 0 with EL != 0 traps `mode`), and irq_core itself
        # never clears EL, so "EL 0" holds only because EL already is 0 (IS 1 entries keep their EL). WITH tk: tk_irq / tk_irq1 make the bank switch for
        # IS 0 with any EL and clear EL for every entry (ANA2 #5). NMI is not handled (tied off in the cores).
        at("irq_entry")
        p.append(word(IRQ_ACK=1))                        # latches vector = irq_vector + 0x40 as early as possible (the stub's branch word saw the request)
        pad(4)                                           # the previous instruction's writes settle
        w(ASEL=A["PSW"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=8)                          # T8 = the old PSW
        w(ASEL=A["PSW"], BSEL=A["CONST"], RCONST=24, SH_OP=6, RES_SEL=RES["SHIFT"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=0x13, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=5)    # T5 = IS << 4 | EL
        pad(3)
        w(ASEL=A["RT"], TADDR=5, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "irq_sw")                             # IS 0, EL 0: switch to the interrupt stack
        w(ASEL=A["RT"], TADDR=5, BSEL=A["CONST"], RCONST=4, SH_OP=6, RES_SEL=RES["SHIFT"])
        pad(2)
        br(C_ZERO, "tk_hook_irq" if _TK and not smc_test else "trap_mode")   # IS 0 with EL != 0: unsupported (tk: L[EL]SP <- SP, SP <- ISP, EL <- 0)
        jmp("tk_hook_irq1" if _TK and not smc_test else "irq_core")         # IS 1 (tk: EL <- 0 first)
        at("irq_sw")
        w(ASEL=A["SP"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["PRIV"], WR_ASEL=0, RCONST=1)               # L0SP <- SP
        w(ASEL=A["RP"], RCONST=0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=6)               # T6 = ISP
        pad(3)
        w(ASEL=A["RT"], TADDR=6, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=31)      # SP <- ISP
        pad(4)
        at("irq_core")
        w(ASEL=A["CONST"], RCONST=7, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=16, SH_OP=0, RES_SEL=RES["SHIFT"], WR_DST=WR["TEMP"], TADDR=1)      # 7 << 16
        w(ASEL=A["CONST"], RCONST=5, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=27, SH_OP=0, RES_SEL=RES["SHIFT"], WR_DST=WR["TEMP"], TADDR=2)      # 5 << 27
        w(ASEL=A["CONST"], RCONST=9, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=28, SH_OP=0, RES_SEL=RES["SHIFT"], WR_DST=WR["TEMP"], TADDR=4)      # 9 << 28
        pad(3)
        w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=2, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)                # T1 = the clear mask
        pad(3)
        w(ASEL=A["PSW"], BSEL=A["RT"], TADDR=1, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["PSW"], ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=3)   # T3 = PSW with the bits cleared
        pad(3)
        w(ASEL=A["RT"], TADDR=3, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=4, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=7)                # T7 = the new PSW
        pad(3)
        w(ASEL=A["RT"], TADDR=7, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["PSW"])
        pad(4)
        for src_ in (("PC", "T8") if mut.get("irq_frame_swap") else ("T8", "PC")):   # push the old PSW, then the return PC (ipc); mutant (CX2 #4): swapped
            if src_ == "PC":
                w(ASEL=A["PC"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=9)
                pad(3)
            w(ASEL=A["CONST"], RCONST=4, BSEL=A["SP"], ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"])
            w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=31)
            p.append(word())
            mdr_from_temp(8 if src_ == "T8" else 9)
            pad(2)
            bus(2, 3)
            pad(5)
        w(ASEL=A["RP"], RCONST=5, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=10)               # T10 = SBR
        pad(3)
        w(ASEL=A["RT"], TADDR=10, BSEL=A["CONST"], RCONST=12, SH_OP=6, RES_SEL=RES["SHIFT"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=12, SH_OP=0, RES_SEL=RES["SHIFT"], WR_DST=WR["TEMP"], TADDR=10)   # SBR & ~0xFFF
        pad(3)
        if mut.get("irq_vec_m1") or mut.get("irq_vec_p1"):   # mutants (CX2 #4): the neighbouring table entry (vector - 1 / + 1)
            w(ASEL=A["RT"], TADDR=10, BSEL=A["CONST"], RCONST=4, ALU_OP=ALU["SUB" if mut.get("irq_vec_m1") else "ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
            pad(3)
        w(AGU_BASE=6, TADDR=10, AGU_OFF=7, RES_SEL=RES["AGU"], WR_DST=WR["MAR"])                                      # + 4 * vector
        p.append(word())
        bus(1, 3)
        pad(4)
        w(ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], REDIRECT=1)
        pad(3)
        jmp("disp")

        # ---- src1 (B3): operand 2 (bank by ifl[5]) as a VALUE -> T1, zero-extended to its size (the src0 body with size2 / ea1)
        at("src1")
        operand(MS_B5)
        at("src1_b")                                      # S3-C: entry for a caller that has already looked the specifier up (a label only, no word)
        br(C_REGDIR, "src1_reg")
        br(C_QUICK, "src1_q")
        br(C_IMM, "src1_imm")
        call("ea1")
        p.append(word())
        p.append(word(BUS_OP=1, BUS_SIZE=0, SIZE_SEL=1))
        pad(4)
        w(ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1, SIZE_SEL=1)
        ret()
        at("src1_reg")
        w(RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["ZEXT"], SIZE_SEL=1, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1, CONSUME=1)
        ret()
        at("src1_q")
        w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, CONSUME=1, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=15, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"],
          WR_DST=WR["TEMP"], TADDR=1)
        ret()
        at("src1_imm")
        poll(4, MS_ZERO)
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=3, SIZE_SEL=1, CONSUME=1, ASEL=A["IMM"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
        w(IMM_SZ=3, SIZE_SEL=1, CONSUME=9)
        ret()

        # ---- UPDPSW.W (13) / UPDPSW.H (4A), F1: PSW <- (PSW & ~m) | (v & m), v = operand 1, m = operand 2 & 0xFFFFFF (W) / 0xFFFF (H) (MAME op12.hxx).
        # Only the low 24 bits move, so no stack bank changes. Other formats trap `mode`.
        for nm_, sh_ in (("g_updpsw", 0),):                                   # C1: one routine; fmt[8] (ucond 17) = the halfword form (UPDPSW.H)
            at(nm_)
            p.append(word(CONSUME=2))
            br(C_F1, nm_ + "_f1")
            jmp("up_f2" if _S3B["up"] else "trap_mode")
            at(nm_ + "_f1")
            call("src0")
            call("src1")
            at("up_go")
            br(17, nm_ + "_h")
            w(ASEL=A["ZERO"], ALU_OP=ALU["NOT"], RES_SEL=RES["ALU"])
            jmp(nm_ + "_j", SIZE_SEL=2, BE_MODE=1, ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=8, SH_OP=6, RES_SEL=RES["SHIFT"])       # 0x00FFFFFF
            at(nm_ + "_h")
            w(ASEL=A["ZERO"], ALU_OP=ALU["NOT"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=16, SH_OP=6, RES_SEL=RES["SHIFT"])                                          # 0x0000FFFF
            at(nm_ + "_j")
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=2)       # T2 = m & mask
            pad(3)
            w(ASEL=A["RT"], TADDR=0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=2, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=0)       # T0 = v & m'
            w(ASEL=A["PSW"], BSEL=A["RT"], TADDR=2, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["PSW"], ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=3)       # T3 = PSW & ~m'
            pad(3)
            w(ASEL=A["RT"], TADDR=3, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=0, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["PSW"])
            pad(4)
            jmp("disp")

        # ---- SET1 (97) / CLR1 (A7) / NOT1 (B7), F1: CY <- bit n of operand 2, Z <- not CY, then the bit is set / cleared / inverted in operand 2 (register or
        # memory word). n = operand 1 (a word value, taken mod 32 by the shifter). Other formats trap `mode`. (TEST1 is the read-only sibling above.)
        for nm_, kind_ in (("g_bit", "tree"),):                   # C1: one routine; fmt[8] (ucond 17) = CLR1, fmt[10] (ucond 19) = NOT1, neither = SET1
            at(nm_)
            p.append(word(CONSUME=2))
            br(C_F1, nm_ + "_f1")
            jmp("g_bit_f2")                              # R-post1: was trap `mode`; g_bit_f2 accepts CLR1 F2 D=1 only (R-play1: and SET1 / CLR1 F2 D=0)
            at(nm_ + "_f1")
            call("src0")
            pad(2)
            w(ASEL=A["RT"], TADDR=0, BSEL=A["CONST"], RCONST=31, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])     # bit number mod 32
            operand(MS_B5)
            at(nm_ + "_lk")
            br(C_REGDIR, nm_ + "_reg")
            br(C_IMM, "trap_mode")
            call("ea1")
            p.append(word())
            p.append(word(BUS_OP=1, BUS_SIZE=0, SIZE_SEL=1))
            pad(4)
            w(ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1, SIZE_SEL=1)
            jmp(nm_ + "_go")
            at(nm_ + "_reg")
            w(RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
            at(nm_ + "_go")
            pad(3)
            w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=0, SH_OP=6, RES_SEL=RES["SHIFT"])                           # old >> n
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["AND"], FLAG_UPD=0b0001, RES_SEL=RES["ALU"])     # Z <- (bit == 0)
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["ZERO"], ALU_OP=ALU["SUB"], FLAG_UPD=0b1000, RES_SEL=RES["ALU"])                # CY <- bit
            w(ASEL=A["CONST"], RCONST=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=0, SH_OP=0, RES_SEL=RES["SHIFT"], WR_DST=WR["TEMP"])         # T0 = 1 << n
            pad(3)
            br(19, nm_ + "_nt")
            br(17, nm_ + "_cl")
            w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            jmp(nm_ + "_t5", SIZE_SEL=2, BE_MODE=1, ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=0, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"])        # SET1
            at(nm_ + "_nt")
            w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            jmp(nm_ + "_t5", SIZE_SEL=2, BE_MODE=1, ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=0, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])       # NOT1
            at(nm_ + "_cl")                                                                                               # CLR1: old & ~mask = old ^ (old & mask)
            w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=0, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
            at(nm_ + "_t5")
            w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=5)             # T5 = the new value
            pad(3)
            # destination: the specifier was a register (mreg) or memory (MAR); the lookup descriptor still tells which
            br(C_REGDIR, nm_ + "_wreg")
            w(ASEL=A["RT"], TADDR=5, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"])
            pad(2)
            p.append(word(BUS_OP=2, BUS_SIZE=0, SIZE_SEL=1))
            jmp("disp")
            at(nm_ + "_wreg")
            w(ASEL=A["RT"], TADDR=5, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=3, CONSUME=1)
            jmp("disp")

        # ---- PUSHM (EC / ED) / POPM (E4 / E5) <mask>: general register-list push / pop, by mask iteration with the register index taken from a temp (RIDX).
        # Order as MAME op3.hxx and upstream S_PUSHM / S_POPM (they agree): PUSHM pushes PSW first when mask bit 31 is set (SP -= 4, the full PSW word), then the
        # registers R30 down to R0 for each set bit 30..0 (SP -= 4, the register word). POPM pops R0 up to R30 for each set bit 0..30 (register <- [SP], SP += 4), then,
        # for bit 31, PSW <- (PSW & 0xFFFF0000) | ([SP] & 0xFFFF), SP += 4. Mask bit 31 names the PSW, never R31 (SP), so SP is never pushed or popped. The mask is
        # a register, #quick or #imm32 operand (a memory mask traps `mode`). T0 = mask, T1 = the register counter.
        def pm_mask(t):
            p.append(word(CONSUME=1))
            operand(MS_OP0)
            br(C_QUICK, t + "_q")
            br(C_IMM, t + "_i")
            br(C_REGDIR, t + "_r")
            jmp("trap_mode")
            at(t + "_q")
            w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, CONSUME=1, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=15, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=0)
            jmp(t + "_go")
            at(t + "_i")
            poll(4, MS_ZERO)
            w(IMM_LD=1, IMM_OFS=1, IMM_SZ=2, CONSUME=5, ASEL=A["IMM"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=0)
            jmp(t + "_go")
            at(t + "_r")
            w(RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=0, CONSUME=1)
            at(t + "_go")

        def pm_bit(k_const, target_clear):
            """branch to target_clear when bit k_const (a constant, 0..31) of T0 is clear"""
            w(ASEL=A["RT"], TADDR=0, BSEL=A["CONST"], RCONST=k_const, SH_OP=6, RES_SEL=RES["SHIFT"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
            pad(2)
            br(C_ZERO, target_clear)

        def pm_push(valw):
            w(ASEL=A["CONST"], RCONST=4, BSEL=A["SP"], ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"])
            w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=31)
            valw()
            pad(2)
            bus(2, 3)
            pad(5)

        at("g_pushm")
        pm_mask("pushm")
        pad(3)
        pm_bit(31, "pushm_nopsw")
        pm_push(lambda: w(ASEL=A["PSW"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"]))
        at("pushm_nopsw")
        w(ASEL=A["CONST"], RCONST=30, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
        pad(3)
        at("pushm_loop")
        w(ASEL=A["RT"], TADDR=0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1, SH_OP=6, RES_SEL=RES["SHIFT"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "pushm_next")

        def pm_regval():
            w(TADDR=1, ASEL=A["RT"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])                                    # rt_data <- T1 (the index)
            w(TADDR=1, RIDX=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"])          # MDR <- R[T1]
        pm_push(pm_regval)
        at("pushm_next")
        w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "pm_done")
        w(TADDR=1, BSEL=A["RT"], ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        pad(3)
        jmp("pushm_loop")
        at("pm_done")
        jmp("disp")

        at("g_popm")
        pm_mask("popm")
        w(ASEL=A["ZERO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
        pad(3)
        at("popm_loop")
        w(ASEL=A["RT"], TADDR=0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1, SH_OP=6, RES_SEL=RES["SHIFT"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "popm_next")
        w(ASEL=A["SP"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"])
        pad(2)
        bus(1, 3)
        pad(4)
        w(TADDR=1, ASEL=A["RT"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(TADDR=1, RIDX=1, ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"])           # R[T1] <- the popped word
        w(ASEL=A["CONST"], RCONST=4, BSEL=A["SP"], ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=31)
        pad(4)
        at("popm_next")
        w(ASEL=A["CONST"], RCONST=30, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "popm_psw")
        w(TADDR=1, BSEL=A["RT"], ALU_OP=ALU["INC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        pad(3)
        jmp("popm_loop")
        at("popm_psw")
        pm_bit(31, "pm_done")
        w(ASEL=A["SP"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"])
        pad(2)
        bus(1, 3)
        pad(4)
        w(ASEL=A["PSW"], BSEL=A["CONST"], RCONST=16, SH_OP=6, RES_SEL=RES["SHIFT"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=16, SH_OP=0, RES_SEL=RES["SHIFT"])                    # PSW & 0xFFFF0000
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=2)
        w(ASEL=A["MDR"], BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["ZEXT"], SIZE_SEL=3, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=3)
        pad(3)
        w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=3, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["PSW"])
        w(ASEL=A["CONST"], RCONST=4, BSEL=A["SP"], ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=31)
        pad(4)
        jmp("disp")

        # ---- TB Rn, disp16 (C7, byte 1 = 101 rrrrr; MAME opTB): if Rn == 0: PC <- start + sext(disp16) else PC <- start + 4. Flags unchanged. Other C7 sub-opcodes trap `opcode`.
        at("g_tb")
        chk_hi3(1, 5, "g_dbne")                          # R-post1: was trap `opcode`; g_dbne accepts sub-opcode 2 (DBNE) only
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "tb_taken")
        w(CONSUME=4)
        jmp("disp")
        at("tb_taken")
        w(IMM_LD=1, IMM_OFS=2, IMM_SZ=1, IMM_SX=1, ASEL=A["PC"], BSEL=A["IMM"], ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], REDIRECT=1, CONSUME=4)
        pad(3)
        jmp("disp")

        # ---- DIV.W <src>, Rn (A5, F2 D=1, register destination; MAME opDIVW): Rn <- Rn / src (signed, truncating); src = 0: Rn unchanged; Rn = 0x80000000 and src = -1:
        # Rn unchanged and OV = 1; Z, S from the result; CY unchanged. Other forms trap `mode`.
        at("g_div")
        p.append(word(CONSUME=2))
        br(C_F1, "trap_mode")
        br(C_D, "div_d1")
        jmp("div_d0")                                    # GA2Play3: F2 D=0 with a register specifier (was trap `mode`); P1.0 R1 (release union): GA2Play3 over SP3-E sp3_divw_d0
        at("div_d1")
        call("src0")

        def div_body(sx, rs, c1):
            """the division after T0 = divisor; the dividend / destination is R[fld1] (rs 1, F2 D=1) or R[mreg] (rs 3, F2 D=0 register); c1: consume the specifier"""
            w(RA_SEL=rs, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1, **({"CONSUME": 1} if c1 else {}))     # T1 = the dividend
            pad(3)
            w(ASEL=A["RT"], TADDR=0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            pad(2)
            br(C_ZERO, f"div_noop{sx}")                  # divisor 0
            w(ASEL=A["CONST"], RCONST=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=31, SH_OP=0, RES_SEL=RES["SHIFT"], WR_DST=WR["TEMP"], TADDR=2)     # T2 = 0x80000000
            pad(3)
            w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=2, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
            pad(2)
            br(C_ZERO, f"div_chk2{sx}")                  # dividend == 0x80000000
            at(f"div_go{sx}")
            w(ASEL=A["RT"], TADDR=0, RB_SEL=rs, BSEL=A["RB"], MD_START=1, MD_SIGNED=1, ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"])
            pad(5)
            here_ = len(p)
            p.append(word(NXT=2, CPOL=1, JADDR=here_, **cond(9)))     # wait while the divider is busy
            w(ASEL=A["MDLO"], ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=1 if mut.get("p3_div_d0_wrf") else rs)
            jmp("disp")
            at(f"div_chk2{sx}")
            w(BSEL=A["RT"], TADDR=0, ALU_OP=ALU["INC"], RES_SEL=RES["ALU"])
            pad(2)
            br(C_ZERO, f"div_ov{sx}")                    # divisor == -1
            jmp(f"div_go{sx}")
            at(f"div_ov{sx}")
            w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, RES_SEL=RES["ALU"])
            pad(4)
            w(ASEL=A["PSW"], BSEL=A["CONST"], RCONST=4, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"], WR_DST=WR["PSW"])      # OV <- 1
            jmp("disp")
            at(f"div_noop{sx}")
            w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, RES_SEL=RES["ALU"])
            jmp("disp")
        div_body("", 1, False)
        # GA2Play3: DIV.W Rf, Rn (F2 D=0, register specifier; 1346ED div.w R12, R0): Rn <- Rn / Rf, same rules (MAME opDIVW, F12DecodeOperands op1 = Rf, op2 = Rn).
        # A memory or immediate specifier traps `mode`.
        at("div_d0")
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)     # T0 = the divisor R[fld1]
        operand(MS_B6)
        if not mut.get("p3_div_d0_anyspec"):
            br(C_REGDIR, "div_d0r")
            jmp("trap_mode")
        at("div_d0r")
        div_body("_d0", 1 if mut.get("p3_div_d0_rf") else 3, True)

        # ---- INC (D9/DB/DD, modm 1) and TEST (F1/F3/F5): register operand only (others trap `mode`)
        # C1: one routine for INC / DEC / TEST, the operation in the table's fmt: neither bit = INC, fmt[8] (ucond 17) = DEC, fmt[10] (ucond 19) = TEST
        at("g_i1")
        p.append(word(CONSUME=1))
        operand(MS_OP0)
        br(C_REGDIR, "gi_reg")
        br(C_IMM, "trap_immdest" if mut.get("sm_test_noimm") else "gi_imm")   # SM1: TEST #q is a read-only operand (088C9F test.b #1); INC / DEC #imm stay `immdest`
        call("ea0f4" if (_FU and not smc_test) else "ea0")   # memory operand (U12 fu: the fused ea0; [Rn+] tested first, so neither stepped form is slower than ea0): read, operate, (INC / DEC) write back
        p.append(word())
        p.append(word(BUS_OP=1, BUS_SIZE=0, SIZE_SEL=0))
        pad(4)
        br(19, "gi_mt")
        br(17, "gi_md")
        jmp("gi_wr", **gi1_mem("inc"))                   # U13 fs: the execute fields come from gi1_mem / gi1_reg / GI1_WRITE (shared with the fs templates)
        at("gi_md")
        jmp("gi_wr", **gi1_mem("dec"))
        at("gi_mt")
        jmp("disp", **gi1_mem("test"))
        at("gi_wr")
        pad(2)
        p.append(word(**GI1_WRITE))
        jmp("disp")
        at("gi_reg")
        br(19, "gi_rt")
        br(17, "gi_rd")
        jmp("disp", **gi1_reg("inc"), CONSUME=1)
        at("gi_rd")
        jmp("disp", **gi1_reg("dec"), CONSUME=1)
        at("gi_rt")
        jmp("disp", **gi1_reg("test"), CONSUME=1)
        if not mut.get("sm_test_noimm"):
            # SM1: TEST #q (MAME opTESTB/H/W: Z S from the value, CY = OV = 0, as the register form's PASSA); #imm and INC / DEC #imm trap `immdest`
            at("gi_imm")
            br(19, "gi_imm_t")
            jmp("trap_immdest")
            at("gi_imm_t")
            br(C_QUICK, "gi_tq")
            jmp("trap_immdest")
            at("gi_tq")
            w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=31 if mut.get("sm_test_mask31") else 15, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=0, CONSUME=1)
            pad(3)
            jmp("disp", ASEL=A["RT"], TADDR=0, ALU_OP=ALU["PASSA"], FLAG_UPD=0b1111, SIZE_SEL=0, RES_SEL=RES["ALU"], BE_MODE=0)

        # ====================================================================================================================
        # R-post1 (experiments/MC-post1/README.md; exploratory standard, MAME vectors experiments/MC-post1): the instruction forms GA2 executes after the US warning
        # screen through MAME frame ~540 that trapped (experiments/MC-post1/classify_forms.py). Every routine below is reached only from a dispatch entry
        # that trapped before or from a trap branch that is retargeted, so no form that V2 already executed changes its words or its cycle count.
        # ====================================================================================================================
        # ---- DIVUX #q, Rn (B6, F2 D=1; 130C1A divux #A, R0): the 64-bit R[n+1]:R[n] divided by q (unsigned); R[n] <- the low 32 bits of the quotient,
        # R[n+1] <- the remainder; S, Z from R[n]; OV, CY unchanged. MAME (as run here, arm64 build): q = 0 gives quotient 0 and remainder = R[n].
        # Restoring division over all 64 dividend bits (the divider's 64/32 mode is unreachable from microcode: its `wide` select needs ALU_OP 3 while a
        # divide needs ALU_OP 2). PSW CY is the loop's carry scratch; the PSW is saved in T8 and restored. Only the #q divisor (others trap `mode`); n = 31
        # (MAME would write PC) traps `mode`. T1 r, T2 hi, T3 lo, T4 q, T5 divisor, T6 count, T7 n + 1, T8 PSW.
        at("g_divux")
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=31, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])     # n = format byte & 31
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=7)
        p.append(word(CONSUME=2))
        br(C_F1, "trap_mode")
        br(C_D, "m32_dux" if _UX else "trap_mode", pol=1)   # ux: F2 D=0, DIVUX Rs, Rn (was trap `mode`)
        operand(MS_B6)
        br(C_QUICK, "dvx_q")
        if _A3:                                          # a3: #imm32 divisor (mode F4): T5 <- imm32, then the #q path from its second word
            br(C_IMM, "m32_dx1" if _UX else "trap_mode", pol=1)   # ux: a register or memory divisor (was trap `mode`)
            w(IMM_LD=1, IMM_OFS=1, IMM_SZ=2, CONSUME=5, ASEL=A["IMM"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=5)
            jmp("dvx_q2")
        jmp("trap_mode")
        at("dvx_q")
        w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, CONSUME=1, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=15, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=5)
        if _A3:
            at("dvx_q2")
        w(ASEL=A["RT"], TADDR=7, BSEL=A["CONST"], RCONST=5, SH_OP=6, RES_SEL=RES["SHIFT"])                                   # (n + 1) >> 5
        pad(2)
        br(C_ZERO, "trap_mode", pol=1)                   # n = 31
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=2 if mut.get("rp_dvx_hilo") else 3)   # lo = R[n]
        w(TADDR=7, ASEL=A["RT"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(TADDR=7, RIDX=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"])                           # MDR <- R[n + 1]
        w(ASEL=A["PSW"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=8)
        w(ASEL=A["ZERO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
        w(ASEL=A["ZERO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=4)
        w(ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=3 if mut.get("rp_dvx_hilo") else 2)   # hi = R[n + 1]
        w(ASEL=A["CONST"], RCONST=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=6, SH_OP=0, RES_SEL=RES["SHIFT"], WR_DST=WR["TEMP"], TADDR=6)       # 64 iterations
        w(ASEL=A["RT"], TADDR=5, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "dvx_z")                              # divisor 0
        pad(2)
        at("dvx_loop")
        for t_ in (3, 2, 1):                             # (r : hi : lo) <<= 1 through CY: lo + lo, hi + hi + CY, r + r + CY (CY <- r's bit 31 = bit 32 of 2r)
            w(ASEL=A["RT"], TADDR=t_, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=t_, ALU_OP=ALU["ADD" if t_ == 3 else "ADDC"], FLAG_UPD=0b1000, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        pad(3)
        br(3, "dvx_sub")                                 # bit 32 of 2r + bit set: 2r + bit > d
        w(ASEL=A["RT"], TADDR=5, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["SUB"], FLAG_UPD=0b1000, RES_SEL=RES["ALU"])          # r - d (compare); CY = borrow
        pad(3)
        br(3, "dvx_q0")                                  # r < d: quotient bit 0
        at("dvx_sub")
        w(ASEL=A["RT"], TADDR=5, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])   # r <- r - d (mod 2^32)
        at("dvx_q1")
        w(ASEL=A["RT"], TADDR=4, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=4, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=4)   # q <- 2q + 1
        jmp("dvx_next")
        at("dvx_q0")
        w(ASEL=A["RT"], TADDR=4, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=4, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])       # q <- 2q
        at("dvx_next")
        w(TADDR=6, BSEL=A["RT"], ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        pad(2)
        br(C_ZERO, "dvx_done")
        jmp("dvx_loop")
        at("dvx_z")                                      # MAME: quotient 0, remainder = R[n]
        w(ASEL=A["ZERO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=4)
        w(ASEL=A["RT"], TADDR=3, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
        pad(3)
        at("dvx_done")
        qt_, rt_ = (1, 4) if mut.get("rp_dvx_swap") else (4, 1)
        w(ASEL=A["RT"], TADDR=rt_, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"])                    # MDR <- remainder (before the GPR write:
        w(ASEL=A["RT"], TADDR=qt_, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=1)        #  the B port's R0 read rule), R[n] <- quotient
        pad(3)
        w(TADDR=7, ASEL=A["RT"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(TADDR=7, RIDX=1, ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"])           # R[n + 1] <- remainder
        if not mut.get("rp_dvx_no_psw_restore"):
            w(ASEL=A["RT"], TADDR=8, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["PSW"])                  # the PSW as it was (OV, CY)
        pad(3)
        w(ASEL=A["RT"], TADDR=rt_ if mut.get("rp_dvx_flags_rem") else qt_, ALU_OP=ALU["PASSA"], FLAG_UPD=0b0011, RES_SEL=RES["ALU"])   # S, Z from the quotient
        jmp("disp")

        # ---- MOVS.BH / MOVS.BW / MOVS.HW <src>, Rn (0A / 0C / 1C, F2 D=1 only; 130461, 133C46, 130C6E, 1329A8, 132DC7): Rn <- the source sign-extended
        # from size1, written at size2 (MAME opMOVSBH/BW/HW). Flags unchanged. Other formats trap `mode`.
        at("g_movs")
        p.append(word(CONSUME=2))
        br(C_F1, "movs_f1")                              # GA2Play3: F1 with a memory destination (was trap `mode`)
        br(C_D, "movs_d1")
        jmp("movs_d0")                                   # R-post3: F2 D=0 (was trap `mode`), .BH / .HW only
        at("movs_d1")
        call("src0")
        pad(3)
        w(TADDR=T0, ASEL=A["RT"], ALU_OP=ALU["ZEXT" if mut.get("rp_movs_zext") else "SEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], SIZE_SEL=1, BE_MODE=0, WR_DST=WR["GPR"], WR_ASEL=1)
        jmp("disp")

        # ---- NEG.B / NEG.W (39 / 3D; 130401 neg.w #1, R2 (F2 D=1), 13043D neg.b #1, 3203[R25] (F1, memory)): operand 2 <- 0 - operand 1; Z, S, OV, CY as
        # SUB 0 - x (CY = result != 0, MAME opNEGB/W). F2 D=0, an F1 register or immediate operand 2 trap (`mode` / `immdest`); NEG.H (3B) stays undispatched.
        neg_f = dict(ALU_OP=ALU["NEG"], FLAG_UPD=0b0111 if mut.get("rp_neg_nocy") else 0b1111, SIZE_SEL=1, RES_SEL=RES["ALU"])
        at("g_neg")
        p.append(word(CONSUME=2))
        br(C_F1, "neg_f1")
        br(C_D, "neg_d1")
        jmp("neg_d0")                                    # R-play1: F2 D=0 (was trap `mode`)
        at("neg_d1")
        call("src0")
        pad(3)
        w(TADDR=T0, ASEL=A["RT"], BE_MODE=0, WR_DST=WR["GPR"], WR_ASEL=1, **neg_f)
        jmp("disp")
        at("neg_f1")
        call("src0")
        operand(MS_B5)
        br(C_REGDIR, "trap_mode")
        br(C_IMM, "trap_immdest")
        call("ea1")
        p.append(word())
        w(TADDR=T0, ASEL=A["RT"], WR_DST=WR["MDR"], **neg_f)
        pad(2)
        p.append(word(BUS_OP=2, BUS_SIZE=0, SIZE_SEL=1))
        jmp("disp")

        # ---- MUL.W Rf, Rn (85, F2 D=0 with a register specifier; 132DDD mul.w R8, R2): Rn <- low 32 bits of the SIGNED product; Z, S from the low word,
        # OV = (the high word of the 64-bit two's-complement product != 0) as MAME opMULW (so any negative product sets OV); CY unchanged.
        at("g_mul")
        p.append(word(CONSUME=2))
        br(C_F1, "trap_mode")
        br(C_D, "trap_mode" if mut.get("p3_no_mul_d1") or mut.get("sp4m_off") else "mul_d1")          # GA2Play3: F2 D=1 (063481 mul.w #14, R1; 0634D2 mul.w #A, R0), was trap `mode`; release union R7: GA2Play3 over SP4-M sp4_mul_d1
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)
        operand(MS_B6)
        br(C_REGDIR, "mul_d0_reg")
        jmp("trap_mode")
        at("mul_d0_reg")
        mulu_tail("mul", 3, 3, 1, signed=0 if mut.get("rp_mul_unsigned") else 1)
        at("mul_d1")                                     # GA2Play3: R[fld1] <- R[fld1] * src (signed, MAME opMULW), any source
        call("src0")
        pad(3)
        mulu_tail("muld1", 1, 1, 0, signed=0 if mut.get("p3_mul_d1_unsigned") else 1)

        # ---- DBNE Rn, disp16 (C7, byte 1 = 010 rrrrr; 130C26): Rn <- Rn - 1; if Rn != 0 and Z = 0: PC <- start + sext(disp16) else PC <- start + 4 (MAME opDBNE).
        # Flags unchanged. Reached from g_tb's sub-opcode check; the other C7 sub-opcodes still trap `opcode`.
        at("g_dbne")
        chk_hi3(1, 2, "db_tree" if "dbcc" in _C1GEN else "trap")
        w(RB_SEL=1, BSEL=A["RB"], ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=1)
        pad(2)
        br(C_ZERO, "dbne_fall")
        if not mut.get("rp_dbne_noz"):
            br(2, "dbne_fall")                           # Z set: no branch
        w(IMM_LD=1, IMM_OFS=2, IMM_SZ=1, IMM_SX=1, ASEL=A["PC"], BSEL=A["IMM"], ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], REDIRECT=1, CONSUME=4)
        pad(3)
        jmp("disp")
        at("dbne_fall")
        w(CONSUME=4)
        jmp("disp")

        # ---- SKPCU.H <addr>, <len>, <value> (5A, sub-opcode 0x1A, format VIIb; 132983 skpcu.h [R15], R14, #0): i = the number of leading halfwords at
        # addr equal to value (at most len); R28 <- addr + 2 i, R27 <- i, Z <- (i == len); other flags unchanged (MAME opSEARCHUH(0)). The value must be #q
        # (others trap `mode`); the length is #imm or a register (lenget). Reached from the movcu sub-opcode checks; SKPCU.B (58) and the other sub-opcodes
        # trap `opcode`. T1 pointer, T2 remaining, T3 value, T4 i.
        at("skp_chk")
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=0x1F, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=0x1A, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "sch_chk", pol=1)                     # R-play1: was trap `opcode`; sch_chk accepts SCHCU.B (58, sub-opcode 0x18) only
        br(17, "skp_h")                                  # fmt[8]: the .H table entry (5A)
        jmp("trap")
        at("skp_h")
        p.append(word(CONSUME=2))
        operand(MS_B6)
        br(C_REGDIR, "trap_mode")
        br(C_IMM, "trap_mode")
        call("ea0")
        pad(3)
        w(ASEL=A["MAR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
        poll(0, MS_ZERO)
        lenget("skp", 2)
        operand(MS_B5)
        br(C_QUICK, "skp_q")
        jmp("trap_mode")
        at("skp_q")
        w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, CONSUME=1, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=15, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=3)
        w(ASEL=A["ZERO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=4)
        pad(3)
        at("skp_loop")
        w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "skp_done")
        mar_from_temp(1)
        p.append(word())
        p.append(word(BUS_OP=1, BUS_SIZE=0, SIZE_SEL=0))        # the halfword at the pointer
        pad(4)
        w(ASEL=A["MDR"], ALU_OP=ALU["ZEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=3, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "skp_done", pol=0 if mut.get("rp_skp_inv") else 1)   # differs: stop
        w(TADDR=4, BSEL=A["RT"], ALU_OP=ALU["INC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        w(ASEL=A["CONST"], RCONST=2, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        w(TADDR=2, BSEL=A["RT"], ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        pad(3)
        jmp("skp_loop")
        at("skp_done")
        w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=27 if mut.get("rp_skp_swap") else 28)
        w(ASEL=A["RT"], TADDR=4, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=28 if mut.get("rp_skp_swap") else 27)
        w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], FLAG_UPD=0b0001)                            # Z <- (remaining == 0)
        jmp("disp")


        # ---- SCHCU.B <addr>, <len>, <value> (58, sub-opcode 0x18, format VIIb; 072D92 schcu.b 2E58[R25], #8, R0; 072D9C schcu.b 2E58[R25], #8, #0): i = the number of leading
        # bytes at addr different from value's low byte (at most len); R28 <- addr + i, R27 <- i, Z <- (i == len); other flags unchanged (MAME opSEARCHUB(1)). The value is #q
        # or a register; the length is #imm or a register (lenget). SCHCU.H (5A sub 0x18) and every other sub-opcode keep trapping `opcode`. T1 pointer, T2 remaining, T3 value, T4 i.
        at("sch_chk")
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=0x1F, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=0x18, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "movcu_f_chk" if _MF else ("cmpc_chk" if _CC else "trap"), pol=1)  # mf: the last sub-opcode check goes on to MOVCFU's (a zero-cycle retarget)
        if _FX and not smc_test:
            if mut.get("fx_sh_a"):
                jmp("trap")                              # test-only mutant of the first re-used word
            else:
                pad(1)                                   # fx: SCHCU.H goes on (one word either way for SCHCU.B); its loop is fxk_sl
        else:
            br(17, "trap")                               # the .H entry (5A) with sub-opcode 0x18 is SCHCU.H
        p.append(word(CONSUME=2))
        operand(MS_B6)
        br(C_REGDIR, "trap_mode")
        br(C_IMM, "trap_mode")
        call("ea0")
        pad(3)
        w(ASEL=A["MAR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
        poll(0, MS_ZERO)
        lenget("sch", 2)
        operand(MS_B5)
        br(C_QUICK, "sch_q")
        if not mut.get("pl_sch_noreg"):
            br(C_REGDIR, "sch_r")
        if not mut.get("p3_sch_noimm"):
            br(C_IMM, "sch_i")                           # GA2Play3: #imm8 value (135367 schcu.b 95[R15], R2, #FF; was trap `mode`)
        jmp("trap_mode")
        at("sch_i")                                      # the value is a byte (SCHCU.B only): mode byte F4 + one immediate byte
        poll(2, MS_ZERO)
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=0, CONSUME=1, ASEL=A["IMM"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=2 if mut.get("p3_sch_imm_t2") else 3)
        jmp("fxk_si" if _FX and not smc_test else "sch_init", CONSUME=1)   # fx: the same four words for SCHCU.B (fxk_si); SCHCU.H with a #imm value traps `mode` there
        at("sch_q")
        w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, CONSUME=1, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=15, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=3)
        jmp("sch_init")
        at("sch_r")
        w(RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["ZEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=3, CONSUME=1)
        at("sch_init")
        w(ASEL=A["ZERO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=4)
        if _FX and not smc_test:
            br(17, "fxk_sl", pol=1 if mut.get("fx_sh_c") else 0)   # fx: fmt[8] = the .H entry (5A): SCHCU.H's loop; never taken for SCHCU.B, where it costs the wait word it replaces
            pad(2)
        else:
            pad(3)
        at("sch_loop")
        w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "sch_done")
        mar_from_temp(1)
        p.append(word())
        p.append(word(BUS_OP=1, BUS_SIZE=0, SIZE_SEL=0))        # the byte at the pointer
        pad(4)
        w(ASEL=A["MDR"], ALU_OP=ALU["ZEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=3, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "sch_done" if not mut.get("rp_sch_inv") else "sch_loop_x")      # equal: stop
        w(TADDR=4, BSEL=A["RT"], ALU_OP=ALU["INC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        w(ASEL=A["CONST"], RCONST=1, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        w(TADDR=2, BSEL=A["RT"], ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        pad(3)
        jmp("sch_loop")
        at("sch_loop_x")
        jmp("sch_loop")
        at("sch_done")
        w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=27 if mut.get("pl_sch_swap") else 28)
        w(ASEL=A["RT"], TADDR=4, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=28 if mut.get("pl_sch_swap") else 27)
        w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], FLAG_UPD=0 if mut.get("pl_sch_noz") else 0b0001)                            # Z <- (remaining == 0)
        jmp("disp")

        # ---- PUSH #imm32 (EE F4; 133756 push #1336B6): SP <- SP - 4; word store of the immediate at [SP]. Reached from push's #q check; other modes trap `mode`.
        at("push_x")
        br(C_IMM, "push_i")
        jmp("trap_mode" if mut.get("p8_push_mem_trap") else "push_m")        # GA2Play8: memory operand -> push_m (was trap `mode`); P1.0 R5: GA2Play8 over SP3-D sp3_push_m
        at("push_i")
        poll(4, MS_ZERO)
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=2, CONSUME=5, ASEL=A["IMM"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)
        w(ASEL=A["CONST"], RCONST=8 if mut.get("rp_push_sp8") else 4, BSEL=A["SP"], ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"])
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=31)
        p.append(word())
        mdr_from_temp(T0)
        p.extend([word()] * 2)
        bus(2, 3)
        jmp("disp")
        # ---- SP3-D: PUSH <mem> (EE, modm 0, any bank-0 memory operand; census: push [Rn], push d8[Rn]) and POP <mem> (E6, modm 0). MAME opPUSH: the operand
        # word is read (its address from the registers BEFORE SP changes), SP <- SP - 4, word store at [SP]. MAME opPOP: the word at [SP] is read, SP <- SP + 4,
        # THEN the destination address is formed (so an SP-based destination sees the new SP) and the word is stored. Flags unchanged. Immediates: push keeps
        # push_i; a pop to an immediate traps `immdest`; E7 (modm 1) stays pop_r (register only).
        if not mut.get("sp3d_push_off"):
            at("sp3_push_m")
            call("ea0")                                  # MAR <- the operand address (the specifier consumed)
            p.append(word())
            bus(1, 3)                                    # the operand word
            pad(4)
            mdr_to_temp(T0)
            jmp("push_tail")
        if not mut.get("sp3d_pop_off"):
            at("sp3_pop_m")
            p.append(word(CONSUME=1))                    # opcode; the specifier is byte 0 of the window
            operand(MS_OP0)
            br(C_REGDIR, "trap_mode")
            br(C_IMM, "trap_immdest")
            w(ASEL=A["SP"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"])
            pad(2)
            bus(1, 3)                                    # the word at [SP]
            pad(4)
            mdr_to_temp(T0)
            if not mut.get("sp3d_pop_nosp"):
                w(ASEL=A["CONST"], RCONST=4, BSEL=A["SP"], ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"])
                w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=31)   # SP <- SP + 4
            pad(3)                                       # the new SP is readable by the address computation
            if not mut.get("sp3d_pop_nolookup2"):
                # the operand is looked up AGAIN now: an indirect destination ([d8 / d16[Rn]], [d8 / d16[PC]]) has its pointer read by the mode routine,
                # which leaves the bias in MDR, and the [SP] read above overwrote MDR; the second lookup also reads the pointer with the new SP (MAME's order)
                operand(MS_OP0)
            call("ea0")                                  # MAR <- the destination address (with the new SP)
            p.append(word())
            mdr_from_temp(T0)
            pad(2)
            bus(2, 3)                                    # word store
            jmp("disp")

        # ---- SHL.W Rf, Rn (AD, F2 D=0, register specifier; 132DE3 shl.w R7, R2): count = the low byte of Rf (signed: < 0 shifts right), value Rn; the same
        # shifter word and flags as the #count form (g_shl_d1). Only the .W table entry carries fmt[8]; SHL.B / .H and memory operands trap `mode`.
        at("g_shl_d0")
        br(17, "shl_d0_ok")
        jmp("sg_d0" if _SH else "trap_mode")
        at("shl_d0_ok")
        operand(MS_B6)
        br(C_REGDIR, "shl_d0_reg")
        jmp("sg_d0m" if _SH else "trap_mode")
        at("shl_d0_reg")
        w(RA_SEL=3, ASEL=A["RA"], RB_SEL=0 if mut.get("rp_shl_rb0") else 1, RCONST=0, BSEL=A["RB"], SH_OP=0, RES_SEL=RES["SHIFT"], FLAG_UPD=0b1100, SIZE_SEL=1)
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], FLAG_UPD=0b0011, SIZE_SEL=1, WR_DST=WR["GPR"], WR_ASEL=3, BE_MODE=0, CONSUME=1)
        jmp("disp")

        # ---- CLR1 #q, Rf (A7, F2 D=1; 1381EA clr1 #0, R0): CY <- bit (q mod 32) of Rf, Z <- not CY, then the bit is cleared (MAME opCLR1). Reached from g_bit's
        # format check; SET1 / NOT1 F2, CLR1 F2 D=0 and a non-#q bit number trap `mode`.
        at("g_bit_f2")
        br(C_D, "bf2_dd1")
        # R-play1: SET1 / CLR1 Rf, <register | memory> (F2 D=0; 060259 set1 R1, 2C3E[R25], 060248 clr1 R1, 2C3E[R25]): the bit number is R[fld1] (mod 32), operand 2 the specifier;
        # the F1 path from its operand-2 lookup on. NOT1 stays a trap.
        if not mut.get("pl_bit_f2_not1"):
            br(19, "trap_mode")
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=0)
        operand(MS_B6)
        if mut.get("pl_bit_f2_nomod"):
            p.append(word())
        else:
            w(ASEL=A["RT"], TADDR=0, BSEL=A["CONST"], RCONST=31, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        jmp("g_bit_lk")
        at("bf2_dd1")
        br(17, "bf2_clr")
        # SM1 / U1 merge: SET1 / NOT1 #q, Rf (06947C set1 #3, R0; 06A967 not1 #6, R0; GA2Play4 087C08 set1 #7, R7) take the generalised CLR1 path; the final
        # operation is chosen at bf2_op. GA2Play4's separate SET1 copy (bf2_set) is retired; p4_no_set1_q traps the path as sm_bit_clronly does.
        jmp("trap_mode" if (mut.get("sm_bit_clronly") or mut.get("p4_no_set1_q")) else "bf2_clr")
        at("bf2_clr")
        br(C_D, "bf2_d1")
        jmp("trap_mode")
        at("bf2_d1")
        operand(MS_B6)
        br(C_QUICK, "bf2_q")
        if not mut.get("sm_bit_noimm"):
            br(C_IMM, "bf2_imm")                          # SM1: #imm32 bit number (0896D6 clr1 #1F, R19), mod 32
        jmp("trap_mode")
        at("bf2_imm")
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=2, CONSUME=5, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=15 if mut.get("sm_bit_imm_mod16") else 31, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=0)
        jmp("bf2_n")
        at("bf2_q")
        w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, CONSUME=1, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=15, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=0)
        at("bf2_n")
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
        pad(3)
        w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=0, SH_OP=6, RES_SEL=RES["SHIFT"])                           # old >> n
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["AND"], FLAG_UPD=0 if mut.get("p4_set1_q_noflags") else 0b0001, RES_SEL=RES["ALU"])     # Z <- (bit == 0)
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["ZERO"], ALU_OP=ALU["SUB"], FLAG_UPD=0 if mut.get("p4_set1_q_noflags") else 0b1000, RES_SEL=RES["ALU"])                # CY <- bit
        w(ASEL=A["CONST"], RCONST=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=0, SH_OP=0, RES_SEL=RES["SHIFT"], WR_DST=WR["TEMP"])         # T0 = 1 << n
        pad(3)
        if not mut.get("sm_bit_clronly"):
            br(17, "bf2_opclr")                          # SM1: CLR1 (fmt[8]) / NOT1 (fmt[10]) / SET1 (neither): MAME opSET1 / opCLR1 / opNOT1 (same CY / Z)
            br(19, "bf2_opnot")
            w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=0, ALU_OP=ALU["AND" if mut.get("sm_set1_and") else "XOR" if mut.get("p4_set1_q_xor") else "OR"],
              RES_SEL=RES["ALU"])   # old | mask (U1: + GA2Play4's p4_set1_q_xor)
            w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=1)
            jmp("disp")
            at("bf2_opnot")
            w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=0, ALU_OP=ALU["OR" if mut.get("sm_not1_or") else "XOR"], RES_SEL=RES["ALU"])     # old ^ mask
            w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=1)
            jmp("disp")
            at("bf2_opclr")
        w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        if mut.get("rp_clr1_set"):
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=0, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"])
            p.append(word())
        else:
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=0, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])               # old & ~mask
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=1)
        jmp("disp")

        # (U1 merge: GA2Play4's SET1 #q copy `bf2_set` removed: SET1 / NOT1 / CLR1 share SpidPlay1's generalised path above.)

        # ---- MOVT.HB <src>, <mem> (19, F1 only; R-post2: movt.hb 8[R11], [R10+] (13857C, MAME frame 715) and movt.hb [R11+], [R10] (130960, frame 717);
        # MAME opMOVTHB): the halfword source is sign-extended, then truncated to a byte stored at the memory destination (the mov.b F1 memory path); the
        # ALU's TRUNC op sets OV when the discarded bits are not the sign extension. Only OV is updated (MAME vectors: S, Z, CY unchanged). F2 (either
        # direction) traps `mode`; an F1 register destination traps `mode`, an immediate destination `immdest`.
        at("g_movt")
        p.append(word(CONSUME=2))
        br(C_F1, "movt_f1")
        jmp("mt_f2" if _CV else "trap_mode")
        at("movt_f1")
        call("src0")
        operand(MS_B5)
        if not mut.get("rp_movt_nodstchk"):
            br(C_REGDIR, "mt_f1r" if _CV else "trap_mode")
        br(C_IMM, "trap_immdest")
        call("ea1")
        p.append(word())
        w(TADDR=T0, ASEL=A["RT"], ALU_OP=ALU["ZEXT" if mut.get("rp_movt_zext") else "SEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["TRUNC"], FLAG_UPD=0 if mut.get("rp_movt_noov") else 0b1111 if mut.get("rp_movt_allflags") else 0b0100,
          SIZE_SEL=1, RES_SEL=RES["ALU"], WR_DST=WR["MDR"])
        pad(2)
        p.append(word(BUS_OP=2, BUS_SIZE=3 if mut.get("rp_movt_word") else 0, SIZE_SEL=1))
        jmp("disp")

        # ====================================================================================================================
        # R-post3 (experiments/MC-post1/README.md; exploratory standard): the forms the R-post2 census found trapping at MAME frames 715 / 1544 / 1545. Each is
        # reached only from a dispatch entry or a trap branch that trapped before; only the formats / directions / operand kinds GA2 executes are accepted.
        # ====================================================================================================================
        # ---- MOVEA.B dd8[Rn], Rf (F2 D=1; 138599 movea.b -8[4[R11]], R11): movea_dd's group check now accepts the dd8 group (mode byte >> 6 == 0); the ea0
        # double-displacement path already handled dd8 (movz.bw). No new words.
        # ---- MOVEA.W /abs(Rx), <mem> (F1; 1371B0 movea.w 15EBAC(R0), 6[R20]): movea_f1_rb's tagged-class branch lands here. Index prefix only (byte >> 5 == 6);
        # size1 must be word; the base must be /abs (immediates, register-based, disp32[PC] and the indirect bases trap `mode`); T0 = Rx << size1, T1 = abs, T0 <- T0 + T1, then the
        # common movea_f1 destination path (any memory destination through ea1, as the B2 forms).
        at("movea_f1_idx")
        if mut.get("sm_mvf1x_wonly") or mut.get("p8_idx_size_trap"):   # TEST-ONLY mutants: the pre-GA2Play8 / pre-SM1 MOVEA.W-only check
            br(13, "trap_mode", pol=1)
        # GA2Play8 / SM1 (U1 merge: SpidPlay1's form): every size (the dispatch's size1 = the operand dimension = the index scale: movea.b 8[R10](R2), 10[R21]
        # at 06636B; 09B27E movea.b 15EBAC(R0), 6[R20]); was MOVEA.W only. GA2Play8's placeholder empty word is gone (addresses move with the merge anyway).
        if _MV:
            jmp("m32_mvf1_ea")                           # lib/m32 mv: every tagged source through the generic ea0 (below)
        chk_hi3(0, 6, "trap_mode")
        w(RB_SEL=3, AGU_BASE=5, AGU_OFF=0, AGU_IDX=1, RES_SEL=RES["AGU"], WR_DST=WR["TEMP"], TADDR=T0, CONSUME=1, SIZE_SEL=1 if mut.get("rp3_idx_size2") else 0)   # T0 = Rx << size1; the prefix is consumed
        operand(MS_ZERO)
        if not mut.get("rp3_idx_anybase"):
            br(C_IMM, "trap_mode")
            br(22, "trap_mode" if mut.get("sm_mvf1x_norb") else "sm_mvf1x_rb")   # SM1: register-based bases (d8/d16/d32[Rn], [Rn]) -> DEC_EA; stepped trap
            br(C_TAG, "trap_mode" if mut.get("pl_movea_pcx_off") else "movea_f1_idx_b")                  # R-play1: disp32[PC](Rx) is accepted (the DEC_EA word below adds ipc; was trap `mode`); the word is kept for the cycle count
        if not mut.get("rp3_idx_anybase"):
            jmp("movea_f1_idx_b")
            at("sm_mvf1x_rb")                            # SM1: [Rn+] / [-Rn] bases (tagged 23 with bit 4) keep trapping
            br(23, "trap_mode")
            if not mut.get("sm_mvf1x_noind"):
                # SM1: only groups 0-3 (d8 / d16 / d32[Rn], [Rn]); the indirect [d8/d16[Rn]] bases (bit 4, base MDR) trap.
                # SP3-A (SpidPlay2 hardware freeze, movea.w F1 d16[PC](Rx), d8[Rn]): the d8 / d16[PC] bases F0 / F1 also carry bit 4 (AGU base 2 = ipc) and
                # were rejected by this top-bit test; a set top bit now goes on to sm3_mvf1x_g7, which accepts exactly them.
                chk_hi3(0, 0, "trap_mode" if mut.get("sm3_pcx_off") else "sm3_mvf1x_g7", sh=7)
        at("movea_f1_idx_b")
        poll(4, MS_ZERO)
        w(DEC_EA=1, IMM_LD=1, IMM_OFS=0, RA_SEL=3, ASEL=A["RA"], RES_SEL=RES["AGU"], WR_DST=WR["TEMP"], TADDR=1, CONSUME=10)    # T1 = abs
        pad(3)
        w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=T0, ALU_OP=ALU["PASSA" if mut.get("rp3_idx_noadd") else "ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])         # T0 = T1 + T0
        jmp("movea_f1_dst")
        if not mut.get("rp3_idx_anybase") and not mut.get("sm_mvf1x_noind") and not mut.get("sm3_pcx_off"):
            # SP3-A: a bit-4 base whose mode byte has the top bit set. Among bit-4 bank-0 entries only F0 / F1 (d8 / d16[PC]) are in group 7, so
            # mode byte >> 3 == 0x1E (F0..F7) accepts exactly them; the indirect bases 80..BF ([d8 / d16[Rn]]) still trap `mode`.
            # TEST-ONLY mutants: sm3_pcx_g7any = the whole group 7 (>> 5 == 7), sm3_pcx_topany = any top-bit byte (indirect bases accepted),
            # sm3_pcx_f8 = F8..FF instead of F0..F7
            # SP3-B: with F8 / F9 ([d8 / d16[PC]], bit 4) in the table the accepted set is F0 / F1 / F8 / F9 = mode byte >> 4 == 0xF (F2..F7 and FA..FF are not
            # bit-4 entries and never reach here); sm3_ipc_noidx keeps the SP3-A test, so [d8 / d16[PC]](Rx) traps in this path only
            sh_, grp_ = (3, 0x1E) if mut.get("sm3_ipc_off") or mut.get("sm3_ipc_noidx") else (4, 0xF)
            if mut.get("sm3_pcx_g7any"):
                sh_, grp_ = 5, 7
            elif mut.get("sm3_pcx_topany"):
                sh_, grp_ = 7, 1
            elif mut.get("sm3_pcx_f8"):
                sh_, grp_ = 3, 0x1F
            at("sm3_mvf1x_g7")
            chk_hi3(0, grp_, "trap_mode", sh=sh_)
            jmp("movea_f1_idx_b")

        # ---- DIVU.W Rf, Rn (B5, F2 D=0, register specifier; 13723A divu.w R0, R2): Rn <- Rn / Rf (unsigned, truncating); divisor 0: Rn unchanged; Z, S from the
        # result, OV cleared, CY unchanged (MAME opDIVUW, vectors). F1, D=1 and non-register operands trap `mode`; DIV.W is unchanged.
        at("g_divu")
        p.append(word(CONSUME=2))
        if not mut.get("rp3_divu_anyf1"):
            br(C_F1, "trap_mode")
        if not mut.get("rp3_divu_anyd"):
            br(C_D, "trap_mode" if mut.get("sp4_off") else "sp4_divu_d1")     # SP4: F2 D = 1 (was trap `mode`), see sp4_divu_d1
        operand(MS_B6)
        br(C_REGDIR, "trap_mode", pol=1)
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)      # T0 = the divisor Rf
        pad(3)
        w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        pad(2)
        if not mut.get("rp3_divu_noz"):
            br(C_ZERO, "divu_z")
        w(ASEL=A["RT"], TADDR=T0, RB_SEL=1 if mut.get("rp3_divu_swap") else 3, BSEL=A["RB"], MD_START=1, MD_SIGNED=1 if mut.get("rp3_divu_signed") else 0, ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"])
        pad(5)
        here_ = len(p)
        p.append(word(NXT=2, CPOL=1, JADDR=here_, **cond(9)))     # wait while the divider is busy
        w(ASEL=A["MDHI" if mut.get("rp3_divu_rem") else "MDLO"], ALU_OP=ALU["PASSA"], FLAG_UPD=0b0011 if mut.get("rp3_divu_noov") else 0b0111, RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=3, CONSUME=1)
        jmp("disp")
        at("divu_z")                                      # divisor 0: Rn unchanged, Z / S / OV from Rn
        jmp("disp", RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, RES_SEL=RES["ALU"], CONSUME=1)
        # ---- SP4 (SpidAudio1-4P Pocket freeze, 2026-11-18): DIVU.W <src>, Rf (B5, F2 D = 1, register destination; the game executes it when a
        # player's CONTINUE countdown expires): the source is any operand the general source routine src0 reads (#q, #imm32, register, memory), as
        # DIV.W's div_d1. MAME 0.289 op12.hxx opDIVUW: OV = 0; a nonzero divisor gives Rf <- Rf / src (unsigned, truncating), divisor 0 leaves Rf;
        # Z S from Rf afterwards; CY unchanged. Reached only from g_divu's D = 1 branch, which trapped `mode`: no executing form changes.
        if not mut.get("sp4_off"):
            at("sp4_divu_d1")
            call("src0")                                  # T0 = the divisor (source operand)
            pad(3)
            w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            pad(2)
            if not mut.get("sp4_noz"):
                br(C_ZERO, "sp4_divu_d1_z")
            w(ASEL=A["RT"], TADDR=T0, RB_SEL=3 if mut.get("sp4_rn") else 1, BSEL=A["RB"], MD_START=1, MD_SIGNED=1 if mut.get("sp4_signed") else 0,
              ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"])     # dividend Rf (B), divisor T0 (A)
            pad(5)
            here_ = len(p)
            p.append(word(NXT=2, CPOL=1, JADDR=here_, **cond(9)))     # wait while the divider is busy
            w(ASEL=A["MDHI" if mut.get("sp4_rem") else "MDLO"], ALU_OP=ALU["PASSA"], FLAG_UPD=0b0011 if mut.get("sp4_noov") else 0b0111,
              RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=1)
            jmp("disp")
            at("sp4_divu_d1_z")                           # divisor 0: Rf unchanged, Z / S from it, OV 0
            jmp("disp", RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, RES_SEL=RES["ALU"])
        # ---- SP4-M (SP4 census, after the second Venom encounter): MUL.W <src>, Rf (85, F2 D = 1; census mul.w #q, Rf and mul.w #imm32, Rf): the source is
        # any src0 operand, as MULU.W's mulu_d1. MAME 0.289 op12.hxx opMULW: Rf <- low 32 bits of the SIGNED product; Z S from it; OV = (the high word of
        # the 64-bit product != 0); CY unchanged: mulu_tail with the signed multiplier. Reached only from g_mul's D = 1 branch, which trapped `mode`.
        if not mut.get("sp4m_off"):
            at("sp4_mul_d1")
            call("src0")                                  # T0 = the multiplier (source operand)
            pad(3)
            mulu_tail("sp4m", 3 if mut.get("sp4m_rn") else 1, 1, 0, signed=0 if mut.get("sp4m_unsigned") else 1)

        # ---- SHA.W <count>, Rf (BD, F2 D=1; 132E43 sha.w #F2, R2; GA2Play7 0605A4 sha.w #8, R1 and any count operand): the SHL.W count form with the arithmetic shifter op (SH_OP 1).
        # Positive count: left, negative: arithmetic right; flags as the shifter / size-masked pass (g_shl_d1). F1 and D=0 trap `mode` (until GA2Play7 every
        # count operand but #imm8 did too); SHA.B stays undispatched (SHA.H: g_shah).
        at("g_sha")
        p.append(word(CONSUME=2))
        if not mut.get("rp3_sha_anyf1"):
            br(C_F1, "sg_f1" if _SH else "trap_mode")
        br(C_D, "sg_d0" if _SH else "trap_mode", pol=1)
        operand(MS_B6)
        # GA2Play7: the #q count is accepted (0605A4 / 0605BC / 0605D4 sha.w #8, R1, the map-camera keyframe step of the stage-1 -> stage-2 map sequence;
        # src0's #q path gives T0 = q, 0..15, a positive = left count as MAME's (int8)(modval & 0x0F)). The trap branch is replaced by an empty word so
        # that every micro-address keeps its place (the parity note below). The sibling count operands go through the same src0 call and are accepted too:
        # a register count (src0_reg: its low byte, read as the signed byte count, as MAME's (int8) operand 1) and a memory count (a byte read); the
        # immediate-only branch becomes a branch to the next word (not a second empty word: tail,zero packing would pool two adjacent empty words and move every
        # later micro-address, flipping dispatch-table uaddr[0]). F1 (memory operand 2) and D=0 still trap `mode`; SHA.B stays undispatched.
        if mut.get("p7_sha_q_trap"):
            br(C_QUICK, "trap_mode")
        else:
            p.append(word())
        br(C_IMM, "trap_mode" if mut.get("p7_sha_regmem_trap") else "sha_count", pol=1)
        at("sha_count")
        call("src0")
        pad(4 if not mut.get("rp3_no_parity_pad") else 3)   # one wait word more than needed: keeps the address parity of the stub block, so dispatch-table uaddr[0] stays constant 1 (HW-001 caution)
        # OV: MAME (and the upstream RTL) set OV when the top `count` bits are not all the sign bit, which is the shifter unit's OV for count - 1 (the unit
        # compares count with the number of leading sign bits below the sign bit); a first pass with count - 1 (result bypass from a DEC word) updates OV only,
        # the second pass with count updates CY only, the size-masked pass S and Z.
        if not mut.get("rp3_sha_ov_native"):
            w(TADDR=T0, BSEL=A["RT"], ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"])
            w(RA_SEL=1, ASEL=A["RA"], BSEL=A["RES"], FWD_EN=1, SH_OP=1, RES_SEL=RES["SHIFT"], FLAG_UPD=0b0100, SIZE_SEL=1)
        w(RA_SEL=1, ASEL=A["RA"], TADDR=T0, BSEL=A["RT"], SH_OP=0 if mut.get("rp3_sha_shl") else 1, RES_SEL=RES["SHIFT"],
          FLAG_UPD=0b1100 if mut.get("rp3_sha_ov_native") else 0b1000, SIZE_SEL=1)
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], FLAG_UPD=0b0011, SIZE_SEL=1, WR_DST=WR["GPR"], WR_ASEL=1, BE_MODE=0)
        jmp("disp")

        # ---- MOVS.BH / MOVS.HW Rf, Rn (0A / 1C, F2 D=0, register specifier; 132E3D movs.hw R2, R2, 136D74 movs.bh R0, R0): Rn <- Rf sign-extended from size1,
        # written at size2. Only the two table entries that carry fmt[8] (ucond 17); MOVS.BW D=0, F1 and non-register operands trap `mode`.
        at("movs_d0")
        if not mut.get("rp3_movs_d0_anysize"):
            br(17, "trap_mode", pol=1)
        operand(MS_B6)
        if not mut.get("rp3_movs_d0_anyreg"):
            br(C_REGDIR, "movs_d0m" if _CV else "trap_mode", pol=1)
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["ZEXT" if mut.get("rp3_movs_d0_zext") else "SEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"])
        jmp("disp", ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], SIZE_SEL=2 if mut.get("rp3_movs_d0_word") else 1, BE_MODE=0, WR_DST=WR["GPR"], WR_ASEL=1 if mut.get("rp3_movs_d0_wrf") else 3, CONSUME=1)


        # ====================================================================================================================
        # R-play1 (experiments/MC-post1/README.md): the forms the MAME gameplay-entry path (frames 1-5600: coin, start, character select, stage 1, death /
        # continue) executes that still trapped after R-post3 (cls/trap_forms_5600). Each is reached only from a dispatch entry or a trap branch that trapped
        # before, or is one of the zero-cycle retargets documented in place (mdd_i, jsr/movea tag branches, the setf tail branch).
        # ====================================================================================================================
        # ---- JSR disp32[PC] (E8 F2 d32; 061458 jsr 61461[PC]): target = ipc + disp32, return address = ipc + 6 (jsr_normal's tagged-descriptor branch).
        at("jsr_pc")
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=2, CONSUME=5, ASEL=A["ZERO" if mut.get("pl_jsr_pc_noadd") else "PC"], BSEL=A["IMM"], ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)       # T1 = ipc + disp32
        w(ASEL=A["PC"], BSEL=A["CONST"], RCONST=7 if mut.get("pl_jsr_pc_ret7") else 6, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)                                 # T0 = ipc + 6
        jmp("jsr_tail")

        # ---- JSR disp32[PC](Rx) (E9, bank 1: index prefix 0xC0|x, then the base byte 0xF2; 100FF8 jsr 102700[PC](R2)): target = ipc + disp32 + Rx (the operand dimension of
        # JSR is a byte: MAME moddim 0, scale 1), return address = ipc + 7. Anything but the index prefix / a disp32[PC] base traps `mode`.
        at("jsr_x")
        p.append(word(CONSUME=1))                        # opcode
        operand(MS_OP0)
        chk_hi3(0, 6, ("jrx" if _JR and not smc_test else "jsr_dd") if _S3B["js"] else "trap_mode")   # the index prefix only; S3-B js: the double displacements (jr: via jrx)
        w(RB_SEL=3, AGU_BASE=5, AGU_OFF=0, AGU_IDX=1, RES_SEL=RES["AGU"], WR_DST=WR["TEMP"], TADDR=5, CONSUME=1, SIZE_SEL=0)       # T5 = Rx (size1 = byte); the prefix is consumed
        operand(MS_ZERO)
        if not mut.get("pl_jsrx_anybase"):
            br(C_TAG, "jsr_xb")
            jmp("jsr_xi" if _JX else "trap_mode")        # jx: the other direct bases (a zero-cycle retarget of the trap branch)
        at("jsr_xb")
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=2, CONSUME=5, ASEL=A["PC"], BSEL=A["IMM"], ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)       # T1 = ipc + disp32
        if _JX:
            at("jsr_xb2")
        w(ASEL=A["PC"], BSEL=A["CONST"], RCONST=6 if mut.get("pl_jsrx_ret6") else 7, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)                                 # T0 = ipc + 7
        if _JX and not mut.get("jx_no_ddguard"):
            # jx: the tagged class also holds the PC double displacements (FC / FD / FE, S3-A; bit 4 set), which are not an indexed base: they were taken
            # for disp32[PC] here. The first wait word becomes the guard (never taken for disp32[PC] or /abs: no cycle change), before any effect.
            br(22, "trap_mode")
            pad(1)
        else:
            pad(2)
        w(ASEL=A["RT"], TADDR=5, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA" if mut.get("pl_jsrx_noidx") else "ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])                    # T1 += Rx
        pad(3)
        jmp("jsr_tail")
        if _JX:
            # ---- jx: JSR <base>(Rx) (E9, index prefix) on the other direct bases. Here the prefix is consumed, T5 = Rx (scale 1: JSR's operand is a byte
            # address, MAME moddim 0) and the base specifier is looked up, at window offset 0: exactly the state of a plain JSR (E8) after its opcode.
            #   register-based d8 / d16 / d32[Rn], [Rn], and d8 / d16[PC]: through the existing jsr_rb (T0 = ipc + 1 + base length, T1 = the base address);
            #       jsr_rb2's fmt[8] branch then comes to jsr_xfix: T0 += 1 (the prefix byte), T1 += Rx.
            #   /abs: T1 = the 32-bit address, then jsr_xb's own tail (T0 = ipc + 7, T1 += Rx).
            # Immediate bases and the memory-indirect bases ([d[Rn]], [d[PC]], [/abs]) trap `mode` (jsr_rb's group checks), as before.
            at("jsr_xi")
            br(C_IMM, "trap_mode")
            if not mut.get("jx_no_rb"):
                br(22, "jsr_rb")
            w(IMM_LD=1, IMM_OFS=1, IMM_SZ=2, CONSUME=5, ASEL=A["PC" if mut.get("jx_abs_pc") else "ZERO"], BSEL=A["IMM"], ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)   # T1 = the address
            jmp("jsr_xb2")
            at("jsr_xfix")
            w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=mut.get("jx_ret", 1), ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)     # T0 = ipc + 2 + base length
            w(ASEL=A["RT"], TADDR=1 if mut.get("jx_idx_t1") else 5, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA" if mut.get("jx_noidx") else "ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])   # T1 += Rx
            jmp("jsr_tail")

        # ---- PUSH Rn (EF, bank 1; 064915 push R0): SP <- SP - 4; word store of R[n] (the value before the SP update) at [SP]. Other bank-1 operands trap `mode`.
        at("push_r")
        p.append(word(CONSUME=1))
        operand(MS_OP0)
        br(C_REGDIR, "push_rr")
        jmp("push_m" if _S3B["pp"] else "trap_mode")     # S3-B pp: a bank-1 memory operand ([Rn+], [-Rn], double displacement, indexed) -> the memory path
        at("push_rr")
        jmp("push_tail", RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0, CONSUME=1, SIZE_SEL=2, BE_MODE=1)

        # ---- POP Rn (E7, bank 1; 06492E pop R0): R[n] <- the word at [SP]; SP <- SP + 4 first (MAME: a pop into SP leaves the popped value). Other operands trap `mode`.
        at("pop_r")
        p.append(word(CONSUME=1))
        operand(MS_OP0)
        br(C_REGDIR, "pop_rr")
        jmp("pop_m_go" if _S3B["pp"] else "trap_mode")   # S3-B pp: a bank-1 memory operand -> the memory path
        at("pop_rr")
        w(ASEL=A["SP"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"])
        pad(2)
        bus(1, 3)
        pad(4)
        mdr_to_temp(T0)
        w(ASEL=A["CONST"], RCONST=8 if mut.get("pl_pop_sp8") else 4, BSEL=A["SP"], ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"])
        if mut.get("pl_pop_nosp"):
            p.append(word())
        else:
            w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=31)
        pad(1)
        w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=3, CONSUME=1)
        jmp("disp")

        # ---- GA2Play3: MOVS F1 <src>, <memory> (0A / 0C / 1C; 064425 movs.bh #F5, 84[R20], 064435 movs.bh #A, 84[R20]: PLAYER SELECT cursor): operand 2 (size2) <- the
        # source sign-extended from size1 (MAME opMOVSBH / BW / HW, F12WriteSecondOperand). A register destination traps `mode`, an immediate one `immdest`.
        at("movs_f1")
        call("src0")
        operand(MS_B5)
        if not mut.get("p3_movs_f1_anydst"):
            br(C_REGDIR, "movs_f1r" if _CV else "trap_mode")
        br(C_IMM, "trap_immdest")
        call("ea1")
        p.append(word())
        w(TADDR=T0, ASEL=A["RT"], ALU_OP=ALU["ZEXT" if mut.get("p3_movs_f1_zext") else "SEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"], WR_DST=WR["MDR"])
        pad(2)
        p.append(word(BUS_OP=2, BUS_SIZE=0, SIZE_SEL=0 if mut.get("p3_movs_f1_wr1") else 1))
        jmp("disp")

        # ---- NEG F2 D=0 (39 / 3B / 3D Rf, <register | memory>; 101DEB neg.b R0, 72[R20], 064863 neg.w R0, R0, 105719 neg.h R0, 48[R20]): operand 2 <- 0 - Rf (size2).
        at("neg_d0")
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["ZEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)
        operand(MS_B6)
        br(C_REGDIR, "neg_d0r")
        br(C_IMM, "trap_immdest")
        call("ea1")
        p.append(word())
        w(TADDR=T0, ASEL=A["RT"], WR_DST=WR["MDR"], **neg_f)
        pad(2)
        p.append(word(BUS_OP=2, BUS_SIZE=3 if mut.get("pl_neg_d0_word") else 0, SIZE_SEL=1))
        jmp("disp")
        at("neg_d0r")
        jmp("disp", RA_SEL=1, ASEL=A["RA"], BE_MODE=0, WR_DST=WR["GPR"], WR_ASEL=1 if mut.get("pl_neg_d0_wrf") else 3, CONSUME=1, **neg_f)

        # ---- ADDC.W Rf, Rn (94, F2 D=0, register specifier; 1304D5 addc.w R3, R3): Rn <- Rn + Rf + CY; Z S OV CY (MAME ADDL with the carry in).
        at("g_addc")
        p.append(word(CONSUME=2))
        br(C_F1, "trap_mode")
        if not mut.get("pl_addc_d1"):
            br(C_D, "trap_mode")
        operand(MS_B6)
        br(C_REGDIR, "addc_r")
        jmp("trap_mode")
        at("addc_r")
        jmp("disp", RA_SEL=1, ASEL=A["RA"], RB_SEL=3, BSEL=A["RB"], ALU_OP=ALU["ADD" if mut.get("pl_addc_add") else "ADDC"], FLAG_UPD=0b1111, RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=3, CONSUME=1, SIZE_SEL=2, BE_MODE=1)

        # ---- XCH.H Rf, Rn (43, F2 D=0, register specifier; 133C86 xch.h R3, R4): the low halves swap, the upper halves stay. Flags unchanged.
        at("g_xchh")
        p.append(word(CONSUME=2))
        br(C_F1, "xch_f1" if _S3B["xc"] else "trap_mode")
        if mut.get("p8_xchh_d1_trap"):
            br(C_D, "trap_mode")
        else:
            p.append(word())                             # GA2Play8: D=1 accepted (the exchange is symmetric); an empty word keeps the layout
        operand(MS_B6)
        br(C_REGDIR, "xchh_r")
        jmp("trap_mode" if mut.get("p8_xchh_mem_trap") else "xchh_mem")      # GA2Play8: memory operand -> xchh_mem (was trap `mode`)
        at("xchh_r")
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)
        w(RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
        pad(2)
        # SP3-F: the B bus of these two PASSA words is unused; its default select (0 = RA, RA_SEL 0 = R0) made v2_sim_checks report a read of R0 while the
        # first word's write of Rn = R0 was pending (xch.h R1, R0, Level 1 census). Not a datapath defect (PASSA ignores B); B now selects the constant zero (15).
        xb_ = {} if mut.get("sp3f_xchh_bra") else dict(BSEL=A["ZERO"])
        w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], SIZE_SEL=2 if mut.get("pl_xchh_word") else 1, BE_MODE=0, WR_DST=WR["GPR"], WR_ASEL=3, **xb_)
        jmp("disp", ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], SIZE_SEL=2 if mut.get("pl_xchh_word") else 1, BE_MODE=0, WR_DST=WR["GPR"], WR_ASEL=1, CONSUME=1, **xb_)

        # ---- MUL.B (81) / MUL.H (83): operand 2 <- the low byte / halfword of the SIGNED product, Z S from it, OV = (the 32-bit product >> 8 / 16) != 0 (so any negative
        # product sets OV, MAME opMULB / opMULH), CY unchanged. F2 D=0 with a register specifier (064290 mul.h R1, R0, 064C1A mul.b R1, R0) and F2 D=1 with any source
        # (130D9B mul.h #3, R4). fmt[8] (ucond 17) = the byte entry. F1 and D=0 non-register operands trap `mode`.
        at("g_mulhb")
        p.append(word(CONSUME=2))
        br(C_F1, "trap_mode")
        br(C_D, "mulhb_d1")
        mext = ALU["ZEXT" if mut.get("pl_mul_zx") else "SEXT"]
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=mext, SIZE_SEL=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)     # T0 = sext(Rf)
        operand(MS_B6)
        br(C_REGDIR, "mulhb_d0r")
        jmp("trap_mode")
        at("mulhb_d0r")
        w(RA_SEL=3, ASEL=A["RA"], ALU_OP=mext, SIZE_SEL=0, RES_SEL=RES["ALU"])
        w(ASEL=A["RT"], TADDR=T0, BSEL=A["RES"], FWD_EN=1, MD_START=1, MD_SIGNED=1, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"])
        jmp("mulhb_w")
        at("mulhb_d1")
        call("src0")
        pad(3)
        w(ASEL=A["RT"], TADDR=T0, ALU_OP=mext, SIZE_SEL=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        pad(3)
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=mext, SIZE_SEL=0, RES_SEL=RES["ALU"])
        w(ASEL=A["RT"], TADDR=T0, BSEL=A["RES"], FWD_EN=1, MD_START=1, MD_SIGNED=1, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"])
        at("mulhb_w")
        pad(5)
        here_ = len(p)
        p.append(word(NXT=2, CPOL=1, JADDR=here_, **cond(9)))     # wait while the multiplier is busy
        w(ASEL=A["MDLO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
        pad(3)
        br(C_D, "mulhb_wd1")
        w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, SIZE_SEL=2 if mut.get("pl_mul_wsize") else 1, RES_SEL=RES["ALU"], BE_MODE=0, WR_DST=WR["GPR"], WR_ASEL=1 if mut.get("pl_mul_d0_wrf") else 3, CONSUME=1)
        jmp("mulhb_ov")
        at("mulhb_wd1")
        w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, SIZE_SEL=1, RES_SEL=RES["ALU"], BE_MODE=0, WR_DST=WR["GPR"], WR_ASEL=1)
        at("mulhb_ov")
        br(17, "mulhb_ovb")
        jmp("mulhb_ovt", ASEL=A["RT"], TADDR=1, BSEL=A["CONST"], RCONST=8 if mut.get("pl_mul_ovb8") else 16, SH_OP=6, RES_SEL=RES["SHIFT"], SIZE_SEL=2, BE_MODE=1)
        at("mulhb_ovb")
        w(ASEL=A["RT"], TADDR=1, BSEL=A["CONST"], RCONST=16 if mut.get("pl_mul_ovb16") else 8, SH_OP=6, RES_SEL=RES["SHIFT"])
        at("mulhb_ovt")
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "disp") if not mut.get("pl_mul_noov") else jmp("disp")
        w(ASEL=A["PSW"], BSEL=A["CONST"], RCONST=4, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"], WR_DST=WR["PSW"])      # OV <- 1
        jmp("disp")

        # ---- DIV.B (A1) / DIV.H (A3) / REM.B (50) <src>, Rf (F2 D=1; 0649CA div.b #A, R1, 063F74 div.h #50, R0, 0649D8 rem.b #A, R0): signed, truncating, the size-wide
        # quotient / remainder written to R[fld1]'s low byte / halfword; Z S from it, CY unchanged. DIV: divisor 0: Rf unchanged, OV = 0; the most negative value / -1: Rf
        # unchanged, OV = 1 (MAME). REM: divisor 0: Rf unchanged; OV = 0. fmt[8] (ucond 17) = REM. Other formats trap `mode`.
        at("g_divhb")
        p.append(word(CONSUME=2))
        br(C_F1, "trap_mode")
        br(C_D, "dvhb_d1")
        jmp("trap_mode" if mut.get("p8_divhb_d0_trap") or mut.get("sp3e_d0_off") or mut.get("sp3e_off") else "sp3_dvs_d0")   # P1.0 R2 (release union): SP3-E sp3_dvs_d0 over GA2Play8 dvhb_d0
        at("dvhb_d1")
        call("src0")
        pad(3)
        w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["SEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        pad(3)
        w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        pad(2)
        if not mut.get("pl_dv_noz"):
            br(C_ZERO, "dvhb_z")
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["SEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"])
        w(ASEL=A["RT"], TADDR=T0, BSEL=A["RES"], FWD_EN=1, MD_START=1, MD_SIGNED=0 if mut.get("pl_dv_unsigned") else 1, ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"])
        pad(5)
        here_ = len(p)
        p.append(word(NXT=2, CPOL=1, JADDR=here_, **cond(9)))     # wait while the divider is busy
        w(ASEL=A["MDLO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
        w(ASEL=A["MDHI"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=2)
        pad(3)
        if not mut.get("pl_dv_remq"):
            br(17, "dvhb_rem")
        w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["SEXT"], SIZE_SEL=1, RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
        pad(2)
        if not mut.get("pl_dv_nochk"):
            br(C_ZERO, "dvhb_ov", pol=1)                     # the quotient does not fit the size: -MIN / -1
        jmp("disp", ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, SIZE_SEL=1, RES_SEL=RES["ALU"], BE_MODE=0, WR_DST=WR["GPR"], WR_ASEL=1)
        at("dvhb_rem")
        jmp("disp", ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, SIZE_SEL=1, RES_SEL=RES["ALU"], BE_MODE=0, WR_DST=WR["GPR"], WR_ASEL=1)
        at("dvhb_ov")
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, SIZE_SEL=1, RES_SEL=RES["ALU"])
        pad(3)
        if not mut.get("pl_dv_noovset"):
            w(ASEL=A["PSW"], BSEL=A["CONST"], RCONST=4, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"], WR_DST=WR["PSW"])      # OV <- 1
        jmp("disp")
        at("dvhb_z")
        jmp("disp", RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, SIZE_SEL=1, RES_SEL=RES["ALU"])

        # ---- GA2Play4: MULU.H (93) <src>, Rf (F2 D=1, any source; 13404A mulu.h 6C[R20], R2: the stage-1 boss health bar) and Rf, Rn (F2 D=0, register specifier):
        # operand 2 <- the low halfword of the UNSIGNED product of the two halfwords; Z S from it, OV = (the 32-bit product >> 16) != 0, CY unchanged (MAME opMULUH;
        # vectors). The MUL.H path (g_mulhb) with zero-extension and the unsigned multiplier; the write / OV tail is MUL.H's (dispatch fmt[8] = 0: halfword).
        # F1 and a D=0 non-register specifier trap `mode`.
        muext = ALU["SEXT" if mut.get("p4_muluh_sext") else "ZEXT"]
        musg = 1 if mut.get("p4_muluh_signed") else 0
        at("g_muluh")
        p.append(word(CONSUME=2))
        br(C_F1, "trap_mode")
        br(C_D, "muluh_d1")
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=muext, SIZE_SEL=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)     # T0 = zext(Rf)
        operand(MS_B6)
        br(C_REGDIR, "muluh_d0r")
        jmp("trap_mode")
        at("muluh_d0r")
        w(RA_SEL=1 if mut.get("p4_muluh_d0_rf") else 3, ASEL=A["RA"], ALU_OP=muext, SIZE_SEL=0, RES_SEL=RES["ALU"])
        w(ASEL=A["RT"], TADDR=T0, BSEL=A["RES"], FWD_EN=1, MD_START=1, MD_SIGNED=musg, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"])
        jmp("mulhb_w")
        at("muluh_d1")
        call("src0")
        pad(3)
        w(ASEL=A["RT"], TADDR=T0, ALU_OP=muext, SIZE_SEL=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        pad(3)
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=muext, SIZE_SEL=0, RES_SEL=RES["ALU"])
        w(ASEL=A["RT"], TADDR=T0, BSEL=A["RES"], FWD_EN=1, MD_START=1, MD_SIGNED=musg, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"])
        jmp("mulhb_w")

        # ---- GA2Play4: DIVU.H (B3) <src>, Rf (F2 D=1, any source; 134045 divu.h 10C[R20], R2: the stage-1 boss health bar) and Rf, Rn (F2 D=0, register specifier;
        # 065699 divu.h R6, R5: end of stage 1): operand 2 <- its halfword / the halfword divisor, UNSIGNED, truncating; written as a halfword (upper register bytes kept);
        # Z S from it, OV = 0, CY unchanged; divisor 0: operand 2 unchanged, Z S from it, OV = 0 (MAME opDIVUH; vectors). F1 and a D=0 non-register specifier trap `mode`.
        def dvuh_body(sx, rs, c1, rem=False):
            pad(3)
            w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            pad(2)
            if not mut.get("p4_divuh_noz"):
                br(C_ZERO, f"dvuh_z{sx}")
            w(RA_SEL=rs, ASEL=A["RA"], ALU_OP=ALU["SEXT" if mut.get("p4_divuh_signed") else "ZEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"])
            w(ASEL=A["RT"], TADDR=T0, BSEL=A["RES"], FWD_EN=1, MD_START=1, MD_SIGNED=1 if mut.get("p4_divuh_signed") else 0, ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"])
            pad(5)
            here_ = len(p)
            p.append(word(NXT=2, CPOL=1, JADDR=here_, **cond(9)))     # wait while the divider is busy
            w(ASEL=A["MDHI" if (mut.get("p4_divuh_rem") if not rem else not mut.get("p8_remub_quot")) else "MDLO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
            pad(3)
            jmp("disp", ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, SIZE_SEL=2 if mut.get("p4_divuh_word") else 1, RES_SEL=RES["ALU"], BE_MODE=0,
                WR_DST=WR["GPR"], WR_ASEL=rs, **({"CONSUME": 1} if c1 else {}))
            at(f"dvuh_z{sx}")
            jmp("disp", RA_SEL=rs, ASEL=A["RA"], ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, SIZE_SEL=1, RES_SEL=RES["ALU"], **({"CONSUME": 1} if c1 else {}))
        at("g_divuh")
        p.append(word(CONSUME=2))
        br(C_F1, "trap_mode")
        br(C_D, "dvuh_d1")
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["ZEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)     # T0 = the divisor zext(Rf)
        operand(MS_B6)
        br(C_REGDIR, "dvuh_d0r")
        jmp("trap_mode")
        at("dvuh_d0r")
        dvuh_body("_d0", 1 if mut.get("p4_divuh_d0_rf") else 3, True)
        at("dvuh_d1")
        call("src0")
        pad(3)
        w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["ZEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        dvuh_body("_d1", 1, False)

        # ---- SHA.H <count>, Rf (BB, F2 D=1; 130D9E sha.h #FE, R4, 063FBB sha.h #2, R1) and SHA.H #imm8, <mem> (F1; 073F9A sha.h #FF, 48[R20]): the SHA.W scheme (g_sha) on the
        # halfword: T0 = count (any src0 operand), T1 = the value; OV from a pass with count - 1, CY from the pass with count, Z S from the size-masked result.
        at("g_shah")
        p.append(word(CONSUME=2))
        br(C_F1, "shah_f1")
        br(C_D, "shah_d1")
        jmp("sg_d0" if _SH else "trap_mode")
        at("shah_d1")
        call("src0")
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["SEXT"], SIZE_SEL=1, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
        pad(3)
        at("shah_core")
        w(TADDR=T0, BSEL=A["RT"], ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        pad(3)
        w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=T0, SH_OP=1, RES_SEL=RES["SHIFT"], FLAG_UPD=0 if mut.get("pl_shah_noov") else 0b0100, SIZE_SEL=1)
        w(TADDR=T0, BSEL=A["RT"], ALU_OP=ALU["INC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        pad(3)
        w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=T0, SH_OP=0 if mut.get("pl_shah_shl") else 1, RES_SEL=RES["SHIFT"], FLAG_UPD=0b1000, SIZE_SEL=1, WR_DST=WR["TEMP"])
        pad(3)
        br(C_F1, "shah_mem")
        jmp("disp", ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], FLAG_UPD=0b0011, SIZE_SEL=2 if mut.get("pl_shah_word") else 1, WR_DST=WR["GPR"], WR_ASEL=1, BE_MODE=0)
        at("shah_mem")
        w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], FLAG_UPD=0b0011, SIZE_SEL=1, WR_DST=WR["MDR"])
        pad(2)
        if not mut.get("pl_shah_nostore"):
            p.append(word(BUS_OP=2, BUS_SIZE=0, SIZE_SEL=1))
        jmp("disp")
        at("shah_f1")
        call("src0")
        operand(MS_B5)
        br(C_REGDIR, "sg_dreg" if _SH else "trap_mode")
        br(C_IMM, "trap_immdest")
        call("ea1")
        p.append(word())
        p.append(word(BUS_OP=1, BUS_SIZE=0, SIZE_SEL=1))
        pad(4)
        w(ASEL=A["MDR"], ALU_OP=ALU["SEXT"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1, SIZE_SEL=1)
        pad(3)
        jmp("shah_core")

        # ---- GA2Play8: DIV.B (A1) / DIV.H (A3) / REM.B (50) Rf, Rn (F2 D=0, register specifier; 0606AF div.h R0, R1: the stage-2 -> stage-3 map script, the GA2Play7
        # hardware freeze readout P0606AF TRP U618): the divisor is Rf, the dividend and the destination Rn; otherwise the D=1 routine word for word (signed,
        # truncating, size-wide quotient / remainder, Z S from it, CY unchanged; divisor 0: Rn unchanged, OV 0; the most negative value / -1: Rn unchanged, OV 1).
        # A D=0 non-register specifier traps `mode`. Emitted here, after every existing routine, and entered through the existing one-word jump in g_divhb.
        drs = 1 if mut.get("p8_divhb_d0_rf") else 3                 # the dividend register (Rn)
        dws = 1 if mut.get("p8_divhb_d0_wrf") else 3                # the destination register (Rn)
        at("dvhb_d0")
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["SEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)     # T0 = the divisor sext(Rf)
        operand(MS_B6)
        br(C_REGDIR, "dvhb_d0r")
        jmp("trap_mode")
        at("dvhb_d0r")
        pad(3)
        w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        pad(2)
        if not mut.get("p8_divhb_d0_noz"):
            br(C_ZERO, "dvhb_z0")
        w(RA_SEL=drs, ASEL=A["RA"], ALU_OP=ALU["SEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"])
        w(ASEL=A["RT"], TADDR=T0, BSEL=A["RES"], FWD_EN=1, MD_START=1, MD_SIGNED=1, ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"])
        pad(5)
        here_ = len(p)
        p.append(word(NXT=2, CPOL=1, JADDR=here_, **cond(9)))     # wait while the divider is busy
        w(ASEL=A["MDLO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
        w(ASEL=A["MDHI"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=2)
        pad(3)
        br(17, "dvhb_rem0")
        w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["SEXT"], SIZE_SEL=1, RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "dvhb_ov0", pol=1)                      # the quotient does not fit the size: -MIN / -1
        jmp("disp", ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, SIZE_SEL=1, RES_SEL=RES["ALU"], BE_MODE=0, WR_DST=WR["GPR"], WR_ASEL=dws, CONSUME=1)
        at("dvhb_rem0")
        jmp("disp", ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, SIZE_SEL=1, RES_SEL=RES["ALU"], BE_MODE=0, WR_DST=WR["GPR"], WR_ASEL=dws, CONSUME=1)
        at("dvhb_ov0")
        w(RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, SIZE_SEL=1, RES_SEL=RES["ALU"])
        pad(3)
        w(ASEL=A["PSW"], BSEL=A["CONST"], RCONST=4, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"], WR_DST=WR["PSW"])      # OV <- 1
        jmp("disp", CONSUME=1)
        at("dvhb_z0")
        jmp("disp", RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, SIZE_SEL=1, RES_SEL=RES["ALU"], CONSUME=1)

        # ---- GA2Play8 (static coverage of the code reachable from everything MAME executed): XCH.H Rf, <memory> (43, F2 D=0 / D=1; 064D3D xch.h R13, 16[R20],
        # 064D41 xch.h R14, 8E[R20], 134EF0 xch.h R7, 24[R20]): T0 = R[fld1], then XCH.W's memory path (sizes from the dispatch entry: halfword).
        at("xchh_mem")
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)      # T0 = R[fld1]
        jmp("xchw_mem")

        # ---- GA2Play8: PUSH <memory> (EE, bank 0; 0742A0 push 34[R20]): the word at the operand is read first, then SP <- SP - 4 and the word stored at [SP]
        # (MAME opPUSH: ReadAM, then the stack write).
        at("push_m")
        call("ea0")
        p.append(word())
        bus(1, 3)                                        # word read at the operand
        pad(4)
        mdr_to_temp(T0)
        pad(1)
        jmp("push_tail")

        # ---- GA2Play8: POP <memory> (E6, bank 0; 0742B2 pop 34[R20]): the word at [SP] is read, SP <- SP + 4, then the word is stored at the operand (its
        # address computed after the SP update, as MAME opPOP). An immediate operand traps `immdest`.
        at("pop_m")
        p.append(word(CONSUME=1))
        operand(MS_OP0)
        br(C_IMM, "trap_immdest")
        at("pop_m_go")
        w(ASEL=A["SP"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"])
        pad(2)
        bus(1, 3)
        pad(4)
        mdr_to_temp(T0)
        w(ASEL=A["CONST"], RCONST=4, BSEL=A["SP"], ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"])
        if not mut.get("p8_pop_m_nosp"):
            w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=31)
        else:
            p.append(word())
        pad(1)
        operand(MS_OP0)                                  # the specifier is looked up again (the stack read above used the bus): ea0 decodes it
        call("ea0")
        p.append(word())
        mdr_from_temp(T0)
        p.extend([word()] * 2)
        bus(2, 3 if not mut.get("p8_pop_m_byte") else 0)        # word store at the operand
        jmp("disp")

        # ---- GA2Play8: REMU.B (51) <src>, Rf (F2 D=1, any source; 130C40 remu.b #A, R1) and Rf, Rn (F2 D=0, register): DIVU.B's routine (g_divuh, dispatched
        # with byte sizes, 130C3D divu.b #A, R0) with the remainder written. Divisor 0: the operand unchanged, Z S from it, OV 0.
        at("g_remub")
        p.append(word(CONSUME=2))
        br(C_F1, "trap_mode")
        br(C_D, "remub_d1")
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["ZEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)     # T0 = the divisor zext(Rf)
        operand(MS_B6)
        br(C_REGDIR, "remub_d0r")
        jmp("trap_mode")
        at("remub_d0r")
        dvuh_body("_rd0", 3, True, rem=True)
        at("remub_d1")
        call("src0")
        pad(3)
        w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["ZEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        dvuh_body("_rd1", 1, False, rem=True)

        # ====================================================================================================================
        # SM1 (Spider-Man, sm/spidman): the unsigned twins of MUL.B / MUL.H and REM.B, appended here so that no earlier routine changes.
        # SHA.B needs no routine: g_shah takes both sizes from the dispatch format (dtab[0xB9] below).
        # `sm_*` knobs are TEST-ONLY mutants (experiments/SM1-spidman/sm_mutants.py); never set by default.
        # ====================================================================================================================
        # ---- MULU.B (91) / MULU.H (93): MAME opMULUB / opMULUH: operand 2 <- the low byte / halfword of the UNSIGNED product of the zero-extended operands,
        # Z S from it, OV = (product >> 8 / 16) != 0, CY unchanged. F2 D=0 with a register specifier (mulu.h R2, R2) and F2 D=1 with any source
        # (mulu.h #384, R0; mulu.b #5, R10). fmt[8] (ucond 17) = byte. F1 / D=0 non-register trap `mode`. The tail (wait, write, OV) is g_mulhb's.
        uext = ALU["SEXT" if mut.get("sm_mulu_sext") else "ZEXT"]
        usg = 1 if mut.get("sm_mulu_signed") else 0
        at("g_muluhb")
        p.append(word(CONSUME=2))
        br(C_F1, "trap_mode")
        br(C_D, "muluhb_d1")
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=uext, SIZE_SEL=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)     # T0 = zext(Rf)
        operand(MS_B6)
        br(C_REGDIR, "muluhb_d0r")
        jmp("trap_mode")
        at("muluhb_d0r")
        w(RA_SEL=3, ASEL=A["RA"], ALU_OP=uext, SIZE_SEL=0, RES_SEL=RES["ALU"])
        w(ASEL=A["RT"], TADDR=T0, BSEL=A["RES"], FWD_EN=1, MD_START=1, MD_SIGNED=usg, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"])
        jmp("mulhb_w")
        at("muluhb_d1")
        call("src0")
        pad(3)
        w(ASEL=A["RT"], TADDR=T0, ALU_OP=uext, SIZE_SEL=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        pad(3)
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=uext, SIZE_SEL=0, RES_SEL=RES["ALU"])
        w(ASEL=A["RT"], TADDR=T0, BSEL=A["RES"], FWD_EN=1, MD_START=1, MD_SIGNED=usg, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"])
        jmp("mulhb_w")

        # (U1 merge: SpidPlay1's REMU.B D=1 routine `g_remub` removed; GA2Play8's g_remub, D=1 any source and D=0 register, serves opcode 51.)
        # ---- REMU.B (51) <src>, Rf (F2 D=1; remu.b #3, R0): MAME opREMUB: OV = 0; if the divisor (byte) is nonzero, Rf's low byte <- (unsigned) Rf.b % divisor;
        # Z S from Rf's low byte either way; CY unchanged. Other formats trap `mode`. Divisor 0 and the remainder write are g_divhb's (dvhb_z, dvhb_rem).
        rext = ALU["SEXT" if mut.get("sm_remu_sext") else "ZEXT"]
        at("g_remub_sp")   # release union: SP3's REMU routine, renamed (P1.0 kept it beside GA2Play8's g_remub)
        p.append(word(CONSUME=2))
        br(C_F1, "trap_mode")
        br(C_D, "rmub_d1")
        jmp("trap_mode" if mut.get("sp3e_d0_off") or mut.get("sp3e_off") else "sp3_dvu_d0")                # SP3-E: F2 D = 0 with a register operand (was trap `mode`)
        at("rmub_d1")
        call("src0")
        pad(3)
        w(ASEL=A["RT"], TADDR=T0, ALU_OP=rext, SIZE_SEL=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        pad(3)
        w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        pad(2)
        if not mut.get("sm_remu_noz"):
            br(C_ZERO, "dvhb_z")
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=rext, SIZE_SEL=0, RES_SEL=RES["ALU"])
        w(ASEL=A["RT"], TADDR=T0, BSEL=A["RES"], FWD_EN=1, MD_START=1, MD_SIGNED=1 if mut.get("sm_remu_signed") else 0, ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"])
        pad(5)
        here_ = len(p)
        p.append(word(NXT=2, CPOL=1, JADDR=here_, **cond(9)))     # wait while the divider is busy
        w(ASEL=A["MDLO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
        w(ASEL=A["MDHI"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=2)
        pad(3)
        if mut.get("sm_remu_quot"):                      # TEST-ONLY mutant: writes the quotient
            jmp("disp", ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, SIZE_SEL=1, RES_SEL=RES["ALU"], BE_MODE=0, WR_DST=WR["GPR"], WR_ASEL=1)
        else:
            jmp("dvhb_rem")

        # ====================================================================================================================
        # SP3-E (Level 1 census; MAME 0.289 op12.hxx opDIVB / H / W, opDIVUB / UH, opREMUB / UH, opDIVX): divide / remainder forms the census executes that trapped.
        # Every routine is reached only from a dispatch entry that trapped (B1 / B3 / 53 / A6) or from a D = 0 branch that trapped (g_div, g_divhb, g_remub), so
        # no form that already executed changes its words or its cycle count.
        # ====================================================================================================================
        if not mut.get("sp3e_off"):
            dsg_ = 1 if mut.get("sp3e_dvu_signed") else 0
            # ---- DIVU.B (B1) / DIVU.H (B3) <src>, Rf (F2 D = 1; census divu.h #q / #imm16, Rf, divu.b #q, Rf): OV = 0; a nonzero divisor (size) gives
            # Rf.size <- Rf.size / divisor (unsigned), the upper bits kept; Z S from Rf.size either way; CY unchanged. g_remub's words, writing the quotient.
            at("g_divub")
            p.append(word(CONSUME=2))
            br(C_F1, "trap_mode")
            br(C_D, "dvub_d1")
            jmp("sp3_dvu_d0")
            at("dvub_d1")
            call("src0")
            pad(3)
            w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["ZEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
            pad(3)
            w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            pad(2)
            if not mut.get("sp3e_noz"):
                br(C_ZERO, "dvhb_z")                     # divisor 0: Rf unchanged, Z S from it, OV 0
            w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["ZEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"])
            w(ASEL=A["RT"], TADDR=T0, BSEL=A["RES"], FWD_EN=1, MD_START=1, MD_SIGNED=dsg_, ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"])
            pad(5)
            here_ = len(p)
            p.append(word(NXT=2, CPOL=1, JADDR=here_, **cond(9)))
            w(ASEL=A["MDLO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
            w(ASEL=A["MDHI"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=2)
            pad(3)
            jmp("disp", ASEL=A["RT"], TADDR=2 if mut.get("sp3e_dvu_rem") else 1, ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, SIZE_SEL=1, RES_SEL=RES["ALU"], BE_MODE=0, WR_DST=WR["GPR"], WR_ASEL=1)

            # ---- unsigned F2 D = 0 Rf, Rn (register specifier; census divu.h Rf, Rn): divisor = Rf.size, dividend / destination = Rn.size; fmt[8] (ucond 17) = REMU
            # (remu.b / remu.h through g_remub). Memory operands trap `mode`.
            at("sp3_dvu_d0")
            operand(MS_B6)
            br(C_REGDIR, "dvu0_r")
            jmp("trap_mode")
            at("dvu0_r")
            w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["ZEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)      # T0 = the divisor Rf
            pad(3)
            w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            pad(2)
            if not mut.get("sp3e_noz"):
                br(C_ZERO, "dvu0_z")
            w(RA_SEL=1 if mut.get("sp3e_d0_swap") else 3, ASEL=A["RA"], ALU_OP=ALU["ZEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"])   # the dividend Rn
            w(ASEL=A["RT"], TADDR=T0, BSEL=A["RES"], FWD_EN=1, MD_START=1, MD_SIGNED=dsg_, ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"])
            pad(5)
            here_ = len(p)
            p.append(word(NXT=2, CPOL=1, JADDR=here_, **cond(9)))
            w(ASEL=A["MDLO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
            w(ASEL=A["MDHI"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=2)
            pad(3)
            br(17, "dvu0_rem")
            jmp("disp", ASEL=A["RT"], TADDR=2 if mut.get("sp3e_dvu_rem") else 1, ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, SIZE_SEL=1, RES_SEL=RES["ALU"], BE_MODE=0, WR_DST=WR["GPR"], WR_ASEL=3, CONSUME=1)
            at("dvu0_rem")
            jmp("disp", ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, SIZE_SEL=1, RES_SEL=RES["ALU"], BE_MODE=0, WR_DST=WR["GPR"], WR_ASEL=3, CONSUME=1)
            at("dvu0_z")
            jmp("disp", RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, SIZE_SEL=1, RES_SEL=RES["ALU"], CONSUME=1)

            # ---- signed F2 D = 0 Rf, Rn for DIV.B / DIV.H / REM.B (g_divhb; census div.h Rf, Rn): dvhb's words with divisor = Rf, dividend / destination = Rn.
            # MAME opDIVH: OV = (Rn.h == 0x8000 && Rf.h == 0xFFFF); divisor nonzero and no OV: Rn.h <- Rn.h / Rf.h; Z S from Rn.h either way; CY unchanged.
            at("sp3_dvs_d0")
            operand(MS_B6)
            br(C_REGDIR, "dvs0_r")
            jmp("trap_mode")
            at("dvs0_r")
            w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["SEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)      # T0 = sext(Rf)
            pad(3)
            w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            pad(2)
            if not mut.get("sp3e_noz"):
                br(C_ZERO, "dvs0_z")
            w(RA_SEL=1 if mut.get("sp3e_d0_swap") else 3, ASEL=A["RA"], ALU_OP=ALU["SEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"])  # sext(Rn)
            w(ASEL=A["RT"], TADDR=T0, BSEL=A["RES"], FWD_EN=1, MD_START=1, MD_SIGNED=0 if mut.get("sp3e_dvs_unsigned") else 1, ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"])
            pad(5)
            here_ = len(p)
            p.append(word(NXT=2, CPOL=1, JADDR=here_, **cond(9)))
            w(ASEL=A["MDLO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
            w(ASEL=A["MDHI"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=2)
            pad(3)
            br(17, "dvs0_rem")
            w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["SEXT"], SIZE_SEL=1, RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
            pad(2)
            if not mut.get("sp3e_noovchk"):
                br(C_ZERO, "dvs0_ov", pol=1)             # the quotient does not fit the size: MIN / -1
            jmp("disp", ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, SIZE_SEL=1, RES_SEL=RES["ALU"], BE_MODE=0, WR_DST=WR["GPR"], WR_ASEL=3, CONSUME=1)
            at("dvs0_rem")
            jmp("disp", ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, SIZE_SEL=1, RES_SEL=RES["ALU"], BE_MODE=0, WR_DST=WR["GPR"], WR_ASEL=3, CONSUME=1)
            at("dvs0_ov")
            w(RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, SIZE_SEL=1, RES_SEL=RES["ALU"])
            pad(3)
            w(ASEL=A["PSW"], BSEL=A["CONST"], RCONST=4, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"], WR_DST=WR["PSW"])      # OV <- 1
            jmp("disp", CONSUME=1)
            at("dvs0_z")
            jmp("disp", RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, SIZE_SEL=1, RES_SEL=RES["ALU"], CONSUME=1)

            # ---- DIV.W Rf, Rn (A5 F2 D = 0, register specifier; census div.w Rf, Rn): g_div's words with divisor = Rf, dividend / destination = Rn. MAME opDIVW:
            # OV = (Rn == 0x80000000 && Rf == -1); divisor nonzero and no OV: Rn <- Rn / Rf (signed, truncating); Z S from Rn either way; CY unchanged.
            at("sp3_divw_d0")
            operand(MS_B6)
            br(C_REGDIR, "dvw0_r")
            jmp("trap_mode")
            at("dvw0_r")
            w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=0)      # T0 = the divisor Rf
            w(RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)      # T1 = the dividend Rn
            pad(3)
            w(ASEL=A["RT"], TADDR=0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            pad(2)
            if not mut.get("sp3e_noz"):
                br(C_ZERO, "dvw0_noop")
            w(ASEL=A["CONST"], RCONST=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=31, SH_OP=0, RES_SEL=RES["SHIFT"], WR_DST=WR["TEMP"], TADDR=2)     # T2 = 0x80000000
            pad(3)
            w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=2, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
            pad(2)
            if not mut.get("sp3e_noovchk"):
                br(C_ZERO, "dvw0_chk2")                  # dividend == 0x80000000
            at("dvw0_go")
            w(ASEL=A["RT"], TADDR=0, RB_SEL=1 if mut.get("sp3e_d0_swap") else 3, BSEL=A["RB"], MD_START=1, MD_SIGNED=0 if mut.get("sp3e_dvs_unsigned") else 1, ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"])
            pad(5)
            here_ = len(p)
            p.append(word(NXT=2, CPOL=1, JADDR=here_, **cond(9)))
            jmp("disp", ASEL=A["MDLO"], ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=3, CONSUME=1)
            at("dvw0_chk2")
            w(BSEL=A["RT"], TADDR=0, ALU_OP=ALU["INC"], RES_SEL=RES["ALU"])
            pad(2)
            br(C_ZERO, "dvw0_ov")                        # divisor == -1
            jmp("dvw0_go")
            at("dvw0_ov")
            w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, RES_SEL=RES["ALU"])
            pad(4)
            w(ASEL=A["PSW"], BSEL=A["CONST"], RCONST=4, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"], WR_DST=WR["PSW"])      # OV <- 1
            jmp("disp", CONSUME=1)
            at("dvw0_noop")
            jmp("disp", ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, RES_SEL=RES["ALU"], CONSUME=1)

            # ---- DIVX #q, Rn (A6, F2 D = 1; census divx #q, Rn): MAME opDIVX: the 64-bit R[n+1]:R[n] divided by q, SIGNED (div_64x32_rem); R[n] <- the low 32 bits
            # of the quotient, R[n+1] <- the remainder (sign of the dividend); S Z from R[n]; OV CY unchanged. g_divux's frame (n = 31 traps, PSW saved / restored,
            # q = 0 -> divux's dvx_z: quotient 0, remainder R[n], as MAME's arm64 build gives) around a copy of its loop on |dividend| (the #q divisor is >= 0),
            # then quotient and remainder negated when the dividend was negative; the results go out through divux's dvx_done. Only #q (others trap `mode`).
            at("g_divx")
            w(IMM_LD=1, IMM_OFS=1, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=31, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])     # n = format byte & 31
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=7)
            p.append(word(CONSUME=2))
            br(C_F1, "trap_mode")
            br(C_D, "dsr" if (_A3 and not mut.get("a3_no_dsr")) else "trap_mode", pol=1)   # a3: F2 D = 0 (register divisor) -> dsr
            operand(MS_B6)
            br(C_QUICK, "dsx_q")
            jmp("trap_mode")
            at("dsx_q")
            w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, CONSUME=1, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=15, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=5)
            w(ASEL=A["RT"], TADDR=7, BSEL=A["CONST"], RCONST=5, SH_OP=6, RES_SEL=RES["SHIFT"])                                   # (n + 1) >> 5
            pad(2)
            br(C_ZERO, "trap_mode", pol=1)               # n = 31
            w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=3)                     # lo = R[n]
            w(TADDR=7, ASEL=A["RT"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(TADDR=7, RIDX=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"])                           # MDR <- R[n + 1]
            w(ASEL=A["PSW"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=8)
            w(ASEL=A["ZERO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
            w(ASEL=A["ZERO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=4)
            w(ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=2)                                 # hi = R[n + 1]
            w(ASEL=A["CONST"], RCONST=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=6, SH_OP=0, RES_SEL=RES["SHIFT"], WR_DST=WR["TEMP"], TADDR=6)       # 64 iterations
            w(ASEL=A["RT"], TADDR=5, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            pad(2)
            br(C_ZERO, "dvx_z")                          # divisor 0 (divux's path)
            w(ASEL=A["RT"], TADDR=2, BSEL=A["CONST"], RCONST=31, SH_OP=6, RES_SEL=RES["SHIFT"])                                   # the dividend's sign
            w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=9)                       # T9 = it
            pad(2)
            if not mut.get("sp3e_divx_unsigned"):
                br(C_ZERO, "dsx_loop")
                w(ASEL=A["RT"], TADDR=3, ALU_OP=ALU["NOT"], RES_SEL=RES["ALU"])
                w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["ADD"], FLAG_UPD=0b1000, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=3)   # lo <- ~lo + 1 (CY = carry)
                w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["NOT"], RES_SEL=RES["ALU"])
                w(ASEL=A["RES"], FWD_EN=1, BSEL=A["ZERO"], ALU_OP=ALU["ADDC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=2)    # hi <- ~hi + CY
                pad(3)
            at("dsx_loop")
            for t_ in (3, 2, 1):                             # (r : hi : lo) <<= 1 through CY: lo + lo, hi + hi + CY, r + r + CY (CY <- r's bit 31 = bit 32 of 2r)
                w(ASEL=A["RT"], TADDR=t_, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
                w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=t_, ALU_OP=ALU["ADD" if t_ == 3 else "ADDC"], FLAG_UPD=0b1000, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
            pad(3)
            br(3, "dsx_sub")                                 # bit 32 of 2r + bit set: 2r + bit > d
            w(ASEL=A["RT"], TADDR=5, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["SUB"], FLAG_UPD=0b1000, RES_SEL=RES["ALU"])          # r - d (compare); CY = borrow
            pad(3)
            br(3, "dsx_q0")                                  # r < d: quotient bit 0
            at("dsx_sub")
            w(ASEL=A["RT"], TADDR=5, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])   # r <- r - d (mod 2^32)
            at("dsx_q1")
            w(ASEL=A["RT"], TADDR=4, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=4, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=4)   # q <- 2q + 1
            jmp("dsx_next")
            at("dsx_q0")
            w(ASEL=A["RT"], TADDR=4, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=4, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])       # q <- 2q
            at("dsx_next")
            w(TADDR=6, BSEL=A["RT"], ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
            pad(2)
            br(C_ZERO, "dsx_fix")
            jmp("dsx_loop")
            at("dsx_fix")
            w(ASEL=A["RT"], TADDR=9, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            pad(2)
            br(C_ZERO, "dvx_done")                       # dividend >= 0
            if not mut.get("sp3e_divx_noneg_rem"):
                w(ASEL=A["RT"], TADDR=1, BSEL=A["ZERO"], ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])     # r <- 0 - r (SUB is b - a)
            w(ASEL=A["RT"], TADDR=4, BSEL=A["ZERO"], ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])         # q <- 0 - q
            pad(4)
            jmp("dvx_done")

        # ---- SM1 round 2 (experiments/SM1-spidman/README.md: the dynamic classification of every Spider-Man PC through MAME frame 7200) ----
        # ROT Rf, Rn (8B / 89 / 8D F2 D=0, register specifier; 060F1F rot.b R1, R0): count = the low byte of Rf (signed: < 0 rotates right), value Rn;
        # the g_shl_d0 words with the rotator (SH_OP 2), as the #count form g_rot_d1 does. Memory operands trap `mode`.
        if not mut.get("sm_rot_nod0"):
            at("sm_rot_d0")
            operand(MS_B6)
            br(C_REGDIR, "sm_rot_d0r")
            jmp("sg_d0m" if _SH else "trap_mode")
            at("sm_rot_d0r")
            if not mut.get("sm_rot_cnt0_keepcy"):
                # MAME opROTB/H/W: a zero count clears CY (and OV); Z S from the value. The rotator leaves CY unchanged at count 0.
                w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["ZEXT"], SIZE_SEL=3, RCONST=0, RES_SEL=RES["ALU"])         # the count byte
                pad(2)
                br(C_ZERO, "sm_rot_d0z")
            w(RA_SEL=3, ASEL=A["RA"], RB_SEL=1, RCONST=0, BSEL=A["RB"], SH_OP=0 if mut.get("sm_rot_as_shl") else 2, RES_SEL=RES["SHIFT"], FLAG_UPD=0b1100, SIZE_SEL=1)
            w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], FLAG_UPD=0b0011, SIZE_SEL=1, WR_DST=WR["GPR"], WR_ASEL=3, BE_MODE=0, CONSUME=1)
            jmp("disp")
            if not mut.get("sm_rot_cnt0_keepcy"):
                at("sm_rot_d0z")
                jmp("disp", RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["PASSA"], FLAG_UPD=0b1111, SIZE_SEL=1, RES_SEL=RES["ALU"], CONSUME=1)   # value unchanged; CY = OV = 0
        # (U1 merge: SpidPlay1's SHL F1 <count>, <memory> routine `sm_shl_f1` removed; GA2Play6's shl_f1 serves the form, the g_shl F1 branch
        #  goes there for both lines; sm_shl_nof1 / sm_shl_f1_nostore / sm_shl_f1_shr act on shl_f1.)

    if _CR and not smc_test:                            # lib/fx: the dispatch targets of CALL / RET (one jump each; the routines are fxk_call / fxk_ret at the end)
        at("fx_call")
        jmp("trap" if mut.get("fx_nocall") else "fxk_call")
        at("fx_ret")
        jmp("trap" if mut.get("fx_noret") else ("fxk_call" if mut.get("fx_r_stub") else "fxk_ret"))
    if _DC and not smc_test:                            # lib/ana: the dispatch target of ADDDC / SUBDC (one jump; the routine dcx is at the end)
        at("dc_stub")
        jmp("trap" if mut.get("dc_off") else "dcx")
    if _BF and not smc_test:                            # lib/ana: the dispatch target of 0x5D (EXTBFS / EXTBFZ; the routine bfx is at the end)
        at("bf_stub")
        jmp("trap" if mut.get("bf_off") else "bfx")
    if _SB and not smc_test:                            # lib/ana: the dispatch target of 0x5B with sb: sub-opcode 0 = SCH0BSU (sbx, at the end), else movbs
        at("sb_stub")
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=31, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "movbs" if mut.get("sb_off") else "sbx")
        jmp("movbs")
    if _MX and not smc_test:                            # lib/ana: the dispatch targets of MULX / MULUX (one jump each; the routines are at the end)
        at("mx_stub")
        jmp("trap" if mut.get("mx_off") else "mlx")
        at("mux_stub")
        jmp("trap" if mut.get("mx_off") else "mlux")
    if _A3 and not mut.get("a3_no_dsr") and not smc_test and not mut.get("sp3e_off"):   # placed last (g_divx's conditions): only its branch-only labels may lie above 4,095 before compaction
        # ---- a3: DIVX Rs, Rn (A6, F2 D = 0, destination register direct: modm 1 0x60|n; Alien3 COIN ASSIGNMENTS 0x0A528C: a6 56 74 =
        # divx R22, R20). MAME opDIVX: dv = R[n+1]:R[n] (int64) / (int32) R[s]; R[n] <- the low 32 bits of the quotient (truncated
        # toward zero), R[n+1] <- the remainder (sign of the dividend); S Z from R[n]; OV CY unchanged. The divisor may be negative
        # here (the #q form's is not): the loop runs on |dividend| / |divisor|, then the quotient is negated when the signs differ and
        # the remainder when the dividend is negative. Divisor 0: quotient 0, remainder R[n] (the dvx_z convention). n = 31 and a
        # memory destination trap `mode`. Its own exit writes R[n] / R[n+1] by index (dvx_done writes the format-byte register).
        # Temps: T1 r, T2 hi, T3 lo, T4 q, T5 |d|, T6 count, T7 n + 1, T8 PSW, T9 dividend sign, T10 n, T11 divisor sign.
        at("dsr")
        w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=5)                 # T5 = R[s]
        operand(MS_B6)
        br(C_REGDIR, "dsr_r")
        jmp("trap_mode")
        at("dsr_r")
        w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, CONSUME=1, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=31, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=10)   # n
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=7)   # n + 1
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=5, SH_OP=6, RES_SEL=RES["SHIFT"])                              # (n + 1) >> 5 (forwarded: T7 is not readable yet)
        pad(2)
        br(C_ZERO, "trap_mode", pol=1)           # n = 31
        w(TADDR=10, ASEL=A["RT"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(TADDR=10, RIDX=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"])                         # MDR <- R[n]
        w(ASEL=A["PSW"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=8)                                # (MDR latency: 3 words)
        w(ASEL=A["ZERO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
        w(ASEL=A["ZERO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=4)
        w(ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=3)                                # lo = R[n]
        w(TADDR=7, ASEL=A["RT"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(TADDR=7, RIDX=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"])                          # MDR <- R[n + 1]
        w(ASEL=A["CONST"], RCONST=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=6, SH_OP=0, RES_SEL=RES["SHIFT"], WR_DST=WR["TEMP"], TADDR=6)   # 64 iterations
        pad(1)
        w(ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=2)                                # hi = R[n + 1] (4 words after)
        w(ASEL=A["RT"], TADDR=5, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "dsr_z")                      # divisor 0
        w(RA_SEL=1, ASEL=A["RA"], BSEL=A["CONST"], RCONST=31, SH_OP=6, RES_SEL=RES["SHIFT"], WR_DST=WR["TEMP"], TADDR=11)   # T11 = R[s] >> 31 (the divisor's sign)
        pad(2)
        br(C_ZERO, "dsr_dpos")
        if not mut.get("a3_dsr_nodsign"):
            w(ASEL=A["RT"], TADDR=5, BSEL=A["ZERO"], ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])   # d <- 0 - d
            pad(3)
        at("dsr_dpos")
        w(ASEL=A["RT"], TADDR=2, BSEL=A["CONST"], RCONST=31, SH_OP=6, RES_SEL=RES["SHIFT"])                               # the dividend's sign (shared with dsx: tail-packed)
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=9)
        pad(2)
        br(C_ZERO, "dsr_loop")
        w(ASEL=A["RT"], TADDR=3, ALU_OP=ALU["NOT"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["ADD"], FLAG_UPD=0b1000, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=3)   # lo <- ~lo + 1
        w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["NOT"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["ZERO"], ALU_OP=ALU["ADDC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=2)    # hi <- ~hi + CY
        pad(3)
        at("dsr_loop")                           # a copy of dsx_loop (unsigned restoring division of the 64-bit |dividend| by |d|)
        for t_ in (3, 2, 1):
            w(ASEL=A["RT"], TADDR=t_, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=t_, ALU_OP=ALU["ADD" if t_ == 3 else "ADDC"], FLAG_UPD=0b1000, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        pad(3)
        br(3, "dsr_sub")
        w(ASEL=A["RT"], TADDR=5, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["SUB"], FLAG_UPD=0b1000, RES_SEL=RES["ALU"])
        pad(3)
        br(3, "dsr_q0")
        at("dsr_sub")
        w(ASEL=A["RT"], TADDR=5, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        w(ASEL=A["RT"], TADDR=4, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=4, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=4)
        jmp("dsr_next")
        at("dsr_q0")
        w(ASEL=A["RT"], TADDR=4, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=4, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        at("dsr_next")
        w(TADDR=6, BSEL=A["RT"], ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        pad(2)
        br(C_ZERO, "dsr_fix")
        jmp("dsr_loop")
        at("dsr_fix")
        w(ASEL=A["RT"], TADDR=9, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "dsr_rpos")                   # dividend >= 0: remainder as is
        if not mut.get("a3_dsr_norsign"):
            w(ASEL=A["RT"], TADDR=1, BSEL=A["ZERO"], ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])   # r <- 0 - r
            pad(3)
        at("dsr_rpos")
        w(ASEL=A["RT"], TADDR=9, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=9 if mut.get("a3_dsr_qsign_dividend") else 11, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])   # signs differ?
        pad(2)
        br(C_ZERO, "dsr_done")
        w(ASEL=A["RT"], TADDR=4, BSEL=A["ZERO"], ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])       # q <- 0 - q
        pad(3)
        jmp("dsr_done")
        at("dsr_z")                              # divisor 0: quotient 0 (T4, zeroed in the setup), remainder R[n]
        w(ASEL=A["RT"], TADDR=3, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
        pad(3)
        at("dsr_done")
        w(ASEL=A["RT"], TADDR=4, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"])                              # MDR <- quotient
        pad(3)
        w(TADDR=10, ASEL=A["RT"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(TADDR=10, RIDX=1, ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"])                     # R[n] <- quotient
        # ux: BSEL=ZERO on the two words after a GPR write (B is unused by PASSA, but its default 0 = RA reads R0, which the SIMCHECK hazard
        # check flags when the pair is R0 / R1). Only in images with ux, so the released images stay byte-identical.
        _bz = dict(BSEL=A["ZERO"]) if _UX else {}
        w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"], **_bz)                       # MDR <- remainder
        pad(3)
        w(TADDR=7, ASEL=A["RT"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(TADDR=7, RIDX=1, ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"])                      # R[n + 1] <- remainder
        w(ASEL=A["RT"], TADDR=8, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["PSW"], **_bz)                       # the PSW as it was
        pad(3)
        w(ASEL=A["RT"], TADDR=4, ALU_OP=ALU["PASSA"], FLAG_UPD=0b0011, RES_SEL=RES["ALU"])                               # S, Z from the quotient
        jmp("disp")

    if _FX and not smc_test:   # lib/fx; placed after everything else (branch-only labels, WIDE_LABELS): no earlier label moves
        # ---- SKPCD.H <addr>, <len>, <value> (5A, sub-opcode 0x1B, format VIIb; lib/fx: skpcd.h d16[Rn], Rn, #imm16): scan the len halfwords at addr
        # DOWNWARD from the last one (addr + 2 (len - 1)) and stop at the first that DIFFERS from value. i = the index of that element, or -1 when
        # every element equals value (or len = 0): R28 <- addr + 2 i, R27 <- i, Z <- 0 (MAME opSEARCHDH(0): Z = (i == len), never true for the
        # halfword form; the pinned upstream s32_v60 S_STR_OP2 / S_STR_RD follows it). Other flags and memory unchanged. The value is #q, #imm16
        # or a register (its low halfword); the address is a memory operand (ea0's set); the length is #imm or a register (lenget). Reached from
        # the last sub-opcode check (cmpc_chk); SKPCD.B (58), SCHCD and every other sub-opcode keep trapping `opcode`.
        # T1 pointer, T2 remaining, T3 value.
        at("fxk_chk")
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=0x1F, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=0x1A if mut.get("fx_sub") else 0x1B, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "trap", pol=1)
        br(17, "trap", pol=1)                            # fmt[8] clear: the .B table entry (58), SKPCD.B: trap `opcode`
        p.append(word(CONSUME=2))
        operand(MS_B6)
        br(C_REGDIR, "trap_mode")
        br(C_IMM, "trap_mode")
        call("ea0")
        pad(3)
        w(ASEL=A["MAR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
        poll(0, MS_ZERO)
        lenget("fxk", 2)
        operand(MS_B5)
        br(C_QUICK, "fxk_q")
        br(C_REGDIR, "fxk_r")
        br(C_IMM, "fxk_i")
        jmp("trap_mode")
        at("fxk_i")                                      # mode byte F4 + a 16-bit immediate, zero-extended
        poll(2, MS_ZERO)
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=1, CONSUME=3, ASEL=A["IMM"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=3)
        jmp("fxk_init")
        at("fxk_q")
        w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, CONSUME=1, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=15, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=3)
        jmp("fxk_init")
        at("fxk_r")
        w(RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["ZEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=3, CONSUME=1)
        at("fxk_init")                                   # T1 <- addr - 2 + 2 len = the address of the last element (no temp is read within 4 words of its write)
        w(ASEL=A["CONST"], RCONST=0 if mut.get("fx_nobias") else 2, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"])                     # the ALU's SUB is B - A
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=2, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"])
        if not mut.get("fx_len1"):
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=2, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
        pad(3)
        if _FU:
            # U12 fu: the scan step in 14 words instead of 22. The count is decremented before the length test resolves and the pointer before the
            # compare resolves; the two exits correct for it (fxk_dl: length exhausted, T1 not stepped, T2 = -1 = i; fxk_dd: differs, T1 stepped,
            # T2 = i), so R28 / R27 / Z are as before. The loop-closing branch is the compare (equal: go on); no temp is read within 4 words of its write.
            at("fxk_loop")
            w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            mar_from_temp(1)
            w(TADDR=2, BSEL=A["RT"], ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
            br(C_ZERO, "fxk_dl")                             # length exhausted (tests the T2 word)
            p.append(word(BUS_OP=1, BUS_SIZE=0, SIZE_SEL=0))    # the halfword at the pointer
            pad(4)
            w(ASEL=A["MDR"], ALU_OP=ALU["ZEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=3, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
            w(ASEL=A["CONST"], RCONST=2, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])   # pointer -= 2
            pad(1)
            br(C_ZERO, "fxk_loop")                           # equal: next element (tests the XOR word); differs: fxk_dd
            at("fxk_dd")                                     # R27 <- T2 (= i), R28 <- T1 + 2 (the element that differs; the AGU's T1 + element size), Z <- 0
            w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=27)
            w(AGU_BASE=6, TADDR=1, AGU_OFF=3, RES_SEL=RES["AGU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=28, SIZE_SEL=0)        # T1 read 5 words after its write
            w(ASEL=A["CONST"], RCONST=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], FLAG_UPD=0b0001)
            jmp("disp")
            at("fxk_dl")                                     # R28 <- T1, Z <- 0, R27 <- T2 (= -1; read 4 words after its write)
            w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=28)
            w(ASEL=A["CONST"], RCONST=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], FLAG_UPD=0b0001)
            w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=27)
            jmp("disp")
        at("fxk_loop" if not _FU else "fxk_loop_v0")
        w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "fxk_done")
        mar_from_temp(1)
        p.append(word())
        p.append(word(BUS_OP=1, BUS_SIZE=0, SIZE_SEL=0))        # the halfword at the pointer
        pad(4)
        w(ASEL=A["MDR"], ALU_OP=ALU["ZEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=3, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "fxk_done", pol=0 if mut.get("fx_inv") else 1)   # differs: stop
        if not mut.get("fx_nostep"):
            w(ASEL=A["CONST"], RCONST=2, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["ADD" if mut.get("fx_up") else "SUB"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])   # pointer -= 2
        w(TADDR=2, BSEL=A["RT"], ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        pad(3)
        jmp("fxk_loop")
        at("fxk_done")
        w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=27 if mut.get("fx_swap") else 28)
        if mut.get("fx_r27_cnt"):
            w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=27)
        else:
            w(TADDR=2, BSEL=A["RT"], ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=28 if mut.get("fx_swap") else 27)   # R27 <- remaining - 1 = i
        if mut.get("fx_z_rem"):
            w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], FLAG_UPD=0b0001)
        else:
            w(ASEL=A["CONST"], RCONST=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], FLAG_UPD=0 if mut.get("fx_noz") else 0b0001)                    # Z <- 0
        jmp("disp")

        # ---- SCHCU.H <addr>, <len>, <value> (5A, sub-opcode 0x18; lib/fx: schcu.h [Rn], #imm, #q): SCHCU.B's routine (sch_chk: parse, exit) with a
        # halfword loop: i = the number of leading halfwords at addr that DIFFER from value (at most len); R28 <- addr + 2 i, R27 <- i, Z <- (i == len)
        # (MAME opSEARCHUH(1)). The value is #q or a register (its low halfword); a #imm value traps `mode` (fxk_si: SCHCU.B's #imm8 path keeps its
        # word count). T1 pointer, T2 remaining, T3 value, T4 i.
        at("fxk_si")                                     # from sch_i (the value was read as #imm8): SCHCU.B goes on to its loop, SCHCU.H traps `mode`
        w(ASEL=A["ZERO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=4)
        br(17, "trap_mode", pol=1 if mut.get("fx_sh_b") else 0)
        pad(1)
        jmp("sch_loop")
        at("fxk_sl")
        pad(2)
        at("fxk_sloop")
        w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "sch_done")
        mar_from_temp(1)
        p.append(word())
        p.append(word(BUS_OP=1, BUS_SIZE=0, SIZE_SEL=0))        # the halfword at the pointer
        pad(4)
        w(ASEL=A["MDR"], ALU_OP=ALU["ZEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=3, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "sch_done", pol=1 if mut.get("fx_s_inv") else 0)     # equal: stop
        w(TADDR=4, BSEL=A["RT"], ALU_OP=ALU["INC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        w(ASEL=A["CONST"], RCONST=1 if mut.get("fx_s_step1") else 2, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        w(TADDR=2, BSEL=A["RT"], ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        pad(3)
        jmp("fxk_sloop")

    if _CR and not smc_test:   # fx's CALL / RET; with `cr` alone (no fx: profile std2) only these two routines
        # ---- CALL <target>, <arg pointer> (49, the two-general-operand format, format byte 0x80-0x9F; lib/fx: call disp32[PC], disp16[Rn] / [Rn]): SP <- SP - 4, [SP] <- AP (R29); AP <- the
        # address of operand 2; SP <- SP - 4, [SP] <- the return address (the next instruction); PC <- the address of operand 1 (MAME opCALL; the
        # pinned upstream s32_v60 8'h49 / S_CALL1). Forms: the two-general-operand format with both operands in bank 0, operand 1 = disp32[PC] (F2), operand 2 = [Rn],
        # disp8[Rn], disp16[Rn] or disp32[Rn] (the datapath has no next-instruction address, so the return address is ipc + a constant per
        # form, as JSR's); every other form traps `mode` before any effect. Flags unchanged. T1 target, T3 new AP, T0 return address; the second
        # push and the jump are JSR's (jsr_tail).
        at("fxk_call")
        chk_hi3(1, 4, "trap_mode")                       # the format byte >> 5 == 4 (0x80-0x9F): two general operands, both specifiers in bank 0
        p.append(word(CONSUME=2))
        poll(4, MS_ZERO)
        chk_hi3(0, 0x1E, "trap_mode", sh=3)              # operand 1: mode byte F0..F7 ...
        w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=7, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=2, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "trap_mode", pol=1)                   # ... and exactly F2 = disp32[PC]
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=2, CONSUME=5, ASEL=A["ZERO" if mut.get("fx_c_abs") else "PC"], BSEL=A["IMM"], ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)   # T1 = ipc + disp32
        poll(4, MS_ZERO)
        # operand 2: a register-based memory operand of bank 0, by the mode byte's top three bits: 1 disp16[Rn], 3 [Rn], 0 disp8[Rn], 2 disp32[Rn];
        # T0 = the return address = ipc + 2 + 5 + the specifier's length (3 / 1 / 2 / 5). 0x80 and above (indirect, immediate, PC-based, /abs) trap `mode`.
        for k_, (g_, len_) in enumerate(((1, 3), (3, 1), (0, 2), (2, 5))):
            if k_:
                at(f"fxk_cn{k_}")
            chk_hi3(0, g_, f"fxk_cn{k_ + 1}" if k_ < 3 else "trap_mode")
            w(ASEL=A["PC"], BSEL=A["CONST"], RCONST=7 + len_ - (1 if mut.get("fx_c_ret9") else 0) + (1 if (mut.get("fx_c_k0"), mut.get("fx_c_k1"), mut.get("fx_c_k2"), mut.get("fx_c_k3"))[k_] else 0), ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)
            if k_ < 3:
                jmp("fxk_cgo")
        at("fxk_cgo")
        operand(MS_ZERO)
        call("ea0")
        pad(3)
        w(ASEL=A["MAR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=3)                                              # T3 = operand 2's address
        w(ASEL=A["CONST"], RCONST=4, BSEL=A["SP"], ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"])                               # MAR <- SP - 4
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=31)                       # SP <- SP - 4
        w(RA_SEL=0, RCONST=30 if mut.get("fx_c_fp") else 29, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"])     # MDR <- AP
        pad(2)
        bus(2, 3)                                        # word store of the old AP at [SP]
        if not mut.get("fx_c_noap"):
            w(ASEL=A["RT"], TADDR=3, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=29)                     # AP <- operand 2's address
        pad(2)
        jmp("jsr_tail")                                  # SP <- SP - 4, [SP] <- T0, PC <- T1

        # ---- RET <adjustment> (E2, one specifier, bank 0; lib/fx: ret #q): PC <- [SP]; AP <- [SP + 4]; SP <- SP + 8 + adjustment (MAME opRET; the
        # pinned upstream s32_v60 8'he2 / S_RET1 / S_RET2). ONLY a #q adjustment; other operands trap `mode` before any effect; E3 (bank 1) keeps
        # trapping `opcode`. Flags unchanged. T3 adjustment, T0 new PC.
        at("fxk_ret")
        p.append(word(CONSUME=1))
        operand(MS_ZERO)
        br(C_QUICK, "fxk_rq")
        jmp("trap_mode")
        at("fxk_rq")
        w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, CONSUME=1, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=15, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=3)
        w(ASEL=A["SP"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"])
        pad(2)
        bus(1, 3)
        pad(4)
        mdr_to_temp(T0)                                  # T0 = the return address
        w(ASEL=A["CONST"], RCONST=4, BSEL=A["SP"], ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"])
        pad(2)
        bus(1, 3)
        pad(4)
        w(ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=30 if mut.get("fx_r_fp") else 29)     # AP <- [SP + 4]
        w(ASEL=A["CONST"], RCONST=4 if mut.get("fx_r_sp4") else 8, BSEL=A["SP"], ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"])
        if mut.get("fx_r_noadj"):
            w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=31)
        else:
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=3, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=31)   # SP <- SP + 8 + adjustment
        pad(2)
        w(ASEL=A["RT"], TADDR=T0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], REDIRECT=1)
        pad(3)
        jmp("disp")

    if _FU and not smc_test:   # U12 fu (lib/u10 step 2): after everything else, branch-only labels (WIDE_LABELS ea0f*): no earlier label moves
        FU_STEP = lambda s: {4: (dict(DEC_EA=1, RA_SEL=3, ASEL=A["RA"], RES_SEL=RES["AGU"], WR_DST=WR["MAR"], SIZE_SEL=s),          # [Rn+]: EA = Rn
                                 dict(DEC_EA=1, RA_SEL=3, ASEL=A["RA"], RES_SEL=RES["AGUSTEP"], WR_DST=WR["GPR"], WR_ASEL=3, SIZE_SEL=s, CONSUME=10)),
                             5: (dict(DEC_EA=1, RA_SEL=3, ASEL=A["RA"], RES_SEL=RES["AGUSTEP"], WR_DST=WR["MAR"], SIZE_SEL=s),      # [-Rn]: EA = Rn - size
                                 dict(DEC_EA=1, RA_SEL=3, ASEL=A["RA"], RES_SEL=RES["AGUSTEP"], WR_DST=WR["GPR"], WR_ASEL=3, SIZE_SEL=s, CONSUME=10))}

        def fu_rb(tag, s, m1, hot):
            """a fused register-based memory operand (descriptor bit 4): MAR <- EA with ea0's words (size s), then `jmp m1` (the bus word, >= 2 words
            after the MAR write, as ea0's return + empty word) or, with m1 None, a return (a subroutine like ea0). Bit 11 entries (stepped, index,
            bank-1 double displacement) are told apart by ONE shift of the mode byte and two chained XORs (x ^ hot, then ^ 1 = x ^ other, other = 9 - hot):
            a branch tests the result 3 words before it (res_q), so the hot form costs 5 words (as one chk_hi3) and the other 6 (ea0: 10 for [-Rn]).
            The hot form's MAR word issues in the wait slot: it writes MAR only, and every other path writes MAR again before its bus word.
            Index prefix and double displacement: ea0's own code (ea0_idx: its chk_hi3(6) and the dd path)."""
            other = 9 - hot
            (h1, h2), (o1, o2) = FU_STEP(s)[hot], FU_STEP(s)[other]
            out = (lambda: jmp(m1)) if m1 else ret
            at(f"{tag}_rb")
            br(23, f"{tag}_st")
            at(f"{tag}_pl")
            poll(4, MS_ZERO)
            w(DEC_EA=1, IMM_LD=1, IMM_OFS=0, RA_SEL=3, ASEL=A["RA"], RES_SEL=RES["AGU"], WR_DST=WR["MAR"], CONSUME=10, SIZE_SEL=s)
            out()
            at(f"{tag}_st")
            w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=5, SH_OP=6, RES_SEL=RES["SHIFT"])   # x = mode byte >> 5
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=hot, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])             # x ^ hot
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])               # x ^ other
            w(**h1)
            br(C_ZERO, f"{tag}_o", pol=1)                 # x != hot (tests x ^ hot)
            w(**h2)
            out()
            at(f"{tag}_o")
            br(C_ZERO, f"{tag}_x", pol=1)                 # x != other (tests x ^ other)
            w(**o1)
            w(**o2)
            out()
            at(f"{tag}_x")
            if m1:
                call("ea0_idx")
                jmp(m1)
            else:
                jmp("ea0_idx")                            # ea0_idx returns to our caller

        # MOVCFU: the fused copy loop, then straight to the fill (no T15 test: this copy runs only for MOVCFU); movcu_f_fin clears T15
        fu_mc_loop("movcu_fu_loop", "movcu_fu_end")
        at("movcu_fu_end")
        w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=28)
        jmp("movcu_f_fill")

        # ea0f4: ea0 with the fused stepped check ([Rn+] 5 words as ea0, [-Rn] 6 instead of 10); non-register-based modes as ea0_plain
        at("ea0f4")
        br(22, "ea0f4_rb")
        jmp("ea0_plain")
        fu_rb("ea0f4", 0, None, 4)

        # g_gen's operand 1 inline (src0's semantics; T0 = the operand zero-extended to size 1), joining gf_d1_j / gf_f1_j
        for tag in ("d1", "f1"):
            nm, join = f"ea0f_{tag}", f"gf_{tag}_j"
            at(nm)
            operand(MS_B6)
            br(C_REGDIR, f"{nm}_reg")
            br(22, f"{nm}_rb")
            br(C_QUICK, f"{nm}_q")
            br(C_IMM, f"{nm}_imm")
            call("ea0_plain")
            p.append(word())
            at(f"{nm}_m1")
            p.append(word(BUS_OP=1, BUS_SIZE=0, SIZE_SEL=0))
            p.extend([word()] * 4)
            w(ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0, SIZE_SEL=0)
            jmp(join)
            at(f"{nm}_reg")
            jmp(join, RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["ZEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0, CONSUME=1, BE_MODE=1)
            at(f"{nm}_q")
            jmp(join, IMM_LD=1, IMM_OFS=0, IMM_SZ=0, CONSUME=1, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=15, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"],
                WR_DST=WR["TEMP"], TADDR=T0, SIZE_SEL=2, BE_MODE=1)
            at(f"{nm}_imm")
            poll(4, MS_ZERO)
            w(IMM_LD=1, IMM_OFS=1, IMM_SZ=3, SIZE_SEL=0, CONSUME=1, ASEL=A["IMM"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)
            w(IMM_SZ=3, SIZE_SEL=0, CONSUME=9)
            jmp(join)
            fu_rb(nm, 0, f"{nm}_m1", 4)

    if _DC and not smc_test:   # lib/ana; placed after everything else (branch-only labels dcx*, WIDE_LABELS): no earlier label moves
        # ---- ADDDC / SUBDC <src>, <dst>, <ext> (59, sub-opcode 0 / 1, format VIIc: opcode, sub-opcode byte (bit 6 = modm of operand 1, bit 5 = modm of
        # operand 2), operand 1, operand 2, one trailing byte (immediate, or bit 7 set: a register number; ADDDC / SUBDC do not use it)). MAME 0.289
        # opADDDC / opSUBDC (op7a.hxx), as the pinned upstream s32_v60 S_DEC_EX: src = the byte value of operand 1, dst = the byte at operand 2 (a
        # register's low byte or memory); both packed decimal (two digits). ADDDC: r = src + dst + CY, CY = r >= 100 (then r -= 100); SUBDC:
        # r = dst - src - CY, CY = r < 0 (then r += 100). Z is cleared when r != 0 or CY, otherwise unchanged; S, OV unchanged; operand 2 <- r as
        # packed decimal (a register keeps its upper 24 bits). The datapath's BCD unit (RES BCD: a = src, b = dst, cin = PSW.CY, BCD_SUB) gives
        # exactly MAME's byte and CY for every operand pair whose four digits are 0-9 (100 x 100 pairs x 2 operations x carry in 0 / 1 = 40,000
        # cases: experiments/ANA-profile/dc_exhaustive.py); with a digit A-F they differ in 73,146 of the other 222,144 cases (README 6b). Every operand mode of the generic
        # readers (src0: register, #q, #imm, every memory mode of ea0; operand 2: register or every memory mode of ea1); SUBRDC (2), CVTDPZ (10),
        # CVTDZP (18) and the other sub-opcodes trap `opcode` as before. T0 src, T1 dst then the result, T3 the operand-2 address, T4 sub-opcode bit 0,
        # T7 1 = operand 2 in memory (ea0 / ea1 use T5, T6, T15).
        at("dcx")
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=4)   # T4 = SUBDC
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=0x1F if mut.get("dc_sub2") else 0x1E, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=0, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "trap", pol=1)                        # sub-opcode bits 4:1 not zero: SUBRDC, CVTDPZ, CVTDZP, ...: trap `opcode` as before
        p.append(word(CONSUME=2))
        call("src0")                                     # T0 = the byte value of operand 1 (bank by byte 1 bit 6)
        operand(MS_B5)
        br(C_REGDIR, "dcx_r")
        call("ea1")                                      # MAR = the operand-2 address ([Rn+] / [-Rn] step by one byte)
        pad(3)
        w(ASEL=A["MAR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=3)
        w(ASEL=A["CONST"], RCONST=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=7)
        p.append(word(BUS_OP=1, BUS_SIZE=0, SIZE_SEL=1))     # the byte at operand 2
        pad(4)
        w(ASEL=A["MDR"], ALU_OP=ALU["ZEXT"], SIZE_SEL=1, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
        jmp("dcx_c")
        at("dcx_r")                                      # operand 2 = R[n]: its low byte; the write-back goes to the same specifier's register (mreg)
        w(RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["ZEXT"], SIZE_SEL=1, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1, CONSUME=1)
        w(ASEL=A["CONST"], RCONST=0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=7)
        pad(4)                                           # no temp is read within 4 words of its write
        at("dcx_c")
        w(ASEL=A["RT"], TADDR=4, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "dcx_add", pol=1 if mut.get("dc_swap_op") else 0)
        w(ASEL=A["RT"], TADDR=0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])                                       # SUBDC: a = src, b = dst
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1, RES_SEL=RES["BCD"], BCD_SUB=1, FLAG_UPD=0 if mut.get("dc_nocy") else 0b1000,
          WR_DST=WR["TEMP"])                                                                                  # T1 <- r (a word reads and writes the same temp)
        jmp("dcx_z")
        at("dcx_add")
        w(ASEL=A["RT"], TADDR=0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])                                       # ADDDC
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1, RES_SEL=RES["BCD"], BCD_SUB=0, FLAG_UPD=0 if mut.get("dc_nocy") else 0b1000,
          WR_DST=WR["TEMP"])                                                                                  # T1 <- r (a word reads and writes the same temp)
        at("dcx_z")                                      # Z <- 0 when r != 0 or CY, else unchanged: Z = ((PSW & 9) ^ 1 | r) == 0, i.e. Z and !CY and r == 0
        pad(3)
        w(ASEL=A["PSW"], BSEL=A["CONST"], RCONST=8 if mut.get("dc_z_nocy") else 9, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=0 if mut.get("dc_z_set") else 1, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
        if not mut.get("dc_noz"):
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"], FLAG_UPD=0b0001)
        w(ASEL=A["RT"], TADDR=7, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "dcx_wr", pol=1)
        w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=3, BE_MODE=1 if mut.get("dc_reg_word") else 0, SIZE_SEL=1)
        jmp("dcx_x")
        at("dcx_wr")                                     # operand 2 in memory: write the byte back at the saved address
        mdr_from_temp(1)
        mar_from_temp(3)
        pad(1)
        if not mut.get("dc_nowrite"):
            p.append(word(BUS_OP=2, BUS_SIZE=0, SIZE_SEL=1))
        pad(4)
        at("dcx_x")                                      # the trailing byte (unused): consume it and dispatch
        poll(0, MS_ZERO)
        jmp("disp", CONSUME=0 if mut.get("dc_noext") else 1)

    if (_BF or _SB) and not smc_test:   # lib/ana: the bit-operand helpers (no words of their own)
        def bam_rx(o):
            """The bit operand [Rn](Rx) at window offsets o, o + 1 (queued: the caller polled): byte o = the index prefix 0xC0 | x (bank 1, group 6),
            byte o + 1 = the base [Rn] 0x60 | n (MAME bam1 / bam2 RegisterIndirectIndexed; every other bit-operand mode traps `mode`). Leaves
            T9 = R[n] + (R[x] >>> 3) (the byte address: MAME's UNSIGNED division, m_bamoffset is uint32_t, am1.hxx / op7a.hxx; CX2 #5, 2026-12-18.
            On the 24-bit bus a negative offset reaches the same byte as a floor (2^32 / 8 = 2^29 is 0 mod 2^24); SCH0BSU's R28 holds the full
            32-bit MAME value. Upstream truncates toward zero, a third answer: README section 8), T8 = R[x] & 7 (the bit). T12 = -3 is no longer
            read (the bf_off_floor mutant reads it). Uses T8, T9."""
            chk_hi3(o, 6, "trap_mode")                   # index prefix (bank 1 group 6)
            chk_hi3(o + 1, 3, "trap_mode")               # base: [Rn] only
            w(IMM_LD=1, IMM_OFS=o, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=31, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=8)       # T8 = x
            w(IMM_LD=1, IMM_OFS=o + 1, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=31, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=9)   # T9 = n
            pad(3)
            p.append(word(TADDR=9))                      # RIDX: the register index is the temp read by the word BEFORE the indexed word
            w(TADDR=9, RIDX=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])                                                 # T9 = R[n]
            p.append(word(TADDR=8))
            w(TADDR=8, RIDX=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])                                                 # T8 = R[x]
            if mut.get("bf_off_floor"):                  # MUTANT (CX2 #5): the pre-CX2 floor (an arithmetic shift by 3)
                w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=12, SH_OP=1, RES_SEL=RES["SHIFT"])
            else:
                w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=3, SH_OP=6, RES_SEL=RES["SHIFT"])                                              # R[x] >>> 3 (MAME: unsigned division)
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=9, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])                                  # T9 = R[n] + (R[x] >> 3)
            pad(1)
            w(ASEL=A["RT"], TADDR=8, BSEL=A["CONST"], RCONST=31 if mut.get("bf_bit_nomask") else 7, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])   # T8 = R[x] & 7

        def bam_len(o, lbl):
            """The length byte at window offset o (queued): an immediate, or with bit 7 set R[byte & 31]. Leaves T2 = T13 = 32 - (len & 31) (1..32),
            T14 = (len & 31) - 32: the shift counts of a field of len & 31 bits (MAME / upstream: mask (1 << (len & 31)) - 1, so 0 and 32 give an empty field)."""
            w(IMM_LD=1, IMM_OFS=o, IMM_SZ=0, ASEL=A["IMM"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=13)
            w(IMM_LD=1, IMM_OFS=o, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=7, SH_OP=6, RES_SEL=RES["SHIFT"])
            pad(2)
            fix.append((len(p), lbl))                    # br(C_ZERO, lbl) that also addresses T13: the indexed word's register index
            p.append(word(NXT=2, CPOL=0, TADDR=13, **cond(C_ZERO)))
            if not mut.get("bf_no_reglen"):
                w(TADDR=13, RIDX=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])                                            # bit 7: T13 = R[byte & 31]
            at(lbl)
            pad(3)
            w(ASEL=A["RT"], TADDR=13, BSEL=A["CONST"], RCONST=31, ALU_OP=ALU["PASSA" if mut.get("bf_len_nomask") else "AND"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=31, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
            w(BSEL=A["RES"], FWD_EN=1, ALU_OP=ALU["INC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=2)                                                   # T2 = 32 - L
            w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=13)                                                # T13 = 32 - L
            w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["NEG"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=14)                                                  # T14 = L - 32

        def bam_wr(lbl):
            """Operand 2 (a word, at the head: the caller consumed everything before it) <- T1: a register, or memory through ea1; then dispatch."""
            operand(MS_B5)
            br(C_REGDIR, f"{lbl}_r")
            br(C_IMM, "trap_immdest")
            call("ea1")
            pad(3)
            mdr_from_temp(1)
            pad(1)
            if not mut.get(f"{lbl}_nowrite"):
                p.append(word(BUS_OP=2, BUS_SIZE=3))
            pad(4)
            jmp("disp")
            at(f"{lbl}_r")
            w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=3, CONSUME=1)
            jmp("disp")

    if _BF and not smc_test:   # lib/ana; placed after everything else (branch-only labels bfx*, WIDE_LABELS): no earlier label moves
        # ---- EXTBFS / EXTBFZ <bit operand>, <len>, <dst> (5D, sub-opcode 8 / 9, format VIIb: opcode, sub-opcode byte (bit 6 = modm of operand 1, bit 5 = modm
        # of operand 2, bit 7 ignored as MAME's table index), the bit operand, the length byte, operand 2). MAME 0.289 opEXTBFS / opEXTBFZ (op7a.hxx), as the
        # pinned upstream S_BAM_VAL / S_BF_EXTW: the 32-bit word at the byte address (any alignment), shifted right by the bit, masked to L = len & 31 bits
        # (EXTBFS: sign-extended from bit L - 1); operand 2 (a word: register, or memory through ea1) <- the field. Flags unchanged. The field is cut at the
        # word's top (bit + L > 32: the bits above are zero, as both references). Datapath: the shifter only (x = w >> bit; y = x << (32 - L); EXTBFZ
        # y >> (32 - L), EXTBFS y >>a (32 - L)), so L = 0 gives 0 without a special case. Only the bit operand [Rn](Rx) (bank 1); EXTBFL (A), INSBFR (18),
        # INSBFL (19) and the other sub-opcodes trap `opcode`, other bit-operand modes `mode`. T4 = 1 for EXTBFZ, T12 = -3, T8 / T9 / T2 / T13 / T14 as
        # bam_rx / bam_len, T1 the result (ea1 uses T5, T6, T15).
        at("bfx")
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=4)   # T4 = EXTBFZ
        w(ASEL=A["CONST"], RCONST=3, ALU_OP=ALU["NEG"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=12)                                                     # T12 = -3
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=0x1F if mut.get("bf_sub") else 0x1E, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=8, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
        pad(2)
        if _BI:
            br(C_ZERO, "bfx_e")                          # 8 / 9: EXTBFS / EXTBFZ
            jmp("bix")                                   # bi: INSBFR (bix checks 0x18; everything else traps `opcode`)
            at("bfx_e")
        else:
            br(C_ZERO, "trap", pol=1)                    # not 8 / 9: EXTBFL, INSBFR, INSBFL, ...: trap `opcode` as before
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=6, SH_OP=6, RES_SEL=RES["SHIFT"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
        pad(2)
        if mut.get("bf_nomodm"):
            pad(1)
        else:
            br(C_ZERO, "trap_mode")                      # operand 1 in bank 0: not the [Rn](Rx) form
        p.append(word(CONSUME=2))
        poll(2, MS_ZERO)                                 # the bit operand's two bytes and the length byte
        bam_rx(0)
        bam_len(2, "bfx_li")
        mar_from_temp(9)
        pad(1)
        p.append(word(BUS_OP=1, BUS_SIZE=3))             # the word at the byte address
        pad(4)
        w(ASEL=A["MDR"], BSEL=A["RT"], TADDR=8, SH_OP=6, RES_SEL=RES["SHIFT"]) if not mut.get("bf_nobit") else w(ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=2, SH_OP=0, RES_SEL=RES["SHIFT"], WR_DST=WR["TEMP"])                                                    # T2 = (w >> bit) << (32 - L)
        w(ASEL=A["RT"], TADDR=4, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "bfx_s", pol=1 if mut.get("bf_swap_zs") else 0)
        w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])                                                                                   # EXTBFZ: >> (32 - L)
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=13, SH_OP=6, RES_SEL=RES["SHIFT"], WR_DST=WR["TEMP"])
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
        jmp("bfx_w")
        at("bfx_s")
        w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])                                                                                   # EXTBFS: >>a (32 - L) (count L - 32 < 0)
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=13 if mut.get("bf_s_logical") else 14, SH_OP=6 if mut.get("bf_s_logical") else 1, RES_SEL=RES["SHIFT"], WR_DST=WR["TEMP"])
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
        at("bfx_w")                                      # operand 2 <- T1 (a word)
        p.append(word(CONSUME=2 if mut.get("bf_noext") else 3))   # the bit operand and the length byte
        operand(MS_B5)
        br(C_REGDIR, "bfx_r")
        br(C_IMM, "trap_immdest")
        call("ea1")
        pad(3)
        mdr_from_temp(1)
        pad(1)
        if not mut.get("bf_nowrite"):
            p.append(word(BUS_OP=2, BUS_SIZE=3))
        pad(4)
        jmp("disp")
        at("bfx_r")
        w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=3, CONSUME=1)
        jmp("disp")

    if _BI and not smc_test:   # lib/ana; after bfx (branch-only labels bix*, WIDE_LABELS)
        # ---- INSBFR <src>, <bit operand>, <len> (5D, sub-opcode 0x18, format VIIc: opcode, sub-opcode byte (bit 6 = modm of operand 1, bit 5 = modm of the bit
        # operand, bit 7 free), operand 1, the bit operand, the length byte). MAME 0.289 opINSBFR (op7a.hxx), as the pinned upstream S_BF_INS1 .. S_BF_INSWR:
        # w = the 32-bit word at the byte address (any alignment), M = ((1 << L) - 1) << bit with L = len & 31, w <- (w & ~M) | ((src & ((1 << L) - 1)) << bit)
        # (bits above the word's top are cut, as both references), written back as a word. Operand 1 is read as a word by the generic reader (register, #q,
        # #imm, every memory mode of ea0); the bit operand is [Rn](Rx) in bank 1 only (bank 0 traps `mode`); INSBFL (19) and the others trap `opcode`.
        # Flags unchanged. T0 src, T9 / T8 the byte address / bit (bam_rx), T2 / T13 the counts (bam_len), T3 lo(L), T10 M, T11 the value, T12 = -3 (bfx).
        at("bix")
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=0x1F, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=0x19 if mut.get("bi_sub") else 0x18, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "trap", pol=1)                        # not 0x18: INSBFL, EXTBFL, ...
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=5, SH_OP=6, RES_SEL=RES["SHIFT"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
        pad(2)
        if mut.get("bi_nomodm"):
            pad(1)
        else:
            br(C_ZERO, "trap_mode")                      # the bit operand in bank 0: not [Rn](Rx)
        p.append(word(CONSUME=2))
        call("src0")                                     # T0 = operand 1 (a word)
        poll(2, MS_ZERO)                                 # the bit operand's two bytes and the length byte
        bam_rx(0)
        bam_len(2, "bix_li")
        # Bus rule (_bus_rule_check; the one reviewed exception in BUS_RULE_OK, ANA2 #3): in the packed image `-1 << T2` below is the second
        # word after the word load (bix_li + 9 after the load at + 7) and, while the load stalls, its RT port is re-read with the third word's
        # address, T13. Harmless ONLY because bam_len leaves T2 = T13 (both 32 - L): a change that makes them differ must move the load or
        # add a pad here, and the check's exception must go.
        mar_from_temp(9)
        pad(1)
        p.append(word(BUS_OP=1, BUS_SIZE=3))             # the word at the byte address
        w(ASEL=A["CONST"], RCONST=1, ALU_OP=ALU["NEG"], RES_SEL=RES["ALU"])                                                   # -1
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=2, SH_OP=0, RES_SEL=RES["SHIFT"])                                     # << (32 - L)
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=13, SH_OP=6, RES_SEL=RES["SHIFT"])                                    # >> (32 - L): lo(L)
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=3)                      # T3 = lo(L)
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=8, SH_OP=0, RES_SEL=RES["SHIFT"])                                     # lo(L) << bit
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=10)                     # T10 = M
        pad(1)
        w(ASEL=A["RT"], TADDR=3, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        if mut.get("bi_nomask"):
            w(ASEL=A["RT"], TADDR=0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        else:
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=0, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])                         # src & lo(L)
        if mut.get("bi_nobit"):
            w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        else:
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=8, SH_OP=0, RES_SEL=RES["SHIFT"])                                 # << bit
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=11)                     # T11 = the value
        pad(1)                                           # T11 readable 4 words after its write; RES forwards only from the word before
        w(ASEL=A["RT"], TADDR=10, ALU_OP=ALU["PASSA" if mut.get("bi_keep") else "NOT"], RES_SEL=RES["ALU"])                  # ~M
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["MDR"], ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])                                     # w & ~M
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=11, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"])                             # | value
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"])
        pad(1)
        if not mut.get("bi_nowrite"):
            p.append(word(BUS_OP=2, BUS_SIZE=3))         # MAR still holds the byte address
        pad(4)
        jmp("disp", CONSUME=2 if mut.get("bi_noext") else 3)   # the bit operand and the length byte

    if _SB and not smc_test:   # lib/ana; after bfx / bix (branch-only labels sbx*, WIDE_LABELS)
        # ---- SCH0BSU <bit operand>, <len>, <dst> (5B, sub-opcode 0, format VIIb). MAME 0.289 opSCHBS(0) (op7a.hxx), as the pinned upstream S_BS_SCH1 .. S_BS_SCHW:
        # from the bit at the byte address, scan up to len bits (the whole length value: no & 31) upward for the first 0 bit; R28 <- the address of the byte that
        # holds the bit examined (each step), operand 2 (a word) <- the number of bits before the 0 bit, or len when there is none; Z <- 1 when none was found
        # (len = 0 too: then R28 is unchanged and operand 2 = 0), else 0; S, OV, CY unchanged. Bytes are read one at a time (MAME also reads the byte after the
        # last one when the last bit was a byte's bit 7: a read without effect on the result, which this routine and upstream do not make). Only the bit operand
        # [Rn](Rx) in bank 1; SCH1BSU (2) and the other sub-opcodes go to movbs as before (it traps them `opcode`). T9 / T8 byte address / bit, T10 i,
        # T11 the current byte, T13 len, T1 the result.
        at("sbx")
        w(ASEL=A["CONST"], RCONST=3, ALU_OP=ALU["NEG"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=12)                     # T12 = -3
        w(IMM_LD=1, IMM_OFS=1, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=6, SH_OP=6, RES_SEL=RES["SHIFT"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
        pad(2)
        if mut.get("sb_nomodm"):
            pad(1)
        else:
            br(C_ZERO, "trap_mode")                      # the bit operand in bank 0: not [Rn](Rx)
        p.append(word(CONSUME=2))
        poll(2, MS_ZERO)
        bam_rx(0)
        w(IMM_LD=1, IMM_OFS=2, IMM_SZ=0, ASEL=A["IMM"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=13)   # T13 = the length byte
        w(IMM_LD=1, IMM_OFS=2, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=7, SH_OP=6, RES_SEL=RES["SHIFT"])
        pad(2)
        fix.append((len(p), "sbx_li"))
        p.append(word(NXT=2, CPOL=0, TADDR=13, **cond(C_ZERO)))
        if not mut.get("sb_no_reglen"):
            w(TADDR=13, RIDX=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])                     # bit 7: T13 = R[byte & 31]
        at("sbx_li")
        w(ASEL=A["ZERO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=10)                               # i = 0
        pad(2)
        if mut.get("sb_len_mask"):
            w(ASEL=A["RT"], TADDR=13, BSEL=A["CONST"], RCONST=31, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
            pad(3)
        w(ASEL=A["RT"], TADDR=13, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "sbx_nf")                             # len = 0: nothing examined
        mar_from_temp(9)
        pad(1)
        p.append(word(BUS_OP=1, BUS_SIZE=1))             # the first byte
        pad(4)
        w(ASEL=A["MDR"], ALU_OP=ALU["ZEXT"], SIZE_SEL=3, RCONST=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=11)
        pad(3)
        at("sbx_top")
        if mut.get("sb_no_r28"):
            pad(1)
        else:
            w(ASEL=A["RT"], TADDR=9, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=0, RCONST=28)       # R28 <- the byte's address
        w(ASEL=A["RT"], TADDR=11, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=8, SH_OP=6, RES_SEL=RES["SHIFT"])                                     # byte >> bit
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "sbx_f", pol=1 if mut.get("sb_sch1") else 0)   # a 0 bit: found
        w(TADDR=10, BSEL=A["RT"], ALU_OP=ALU["INC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])                                   # i += 1
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=13, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "sbx_nf")                             # i = len: none
        w(TADDR=8, BSEL=A["RT"], ALU_OP=ALU["INC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])                                    # bit += 1
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=8, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
        pad(2)
        if mut.get("sb_nonext"):
            jmp("sbx_top")
        else:
            br(C_ZERO, "sbx_top", pol=1)                 # still in the byte
        w(ASEL=A["ZERO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=8)                                # the next byte, bit 0
        w(TADDR=9, BSEL=A["RT"], ALU_OP=ALU["INC"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        pad(3)
        mar_from_temp(9)
        pad(1)
        p.append(word(BUS_OP=1, BUS_SIZE=1))
        pad(4)
        w(ASEL=A["MDR"], ALU_OP=ALU["ZEXT"], SIZE_SEL=3, RCONST=0, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=11)
        pad(2)
        jmp("sbx_top")
        at("sbx_f")                                      # found: Z <- 0, operand 2 <- i
        w(TADDR=10, ASEL=A["RT"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
        w(ASEL=A["CONST"], RCONST=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], FLAG_UPD=0 if mut.get("sb_noz") else 0b0001)
        jmp("sbx_w")
        at("sbx_nf")                                     # none: Z <- 1, operand 2 <- len (= i)
        w(TADDR=13, ASEL=A["RT"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
        w(ASEL=A["CONST"], RCONST=1 if mut.get("sb_z_inv") else 0, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], FLAG_UPD=0 if mut.get("sb_noz") else 0b0001)
        at("sbx_w")
        p.append(word(CONSUME=2 if mut.get("sb_noext") else 3))   # the bit operand and the length byte
        bam_wr("sbx")

    if _JR and not smc_test:   # lib/ana; after every other routine (branch-only label jrx, WIDE_LABELS)
        # ---- JSR [Rn+] (E9 8n; slipstrm `jsr [R10+]`), MAME opJSR_1 / am2Autoincrement: target = R[n], R[n] += 1 (JSR's operand dimension is a byte),
        # push ipc + 2, PC <- target. Mode groups other than 4 (autoincrement) go on to jsr_dd as before.
        at("jrx")
        chk_hi3(0, 4, "jsr_dd")
        w(RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)                              # T1 = R[n]
        if not mut.get("jr_nostep"):
            w(RA_SEL=3, ASEL=A["RA"], BSEL=A["CONST"], RCONST=4 if mut.get("jr_step4") else 1, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"],
              WR_DST=WR["GPR"], WR_ASEL=3, CONSUME=1)                                                                               # R[n] += 1
        else:
            p.append(word(CONSUME=1))
        w(ASEL=A["PC"], BSEL=A["CONST"], RCONST=1 if mut.get("jr_ret") else 2, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)   # T0 = ipc + 2
        pad(3)
        jmp("jsr_tail")

    if _MX and not smc_test:   # lib/ana; after every other routine (branch-only labels mlx*, mlux*, WIDE_LABELS): no earlier label moves
        # ---- MULX / MULUX (86 / 96, format II), MAME opMULX / opMULUX: the 64-bit product of operand 1 (a word) and R[n] (signed / unsigned);
        # R[n] <- the low word, R[n+1] <- the high word; S <- bit 63, Z <- (the product == 0); OV, CY unchanged. Operand 2 = R[n]: F2 D=0 (operand 1
        # = R[fld1], the specifier register-direct; slipstrm `mulx Rf, Rn`) or F2 D=1 (operand 1 = the specifier, any source of src0; slipstrm
        # `mulux #imm32, Rf`). n = 31 (MAME would write the PC), a memory destination and F1 trap `mode` before any effect.
        # T0 operand 1, T1 low, T2 high, T7 n + 1.
        for lbl_, sg_ in (("mlx", 0 if mut.get("mx_unsigned") else 1), ("mlux", 1 if mut.get("mx_signed") else 0)):
            at(lbl_)
            w(IMM_LD=1, IMM_OFS=1, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=31, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])     # fld1 = format byte & 31
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=7)
            p.append(word(CONSUME=2))
            br(C_F1, "trap_mode")
            br(C_D, f"{lbl_}_d1")
            w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)                     # D=0: T0 = R[fld1]
            operand(MS_B6)
            br(C_REGDIR, f"{lbl_}_d0r")
            jmp("trap_mode")
            at(f"{lbl_}_d0r")
            w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=31, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])  # n = specifier & 31
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=7)
            pad(3)
            jmp(f"{lbl_}_t3")
            at(f"{lbl_}_d1")
            call("src0")
            pad(3)
            jmp(f"{lbl_}_t1")
            for tag_, rb_, wa_, cons_ in (("t3", 3, 3, 1), ("t1", 1, 1, 0)):
                at(f"{lbl_}_{tag_}")
                w(ASEL=A["RT"], TADDR=7, BSEL=A["CONST"], RCONST=5, SH_OP=6, RES_SEL=RES["SHIFT"])                              # (n + 1) >> 5
                pad(2)
                br(C_ZERO, "trap_mode", pol=1)                                                                                    # n = 31
                w(ASEL=A["RT"], TADDR=T0, RB_SEL=rb_, BSEL=A["RB"], MD_START=1, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], **({"MD_SIGNED": 1} if sg_ else {}))
                pad(5)
                fix.append((len(p), len(p)))                                                                                      # wide: the self-loop through the fix-up list
                p.append(word(NXT=2, CPOL=1, **cond(9)))                                                                          # wait while the multiplier is busy
                lo_, hi_ = ("MDHI", "MDLO") if mut.get("mx_hilo") else ("MDLO", "MDHI")
                w(ASEL=A[lo_], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
                w(ASEL=A[hi_], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=2)
                pad(3)
                w(ASEL=A["RT"], TADDR=2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"])                              # MDR <- high (before the GPR
                w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=wa_, CONSUME=cons_)   #  write), R[n] <- low
                pad(3)
                w(TADDR=7, ASEL=A["RT"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
                if not mut.get("mx_nohi"):
                    w(TADDR=7, RIDX=1, ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"])               # R[n + 1] <- high
                w(ASEL=A["RT"], TADDR=1 if mut.get("mx_s_lo") else 2, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], FLAG_UPD=0b0010)      # S <- bit 63
                w(ASEL=A["RT"], TADDR=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
                w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=1 if mut.get("mx_z_lo") else 2, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"], FLAG_UPD=0b0001)   # Z <- (low | high) == 0
                jmp("disp")

    if _TK and not smc_test:   # lib/ana: the three hook words of group tk (the routines are appended after packing: tk_append below)
        # Each hook is a jump with a marker no other word carries (asserted after the fix-ups), so packing keeps it as its own word; tk_append
        # retargets it. Until then (and in any build that does not append) it behaves as before: trap `mode` / irq_core.
        for h_, t_, k_ in (("tk_hook_rt", "trap_mode", 29), ("tk_hook_irq", "trap_mode", 30), ("tk_hook_irq1", "irq_core", 31)):
            at(h_)
            jmp(t_, TADDR=15, RCONST=k_, SIZE_SEL=3, BE_MODE=3)


    if _MV and not smc_test:
        # lib/m32 mv (OutRunners, gate M2; trap `mode` at boot): MOVEA.B / .H / .W Format II (F2) with a TAGGED source (descriptor bit 23: the index
        # prefix with any base the generic ea0 takes, incl. the indirect [d8 / d16[Rn]](Rx); the double displacements dd8 / dd16 / dd32; [Rn+] / [-Rn])
        # and any memory destination. MAME opMOVEAx = F12DecodeFirstOperand(ReadAMAddress, dim) + F12WriteSecondOperand(2): the source's address at
        # the opcode's dimension (index scale and step = the operand size, as ea0 with the dispatch's size1) is stored as a word. movea_f1_idx jumps
        # here first: T15 cleared (as movea_dd), ea0 (MAR = the EA; it consumes the specifier), T0 = MAR, the shared Format II store movea_f1_dst.
        # A register destination still traps `mode` (movea_f1_dst, unchanged). Flags unchanged.
        at("m32_mvf1_ea")
        w(**T15_CLR)
        call("ea0")
        pad(3)
        w(ASEL=A["MAR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)
        jmp("movea_f1_dst")

    if (_MD or _UX or _CD) and not smc_test:
        # ==================================================================================================================================
        # Multi 32 gate M1 (experiments/M32-M1/m1-forms.md). Placed last: every label is m32_* (WIDE_LABELS), reached only by branches; MOV.D's
        # dispatch entry is the one-word `g_movd` stub after NOP.
        # ==================================================================================================================================
        if _MD:
            # ---- md: MOV.D (3F), MAME op12 opMOVD: both operands decoded as ADDRESSES first (F12DecodeOperands(ReadAMAddress, 3, ReadAMAddress, 3):
            # [Rn+] / [-Rn] step 8, an index is scaled by 8), then the 64-bit source is read (a register operand = the pair R[n] (low), R[n+1]
            # (high), read AFTER the destination's decode, so `Rn, [Rn+]` stores the stepped Rn), then the destination written (memory: low word at
            # EA, high word at EA + 4; register: the pair). Flags unchanged. F2 D=0: operand 1 = the pair of the register field; D=1: the field is
            # the destination pair. Immediate operands trap `mode`; a pair starting at R31 (MAME would use its PC slot) traps `mode`.
            # Temps: T1 / T2 the low / high word; T3 = source n + 1 (0: a memory source, already in T1 / T2), T4 = source n; T9 / T10 = destination
            # n / n + 1. ea0 / ea1's index path uses T5 / T6 and T15; the table sizes are 3 (index scale 8; the AGU's size-3 step is 4, so the
            # stepped modes are done here: +8 by AGU step 3, -8 by the ALU).
            _w_md = w
            def w(**f_):                                   # md: BSEL defaults to ZERO (the default 0 = RA reads R0: SIMCHECK hazard after a write to R0)
                f_.setdefault("BSEL", A["ZERO"])
                _w_md(**f_)

            def m32_num(ofs, tn, tn1, consume=0):          # T[tn] = (byte at window offset ofs) & 31, T[tn1] = that + 1
                w(IMM_LD=1, IMM_OFS=ofs, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=31, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=tn, CONSUME=consume)
                w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=tn1)

            def m32_chk31(t1):                             # trap `mode` when T[t1] = n + 1 = 32
                w(ASEL=A["RT"], TADDR=t1, BSEL=A["CONST"], RCONST=5, SH_OP=6, RES_SEL=RES["SHIFT"])
                pad(2)
                br(C_ZERO, "trap_mode", pol=1)

            at("m32_md")
            m32_num(1, 4, 3)                               # F2 D=0 source convention: T4 = field n, T3 = n + 1
            br(C_F1, "m32_md_f1")
            br(C_D, "m32_md_d1")
            p.append(word(CONSUME=2))                      # F2 D=0: source = the field pair (read after the destination's decode)
            operand(MS_B6)
            jmp("m32_md_dst")
            at("m32_md_d1")                                # F2 D=1: source = the specifier, destination = the field pair
            m32_num(1, 9, 10, consume=2)
            operand(MS_B6)
            call("m32_md_src")
            jmp("m32_md_wreg")
            at("m32_md_f1")
            p.append(word(CONSUME=2))
            operand(MS_B6)
            call("m32_md_src")
            operand(MS_B5)
            at("m32_md_dst")                               # the destination specifier is looked up
            br(C_REGDIR, "m32_md_dreg")
            br(C_IMM, "trap_mode")
            call("m32_md_ea0")
            pad(3)
            w(ASEL=A["MAR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=13)      # T13 = the destination EA (decoded)
            call("m32_md_ld")                              # the source payload, read only now (MAME: both operands decoded first)
            w(ASEL=A["RT"], TADDR=13, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"])
            for t_ in (1, 2):                              # memory: low word at EA, high word at EA + 4
                if t_ == 2:
                    w(AGU_BASE=3, AGU_OFF=5, RES_SEL=RES["AGU"], WR_DST=WR["MAR"])
                w(ASEL=A["RT"], TADDR=t_, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"])
                pad(2)
                p.append(word(BUS_OP=2, BUS_SIZE=3))
                if t_ == 1:
                    pad(5)
            jmp("disp")
            at("m32_md_dreg")
            m32_num(0, 9, 10, consume=1)
            pad(3)                                         # T10 is read by the next word's check (temp latency: found by mn.dst_r31_f1)
            at("m32_md_wreg")                              # register destination: R[T9] <- T1, R[T10] <- T2
            m32_chk31(10)
            call("m32_md_ld")
            for t_, tn_ in ((1, 9), (2, 10)):
                w(ASEL=A["RT"], TADDR=t_, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"])
                pad(3)
                w(TADDR=tn_, ASEL=A["RT"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
                w(TADDR=tn_, RIDX=1, ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["GPR"])
            jmp("disp")

            at("m32_md_src")                               # SUBROUTINE: operand 1 (looked up): register -> T4 / T3; memory -> T1 / T2, T3 = 0
            br(C_REGDIR, "m32_md_sreg")
            br(C_IMM, "trap_mode")
            call("m32_md_ea0")
            w(ASEL=A["ZERO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=3)
            pad(2)
            w(ASEL=A["MAR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=12)      # T12 = the source EA (no payload read yet)
            ret()
            at("m32_md_sreg")
            m32_num(0, 4, 3, consume=1)
            ret()

            at("m32_md_ld")                                # SUBROUTINE: a register source (T3 != 0) -> T1 = R[T4], T2 = R[T3]
            w(ASEL=A["RT"], TADDR=3, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            pad(2)
            br(C_ZERO, "m32_md_ldm")
            m32_chk31(3)
            for tn_, t_ in ((4, 1), (3, 2)):
                w(TADDR=tn_, ASEL=A["RT"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
                w(TADDR=tn_, RIDX=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"])
                pad(3)
                w(ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=t_)
            ret()
            at("m32_md_ldm")                               # a memory source: T1 / T2 <- the qword at T12 (after the destination's decode)
            w(ASEL=A["RT"], TADDR=12, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"])
            for t_ in (1, 2):
                if t_ == 2:
                    w(AGU_BASE=3, AGU_OFF=5, RES_SEL=RES["AGU"], WR_DST=WR["MAR"])
                p.append(word())
                p.append(word(BUS_OP=1, BUS_SIZE=3))
                pad(4)
                w(ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=t_)
            ret()

            for s_ in (0,):                                # the effective address -> MAR: ea0 except the stepped modes (step 8); ea0 serves both
                nm_ = f"m32_md_ea{s_}"                     # operands (ea0 / ea1 differ only in the table size they use: 3 and 3)
                at(nm_)
                br(22, f"{nm_}_rb")
                jmp(f"ea{s_}_plain")
                at(f"{nm_}_rb")
                br(23, f"{nm_}_st")
                jmp(f"ea{s_}_plain")
                at(f"{nm_}_st")
                chk_hi3(0, 4, f"{nm_}_pre")
                w(RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"])                                   # [Rn+]: EA = Rn
                w(RA_SEL=3, ASEL=A["RA"], AGU_BASE=0, AGU_STEP=3, RES_SEL=RES["AGUSTEP"], WR_DST=WR["GPR"], WR_ASEL=3, CONSUME=1)        # Rn += 8
                ret()
                at(f"{nm_}_pre")
                chk_hi3(0, 5, f"ea{s_}_idx")                # not [-Rn]: the index prefix / double displacement paths of ea0 / ea1
                for wd_ in (dict(WR_DST=WR["MAR"]), dict(WR_DST=WR["GPR"], WR_ASEL=3, CONSUME=1)):                                     # [-Rn]: Rn -= 8, EA = Rn
                    w(RB_SEL=3, BSEL=A["RB"], ASEL=A["CONST"], RCONST=8, ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"], **wd_)
                ret()

            w = _w_md

        if _UX:
            # ---- ux: DIVUX (B6), MAME op12 opDIVUX: R[n+1]:R[n] (unsigned 64) / the 32-bit divisor; R[n] <- the quotient's low 32 bits, R[n+1] <- the
            # remainder; S Z from R[n]; OV CY unchanged; divisor 0: quotient 0, remainder R[n] (the dvx_z convention, as MAME's arm64 build gives).
            # m32_dx1: F2 D=1 with a register or memory divisor (g_divux's #q / #imm32 frame from dvx_q2: n = the field). m32_dux: F2 D=0, divisor =
            # R[field], dividend / result pair = the register specifier (a memory pair traps `mode`): a3's DIVX Rs, Rn frame (dsr_*) with both signs 0,
            # so its |dividend| / |divisor| loop is the unsigned division and no sign correction applies.
            at("m32_dx1")
            br(C_REGDIR, "m32_dx1r")
            call("ea0")
            p.append(word())
            p.append(word(BUS_OP=1, BUS_SIZE=3))
            pad(4)
            w(ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=5)
            jmp("dvx_q2")
            at("m32_dx1r")
            w(RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=5, CONSUME=1)
            jmp("dvx_q2")
            at("m32_dux")
            w(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=5)                 # T5 = R[s]
            operand(MS_B6)
            br(C_REGDIR, "m32_duxr")
            jmp("trap_mode")
            at("m32_duxr")                                 # dsr_r's frame, verbatim up to the divisor-zero test
            w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, CONSUME=1, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=31, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=10)
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=7)
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=5, SH_OP=6, RES_SEL=RES["SHIFT"])
            pad(2)
            br(C_ZERO, "trap_mode", pol=1)
            w(TADDR=10, ASEL=A["RT"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(TADDR=10, RIDX=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"])
            w(ASEL=A["PSW"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=8)
            w(ASEL=A["ZERO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=1)
            w(ASEL=A["ZERO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=4)
            w(ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=3)
            w(TADDR=7, ASEL=A["RT"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(TADDR=7, RIDX=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["MDR"])
            w(ASEL=A["CONST"], RCONST=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=6, SH_OP=0, RES_SEL=RES["SHIFT"], WR_DST=WR["TEMP"], TADDR=6)
            w(ASEL=A["ZERO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=9)                           # dividend sign 0
            w(ASEL=A["MDR"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=2)
            w(ASEL=A["ZERO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=11)                          # divisor sign 0
            w(ASEL=A["RT"], TADDR=5, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            pad(2)
            br(C_ZERO, "dsr_z")
            jmp("dsr_loop")

        if _CD:
            # ---- cd: MOVCD.B / .H with len1 != len2 (from movcu_d's length test; MAME opMOVSTRDB / H, no fill / stop): copy dest = min(len1, len2)
            # elements downward (the equal-length loop with T2 = min), then R28 = op1 + (len1 - dest - 1) * size, R27 = op2 + (len2 - dest - 1) *
            # size: movcu_d_done adds T7 / T8 = (len1 - dest) / (len2 - dest) * size when T15 = 1 (set here, cleared there). Flags unchanged (the
            # unsigned length compare borrows CY; the PSW is saved in T9 and restored). T1 / T3 addresses, T2 / T4 lengths (mc_parse).
            at("m32_cd")
            w(ASEL=A["PSW"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=9)
            w(ASEL=A["RT"], TADDR=4, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=2, ALU_OP=ALU["SUB"], FLAG_UPD=0b1000, RES_SEL=RES["ALU"])          # len1 - len2; CY = len1 < len2
            w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=7)                     # T7 = len1 - len2
            w(ASEL=A["ZERO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=8)
            pad(1)
            br(3, "m32_cd_lt")
            w(ASEL=A["RT"], TADDR=4, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=2)                     # len1 > len2: dest = len2
            jmp("m32_cd_go")
            at("m32_cd_lt")                                # len1 < len2: dest = len1 (T2); T8 = len2 - len1, T7 = 0
            w(ASEL=A["RT"], TADDR=7, ALU_OP=ALU["NEG"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=8)
            w(ASEL=A["ZERO"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=7)
            at("m32_cd_go")
            w(ASEL=A["RT"], TADDR=9, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], WR_DST=WR["PSW"])                                 # the PSW as it was
            w(**T15_SET)
            br(17, "m32_cd_h")                             # halfword elements: the adjustments in bytes double
            jmp("movcu_d_eq")
            at("m32_cd_h")
            pad(2)
            for t_ in (7, 8):
                w(ASEL=A["RT"], BSEL=A["RT"], TADDR=t_, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
            jmp("movcu_d_eq")
    WIDE.clear()
    for i, name in fix:                                 # resolve jump targets
        tgt = name if isinstance(name, int) else sym[name]
        if tgt < 4096:
            p[i] |= tgt << 8
        else:                                           # A3: a pre-compaction target above 4,095 (JADDR is 12 bits): kept aside, resolved by compact()
            WIDE[i] = tgt

    if _TK and not smc_test:                            # tk: each hook word's control word (JADDR aside) is unique, so packing never merges it
        _jm = ((1 << 12) - 1) << 8
        for h_ in ("tk_hook_rt", "tk_hook_irq", "tk_hook_irq1"):
            assert sum(1 for x_ in p if (x_ & ~_jm) == (p[sym[h_]] & ~_jm)) == 1, f"tk: the hook {h_} is not unique"
    dtab = {op: sym["trap"] for op in range(256)}
    dtab[0x00] = sym["halt"]
    dtab[0xCD] = sym["nop"]
    fmt_movw = 2 | (2 << 2) | (0 << 4) | (1 << 8) | (1 << 10)   # W, W; layout 0; 2 operands, op2 written
    dtab[0x2D] = (fmt_movw << 12) | sym["movw"]
    dtab[0x6A] = sym["br8"]
    for n, (opc, aop, writes, fmask) in ALU_OPS.items():
        fmt = 2 | (2 << 2) | (0 << 4) | (1 << 8) | ((1 << 10) if writes else 0)
        dtab[opc] = (fmt << 12) | sym[n]
    dtab[0xF7] = sym["getpsw"]
    # R2b: LDPR, with the dispatch-table privileged flag (fmt bit 7 -> dflags[0] -> ucond 16)
    dtab[0x12] = (((1 << 7) if not mut.get("dtab_flag_cleared") else 0) << 12) | sym["nop" if mut.get("dtab_wrong_routine") else "ldpr"]
    if not smc_test:
        dtab[0xD6] = sym["jmp"]                         # D7 (modm 1) too: B3, register-based / indexed operands through ea0
        dtab[0xD7] = sym["jmp"]
    # R3b: MOVEA.B (0x40) in production builds only; 0x42 / 0x44 stay trap. Dispatch layout: the movw layout (the routine reads
    # fld1 = byte 1 [4:0]; the size and flag bits are not consumed, docs/r3-movea-plan.md section 11 ASSUMED 2)
    if not smc_test or mut.get("mv_smc_dispatch"):
        dtab[0x40] = (fmt_movw << 12) | sym["nop" if mut.get("mv_dtab40_wrong") else "movea"]
    if mut.get("mv_dtab40_trap"):
        dtab[0x40] = sym["trap"]
    if mut.get("mv_dtab42"):
        dtab[0x42] = (fmt_movw << 12) | sym["movea"]
    if mut.get("mv_dtab44"):
        dtab[0x44] = (fmt_movw << 12) | sym["movea"]

    if not smc_test:
        dtab[0x09] = sym["movb"]                        # B1: MOV.B [Rn+], [Rm+] (sizes: the routine uses explicit sizes)
        dtab[0xE8] = sym["jsr"]                         # B1: JSR /abs (E9, modm 1, stays trap)
        dtab[0xFA] = sym["retis"]                        # B1: RETIS #q (FB, modm 1, stays trap)
        dtab[0xEE] = sym["push"]                        # B1: PUSH #q (EF, modm 1, stays trap)
        dtab[0xC6] = sym["dbr"]                         # B1: DBR (layout 0: fld1 = byte 1 [4:0]); other DBcc sub-opcodes trap
        # B2: the generic families (sizes from the table: b = 0, h = 1, w = 2) replace the M1 word-only MOV.W / ADD.W / SUB.W / CMP.W / AND.W entries
        def gfmt(s1, s2, writes=True):
            return s1 | (s2 << 2)

        def famfmt(s1, s2, rmw, i):                       # C1: the operation id travels in fmt[11:8] (ucond 17..20)
            return s1 | (s2 << 2) | ((i & 1) << 8) | (rmw << 9) | (((i >> 1) & 1) << 10) | (((i >> 2) & 1) << 11)
        for rmw_, i_, opcs in ((0, 1, (0x38, 0x3A, 0x3C)), (1, 0, (0x80, 0x82, 0x84)), (1, 1, (0xA8, 0xAA, 0xAC)), (1, 2, (0xB8, 0xBA, 0xBC)),
                               (1, 3, (0xA0, 0xA2, 0xA4)), (1, 4, (0x88, 0x8A, 0x8C)), (1, 5, (0xB0, 0xB2, 0xB4)), (0, 0, (0x09, 0x1B, 0x2D))):
            for sz_, opc_ in enumerate(opcs):
                dtab[opc_] = (famfmt(sz_, sz_, rmw_, i_) << 12) | sym["g_gen"]
        dtab[0x0B] = (famfmt(0, 1, 0, 0) << 12) | sym["g_gen"]      # MOVZ.BH
        dtab[0x0D] = (famfmt(0, 2, 0, 0) << 12) | sym["g_gen"]      # MOVZ.BW (zero-extended source, word destination)
        dtab[0x1D] = (famfmt(1, 2, 0, 0) << 12) | sym["g_gen"]      # MOVZ.HW
        dtab[0x2C] = (famfmt(2, 2, 0, 2) << 12) | sym["g_gen"]      # RVBYT
        for op_ in range(0x60, 0x70):
            if op_ != 0x6A:
                dtab[op_] = sym["bcc"]
        for sz_, (o_shl, o_rot) in enumerate(((0xA9, 0x89), (0xAB, 0x8B), (0xAD, 0x8D))):
            dtab[o_shl] = ((gfmt(0, sz_) | ((1 << 8) if (sz_ == 2 or (sz_ == 0 and not mut.get("sm_shlb_nomark"))) and not mut.get("rp_shl_nomark") else 0)) << 12) | sym["g_shl"]   # R-post1: fmt[8] on SHL.W = the register-count form; SM1: SHL.B too (060F36 shl.b R1, R0)
            dtab[o_rot] = (gfmt(0, sz_) << 12) | sym["g_rot"]
        for op_ in range(0x70, 0x80):
            dtab[op_] = sym["bcc16"]
        for opc_, sz_ in ((0x40, 0), (0x42, 1), (0x44, 2)):        # MOVEA.B / .H / .W: size1 = the operand dimension (index scale); the result is a word
            dtab[opc_] = ((sz_ | (2 << 2) | (1 << 8) | (1 << 10)) << 12) | sym["movea"]
        dtab[0x47] = (gfmt(0, 0) << 12) | sym["g_setf"]
        dtab[0x9D] = (gfmt(0, 2) << 12) | sym["g_rotc"]
        dtab[0x95] = (gfmt(2, 2) << 12) | sym["g_mulu"]
        dtab[0x87] = (gfmt(2, 2, False) << 12) | sym["g_test1"]
        dtab[0x45] = (gfmt(2, 2) << 12) | sym["g_xchw"]
        if not mut.get("p3_no_xchb"):
            dtab[0x41] = (gfmt(0, 0) << 12) | sym["g_xchw"]                           # GA2Play3: XCH.B
        dtab[0x13] = (gfmt(2, 2, False) << 12) | sym["g_updpsw"]
        dtab[0x4A] = ((gfmt(1, 1, False) | (1 << 8)) << 12) | sym["g_updpsw"]
        dtab[0x97] = (gfmt(2, 2, False) << 12) | sym["g_bit"]                    # SET1
        dtab[0xA7] = ((gfmt(2, 2, False) | (1 << 8)) << 12) | sym["g_bit"]       # CLR1 (ucond 17)
        dtab[0xB7] = ((gfmt(2, 2, False) | (1 << 10)) << 12) | sym["g_bit"]      # NOT1 (ucond 19)
        for op_ in (0xEC, 0xED):
            dtab[op_] = sym["g_pushm"]
        for op_ in (0xE4, 0xE5):
            dtab[op_] = sym["g_popm"]
        dtab[0xC7] = sym["g_tb"]
        dtab[0xA5] = (gfmt(2, 2) << 12) | sym["g_div"]
        dtab[0x5A] = ((gfmt(1, 1, False) | (1 << 8)) << 12) | sym["movcu"]
        dtab[0x58] = (gfmt(0, 0, False) << 12) | sym["movcu"]
        if _BS:
            dtab[0x5B] = (gfmt(0, 0, False) << 12) | sym["movbs"]     # bs: MOVBSU / MOVBSD (byte accesses)
        if _SB and not smc_test:
            dtab[0x5B] = (gfmt(0, 2, False) << 12) | sym["sb_stub"]   # lib/ana: SCH0BSU (operand 2 a word) or movbs (which uses only size 1)
        dtab[0x48] = sym["bsr"]
        if _DC and not smc_test:
            dtab[0x59] = (gfmt(0, 0, False) << 12) | sym["dc_stub"]   # lib/ana: ADDDC / SUBDC (byte, byte)
        if _BF and not smc_test:
            dtab[0x5D] = (gfmt(2, 2, False) << 12) | sym["bf_stub"]   # lib/ana: EXTBFS / EXTBFZ (operand 2 a word)
        if _MX and not smc_test:
            dtab[0x86] = (gfmt(2, 2) << 12) | sym["mx_stub"]         # lib/ana: MULX (operand 1 a word; operand 2 a register pair)
            dtab[0x96] = (gfmt(2, 2) << 12) | sym["mux_stub"]        # lib/ana: MULUX
        if _CR and not smc_test:
            dtab[0x49] = sym["fx_call"]                 # lib/fx: CALL (the format byte is checked by the routine)
            dtab[0xE2] = sym["fx_ret"]                  # lib/fx: RET, bank 0
        dtab[0xCA] = sym["rsr"]
        for sz_, (o_inc, o_test, o_dec) in enumerate(((0xD9, 0xF1, 0xD1), (0xDB, 0xF3, 0xD3), (0xDD, 0xF5, 0xD5))):
            for d_ in (0, 1):                           # opcode bit 0 = modm: D8 / D9 ..., F0 / F1 ...
                dtab[o_inc - d_] = (sz_ << 12) | sym["g_i1"]
                dtab[o_test - d_] = ((sz_ | (1 << 10)) << 12) | sym["g_i1"]          # fmt[10] (ucond 19) = TEST
                dtab[o_dec - d_] = ((sz_ | (1 << 8)) << 12) | sym["g_i1"]            # fmt[8] (ucond 17) = DEC
        # R-post1 (experiments/MC-post1): the new dispatch entries
        dtab[0xB6] = (gfmt(2, 2) << 12) | sym["g_divux"]                        # DIVUX
        if _MD:
            dtab[0x3F] = (gfmt(3, 3) << 12) | sym["g_movd"]                     # md: MOV.D; sizes 3 (index scale 8; the routine steps [Rn+] / [-Rn] by 8)
        dtab[0x0A] = (gfmt(0, 1) << 12) | sym["g_movs"]                         # MOVS.BH
        dtab[0x0C] = ((gfmt(0, 2) | (1 << 8)) << 12) | sym["g_movs"]            # MOVS.BW (R-play1: fmt[8] = F2 D=0 allowed, as .BH / .HW)
        dtab[0x1C] = (gfmt(1, 2) << 12) | sym["g_movs"]                         # MOVS.HW
        dtab[0x39] = (gfmt(0, 0) << 12) | sym["g_neg"]                          # NEG.B
        dtab[0x3D] = (gfmt(2, 2) << 12) | sym["g_neg"]                          # NEG.W
        dtab[0x99] = ((gfmt(0, 0) | (1 << 8)) << 12) | sym["g_rotc"]           # ROTC.B (fmt[8]: the 9-bit ring for negative counts)
        dtab[0x85] = (gfmt(2, 2) << 12) | sym["g_mul"]                          # MUL.W
        dtab[0x19] = (gfmt(1, 0) << 12) | sym["g_movt"]                         # R-post2: MOVT.HB (F1, memory destination only)
        # R-post3: NEG.H, DIVU.W, SHA.W (new entries, F2 D=0 register / D=1 #imm8 only); MOVS.BH / .HW get fmt[8] (ucond 17) = "F2 D=0 allowed" (MOVS.BW does not)
        dtab[0x3B] = ((gfmt(2, 2) if mut.get("pl_negh_word") else gfmt(1, 1)) << 12) | sym["g_neg"]                                  # R-play1: NEG.H shares g_neg (F1, F2 D=1, F2 D=0)
        # R-play1
        dtab[0x2B] = (gfmt(2, 0 if mut.get("pl_movtwh_byte") else 1) << 12) | sym["g_movt"]  # MOVT.WH
        dtab[0x81] = ((gfmt(0, 0) | (1 << 8)) << 12) | sym["g_mulhb"]                   # MUL.B (fmt[8] = byte)
        dtab[0x83] = (gfmt(1, 1) << 12) | sym["g_mulhb"]                                # MUL.H
        dtab[0xA1] = (gfmt(0, 0) << 12) | sym["g_divhb"]                                # DIV.B
        dtab[0xA3] = (gfmt(1, 1) << 12) | sym["g_divhb"]                                # DIV.H
        dtab[0x50] = ((gfmt(0, 0) | (1 << 8)) << 12) | sym["g_divhb"]                   # REM.B (fmt[8] = REM)
        dtab[0x94] = (gfmt(2, 2) << 12) | sym["g_addc"]                                 # ADDC.W
        dtab[0x43] = (gfmt(1, 1) << 12) | sym["g_xchh"]                                 # XCH.H
        if not mut.get("p8_no_new_dispatch"):
            dtab[0xB1] = (gfmt(0, 0) << 12) | sym["g_divuh"]                            # GA2Play8: DIVU.B (the DIVU.H routine at byte sizes)
            dtab[0x51] = (gfmt(0, 0) << 12) | sym["g_remub"]                            # GA2Play8: REMU.B
            dtab[0xE6] = sym["pop_m"]                                                   # GA2Play8: POP <memory> (bank 0)
        dtab[0xBB] = (gfmt(0, 1) << 12) | sym["g_shah"]                                 # SHA.H
        dtab[0xE9] = sym["jsr_x"]                                                       # JSR disp32[PC](Rx) (bank 1)
        if _JX and not mut.get("jx_no_fmt"):
            dtab[0xE9] |= (1 << 8) << 12                                                # jx: fmt[8] marks E9 for jsr_rb2's branch (sizes stay byte)
        dtab[0xEF] = sym["push_r"]                                                      # PUSH Rn
        dtab[0xE7] = sym["pop_r"]                                                       # POP Rn
        dtab[0xB5] = (gfmt(2, 2) << 12) | sym["g_divu"]
        dtab[0xBD] = (gfmt(0, 2) << 12) | sym["g_sha"]
        dtab[0x0A] = ((gfmt(0, 1) | (1 << 8)) << 12) | sym["g_movs"]
        dtab[0x1C] = ((gfmt(1, 2) | (1 << 8)) << 12) | sym["g_movs"]
        # GA2Play4: MULU.H, DIVU.H (new entries; F2 D=1 any source, F2 D=0 register)
        if not mut.get("p4_no_muluh"):
            dtab[0x93] = (gfmt(1, 1) << 12) | sym["g_muluh"]
        if not mut.get("p4_no_divuh"):
            dtab[0xB3] = (gfmt(1, 1) << 12) | sym["g_divuh"]
        # SM1 (Spider-Man): MULU.B (fmt[8] = byte, as MUL.B) and SHA.B (g_shah with size2 = byte). U1 merge: MULU.H stays GA2Play4's g_muluh (above),
        # REMU.B GA2Play8's g_remub (its own dispatch entry above); sm_no_new_ops still removes all four SM1 opcodes (the mutant's meaning).
        if not mut.get("sm_no_new_ops"):
            dtab[0x91] = ((gfmt(0, 0) | (1 << 8)) << 12) | sym["g_muluhb"]
            if not mut.get("sp3e_off"):                                                 # SP3-E
                dtab[0x53] = (gfmt(1, 1) << 12) | sym["g_remub"]                        # REMU.H: GA2Play8's routine at halfword size (P0 experiment E1; P1.0 R3)
                dtab[0xA6] = (gfmt(2, 2) << 12) | sym["g_divx"]                         # DIVX
            # P1.0 R4: DIVU.B / DIVU.H stay GA2Play4/8's g_divuh (above); R6: POP <mem> stays GA2Play8's pop_m (above)
            if not mut.get("sp4r_off"):                                                 # SP4-R: REMU.W on SP3's REMU routine at word size (census remu.w d16[PC](Rx), Rf)
                dtab[0x55] = ((gfmt(2, 2) | (0 if mut.get("sp4r_nofmt8") else (1 << 8))) << 12) | sym["g_remub_sp"]   # release union: SP4 validated SP3's routine (g_remub_sp here)
            dtab[0xB9] = (gfmt(0, 1 if mut.get("sm_shab_half") else 0) << 12) | sym["g_shah"]
        else:
            for op_ in (0x91, 0x93, 0x51, 0xB9):
                dtab[op_] = sym["trap"]

    mtab = {i: sym["trap_mode"] for i in range(512)}
    for r in range(32):                                 # modm 1: register direct
        mtab[0x100 | 0x60 | r] = (1 << 12) | sym["mret"]
    for n in range(16):                                 # modm 0: immediate quick (desc: immediate, no bytes)
        mtab[0xE0 | n] = ((1 << 1) << 12) | sym["mret"]
    mtab[0xF4] = (((1 << 1) | (3 << 2)) << 12) | sym["mret"]   # modm 0: immediate with bytes
    if smc_test:                                        # TEST-ONLY: modm 0 register indirect
        for r in range(32):
            mtab[0x60 | r] = sym["mret"]
    else:                                               # R1b: direct address (modm 0, group 7 index 0x13)
        # not register, not immediate; 32-bit offset; AGU base 5 (zero); no index/step; not deferred
        mtab[0x0F3] = (0x14C << 12) | sym["mret"]
        # R4b (S-D): disp32[PC] = base 2 (ipc), disp32, not register, not immediate, bit 11 = the temporary PC-relative tag (ucond 23)
        mtab[0x0F2] = (0x88C << 12) | sym["mret"]
        # SM1 (Spider-Man): d8[PC] (F0) / d16[PC] (F1). Not tagged (bit 11 stays the disp32[PC]-only S-D tag, so every tag-branching PC-relative
        # routine keeps its disp32 encoding); instead bit 4 (ucond 22, the register-based class) routes them to the existing DEC_EA words, which take
        # the AGU base (2 = ipc) and the displacement size (1 / 2) from the descriptor: ea0 / ea1 (any memory operand, indexed bases included),
        # movea (movea_rb, movea_c23_b), movea [-Rn] (movea_f1_rb), jmp (jmp_ea). jsr guards group 7 (see jsr_g3).
        pc8_, pc16_ = (0x094, 0x098) if not mut.get("sm_pc_sizeswap") else (0x098, 0x094)     # TEST-ONLY mutants: sizes swapped / AGU base 0 (register)
        if mut.get("sm_pc_base0"):
            pc8_, pc16_ = pc8_ & ~0x1C0, pc16_ & ~0x1C0
        mtab[0x0F0] = (pc8_ << 12) | sym["mret"]
        mtab[0x0F1] = (pc16_ << 12) | sym["mret"]
        if not mut.get("sm3_ipc_off"):                  # SP3-B: [d8[PC]] (F8) / [d16[PC]] (F9): [d8 / d16[Rn]]'s descriptors and routine (mdd -> mpi)
            mtab[0x0F8] = (0x1D4 << 12) | sym["mdd"]
            mtab[0x0F9] = (0x1D8 << 12) | sym["mdd"]
        for r in range(32):                             # B1/B2: modm 1 [Rn+] (0x80|r) and [-Rn] (0xA0|r); bit 4 = register-based memory, bit 11 = stepped
            mtab[0x100 | 0x80 | r] = (0xA10 << 12) | sym["mret"]
            mtab[0x100 | 0xA0 | r] = (0xC10 << 12) | sym["mret"]
            # B2 modm 0: d8[Rn] (0x00|r), d16[Rn] (0x20|r), d32[Rn] (0x40|r), [Rn] (0x60|r); base 0 = the A bus (register), bit 4
            mtab[0x00 | r] = (0x014 << 12) | sym["mret"]
            mtab[0x20 | r] = (0x018 << 12) | sym["mret"]
            mtab[0x40 | r] = (0x01C << 12) | sym["mret"]
            mtab[0x60 | r] = (0x010 << 12) | sym["mret"]
            for g_ in (0x80, 0xA0, 0xC0):                           # B2/B3 modm 0 0x80..0xDF (indirect modes, unsupported as operands): see `mdd` (movcu register length, jsr indirect)
                # R-post1: descriptors (read only after `mdd` returned, i.e. while T15 = 1, and there only by the index-base branches): [d16[Rn]] bit 0
                # (-> the [d16[Rn]](Rx) handlers), [d8[Rn]] / [d32[Rn]] bit 1 (-> trap `mode`). jsr indirect and the movcu register length ignore them.
                mtab[g_ | r] = ({0x80: 0x1D4, 0xA0: 0x1D8, 0xC0: 2}[g_] << 12) | sym["mdd"]     # R-play1: [d8[Rn]] / [d16[Rn]] = register-based memory, AGU base MDR (see mdd_i); [d32[Rn]] (immediate bit) traps
            mtab[0x100 | 0x00 | r] = (0x814 << 12) | sym["mret"]    # B3 modm 1: dd8[Rn] / dd16[Rn] / dd32[Rn] (tags 11 + 4 as the stepped class; told apart by the mode byte)
            mtab[0x100 | 0x20 | r] = (0x818 << 12) | sym["mret"]
            mtab[0x100 | 0x40 | r] = (0x81C << 12) | sym["mret"]
            mtab[0x100 | 0xC0 | r] = (0x830 << 12) | sym["mret"]   # B2 modm 1: the index prefix (Rx = r): bits 11 + 4 (the stepped-class tag pair, told apart by the mode byte) + 5 (index)
    if _AM and not smc_test:
        for r in range(32):
            mtab[0xC0 | r] = (0x1DC << 12) | sym["mdd"]              # [d32[Rn]]: base MDR, disp32, register-based memory
        mtab[0x0FA] = (0x1DC << 12) | sym["mpx"]                     # [d32[PC]]
        mtab[0x0FB] = (0x1DC << 12) | sym["mpx"]                     # [abs]
        for i_, d_ in ((0x0FC, 0x894), (0x0FD, 0x898), (0x0FE, 0x89C)):   # d8 / d16 / d32 [d8 / d16 / d32 [PC]]: the dd[Rn] descriptors (tags 11 + 4) with AGU base 2 = ipc; ea0 / ea1's
            mtab[i_] = (d_ << 12) | sym["mret"]                      # double-displacement words do the rest (the mode byte >> 5 is 7: not stepped, not an index prefix)
    for k, v in (mut.get("mv_mtab") or {}).items():       # TEST-ONLY mode-table mutants (structural)
        mtab[k] = (v & ~0xFFF) | sym["mret"]
    check_tables(sym, dtab, mtab, smc_test)
    check_tag(p, sym, mtab, smc_test, mut)
    if not mut:
        check_ldpr(p, sym, dtab, fix, ldpr_start, ldpr_chk_start, ldpr_end)
        check_movea(p, sym, dtab, mtab, fix, movea_start, movea_end, smc_test)
    if not smc_test and not mut.get("no_irq_stubs"):
        # B3: every supported opcode is dispatched through a two-word stub `br(irq_pending, irq_entry); jmp routine`: the dispatch has latched ipc = the
        # instruction's own start, so an interrupt is taken exactly at an instruction boundary and the frame's return PC is ipc.
        if "var" in _C1GEN and "g_movt" in sym:                                                              # P0 E1 / P1.2: size variants by dispatch entry
            # ROTC.H (0x9B) is NOT enabled: on the release's g_rotc it differs from MAME (91 of 1,530 vectors); deferred to the shift-family slice.
            dtab[0x29] = (gfmt(2, 0) << 12) | sym["g_movt"]                                                  # MOVT.WB
        if "mul" in _C1GEN and "g_mulg" in sym:                                                              # S1 (P1.1): the six multiplies -> g_mulg
            for op_, sz_, sg_ in ((0x81, 0, 1), (0x83, 1, 1), (0x85, 2, 1), (0x91, 0, 0), (0x93, 1, 0), (0x95, 2, 0)):
                dtab[op_] = ((sz_ | (sz_ << 2) | ((1 << 8) if sz_ == 0 else 0) | ((1 << 10) if sz_ == 2 else 0) | (sg_ << 11)) << 12) | sym["g_mulg"]
        if "div" in _C1GEN and "g_mulg" in sym:                                                              # S1 (P1.1): divide / remainder -> the same routine
            for op_, sz_, sg_, rm_ in ((0xA1, 0, 1, 0), (0xA3, 1, 1, 0), (0xA5, 2, 1, 0), (0xB1, 0, 0, 0), (0xB3, 1, 0, 0), (0xB5, 2, 0, 0),
                                       (0x50, 0, 1, 1), (0x52, 1, 1, 1), (0x54, 2, 1, 1), (0x51, 0, 0, 1), (0x53, 1, 0, 1), (0x55, 2, 0, 1)):
                dtab[op_] = ((sz_ | (sz_ << 2) | (rm_ << 8) | (1 << 9) | (sg_ << 11)) << 12) | sym["g_mulg"]
        if "addc" in _C1GEN and "g_mulg" in sym:                                                             # S1 (P1.2): ADDC / SUBC -> the generic routine's own core
            for sz_, (oa_, os_) in enumerate(((0x90, 0x98), (0x92, 0x9A), (0x94, 0x9C))):
                dtab[oa_] = ((sz_ | (sz_ << 2) | (1 << 8) | (1 << 10)) << 12) | sym["g_mulg"]
                dtab[os_] = ((sz_ | (sz_ << 2) | (1 << 8) | (1 << 10) | (1 << 11)) << 12) | sym["g_mulg"]
        if _SH and "g_shg" in sym:                                                                           # S2 (P1.2): the kind bits of the generic shift path; ROTC outright
            for sz_, (o_shl, o_rot, o_sha, o_rc) in enumerate(((0xA9, 0x89, 0xB9, 0x99), (0xAB, 0x8B, 0xBB, 0x9B), (0xAD, 0x8D, 0xBD, 0x9D))):
                dtab[o_rot] |= (1 << 10) << 12
                dtab[o_sha] |= (1 << 11) << 12
                dtab[o_rc] = ((gfmt(0, sz_) | (1 << 10) | (1 << 11) | ((1 << 8) if sz_ == 0 else 0) | ((1 << 9) if sz_ == 2 else 0)) << 12) | sym["g_shg"]
        if "bit" in _C1GEN and "g_mulg" in sym:                                                              # S2 (P1.2): SET1 / CLR1 / NOT1 -> the generic routine
            for op_, k_ in ((0x97, 0), (0xA7, 1 << 8), (0xB7, 1 << 11)):
                dtab[op_] = ((2 | (2 << 2) | (1 << 9) | (1 << 10) | k_) << 12) | sym["g_mulg"]
        if _S3B["rv"]:
            dtab[0x08] = (gfmt(0, 0) << 12) | sym["g_rvbit"]                                                 # S3-B rv: RVBIT
        if _S3C["ld"]:
            dtab[0x12] |= gfmt(2, 2) << 12                                                                   # S3-C ld: word sizes for the generic operand readers (the flag and the routine stay)
        if _S3C["st"]:
            dtab[0x02] = ((gfmt(2, 2) | (1 << 7)) << 12) | sym["g_stpr"]                                      # S3-C st: STPR, privileged
        if _S3B["gp"]:
            dtab[0xF6] = (gfmt(2, 2) << 12) | sym["getpsw"]                                                  # S3-B gp: GETPSW, bank 0 (memory); word sizes for the store
            dtab[0xF7] = (gfmt(2, 2) << 12) | sym["getpsw"]
        if _S3B["pp"]:
            dtab[0xEF] = (gfmt(2, 2) << 12) | sym["push_r"]                                                  # S3-B pp: word sizes for the stepped operands of PUSH / POP
            dtab[0xE7] = (gfmt(2, 2) << 12) | sym["pop_r"]
        if "dbcc" in _C1GEN and "g_tb" in sym:
            dtab[0xC7] = ((1 << 8) << 12) | sym["g_tb"]                                                      # fmt[8]: the complemented conditions
        stubs_pending = not _SQ                             # CC-1: the stubs are added below (after compaction when it runs); U12 sq: none (v2_core_fx takes the interrupt at the dispatch word)
    # A3 (dev/s32-alien3): the uncompacted source may exceed 4,096 words when this build compacts: jump targets above 4,095 are held in WIDE
    # and renumbered by compact(). Table entries keep 12-bit addresses (their upper bits are flags), so every label above 4,095 must be a
    # branch-only label of WIDE_LABELS (never a dispatch / mode-table target); compact() then requires every address below 4,096.
    _wide_ok = not mut.get("no_compact") and not _NO_COMPACT
    _hi = sorted(k for k, v in sym.items() if v >= 4096)
    assert all(any(k.startswith(x) for x in WIDE_LABELS) for k in _hi), f"labels above 4,095 that are not branch-only (WIDE_LABELS): {_hi}"
    assert (_wide_ok and len(p) <= 8192) or (len(p) <= 4096 and not _hi), f"the uncompacted program has {len(p)} words: microcode addresses are 12 bits (a routine above 4,095 corrupts its table entry; CC-1: the stubs no longer count; A3: wide only when compacting)"
    stubs_pending = locals().get("stubs_pending", False)
    if not mut.get("no_compact") and not _NO_COMPACT:
        compact(p, sym, dtab, mtab)
        if stubs_pending:
            _add_irq_stubs(p, sym, dtab)
            assert len(p) <= 4096, f"{len(p)} words after compaction and stubs"
        if _PACK:
            if str(HERE) not in sys.path:                  # copies of this builder (mutant tools) rewrite HERE to this directory
                sys.path.insert(0, str(HERE))
            from mc_pack import pack
            if _SQ and not smc_test:                    # LIB-U12 review r1 #5: the CPOL rule BEFORE packing too (tail_merge turns a fall-through
                if mut.get("sq_cpol_ft") is not None:   # into a NXT 1 jump and keeps CPOL: an exit form after packing, which the check after it accepts)
                    p[mut["sq_cpol_ft"]] |= 1 << FIELDS_CPOL                        # negative control only: CPOL on this (compacted) word
                _sq_cpol_check(p, "before packing")
            pack(p, sym, dtab, mtab, _PACK, keep_bits=not smc_test, ref_key=None if smc_test else ("rn" if reset_native else "prod"))
    elif stubs_pending:
        _add_irq_stubs(p, sym, dtab)
        assert len(p) <= 4096 and max(sym.values()) < 4096, f"the uncompacted program has {len(p)} words (with stubs): no compaction in this build"
    if _SQ and not smc_test:                            # U12 sq: CPOL is meaningful on NXT 1 words (dispatch-on-exit); no fall-through word may carry it
        from microasm import FIELDS                     # (the packer turns a fall-through into a NXT 1 jump), and the dispatch word's JADDR is irq_entry
        g_ = lambda wd, k: (wd >> FIELDS[k][0]) & ((1 << FIELDS[k][1]) - 1)
        _sq_cpol_check(p, "after packing")
        assert g_(p[sym["disp"]], "NXT") == 5 and g_(p[sym["disp"]], "JADDR") == sym["irq_entry"], "sq: the dispatch word's interrupt target"
    if _TK and not smc_test:                            # lib/ana group tk: appended after packing (and before ff), unpacked, all addresses final
        assert not mut.get("no_compact") and not _NO_COMPACT, "tk: appended after compaction (and packing)"
        f0_ = len(fix)
        # ==== group tk: task switching (Slip Stream's cooperative scheduler: chlvl #0, #x at EL 3; sttask / ldtask at EL 0; retis back to EL 3) ====
        # Stack banks (MAME v60WritePSW / v60SaveStack / v60ReloadStack; the pinned upstream write_psw / save_stack / pick_stack): the live stack
        # pointer is R31; the bank of a PSW is its privileged slot ID: ISP (0) when PSW.IS = 1, else L(EL)SP (1 + EL). A PSW write whose bank
        # differs saves R31 to the old bank's slot and loads R31 from the new one (IS 1 with an EL change is the same bank: no switch).
        # Subroutine calls and returns cost no cycle (the call / return word carries work), so shared pieces are subroutines.
        mv_ = dict(ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"])
        wd_ = dict(SIZE_SEL=2, BE_MODE=1)                # call() / ret() words are raw words: the word size of w()

        # ---- tk_bksw (call): T5 = the old (PSW >> 24) & 0x13 (IS << 4 | EL), T6 = the new one. If the banks differ: privileged[old bank] <- SP
        # (the temp-indexed privileged write), SP <- privileged[new bank] (st_tree, the STPR reader chain). Clobbers T0, T13. The SP write is
        # the word before the return; callers read SP no earlier than 4 words after the call.
        def tk_idx(src, dst, lbl):
            w(ASEL=A["RT"], TADDR=src, BSEL=A["CONST"], RCONST=0x10, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
            pad(2)
            if not mut.get("tk_bk_isidx"):
                br(C_ZERO, lbl + "l")
                w(ASEL=A["ZERO"], WR_DST=WR["TEMP"], TADDR=dst, **mv_)                                                       # IS = 1: ISP (0)
                jmp(lbl + "j")
            else:
                pad(1)
            at(lbl + "l")
            w(ASEL=A["RT"], TADDR=src, BSEL=A["CONST"], RCONST=3, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=dst)   # IS = 0: L(EL)SP = 1 + EL
            at(lbl + "j")
        at("tk_bksw")
        tk_idx(5, 13, "tk_bo")
        tk_idx(6, T0, "tk_bn")
        pad(3)
        w(ASEL=A["RT"], TADDR=13, **mv_)
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=T0, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
        pad(2)
        br(C_ZERO, "tk_bk_r")                                                                                                # the same bank: nothing moves
        w(ASEL=A["SP"], **mv_)
        w(ASEL=A["RES"], FWD_EN=1, TADDR=13, **mv_)                                                                          # (rt_data <- T13, the old bank)
        if not mut.get("tk_bk_nosave"):
            w(ASEL=A["RES"], FWD_EN=1, TADDR=13, RIDX=1, WR_DST=WR["PRIV"], **mv_)                                           # privileged[old] <- SP
        else:
            pad(1)
        call("st_tree")                                                                                                      # T0 = privileged[new]
        pad(3)
        if not mut.get("tk_bk_noload"):
            w(ASEL=A["RT"], TADDR=T0, WR_DST=WR["GPR"], WR_ASEL=0, RCONST=31, **mv_)                                         # SP <- the new bank's slot
        at("tk_bk_r")
        ret()

        # ---- RETIS, every bank change that retis itself does not handle (via tk_hook_rt): R31 <- SP + 8 + q in the OLD bank, the switch, then
        # retis_fin (PSW <- the popped PSW, PC <- the popped PC). T5 / T6 are retis's old / new codes; T2 / T3 survive tk_bksw.
        at("tk_rt")
        w(ASEL=A["RT"], TADDR=4, WR_DST=WR["GPR"], WR_ASEL=0, RCONST=31, **mv_)
        call("tk_bksw")
        jmp("retis_fin")

        # ---- IRQ entry from IS = 0 with EL != 0 (tk_irq, via tk_hook_irq: the bank L(EL)SP -> ISP) and from IS = 1 (tk_irq1, via tk_hook_irq1):
        # PSW.EL <- 0 in the LIVE PSW before irq_core builds the new PSW from it (MAME v60_update_psw_for_exception(1, 0): EL = 0; without tk
        # irq_core keeps EL); the pushed PSW is irq_entry's T8 (the old one).
        at("tk_irq")
        w(ASEL=A["CONST"], RCONST=0x10, WR_DST=WR["TEMP"], TADDR=6, **mv_)                                                    # new: IS 1, EL 0
        pad(3)
        call("tk_bksw")
        at("tk_irq1")
        if not mut.get("tk_irq_noel"):
            w(ASEL=A["CONST"], RCONST=3, **mv_)
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=24, SH_OP=0, RES_SEL=RES["SHIFT"], WR_DST=WR["TEMP"], TADDR=11)
            pad(3)
            w(ASEL=A["PSW"], BSEL=A["RT"], TADDR=11, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["PSW"], ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"], WR_DST=WR["PSW"])                 # PSW.EL <- 0
            pad(3)
        jmp("irq_core")

        # ---- shared subroutines. tk_push: SP <- SP - 4, [SP] <- T14 (irq_core's push; T14 written >= 1 word before the call).
        # tk_stw: [T9] <- MDR (MDR written by the call word), T9 += 4. tk_ldw: MDR <- [T9], T9 += 4; the caller's word after the call may read MDR.
        # Bus rule (v2_regs reads every cycle, also while the pipeline is frozen on the access): the SECOND word after a bus word is in E1 during
        # the stall and its register-file operands would be re-read with the third word's addresses, so it reads no register-file port.
        at("tk_push")
        w(ASEL=A["CONST"], RCONST=4, BSEL=A["SP"], ALU_OP=ALU["SUB"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"])
        w(ASEL=A["RES"], FWD_EN=1, WR_DST=WR["GPR"], WR_ASEL=0, RCONST=31, **mv_)
        p.append(word())
        mdr_from_temp(14)
        pad(2)
        bus(2, 3)
        pad(4)
        ret()
        at("tk_stw")
        w(ASEL=A["RT"], TADDR=9, WR_DST=WR["MAR"], **mv_)
        pad(1)
        bus(2, 3)
        if mut.get("tkstw_retadd"):                   # mutant (ANA2 #3): the pre-fix form, T9 += 4 in the return word (the bus rule)
            ret(ASEL=A["CONST"], RCONST=4, BSEL=A["RT"], TADDR=9, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], **wd_)
        else:
            w(ASEL=A["CONST"], RCONST=4, BSEL=A["RT"], TADDR=9, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
            ret()
        at("tk_ldw")
        w(ASEL=A["RT"], TADDR=9, WR_DST=WR["MAR"], **mv_)
        p.append(word())
        bus(1, 3)
        w(ASEL=A["CONST"], RCONST=4, BSEL=A["RT"], TADDR=9, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
        pad(2)
        ret()

        # ---- CHLVL #level, <data> (4B, two specifiers; slipstrm `chlvl #0, #0` / `chlvl #0, #1` = 4B 80 E0 E0 / E1), MAME opCHLVL /
        # v60_update_psw_for_exception(0, level), the pinned upstream 8'h4b / S_EXC_PUSH1: PSW' = PSW with EL <- level, IE, TE, TP, AE, EM
        # (bits 18, 16, 27, 17, 29) cleared, ASA (31) set, IS unchanged; the bank switch; push the data byte (zero-extended), the exception word
        # ((0x18 + level) << 24) | 8, the old PSW, the return address ipc + 4; PC <- the word at (SBR & ~0xFFF) + 4 * (24 + level). Forms: level #q
        # (0..3; a larger level traps `mode`: MAME fatal, upstream exception 8), data #q or Rn (its low byte, MAME's byte read; upstream pushes the
        # whole register: a documented difference); the register-field format and every other form trap `mode` before any effect. T3 level,
        # T4 data, T5 / T6 the bank codes, T7 return address, T8 old PSW, T10 the exception word, T11 / T12 masks, T13 SBR, T14 the push value.
        at("tkc")
        br(C_F1, "trap_mode", pol=1)
        p.append(word(CONSUME=2))
        operand(MS_B6)
        br(C_QUICK, "tkc_q")
        jmp("trap_mode")
        at("tkc_q")
        w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, CONSUME=1, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=15, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"],
          WR_DST=WR["TEMP"], TADDR=3)                                                                                        # T3 = the level
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=2, SH_OP=6, RES_SEL=RES["SHIFT"])
        pad(2)
        br(C_ZERO, "trap_mode", pol=1)                                                                                       # level > 3
        operand(MS_B5)
        br(C_QUICK, "tkc_q2")
        br(C_REGDIR, "tkc_r2")
        jmp("trap_mode")
        at("tkc_q2")
        w(IMM_LD=1, IMM_OFS=0, IMM_SZ=0, CONSUME=1, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=15, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"],
          WR_DST=WR["TEMP"], TADDR=4)                                                                                        # T4 = the data (#q)
        jmp("tkc_go")
        at("tkc_r2")
        w(RA_SEL=3, ASEL=A["RA"], ALU_OP=ALU["ZEXT"], SIZE_SEL=1, RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=4, CONSUME=1)      # T4 = the register's low byte
        at("tkc_go")
        w(ASEL=A["PC"], BSEL=A["CONST"], RCONST=3 if mut.get("tkc_ret3") else 4, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=7)   # T7 = ipc + 4
        w(ASEL=A["PSW"], WR_DST=WR["TEMP"], TADDR=8, **mv_)                                                                  # T8 = the old PSW
        w(ASEL=A["PSW"], BSEL=A["CONST"], RCONST=24, SH_OP=6, RES_SEL=RES["SHIFT"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=0x13, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=5)   # T5 = the old code
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=0x10, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=3, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, WR_DST=WR["TEMP"], TADDR=6, **mv_)                                                        # T6 = IS << 4 | level
        pad(3)
        call("tk_bksw")
        # PSW' = (PSW & ~0x2B070000) | ((0x80 | level) << 24)
        w(ASEL=A["CONST"], RCONST=21, **mv_)
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, SH_OP=0, RES_SEL=RES["SHIFT"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=8, SH_OP=0, RES_SEL=RES["SHIFT"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=3 if mut.get("tkc_ie") else 7, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=16, SH_OP=0, RES_SEL=RES["SHIFT"], WR_DST=WR["TEMP"], TADDR=11)  # 0x2B070000
        pad(3)
        w(ASEL=A["PSW"], BSEL=A["RT"], TADDR=11, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["PSW"], ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=12)           # T12 = PSW, those bits clear
        w(ASEL=A["CONST"], RCONST=0 if mut.get("tkc_noasa") else 1, **mv_)
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=7, SH_OP=0, RES_SEL=RES["SHIFT"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=3, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=24, SH_OP=0, RES_SEL=RES["SHIFT"], WR_DST=WR["TEMP"], TADDR=11)   # (0x80 | level) << 24
        pad(3)
        w(ASEL=A["RT"], TADDR=12, **mv_)
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=11, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"], WR_DST=WR["PSW"])
        w(ASEL=A["RT"], TADDR=3, BSEL=A["CONST"], RCONST=24, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=0 if mut.get("tkc_code") else 24, SH_OP=0, RES_SEL=RES["SHIFT"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=8, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=10)   # T10 = ((0x18 + level) << 24) | 8
        for t_ in (3 if mut.get("tkc_data") else 4, 10, 8, 7):                                                                # data, exception word, old PSW, return address
            w(ASEL=A["RT"], TADDR=t_, **mv_)
            w(ASEL=A["RES"], FWD_EN=1, WR_DST=WR["TEMP"], TADDR=14, **mv_)
            call("tk_push")
        w(ASEL=A["RP"], RCONST=5, WR_DST=WR["TEMP"], TADDR=13, **mv_)                                                        # T13 = SBR
        w(ASEL=A["RT"], TADDR=3, BSEL=A["CONST"], RCONST=24, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=2, SH_OP=0, RES_SEL=RES["SHIFT"], WR_DST=WR["TEMP"], TADDR=11)   # T11 = 4 * (24 + level)
        pad(1)
        w(ASEL=A["RT"], TADDR=13, BSEL=A["CONST"], RCONST=12, SH_OP=6, RES_SEL=RES["SHIFT"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=12, SH_OP=0, RES_SEL=RES["SHIFT"])                               # SBR & ~0xFFF
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["RT"], TADDR=13 if mut.get("tkc_vec0") else 11, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["MAR"])
        p.append(word())
        bus(1, 3)
        pad(4)
        w(ASEL=A["MDR"], REDIRECT=1, **mv_)                                                                                  # PC <- the level's vector
        pad(3)
        jmp("disp")

        # register loop (STTASK / LDTASK): for T1 = 0 .. last: the mask bit (T2 bit 0) selects body(); T2 >>= 1
        def tk_regloop(lbl, body, last):
            w(ASEL=A["ZERO"], WR_DST=WR["TEMP"], TADDR=1, **mv_)
            pad(3)
            at(f"{lbl}_loop")
            w(ASEL=A["RT"], TADDR=2, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])                       # the mask bit
            body()
            at(f"{lbl}_skip")
            w(ASEL=A["CONST"], RCONST=last, BSEL=A["RT"], TADDR=1, ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"])
            w(ASEL=A["RT"], TADDR=2, BSEL=A["CONST"], RCONST=1, SH_OP=6, RES_SEL=RES["SHIFT"], WR_DST=WR["TEMP"])              # mask >>= 1
            w(ASEL=A["RA"] if mut.get("tkr_asel_ra") else A["ZERO"], TADDR=1, BSEL=A["RT"], ALU_OP=ALU["INC"], RES_SEL=RES["ALU"],
              WR_DST=WR["TEMP"])                      # index += 1. ASEL ZERO: no GPR operand (unused by INC, but the bench's hazard checker, SIMCHECK,
                                                      # flags a GPR read while LDTASK's R[T1] write is pending: a checker false-positive class, harmless
                                                      # in hardware; mutant tkr_asel_ra restores the RA default)
            br(C_ZERO, f"{lbl}_done")
            jmp(f"{lbl}_loop")
            at(f"{lbl}_done")

        # ---- STTASK <mask> (FC / FD, one specifier; slipstrm `sttask #7FFFFFFF` = FC F4 imm32), privileged; MAME opSTTASK, upstream 8'hfc / 8'hfd
        # + S_TASK_ST: PSW.IS <- 1 (the bank switch), ISP <- SP (v60SaveStack); then at TR: TKCW, L0SP..L3SP for SYCW bits 8..11, R0..R30 for mask
        # bits 0..30 (bit 31 ignored), consecutive words. The mask: any word source of src0 (modm = opcode bit 0). T2 mask, T9 address, T10
        # SYCW >> 8, T1 register index.
        at("tks")
        br(C_PRIV, "trap_priv")
        p.append(word(CONSUME=1))                        # opcode; the specifier is byte 0 of the window
        operand(MS_OP0)
        call("src0_b")                                   # T0 = the mask
        pad(3)
        w(ASEL=A["RT"], TADDR=T0, **mv_)
        w(ASEL=A["RES"], FWD_EN=1, WR_DST=WR["TEMP"], TADDR=2, **mv_)                                                        # T2 = the mask
        w(ASEL=A["PSW"], BSEL=A["CONST"], RCONST=24, SH_OP=6, RES_SEL=RES["SHIFT"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=0x13, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=5)
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=0x10, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=6)    # IS <- 1
        pad(3)
        call("tk_bksw")
        w(ASEL=A["CONST"], RCONST=1, **mv_)
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=28, SH_OP=0, RES_SEL=RES["SHIFT"], WR_DST=WR["TEMP"], TADDR=11)
        w(ASEL=A["RP"], RCONST=6, WR_DST=WR["TEMP"], TADDR=9, **mv_)                                                         # T9 = TR
        w(ASEL=A["RP"], RCONST=7, **mv_)
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=8, SH_OP=6, RES_SEL=RES["SHIFT"], WR_DST=WR["TEMP"], TADDR=10)   # T10 = SYCW >> 8
        if not mut.get("tks_nopsw"):
            w(ASEL=A["PSW"], BSEL=A["RT"], TADDR=11, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"], WR_DST=WR["PSW"])                  # PSW.IS <- 1
        else:
            pad(1)
        if not mut.get("tks_noisp"):
            w(ASEL=A["SP"], WR_DST=WR["PRIV"], WR_ASEL=0, RCONST=0, **mv_)                                                   # ISP <- SP (v60SaveStack)
        else:
            pad(1)
        call("tk_stw", ASEL=A["RP"], RCONST=8, WR_DST=WR["MDR"], **mv_, **wd_)                                                # TKCW
        for k_ in range(4):
            w(ASEL=A["RT"], TADDR=10, BSEL=A["CONST"], RCONST=1 << k_, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
            pad(2)
            br(C_ZERO, f"tks_n{k_}")
            if not mut.get("tks_nosycw"):
                call("tk_stw", ASEL=A["RP"], RCONST=1 + k_, WR_DST=WR["MDR"], **mv_, **wd_)                                    # L(k)SP
            at(f"tks_n{k_}")

        def tks_body():
            w(TADDR=1, ASEL=A["RT"], **mv_)                                                                                  # rt_data <- T1
            w(TADDR=1, RIDX=1, ASEL=A["RA"], WR_DST=WR["MDR"], **mv_)                                                        # MDR <- R[T1]
            br(C_ZERO, "tks_skip")
            w(ASEL=A["RT"], TADDR=9, WR_DST=WR["MAR"], **mv_)
            pad(1)
            bus(2, 3)
            w(ASEL=A["CONST"], RCONST=4, BSEL=A["RT"], TADDR=9, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"])
            if not mut.get("tks_nopad"):              # mutant (ANA2 #3): without it the skip word is the second word after the store
                pad(1)                                                                                                       # (the bus rule)
        tk_regloop("tks", tks_body, 31 if mut.get("tks_r31") else 30)
        jmp("disp")

        # ---- LDTASK <mask>, <pointer> (01, two specifiers; slipstrm `ldtask #7FFFFFFF, disp32[PC]` / `ldtask #7FFFFFFF, disp8[R10]`), privileged;
        # MAME opLDTASK, upstream 8'h01 + S_TASK_LD: the pointer is operand 2's VALUE (a word read through the specifier); PSW.IS <- 0 (the bank
        # switch); TR <- the pointer; from it: TKCW, L0SP..L3SP for SYCW bits 8..11, then SP <- L(EL)SP (v60ReloadStack), then R0..R30 for mask
        # bits 0..30. The register-field format traps `mode`. T2 mask, T9 address, T10 SYCW >> 8, T1 register index.
        at("tkl")
        br(C_PRIV, "trap_priv")
        br(C_F1, "trap_mode", pol=1)
        p.append(word(CONSUME=2))
        if mut.get("tkl_memmask"):                       # mutant (CX2 #1): the pre-fix form, a memory-form mask is read as a word
            call("src0")
        else:
            # CX2 #1 (Codex, 2026-12-18): a MEMORY-form mask traps `mode`. MAME opLDTASK decodes operand 1 with ReadAMAddress (op12.hxx), so
            # its mask is the effective ADDRESS, with no data read; upstream marks 8'h01 f12_op1_is_addr (task_mask <= op1, the address).
            # src0 would read the word AT the address (another register set, one more bus read). No analog-family set executes the form
            # (census: slipstrm's six LDTASK sites are all #imm32 masks; JP, radm, radr execute no LDTASK), so the form traps rather than
            # diverging silently. Register masks keep the register's value (upstream; MAME uses the register number: tk.l.reg_mask).
            operand(MS_B6)
            br(C_REGDIR, "tkl_mk")
            br(C_IMM, "trap_mode", pol=1)                # neither a register nor #q / #imm: a memory-form mask
            at("tkl_mk")
            call("src0_b")
        pad(3)
        w(ASEL=A["RT"], TADDR=T0, **mv_)
        w(ASEL=A["RES"], FWD_EN=1, WR_DST=WR["TEMP"], TADDR=2, **mv_)                                                        # T2 = the mask
        call("src1")                                     # T1 = the pointer
        pad(3)
        w(ASEL=A["RT"], TADDR=1, **mv_)
        w(ASEL=A["RES"], FWD_EN=1, WR_DST=WR["TEMP"], TADDR=9, **mv_)                                                        # T9 = the pointer
        if not mut.get("tkl_notr"):
            w(ASEL=A["RES"], FWD_EN=1, WR_DST=WR["PRIV"], WR_ASEL=0, RCONST=6, **mv_)                                        # TR <- the pointer
        w(ASEL=A["PSW"], BSEL=A["CONST"], RCONST=24, SH_OP=6, RES_SEL=RES["SHIFT"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=0x13, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=5)
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=3, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=6)      # IS <- 0
        pad(3)
        call("tk_bksw")
        w(ASEL=A["CONST"], RCONST=1, **mv_)
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=28, SH_OP=0, RES_SEL=RES["SHIFT"], WR_DST=WR["TEMP"], TADDR=11)
        w(ASEL=A["RP"], RCONST=7, **mv_)
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=8, SH_OP=6, RES_SEL=RES["SHIFT"], WR_DST=WR["TEMP"], TADDR=10)   # T10 = SYCW >> 8
        pad(1)
        w(ASEL=A["PSW"], BSEL=A["RT"], TADDR=11, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
        w(ASEL=A["RES"], FWD_EN=1, BSEL=A["PSW"], ALU_OP=ALU["XOR"], RES_SEL=RES["ALU"], WR_DST=WR["PSW"])                     # PSW.IS <- 0
        call("tk_ldw")
        w(ASEL=A["MDR"], WR_DST=WR["PRIV"], WR_ASEL=0, RCONST=8, **mv_)                                                      # TKCW
        for k_ in range(4):
            w(ASEL=A["RT"], TADDR=10, BSEL=A["CONST"], RCONST=1 << k_, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"])
            pad(2)
            br(C_ZERO, f"tkl_n{k_}")
            call("tk_ldw")
            w(ASEL=A["MDR"], WR_DST=WR["PRIV"], WR_ASEL=0, RCONST=1 + k_, **mv_)                                             # L(k)SP
            at(f"tkl_n{k_}")
        if not mut.get("tkl_noreload"):
            w(ASEL=A["RT"], TADDR=6, **mv_)
            w(ASEL=A["RES"], FWD_EN=1, BSEL=A["CONST"], RCONST=1, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], WR_DST=WR["TEMP"], TADDR=T0)   # T0 = 1 + EL
            pad(3)
            call("st_tree")
            pad(3)
            w(ASEL=A["RT"], TADDR=T0, WR_DST=WR["GPR"], WR_ASEL=0, RCONST=31, **mv_)                                         # SP <- L(EL)SP (v60ReloadStack)

        def tkl_body():
            pad(2)
            br(C_ZERO, "tkl_skip")
            call("tk_ldw")
            w(TADDR=1, ASEL=A["RT"], **mv_)                                                                                  # rt_data <- T1
            w(TADDR=1, RIDX=1, ASEL=A["MDR"], WR_DST=WR["GPR"], **mv_)                                                       # R[T1] <- the word
        tk_regloop("tkl", tkl_body, 30)
        jmp("disp")

        for i_, name_ in fix[f0_:]:                      # this block's fix-ups (every address final)
            tgt_ = name_ if isinstance(name_, int) else sym[name_]
            assert tgt_ < 4096 and not (p[i_] >> 8) & 0xFFF
            p[i_] |= tgt_ << 8
        from microasm import FIELDS as F_
        jl_, jw_ = F_["JADDR"]
        assert jl_ == 8
        for h_, t_, m_ in (("tk_hook_rt", "tk_rt", "tk_nohook_rt"), ("tk_hook_irq", "tk_irq", "tk_nohook_irq"), ("tk_hook_irq1", "tk_irq1", "tk_nohook_irq1")):
            if not mut.get(m_):
                p[sym[h_]] = (p[sym[h_]] & ~(((1 << jw_) - 1) << jl_)) | (sym[t_] << jl_)
        ent_ = {}
        for r_ in ("tkc", "tks", "tkl"):                 # without sq: each routine behind an interrupt-check stub (_add_irq_stubs' two words)
            if mut.get("tk_off"):
                ent_[r_] = sym["trap"]
            elif _SQ:
                ent_[r_] = sym[r_]
            else:
                ent_[r_] = len(p)
                p.append(word(NXT=2, CPOL=0, JADDR=sym["irq_entry"], **cond(10)))
                p.append(word(NXT=1, JADDR=sym[r_]))
        dtab[0x4B] = (gfmt(0, 0) << 12) | ent_["tkc"]                                       # CHLVL (byte, byte)
        dtab[0xFC] = dtab[0xFD] = ((gfmt(2, 2) | (1 << 7)) << 12) | ent_["tks"]             # STTASK (a word mask), privileged
        dtab[0x01] = ((gfmt(2, 2) | (1 << 7)) << 12) | ent_["tkl"]                          # LDTASK (word, word), privileged
        if _SQ:
            _sq_cpol_check(p, "after tk")
        assert len(p) <= 4096
    if _FF and not smc_test:                            # U13 ff: the fast forms, after everything (no earlier word moves)
        assert not mut.get("no_compact") and not _NO_COMPACT, "ff: appended after compaction (and packing, when it runs)"
        _add_ff(p, sym, dtab, mut)
    return p, sym, dtab, mtab


FIELDS_CPOL = 7                                         # microasm FIELDS["CPOL"] = (7, 1); checked in _sq_cpol_check


def _sq_cpol_check(p, when):
    """U12 sq: CPOL only on a branch (NXT 2) or a jump (NXT 1, the dispatch-on-exit form); run before and after packing (review r1 #5)"""
    from microasm import FIELDS
    assert FIELDS["CPOL"] == (FIELDS_CPOL, 1)
    g_ = lambda wd, k: (wd >> FIELDS[k][0]) & ((1 << FIELDS[k][1]) - 1)
    bad = [a for a, wd in enumerate(p) if g_(wd, "CPOL") and g_(wd, "NXT") not in (1, 2)]
    assert not bad, f"sq ({when}): CPOL on {len(bad)} word(s) that are neither a branch nor a jump (first {bad[0] if bad else None})"


# U13 (README section 16; appended after compaction and packing): the slots of v2_decode_fx (0 F2 D = 0 register direct, 1 F2 D = 1 register
# direct, 2 F2 D = 1 #q) and the general routine / operation each template is built for (g_gen; C1's fmt carries the operation: fmt[9] = rmw,
# id = {fmt[11], fmt[10], fmt[8]}). The execute fields are g_gen's (gf_exe below = its GF_WO / GF_RMW tables), on registers read directly:
# every covered operation masks its operands to its size (v2_alu) or writes only the size's byte lanes (BE by size), so the raw register
# read gives what g_gen's T0 (= the source zero-extended to size 1) gives when size 1 = size 2. Stage 1: MOV (09 / 1B / 2D), one word per
# form. Stage 2a: ADD / SUB / CMP / AND / OR / XOR (.B / .H / .W; CMP writes nothing), one word per register form and two for #q (the AND 15
# of g_gen's gf_dq, then the operation through the E1 bypass, FWD_EN); MOVZ (0B / 0D / 1D, size 1 < size 2): two words per register form
# (ZEXT at size 1, then PASSA at size 2 through the bypass), one for #q (q < 16 is its own zero extension). Each form ends with a plain jump
# to the dispatch word (which holds until fx_disp_ok). Second words follow the blocks.
FF_KINDS = {"mov": (0, 0, False), "movz": (0, 0, True), "add": (1, 0, False), "sub": (1, 1, False), "cmp": (1, 2, False),
            "and": (1, 3, False), "or": (1, 4, False), "xor": (1, 5, False)}
FF_OPS = {0x09: "mov", 0x1B: "mov", 0x2D: "mov", 0x0B: "movz", 0x0D: "movz", 0x1D: "movz",
          0x80: "add", 0x82: "add", 0x84: "add", 0xA8: "sub", 0xAA: "sub", 0xAC: "sub", 0xB8: "cmp", 0xBA: "cmp", 0xBC: "cmp",
          0xA0: "and", 0xA2: "and", 0xA4: "and", 0x88: "or", 0x8A: "or", 0x8C: "or", 0xB0: "xor", 0xB2: "xor", 0xB4: "xor"}
FF_SLOTS = (0, 1, 2, 3, 4, 5, 6)
# U13 stage 2c (builder group fs, README 16.10): g_i1's execute fields, used by g_i1 itself and by the fs templates (they cannot drift).
# INC / DEC / TEST at size 1 (SIZE_SEL 0); the register form reads and writes mreg in one word; the memory form operates on MDR (TEST: flags
# only; INC / DEC: the result to MDR, then g_i1's pad-2 write at size 1).
GI1_ALU = {"inc": "INC", "dec": "DEC", "test": "PASSA"}


def gi1_reg(k):
    return dict(RA_SEL=3, ASEL=A["RA"], RB_SEL=3, BSEL=A["RB"], ALU_OP=ALU[GI1_ALU[k]], FLAG_UPD=0b1111, SIZE_SEL=0, RES_SEL=RES["ALU"],
                BE_MODE=0, **({} if k == "test" else dict(WR_DST=WR["GPR"], WR_ASEL=3)))


def gi1_mem(k):
    if k == "test":
        return dict(SIZE_SEL=0, BE_MODE=1, ASEL=A["MDR"], ALU_OP=ALU["PASSA"], FLAG_UPD=0b1111, RES_SEL=RES["ALU"])
    return dict(SIZE_SEL=0, BE_MODE=1, BSEL=A["MDR"], ALU_OP=ALU[GI1_ALU[k]], FLAG_UPD=0b1111, RES_SEL=RES["ALU"], WR_DST=WR["MDR"])


GI1_WRITE = dict(BUS_OP=2, BUS_SIZE=0, SIZE_SEL=0)
# Stage 2b (README 16.1): D = 1 memory sources, slots 3 [Rn+], 4 [-Rn], 5 d8[Rn], 6 d16[Rn] (Rn = mreg, latched from the mode byte at the
# dispatch; no mode lookup, so nothing uses DEC_EA / the mode descriptor: the AGU fields, the displacement and the consume count are explicit).
# Words: W1 MAR <- EA (CONSUME = the whole instruction: 3, or 4 / 5 with the displacement at window offset 3, sign-extended), W2 the step
# write-back Rn +/- size 1 ([Rn+] / [-Rn]) or empty, one empty word (the bus word issues >= 2 words after the MAR write, as ea0 + its
# caller), the read (size 1; MDR is zero-extended by v2_bus), 4 empty words (as ea0f's _m1), then the operation on MDR (ASEL MDR; MDR
# zero-extended = g_gen's T0, so MOVZ is the same PASSA at size 2). Layout: W1 at the slot; W2 (calling FF_MID: the empty word, the read and
# the 4 empty words, shared by every memory form) and the end word as a per-(kind, step) continuation, identical ones shared (d8 / d16 share
# one per kind); a call / return costs no cycle (the sequencer selects the next address), so every memory form is 9 words long.
FF_MEM = {3: dict(AGU_BASE=0, AGU_OFF=0, CONSUME=3), 4: dict(AGU_BASE=0, AGU_OFF=0, AGU_STEP=2, CONSUME=3),
          5: dict(AGU_BASE=0, AGU_OFF=1, IMM_LD=1, IMM_OFS=3, IMM_SZ=0, IMM_SX=1, CONSUME=4),
          6: dict(AGU_BASE=0, AGU_OFF=1, IMM_LD=1, IMM_OFS=3, IMM_SZ=1, IMM_SX=1, CONSUME=5)}
FF_MID = [{}, dict(BUS_OP=1, BUS_SIZE=0, SIZE_SEL=0), {}, {}, {}, dict(NXT=4)]      # 2b: shared by every memory form (README 16.3)
_GF_RMW = {0: ("ADD", 0b1111, True), 1: ("SUB", 0b1111, True), 2: ("SUB", 0b1111, False), 3: ("AND", 0b0111, True), 4: ("OR", 0b0111, True), 5: ("XOR", 0b0111, True)}
_GF_WO0 = ("PASSA", 0, True)                 # MOV / MOVZ (g_gen's GF_WO[0]); build() asserts both copies equal g_gen's tables (review r1 #5)


def _ff_template(kind, slot, disp, mut):
    """the words of one fast form: [first word (at the slot), continuation words...]; the continuation follows the blocks (_add_ff)"""
    rmw, i, movz = FF_KINDS[kind]
    if rmw:
        an, fm, wr = _GF_RMW[i]                                                        # = gf_exe("rmw", i)
    else:
        an, fm, wr = _GF_WO0                                                           # = gf_exe("wo", 0)
    ex = dict(ALU_OP=ALU[an], FLAG_UPD=fm, SIZE_SEL=1, RES_SEL=RES["ALU"])
    end = dict(NXT=1, JADDR=disp, BE_MODE=0, **ex)
    dst = 3 if slot == 0 else 1                                                        # slot 0: operand 2 = R[byte 2]; slots 1 / 2: R[fld1]
    if wr:
        end.update(WR_DST=WR["GPR"], WR_ASEL=dst)
    if slot in FF_MEM:
        m = FF_MEM[slot]
        w1 = dict(RA_SEL=3, ASEL=A["RA"], RES_SEL=RES["AGUSTEP"] if m.get("AGU_STEP") else RES["AGU"], WR_DST=WR["MAR"], SIZE_SEL=0, **m)
        w2 = dict(RA_SEL=3, ASEL=A["RA"], AGU_BASE=0, AGU_STEP=1 if slot == 3 else 2, RES_SEL=RES["AGUSTEP"], WR_DST=WR["GPR"], WR_ASEL=3,
                  SIZE_SEL=0, BE_MODE=1) if slot in (3, 4) else {}   # the step size is size 1; the write is the whole register (as ea0's w())
        ws = [w1, dict(w2, NXT=3, JADDR="ff_mid"),                                    # W2 calls the shared read (FF_MID), which returns to the end
              dict(end, ASEL=A["MDR"], **({"RB_SEL": 1, "BSEL": A["RB"]} if rmw else {}))]
    elif slot in (0, 1):
        src = 1 if slot == 0 else 3                                                    # operand 1: R[fld1] (D = 0) / R[byte 2] (D = 1)
        if movz:
            ws = [dict(RA_SEL=src, ASEL=A["RA"], ALU_OP=ALU["ZEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"], CONSUME=3),
                  dict(end, ASEL=A["RES"], FWD_EN=1)]
        else:
            ws = [dict(end, RA_SEL=src, ASEL=A["RA"], CONSUME=3, **({"RB_SEL": dst, "BSEL": A["RB"]} if rmw else {}))]
    else:
        q = dict(IMM_LD=1, IMM_OFS=2, IMM_SZ=0, ASEL=A["IMM"], BSEL=A["CONST"], RCONST=15, ALU_OP=ALU["AND"], RES_SEL=RES["ALU"], CONSUME=3)
        if rmw:
            ws = [q, dict(end, ASEL=A["RES"], FWD_EN=1, RB_SEL=1, BSEL=A["RB"])]
        else:
            ws = [dict(end, **{k: v for k, v in q.items() if k != "RES_SEL"}, SIZE_SEL=1)]   # MOV / MOVZ #q: AND 15 at size 2, written
            ws[0]["ALU_OP"] = ALU["AND"]
    for k, v in (mut.get("ff_field") or {}).get((kind, slot), {}).items():             # TEST-ONLY mutants
        ws[0][k] = v
    return ws


def _add_ff(p, sym, dtab, mut):
    """U13: append one 8-word aligned block per template kind (+ the second words after the blocks) and set {ffm, ffb} in the covered opcodes'
    dispatch entries"""
    for op, kind in FF_OPS.items():
        rmw, i, movz = FF_KINDS[kind]; fmt = dtab[op] >> 12; s1, s2 = fmt & 3, (fmt >> 2) & 3
        idf = ((fmt >> 8) & 1) | (((fmt >> 10) & 1) << 1) | (((fmt >> 11) & 1) << 2)
        assert dtab[op] & 0xFFF == sym["g_gen"] and (fmt >> 9) & 1 == rmw and idf == i and not (fmt >> 4) & 7 and (s1 < s2 if movz else s1 == s2), \
            f"ff: opcode {op:02x} is not g_gen's {kind} (rmw {rmw}, id {i}, sizes {s1} / {s2}, layout 0, one-byte opcode)"
    second = []
    for kind in FF_KINDS:
        if kind not in FF_OPS.values():
            continue
        while len(p) % 8:
            p.append(0)
        blk = len(p) >> 3
        sym[f"ff_{kind}"] = blk << 3
        for s in range(8):
            if s in FF_SLOTS:
                ws = _ff_template(kind, s, sym["disp"], mut)
                if len(ws) > 1:
                    second.append((len(p), ws[1:])); ws[0] = dict(ws[0], NXT=1)
                p.append(word(**ws[0]))
            else:
                p.append(0)
        for op, k in FF_OPS.items():
            if k == kind:
                dtab[op] |= (sum(1 << s for s in FF_SLOTS) << 33) | (blk << 24)
    from microasm import FIELDS
    l, n = FIELDS["JADDR"]
    if any(s in FF_MEM for s in FF_SLOTS):                                            # 2b: the shared read, once: one empty word, the read, 4 empty
        sym["ff_mid"] = len(p)                                                        # words, the last returning to the caller's end word
        p.extend(word(**w) for w in FF_MID)
    seen = {}
    for a, rest in second:                                                            # the continuation words (identical ones shared); the first word jumps there
        rw = tuple(word(**{k: (sym[v] if k == "JADDR" and isinstance(v, str) else v) for k, v in w.items()}) for w in rest)
        if rw not in seen:
            seen[rw] = len(p); p.extend(rw)
        p[a] = (p[a] & ~(((1 << n) - 1) << l)) | (seen[rw] << l)
    if _FS:
        _add_fs(p, sym, dtab, mut)
    if _FF2:
        _add_ff2(p, sym, dtab)
    if _FF3:
        _add_ff3(p, sym, dtab, mut)
    assert len(p) <= 4096


# U15 ff2 (lib/m32; experiments/M32-profile/README.md "ff2"): the U13 method on three general routines, with their own execute words copied
# field for field from the general routine (g_mulg's mulu_tail sequence, g_sha's three passes, g_movs's sign extension), on registers read
# directly and the U13 memory front end (FF_MEM, ff_mid). Slots: 0 F2 D = 0 register direct (op1 = R[fld1], op2 = R[byte 2]), 1 F2 D = 1
# register direct (op1 = R[byte 2], op2 = R[fld1]), 3-6 F2 D = 1 memory sources ([Rn+], [-Rn], d8[Rn], d16[Rn]; op2 = R[fld1]).
# MULU.W (MAME opMULUW): op2 <- low word of op2 * op1 (unsigned); Z S from it, OV = high word != 0, CY unchanged. SHA.W (opSHAW): count = op1's
# low byte (signed), op2 shifted arithmetically; the OV / CY / S Z passes are g_sha's. MOVS.HW (opMOVSHW): R[fld1] <- the halfword source
# sign-extended; flags unchanged. Everything else (other forms, other sizes) stays on the general routine.
FF2_OPS = {0x95: ("mulu", (0, 1)), 0xBD: ("sha", (0, 1)), 0x1C: ("movs", (3, 4, 5, 6))}
FF2_SEL = {0: (1, 3), 1: (3, 1)}                 # slot -> (op1 register select, op2 register select): 1 = R[fld1], 3 = R[byte 2] (mreg)


def _ff2_words(kind, slot, disp, sym):
    """[first word (at the slot), continuation words...]: dicts; JADDR "self+k" = k words after this continuation's start (resolved in _add_ff2)"""
    W = lambda **f: dict({"SIZE_SEL": 2, "BE_MODE": 1}, **f)                          # the w() defaults of build()
    end = lambda **f: dict(f, NXT=1, JADDR=disp)
    if kind == "mulu":                                                                # mulu_tail with R[op1] x R[op2] direct (W: ZEXT is the identity)
        o1, o2 = FF2_SEL[slot]
        return [W(RA_SEL=o1, ASEL=A["RA"], RB_SEL=o2, BSEL=A["RB"], MD_START=1, ALU_OP=ALU["ADD"], RES_SEL=RES["ALU"], CONSUME=3),
                *[{}] * 5,
                dict(NXT=2, CPOL=1, JADDR="self+5", **cond(9)),                       # wait while the multiplier is busy (a self-loop: continuation word 5)
                W(ASEL=A["MDLO"], ALU_OP=ALU["PASSA"], FLAG_UPD=0b0111, RES_SEL=RES["ALU"], WR_DST=WR["GPR"], WR_ASEL=o2, SIZE_SEL=1, BE_MODE=0),
                W(ASEL=A["MDHI"], ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"]),
                {}, {},
                dict(NXT=2, JADDR=disp, **cond(C_ZERO)),                               # high word zero: OV stays 0
                end(**W(ASEL=A["PSW"], BSEL=A["CONST"], RCONST=4, ALU_OP=ALU["OR"], RES_SEL=RES["ALU"], WR_DST=WR["PSW"]))]   # OV <- 1
    if kind == "sha":                                                                 # g_sha: OV from count - 1, CY from count, S Z from the size pass
        cnt, val = FF2_SEL[slot]
        return [W(RB_SEL=cnt, BSEL=A["RB"], ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"], CONSUME=3),
                W(RA_SEL=val, ASEL=A["RA"], BSEL=A["RES"], FWD_EN=1, SH_OP=1, RES_SEL=RES["SHIFT"], FLAG_UPD=0b0100, SIZE_SEL=1),
                W(RA_SEL=val, ASEL=A["RA"], RB_SEL=cnt, BSEL=A["RB"], SH_OP=1, RES_SEL=RES["SHIFT"], FLAG_UPD=0b1000, SIZE_SEL=1),
                end(**W(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], FLAG_UPD=0b0011, SIZE_SEL=1, WR_DST=WR["GPR"], WR_ASEL=val,
                        BE_MODE=0))]
    assert kind == "movs" and slot in FF_MEM                                           # the U13 memory front end, then g_movs's SEXT at size 1, all lanes
    m = FF_MEM[slot]
    w1 = dict(RA_SEL=3, ASEL=A["RA"], RES_SEL=RES["AGUSTEP"] if m.get("AGU_STEP") else RES["AGU"], WR_DST=WR["MAR"], SIZE_SEL=0, **m)
    w2 = dict(RA_SEL=3, ASEL=A["RA"], AGU_BASE=0, AGU_STEP=1 if slot == 3 else 2, RES_SEL=RES["AGUSTEP"], WR_DST=WR["GPR"], WR_ASEL=3,
              SIZE_SEL=0, BE_MODE=1) if slot in (3, 4) else {}
    return [w1, dict(w2, NXT=3, JADDR=sym["ff_mid"]),
            end(ASEL=A["MDR"], ALU_OP=ALU["SEXT"], SIZE_SEL=0, RES_SEL=RES["ALU"], BE_MODE=1, WR_DST=WR["GPR"], WR_ASEL=1)]


def _ff2_sha_g(sym, disp):
    """BD's general entry: g_sha's prefix (consume, F1 / D = 0 to the sh group's paths, the specifier lookup), #q and non-immediate counts to
    g_sha's sha_count; the full immediate (F4 + imm8, the count's size 1 = byte) read directly and g_sha's three passes."""
    from microasm import FIELDS
    W = lambda **f: dict({"SIZE_SEL": 2, "BE_MODE": 1}, **f)
    br_ = lambda c, t, pol=0: dict(NXT=2, CPOL=pol, JADDR=t, **cond(c))
    return [dict(CONSUME=2), br_(C_F1, sym["sg_f1"]), br_(C_D, sym["sg_d0"], pol=1),
            dict(NXT=2, CPOL=1, JADDR="self+3", IMM_OFS=0, MODM_SEL=MS_B6, **cond(C_READY)),      # operand(MS_B6): poll, then the stub call
            dict(NXT=3, JADDR=sym[f"mstub{MS_B6}"], IMM_OFS=0, MODM_SEL=MS_B6),
            br_(C_QUICK, sym["sha_count"]), br_(C_IMM, sym["sha_count"], pol=1),
            W(IMM_LD=1, IMM_OFS=1, IMM_SZ=0, IMM_SX=1, BSEL=A["IMM"], ALU_OP=ALU["DEC"], RES_SEL=RES["ALU"], CONSUME=2),
            W(RA_SEL=1, ASEL=A["RA"], BSEL=A["RES"], FWD_EN=1, SH_OP=1, RES_SEL=RES["SHIFT"], FLAG_UPD=0b0100, SIZE_SEL=1),
            W(RA_SEL=1, ASEL=A["RA"], BSEL=A["IMM"], SH_OP=1, RES_SEL=RES["SHIFT"], FLAG_UPD=0b1000, SIZE_SEL=1),
            dict(W(ASEL=A["RES"], FWD_EN=1, ALU_OP=ALU["PASSA"], RES_SEL=RES["ALU"], FLAG_UPD=0b0011, SIZE_SEL=1, WR_DST=WR["GPR"], WR_ASEL=1, BE_MODE=0),
                 NXT=1, JADDR=disp)]


def _add_ff2(p, sym, dtab):
    """U15 ff2: one 8-word aligned block per opcode, the continuations after the blocks, then ff2_sha_g; {ffm, ffb} in the three dispatch entries
    and BD's uaddr -> ff2_sha_g (its fmt unchanged)."""
    from microasm import FIELDS
    want = {0x95: ("g_mulg", 2 | (2 << 2)), 0xBD: ("g_sha", 0 | (2 << 2)), 0x1C: ("g_movs", 1 | (2 << 2))}   # routine, sizes {size2, size1}
    for op, (lab, sz) in want.items():
        assert dtab[op] >> 24 == 0 and dtab[op] & 0xFFF == sym[lab] and (dtab[op] >> 12) & 0xF == sz, \
            f"ff2: dispatch entry {op:02x} is not {lab} at sizes {sz:x} without fast forms ({dtab[op]:x})"
    disp = sym["disp"]
    cont = []
    for op, (kind, slots) in FF2_OPS.items():
        while len(p) % 8:
            p.append(0)
        blk = len(p) >> 3; sym[f"ff2_{kind}"] = blk << 3
        for s_ in range(8):
            if s_ in slots:
                ws = _ff2_words(kind, s_, disp, sym)
                cont.append((len(p), ws[1:])); p.append(word(**dict(ws[0], NXT=1)))
            else:
                p.append(0)
        dtab[op] |= (sum(1 << s_ for s_ in slots) << 33) | (blk << 24)
    l, n = FIELDS["JADDR"]
    res = lambda w_, base: word(**{k: (base + int(v[5:]) if k == "JADDR" and isinstance(v, str) else v) for k, v in w_.items()})
    seen = {}
    for a, rest in cont:                                                              # continuations (identical ones shared); the first word jumps there
        key = repr(rest)
        if key not in seen:
            seen[key] = len(p); base = len(p)
            p.extend(res(w_, base) for w_ in rest)                                     # "self+k" = the continuation's start + k
        p[a] = (p[a] & ~(((1 << n) - 1) << l)) | (seen[key] << l)
    sym["ff2_sha_g"] = len(p)
    base = len(p); p.extend(res(w_, base) for w_ in _ff2_sha_g(sym, disp))
    dtab[0xBD] = (dtab[0xBD] & ~0xFFF) | sym["ff2_sha_g"]


# U16 ff3 (lib/m32; experiments/M32-profile/README.md "ff3"): MOV.B / .H / .W register -> memory (F2 D = 0, operand 2 = the specifier), on the
# ST decoder (m32_derive.py DEC: dispatch bit 40 = ffst; the store classes [Rn] 2, [Rn+] 3, [-Rn] 4, d8[Rn] 5, d16[Rn] 6 address the block
# AFTER ffb's, {ffb[8:1], 1, slot}). The MOV opcodes' U13 block is copied word for word to an even block (its continuations are absolute
# jumps, so the copy is the same code), ffb moves there, and the store forms fill the next block. Words (g_gen's F2 D = 0 path: ea1 = MAR,
# then gf_tree's MOV leaf MDR <- T0 with PASSA at size 2 and no flags, gf_wo_wr: 2 empty words, the write at size 2, jump disp):
#   W1 (slot)  MAR <- EA (U13 FF_MEM's first word; [Rn] = FF_MEM 3 without the step, as fs's FS_MEM 0), CONSUME = the whole instruction
#   W2         MDR <- R[fld1] (PASSA, size 2, no flags): operand 1 read BEFORE the step write-back (MOV Rn, [Rn+] / [-Rn] stores the old Rn)
#   W3         the step write-back Rn +/- size ([Rn+] / [-Rn], FF_MEM's W2 at size 2) or empty
#   W4         empty
#   W5         the write (BUS_OP 2, BUS_SIZE 0, size 2), jump disp
# MAR is written 4 words and MDR 3 words before the write word, as on the general path (MDR write, pad 2, write).
FF3_OPS = (0x09, 0x1B, 0x2D)
FF3_SLOTS = (2, 3, 4, 5, 6)


def _ff3_words(slot, disp):
    m = dict(FF_MEM[3], CONSUME=3) if slot == 2 else FF_MEM[slot]
    w1 = dict(RA_SEL=3, ASEL=A["RA"], RES_SEL=RES["AGUSTEP"] if m.get("AGU_STEP") else RES["AGU"], WR_DST=WR["MAR"], SIZE_SEL=1, **m)
    w2 = dict(RA_SEL=1, ASEL=A["RA"], ALU_OP=ALU["PASSA"], FLAG_UPD=0, SIZE_SEL=1, RES_SEL=RES["ALU"], WR_DST=WR["MDR"])
    w3 = dict(RA_SEL=3, ASEL=A["RA"], AGU_BASE=0, AGU_STEP=1 if slot == 3 else 2, RES_SEL=RES["AGUSTEP"], WR_DST=WR["GPR"], WR_ASEL=3,
              SIZE_SEL=1, BE_MODE=1) if slot in (3, 4) else {}
    return [w1, w2, w3, {}, dict(NXT=1, JADDR=disp, BUS_OP=2, BUS_SIZE=0, SIZE_SEL=1)]


def _add_ff3(p, sym, dtab, mut):
    """U16: copy ff_mov's block to an even block, the store forms into the next one, their continuations (identical ones shared), and
    {ffst, ffb} in the MOV opcodes' dispatch entries"""
    from microasm import FIELDS
    blk0 = sym["ff_mov"] >> 3
    for op in FF3_OPS:
        fmt = dtab[op] >> 12
        assert (dtab[op] >> 24) & 0x1FF == blk0 and not dtab[op] >> 40 and dtab[op] & 0xFFF == sym["g_gen"] and fmt & 3 == (fmt >> 2) & 3 \
            and not (fmt >> 4) & 7 and not (fmt >> 9) & 1 and not (fmt >> 10) & 1, f"ff3: opcode {op:02x} is not U13's MOV (g_gen, sizes equal, layout 0)"
    while len(p) % 16:
        p.append(0)
    blk = len(p) >> 3
    sym["ff3_mov"] = blk << 3; sym["ff3_st"] = (blk + 1) << 3
    p.extend(p[blk0 << 3:(blk0 << 3) + 8])                                            # the U13 MOV block, word for word
    l, n = FIELDS["JADDR"]
    cont = []
    for s_ in range(8):
        if s_ in FF3_SLOTS:
            ws = _ff3_words(s_, sym["disp"])
            for k, v in (mut.get("ff3_field") or {}).get(s_, {}).items():           # TEST-ONLY mutants
                ws[0][k] = v
            cont.append((len(p), ws[1:])); p.append(word(**dict(ws[0], NXT=1)))
        else:
            p.append(0)
    seen = {}
    for a, rest in cont:
        rw = tuple(word(**w_) for w_ in rest)
        if rw not in seen:
            seen[rw] = len(p); p.extend(rw)
        p[a] = (p[a] & ~(((1 << n) - 1) << l)) | (seen[rw] << l)
    for op in FF3_OPS:
        dtab[op] = (dtab[op] & ~(0x1FF << 24)) | (blk << 24) | (1 << 40)


# U13 stage 2c (builder group fs, README 16.10): INC (D8-DD), DEC (D0-D5), TEST (F0-F5) = g_i1, key 1 of v2_decode_fx (mode byte = byte 1,
# modm = opcode bit 0). Slots: 0 [Rn] (modm 0), 1 Rn (modm 1), 3 [Rn+] / 4 [-Rn] (modm 1), 5 d8[Rn] / 6 d16[Rn] (modm 0); 2 never.
FS_OPS = {**{0xD0 + i: "dec" for i in range(6)}, **{0xD8 + i: "inc" for i in range(6)}, **{0xF0 + i: "test" for i in range(6)}}
FS_FMT = {"inc": 0, "dec": 1 << 8, "test": 1 << 10}                                 # g_i1's operation bits (fmt[8] DEC, fmt[10] TEST)
FS_SLOTS = {0: (0, 5, 6), 1: (1, 3, 4)}                                              # by modm (opcode bit 0): the classes key 1 can produce
FS_MEM = {0: dict(AGU_BASE=0, AGU_OFF=0, CONSUME=2), 3: dict(AGU_BASE=0, AGU_OFF=0, CONSUME=2), 4: dict(AGU_BASE=0, AGU_OFF=0, AGU_STEP=2, CONSUME=2),
          5: dict(AGU_BASE=0, AGU_OFF=1, IMM_LD=1, IMM_OFS=2, IMM_SZ=0, IMM_SX=1, CONSUME=3),
          6: dict(AGU_BASE=0, AGU_OFF=1, IMM_LD=1, IMM_OFS=2, IMM_SZ=1, IMM_SX=1, CONSUME=4)}


def _fs_template(kind, slot, disp):
    """the words of one fs form: [slot word, continuation words...] (JADDR as a symbol name or an address)"""
    if slot == 1:
        return [dict(NXT=1, JADDR=disp, CONSUME=2, **gi1_reg(kind))]
    m = FS_MEM[slot]
    w1 = dict(RA_SEL=3, ASEL=A["RA"], RES_SEL=RES["AGUSTEP"] if m.get("AGU_STEP") else RES["AGU"], WR_DST=WR["MAR"], SIZE_SEL=0, **m)
    w2 = dict(RA_SEL=3, ASEL=A["RA"], AGU_BASE=0, AGU_STEP=1 if slot == 3 else 2, RES_SEL=RES["AGUSTEP"], WR_DST=WR["GPR"], WR_ASEL=3,
              SIZE_SEL=0, BE_MODE=1) if slot in (3, 4) else {}                       # the step write-back: size 1, the whole register (as 2b)
    end = dict(NXT=1, JADDR=disp if kind == "test" else "fs_wb", **gi1_mem(kind))
    return [w1, dict(w2, NXT=3, JADDR="ff_mid"), end]


def _add_fs(p, sym, dtab, mut):
    """U13 2c: one 8-word block per operation, the continuations (identical ones shared) and the shared write tail fs_wb; {ffm, ffb} in
    the dispatch entries of the g_i1 opcodes (modm 1 opcodes: slots 1 / 3 / 4; modm 0: 0 / 5 / 6)"""
    from microasm import FIELDS
    for op, kind in FS_OPS.items():
        fmt = dtab[op] >> 12
        assert dtab[op] >> 24 == 0 and dtab[op] & 0xFFF == sym["g_i1"] and fmt & ~3 == FS_FMT[kind] and fmt & 3 == (op & 7) >> 1, \
            f"fs: opcode {op:02x} is not g_i1's {kind} (size {(op & 7) >> 1}, layout 0, one-byte opcode)"
    assert "ff_mid" in sym, "fs needs ff's shared read (ff_mid)"
    l, n = FIELDS["JADDR"]
    second = []
    for kind in ("inc", "dec", "test"):
        while len(p) % 8:
            p.append(0)
        blk = len(p) >> 3
        sym[f"fs_{kind}"] = blk << 3
        for s in range(8):
            if s in FS_SLOTS[0] + FS_SLOTS[1]:
                ws = _fs_template(kind, s, sym["disp"])
                for k_, v_ in (mut.get("fs_field") or {}).get((kind, s), {}).items():   # TEST-ONLY mutants
                    ws[0][k_] = v_
                if len(ws) > 1:
                    second.append((len(p), ws[1:])); ws[0] = dict(ws[0], NXT=1)
                p.append(word(**ws[0]))
            else:
                p.append(0)
        for op, k in FS_OPS.items():
            if k == kind:
                dtab[op] |= (sum(1 << s for s in FS_SLOTS[op & 1]) << 33) | (blk << 24)
    sym["fs_wb"] = len(p)                                                             # g_i1's write sequence: 2 empty words, the write, jump disp
    p.extend([word(), word(), word(NXT=1, JADDR=sym["disp"], **GI1_WRITE)])
    seen = {}
    for a, rest in second:
        rw = tuple(word(**{k: (sym[v] if k == "JADDR" and isinstance(v, str) else v) for k, v in w.items()}) for w in rest)
        if rw not in seen:
            seen[rw] = len(p); p.extend(rw)
        p[a] = (p[a] & ~(((1 << n) - 1) << l)) | (seen[rw] << l)


def _add_irq_stubs(p, sym, dtab):
    """The interrupt-check stubs: for every distinct dispatch target (except trap), two words (check the interrupt line, then jump
    to the routine); every dispatch entry is redirected to its target's stub. CC-1 (2026-11-24): called AFTER compaction when the
    build compacts (the stubs are then generated from the renumbered tables, at the same final positions: appended after the kept
    words, in the same order), so the 4,096-word limit of the 12-bit addresses applies to the code alone, not to code + stubs.
    Tools that need the uncompacted layout (no compaction) still get them at the old point."""
    stub = {}
    NEWOPS = [0x19, 0x3B, 0xB5, 0xBD, 0x2B, 0x81, 0x83, 0xA1, 0xA3, 0x50, 0x94, 0x43, 0xBB, 0xE9, 0xEF, 0xE7, 0xB1, 0x51, 0xE6] + ([0x5B] if _BS else []) + ([0x59] if _DC else []) + ([0x5D] if _BF else []) + ([0x86, 0x96] if _MX else []) + ([0x3F] if _MD else [])   # bs: its stub last, as every new stub
    for op in [o for o in range(256) if o not in NEWOPS] + NEWOPS:      # R-post2 / 3: the new stubs are allocated last, so no existing stub moves relative to the others
        ua = dtab[op] & 0xFFF
        if ua == sym["trap"]:
            continue
        if ua not in stub:
            stub[ua] = len(p)
            p.append(word(NXT=2, CPOL=0, JADDR=sym["irq_entry"], **cond(10)))
            p.append(word(NXT=1, JADDR=ua))
        dtab[op] = (dtab[op] & ~0xFFF) | stub[ua]


LAST_COMPACTION = {}
WIDE = {}                   # A3: word index -> pre-compaction jump target above 4,095 (resolved by compact())
WIDE_LABELS = ("dsr", "fxk", "ea0f", "movcu_fu", "dcx", "bfx", "bix", "sbx", "mlx", "mlux", "jrx", "tk_hook", "m32_")      # A3: the only labels allowed above 4,095 before compaction (branch-only: DIVX Rs, Rn; lib/fx: SKPCD.H, only with the fx group)


def compact(p, sym, dtab, mtab):
    """B3 control-store reclamation: delete every word that is unreachable by control-flow analysis of THIS configuration's microcode and tables.
    Roots: the reset entry (address 0), `disp`, `irq_entry`, every dispatch-table and mode-table uaddr. Edges: fall-through (NXT 0, 5, 6), jump (1),
    conditional / call (2, 3: the target and the next word; a callee returns to the word after its call). Kept words keep their order; every JADDR,
    symbol and table uaddr is renumbered; deleted labels vanish from `sym`. Asserts: nothing kept refers to a deleted word. b3_reach.py runs the same
    analysis over all 8 configurations; code that is reachable in any configuration is never deleted from that configuration."""
    from microasm import FIELDS
    f = lambda wd, k: (wd >> FIELDS[k][0]) & ((1 << FIELDS[k][1]) - 1)
    N = len(p)
    roots = [0, sym["reset"], sym["disp"]] + ([sym["irq_entry"]] if "irq_entry" in sym else []) + [v & 0xFFF for v in dtab.values()] + [v & 0xFFF for v in mtab.values()]
    seen, work = set(), list(roots)
    while work:
        a = work.pop()
        if a in seen or a >= N:
            continue
        seen.add(a)
        n = f(p[a], "NXT"); j = WIDE.get(a, f(p[a], "JADDR"))
        if n == 5 and _SQ and j:
            work.append(j)                              # U12 sq: the dispatch word's interrupt target
        if n in (0, 5, 6):
            work.append(a + 1)
        elif n == 1:
            work.append(j)
        elif n in (2, 3):
            work += [j, a + 1]
    keep = sorted(seen)
    new = {old: i for i, old in enumerate(keep)}
    jlsb, jw = FIELDS["JADDR"]
    q = []
    for old in keep:
        wd = p[old]
        if f(wd, "NXT") in (1, 2, 3) or (_SQ and f(wd, "NXT") == 5 and f(wd, "JADDR")):   # U12 sq: + the dispatch word's interrupt target
            j_ = WIDE.get(old, f(wd, "JADDR"))
            assert j_ in new, f"word {old} jumps to deleted word {j_}"
            assert new[j_] < 4096, f"word {old}: target {new[j_]} after compaction"
            wd = (wd & ~(((1 << jw) - 1) << jlsb)) | (new[j_] << jlsb)
        else:
            assert old not in WIDE, f"word {old}: a wide target on a word that does not jump"
        q.append(wd)
    deleted = sorted((k for k, v in sym.items() if v not in new), key=lambda k: sym[k])
    nsym = {k: new[v] for k, v in sym.items() if v in new}
    for t in (dtab, mtab):
        for k in list(t):
            ua = t[k] & 0xFFF
            assert ua in new, f"table entry {k} targets deleted word {ua}"
            t[k] = (t[k] & ~0xFFF) | new[ua]
    # label spans of the deleted words, for the record
    starts = sorted(sym.items(), key=lambda kv: kv[1])
    span = {}
    for i, (k, v) in enumerate(starts):
        end = starts[i + 1][1] if i + 1 < len(starts) else N
        d = sum(1 for a in range(v, end) if a not in seen)
        if d:
            span[k] = d
    LAST_COMPACTION.clear()
    LAST_COMPACTION.update(words_before=N, words_after=len(q), reachable=len(seen), deleted_words=N - len(q), deleted_label_spans=span, deleted_labels=deleted)
    for k in deleted:
        assert k not in nsym
    assert len(q) <= 4096 and all(v < 4096 for v in nsym.values()), f"{len(q)} words after compaction"
    WIDE.clear()
    p[:] = q
    sym.clear(); sym.update(nsym)


BUS_RULE_OK = {("bix_li", 9, "RT")}   # (label, offset of the second word, port): reviewed exceptions (see the bix_li comment)


def _bus_rule_check(p, sym, mtab=None, agu_ports=True, ridx_src=True, opt_ports=True):
    """ANA2 #3 (2026-12-18): the BUS RULE, a static check of the final image that adds no word and changes nothing. While a bus access
    stalls the pipeline the SECOND word executed after the bus word sits in E1, and v2_regs keeps reading every cycle with the addresses of
    the word in E0 (the THIRD), so the second word's register-file operands (ports RA / RB / RP / RT, by ASEL / BSEL or the RT AGU base)
    would be the third word's. Flagged: a second word whose operands matter (it writes a register, PSW, flags, MAR or the multiplier,
    redirects, feeds the next word's forward or a branch three words later) and a port it selects has another address in a possible third
    word. Paths: sequential, jumps, both branch arms, calls (into the routine), returns (to the word after every call site whose routine
    reaches that return). A dispatch / mode dispatch ends a path (the next instruction's first words: not resolved); a return / dispatch
    word as the second word counts by its own effects only. Found by group tk's STTASK (stale stores: tk run 1, `$A/mc_tk/res1.out`).
    lib/m32 (cross-review items, coordinator 2026-12-18): ported from lib/ana after its Codex CX2 #3 fix (the AGU index / base ports) and
    CX2 r2 #10 (lib/ana 5b6bf5f7: an RIDX index judged by the TADDR that supplies it), unchanged but for BUS_RULE_OK; the m32 image is
    byte-identical with the check (it adds no word)."""
    from microasm import FIELDS
    g = lambda w, k: (w >> FIELDS[k][0]) & ((1 << FIELDS[k][1]) - 1)
    n = len(p)
    calls = [(i, g(p[i], "JADDR")) for i in range(n) if g(p[i], "NXT") == 3]
    def rets_of(t):                                   # the return words reached from a call target (nested calls return to their next word)
        seen, todo, r = set(), [t], set()
        while todo:
            i = todo.pop()
            if i in seen or i >= n:
                continue
            seen.add(i); k = g(p[i], "NXT")
            if k == 4: r.add(i)
            elif k == 0: todo.append(i + 1)
            elif k == 1: todo.append(g(p[i], "JADDR"))
            elif k == 2: todo += [i + 1, g(p[i], "JADDR")]
            elif k == 3: todo.append(i + 1)
        return r
    back = {}
    for c, t in calls:
        for r in rets_of(t):
            back.setdefault(r, set()).add(c + 1)
    def succ(i):
        k = g(p[i], "NXT")
        if k == 4:
            return sorted(back.get(i, ())) or None
        return {0: [i + 1], 1: [g(p[i], "JADDR")], 2: [i + 1, g(p[i], "JADDR")], 3: [g(p[i], "JADDR")]}.get(k)
    # CX2 r2 #10 (Codex, 2026-12-18): an RIDX word's RA / RB address is rt_data[4:0], and rt_data is a SYNCHRONOUS read with the address
    # presented one cycle earlier: in normal flow the PRECEDING word's TADDR (the word before it in E0), during a stall the waiting third
    # word's own TADDR (it sits in E0 for every stalled cycle). So addr() takes the word whose TADDR supplies the index (tsrc): the second
    # word is judged with its predecessor's TADDR, the third with its own. The mux ignores RA_SEL / RB_SEL / RCONST under RIDX.
    def addr(w, q, tsrc=None):
        if q in ("RA", "RB"):
            if g(w, "RIDX"):
                return ("idx", g(tsrc if (ridx_src and tsrc is not None) else w, "TADDR"))
            return (g(w, q + "_SEL"), g(w, "RCONST") if g(w, q + "_SEL") == 0 else None)
        return g(w, "RCONST") if q == "RP" else g(w, "TADDR")
    # CX2 #3 (Codex, 2026-12-18): the AGU reads two register-file ports of its own, besides the operand muxes: the base T (opt <= rt_data,
    # AGU_BASE 6) and the INDEX (opi <= rb_data, v2_core_fx.sv `opi <= rb_data`, used when AGU_IDX is set). A DEC_EA word takes base,
    # index and step from the latched mode descriptor instead (agu_base / agu_idx = ea_desc[8:6] / ea_desc[5]), so it depends on RT / RB
    # whenever any mode-table descriptor selects base 6 / indexing (mt_rt / mt_rb, from the image's own mode table).
    descs = None if mtab is None else [mtab[i] >> 12 for i in range(512)]
    mt_rt = descs is None or any((d >> 6) & 7 == 6 for d in descs)
    mt_rb = descs is None or any((d >> 5) & 1 for d in descs)
    def ports(w):
        a, b = g(w, "ASEL"), g(w, "BSEL")
        dec = g(w, "DEC_EA")
        r = [q for q, k in (("RA", A["RA"]), ("RB", A["RB"]), ("RP", A["RP"]), ("RT", A["RT"])) if k in (a, b)]
        if "RT" not in r and (g(w, "AGU_BASE") == 6 or (dec and mt_rt and agu_ports)):
            r.append("RT")
        if "RB" not in r and (g(w, "AGU_IDX") or (dec and mt_rb)) and agu_ports:
            r.append("RB")
        # Codex CX1 r2 #11 (lib/m32 7b6db6f9, ported verbatim to lib/ana): opt (<= rt_data, the RT port) is also the bit-field unit's LENGTH
        # (opt[4:0] + 1), read in E2 whatever ASEL / BSEL select: so a word whose result is length-dependent (RES_SEL 7 inserted, 8 extracted,
        # 9 mask; 10 first-set and 11 byte offset do not use it) depends on RT. opt is also v2_muldiv's hi_in (the high dividend word of a
        # WIDE divide); Codex CX7 r1 #5: the core drives is_div = (ALU_OP == 2) and wide = (ALU_OP == 3) (v2_core_fx.sv, v2_muldiv md), so
        # an MD_START word with ALU_OP 3 is wide but not a divide, and the divider samples hi_in only on a divide start: that input is
        # currently UNREACHABLE (the shipped wide divides run in microcode). The MD_START + ALU_OP 3 term is kept as a conservative guard,
        # for a future hardware wide divide. (opt_ports=False: the pre-#11 rule, for busrule_neg.py only.)
        if opt_ports and "RT" not in r and (g(w, "RES_SEL") in (7, 8, 9) or (g(w, "MD_START") and g(w, "ALU_OP") == 3)):
            r.append("RT")
        return r
    def matters(i):
        w = p[i]
        if any(g(w, k) for k in ("WR_DST", "FLAG_UPD", "MAR_LD", "MD_START", "REDIRECT")):
            return True
        if g(w, "NXT") in (4, 5, 6, 7):
            return False
        for j in succ(i) or []:
            if g(p[j], "FWD_EN"):
                return True
            for k in succ(j) or []:
                if any(g(p[m], "NXT") == 2 for m in (succ(k) or [])):
                    return True
        return False
    def step(i, st):                                  # path-sensitive successors: (word, return stack); an empty stack returns to every caller
        k = g(p[i], "NXT")
        if k == 3:
            return [(g(p[i], "JADDR"), st + (i + 1,))]
        if k == 4:
            return [(st[-1], st[:-1])] if st else [(r, ()) for r in sorted(back.get(i, ()))]
        return [(j, st) for j in (succ(i) or [])]
    lab = sorted((v, k) for k, v in sym.items())
    bad = set()
    for i in range(n):
        if not g(p[i], "BUS_OP"):
            continue
        for w1, s1 in step(i, ()):
            for w2, s2 in step(w1, s1):
                pr = ports(p[w2]) if w2 < n else []
                if not pr or not matters(w2):
                    continue
                s3 = [w for w, _ in step(w2, s2)] if g(p[w2], "NXT") not in (5, 6, 7) else None
                for w3 in (s3 if s3 else [None]):
                    for q in pr:
                        if w3 is None or addr(p[w3], q, p[w3]) != addr(p[w2], q, p[w1]):
                            ok = any(l in sym and w2 - sym[l] == o and q == qq for l, o, qq in BUS_RULE_OK)
                            if not ok:
                                b0 = max((x for x in lab if x[0] <= w2), default=(0, "?"))
                                bad.add(f"bus word {i} -> second word {w2} ({b0[1]}+{w2 - b0[0]}) port {q} -> third word {w3}")
    assert not bad, "bus rule (_bus_rule_check): " + "; ".join(sorted(bad)[:6])


def main():
    global _PACK
    for a_ in sys.argv[2:]:
        if a_.startswith("--mc-pack="):
            _PACK = a_.split("=", 1)[1]
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    self_check()
    p, sym, dtab, mtab = build("--smc-test" in sys.argv, "--smc-merged" in sys.argv, "--reset-native" in sys.argv)
    if "--smc-test" not in sys.argv:
        _bus_rule_check(p, sym, mtab)
    write_hex(out / "m1_cstore.hex", p, (CW_W + 3) // 4)
    write_hex(out / "m1_dispatch.hex", [dtab[i] for i in range(256)], 11 if _FF3 else 10 if _FF else 6)   # U13 ff: 40-bit entries; ff3: 41
    write_hex(out / "m1_mode.hex", [mtab[i] for i in range(512)], 6)
    (out / "m1_symbols.txt").write_text("".join(f"{k}={v}\n" for k, v in sym.items()))
    print(f"m1.1 microcode: {len(p)} words" + (f" (packed: {_PACK})" if _PACK else ""))


if __name__ == "__main__":
    main()
