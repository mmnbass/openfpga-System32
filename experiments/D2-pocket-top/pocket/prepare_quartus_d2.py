#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Assemble the Quartus project for the D2 Pocket top (GA2 first pixels). It does NOT run Quartus: building needs approval.
Pattern of experiments/HW-cpu-test/pocket/prepare_quartus.py (HW-001, whose core ran on the Pocket).

  gen_d2.py <fresh-gen-dir> --template <core-template>/src/fpga --config fit
  prepare_quartus_d2.py <gen-dir> <fresh-out-dir> --template <core-template>/src/fpga [--mc-ref HEAD] [--seed N] [--microcode-pin FILE]
  d2_project_check.py <out-dir> --template <core-template>/src/fpga        # static check, then
  d2_project_check.py <out-dir> --template ... --selftest                   # negative controls (tampered copies)

<gen-dir> is gen_d2.py's output for --config fit or --config sp (GA2Play2: fit + the SP sprite path; same QSF / SDC / PLL / I/O,
only the compiled source list differs; the s2 configuration cannot fit: README) or --config spid (SpidPlay1: sp with the Spider-Man
top and upstream s32_io.sv, experiments/SM1-spidman) or --config univ (U1b: sp with the universal top / core, experiments/U1-universal;
its core SDC = the base SDC + the univ-only fragment) or --config au (exp/audio1: sp + sound; the same
QSF; its core/core_constraints.sdc = pocket/d2_core_constraints.sdc byte for byte FOLLOWED by pocket/d2_au_constraints.sdc, and
run.json additionally records sdc_au_append_sha256) or --config au3 (exp/audio3, GA2Audio3: au with the Z80 sound ROM in PSRAM
chip 1; the same QSF; core/core_constraints.sdc = the base SDC + pocket/d2_au_constraints.sdc + pocket/d2_au3_constraints.sdc, each
byte for byte; run.json records sdc_au_append_sha256 and sdc_au3_append_sha256) or --config rel (release/s32-v1: au3 with the
universal top / core; core SDC = the au3 SDC followed by the univ-only fragment, each byte for byte). --template must be a checkout
of Analogue's core-template at the pin of hw-build.yml (TEMPLATE_REV, da3a021), unmodified. <out-dir> must not exist.

What it writes into <out-dir> (project revision ga2_d2, top entity apf_top):
  ga2_d2.qpf / ga2_d2.qsf   the template's ap_core.qsf minus the template's own core files and SignalTap, then
                            d2_pocket_io.apply() (sram_* 3.3-V LVTTL + the I/O-register / 8 mA block), then: core_bridge_cmd.v,
                            d2_core.qip, ENABLE_SIGNALTAP OFF, VERILOG_MACRO "SYNTHESIS=1" and upstream's macros, the
                            SEARCH_PATHs of the QIP header (QSF assignments: Quartus rejects both inside a QIP), SEED
  d2_core.qip               gen_d2.py's draft QIP with every path rebased to be relative to <out-dir>
  apf/, core_bridge_cmd.v   copied from the template, unchanged
  core/core_constraints.sdc pocket/d2_core_constraints.sdc: the project's only SDC besides apf/apf_constraints.sdc, which
                            read_sdc's it once. --config univ ONLY (U1b): the same bytes followed by the bytes of
                            experiments/U1-universal/pocket/u1_fit_hold.sdc (UNIV_SDC_FRAGMENT: the fitter-only clk_sys -> clk_ram
                            hold margin A12), recorded in run.json as sdc_univ_fragment {path, sha256}; run.json sdc_sha256 stays the
                            shared file's. Every other configuration copies the shared file unchanged and records no fragment.
  v2_cstore.hex v2_dispatch.hex v2_mode.hex   the CS_ROM = 1 images ($readmemh paths are relative to the project directory)
                            from the production microcode command (m1_m11_microcode.py --reset-native), generated here from
                            COMMITTED source (git archive of --mc-ref) and refused unless their sha256 equal the ones in
                            experiments/P1-pocket-top/BASELINE_S2.md section 9
  microcode.bin             upstream's V25 microcode (Microcode.sv reads "./microcode.bin"); refused unless its sha256 equals
                            the one in BASELINE_S2.md section 9
  files_synth_resolved.f    the project's compiled-file list (for check_synth_set.py)
  run.json                  provenance: repo commit and dirty state, template rev, upstream pin, config, macros, hashes
Scratch (git archive of the microcode sources and its output) goes to <out-dir>.mc/ next to <out-dir>.

--microcode-pin FILE (default: none = exactly the behaviour above). A DELIBERATE microcode change is introduced through a pin
(tools/microcode_pin.py, experiments/D2-pocket-top/reference/microcode_pin_<name>.json), never by weakening the check: the expected
sha256 of the three images and of the builder then come from the pin instead of BASELINE_S2.md section 9 (the V25 microcode.bin
value still comes from BASELINE_S2.md and must equal the pin's), and the M1-functional tree at --mc-ref must be the pin's. run.json
then records verified_against = the pin's repository path and pin_sha256 (keys images_sha256 / baseline_s2_expected unchanged).
The builder is run with the pin's `args` (default ["--reset-native"]; a pin may add "--mc-pack=tail,zero", see tools/microcode_pin.py) and
never with GA2_MC_PACK in its environment; for a pin that has `args`, run.json also records microcode.builder_args.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
D2 = HERE.parent
ROOT = D2.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "tools"))
import d2_pocket_io  # noqa: E402
import microcode_pin  # noqa: E402
import apf_overlay  # noqa: E402  (v0.3.0: the rel configuration's additive APF overlay)
import synth_settings  # noqa: E402  (the synthesis-settings experiment; --synth-set, default speed = the production QSF unchanged)

TEMPLATE_REV = "da3a021b1eaf742604d86d8dc9b33a6666263e6a"        # .github/workflows/hw-build.yml TEMPLATE_REV (v1.3.0)
REVISION = "ga2_d2"
AU_SDC = HERE / "d2_au_constraints.sdc"          # au / au3: appended to the base SDC
AU3_SDC = HERE / "d2_au3_constraints.sdc"        # au3 only: appended after the au appendix
BASELINE = ROOT / "experiments/P1-pocket-top/BASELINE_S2.md"
# U1b (Michael 2026-11-14, "a univ-only fitter hold-optimization margin, not an RTL change"): appended to the core SDC for --config univ only
UNIV_SDC_FRAGMENT = "experiments/U1-universal/pocket/u1_fit_hold.sdc"
# lib/xfit (profile fx, U11 / U12): the fx core instantiates the GENERATED CPU wrapper s32_v60_fx (3,072-word store) as v60, and the
# wrapper the GENERATED fx core v2_core_fx (U12: fx sequencer, split store) as core, so its V2 registers are
# s32_core:core|s32_v60_fx:v60|v2_core_fx:core|*. The project's copy of the core SDC (and only fx's) gets exactly these replacements,
# each with the occurrence count the shared SDC has today (a different count refuses the project); the repository SDC files never change.
# Every other profile / configuration: no replacement, bytes unchanged. Recorded in run.json as sdc_profile_subst (fx only).
PROFILE_SDC_SUBST = {"fx": (("s32_v60:v60|v2_core:core", "s32_v60_fx:v60|v2_core_fx:core", 2),)}
PROFILE_SDC_SUBST["ana"] = PROFILE_SDC_SUBST["fx"]   # lib/ana: the ana core instantiates the same fx CPU wrapper / core (same hierarchy)
# lib/xfit HOLD_MULDIV (2026-12-08): the fx-only fitter-only hold target A13 (experiments/FX-profile/fx_fit_hold.sdc), appended AFTER the
# replaced rel SDC (its text names the fx hierarchy itself and is not replaced); recorded in run.json as sdc_profile_fragment {path, sha256}.
# Every other profile / configuration: no fragment, bytes unchanged.
PROFILE_SDC_FRAGMENT = {"fx": "experiments/FX-profile/fx_fit_hold.sdc"}
PROFILE_SDC_FRAGMENT["ana"] = PROFILE_SDC_FRAGMENT["fx"]   # lib/ana: the same v2_muldiv (fx CPU base), the same A13 hold target
# lib/m32: the m32 skeleton compiles fx's CPU (same entity names), plus three M32 RPS replacements (step 4b, experiments/M32-profile
# README "SDC for the MultiPCM sample path"). The m32 top ties d2_wave_psram wvps's read port off (.sdr_p4_dout() unconnected: the Multi 32
# board has no RF5C68), so the AU appendix's capture registers wvps|sdr_p4_dout do not exist and nothing captures cram0_dq; the MultiPCM
# samples are read by d2_rom_psram rmps (the m32 copy, d2_rom_psram_m32.sv) from cram1 into rmps|sdr_p4_dout, at the same edge E5 of the
# same 5 + 1 clk_sys access as the Z80's sdr_p3_dout. So, for m32 only: (1) the AU block REQUIRES the wvps capture registers to be ABSENT
# and applies none of AU1-AU3 (no path); (2) / (3) the AU3 block's AR1-AR3 commands cover rmps|sdr_p3_dout AND rmps|sdr_p4_dout, each set
# required on its own (fail-closed). Every value (75.2 / 0.0 / 5 / 4) is unchanged.
M32_SDC_AU = (
    '    [d2_require [expr {[get_collection_size $au_wv_q] > 0}] "d2_wave_psram:wvps|sdr_p4_dout registers"]} {',
    '    [d2_require [expr {[get_collection_size $au_wv_q] == 0}] "the ABSENCE of d2_wave_psram:wvps|sdr_p4_dout registers (m32 RPS:'
    ' wvps read port tied off, cram0_dq captured by nothing)"] &&\n'
    '    0} {   # lib/m32 (prepare_quartus_d2.py M32_SDC_AU): AU1-AU3 constrain no path in m32; the commands below are not applied',
    1)
M32_SDC_AR_Q = (
    'set ar_rp_q    [get_registers -nowarn {*|d2_rom_psram:rmps|sdr_p3_dout[*]}]',
    '# lib/m32 (prepare_quartus_d2.py M32_SDC_AR_Q / M32_SDC_AR_REQ, M32 RPS): rmps (d2_rom_psram_m32.sv) also serves s32_core\'s p4, the\n'
    '# MultiPCM samples / descriptors, and takes cram1_dq into sdr_p4_dout at the SAME edge E5 of the SAME access schedule (acc_who 3; one\n'
    '# sequencer, one access at a time), so AR1-AR3 apply to sdr_p4_dout unchanged; each capture-register set is required on its own.\n'
    'set ar_p3_q    [get_registers -nowarn {*|d2_rom_psram:rmps|sdr_p3_dout[*]}]\n'
    'set ar_p4_q    [get_registers -nowarn {*|d2_rom_psram:rmps|sdr_p4_dout[*]}]\n'
    'set ar_rp_q    [get_registers -nowarn {*|d2_rom_psram:rmps|sdr_p3_dout[*] *|d2_rom_psram:rmps|sdr_p4_dout[*]}]',
    1)
M32_SDC_AR_REQ = (
    '    [d2_require [expr {[get_collection_size $ar_rp_q] > 0}] "d2_rom_psram:rmps|sdr_p3_dout registers"]} {',
    '    [d2_require [expr {[get_collection_size $ar_p3_q] > 0}] "d2_rom_psram:rmps|sdr_p3_dout registers"] &&\n'
    '    [d2_require [expr {[get_collection_size $ar_p4_q] > 0}] "d2_rom_psram:rmps|sdr_p4_dout registers (m32 RPS, MultiPCM samples)"] &&\n'
    '    [d2_require [expr {[get_collection_size $ar_rp_q] == [get_collection_size $ar_p3_q] + [get_collection_size $ar_p4_q]}] '
    '"both rmps capture-register sets in the AR3 target collection (m32 RPS)"]} {',
    1)
PROFILE_SDC_SUBST["m32"] = PROFILE_SDC_SUBST["fx"] + (M32_SDC_AU, M32_SDC_AR_Q, M32_SDC_AR_REQ)
# lib/xfit HOLD_MULDIV (2026-12-08): the fx-only fitter-only hold target A13 (experiments/FX-profile/fx_fit_hold.sdc), appended AFTER the
# replaced rel SDC (its text names the fx hierarchy itself and is not replaced); recorded in run.json as sdc_profile_fragment {path, sha256}.
# Every other profile / configuration: no fragment, bytes unchanged.
# lib/m32 (U6 M10K measurement, M3d): QSF lines of the m32 profile only (every other profile's QSF unchanged). The YM3438 cores' shift
# registers stay out of RAM inference: in M3b (fit 50285508192) Quartus moved them into the M10K the register-file RAMs freed (audio 17 ->
# 25 M10K, every one 'fits in MLABs'), so the M10K total did not show the design's need.
M32_MLAB_FIFOS = ("core_top:ic|data_loader:slots_loader|dcfifo:dcfifo_component",       # clk_74a -> clk_sys, 4 x 44 bits
                  "core_top:ic|data_loader:slot4_loader|dcfifo:dcfifo_component",       # clk_74a -> clk_sys, 4 x 44 bits
                  "core_top:ic|sound_i2s:sound_i2s|sync_fifo:sync_fifo|dcfifo:dcfifo_component")   # clk_sys -> clk_74a, 4 x 32 bits
PROFILE_QSF = {"m32": [
    "# lib/m32 (prepare_quartus_d2.py PROFILE_QSF): YM3438 shift registers not inferred as RAM (M10K need measurement, U6)",
    'set_instance_assignment -name AUTO_SHIFT_REGISTER_RECOGNITION OFF -to "core_top:ic|s32_core:core|s32_soundsys:sound|jt12:fm1"']   # review M32-CPU1 #10: fm2's line dropped (MIX removed jt12:fm2, M3e)
    + ["# lib/m32 (prepare_quartus_d2.py PROFILE_QSF, primary 2026-12-19): the storage of the three clock-crossing dcfifos (4 words, use_eab",
       "# OFF in the HDL = registers) in MLAB; pointers, gray code, dffpipe synchronisers and their entity false paths are the dcfifo's own"]
    + [f'set_parameter -name {n} {v} -to "{i}"' for i in M32_MLAB_FIFOS for n, v in (("use_eab", "ON"), ("lpm_hint", '"RAM_BLOCK_TYPE=MLAB"'))]}
PROFILE_SDC_FRAGMENT["m32"] = PROFILE_SDC_FRAGMENT["fx"]   # lib/m32: fx's A13 (same v2_muldiv)


# lib/xfit (profile fx, U12 M10K): the fx store is two ROMs, cstore (words 0 .. CS_LO-1, v2_cstore.hex) and cstore_hi (CS_LO .. depth-1,
# v2_cstore_hi.hex, zero-padded), written by lib/u10's cs_split.py (which reads both back and compares them with the image). Only for fx;
# every other profile's project gets no _hi file. The store shape is the generated wrapper's `define defaults (U11_CS_DEPTH, U12_CS_SPLIT)
# unless a VERILOG_MACRO names them (C1 admits only upstream's macros, so in the fit path: the defaults, 3072 / split).
FX_WRAPPER = ROOT / "experiments/U1-universal/rtl/derived/s32_v60_fx.sv"
CS_SPLIT_TOOL = "experiments/U10-throughput/cs_split.py"
CS_LO = 2048
CS_HI_FILE = "v2_cstore_hi.hex"


def fx_store_shape(macros=()):
    """(depth, split) of the fx control store: a macro "U11_CS_DEPTH=n" / "U12_CS_SPLIT=v" if present, else the wrapper's `define."""
    t = FX_WRAPPER.read_text()

    def get(name):
        for m in macros:
            if m.startswith(name + "="):
                return m.split("=", 1)[1]
        mm = re.search(rf"^\s*`define\s+{name}\s+(\S+)", t, re.M)
        if not mm:
            raise SystemExit(f"refusing: cannot read {name} from {FX_WRAPPER.relative_to(ROOT)}")
        return mm.group(1)
    split = {"1'b1": True, "1": True, "1'b0": False, "0": False}.get(get("U12_CS_SPLIT"))
    if split is None:
        raise SystemExit(f"refusing: U12_CS_SPLIT {get('U12_CS_SPLIT')!r} is not 0 / 1")
    return int(get("U11_CS_DEPTH")), split


FX_IMAGE_CHECK = "experiments/U10-throughput/u11_image_check.py"


def fx_define(name, macros=()):
    """(0 | 1, source) of a 0 / 1 fx wrapper define: a macro "<name>=v" if present (source "QSF macro"), else the wrapper's `define."""
    v, src = next(((m.split("=", 1)[1], "QSF macro") for m in macros if m.startswith(name + "=")), (None, None))
    if v is None:
        mm = re.search(r"^\s*`define\s+" + name + r"\s+(\S+)", FX_WRAPPER.read_text(), re.M)
        if not mm:
            raise SystemExit(f"refusing: cannot read {name} from {FX_WRAPPER.relative_to(ROOT)}")
        v, src = mm.group(1), "wrapper default"
    b = {"1'b1": 1, "1": 1, "1'b0": 0, "0": 0}.get(v)
    if b is None:
        raise SystemExit(f"refusing: {name} {v!r} is not 0 / 1")
    return b, src


def fx_seq(macros=()):
    """(seq_fx, source) of the compiled fx sequencer form: a macro "U12_SEQ_FX=v" if present (source "QSF macro"), else the wrapper's
    `define (source "wrapper default"). LIB-U12 review r1 #2: an image without sq (dispatch words with JADDR 0) under SEQ_FX 1 hangs on
    the first interrupt, so the project's form is read, recorded and checked against the image."""
    t = FX_WRAPPER.read_text()
    v, src = next(((m.split("=", 1)[1], "QSF macro") for m in macros if m.startswith("U12_SEQ_FX=")), (None, None))
    if v is None:
        mm = re.search(r"^\s*`define\s+U12_SEQ_FX\s+(\S+)", t, re.M)
        if not mm:
            raise SystemExit(f"refusing: cannot read U12_SEQ_FX from {FX_WRAPPER.relative_to(ROOT)}")
        v, src = mm.group(1), "wrapper default"
    seq = {"1'b1": 1, "1": 1, "1'b0": 0, "0": 0}.get(v)
    if seq is None:
        raise SystemExit(f"refusing: U12_SEQ_FX {v!r} is not 0 / 1")
    return seq, src


def fx_image_check(mc_dir, macros=(), st=0):
    """run lib/u10's u11_image_check.py on the built images with the project's store depth and sequencer form; -> its summary line.
    Refuses (SystemExit) when the tool refuses the image (out-of-range targets, stack imbalance, image / SEQ_FX mismatch)."""
    depth, _split = fx_store_shape(macros)
    seq, _src = fx_seq(macros)
    ff, _fsrc = fx_define("U13_SEQ_FF", macros)   # lib/u13 merge: the decoder form the project compiles (QSF macro, else wrapper default)
    r = subprocess.run([sys.executable, "-B", str(ROOT / FX_IMAGE_CHECK), str(mc_dir), "--depth", str(depth), "--seq", str(seq), "--ff", str(ff)]
                       + (["--st", "1"] if st else []), capture_output=True, text=True)   # lib/m32 ff3: m32 compiles the ST decoder (41-bit entries)
    out = (r.stdout + r.stderr).strip()
    line = next((l for l in out.splitlines() if l.startswith("U11IMG ")), "")
    if r.returncode != 0 or not line:
        raise SystemExit(f"refusing: {FX_IMAGE_CHECK} (depth {depth}, SEQ_FX {seq}, SEQ_FF {ff}) refused the fx image:\n{out}")
    return line


def fx_cs_split(image, out, macros=()):
    """write v2_cstore.hex / v2_cstore_hi.hex for the fx split store into out (cs_split.split, which verifies by read-back); -> the
    run.json record. Refuses a store that is not split (the fx fit path compiles CS_SPLIT 1 only)."""
    import importlib.util
    depth, split = fx_store_shape(macros)
    if not split or depth <= CS_LO:
        raise SystemExit(f"refusing: fx store depth {depth} split {split}: the fx fit path expects the split store (CS_SPLIT 1, depth > {CS_LO})")
    spec = importlib.util.spec_from_file_location("cs_split", ROOT / CS_SPLIT_TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    try:
        h = mod.split(image, out, depth=depth, lo=CS_LO)
    except AssertionError as e:
        raise SystemExit(f"refusing: cs_split.py: {e}")
    n = sum(1 for l in Path(image).read_text().splitlines() if l.strip())
    if n <= CS_LO and (Path(out) / "v2_cstore.hex").read_bytes() != Path(image).read_bytes():
        raise SystemExit("refusing: cs_split.py changed v2_cstore.hex for an image of at most CS_LO words")
    seq, seq_src = fx_seq(macros)
    return {"tool": CS_SPLIT_TOOL, "tool_sha256": sha(ROOT / CS_SPLIT_TOOL), "lo": CS_LO, "depth": depth, "image_words": n,
            CS_HI_FILE: h[CS_HI_FILE], "split": True, "seq_fx": seq,
            "form_from": "QSF macro" if seq_src == "QSF macro" or any(m.startswith(("U11_CS_DEPTH=", "U12_CS_SPLIT=")) for m in macros)
            else "wrapper default"}


def profile_sdc(b, profile):
    """the rel core-SDC bytes b with the profile's counted replacements (PROFILE_SDC_SUBST; none = b unchanged); SystemExit on a count
    mismatch (the shared SDC changed under the replacement) or if the replacement text is already present."""
    for frm, to, n in PROFILE_SDC_SUBST.get(profile, ()):
        got, pre = b.count(frm.encode()), b.count(to.encode())
        if got != n or pre:
            raise SystemExit(f"refusing: profile {profile} SDC replacement {frm!r} -> {to!r}: {got} occurrence(s) (want {n}), {pre} already replaced")
        b = b.replace(frm.encode(), to.encode())
    return b


def rel_sdc(profile):
    """the rel project's core-SDC bytes: base + au + au3 + the univ fragment (A12), with the profile's counted replacements, then the
    profile's fragment (PROFILE_SDC_FRAGMENT, fx only: A13); every other profile gets no fragment."""
    b = profile_sdc((HERE / "d2_core_constraints.sdc").read_bytes() + AU_SDC.read_bytes() + AU3_SDC.read_bytes()
                    + (ROOT / UNIV_SDC_FRAGMENT).read_bytes(), profile)
    return b + ((ROOT / PROFILE_SDC_FRAGMENT[profile]).read_bytes() if profile in PROFILE_SDC_FRAGMENT else b"")


def profile_fragment_rec(config, profile):
    """run.json sdc_profile_fragment {path, sha256} for config rel with a profile that has a fragment (fx), else None (no key)."""
    if config != "rel" or profile not in PROFILE_SDC_FRAGMENT:
        return None
    return {"path": PROFILE_SDC_FRAGMENT[profile], "sha256": sha(ROOT / PROFILE_SDC_FRAGMENT[profile])}
MC_DIRS = ["experiments/M1-functional", "experiments/V2-datapath-floor", "tools"]
MC_BUILDER = "experiments/M1-functional/m1_m11_microcode.py"
# template lines that are the template's own core (HW-001's DROP list) or SignalTap
DROP = ("core/core_top.v", "core/core_bridge_cmd.v", "core/core_constraints.sdc",
        "core/mf_pllbase.qip", "core/mf_pllbase.sip", "stp1.stp", "SLD_FILE", "ENABLE_SIGNALTAP")
QIP_PATH = re.compile(r'^(set_global_assignment -name (?:VERILOG_FILE|SYSTEMVERILOG_FILE|VHDL_FILE) )'
                      r'\[file join \$::quartus\(qip_path\) (\S+)\]\s*$')
HDR_MACRO = re.compile(r'^#\s+VERILOG_MACRO "([^"]+)"\s*$')
HDR_SEARCH = re.compile(r'^#\s+SEARCH_PATH (\S+)\s*$')


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def git(*a, cwd=ROOT, check=True):
    r = subprocess.run(["git", "-C", str(cwd), *a], capture_output=True, text=True)
    if check and r.returncode:
        raise SystemExit(f"git {' '.join(a)} failed: {r.stderr.strip()}")
    return r.stdout.strip()


def expected_hashes(pin=None):
    """sha256 of the microcode images and upstream's V25 microcode.bin, and of the builder, from BASELINE_S2.md section 9.
    pin (a path): the images and the builder come from the validated pin instead; the V25 microcode.bin value is still
    BASELINE_S2.md's and the pin's must equal it."""
    t = BASELINE.read_text()
    sec = t[t.index("## 9. Source identity"):]
    out = {}
    for name in ("m1_cstore.hex", "m1_dispatch.hex", "m1_mode.hex"):
        m = re.search(rf"{re.escape(name)}`?\s+`([0-9a-f]{{64}})`", sec)
        if not m:
            raise SystemExit(f"BASELINE_S2.md section 9: no sha256 for {name}")
        out[name] = m.group(1)
    m = re.search(r"V25 `microcode\.bin`\s+`([0-9a-f]{64})`", sec)
    if not m:
        raise SystemExit("BASELINE_S2.md section 9: no sha256 for microcode.bin")
    out["microcode.bin"] = m.group(1)
    m = re.search(r"builder `m1_m11_microcode\.py` sha256 `([0-9a-f]{64})`", sec)
    if not m:
        raise SystemExit("BASELINE_S2.md section 9: no sha256 for the builder")
    out["builder"] = m.group(1)
    if pin is not None:
        p = microcode_pin.load_pin(pin)
        if p["v25_microcode_bin_sha256"] != out["microcode.bin"]:
            raise SystemExit(f"refusing: pin V25 microcode.bin {p['v25_microcode_bin_sha256']} != BASELINE_S2.md section 9 {out['microcode.bin']}")
        out.update(p["images_sha256"])
        out["builder"] = p["builder_sha256"]
    return out


def parse_qip(qip_text):
    """(file lines [(directive, path-relative-to-D2)], macros, search paths) of gen_d2.py's draft QIP."""
    files, macros, search = [], [], []
    for ln in qip_text.splitlines():
        m = QIP_PATH.match(ln)
        if m:
            files.append((m.group(1), m.group(2)))
        m = HDR_MACRO.match(ln)
        if m:
            macros.append(m.group(1))
        m = HDR_SEARCH.match(ln)
        if m:
            search.append(m.group(1))
    return files, macros, search


def rel_to(p, base):
    return Path(os.path.relpath(Path(p), base)).as_posix()


def microcode(mcdir, ref, expect, what="BASELINE_S2.md section 9", args=None):
    """Generate the production microcode from the COMMITTED source at <ref>; refuse on any hash mismatch (what: the name of the
    expectation, for messages only)."""
    if git("diff", "--name-only", ref, "--", *MC_DIRS):
        raise SystemExit(f"refusing: {MC_DIRS} differ from {ref} (uncommitted changes); the microcode must come from committed source")
    src = mcdir / "src"
    src.mkdir(parents=True)
    arch = subprocess.run(["git", "-C", str(ROOT), "archive", ref, *MC_DIRS], capture_output=True)
    if arch.returncode:
        raise SystemExit(f"git archive {ref} failed: {arch.stderr.decode()}")
    subprocess.run(["tar", "-x", "-C", str(src)], input=arch.stdout, check=True)
    builder = src / MC_BUILDER
    if sha(builder) != expect["builder"]:
        raise SystemExit(f"refusing: builder sha256 {sha(builder)} != {what} {expect['builder']}")
    out = mcdir / "mc"
    r = subprocess.run([sys.executable, "-B", str(builder), str(out), *(microcode_pin.DEFAULT_ARGS if args is None else args)],
                       capture_output=True, text=True, env=microcode_pin.builder_env())     # packing only from the pin's arguments, never GA2_MC_PACK
    (mcdir / "mc.log").write_text(r.stdout + r.stderr)
    if r.returncode:
        raise SystemExit("microcode generation failed (see mc.log)")
    got = {n: sha(out / n) for n in ("m1_cstore.hex", "m1_dispatch.hex", "m1_mode.hex")}
    bad = {n: (got[n], expect[n]) for n in got if got[n] != expect[n]}
    for n in got:
        print(f"microcode {n}: {got[n]} {'== ' + ('BASELINE_S2.md' if what.startswith('BASELINE') else what) if n not in bad else 'MISMATCH'}")
    if bad:
        raise SystemExit(f"refusing: microcode images differ from {what}: {bad}")
    return out, got, builder


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("gen", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--template", type=Path, required=True, help="core-template/src/fpga at the pinned rev")
    ap.add_argument("--mc-ref", default="HEAD", help="commit the microcode is generated from (default HEAD)")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--microcode-pin", type=Path, help="deliberate microcode change: expected hashes from this pin (tools/microcode_pin.py) instead of BASELINE_S2.md section 9")
    ap.add_argument("--synth-set", default=synth_settings.PRODUCTION, choices=list(synth_settings.SETS),
                    help="synthesis-settings set (synth_settings.py). speed (default) = the production settings: the QSF and run.json are "
                         "exactly what they are without this option. Any other set is an EXPERIMENT (not a release configuration): only "
                         "the set's global assignments change in the QSF, and run.json records synth_set")
    a = ap.parse_args()
    gen, out, t = a.gen.resolve(), a.out.resolve(), a.template.resolve()
    if out.exists():
        raise SystemExit(f"refusing: {out} exists")
    mcdir = out.parent / (out.name + ".mc")
    if mcdir.exists():
        raise SystemExit(f"refusing: {mcdir} exists")
    for f in ("d2_core.qip", "sources.json", "files_synth.f", "files_synth_vhdl.f"):
        if not (gen / f).is_file():
            raise SystemExit(f"{gen / f} missing: run gen_d2.py --config fit (or sp / spid / univ / au / au3 / rel) first")
    src = json.loads((gen / "sources.json").read_text())
    if src["config"] not in ("fit", "sp", "spid", "univ", "au", "au3", "rel"):
        raise SystemExit(f"refusing: gen-dir config is {src['config']!r}; only 'fit', 'sp', 'spid', 'univ', 'au', 'au3' and 'rel' are prepared for the device (README)")
    if src["config"] in ("au", "au3", "rel") and src.get("t80_sim"):
        raise SystemExit(f"refusing: an {src['config']} gen dir made with --t80-sim (a simulation-only list option) is not a device project input")
    # --- template: pinned rev, unmodified, same files gen_d2.py hashed
    rev = git("rev-parse", "HEAD", cwd=t)
    if rev != TEMPLATE_REV:
        raise SystemExit(f"refusing: template HEAD {rev} != pinned {TEMPLATE_REV}")
    if git("status", "--porcelain", "--untracked-files=no", cwd=t):
        raise SystemExit("refusing: template has tracked modifications")
    for f, h in src["template_sha256"].items():
        if sha(t / f) != h:
            raise SystemExit(f"refusing: template {f} differs from what gen_d2.py hashed")
    for f in ("ap_core.qsf", "apf/apf.qip", "core/core_bridge_cmd.v", "apf/apf_constraints.sdc"):
        assert (t / f).is_file(), t / f
    # --- upstream pin
    lock = [l.split() for l in (ROOT / "UPSTREAM.lock").read_text().splitlines() if l.strip() and not l.startswith("#")]
    pin = {n: c for n, _p, _u, c in lock}["s32"]
    s32_head = git("rev-parse", "HEAD", cwd=ROOT / "references/s32")
    if s32_head != pin or src["upstream_s32"] != pin:
        raise SystemExit(f"refusing: references/s32 {s32_head} / gen {src['upstream_s32']} != UPSTREAM.lock {pin}")
    s32_dirty = git("status", "--porcelain", "--untracked-files=no", cwd=ROOT / "references/s32")
    if s32_dirty:
        raise SystemExit("refusing: references/s32 has tracked modifications")
    expect = expected_hashes(a.microcode_pin)
    pin_path = pin_sha = None
    if a.microcode_pin is not None:
        pin_path = microcode_pin.pin_repo_path(a.microcode_pin, ROOT)
        pin_sha = sha(a.microcode_pin)
        if git("ls-files", "--error-unmatch", "--", pin_path, check=False) != pin_path or git("diff", "HEAD", "--name-only", "--", pin_path):
            raise SystemExit(f"refusing: the pin {pin_path} is not committed (tracked and equal to HEAD)")
        pin_tree = microcode_pin.load_pin(a.microcode_pin)["source"]["m1_functional_tree"]
        got_tree = git("rev-parse", f"{a.mc_ref}:experiments/M1-functional")
        if got_tree != pin_tree:
            raise SystemExit(f"refusing: experiments/M1-functional at {a.mc_ref} is tree {got_tree}, the pin is for {pin_tree}")
    if sha(ROOT / "references/s32/rtl/cpu/v25/s80x86/generated/microcode.bin") != expect["microcode.bin"]:
        raise SystemExit("refusing: V25 microcode.bin differs from BASELINE_S2.md section 9")
    # --- QIP: rebase every path from experiments/D2-pocket-top to the project directory
    qip_text = (gen / "d2_core.qip").read_text()
    qfiles, qmacros, qsearch = parse_qip(qip_text)
    if qmacros != ["SYNTHESIS=1"] + src["macros"]:
        raise SystemExit(f"refusing: QIP-header macros {qmacros} != gen sources.json {src['macros']}")
    synth_list = [Path(x) for x in (gen / "files_synth.f").read_text().split()]
    vhdl_list = [Path(x) for x in (gen / "files_synth_vhdl.f").read_text().split()]
    # the QIP must list exactly files_synth.f / files_synth_vhdl.f minus the template's own files
    in_qip = sorted((D2 / p).resolve().as_posix() for _d, p in qfiles)
    expected = sorted([f.resolve().as_posix() for f in synth_list + vhdl_list if not str(f).startswith(str(t))])
    if in_qip != expected:
        raise SystemExit("refusing: the QIP's files differ from files_synth.f / files_synth_vhdl.f")
    for _d, p in qfiles:
        if not (D2 / p).resolve().is_file():
            raise SystemExit(f"refusing: QIP path does not exist: {p}")
    # --- microcode (before anything is written)
    mcdir.mkdir(parents=True)
    pin_json = microcode_pin.load_pin(a.microcode_pin) if pin_path is not None else None
    mc_args = microcode_pin.builder_args(pin_json)
    mc_out, mc_hash, builder = microcode(mcdir, a.mc_ref, expect, "BASELINE_S2.md section 9" if pin_path is None else f"the pin {pin_path}", mc_args)
    # --- project
    out.mkdir(parents=True)
    shutil.copytree(t / "apf", out / "apf")
    overlay = None
    if src["config"] in apf_overlay.CONFIGS:   # v0.3.0: Analogue's apf_top.v / io_pad_controller.v + the verified ADDITIVE overlay
        overlay = apf_overlay.apply(t, out / "apf")
    shutil.copy2(t / "core" / "core_bridge_cmd.v", out / "core_bridge_cmd.v")
    (out / "core").mkdir()
    if src["config"] == "univ":            # the shared SDC, byte for byte, then the univ-only fragment (nothing else differs)
        (out / "core" / "core_constraints.sdc").write_bytes((HERE / "d2_core_constraints.sdc").read_bytes() + (ROOT / UNIV_SDC_FRAGMENT).read_bytes())
    elif src["config"] == "au":        # AU: the base SDC byte for byte, then the AU appendix (nothing above it changes)
        (out / "core" / "core_constraints.sdc").write_bytes((HERE / "d2_core_constraints.sdc").read_bytes() + AU_SDC.read_bytes())
    elif src["config"] == "au3":   # AU3: the base SDC, the AU appendix and the AU3 appendix, each byte for byte
        (out / "core" / "core_constraints.sdc").write_bytes((HERE / "d2_core_constraints.sdc").read_bytes() + AU_SDC.read_bytes() + AU3_SDC.read_bytes())
    elif src["config"] == "rel":   # rel: the au3 SDC, then the univ-only hold fragment (A12), each byte for byte
        (out / "core" / "core_constraints.sdc").write_bytes(rel_sdc(src.get("rel_profile")))   # lib/xfit: fx only (PROFILE_SDC_SUBST, PROFILE_SDC_FRAGMENT)
    else:
        shutil.copy2(HERE / "d2_core_constraints.sdc", out / "core" / "core_constraints.sdc")
    for src_n, dst_n in (("m1_cstore.hex", "v2_cstore.hex"), ("m1_dispatch.hex", "v2_dispatch.hex"), ("m1_mode.hex", "v2_mode.hex")):
        shutil.copy2(mc_out / src_n, out / dst_n)
    cs_rec = (fx_cs_split(mc_out / "m1_cstore.hex", out, qmacros)          # lib/xfit U12: fx only (the split store's two files)
              if src["config"] == "rel" and src.get("rel_profile") in ("fx", "ana", "m32") else None)   # lib/ana: the fx CPU base
    if cs_rec is not None:                   # LIB-U12 r1 #2: the image must match the compiled sequencer form (and the store depth)
        cs_rec["image_check"] = {"tool": FX_IMAGE_CHECK, "tool_sha256": sha(ROOT / FX_IMAGE_CHECK), "summary": fx_image_check(mc_out, qmacros, st=src.get("rel_profile") == "m32")}
    shutil.copy2(ROOT / "references/s32/rtl/cpu/v25/s80x86/generated/microcode.bin", out / "microcode.bin")
    qlines = ["# SPDX-License-Identifier: GPL-3.0-or-later",
              "# GENERATED by experiments/D2-pocket-top/pocket/prepare_quartus_d2.py from gen_d2.py's d2_core.qip: paths rebased",
              "# to this project directory. No VERILOG_MACRO / SEARCH_PATH here (Quartus rejects them in a QIP, run 40262881111):",
              "# they are QSF assignments in ga2_d2.qsf."]
    for ln in qip_text.splitlines():
        m = QIP_PATH.match(ln)
        if m:
            qlines.append(f"{m.group(1)}[file join $::quartus(qip_path) {rel_to((D2 / m.group(2)).resolve(), out)}]")
    (out / "d2_core.qip").write_text("\n".join(qlines) + "\n")
    # --- QSF
    text = (t / "ap_core.qsf").read_bytes().decode()                  # CRLF kept, d2_pocket_io keeps it
    kept = []
    for ln in text.splitlines(keepends=True):
        if any(d in ln for d in DROP):
            continue
        kept.append(ln)
    qsf = d2_pocket_io.apply("".join(kept))
    add = ["", "# ---- D2 Pocket top (prepare_quartus_d2.py) ----",
           "set_global_assignment -name VERILOG_FILE core_bridge_cmd.v",
           'set_global_assignment -name QIP_FILE d2_core.qip',
           "set_global_assignment -name ENABLE_SIGNALTAP OFF",
           "# QSF assignments (Quartus rejects them inside a QIP, run 40262881111). SYNTHESIS=1 is upstream's own line:",
           "# removes s32_v60_bus.sv's simulation-only $isunknown assertion."]
    add += [f'set_global_assignment -name VERILOG_MACRO "{m}"' for m in qmacros]
    add += ["set_global_assignment -name SEARCH_PATH ."]
    add += [f'set_global_assignment -name SEARCH_PATH "{rel_to((D2 / p).resolve(), out)}"' for p in qsearch]
    add += [f"set_global_assignment -name SEED {a.seed}"]
    if src["config"] == "rel":
        add += PROFILE_QSF.get(src.get("rel_profile"), [])   # lib/m32 only
    full = qsf + "\n".join(add) + "\n"
    # One line-ending convention for the whole file: the template's CRLF (d2_pocket_io's appended block and the lines above
    # are LF). Line endings only; no assignment text changes (d2_project_check C6 compares after the same normalisation).
    full = full.replace("\r\n", "\n").replace("\n", "\r\n")
    try:                                 # speed (the default): the same text, untouched; an experimental set replaces only its named assignments
        full = synth_settings.apply(full, a.synth_set)
    except synth_settings.SetError as e:
        raise SystemExit(f"refusing: --synth-set {a.synth_set}: {e}")
    (out / f"{REVISION}.qsf").write_bytes(full.encode())
    (out / f"{REVISION}.qpf").write_text(f'PROJECT_REVISION = "{REVISION}"\n')
    resolved = [(D2 / p).resolve() for _d, p in qfiles] + [out / "core_bridge_cmd.v"] + sorted((out / "apf").glob("*.v"))
    (out / "files_synth_resolved.f").write_text("\n".join(str(p) for p in resolved) + "\n")
    # --- provenance
    dirty_tracked = git("status", "--porcelain", "--untracked-files=no").splitlines()
    untracked = [l for l in git("status", "--porcelain", "--untracked-files=all", "--", "experiments", "tools").splitlines() if l.startswith("??")]
    rec = {
        "experiment": "D2", "revision": REVISION, "config": src["config"], "seed": a.seed,
        "repo": {"commit": git("rev-parse", "HEAD"), "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
                 "dirty": bool(dirty_tracked), "dirty_tracked": dirty_tracked, "untracked_in_experiments_tools": untracked},
        "template": {"rev": rev, "pinned": TEMPLATE_REV, "tracked_clean": True, "sha256": src["template_sha256"]},
        "upstream_s32": {"commit": s32_head, "pin": pin, "tracked_clean": True},
        "macros": qmacros, "search_paths": qsearch,
        "microcode": {"ref": a.mc_ref, "ref_commit": git("rev-parse", a.mc_ref), "builder": MC_BUILDER, "builder_sha256": sha(builder),
                      "images_sha256": {k.replace("m1_", "v2_"): v for k, v in mc_hash.items()},
                      "baseline_s2_expected": {k.replace("m1_", "v2_"): v for k, v in expect.items() if k.startswith("m1_")},
                      "v25_microcode_bin_sha256": expect["microcode.bin"],
                      "verified_against": "experiments/P1-pocket-top/BASELINE_S2.md section 9" if pin_path is None else pin_path},
        "gen_dir_files": {n: sha(gen / n) for n in ("d2_core.qip", "files_synth.f", "files_synth_vhdl.f", "sources.json")},
        "sdc_sha256": sha(HERE / "d2_core_constraints.sdc"),
        **({"sdc_au_append_sha256": sha(AU_SDC)} if src["config"] in ("au", "au3", "rel") else {}),
        **({"sdc_au3_append_sha256": sha(AU3_SDC)} if src["config"] in ("au3", "rel") else {}),
        "io_script_sha256": sha(HERE / "d2_pocket_io.py"),
        "source_files": {p.relative_to(ROOT).as_posix() if ROOT in p.parents else str(p): sha(p) for p in resolved},
        "project_files": {p.relative_to(out).as_posix(): sha(p) for p in sorted(out.rglob("*")) if p.is_file()},
        "note": "NOT built: no Quartus was run. project_files are hashed at preparation time (run.json excluded).",
    }
    if overlay is not None:                  # recorded only where the overlay applies (rel); the other configurations' run.json is unchanged
        rec["apf_overlay"] = overlay
    if a.synth_set != synth_settings.PRODUCTION:   # recorded only for an EXPERIMENTAL set (the production project's run.json is unchanged)
        rec["synth_set"] = a.synth_set
    if src.get("rel_profile"):               # PROF (prof/a3-spec): recorded only for a build profile of rel (gen_d2.py --rel-profile; univ: run.json unchanged)
        rec["rel_profile"] = src["rel_profile"]
    if src["config"] == "rel" and src.get("rel_profile") in PROFILE_SDC_SUBST:   # lib/xfit: fx only (every other run.json unchanged)
        rec["sdc_profile_subst"] = [{"from": f, "to": t_, "count": n} for f, t_, n in PROFILE_SDC_SUBST[src["rel_profile"]]]
    pfr = profile_fragment_rec(src["config"], src.get("rel_profile"))   # lib/xfit HOLD_MULDIV: fx only (A13)
    if pfr is not None:
        rec["sdc_profile_fragment"] = pfr
    if cs_rec is not None:                   # lib/xfit U12: fx only (every other run.json unchanged)
        rec["cs_split"] = cs_rec
    if src["config"] in ("univ", "rel"):     # recorded only for univ / rel (the other configurations' run.json is unchanged)
        rec["sdc_univ_fragment"] = {"path": UNIV_SDC_FRAGMENT, "sha256": sha(ROOT / UNIV_SDC_FRAGMENT)}
    if pin_path is not None:
        rec["microcode"]["pin_sha256"] = pin_sha
        if "args" in pin_json:                 # recorded only for pins that carry builder arguments (older pins' run.json is unchanged)
            rec["microcode"]["builder_args"] = mc_args
    (out / "run.json").write_text(json.dumps(rec, indent=2) + "\n")
    print(f"project {out / (REVISION + '.qpf')} ({len(qfiles)} QIP files; dirty={rec['repo']['dirty']}); scratch {mcdir}; not built")
    if a.synth_set != synth_settings.PRODUCTION:
        print(f"EXPERIMENT: synthesis-settings set {a.synth_set} ({', '.join(f'{k} {v}' for k, v in synth_settings.SETS[a.synth_set].items())}); not a release configuration")


if __name__ == "__main__":
    main()
