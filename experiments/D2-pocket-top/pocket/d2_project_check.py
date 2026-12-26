#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Static validation of the generated D2 Quartus project BEFORE Quartus runs (README "Draft D2 fit plan" step 4; pattern of
tools/hwt_project_check.py, added after HW-001 builds failed on project configuration). No Quartus is needed.

  d2_project_check.py <project-dir> --template <core-template>/src/fpga [--seed N] [--microcode-pin FILE] [--config fit|sp|spid|univ|au|au3|rel] [--selftest [--neg-tag TAG]]
  --config (default fit): the configuration the project must be. sp = GA2Play2 (fit + the SP sprite path): C9 / C11 / C13 check the
  sp files instead (below); every other check is the same. spid = SpidPlay1 (SM1: sp with the Spider-Man top
  experiments/SM1-spidman/rtl/derived/d2_core_top_spid.sv, its EEPROM read-back sm_eep_bridge_rd.sv and upstream s32_io.sv): the sp
  checks with exactly those differences (C9 / C13 / C16 below). univ = U1b (experiments/U1-universal: GA2Play8's sp top and core derived
  by univ_derive.py into d2_core_top_univ.sv / s32_core_d2_univ.sv, the configuration register file u1_board_cfg.sv, SpidPlay1's EEPROM
  read-back sm_eep_bridge_rd.sv, upstream s32_io.sv): the sp checks with exactly those differences (C9 / C13 / C16 below).
  au = exp/audio1 (sp + sound): C4 / C9 / C11 / C12 / C13 / C16 as below.
  au3 = exp/audio3 (GA2Audio3: au with the Z80 sound ROM in PSRAM chip 1): as au with the au3 differences stated below.
  rel = release/s32-v1 (experiments/U1-universal rel_derive.py: RC1's au3 top with the universal replacements, d2_core_top_rel.sv, on
  the univ core s32_core_d2_univ.sv): the au3 checks with the univ differences (C4 / C9 / C12 / C13 / C16 / C17 below).

Checks (ids are used by the negative controls):
  C1  VERILOG_MACRO / SEARCH_PATH only in the QSF (never in a QIP); the QSF macros are SYNTHESIS=1 plus upstream's macros
      recorded in run.json (all of them also in upstream's Arcade-SegaSystem32.qsf, no MISTER_*), each once.
  C2  every source / QIP / SDC / script path of the QSF and the QIPs resolves; every SEARCH_PATH exists; every `include
      resolves; the project QIP uses only VERILOG_FILE / SYSTEMVERILOG_FILE / VHDL_FILE; no absolute paths.
  C3  no template core files (core/core_top.v, mf_pllbase, stp1.stp, SLD_FILE) in the QSF or the project; apf/ and
      core_bridge_cmd.v are byte-identical to the template's.
  C4  constraints read once: the only SDC_FILE is apf/apf_constraints.sdc (which read_sdc's core/core_constraints.sdc once);
      core/core_constraints.sdc == pocket/d2_core_constraints.sdc (--config univ: those bytes followed by exactly the bytes of
      prep.UNIV_SDC_FRAGMENT, experiments/U1-universal/pocket/u1_fit_hold.sdc); no other .sdc in the project; the core SDC calls
      neither create_clock, derive_pll_clocks nor read_sdc.
      --config au: core/core_constraints.sdc == pocket/d2_core_constraints.sdc + pocket/d2_au_constraints.sdc, and it BEGINS with the
      base SDC byte for byte (no existing constraint changed); the appendix creates no clock, clock group or fitter-only setting.
      --config au3: core/core_constraints.sdc == the base SDC + pocket/d2_au_constraints.sdc + pocket/d2_au3_constraints.sdc (each byte for
      byte, in that order); neither appendix creates a clock, clock group or fitter-only setting.
      --config rel: the au3 SDC followed by exactly prep.UNIV_SDC_FRAGMENT (each byte for byte); the two appendices as au3.
  C5  FAMILY Cyclone V, DEVICE 5CEBA4F23C8, TOP_LEVEL_ENTITY apf_top, junction temperature 0..85 C set once, SignalTap off,
      RBF generation on, QIP and revision names.
  C6  d2_pocket_io applied: 37 sram_* IO_STANDARD "3.3-V LVTTL" lines, no LVCMOS on sram_*, its 12 appended lines present
      once, every pin LOCATION equal to the template's, and the QSF begins with exactly d2_pocket_io.apply(template minus core
      files).
  C7  exactly one altera_pll (mf_pll_ga2.v), 5 outputs (number_of_clocks 5, output 0-4 non-zero, 5-17 zero), one VCO within
      10 ppm (tools/hwt_project_check.pll_feasible).
  C8  v2_cstore/dispatch/mode.hex and microcode.bin sha256 == BASELINE_S2.md section 9 (with --microcode-pin: the three images ==
      the pin's, the pin valid, its V25 value == BASELINE_S2.md's; microcode.bin always == BASELINE_S2.md).
  C9  --config fit: the fit derived core + soundsys + f2_xram_standin are the compiled ones (not the s2 core, not upstream's
      s32_core / s32_soundsys / s32_v60); in the derived core sprite_ram is the stand-in (once) and there is no work_ram
      instance; the wave RAM is external.
      --config sp: s32_core_d2_sp.sv, s32_soundsys_d2.sv, the r3 derived s32_sprite_d2.sv, SP's derived sp_sdram.sv, sp_fb_sdram.sv,
      sp_spriteram_win.sv, d2_core_top_sp.sv, d2_load_wq3.sv, d2_slot_verify3.sv compiled once each; not compiled: the fit core,
      f2_xram_standin, d2_core_top.sv, p1_load_wq.sv, d2_slot_verify.sv, upstream sdram.sv / s32_sprite.sv; in the sp core sprite_ram is
      sp_spriteram_win (once), no work_ram, no s32_big_dpram instance; the wave RAM is external.
      --config spid: as sp, except d2_core_top_spid.sv, sm_eep_bridge_rd.sv and upstream rtl/io/s32_io.sv compiled once each instead of
      d2_core_top_sp.sv, and not compiled: d2_core_top_sp.sv and the WC-sim EEPROM variant s32_io_eep_mame.sv.
      --config univ: as sp, except s32_core_d2_univ.sv, d2_core_top_univ.sv, u1_board_cfg.sv, sm_eep_bridge_rd.sv and upstream rtl/io/s32_io.sv
      compiled once each instead of s32_core_d2_sp.sv / d2_core_top_sp.sv, and not compiled: s32_core_d2_sp.sv, d2_core_top_sp.sv, the
      Spider-Man top d2_core_top_spid.sv and the WC-sim EEPROM variant s32_io_eep_mame.sv; the sprite-RAM / work-RAM check reads the univ core.
      --config au: the sp set with d2_core_top_au.sv / d2_load_wq4.sv / d2_slot_verify4.sv / d2_diag_band_au.sv / s32_soundsys_d2_au.sv instead
      of the sp top / d2_load_wq3 / d2_slot_verify3 / d2_diag_band / s32_soundsys_d2.sv, + d2_wave_psram.sv, third_party sync_fifo.sv / sound_i2s.sv; upstream T80 VHDL
      compiled (never the GHDL simulation netlist); the au top instantiates s32_audio_ce, d2_wave_psram wvps, sound_i2s, the slot-4
      data_loader with ADDRESS_SIZE 22 and d2_load_wq4 with d_base SDR_SOUNDCPU_BASE, and drives no ce_* input of the core with a constant.
      --config au3: the au set with d2_core_top_au3.sv / d2_diag_band_au3.sv instead of the au top / band and the sp d2_load_wq3.sv /
      d2_slot_verify3.sv instead of d2_load_wq4 / d2_slot_verify4, + d2_rom_psram.sv; the au3 top instantiates d2_rom_psram rmps (fed by
      the slot-4 loader, serving the core's p3), d2_wave_psram wvps, sound_i2s, s32_audio_ce; sp_sdram's p3 is tied off exactly as in the
      sp top; no d_* slot input; cram1 is driven by rmps, not tied off; rst_r waits for rp_vf_done.
      au3 r4: the sprite engine is rtl/derived/s32_sprite_d2_au3.sv (r3 + r4), s32_sprite_d2.sv is not compiled (negative r3-sprite).
      --config rel: the au3 set with d2_core_top_rel.sv / s32_core_d2_univ.sv instead of the au3 top / s32_core_d2_sp.sv, + u1_board_cfg.sv,
      sm_eep_bridge_rd.sv and upstream rtl/io/s32_io.sv; not compiled: the au3 / univ / sp / Spider-Man tops, s32_core_d2_sp.sv, the WC-sim
      EEPROM variant; the rel top has the au3 structure with the sound-ROM data_loader on bridge nibble 7 (slot id 7).
      PROF (prof/a3-spec, --rel-profile univ|a3|std, --config rel only; experiments/U1-universal/prof_derive.py): the release top is the
      profile's (univ: d2_core_top_rel.sv, a3: d2_core_top_a3.sv, std: d2_core_top_std.sv), compiled once, and the other profiles' tops
      are not compiled; the top instantiates u1_board_cfg with exactly the profile's scope parameters (univ: none) and, for a3, carries
      the four run_board constants (has_v25 / has_ppi 1'b0, analog_profile 2'd0, prot_sel PROT_NONE), u1_controls .trackball(1'b0) and
      the clk_v25 toggle observed through two clk_sys flops by one (* noprune *) clk_ram register (the top's only noprune); C11: run.json's rel_profile is the profile (absent for univ).
  C10 no simulation-only file in the compiled set (check_synth_set.py on the list re-derived from the QIP).
  C11 run.json: config (fit, or the --config value), template rev == pinned, microcode verified, every recorded project file hash matches. With
      --microcode-pin: run.json records that pin (verified_against = its repository path, pin_sha256 = its sha256) and its hashes
      (builder, images); without the flag a run.json that records a pin FAILS (the pin must be named).
      If the pin has builder `args`, run.json must record exactly them (microcode.builder_args); otherwise it must not have the key.
  C12 SDC audit: every "ASSUMPTION: A<n>" id in the SDC is a row of the README table and vice versa (--config univ / rel: the README table
      plus the univ-only table of experiments/U1-universal/README.md, whose ids must be new); every SDC section holding a timing command
      carries one. --config au: also every "ASSUMPTION: AU<n>" id of the appendix is an `| AU<n> |` README row and vice versa.
      --config au3 / rel: the same for AU<n> and, for the au3 appendix, every "ASSUMPTION: AR<n>" id is an `| AR<n> |` README row and vice versa.
  C13 names the SDC uses exist in the RTL: ic (core_top instance in apf_top.v), mp / pll_inst / altera_pll_i, v60 / core,
      sprite, sdramclk_ddr, sram_port with register q, dram_clk and sram_dq ports.
  C14 the PLL the project compiles (mf_pll_ga2.v) and the repository's rtl/mf_pll_ga2.v are byte-identical to the PLL accepted by the
      PLL diagnostic fit (run 42116132593): sha256 ACCEPTED_PLL_SHA256, also equal to experiments/PLL-diag/pocket/mf_pll_ga2.v.
  C15 references/s32 is at its UPSTREAM.lock pin and clean (tools/check_upstream.py, run as a subprocess).
  C16 the seed (--seed N, and run.json's) is in the set tools/ci_request.py allows for the job: SEEDS["d2"] (fit), SEEDS["d2sp"] (--config sp),
      SEEDS["spid"] (--config spid), SEEDS["univ"] (--config univ), SEEDS["d2au"] (--config au), SEEDS["d2au3"] (--config au3),
      SEEDS["rel"] (--config rel); with --seed-job JOB (the xfit job: --seed-job xfit), SEEDS[JOB] instead (release/s32-v0.5: as lib/m32).
  C17 the univ-only SDC fragment (A12, U1b; Michael 2026-11-14: "a univ-only fitter hold-optimization margin, not an RTL change").
      --config univ / rel: the code of the repository's fragment AND of the part of the project's core SDC after the shared bytes (rel: after the au3 SDC) (Tcl comment
      and blank lines aside) is exactly UNIV_FRAGMENT_CODE: one fitter-only (quartus_fit) set_clock_uncertainty -hold -add
      -enable_same_physical_edge -from clk_sys -to clk_ram 0.050, its clock lookup / d2_require / message, nothing else (no other timing
      command, no exception, no setup uncertainty, no sign-off effect); no comment line ends in a backslash (a Tcl comment continued onto
      the next line would silently disable code); run.json sdc_univ_fragment == {path, sha256 of the repository file}.
      Every other configuration: run.json records no sdc_univ_fragment (and C4 keeps its core SDC the shared file).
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
import prepare_quartus_d2 as prep  # noqa: E402
import synth_settings  # noqa: E402
from hwt_project_check import pll_feasible  # noqa: E402

ASSIGN = re.compile(r'^\s*set_(?:global|instance)_assignment\s+(?:.*?\s)?-name\s+(\S+)\s+(.*?)\s*$')
JOIN = re.compile(r'\[file join \$::quartus\(qip_path\)\s+([^\]]+)\]')
ALLOWED_QIP_NAMES = {"VERILOG_FILE", "SYSTEMVERILOG_FILE", "VHDL_FILE"}
# sha256 of mf_pll_ga2.v accepted by the PLL diagnostic fit (CI run 42116132593, record: experiments/PLL-diag/README.md; the run's
# source_sha256.txt lists the same hash for experiments/PLL-diag/pocket/mf_pll_ga2.v)
ACCEPTED_PLL_SHA256 = "307ae526ac707305564236d5106667f789dc4ea4ddd7dd7b33fbb3d824c84d5f"
# C17: the approved code of the univ-only fragment A12 (experiments/U1-universal/pocket/u1_fit_hold.sdc), line for line, comments and
# blank lines aside. A change of the constraint needs a change here (and a new identity pin, tools/d2rbf_identity.py SDC_FRAGMENTS).
UNIV_FRAGMENT_CODE = (
    'if {$::TimeQuestInfo(nameofexecutable) eq "quartus_fit"} {',
    'set u1_ram_clk [get_clocks -nowarn {ic|mp|pll_inst|altera_pll_i|*[0].*|divclk}]',
    'd2_require [expr {[get_collection_size $sys_clk] == 1 && [get_collection_size $u1_ram_clk] == 1}] "clk_sys and clk_ram PLL output clocks (U1 A12)"',
    'set_clock_uncertainty -hold -add -enable_same_physical_edge -from $sys_clk -to $u1_ram_clk 0.050',
    'post_message -type info "U1: fitter hold margin request +0.050 ns on clk_sys -> clk_ram (A12)"',
    '}',
)
# lib/xfit HOLD_MULDIV (2026-12-08): the approved code of the fx-only fragment A13 (prep.PROFILE_SDC_FRAGMENT["fx"],
# experiments/FX-profile/fx_fit_hold.sdc), line for line, comments and blank lines aside; its ASSUMPTION id is a row of FX_README.
FX_FRAGMENT_CODE = (
    'if {$::TimeQuestInfo(nameofexecutable) eq "quartus_fit"} {',
    'set fx_md_dst [get_registers -nowarn {*|s32_v60_fx:v60|v2_core_fx:core|v2_muldiv:md|ma[*] *|s32_v60_fx:v60|v2_core_fx:core|v2_muldiv:md|mb[*]}]',
    'd2_require [expr {[get_collection_size $sys_clk] == 1 && [get_collection_size $fx_md_dst] > 0}] "clk_sys and the fx v2_muldiv operand registers ma / mb (FX A13)"',
    'set_min_delay -from $sys_clk -to $fx_md_dst 0.250',
    'post_message -type info "FX: fitter hold target 0.250 ns min delay clk_sys -> v2_muldiv ma / mb ([get_collection_size $fx_md_dst] registers) (A13)"',
    '}',
)
FX_README = ROOT / "experiments/FX-profile/XFIT.md"
U1_README = ROOT / "experiments/U1-universal/README.md"
# PROF (prof/a3-spec): the build profile of the rel configuration (main() sets it from --rel-profile; univ = the universal release top)
REL_PROFILE = "univ"
REL_TOPS = {"univ": "d2_core_top_rel.sv", "a3": "d2_core_top_a3.sv", "std": "d2_core_top_std.sv"}
REL_CFG_INST = {"univ": r"\bu1_board_cfg\s+cfg\s*\(", "a3": r"\bu1_board_cfg\s+#\(\.SCOPE_ONLY\(32'h83000C08\)\)\s+cfg\s*\(",
                "std": r"\bu1_board_cfg\s+#\(\.SCOPE_GUN\(1'b0\),\s*\.SCOPE_SEXT\(1'b0\)\)\s+cfg\s*\(",
                "fx": r"\bu1_board_cfg_fx\s+cfg\s*\(",
                "ana": r"\bu1_board_cfg_ana\s+cfg\s*\(",
                "std2": r"\bu1_board_cfg_std2\s+#\(\.SCOPE_ONLY\(32'h83000026\),\s*\.SCOPE_GUN\(1'b0\),\s*\.SCOPE_SEXT\(1'b0\)\)\s+cfg\s*\("}   # lib/ana: std2 = the generated u1_board_cfg_std2 (end of the std2 top)   # lib/ana: the generated u1_board_cfg_ana (defined at the end of the ana top)   # lib/xfit: fx = the generated u1_board_cfg_fx (defined at the end of the fx top)
# lib/xfit (profile fx, measurement-only fit job xfit): the fx top. Kept OUT of REL_TOPS on purpose: REL_TOPS is iterated for the "never
# another profile's top" list of univ / a3 / std, whose project-check output must stay byte-identical (experiments/FX-profile/XFIT.md).
REL_TOPS_ALL = dict(REL_TOPS, fx="d2_core_top_fx.sv", ana="d2_core_top_ana.sv", std2="d2_core_top_std2.sv")   # lib/ana: + ana (kept out of REL_TOPS as fx)
FX_CORE = "U1-universal/rtl/derived/s32_core_d2_fx.sv"
U1_CDC = "U1-universal/rtl/u1_cdc_word.sv"                # v050 INT-A (= lib/ana / lib/m32): the shared coherent multi-bit crossing (Codex CX6)
SRAM_DR = "U1-universal/rtl/derived/u1_sram_mode_dr.sv"   # v050 INT-A (= lib/ana / lib/m32): the drained SRAM mode switch (CX1 r2 #2; sram_mode_dr.py)
CDC_PROFS = ("std", "a3", "fx", "ana")   # v050 INT-A: the released profiles that compile u1_cdc_word (univ unchanged); release/s32-v0.5: + ana (lib/ana HW2)
SRAM_DR_PROFS = ("a3", "fx", "ana", "m32")   # v050 INT-A: a3 / fx (decoder accepts the external sprite RAM; std: SCOPE_SEXT 0; univ unchanged); lib/ana + lib/m32: ana / m32
_SRC_EDIT = {}   # selftest only (lib/ana Codex CX5 r1 #2): an edit of a generated RTL file's text for ONE tampered run; empty in every real check
def src_text(rel):
    t = (ROOT / "experiments" / rel).read_text()
    f = _SRC_EDIT.get(rel)
    return f(t) if f else t
ANA_CORE = "U1-universal/rtl/derived/s32_core_d2_ana.sv"   # lib/ana: the fx core variant + the port-G output (prof_derive.py CORE_ANA)
FXB = ("fx", "ana")   # lib/ana: the profiles on the fx CPU base (fx wrapper / core / sequencer / decoder, split store, U13S SDRAM, A13)
STD2_CORE = "U1-universal/rtl/derived/s32_core_d2_std2.sv"   # lib/ana: the universal core + the real V25's program fetch (prof_derive.py CORE_STD2)
PCORE = {"fx": FX_CORE, "ana": ANA_CORE, "std2": STD2_CORE}   # lib/ana: the core variant each fx-base profile compiles
FX_V60 = "U1-universal/rtl/derived/s32_v60_fx.sv"          # lib/xfit (U11): the generated CPU wrapper the fx core instantiates as v60
ANA_BUS = "U1-universal/rtl/derived/s32_v60_bus_fm_ana.sv"   # lib/ana HW2 lever 1: the posted-write adapter (prof_derive.py BUS_PW = lib/m32's)
M32_PWIN = "M32-profile/rtl/m32_post_win.sv"              # lever 1 (lib/m32 Codex CX1 r1 #1): no posted write into the VRAM register window
M32_RDRN = "M32-profile/rtl/m32_rst_drain.sv"             # lever 1 (lib/m32 Codex CX1 r1 #2): the CPU reset waits for a posted write
def _vnum(s):
    """A Verilog integer literal (32'h83000026, 1'b0, 32'd0, 'h1, 0, 1_000) as an int, else None (Codex CX7 r1 #1: anything else, an
    expression, a parameter name, x / z digits, a signed or real literal, is refused by the caller, never read as a default)."""
    s = s.strip()
    m = re.fullmatch(r"(\d[\d_]*)?\s*'\s*([hHdDbBoO])\s*([0-9a-fA-F_]+)", s)
    if m:
        try:
            v = int(m.group(3).replace("_", ""), {"h": 16, "d": 10, "b": 2, "o": 8}[m.group(2).lower()])
        except ValueError:
            return None
        return v & ((1 << int(m.group(1).replace("_", ""))) - 1) if m.group(1) else v
    return int(s.replace("_", "")) if re.fullmatch(r"\d[\d_]*", s) else None
def _strip_c(t):
    return re.sub(r"//[^\n]*", "", re.sub(r"/\*.*?\*/", "", t, flags=re.S))
def _split_top(s):
    """Split on the commas at parenthesis depth 0."""
    out, d, cur = [], 0, ""
    for ch in s:
        if ch == "(": d += 1
        elif ch == ")": d -= 1
        if ch == "," and d == 0: out.append(cur); cur = ""
        else: cur += ch
    return out + [cur]
SCOPE_PRM = ("SCOPE_ONLY", "SCOPE_GUN", "SCOPE_SEXT")
def top_cfg_scope(at, mod, why=None):
    """The compiled configuration scope of a derived top: decoder module `mod` (defined in the top) parameter defaults SCOPE_ONLY /
    SCOPE_GUN / SCOPE_SEXT, overridden by the top's ONE instance `mod #(...) cfg (`. Returns {only, gun, sext}, or None (the reason is
    appended to `why`) unless every parameter and override is accounted for (Codex CX7 r1 #1, fail-closed): comments removed first; any
    whitespace around names, parentheses and literals; each default and override a plain integer literal (sized or unsized), truncated
    to the parameter's declared width as elaboration does; refused: a defparam anywhere, a second instance, a positional or unknown or
    repeated override, an override value that is not a literal, a header parameter that is not one of the three."""
    why = [] if why is None else why
    t = _strip_c(at)
    if re.search(r"\bdefparam\b", t):
        why.append("defparam in the top"); return None
    hdr = re.search(r"\bmodule\s+" + mod + r"\s*#\s*\((.*?)\)\s*\(", t, re.S)
    insts = re.findall(r"(?m)^\s*" + mod + r"\s*(#\s*\((.*?)\))?\s*(\w+)\s*\(", t, re.S)
    if not hdr or len(insts) != 1 or insts[0][2] != "cfg":
        why.append(f"decoder header {'found' if hdr else 'not found'}, {len(insts)} instance(s) {[i[2] for i in insts]}"); return None
    prm, wid = {}, {}
    for it in _split_top(hdr.group(1)):
        m = re.fullmatch(r"\s*parameter\s*(\[\s*(\d+)\s*:\s*(\d+)\s*\])?\s*(\w+)\s*=\s*(.*?)\s*", it, re.S)
        if not m or m.group(4) not in SCOPE_PRM or m.group(4) in prm or _vnum(m.group(5)) is None:
            why.append(f"header parameter not accounted for: {it.strip()!r}"); return None
        w = abs(int(m.group(2)) - int(m.group(3))) + 1 if m.group(1) else 32
        wid[m.group(4)] = w; prm[m.group(4)] = _vnum(m.group(5)) & ((1 << w) - 1)
    ovr = insts[0][1]
    if ovr is not None and insts[0][0]:
        seen = set()
        for it in _split_top(ovr):
            m = re.fullmatch(r"\s*\.\s*(\w+)\s*\(\s*(.*?)\s*\)\s*", it, re.S)
            v = _vnum(m.group(2)) if m else None
            if not m or m.group(1) not in prm or m.group(1) in seen or v is None:
                why.append(f"instance override not accounted for: {it.strip()!r}"); return None
            seen.add(m.group(1)); prm[m.group(1)] = v & ((1 << wid[m.group(1)]) - 1)
    if set(prm) != set(SCOPE_PRM):
        why.append(f"decoder parameters {sorted(prm)}"); return None
    return dict(only=prm["SCOPE_ONLY"], gun=prm["SCOPE_GUN"], sext=prm["SCOPE_SEXT"])
def shipped_cfgs_ok(at, mod, prof, games):
    """Codex CX1 r2 #2 (lib/m32 T12 refused its own OutRunners configuration): EVERY shipped configuration of the profile
    (experiments/U1-universal/<games>/*.json, made into the slot by u1_cfg.py make()) is accepted (reason 0) by the reference decoder
    u1_cfg.decode run with the DERIVED TOP's compiled scope (top_cfg_scope: the decoder's parameter defaults and the top's instance
    parameters; the profile's model flags from u1_cfg.SCOPES[prof]). Returns (ok, detail)."""
    import importlib.util, json
    why = []
    sc = top_cfg_scope(at, mod, why)
    if sc is None:
        return False, "decoder scope not accounted for: " + "; ".join(why)
    spec = importlib.util.spec_from_file_location("u1_cfg_chk", ROOT / "experiments/U1-universal/u1_cfg.py")
    u = importlib.util.module_from_spec(spec); spec.loader.exec_module(u)
    u.SCOPES["_top"] = dict(u.SCOPES[prof], **sc)
    if prof == "ana":   # the model's descriptor list must be the top's scope_u terms (descriptor, word 6), so the model is the RTL's scope
        mt = re.search(r"\bmodule\s+" + mod + r"\b.*?\bendmodule\b", at, re.S)
        terms = {int(a, 16): int(b, 16) for a, b in re.findall(r"dsc\s*==\s*32'h([0-9A-Fa-f]+)\s*&&\s*w\[6\]\s*==\s*16'h([0-9A-Fa-f]+)", mt.group(0) if mt else "")}
        if terms != {k: v[0] for k, v in u.ANA_DESC.items()}:
            return False, f"the top's scope_u terms {terms} differ from u1_cfg.ANA_DESC"
    files = sorted((ROOT / "experiments/U1-universal" / games).glob("*.json"))
    bad = [f"{f.stem}: reason {r}" for f in files for r in [u.decode(u.make(json.loads(f.read_text())), "_top")[0]] if r != 0]
    return bool(files) and not bad, f"{len(files)} configs, scope {sc}; refused: {bad or 'none'}"
def sram_dr_ok(at):
    """Codex CX1 r2 #2: the top's SRAM mode switch is u1_sram_mode_dr (once) with w_pend = the work client's w_busy (xw_busy, driven
    by u1_sram_work_if sram_work), no unfixed u1_sram_mode instance, and rtl/derived/u1_sram_mode_dr.sv is sram_mode_dr.py's output."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("sram_mode_dr_chk", ROOT / "experiments/U1-universal/sram_mode_dr.py")
    g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)
    mi = re.findall(r"\bu1_sram_mode_dr\s+sram_mode\s*\((.*?)\);", at, re.S)
    return (len(mi) == 1 and re.search(r"\.w_pend\(\s*xw_busy\s*\)", mi[0]) is not None
            and re.search(r"\bu1_sram_mode\s+\w+\s*\(", at) is None
            and re.search(r"\bu1_sram_work_if\s+sram_work\s*\([^;]*?\.w_busy\(xw_busy\)", at, re.S) is not None
            and len(re.findall(r"\bxw_busy\b", at)) == 4   # declared; sram_work's w_busy; w_pend; the core's wram_ext_wbusy
            and src_text(SRAM_DR) == g.gen())
def drain_rst_ok(at):
    """lib/ana lever 1 (lib/m32's m32_rst_ok, Codex CX1 r1 #2): rst_r is set from rd_go only; rd_want carries every reset cause of the rel
    top (rp_vf_done, u1_ok, the work-RAM clear, u1_mhold among them), m32_rst_drain rdrain takes it (want = rd_want, busy = the adapter's
    pw_busy), and the core gets pw_hold / pw_busy."""
    # Codex CX5 r1 #2: the whole expression, every cause by name (the former [^;]* let the wave-RAM clear term be replaced by 1'b0)
    return (re.search(r"\bwire\s+rd_want\s*=\s*!vd_s\[1\]\s*\|\|\s*!reset_n_s\s*\|\|\s*!locked_s\s*\|\|\s*!\(\s*wv_clear_done\s*\|\|\s*wclr_to\s*\)\s*\|\|"
                      r"\s*!rp_vf_done\s*\|\|\s*!u1_ok\s*\|\|\s*!wram_clr_done\s*\|\|\s*u1_mhold\s*;", at) is not None
            and len(re.findall(r"\brd_want\b", at)) == 3   # declared once; read by rdrain and the rst_r branch only (no second driver)
            and re.search(r"\bm32_rst_drain\s+rdrain\s*\(\s*\.clk\(clk_sys\),\s*\.want\(rd_want\),\s*\.now\(!locked_s \|\| rst_r\),\s*\.busy\(pw_busy\),\s*\.go\(rd_go\),\s*\.hold\(rd_hold\)\s*\)", at) is not None
            and "if (rd_go) begin rst_r <= 1'b1;" in at and len(re.findall(r"\brst_r\s*<=\s*1'b1", at)) == 1
            and ".pw_hold(rd_hold), .pw_busy(pw_busy)," in at
            # Codex CX5 r2: the core's reset input is the drained rst_r alone (an `|| !reset_n_s` there would cut across the drain)
            and len(re.findall(r"\bs32_core\s+core\s*\(", at)) == 1
            and re.search(r"\bs32_core\s+core\s*\([^;]*?\.rst\(rst_r\),\s*\.video_rst\(vrst_r\),", at, re.S) is not None)
def _rst_port_only(dt):
    """s32_core's rst is its input port, neither redeclared nor assigned inside the module (Codex CX5 r2)."""
    m = re.search(r"\bmodule\s+s32_core\b.*?\bendmodule\b", dt, re.S)
    return (m is not None and re.search(r"(?m)^\s*input\s+rst\s*,", m.group(0)) is not None
            and not re.search(r"\bassign\s+rst\b|(?m:(?:^|;)\s*(?:wire|reg|logic)\b[^;\n]*\brst\s*(?:=|;|,))", m.group(0)))
def pw_core_ok(dt):
    """lib/ana lever 1 (Codex CX5 r1 #2): in the ana core, m32_post_win decodes the CPU's own address and its output is the posted-write
    adapter's post_en, driven by nothing else; the adapter's pw_hold / pw_busy are the core's ports (the top's m32_rst_drain)."""
    vb = (re.search(r"\bs32_v60_bus_fm\s*#\(\.FAST_EN\(`U10_FAST_EN\)\)\s*vbus\s*\(.*?\);", dt, re.S) or [""])[0]
    return (re.search(r"\bwire\s*\[23:0\]\s*u10_ca\s*=\s*c_addr\[23:0\]\s*;", dt) is not None
            and len(re.findall(r"\bm32_post_win\s+post_win\s*\(\s*\.a\(u10_ca\),\s*\.ok\(u10_post_ok\)\s*\)\s*;", dt)) == 1
            and len(re.findall(r"\bm32_post_win\b", dt)) == 1
            and ".post_en(u10_post_ok), .pw_hold(pw_hold), .pw_busy(pw_busy)," in vb and ".c_addr(c_addr)," in vb
            and ".clk(clk_sys), .ce(ce_cpu), .rst(rst), .fast(u10_fast_ok)," in vb   # Codex CX5 r2: the adapter's reset is the core's rst port
            and _rst_port_only(dt)
            and len(re.findall(r"\bu10_post_ok\b", dt)) == 3   # the wire, post_win's .ok, vbus's .post_en
            and len(re.findall(r"\.post_en\(", dt)) == 1)
FX_CORE_V2 = "U1-universal/rtl/derived/v2_core_fx.sv"      # lib/xfit (U12): the generated V2 core the wrapper instantiates as core
FX_SDRAM = "U1-universal/rtl/derived/sp_sdram_fx.sv"      # lib/xfit (U13S): sp_sdram + the render guard; sp_sdram.sv stays compiled (unused) in fx
FX_USEQ = "U1-universal/rtl/derived/v2_useq_fx.sv"         # lib/xfit (U12): its sequencer (useq), the split control store


def fx_cs_pair(proj, exp_sha, depth, lo=None):
    """lib/xfit (fx, U12 M10K) -> (ok, detail): the split store's two project files reproduce the pinned control-store image (sha256
    exp_sha). Both files: one LF-terminated hex word of one width per line; v2_cstore_hi.hex exactly depth - lo lines. An image of at
    most lo words: v2_cstore.hex IS the image (byte for byte) and every hi word is zero. A longer one: v2_cstore.hex has exactly lo
    words, and v2_cstore.hex followed by the first k hi words is the image for the k after which every hi word is zero (padding)."""
    lo = prep.CS_LO if lo is None else lo
    a_p, b_p = proj / "v2_cstore.hex", proj / prep.CS_HI_FILE
    if not a_p.is_file() or not b_p.is_file():
        return False, f"{'v2_cstore.hex' if not a_p.is_file() else prep.CS_HI_FILE} missing"
    A, B = a_p.read_bytes(), b_p.read_bytes()
    try:
        a, b = A.decode("ascii").split("\n"), B.decode("ascii").split("\n")
    except UnicodeDecodeError:
        return False, "not ASCII"
    if a[-1] != "" or b[-1] != "":
        return False, "a file does not end with a line feed"
    a, b = a[:-1], b[:-1]
    w = len(a[0]) if a else 0
    if not a or any(len(x) != w or not re.fullmatch(r"[0-9a-fA-F]+", x) for x in a + b):
        return False, f"not one hex word of width {w} per line in both files"
    if len(b) != depth - lo:
        return False, f"{prep.CS_HI_FILE} has {len(b)} lines, want {depth - lo}"
    if len(a) > lo:
        return False, f"v2_cstore.hex has {len(a)} lines > {lo}"
    zero = "0" * w
    if len(a) < lo:
        if any(x != zero for x in b):
            return False, f"image of {len(a)} words <= {lo} but {sum(x != zero for x in b)} non-zero word(s) in {prep.CS_HI_FILE}"
        if hashlib.sha256(A).hexdigest() != exp_sha:
            return False, "v2_cstore.hex != the pinned image"
        return True, f"image {len(a)} words <= {lo}: v2_cstore.hex == the pinned image, {len(b)} zero words in {prep.CS_HI_FILE}"
    kmin = len(b)
    while kmin and b[kmin - 1] == zero:
        kmin -= 1
    for k in range(kmin, len(b) + 1):
        if hashlib.sha256(A + "".join(x + "\n" for x in b[:k]).encode()).hexdigest() == exp_sha:
            return True, f"image {lo + k} words: v2_cstore.hex + the first {k} words of {prep.CS_HI_FILE} == the pinned image, {len(b) - k} zero words of padding"
    return False, f"v2_cstore.hex + {prep.CS_HI_FILE} (minus zero padding) != the pinned image"


def fx_seq_ok(words, seq):
    """lib/xfit U12 (LIB-U12 review r1 #2), independent of u11_image_check.py -> (ok, detail): the control-store words (hex strings) match
    the compiled sequencer form. Microword layout: NXT = bits 2:0, JADDR = bits 19:8. SEQ_FX 1: at least one dispatch word (NXT 5)
    and every one carries a non-zero JADDR (its interrupt target; an image without sq has 0 and hangs on the first interrupt).
    SEQ_FX 0: every dispatch word has JADDR 0 (the shared sequencer ignores it; an sq image there would lose its interrupt entry)."""
    ws = [int(x, 16) for x in words]
    d5 = [i for i, w in enumerate(ws) if w & 7 == 5]
    tg = [(ws[i] >> 8) & 0xFFF for i in d5]
    if seq == 1:
        ok = bool(d5) and all(tg)
    elif seq == 0:
        ok = bool(d5) and not any(tg)
    else:
        return False, f"SEQ_FX {seq!r} is not 0 / 1"
    return ok, (f"SEQ_FX {seq}: {len(d5)} dispatch word(s), {sum(1 for t in tg if t)} with an interrupt target"
                + ("" if ok else " (MISMATCH: " + ("an image without sq under SEQ_FX 1" if seq else "an sq image under SEQ_FX 0") + ")"))


def fx_sdc_ok(got, shared, profile):
    """lib/xfit: True iff got == shared with exactly the profile's counted replacements (prepare_quartus_d2.PROFILE_SDC_SUBST), checked
    independently of prepare's own function: every replacement's source text occurs exactly its count in shared and not at all in got,
    its target occurs exactly its count in got (and nowhere in shared), and undoing the replacements gives shared back byte for byte."""
    subst = prep.PROFILE_SDC_SUBST.get(profile)
    if not subst:
        return False
    back = got
    for a, b, n in subst:
        a, b = a.encode(), b.encode()
        if shared.count(a) != n or shared.count(b) or got.count(b) != n or got.count(a):
            return False
        back = back.replace(b, a)
    return back == shared   # fx: prof_derive.py's core variant (the univ core + fx_pr_hold), instead of the univ core


# lib/xfit U13S (LIB-U13S r1 #1): the fx top instantiates the generated sp_sdram_fx (sp_sdram + the render guard) as sdram, with the
# guard parameters from the top's U13S_* defines and two extra connections; everything else is the sp top's instance (p3 tied off).
FX_SDRAM_HDR = re.compile(r"\bsp_sdram_fx\s*#\(\s*\.RG_EN\(`U13S_RG_EN\),\s*\.RG_BUDGET\(`U13S_RG_BUDGET\),\s*\.RG_AGE\(`U13S_RG_AGE\)\s*\)\s*sdram\s*\(")
FX_RG_CONN = ".rg_busy(tm_busy), .rg_lstart(tm_lstart)"
FX_RG_DEFAULTS = {"U13S_RG_EN": "1'b1", "U13S_RG_BUDGET": "1024", "U13S_RG_AGE": "1024"}


def fx_sdram_inst(at, spt):
    """(ok, detail): the fx top text at (comments stripped) holds exactly one sp_sdram_fx #(RG_EN/RG_BUDGET/RG_AGE from the U13S_*
    defines) sdram instance and no plain sp_sdram sdram instance; its connections minus FX_RG_CONN equal the sp top spt's sp_sdram
    instance (whitespace-normalised; p3 tied off); the defines' defaults are FX_RG_DEFAULTS."""
    norm = lambda t: re.sub(r"\s+", " ", t).strip()
    hdrs = list(FX_SDRAM_HDR.finditer(at))
    plain = re.findall(r"\bsp_sdram\s+sdram\s*\(", at)
    sp = re.search(r"\bsp_sdram\s+sdram\s*\((.*?)\n\);", spt, re.S)
    if len(hdrs) != 1 or plain or not sp:
        return False, f"{len(hdrs)} sp_sdram_fx sdram instance(s) with the U13S parameters, {len(plain)} plain sp_sdram sdram instance(s)"
    body = re.match(r"(.*?)\n\);", at[hdrs[0].end():], re.S)
    if not body:
        return False, "sp_sdram_fx instance not closed"
    b = norm(body.group(1))
    want_b = norm(sp.group(1))
    if not b.endswith(", " + FX_RG_CONN) or b.count(".rg_") != 2:
        return False, f"the render-guard connections are not exactly {FX_RG_CONN!r} at the end"
    if b[:-len(", " + FX_RG_CONN)] != want_b:
        return False, "the connections other than the render guard's differ from the sp top's sp_sdram instance"
    if ".p3_req(1'b0), .p3_addr(24'd0), .p3_dout(), .p3_ack()," not in norm(body.group(1)) + ",":
        return False, "p3 not tied off"
    bad = [k for k, v in FX_RG_DEFAULTS.items() if not re.search(r"`ifndef\s+" + k + r"\s+`define\s+" + k + r"\s+" + re.escape(v) + r"\s+`endif", at)]
    if bad:
        return False, f"guard default(s) not {FX_RG_DEFAULTS}: {bad}"
    return True, f"sp_sdram_fx sdram (RG_EN {FX_RG_DEFAULTS['U13S_RG_EN']}, RG_BUDGET {FX_RG_DEFAULTS['U13S_RG_BUDGET']}, RG_AGE {FX_RG_DEFAULTS['U13S_RG_AGE']}) == the sp top's instance + {FX_RG_CONN}"


def sdc_code(text):
    """(code lines, comment lines ending in a backslash): Tcl comment and blank lines dropped, whitespace stripped."""
    lines = [l.strip() for l in text.splitlines()]
    return [l for l in lines if l and not l.startswith("#")], [l for l in lines if l.startswith("#") and l.endswith("\\")]


def strip_c(text):
    return re.sub(r"//[^\n]*", "", re.sub(r"/\*.*?\*/", "", text, flags=re.S))


def expand(qfile, base, out):
    """(name, resolved path or raw value, from-file, raw) for every assignment, QIP_FILEs followed."""
    qfile = Path(qfile)
    if not qfile.is_file():
        out.append(("MISSING_QIP", qfile, qfile, str(qfile)))
        return
    for line in qfile.read_text(errors="replace").splitlines():
        m = ASSIGN.match(line)
        if not m:
            continue
        name, val = m.group(1), m.group(2).strip()
        j = JOIN.fullmatch(val)
        p = (qfile.parent / j.group(1).strip().strip('"')) if j else (base / val.strip('"'))
        out.append((name, Path(p), qfile, val))
        if name == "QIP_FILE":
            expand(Path(p), base, out)


def sram_dr_ok(at):
    """v050 INT-A (lib/ana's, Codex CX1 r2 #2): the top's SRAM mode switch is u1_sram_mode_dr (once) with w_pend = the work client's w_busy
    (xw_busy, driven by u1_sram_work_if sram_work), no unfixed u1_sram_mode instance, and rtl/derived/u1_sram_mode_dr.sv is sram_mode_dr.py's output."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("sram_mode_dr_chk", ROOT / "experiments/U1-universal/sram_mode_dr.py")
    g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)
    mi = re.findall(r"\bu1_sram_mode_dr\s+sram_mode\s*\((.*?)\);", at, re.S)
    return (len(mi) == 1 and re.search(r"\.w_pend\(\s*xw_busy\s*\)", mi[0]) is not None
            and re.search(r"\bu1_sram_mode\s+\w+\s*\(", at) is None
            and re.search(r"\bu1_sram_work_if\s+sram_work\s*\([^;]*?\.w_busy\(xw_busy\)", at, re.S) is not None
            and len(re.findall(r"\bxw_busy\b", at)) == 4   # declared; sram_work's w_busy; w_pend; the core's wram_ext_wbusy
            and src_text(SRAM_DR) == g.gen())


def run_checks(proj, tpl, seed=None, pin=None, config="fit"):
    """-> list of (id, ok, message). seed: the request seed (None = only run.json's is checked). pin: a microcode pin file
    (None = BASELINE_S2.md section 9)."""
    res = []

    def check(cid, ok, msg):
        res.append((cid, bool(ok), msg))

    proj = Path(proj).resolve()
    tpl = Path(tpl).resolve()
    qsf_p = proj / "ga2_d2.qsf"
    if not qsf_p.is_file():
        check("C2", False, f"{qsf_p} exists")
        return res
    qsf = qsf_p.read_bytes().decode()
    qsf_lines = qsf.replace("\r", "").splitlines()
    items = []
    expand(qsf_p, proj, items)
    run = {}
    try:
        run = json.loads((proj / "run.json").read_text())
    except Exception as e:                                           # noqa: BLE001
        check("C11", False, f"run.json readable ({e})")
    qips = [p for n, p, _, _ in items if n == "QIP_FILE" and p.is_file()]
    d2qip = proj / "d2_core.qip"

    # ---- C1 macros / search paths
    in_qip = [(n, q.name) for n, _p, q, _r in items if n in ("VERILOG_MACRO", "SEARCH_PATH") and q.suffix == ".qip"]
    check("C1", not in_qip, f"C1 no VERILOG_MACRO / SEARCH_PATH in any QIP{': ' + str(in_qip) if in_qip else ''}")
    macros = re.findall(r'^set_global_assignment -name VERILOG_MACRO "([^"]+)"\s*$', "\n".join(qsf_lines), re.M)
    up = (ROOT / "references/s32/Arcade-SegaSystem32.qsf").read_text()
    up_macros = set(re.findall(r'^set_global_assignment -name VERILOG_MACRO "([^"]+)"\s*$', up, re.M))
    want = ["SYNTHESIS=1"] + list(run.get("macros", ["SYNTHESIS=1"])[1:]) if run else ["SYNTHESIS=1"]
    check("C1", "SYNTHESIS=1" in macros and "SYNTHESIS=1" in up_macros,
          "C1 QSF defines SYNTHESIS=1 (upstream's own line, which is also in upstream's Arcade-SegaSystem32.qsf)")
    check("C1", macros == want and len(set(macros)) == len(macros) and set(macros) <= up_macros
          and not any(m.startswith("MISTER_") for m in macros),
          f"C1 QSF macros {macros} == SYNTHESIS=1 + upstream's recorded in run.json, once each, all from upstream, no MISTER_*")

    # ---- C2 paths
    files, notes = [], []
    for n, p, _src, raw in items:
        if n == "MISSING_QIP":
            files.append((n, p))
            continue
        if not n.endswith("_FILE") or raw.strip('"') in ("ON", "OFF"):
            continue
        if n == "PRE_FLOW_SCRIPT_FILE":
            p = (proj / raw.strip('"').split(":", 1)[1]).resolve()
        if n == "MISC_FILE" and not p.exists():
            notes.append(p.name)
            continue
        files.append((n, p))
    missing = [str(p) for n, p in files if not p.exists()]
    check("C2", not missing, f"C2 {len(files)} source/QIP/SDC/script paths resolve" + (f": missing {missing[:3]}" if missing else ""))
    search = [p for n, p, _, _ in items if n == "SEARCH_PATH"]
    check("C2", search and all(p.is_dir() for p in search), f"C2 {len(search)} SEARCH_PATHs exist")
    inc_missing = []
    for n, p in files:
        if p.suffix in (".sv", ".v", ".svh") and p.exists():
            for inc in re.findall(r'^\s*`include\s+"([^"]+)"', p.read_text(errors="replace"), re.M):
                if not any((d / inc).exists() for d in [p.parent] + search):
                    inc_missing.append(f"{p.name}: {inc}")
    check("C2", not inc_missing, "C2 every `include resolves" + (f": {inc_missing[:3]}" if inc_missing else ""))
    ours = {m.group(1) for m in (ASSIGN.match(l) for l in d2qip.read_text().splitlines()) if m} if d2qip.is_file() else None
    check("C2", ours is not None and ours <= ALLOWED_QIP_NAMES,
          f"C2 d2_core.qip uses only {sorted(ALLOWED_QIP_NAMES)} (has {sorted(ours) if ours is not None else 'no file'})")
    qtext = d2qip.read_text() if d2qip.is_file() else ""
    absq = [l for l in qsf_lines + qtext.splitlines() if ASSIGN.match(l) and re.search(r'"/|\s/(Users|home|build|opt|private|var)/', l)]
    check("C2", not absq, "C2 no absolute paths in the QSF or d2_core.qip" + (f": {absq[:2]}" if absq else ""))

    # ---- C3 template files
    forbidden = ("core/core_top.v", "core/mf_pllbase", "stp1.stp", "SLD_FILE", "core/core_bridge_cmd.v")
    bad = [l for l in qsf_lines if not l.lstrip().startswith("#") and any(f in l for f in forbidden)]
    check("C3", not bad, "C3 no template core files / SignalTap files in the QSF" + (f": {bad[:2]}" if bad else ""))
    leftovers = [f for f in ("core/core_top.v", "core/mf_pllbase.v", "core/mf_pllbase.qip", "core/stp1.stp", "core/core_bridge_cmd.v")
                 if (proj / f).exists()]
    check("C3", not leftovers, f"C3 no template core files in the project dir{': ' + str(leftovers) if leftovers else ''}")
    same = (proj / "core_bridge_cmd.v").is_file() and (proj / "core_bridge_cmd.v").read_bytes() == (tpl / "core/core_bridge_cmd.v").read_bytes()
    tfiles = sorted(p.relative_to(tpl / "apf").as_posix() for p in (tpl / "apf").rglob("*") if p.is_file() and p.name != ".DS_Store")
    pfiles = sorted(p.relative_to(proj / "apf").as_posix() for p in (proj / "apf").rglob("*") if p.is_file()) if (proj / "apf").is_dir() else []
    ovf = {}   # v0.3.0: apf/<file> -> the verified overlay bytes, for the configurations that use the APF overlay (rel)
    if config in prep.apf_overlay.CONFIGS:
        oerr = prep.apf_overlay.verify(tpl, quiet=True)
        check("C3", not oerr, "C3 the APF overlay verifies against the pinned template (template + declared insertions only, apf_overlay.py)"
              + (f": {oerr[0]}" if oerr else ""))
        # the same canonical overlay files apply() copies (Codex V030 r1 #2), for exactly the declared destinations
        ovf = {Path(f).relative_to("apf").as_posix(): prep.apf_overlay.overlay_path(f).read_bytes() for f in prep.apf_overlay.INSERTIONS}
    apf_same = tfiles == pfiles and all((proj / "apf" / f).read_bytes() == ovf.get(f, (tpl / "apf" / f).read_bytes()) for f in tfiles)
    check("C3", same and apf_same, f"C3 core_bridge_cmd.v and apf/ ({len(tfiles)} files) byte-identical to the template's"
          + (f", except {sorted(ovf)} == the verified overlay" if ovf else ""))

    # ---- C4 SDC
    sdc_items = [p for n, p in files if n == "SDC_FILE"]
    check("C4", [p.name for p in sdc_items] == ["apf_constraints.sdc"] and sdc_items and sdc_items[0].parent == proj / "apf",
          f"C4 the only SDC_FILE is apf/apf_constraints.sdc ({[str(p.relative_to(proj)) if proj in p.parents else str(p) for p in sdc_items]})")
    core_sdc = proj / "core" / "core_constraints.sdc"
    src_sdc = HERE / "d2_core_constraints.sdc"
    frag_p = ROOT / prep.UNIV_SDC_FRAGMENT
    if config in ("au3", "rel"):
        base_b, app_b, app3_b = src_sdc.read_bytes(), (HERE / "d2_au_constraints.sdc").read_bytes(), (HERE / "d2_au3_constraints.sdc").read_bytes()
        fr_b = frag_p.read_bytes() if config == "rel" and frag_p.is_file() else b""
        got_b = core_sdc.read_bytes() if core_sdc.is_file() else b""
        if config == "rel" and REL_PROFILE in prep.PROFILE_SDC_SUBST:   # lib/xfit (fx): exactly the counted replacements of prepare_quartus_d2.py, nothing else
            pf = prep.PROFILE_SDC_FRAGMENT.get(REL_PROFILE)             # HOLD_MULDIV: then exactly the profile fragment (A13), byte for byte
            pf_b = (ROOT / pf).read_bytes() if pf and (ROOT / pf).is_file() else None
            body = got_b[:-len(pf_b)] if pf_b and got_b.endswith(pf_b) else (None if pf else got_b)
            check("C4", body is not None and fx_sdc_ok(body, base_b + app_b + app3_b + fr_b, REL_PROFILE) and frag_p.is_file(),
                  f"C4 rel {REL_PROFILE}: core/core_constraints.sdc == the rel SDC (base + au + au3 + {prep.UNIV_SDC_FRAGMENT}) with exactly "
                  + "; ".join(f"{n} x {a!r} -> {b!r}" for a, b, n in prep.PROFILE_SDC_SUBST[REL_PROFILE]) + " and no other byte changed"
                  + (f", then {pf} byte for byte" if pf else ""))
        else:
            check("C4", got_b == base_b + app_b + app3_b + fr_b and got_b.startswith(base_b + app_b) and (config != "rel" or frag_p.is_file()),
                  f"C4 {config}: core/core_constraints.sdc == pocket/d2_core_constraints.sdc + pocket/d2_au_constraints.sdc + pocket/d2_au3_constraints.sdc"
                  + (f" + {prep.UNIV_SDC_FRAGMENT}" if config == "rel" else "") + " (byte for byte)")
        app_t = re.sub(r"#[^\n]*", "", (app_b + app3_b).decode(errors="replace"))
        check("C4", not re.search(r"\b(create_clock|create_generated_clock|derive_pll_clocks|read_sdc|set_clock_groups|set_false_path|set_clock_uncertainty|set_max_delay|set_min_delay|remove_\w+|reset_\w+)\b", app_t),
              f"C4 {config}: the two appendices create / remove no clock, clock group, false path, delay override or fitter-only setting")
    elif config == "au":
        base_b, app_b = src_sdc.read_bytes(), (HERE / "d2_au_constraints.sdc").read_bytes()
        got_b = core_sdc.read_bytes() if core_sdc.is_file() else b""
        check("C4", got_b == base_b + app_b and got_b.startswith(base_b),
              "C4 au: core/core_constraints.sdc == pocket/d2_core_constraints.sdc (byte-for-byte prefix) + pocket/d2_au_constraints.sdc")
        app_t = re.sub(r"#[^\n]*", "", app_b.decode(errors="replace"))
        check("C4", not re.search(r"\b(create_clock|create_generated_clock|derive_pll_clocks|read_sdc|set_clock_groups|set_false_path|set_clock_uncertainty|set_max_delay|set_min_delay|remove_\w+|reset_\w+)\b", app_t),
              "C4 au: the appendix creates / removes no clock, clock group, false path, delay override or fitter-only setting")
    else:
        want_sdc = src_sdc.read_bytes() + (frag_p.read_bytes() if config == "univ" and frag_p.is_file() else b"")
        check("C4", core_sdc.is_file() and core_sdc.read_bytes() == want_sdc and (config != "univ" or frag_p.is_file()),
              "C4 core/core_constraints.sdc == pocket/d2_core_constraints.sdc" + (f" + {prep.UNIV_SDC_FRAGMENT} (univ only)" if config == "univ" else ""))
    sdcs = sorted(p.relative_to(proj).as_posix() for p in proj.rglob("*.sdc"))
    check("C4", sdcs == ["apf/apf_constraints.sdc", "core/core_constraints.sdc"], f"C4 the project holds exactly these SDC files: {sdcs}")
    reads = []
    for s in sdcs:
        reads += [(s, r) for r in re.findall(r'^\s*read_sdc\s+"?([^"\s]+)"?', (proj / s).read_text(errors="replace"), re.M)]
    check("C4", reads == [("apf/apf_constraints.sdc", "core/core_constraints.sdc")] and (proj / "core/core_constraints.sdc").is_file(),
          f"C4 read_sdc appears once (apf -> core/core_constraints.sdc): {reads}")
    ctext = re.sub(r"#[^\n]*", "", core_sdc.read_text(errors="replace")) if core_sdc.is_file() else ""
    check("C4", not re.search(r"\b(create_clock|derive_pll_clocks|read_sdc)\b", ctext),
          "C4 core SDC does not create base clocks, call derive_pll_clocks or read_sdc (apf's SDC does)")

    # ---- C5 device / conventions
    def g(name):
        m = re.findall(rf'^set_global_assignment -name {name}\s+"?([^"\r\n]+?)"?\s*$', "\n".join(qsf_lines), re.M)
        return m
    check("C5", g("FAMILY") == ["Cyclone V"] and g("DEVICE") == ["5CEBA4F23C8"] and g("TOP_LEVEL_ENTITY") == ["apf_top"],
          f"C5 FAMILY {g('FAMILY')} DEVICE {g('DEVICE')} TOP {g('TOP_LEVEL_ENTITY')}")
    check("C5", g("MIN_CORE_JUNCTION_TEMP") == ["0"] and g("MAX_CORE_JUNCTION_TEMP") == ["85"],
          f"C5 junction {g('MIN_CORE_JUNCTION_TEMP')}..{g('MAX_CORE_JUNCTION_TEMP')} C, each set once")
    check("C5", g("ENABLE_SIGNALTAP") == ["OFF"] and g("GENERATE_RBF_FILE") == ["ON"], "C5 SignalTap off (once), RBF generation on")
    check("C5", g("QIP_FILE").count("d2_core.qip") == 1 and g("QIP_FILE").count("apf/apf.qip") == 1 and len(g("SEED")) == 1,
          "C5 QIP_FILE d2_core.qip and apf/apf.qip once each, one SEED")
    check("C5", (proj / "ga2_d2.qpf").is_file() and 'PROJECT_REVISION = "ga2_d2"' in (proj / "ga2_d2.qpf").read_text(), "C5 ga2_d2.qpf names revision ga2_d2")

    # ---- C6 I/O
    sram_std = [l for l in qsf_lines if re.match(r'set_instance_assignment -name IO_STANDARD "3\.3-V LVTTL" -to sram_', l)]
    sram_cmos = [l for l in qsf_lines if re.match(r'set_instance_assignment -name IO_STANDARD "3\.3-V LVCMOS" -to sram_', l)]
    check("C6", len(sram_std) == d2_pocket_io.EXPECTED_SRAM_STD_LINES and not sram_cmos,
          f"C6 {len(sram_std)} sram_* 3.3-V LVTTL lines (expected {d2_pocket_io.EXPECTED_SRAM_STD_LINES}), {len(sram_cmos)} LVCMOS on sram_*")
    app = [l for l in d2_pocket_io.APPEND.splitlines() if l.startswith("set_instance_assignment")]
    present = [qsf_lines.count(l) for l in app]
    check("C6", len(app) == 12 and present == [1] * 12, f"C6 d2_pocket_io's {len(app)} appended lines present once each ({present})")
    loc = lambda lines: sorted(l.strip() for l in lines if l.startswith("set_location_assignment"))
    tq = (tpl / "ap_core.qsf").read_bytes().decode().replace("\r", "").splitlines()
    check("C6", loc(qsf_lines) == loc(tq) and len(loc(tq)) > 100, f"C6 {len(loc(qsf_lines))} pin locations == template's ({len(loc(tq))})")
    try:
        kept = [l for l in (tpl / "ap_core.qsf").read_bytes().decode().splitlines(keepends=True) if not any(d in l for d in prep.DROP)]
        expect_head = d2_pocket_io.apply("".join(kept)).replace("\r\n", "\n").replace("\n", "\r\n")
        check("C6", qsf.startswith(expect_head), "C6 the QSF begins with d2_pocket_io.apply(template minus core files), byte for byte (CRLF-normalised)")
        check("C6", qsf.count("\n") == qsf.count("\r\n") and qsf.endswith("\r\n"), "C6 the QSF uses CRLF line endings throughout (no bare LF)")
    except SystemExit as e:
        check("C6", False, f"C6 d2_pocket_io.apply on the template: {e}")
    # the synthesis-settings experiment (synth_settings.py; prepare_quartus_d2.py --synth-set): only the PRODUCTION set is a device
    # configuration. A project made with an experimental set is refused here by name (the byte comparison above refuses it too).
    sset = synth_settings.which_set(qsf)
    check("C6", sset == synth_settings.PRODUCTION,
          f"C6 synthesis settings are the production set ({', '.join(f'{k} {v}' for k, v in synth_settings.BASE.items())}): the QSF reads as "
          f"{'set ' + repr(sset) if sset else 'no known set ' + repr(synth_settings.qsf_values(qsf))}"
          + ("" if sset == synth_settings.PRODUCTION else " (EXPERIMENT: not a release configuration)"))

    # ---- C7 PLL
    srcs = [p for n, p in files if p.is_file() and p.suffix in (".v", ".sv")]
    plls = []
    for p in srcs:
        t = strip_c(p.read_text(errors="replace"))
        plls += [(p, m.start()) for m in re.finditer(r"\baltera_pll\s*#\s*\(", t)]
    check("C7", len(plls) == 1 and plls[0][0].name == "mf_pll_ga2.v", f"C7 exactly one altera_pll instance, in mf_pll_ga2.v ({[p.name for p, _ in plls]})")
    if len(plls) == 1:
        t = strip_c(plls[0][0].read_text())
        nclk = re.search(r"\.number_of_clocks\s*\(\s*(\d+)\s*\)", t)
        fr = {int(i): float(f) for i, f in re.findall(r'\.output_clock_frequency(\d+)\s*\(\s*"([\d.]+) MHz"\s*\)', t)}
        used = [fr.get(i, -1) for i in range(5)]
        unused = [fr.get(i, -1) for i in range(5, 18)]
        check("C7", nclk and int(nclk.group(1)) == 5 and all(f > 0 for f in used) and all(f == 0 for f in unused),
              f"C7 PLL number_of_clocks {nclk.group(1) if nclk else None}, outputs 0-4 {used} MHz, 5-17 all 0 MHz")
        ok, best = pll_feasible(used) if all(f > 0 for f in used) else (False, -1)
        check("C7", ok, "C7 PLL outputs share one VCO in 600-1300 MHz within 10 ppm" + (f" (a common VCO exists, e.g. {best:.3f} MHz)" if ok else f" (closest {best} ppm)"))
    # ---- C8 microcode
    try:
        exp = prep.expected_hashes(pin)
    except SystemExit as e:
        exp = None
        check("C8", False, f"C8 expected microcode hashes unavailable: {e}")
    sh = lambda f: hashlib.sha256((proj / f).read_bytes()).hexdigest() if (proj / f).is_file() else None
    got = {"m1_cstore.hex": sh("v2_cstore.hex"), "m1_dispatch.hex": sh("v2_dispatch.hex"), "m1_mode.hex": sh("v2_mode.hex"),
           "microcode.bin": sh("microcode.bin")}
    fx8 = config == "rel" and REL_PROFILE in FXB       # lib/xfit U12 (lib/ana: + ana): fx's store is two files (v2_cstore.hex + v2_cstore_hi.hex)
    hi8 = (proj / prep.CS_HI_FILE).exists()
    if exp is not None:
        k8 = [k for k in got if not (fx8 and k == "m1_cstore.hex")]
        check("C8", all(got[k] == exp[k] for k in k8) and (fx8 or not hi8),
              f"C8 {'v2_dispatch/mode.hex' if fx8 else 'v2_cstore/dispatch/mode.hex'} and microcode.bin sha256 == {'BASELINE_S2.md section 9' if pin is None else 'the pin (microcode.bin: BASELINE_S2.md)'}" +
              "".join(f"; {k} MISMATCH" for k in k8 if got[k] != exp[k]) + (f"; {prep.CS_HI_FILE} present (fx only)" if hi8 and not fx8 else ""))
        if fx8:
            try:
                depth8 = prep.fx_store_shape(macros)[0]
                ok8, det8 = fx_cs_pair(proj, exp["m1_cstore.hex"], depth8)
            except SystemExit as e:
                ok8, det8 = False, str(e)
            check("C8", ok8, f"C8 fx: v2_cstore.hex + {prep.CS_HI_FILE} reproduce the pinned m1_cstore.hex ({det8})")
            try:   # LIB-U12 r1 #2: the image against the project's sequencer form (QSF macro, else the wrapper default)
                seq8, src8 = prep.fx_seq(macros)
                img8 = [x for f in ("v2_cstore.hex", prep.CS_HI_FILE) if (proj / f).is_file() for x in (proj / f).read_text().split()]
                okq, detq = fx_seq_ok(img8, seq8)
            except (SystemExit, ValueError) as e:
                okq, detq, src8 = False, str(e), "?"
            check("C8", okq, f"C8 fx: the image matches the compiled sequencer form ({src8}; {detq})")

    # ---- C9 configuration
    listed = [str(p) for n, p in files if n in ALLOWED_QIP_NAMES and p.exists()]
    has = lambda tail: sum(1 for x in listed if x.endswith(tail))
    # lib/ana std2 (fit 50478367725: Quartus error 10228, s32_v25_internal_dmem declared in s32_v25_cpu.sv AND s32_v25_cpu_std2.sv; the
    # simulator only warns): no Verilog / SystemVerilog module may be defined in two compiled files (one file's `ifdef alternatives count once)
    mdef = {}
    for x in listed:
        if x.endswith((".v", ".sv")):
            for mn in set(re.findall(r"(?m)^\s*(?:macro)?module\s+(\w+)", strip_c(Path(x).read_text(errors="replace")))):
                mdef.setdefault(mn, []).append(Path(x).name)
    dup = {k: v for k, v in mdef.items() if len(v) > 1}
    check("C9", not dup, f"C9 every compiled module defined in one file only ({len(mdef)} modules)" + "".join(f"; {k} in {', '.join(v)}" for k, v in sorted(dup.items())))
    if config == "au":
        want1 = ("D2-pocket-top/rtl/derived/s32_core_d2_sp.sv", "D2-pocket-top/rtl/derived/s32_soundsys_d2_au.sv", "D2-pocket-top/rtl/derived/s32_sprite_d2.sv",
                 "SP-sprite-path/rtl/derived/sp_sdram.sv", "SP-sprite-path/rtl/sp_fb_sdram.sv", "SP-sprite-path/rtl/sp_spriteram_win.sv",
                 "D2-pocket-top/rtl/derived/d2_core_top_au.sv", "D2-pocket-top/rtl/derived/d2_load_wq4.sv", "D2-pocket-top/rtl/derived/d2_slot_verify4.sv",
                 "D2-pocket-top/rtl/derived/d2_diag_band_au.sv", "D2-pocket-top/rtl/d2_wave_psram.sv", "D2-pocket-top/rtl/third_party/sync_fifo.sv",
                 "D2-pocket-top/rtl/third_party/sound_i2s.sv", "references/s32/rtl/audio/s32_audio_ce.sv", "references/s32/rtl/audio/s32_rf5c68.sv",
                 "references/s32/rtl/audio/s32_audio_mix.sv", "references/s32/rtl/audio/T80/T80s.vhd", "references/s32/rtl/audio/T80/T80.vhd")
        want0 = ("derived/s32_core_d2_fit.sv", "F2-fullchip/rtl/f2_xram_standin.sv", "D2-pocket-top/rtl/d2_core_top.sv", "rtl/p1_load_wq.sv",
                 "rtl/d2_slot_verify.sv", "references/s32/rtl/mem/sdram.sv", "references/s32/rtl/video/s32_sprite.sv",
                 "D2-pocket-top/rtl/derived/d2_core_top_sp.sv", "D2-pocket-top/rtl/derived/d2_load_wq3.sv", "D2-pocket-top/rtl/derived/d2_slot_verify3.sv",
                 "D2-pocket-top/rtl/d2_diag_band.sv", "t80s_ghdl.v", "D2-pocket-top/rtl/derived/s32_soundsys_d2.sv")
        check("C9", all(has(w) == 1 for w in want1) and all(has(w) == 0 for w in want0),
              "C9 au compiled once each: " + ", ".join(Path(w).name for w in want1) + "; not compiled: " + ", ".join(Path(w).name for w in want0)
              + "".join(f"; {Path(w).name} x{has(w)}" for w in want1 if has(w) != 1) + "".join(f"; {Path(w).name} x{has(w)} (must be 0)" for w in want0 if has(w)))
        check("C9", has("derived/s32_core_d2.sv") == 0 and has("references/s32/rtl/s32_core.sv") == 0 and has("rtl/audio/s32_soundsys.sv") == 0
              and has("cpu/v60/s32_v60.sv") == 0 and has("d2_v60_hw.sv") == 1,
              "C9 not compiled: the s2 core, upstream s32_core / s32_soundsys / s32_v60 (V2 wrapper d2_v60_hw.sv is)")
        dt = strip_c((D2 / "rtl/derived/s32_core_d2_sp.sv").read_text())
        n_sp = len(re.findall(r"\bsp_spriteram_win\b[^;]*?\)\s*sprite_ram\s*\(", dt, re.S))
        check("C9", n_sp == 1 and not re.search(r"\bwork_ram\b", dt) and "s32_big_dpram" not in dt,
              f"C9 au core (= the sp core): sprite_ram = sp_spriteram_win ({n_sp}x), no work_ram, no s32_big_dpram instance")
        at = strip_c((D2 / "rtl/derived/d2_core_top_au.sv").read_text())
        au_struct = {
            "s32_audio_ce audio_ce": re.search(r"\bs32_audio_ce\s+audio_ce\s*\(", at) is not None,
            "core ce_z80/ce_fm/ce_pcm from it": ".ce_z80(ce_z80), .ce_fm(ce_fm), .ce_pcm(ce_pcm)" in at and not re.search(r"\.ce_(z80|fm|pcm)\(1'b[01]\)", at),
            "d2_wave_psram wvps": re.search(r"\bd2_wave_psram\s+wvps\s*\(", at) is not None,
            "sound_i2s CHANNEL_WIDTH 16 SIGNED_INPUT 1": re.search(r"sound_i2s\s*#\(\s*\.CHANNEL_WIDTH\s*\(\s*16\s*\),\s*\.SIGNED_INPUT\s*\(\s*1\s*\)\s*\)\s*sound_i2s\s*\(", at) is not None,
            "slot4 data_loader ADDRESS_SIZE 22": re.search(r"data_loader\s*#\(\.ADDRESS_MASK_UPPER_4\(4'h4\),\s*\.ADDRESS_SIZE\(22\)[^;]*\)\s*slot4_loader\s*\(", at) is not None,
            "d2_load_wq4 d_base SDR_SOUNDCPU_BASE": ".d_base(SDR_SOUNDCPU_BASE)" in at and re.search(r"\bd2_load_wq4\s+wq\s*\(", at) is not None,
            "sp_sdram p3 = the core's p3": ".p3_req(au_p3_req)" in at and ".sdr_p3_req(au_p3_req)" in at,
            "no ack stub on p3 / p4 / wave": not re.search(r"d2_ack_stub[^;]*\bst_(p3|p4|wv)\b", at),
            "cram1 tied off": "assign cram1_ce0_n=1;" in at and "assign cram1_we_n=1;" in at,
        }
        check("C9", all(au_struct.values()), "C9 au top structure: " + ", ".join(au_struct) + "".join(f"; MISSING {k}" for k, v in au_struct.items() if not v))
    elif config in ("au3", "rel"):   # au3 r4: the sprite engine is s32_sprite_d2_au3.sv (r3 + r4), never s32_sprite_d2.sv
        rel = config == "rel"   # rel: the univ core / rel top replace the sp core / au3 top; + the universal files
        CORE_F = (PCORE.get(REL_PROFILE, "U1-universal/rtl/derived/s32_core_d2_univ.sv")) if rel else "D2-pocket-top/rtl/derived/s32_core_d2_sp.sv"
        TOP_F = "U1-universal/rtl/derived/" + REL_TOPS_ALL[REL_PROFILE] if rel else "D2-pocket-top/rtl/derived/d2_core_top_au3.sv"
        SPR_F = "U1-universal/rtl/derived/s32_sprite_u1.sv" if rel else "D2-pocket-top/rtl/derived/s32_sprite_d2_au3.sv"   # A3-SR: + the external fetch gate
        want1 = (CORE_F, "D2-pocket-top/rtl/derived/s32_soundsys_d2_au.sv", SPR_F,
                 "SP-sprite-path/rtl/derived/sp_sdram.sv", "SP-sprite-path/rtl/sp_fb_sdram.sv", "SP-sprite-path/rtl/sp_spriteram_win.sv",
                 TOP_F, "D2-pocket-top/rtl/derived/d2_load_wq3.sv", "D2-pocket-top/rtl/derived/d2_slot_verify3.sv",
                 "D2-pocket-top/rtl/derived/d2_diag_band_au3.sv", "D2-pocket-top/rtl/d2_wave_psram.sv", "D2-pocket-top/rtl/d2_rom_psram.sv",
                 "D2-pocket-top/rtl/third_party/sync_fifo.sv", "D2-pocket-top/rtl/third_party/sound_i2s.sv", "references/s32/rtl/audio/s32_audio_ce.sv",
                 "references/s32/rtl/audio/s32_rf5c68.sv", "references/s32/rtl/audio/s32_audio_mix.sv", "references/s32/rtl/audio/T80/T80s.vhd",
                 "references/s32/rtl/audio/T80/T80.vhd")
        want0 = ("derived/s32_core_d2_fit.sv", "F2-fullchip/rtl/f2_xram_standin.sv", "D2-pocket-top/rtl/d2_core_top.sv", "rtl/p1_load_wq.sv",
                 "rtl/d2_slot_verify.sv", "references/s32/rtl/mem/sdram.sv", "references/s32/rtl/video/s32_sprite.sv",
                 "D2-pocket-top/rtl/derived/d2_core_top_sp.sv", "D2-pocket-top/rtl/derived/d2_core_top_au.sv", "D2-pocket-top/rtl/derived/d2_load_wq4.sv",
                 "D2-pocket-top/rtl/derived/d2_slot_verify4.sv", "D2-pocket-top/rtl/derived/d2_diag_band_au.sv", "D2-pocket-top/rtl/d2_diag_band.sv",
                 "t80s_ghdl.v", "D2-pocket-top/rtl/derived/s32_soundsys_d2.sv", "D2-pocket-top/rtl/derived/s32_sprite_d2.sv")
        if rel:
            want1 = want1 + ("U1-universal/rtl/u1_board_cfg.sv", "U1-universal/rtl/u1_wram_pr.sv", "U1-universal/rtl/u1_hiscore.sv", "U1-universal/rtl/u1_video.sv", "U1-universal/rtl/u1_save_rd.sv", "SM1-spidman/rtl/sm_eep_bridge_rd.sv", "references/s32/rtl/io/s32_io.sv",   # SN: + u1_wram_pr
                             "U1-universal/rtl/u1_sram_arb.sv", "U1-universal/rtl/u1_spr_eng_if.sv", "U1-universal/rtl/u1_gun.sv", "U1-universal/rtl/u1_analog.sv", "references/s32/rtl/io/s32_lightgun.sv")   # A3-SR / A3G; SNA: u1_analog
            want0 = want0 + ("D2-pocket-top/rtl/derived/d2_core_top_au3.sv", "D2-pocket-top/rtl/derived/s32_core_d2_sp.sv",
                             "U1-universal/rtl/derived/d2_core_top_univ.sv", "SM1-spidman/rtl/derived/d2_core_top_spid.sv",
                             "WC-sim/rtl/sim_variants/s32_io_eep_mame.sv", "D2-pocket-top/rtl/derived/s32_sprite_d2_au3.sv")   # A3-SR: never the ungated engine
            want0 = want0 + tuple("U1-universal/rtl/derived/" + f for k, f in REL_TOPS.items() if k != REL_PROFILE)   # PROF: never another profile's top
            if REL_PROFILE == "fx":   # lib/xfit: + the fx-only files; never the univ core (the fx core variant replaces it)
                want1 = want1 + ("U1-universal/rtl/fx_controls.sv", "U1-universal/rtl/fx_pr_hold.sv", "U1-universal/rtl/fx_opreq.sv",   # FX2
                                 "U1-universal/rtl/derived/s32_v60_bus_fm.sv", FX_V60,   # U10 bus adapter, U11 CPU wrapper
                                 FX_CORE_V2, FX_USEQ,                                     # U12: the fx core / sequencer
                                 "U1-universal/rtl/derived/v2_decode_fx.sv", FX_SDRAM)    # U13: the fx decoder; U13S: the guarded SDRAM controller
                want0 = want0 + ("U1-universal/rtl/derived/s32_core_d2_univ.sv",
                                 "U10-throughput/tb/u13s_slack_obs.sv", "U10-throughput/tb/u10_obs.sv")   # U13S: the simulation-only observers
            if REL_PROFILE in CDC_PROFS:   # v050 INT-A
                want1 = want1 + (U1_CDC,)
            want1 = want1 + ((SRAM_DR,) if REL_PROFILE in SRAM_DR_PROFS else ())   # v050 INT-A (CX1 r2 #2)
            want0 = want0 + (() if REL_PROFILE in SRAM_DR_PROFS else (SRAM_DR,)) + (() if REL_PROFILE in CDC_PROFS else (U1_CDC,))   # univ / std unchanged
            if REL_PROFILE == "ana":   # lib/ana: the fx CPU base files, rtl/ana_io.sv, the ana core variant; never fx's controls / core
                want1 = want1 + ("U1-universal/rtl/u1_hiscore_n.sv",   # release/s32-v0.5: the N-block score engine (ana / m32)
                                 "U1-universal/rtl/fx_pr_hold.sv", "U1-universal/rtl/ana_io.sv", "U1-universal/rtl/fx_opreq.sv",   # + the operator menu entries
                                 "references/s32/rtl/io/s32_driving_controls.sv", "references/s32/rtl/io/s32_jpark_gun_gain.sv",
                                 ANA_BUS, M32_PWIN, M32_RDRN, U1_CDC, FX_V60, FX_CORE_V2, FX_USEQ,   # HW2 lever 1: the posted-write adapter + its window / drain
                                 SRAM_DR,   # Codex CX1 r2 #2: the drained SRAM mode switch
                                 "U1-universal/rtl/derived/v2_decode_fx.sv", FX_SDRAM)
                want0 = want0 + ("U1-universal/rtl/derived/s32_core_d2_univ.sv", FX_CORE, "U1-universal/rtl/fx_controls.sv",
                                 "U1-universal/rtl/derived/s32_v60_bus_fm.sv",   # lever 1: never fx's adapter (same module name)
                                 "U1-universal/rtl/derived/d2_core_top_fx.sv",
                                 "U10-throughput/tb/u13s_slack_obs.sv", "U10-throughput/tb/u10_obs.sv")
            if REL_PROFILE == "std2":   # lib/ana: the std-family successor: the universal CPU, the real V25 (port-5 owner), the v0.4.0 operator menu entries
                want1 = want1 + ("U1-universal/rtl/std2_p5_owner.sv", "U1-universal/rtl/fx_opreq.sv", "U1-universal/rtl/derived/s32_v25_cpu_std2.sv")
                want0 = want0 + ("U1-universal/rtl/derived/s32_core_d2_univ.sv", FX_CORE, ANA_CORE, "U1-universal/rtl/fx_controls.sv",
                                 "U1-universal/rtl/derived/d2_core_top_fx.sv", "U1-universal/rtl/derived/d2_core_top_ana.sv",
                                 "ANA-profile/std2/std2_v25_obs.sv")   # the V25 observer is simulation-only (u1_v25_text.sv: compiled for every rel profile, never instantiated in std2: checked below)
        check("C9", all(has(w) == 1 for w in want1) and all(has(w) == 0 for w in want0),
              f"C9 {config} compiled once each: " + ", ".join(Path(w).name for w in want1) + "; not compiled: " + ", ".join(Path(w).name for w in want0)
              + "".join(f"; {Path(w).name} x{has(w)}" for w in want1 if has(w) != 1) + "".join(f"; {Path(w).name} x{has(w)} (must be 0)" for w in want0 if has(w)))
        check("C9", has("derived/s32_core_d2.sv") == 0 and has("references/s32/rtl/s32_core.sv") == 0 and has("rtl/audio/s32_soundsys.sv") == 0
              and has("cpu/v60/s32_v60.sv") == 0 and has("d2_v60_hw.sv") == 1,
              "C9 not compiled: the s2 core, upstream s32_core / s32_soundsys / s32_v60 (V2 wrapper d2_v60_hw.sv is)")
        dt = strip_c(src_text(CORE_F))
        n_sp = len(re.findall(r"\bsp_spriteram_win\b[^;]*?\)\s*sprite_ram\s*\(", dt, re.S))
        check("C9", n_sp == 1 and not re.search(r"\bwork_ram\b", dt) and "s32_big_dpram" not in dt,
              f"C9 {config} core ({Path(CORE_F).name}): sprite_ram = sp_spriteram_win ({n_sp}x), no work_ram, no s32_big_dpram instance")
        at = strip_c(src_text(TOP_F))   # v050 INT-A: src_text (selftest source edits)
        nib = "7" if rel else "4"   # rel: the sound ROM on slot id 7 / bridge nibble 7 (rel_derive.py C)
        spt = strip_c((D2 / "rtl/derived/d2_core_top_sp.sv").read_text())
        sdr = lambda t: (re.search(r"\bsp_sdram\s+sdram\s*\(.*?\n\);", t, re.S) or [None])[0]
        au3_struct = {
            "s32_audio_ce audio_ce": re.search(r"\bs32_audio_ce\s+audio_ce\s*\(", at) is not None,
            "core ce_z80/ce_fm/ce_pcm from it": ".ce_z80(ce_z80), .ce_fm(ce_fm), .ce_pcm(ce_pcm)" in at and not re.search(r"\.ce_(z80|fm|pcm)\(1'b[01]\)", at),
            "d2_wave_psram wvps": re.search(r"\bd2_wave_psram\s+wvps\s*\(", at) is not None,
            "d2_rom_psram rmps": re.search(r"\bd2_rom_psram\s+rmps\s*\(", at) is not None,
            "sound_i2s CHANNEL_WIDTH 16 SIGNED_INPUT 1": re.search(r"sound_i2s\s*#\(\s*\.CHANNEL_WIDTH\s*\(\s*16\s*\),\s*\.SIGNED_INPUT\s*\(\s*1\s*\)\s*\)\s*sound_i2s\s*\(", at) is not None,
            f"sound data_loader nibble {nib} ADDRESS_SIZE 22": re.search(r"data_loader\s*#\(\.ADDRESS_MASK_UPPER_4\(4'h" + nib + r"\),\s*\.ADDRESS_SIZE\(22\)[^;]*\)\s*slot4_loader\s*\(", at) is not None,
            "slot-4 words to rmps, not to the SDRAM queue": ".ld_en(l4_en), .ld_addr(l4_addr), .ld_data(l4_data)" in at and ".d_en(" not in at and ".d_base(" not in at
                                                            and re.search(r"\bd2_load_wq3\s+wq\s*\(", at) is not None,
            "core p3 = rmps": ".sdr_p3_req(au_p3_req)" in at and re.search(r"\bd2_rom_psram\s+rmps\s*\([^;]*\.sdr_p3_req\(au_p3_req\)", at, re.S) is not None,
            **({"fx: " + fx_sdram_inst(at, spt)[1]: fx_sdram_inst(at, spt)[0]} if rel and REL_PROFILE in FXB else   # lib/xfit U13S (lib/ana: + ana)
               {"sp_sdram instance == the sp top's (p3 tied off)": sdr(at) is not None and sdr(at) == sdr(spt) and ".p3_req(1'b0), .p3_addr(24'd0), .p3_dout(), .p3_ack()," in sdr(at)}),
            "no ack stub on p3 / p4 / wave": not re.search(r"d2_ack_stub[^;]*\bst_(p3|p4|wv)\b", at),
            "cram1 driven by rmps (no tie-off)": "assign cram1_ce0_n=1;" not in at and ".cram_ce0_n(cram1_ce0_n)" in at,
            "rst_r waits for rp_vf_done": (drain_rst_ok(at) if (rel and REL_PROFILE == "ana") else   # lib/ana lever 1: the same causes through m32_rst_drain
                                           ("|| !rp_vf_done || !u1_ok || !wram_clr_done || u1_mhold) begin rst_r <= 1'b1;" if rel else "|| !rp_vf_done) begin rst_r <= 1'b1;") in at),   # rel: + the valid configuration; WC: + the work-RAM clear
            **({"WC: work-RAM clear in front of the SRAM port, port reset released for it": re.search(r"\bu1_wram_clear\s+wram_clr\s*\(", at) is not None
                    and ".rst(pp_rst), .addr(pp_addr), .wdata(pp_wdata), .be(pp_be), .we(pp_we)," in at and ".rd(pp_rd), .q(lp_q), .rdy(lp_rdy)," in at
                    and ".w_addr(wp_addr), .w_wdata(wp_wdata), .w_be(wp_be), .w_we(wp_we), .w_rd(wp_rd), .w_rst(rst_r && wram_clr_done)," in at} if rel else {}),
        }
        if rel and REL_PROFILE == "fx":   # lib/xfit: the generated u1_board_cfg_fx (defined once, in the top) and fx_controls with the guard
            au3_struct["rel: u1_board_cfg_fx cfg (profile fx scope, defined once in the top), fx_controls ctl with the guard"] = (re.search(REL_CFG_INST["fx"], at) is not None
                                                                              and len(re.findall(r"\bu1_board_cfg(?:_fx)?\b[^;]*?\bcfg\s*\(", at)) == 1
                                                                              and len(re.findall(r"^\s*module\s+u1_board_cfg_fx\b", at, re.M)) == 1
                                                                              and re.search(r"\bfx_controls\s+ctl\s*\([^;]*\.hold\(pause_r\)", at, re.S) is not None
                                                                              and re.search(r"\bu1_controls\s+\w+\s*\(", at) is None)
        elif rel and REL_PROFILE == "ana":   # lib/ana: the generated u1_board_cfg_ana (defined once, in the top), u1_controls ctl with the guard
            au3_struct["rel: u1_board_cfg_ana cfg (profile ana scope, defined once in the top), u1_controls ctl with the guard"] = (re.search(REL_CFG_INST["ana"], at) is not None
                                                                              and len(re.findall(r"\bu1_board_cfg(?:_ana)?\b[^;]*?\bcfg\s*\(", at)) == 1
                                                                              and len(re.findall(r"^\s*module\s+u1_board_cfg_ana\b", at, re.M)) == 1
                                                                              and re.search(r"\bu1_controls\s+ctl\s*\([^;]*\.hold\(pause_r\)", at, re.S) is not None)
        elif rel and REL_PROFILE == "std2":   # lib/ana: the generated u1_board_cfg_std2 (defined once, in the top; Arabian Fight's scope), u1_controls ctl with the guard
            au3_struct["rel: u1_board_cfg_std2 cfg (profile std2 scope, defined once in the top), u1_controls ctl with the guard"] = (re.search(REL_CFG_INST["std2"], at) is not None
                                                                              and len(re.findall(r"\bu1_board_cfg(?:_std2)?\b[^;]*?\bcfg\s*\(", at)) == 1
                                                                              and len(re.findall(r"^\s*module\s+u1_board_cfg_std2\b", at, re.M)) == 1
                                                                              and re.search(r"\bu1_controls\s+ctl\s*\([^;]*\.hold\(pause_r\)", at, re.S) is not None)
        if rel and REL_PROFILE != "fx":
            if REL_PROFILE not in ("ana", "std2"): au3_struct[f"rel: u1_board_cfg cfg (profile {REL_PROFILE} scope parameters), u1_controls ctl with the guard"] = (re.search(REL_CFG_INST[REL_PROFILE], at) is not None
                                                                              and len(re.findall(r"\bu1_board_cfg\b[^;]*?\bcfg\s*\(", at)) == 1
                                                                              and re.search(r"\bu1_controls\s+ctl\s*\([^;]*\.hold\(pause_r\)", at, re.S) is not None)
            au3_struct["rel: read-back size from the clk_sys copy"] = ".vf_bytes(size4_sys)" in at
            a3_consts = ("run_board.has_v25 = 1'b0;", "run_board.has_ppi = 1'b0;", "run_board.analog_profile = 2'd0;", "run_board.prot_sel = PROT_NONE;")
            sq = re.sub(r"[ \t]+", " ", at)
            code = re.sub(r"//[^\n]*", "", sq)   # without line comments: the identifier counts below are of code only
            keep_ok = ("reg v25_clk_tgl = 1'b0;" in sq and "(* noprune *) reg v25_clk_tgl" not in sq and "always @(posedge clk_v25) v25_clk_tgl <= ~v25_clk_tgl;" in sq
                    and "reg [1:0] v25_keep_s = 2'b00;" in sq and "always @(posedge clk_sys) v25_keep_s <= {v25_keep_s[0], v25_clk_tgl};" in sq
                    and "(* noprune *) reg v25_keep_r = 1'b0;" in sq and "always @(posedge clk_ram) v25_keep_r <= v25_keep_s[1];" in sq
                    and len(re.findall(r"\bv25_clk_tgl\b", code)) == 4 and len(re.findall(r"\bv25_keep_s\b", code)) == 4 and len(re.findall(r"\bv25_keep_r\b", code)) == 2
                    and code.count("noprune") == 1 and "v25_clk_keep" not in sq)   # the a3 expression below, shared with fx (lib/xfit)
            if REL_PROFILE == "a3":   # PROF: the Alien3 profile's constants and the clk_v25 keep register (prof_derive.py a3)
                au3_struct["PROF a3: run_board has_v25 / has_ppi / analog_profile / prot_sel constant off, u1_controls .trackball(1'b0)"] = (
                    all(c in sq for c in a3_consts) and not any(x in sq for x in ("run_board.has_v25 = u1_", "run_board.has_ppi = u1_", "run_board.analog_profile = u1_", "run_board.prot_sel = u1_"))
                    and re.search(r"\bu1_controls\s+ctl\s*\([^;]*\.trackball\(1'b0\)", at, re.S) is not None)
                # the clk_v25 toggle and its observers: clk_v25 toggle -> two clk_sys flops -> one clk_ram register, the only noprune one; no other reader
                au3_struct["PROF a3: clk_v25 toggle observed through clk_sys by one noprune clk_ram register, read by nothing else"] = (
                    "reg v25_clk_tgl = 1'b0;" in sq and "(* noprune *) reg v25_clk_tgl" not in sq and "always @(posedge clk_v25) v25_clk_tgl <= ~v25_clk_tgl;" in sq
                    and "reg [1:0] v25_keep_s = 2'b00;" in sq and "always @(posedge clk_sys) v25_keep_s <= {v25_keep_s[0], v25_clk_tgl};" in sq
                    and "(* noprune *) reg v25_keep_r = 1'b0;" in sq and "always @(posedge clk_ram) v25_keep_r <= v25_keep_s[1];" in sq
                    and len(re.findall(r"\bv25_clk_tgl\b", code)) == 4 and len(re.findall(r"\bv25_keep_s\b", code)) == 4 and len(re.findall(r"\bv25_keep_r\b", code)) == 2
                    and code.count("noprune") == 1 and "v25_clk_keep" not in sq)
            elif REL_PROFILE == "ana":   # lib/ana: no V25 / i8255 / protection (constant); A/D, gun, driving, motor and link from the configuration
                au3_struct["PROF ana: run_board has_v25 / has_ppi / prot_sel constant, has_adc / gun_aim / analog_profile / motor / link from the configuration, ana_io drives the ports, no u1_v25_text instance"] = (
                    all(c in sq for c in ("run_board.has_v25 = 1'b0;", "run_board.has_ppi = 1'b0;", "run_board.prot_sel = PROT_NONE;",
                                          "run_board.has_adc = u1_adc;", "run_board.gun_aim = u1_gunm;", "run_board.analog_profile = u1_drv ? ANALOG_DRIVING : 2'd0;",
                                          "run_board.has_motor_hle = u1_motor;", "run_board.comm_link_hle = u1_comm;", "run_board.coin_swap = 1'b0;"))
                    and not any(x in sq for x in ("run_board.has_v25 = u1_", "run_board.has_ppi = u1_", "run_board.prot_sel = u1_"))
                    and re.search(r"\bana_io\s+aio\s*\(", at) is not None and re.search(r"\bu1_gun_ana\s+gun\s*\(", at) is not None
                    and ".in_p1a(an_p1a), .in_p2a(an_p2a), .in_portc(an_portc)," in sq and ".in_svc12(an_svc12)," in sq and ".out_pg(ana_pg)," in sq
                    and re.search(r"\bu1_controls\s+ctl\s*\([^;]*\.trackball\(1'b0\)", at, re.S) is not None
                    and re.search(r"\bu1_v25_text\s+\w+\s*\(", at) is None)
                au3_struct["PROF ana: operator menu entries (fx_opreq) press SERVICE / TEST into ana_io's SERVICE12, beside the u1_controls checkbox"] = (
                    re.search(r"\bfx_opreq\s*(#\s*\([^;]*?\))?\s*opreq\s*\(", at) is not None and ".op_svc(ana_op_svc), .op_test(ana_op_test)," in sq
                    and ".g_svc12(g_svc12 & ~{6'd0, ana_op_test, ana_op_svc})," in sq and re.search(r"\bu1_controls\s+ctl\s*\([^;]*\.op_en\(op_en_s\)", at, re.S) is not None)
                # HW2 collision matrix (coordinator 2026-12-19): the Pocket menu is per core, so every bitstream sees every entry's writes;
                # 0x90000014 is m32's Screen register. ana's diagnostic checkbox sits at 0x9000001C (m32's own inert DIAG_ADDR), and the top
                # decodes nothing else at 0x90000014.
                au3_struct["PROF ana (HW2): fx_opreq DIAG_ADDR = 0x9000001C, nothing in the top decodes 0x90000014 (m32's Screen)"] = (
                    re.search(r"\bfx_opreq\s*#\s*\(\s*\.DIAG_ADDR\(32'h9000001C\)\s*\)\s*opreq\s*\(", at) is not None
                    and "90000014" not in at.lower().replace("_", ""))
                au3_struct["PROF ana (CX1 r2 #2): u1_sram_mode_dr sram_mode, w_pend = the work client's w_busy (xw_busy); the derived module regenerates"] = sram_dr_ok(at)
                ok_c, det_c = shipped_cfgs_ok(at, "u1_board_cfg_ana", "ana", "games_ana")
                au3_struct[f"PROF ana (CX1 r2 #2): every shipped games_ana config accepted by the top's compiled scope ({det_c})"] = ok_c
                au3_struct["PROF ana: clk_v25 toggle observed through clk_sys by one noprune clk_ram register, read by nothing else"] = keep_ok
                au3_struct["PROF ana lever 1: m32_post_win -> the adapter's post_en, pw_hold / pw_busy ports (core; Codex CX5 r1 #2)"] = pw_core_ok(dt)
            elif REL_PROFILE == "fx":   # lib/xfit: no V25 (constant), the a3 profile's clk_v25 keep register (prof_derive.py fx); i8255 / protection / A/D / flip run-time
                au3_struct["PROF fx: run_board has_v25 constant off, has_ppi / prot_sel / has_adc / flip_y from the configuration, no u1_v25_text instance"] = (
                    "run_board.has_v25 = 1'b0;" in sq and "run_board.has_v25 = u1_" not in sq and "run_board.has_ppi = u1_" in sq
                    and "run_board.has_adc = u1_adc;" in sq and "run_board.flip_y = u1_flip;" in sq and re.search(r"run_board\.prot_sel = \(u1_psel", sq) is not None
                    and re.search(r"\bu1_v25_text\s+\w+\s*\(", at) is None)
                au3_struct["PROF fx: clk_v25 toggle observed through clk_sys by one noprune clk_ram register, read by nothing else"] = keep_ok
            elif REL_PROFILE == "std2":   # lib/ana: the real V25 on SDRAM port 5 (owner mux after the read-back verifier), the menu entries
                ok_c, det_c = shipped_cfgs_ok(at, "u1_board_cfg_std2", "std2", "games_std2")
                au3_struct[f"PROF std2 (CX1 r2 #2): every shipped games_std2 config accepted by the top's compiled scope ({det_c})"] = ok_c
                core_s = re.sub(r"[ \t]+", " ", strip_c(src_text(CORE_F)))
                au3_struct["PROF std2: run_board has_v25 / v25_table / has_ppi from the configuration; no A/D, gun, trackball, protection responder or keep register"] = (
                    "run_board.has_v25 = u1_has_v25;" in sq and "run_board.v25_table = u1_v25t;" in sq and "run_board.has_ppi = u1_has_ppi;" in sq
                    and "run_board.has_adc = 1'b0;" in sq and "run_board.gun_aim = 1'b0;" in sq and "run_board.analog_profile = 2'd0;" in sq
                    and "run_board.prot_sel = PROT_NONE;" in sq and re.search(r"\bu1_controls\s+ctl\s*\([^;]*\.trackball\(1'b0\)", at, re.S) is not None
                    and not any(x in sq for x in ("v25_clk_keep", "v25_clk_tgl", "v25_keep_s", "v25_keep_r", "noprune"))
                    and re.search(r"\bu1_v25_text\s+\w+\s*\(", at) is None)
                au3_struct["PROF std2: SDRAM port 5 = std2_p5_owner (verifier until verify_done, then the V25), no ack stub on it"] = (
                    re.search(r"\bstd2_p5_owner\s+p5own\s*\(", at) is not None and ".verify_done(verify_done)," in sq
                    and ".c_req(c_p5_req), .c_addr(c_p5_addr_u), .c_ack(c_p5_ack)," in sq and ".p5_req(v_p5_req), .p5_addr(v_p5_addr), .p5_dout(p5_dout), .p5_ack(v_p5_ack)," in sq
                    and ".sdr_p5_dout(p5_dout)," in sq and not re.search(r"d2_ack_stub[^;]*\bst_p5\b", at))
                au3_struct["PROF std2: core variant fetches the V25 program behind slot 2's tiles, no handshake stub"] = (
                    "sdr_p5_addr_r <= SDR_TILES_BASE[24:3] + 22'h8_0000 + {9'b0, v25_rom_addr};" in core_s and "wire v25_stub_sel = 1'b0;" in core_s)
                v25_s = re.sub(r"[ \t]+", " ", strip_c(src_text("U1-universal/rtl/derived/s32_v25_cpu_std2.sv")))
                au3_struct["PROF std2: the core's V25 is s32_v25_cpu_std2 (PRC PCK divider: fX/2, /4, /8, 11 -> /8) on the CPU enable"] = (
                    re.search(r"\bs32_v25_cpu_std2\s+v25\s*\(", core_s) is not None and re.search(r"\bs32_v25_cpu\s+v25\s*\(", core_s) is None
                    and "wire [2:0] v25_pck_last = (v25_prc[1:0] == 2'b00) ? 3'd1 : (v25_prc[1:0] == 2'b01) ? 3'd3 : 3'd7;" in v25_s
                    and "v25_ce_q <= v25_pck_cnt >= v25_pck_last;" in v25_s and "wire v25_ce = v25_ce_q & ~pause_v25;" in v25_s   # CX3 r2 N1: the registered
                    and "v25_prc <= 8'h4e;" in v25_s)                                                                                 # enable, gated by the pause for every consumer
                au3_struct["PROF std2: operator menu entries (fx_opreq) press SERVICE / TEST into the core's SERVICE12, beside the u1_controls checkbox; no fx_opdiag"] = (
                    re.search(r"\bfx_opreq\s+opreq\s*\(", at) is not None and ".op_svc(std2_op_svc), .op_test(std2_op_test)," in sq
                    and "wire [7:0] std2_svc12 = g_svc12 & ~{6'd0, std2_op_test, std2_op_svc};" in sq and ".in_svc12(std2_svc12)," in sq
                    and re.search(r"\bu1_controls\s+ctl\s*\([^;]*\.op_en\(op_en_s\)", at, re.S) is not None and re.search(r"\bfx_opdiag\b", at) is None)
            else:                     # univ / std: the descriptor's V25 / i8255 / trackball / protection fields are run-time, no keep register
                au3_struct[f"PROF {REL_PROFILE}: run_board has_v25 / has_ppi / analog_profile / prot_sel from the configuration, no clk_v25 keep register"] = (
                    not any(c in sq for c in a3_consts) and "run_board.has_v25 = u1_has_v25;" in sq and not any(x in sq for x in ("v25_clk_keep", "v25_clk_tgl", "v25_keep_s", "v25_keep_r", "noprune")))
            # A3-SR (Codex A3-IMP r1 #3 / #4 / #7): the external sprite-RAM path. d2_sram_port keeps the pins in both modes; u1_sram_mode
            # selects its request source (one source through the lower clear, changed only with the CPU held); the arbiter and its work client run on the memory-service reset; the CPU is held
            # by the mode; the engine port keeps its word coherent with CPU writes; the engine's three fetch-W states are gated.
            mode_i = (re.search(r"\bu1_sram_mode" + ("_dr" if REL_PROFILE in SRAM_DR_PROFS else "") + r"\s+sram_mode\s*\(.*?\);", at, re.S) or [""])[0]   # v050 INT-A: CX1 r2 #2
            arb_i = (re.search(r"\bu1_sram_arb\s+sram_arb\s*\(.*?\);", at, re.S) or [""])[0]
            wif_i = (re.search(r"\bu1_sram_work_if\s+sram_work\s*\(.*?\);", at, re.S) or [""])[0]
            core_t = strip_c(src_text(CORE_F))
            eng_i = (re.search(r"\bu1_spr_eng_if\s+spr_eng_if\s*\(.*?\);", core_t, re.S) or [""])[0]
            spr_t = strip_c((ROOT / "experiments" / SPR_F).read_text())
            port_i = (re.search(r"\bd2_sram_port\s+sram_port\s*\(.*?\);", at, re.S) or [""])[0]
            au3_struct["rel A3-SR: d2_sram_port owns the pins, u1_sram_mode selects its source"] = (bool(mode_i) and ".cpu_held(rst_r)" in mode_i
                and (REL_PROFILE not in SRAM_DR_PROFS or ".w_pend(xw_busy)" in mode_i)   # v050 INT-A (CX1 r2 #2): u1_sram_mode_dr waits for the held work write
                and ".cfg_ext(u1c_spr_ext)" in mode_i and ".clr_done(wram_clr_done)" in mode_i and ".locked(locked_s)" in mode_i and ".hold(u1_mhold)" in mode_i
                and ".p_rst(pp_rst)" in mode_i and ".a16(u1_a16)" in mode_i
                and all(f".{p}({p})" in port_i for p in ("sram_dq_o", "sram_dq_oe", "sram_oe_n", "sram_we_n", "sram_ub_n", "sram_lb_n"))
                and ".sram_a(lp_a)" in port_i and ".sample_now(sram_sample_now)" in port_i
                and "assign sram_a = {u1_a16, lp_a[15:0]};" in at
                and len(re.findall(r"\bassign\s+sram_(a|we_n|oe_n|ub_n|lb_n|dq_o|dq_oe)\b", at)) == 1)
            au3_struct["rel A3-SR: arbiter and work client on the mode's reset (lock + source), drained before a switch, driving the port"] = (
                ".rst(xa_rst), .stop(xa_stop), .idle(xa_idle)" in arb_i and ".rst(xa_rst)" in wif_i
                and ".arb_idle(xa_idle)" in mode_i and ".arb_rst(xa_rst), .arb_stop(xa_stop)" in mode_i and ".init_start(u1_sext && u1_ok && wram_clr_done)" in arb_i and ".p_q(lp_q), .p_rdy(lp_rdy && u1_sext)" in arb_i)
            au3_struct["rel A3-SR: engine port coherent with CPU sprite writes"] = (".cw_done(sx_c_done && sx_c_we)" in eng_i and ".cw_addr(sx_c_addr[15:0])" in eng_i)
            au3_struct["rel A3-SR: engine fetch-W states gated by slist_go"] = (spr_t.count("if (slist_go) begin") == 3
                and "wire slist_go = !slist_ext || slist_ok;" in spr_t)
        if rel and REL_PROFILE in CDC_PROFS + SRAM_DR_PROFS:   # v050 INT-A: the shared fixes in the released profiles they apply to
            gun_t = (re.search(r"\bmodule\s+u1_gun_a3\b.*?\bendmodule\b", at, re.S) or [""])[0]   # a3: the generated u1_gun_a3, in the top
            fxc_t = strip_c(src_text("U1-universal/rtl/fx_controls.sv"))
            if REL_PROFILE in ("std", "a3"):   # Codex CX6 #2 / r2 #10: u1_controls slots 2-4 as coherent words, bounded guard; Mouse speed (CX4 #1)
                ctl_m = (re.search(r"\bmodule\s+u1_controls\b.*?\bendmodule\b", at, re.S) or [""])[0]
                au3_struct[f"PROF {REL_PROFILE} INT-A: u1_controls k2x / k3x / k4x (u1_cdc_word W 20, clk_74a -> clk, rst = !locked_s), GUARD 64, no per-bit key crossing; Mouse speed ms_sync"] = (
                    all(re.search(r"\bu1_cdc_word\s+#\(\.W\(20\)\)\s+" + k + r"\s*\(\.clk_src\(clk_74a\),\s*\.d\(\{" + kk + r"\[31:28\],\s*" + kk + r"\[15:0\]\}\),\s*\.clk_dst\(clk\),\s*\.rst_dst\(rst\),\s*\.q\(" + k[:2] + r"_s\)", ctl_m) is not None
                        for k, kk in (("k2x", "key2"), ("k3x", "key3"), ("k4x", "key4")))
                    and "localparam int GUARD = 64;" in ctl_m and re.search(r"\bk[234]_m\b", ctl_m) is None
                    and "q1 = r1 & ~g1 & {16{~hxg}}, q2 = r2 & ~g2 & {16{~hxg}}, q3 = r3 & ~g3 & {16{~hg}}, q4 = r4 & ~g4 & {16{~hg}};" in ctl_m
                    and re.search(r"\bu1_controls\s+ctl\s*\(\.clk\(clk_sys\),\s*\.clk_74a\(clk_74a\),\s*\.rst\(!locked_s\),", at) is not None
                    and re.search(r"\bu1_cdc_word\s+#\(\.W\(2\)\)\s+ms_sync\s*\(\.clk_src\(clk_74a\),\s*\.d\(ms_74\),\s*\.clk_dst\(clk_sys\),\s*\.rst_dst\(!locked_s\),\s*\.q\(ms_q\)", at) is not None
                    and re.search(r"\bwire\s+\[3:0\]\s+ms_s\s*=\s*\{ms_q,\s*2'b00\};", at) is not None and re.search(r"ms_s\s*<=", at) is None)
            if REL_PROFILE == "a3":   # u1_gun_a3: slots 1 / 2 live {type, stick} as coherent words
                au3_struct["PROF a3 INT-A: u1_gun j1x / j2x coherent {type, stick} words drive the live uses; the gun instance has clk_74a / !locked_s"] = (
                    re.search(r"\bu1_cdc_word\s+#\(\.W\(20\)\)\s+j1x\s*\(\.clk_src\(clk_74a\),\s*\.d\(\{ty1,\s*joy1\}\)", gun_t) is not None
                    and re.search(r"\bu1_cdc_word\s+#\(\.W\(20\)\)\s+j2x\s*\(\.clk_src\(clk_74a\),\s*\.d\(\{ty2,\s*joy2\}\)", gun_t) is not None
                    and "wire [3:0] tq1 = pm ? st1 : t1_c;" in gun_t and "wire [15:0] jy1 = pm ? sj1 : j1_c;" in gun_t
                    and "t2e = swap ? tq1 : t2_c;" in gun_t and "wire [15:0] j2e = swap ? jy1 : j2_c;" in gun_t
                    and re.search(r"\bu1_gun_a3\s+gun\s*\([^;]*\.clk_74a\(clk_74a\),\s*\.xrst\(!locked_s\)", at, re.S) is not None)
            if REL_PROFILE == "fx":   # fx_controls: controller 2 as one coherent word, bounded guard
                au3_struct["PROF fx INT-A: fx_controls k2x (u1_cdc_word W 20), GUARD 64, no per-bit key crossing; instance clk_74a / !locked_s"] = (
                    re.search(r"\bu1_cdc_word\s+#\(\.W\(20\)\)\s+k2x\s*\(\.clk_src\(clk_74a\),\s*\.d\(\{key2\[31:28\],\s*key2\[15:0\]\}\),\s*\.clk_dst\(clk\),\s*\.rst_dst\(rst\),\s*\.q\(k2_s\)", fxc_t) is not None
                    and "localparam int GUARD = 64;" in fxc_t and re.search(r"\bk2_m\b", fxc_t) is None
                    and "q1 = r1 & ~g1 & {16{~hg}}, q2 = r2 & ~g2 & {16{~hg}};" in fxc_t
                    and re.search(r"\bfx_controls\s+ctl\s*\(\.clk\(clk_sys\),\s*\.clk_74a\(clk_74a\),\s*\.rst\(!locked_s\),", at) is not None)
            if REL_PROFILE in SRAM_DR_PROFS:   # Codex CX1 r2 #2
                au3_struct[f"PROF {REL_PROFILE} INT-A: u1_sram_mode_dr sram_mode, w_pend = the work client's w_busy (xw_busy); the derived module regenerates"] = sram_dr_ok(at)
        check("C9", all(au3_struct.values()), f"C9 {config} top structure: " + ", ".join(au3_struct) + "".join(f"; MISSING {k}" for k, v in au3_struct.items() if not v))
    elif config in ("sp", "spid", "univ"):
        want1 = ("D2-pocket-top/rtl/derived/s32_core_d2_sp.sv", "D2-pocket-top/rtl/derived/s32_soundsys_d2.sv", "D2-pocket-top/rtl/derived/s32_sprite_d2.sv",
                 "SP-sprite-path/rtl/derived/sp_sdram.sv", "SP-sprite-path/rtl/sp_fb_sdram.sv", "SP-sprite-path/rtl/sp_spriteram_win.sv",
                 "D2-pocket-top/rtl/derived/d2_core_top_sp.sv", "D2-pocket-top/rtl/derived/d2_load_wq3.sv", "D2-pocket-top/rtl/derived/d2_slot_verify3.sv")
        want0 = ("derived/s32_core_d2_fit.sv", "F2-fullchip/rtl/f2_xram_standin.sv", "D2-pocket-top/rtl/d2_core_top.sv", "rtl/p1_load_wq.sv",
                 "rtl/d2_slot_verify.sv", "references/s32/rtl/mem/sdram.sv", "references/s32/rtl/video/s32_sprite.sv")
        if config == "spid":       # SpidPlay1: the Spider-Man top replaces the sp top; upstream s32_io.sv replaces the WC-sim EEPROM variant
            want1 = tuple(w for w in want1 if w != "D2-pocket-top/rtl/derived/d2_core_top_sp.sv") + (
                "SM1-spidman/rtl/derived/d2_core_top_spid.sv", "SM1-spidman/rtl/sm_eep_bridge_rd.sv", "references/s32/rtl/io/s32_io.sv")
            want0 = want0 + ("D2-pocket-top/rtl/derived/d2_core_top_sp.sv", "WC-sim/rtl/sim_variants/s32_io_eep_mame.sv")
        if config == "univ":       # U1b: the universal core / top replace the sp ones; + the configuration register file, EEPROM read-back, upstream s32_io.sv
            want1 = tuple(w for w in want1 if w not in ("D2-pocket-top/rtl/derived/d2_core_top_sp.sv", "D2-pocket-top/rtl/derived/s32_core_d2_sp.sv")) + (
                "U1-universal/rtl/derived/s32_core_d2_univ.sv", "U1-universal/rtl/derived/d2_core_top_univ.sv", "U1-universal/rtl/u1_board_cfg.sv",
                "SM1-spidman/rtl/sm_eep_bridge_rd.sv", "references/s32/rtl/io/s32_io.sv")
            want0 = want0 + ("D2-pocket-top/rtl/derived/d2_core_top_sp.sv", "D2-pocket-top/rtl/derived/s32_core_d2_sp.sv",
                             "SM1-spidman/rtl/derived/d2_core_top_spid.sv", "WC-sim/rtl/sim_variants/s32_io_eep_mame.sv")
        check("C9", all(has(w) == 1 for w in want1) and all(has(w) == 0 for w in want0),
              f"C9 {config} compiled once each: " + ", ".join(Path(w).name for w in want1) + "; not compiled: " + ", ".join(Path(w).name for w in want0)
              + "".join(f"; {Path(w).name} x{has(w)}" for w in want1 if has(w) != 1) + "".join(f"; {Path(w).name} x{has(w)} (must be 0)" for w in want0 if has(w)))
        check("C9", has("derived/s32_core_d2.sv") == 0 and has("references/s32/rtl/s32_core.sv") == 0 and has("rtl/audio/s32_soundsys.sv") == 0
              and has("cpu/v60/s32_v60.sv") == 0 and has("d2_v60_hw.sv") == 1,
              "C9 not compiled: the s2 core, upstream s32_core / s32_soundsys / s32_v60 (V2 wrapper d2_v60_hw.sv is)")
        dt = strip_c(((ROOT / "experiments/U1-universal/rtl/derived/s32_core_d2_univ.sv") if config == "univ" else (D2 / "rtl/derived/s32_core_d2_sp.sv")).read_text())
        n_sp = len(re.findall(r"\bsp_spriteram_win\b[^;]*?\)\s*sprite_ram\s*\(", dt, re.S))
        check("C9", n_sp == 1 and not re.search(r"\bwork_ram\b", dt) and "s32_big_dpram" not in dt,
              f"C9 {'univ' if config == 'univ' else 'sp'} core: sprite_ram = sp_spriteram_win ({n_sp}x), no work_ram, no s32_big_dpram instance in it (work RAM is the external SRAM port)")
    else:
        check("C9", has("D2-pocket-top/rtl/derived/s32_core_d2_fit.sv") == 1 and has("D2-pocket-top/rtl/derived/s32_soundsys_d2.sv") == 1
              and has("F2-fullchip/rtl/f2_xram_standin.sv") == 1,
              "C9 compiled: s32_core_d2_fit.sv, s32_soundsys_d2.sv, f2_xram_standin.sv (once each)")
        check("C9", has("derived/s32_core_d2.sv") == 0 and has("references/s32/rtl/s32_core.sv") == 0 and has("rtl/audio/s32_soundsys.sv") == 0
              and has("cpu/v60/s32_v60.sv") == 0 and has("d2_v60_hw.sv") == 1,
              "C9 not compiled: the s2 core, upstream s32_core / s32_soundsys / s32_v60 (V2 wrapper d2_v60_hw.sv is)")
        dc = D2 / "rtl/derived/s32_core_d2_fit.sv"
        dt = strip_c(dc.read_text())
        n_sp = len(re.findall(r"\bf2_xram_standin\b[^;]*?\)\s*sprite_ram\s*\(", dt, re.S))
        check("C9", n_sp == 1 and not re.search(r"\bwork_ram\b", dt) and "s32_big_dpram" not in dt,
              f"C9 derived core: sprite_ram = f2_xram_standin ({n_sp}x), no work_ram, no s32_big_dpram instance in it (work RAM is the external SRAM port)")
    ds = strip_c((D2 / ("rtl/derived/s32_soundsys_d2_au.sv" if config in ("au", "au3") else "rtl/derived/s32_soundsys_d2.sv")).read_text())
    check("C9", re.search(r"\.EXTERNAL_WAVE_RAM\(1'b1\)", ds) is not None, "C9 soundsys: external wave RAM (EXTERNAL_WAVE_RAM = 1)")

    # ---- C10 simulation-only files (check_synth_set.py on the list re-derived from the QIP)
    lst = [p for n, p in files if n in ALLOWED_QIP_NAMES and p.exists()] + [proj / "core_bridge_cmd.v"] + sorted((proj / "apf").glob("*.v"))
    lf = proj / "files_synth_checked.f"
    lf.write_text("\n".join(str(p) for p in lst) + "\n")
    r = subprocess.run([sys.executable, "-B", str(D2 / "check_synth_set.py"), str(lf)], capture_output=True, text=True)
    last = (r.stdout.strip().splitlines() or [""])[-1]
    check("C10", r.returncode == 0, f"C10 check_synth_set.py on the project's compiled set: {last}")

    # ---- C11 provenance
    if run:
        if config == "rel":   # PROF: the profile the project was generated for (absent = univ)
            check("C11", run.get("rel_profile", "univ") == REL_PROFILE and ("rel_profile" in run) == (REL_PROFILE != "univ"),
                  f"C11 run.json: rel_profile {REL_PROFILE} (is {run.get('rel_profile', 'absent = univ')!r})")
        check("C11", "synth_set" not in run, "C11 run.json carries no synth_set (the production settings)" if "synth_set" not in run
              else f"C11 run.json carries synth_set {run.get('synth_set')!r}: a synthesis-settings EXPERIMENT, not a release configuration")
        check("C11", run.get("config") == config and run.get("template", {}).get("rev") == prep.TEMPLATE_REV
              and run.get("microcode", {}).get("images_sha256") == run.get("microcode", {}).get("baseline_s2_expected")
              and ("cs_split" in run) == fx8,                                  # lib/xfit U12: recorded for fx only
              f"C11 run.json: config {config} (is {run.get('config')!r}), template rev == pinned, microcode images == BASELINE_S2.md")
        mc = run.get("microcode", {})
        if pin is None:
            check("C11", "pin_sha256" not in mc and "builder_args" not in mc and mc.get("verified_against") == "experiments/P1-pocket-top/BASELINE_S2.md section 9",
                  "C11 run.json: microcode verified against BASELINE_S2.md section 9 (no pin recorded)")
        else:
            try:
                pj = prep.microcode_pin.load_pin(pin)
                want_im = {k.replace("m1_", "v2_"): v for k, v in pj["images_sha256"].items()}
                ok = (mc.get("pin_sha256") == prep.sha(pin) and mc.get("verified_against") == prep.microcode_pin.pin_repo_path(pin, prep.ROOT)
                      and mc.get("images_sha256") == want_im and mc.get("baseline_s2_expected") == want_im
                      and mc.get("builder_sha256") == pj["builder_sha256"] and mc.get("v25_microcode_bin_sha256") == pj["v25_microcode_bin_sha256"]
                      and (mc.get("builder_args") == pj["args"] if "args" in pj else "builder_args" not in mc))
            except SystemExit as e:
                ok = False
                print(f"info  pin: {e}")
            check("C11", ok, "C11 run.json: microcode recorded against the pin (pin_sha256, verified_against, builder, builder_args if the pin has them, images, V25)")
        if fx8:   # lib/xfit U12: the split store's record (tool, shape, image length, hi file hash)
            try:
                wc = prep.microcode_pin.load_pin(pin)["word_counts"]["m1_cstore.hex"] if pin is not None else None
                seq11, src11 = prep.fx_seq(macros)
                want11 = {"tool": prep.CS_SPLIT_TOOL, "tool_sha256": prep.sha(prep.ROOT / prep.CS_SPLIT_TOOL), "lo": prep.CS_LO,
                          "depth": prep.fx_store_shape(macros)[0], "image_words": wc,
                          prep.CS_HI_FILE: hashlib.sha256((proj / prep.CS_HI_FILE).read_bytes()).hexdigest() if hi8 else None,
                          "split": True, "seq_fx": seq11,
                          "form_from": "QSF macro" if src11 == "QSF macro" or any(m.startswith(("U11_CS_DEPTH=", "U12_CS_SPLIT=")) for m in macros)
                          else "wrapper default"}
                ic = (run.get("cs_split") or {}).get("image_check") or {}
                summ = ic.get("summary", "")                 # u11_image_check.py's line: must be a pass for this depth / form
                if (ic.get("tool") == prep.FX_IMAGE_CHECK and ic.get("tool_sha256") == prep.sha(prep.ROOT / prep.FX_IMAGE_CHECK)
                        and summ.startswith(f"U11IMG depth={want11['depth']} seq_fx={seq11} ") and summ.endswith(" offenders=0")
                        and f" image_words={wc} " in summ):
                    want11["image_check"] = ic
            except SystemExit as e:
                want11 = {"error": str(e)}
            check("C11", run.get("cs_split") == want11, f"C11 run.json cs_split {run.get('cs_split')} == {want11}")
        bad = [f for f, h in run.get("project_files", {}).items()
               if not (proj / f).is_file() or hashlib.sha256((proj / f).read_bytes()).hexdigest() != h]
        extra = [p.relative_to(proj).as_posix() for p in proj.rglob("*") if p.is_file()
                 and p.relative_to(proj).as_posix() not in run.get("project_files", {})
                 and p.name not in ("run.json", "files_synth_checked.f")]
        check("C11", not bad and not extra, f"C11 {len(run.get('project_files', {}))} project files match run.json hashes"
              + (f"; changed/missing {bad[:3]}" if bad else "") + (f"; unrecorded {extra[:3]}" if extra else ""))
        print(f"info  run.json: repo {run['repo']['commit'][:9]} dirty={run['repo']['dirty']}, template {run['template']['rev'][:9]}, "
              f"upstream s32 {run['upstream_s32']['commit'][:9]}, seed {run['seed']}")

    # ---- C12 SDC audit (reads the project's copy, which C4 requires to equal the source)
    sdc_t = core_sdc.read_text() if core_sdc.is_file() else ""
    sdc_ids = set(re.findall(r"ASSUMPTION: (A\d+)\b", sdc_t))
    rd = (D2 / "README.md").read_text()
    readme_ids = set(re.findall(r"^\| (A\d+) \|", rd, re.M))
    u1_ids = set(re.findall(r"^\| (A\d+) \|", U1_README.read_text(), re.M)) if config in ("univ", "rel") else set()
    fx_ids = (set(re.findall(r"^\| (A\d+) \|", FX_README.read_text(), re.M))
              if config == "rel" and REL_PROFILE in prep.PROFILE_SDC_FRAGMENT else set())   # lib/xfit HOLD_MULDIV: fx-only A13
    check("C12", sdc_ids and sdc_ids == readme_ids | u1_ids | fx_ids and not (readme_ids & u1_ids) and not (fx_ids & (readme_ids | u1_ids)),
          f"C12 SDC ASSUMPTION ids {sorted(sdc_ids)} == README table ids {sorted(readme_ids)}" + (f" + univ-only {sorted(u1_ids)}" if u1_ids else "")
          + (f" + {REL_PROFILE}-only {sorted(fx_ids)}" if fx_ids else ""))
    au_sdc_ids = set(re.findall(r"ASSUMPTION: (AU\d+)\b", sdc_t))
    au_readme_ids = set(re.findall(r"^\| (AU\d+) \|", rd, re.M))
    if config in ("au", "au3", "rel"):
        check("C12", au_sdc_ids and au_sdc_ids == au_readme_ids, f"C12 au appendix ASSUMPTION ids {sorted(au_sdc_ids)} == README AU table ids {sorted(au_readme_ids)}")
    else:
        check("C12", not au_sdc_ids, f"C12 no AU appendix ids in a {config} SDC ({sorted(au_sdc_ids)})")
    ar_sdc_ids = set(re.findall(r"ASSUMPTION: (AR\d+)\b", sdc_t))
    ar_readme_ids = set(re.findall(r"^\| (AR\d+) \|", rd, re.M))
    if config in ("au3", "rel"):
        check("C12", ar_sdc_ids and ar_sdc_ids == ar_readme_ids, f"C12 au3 appendix ASSUMPTION ids {sorted(ar_sdc_ids)} == README AR table ids {sorted(ar_readme_ids)}")
    elif ar_sdc_ids:
        check("C12", False, f"C12 no AU3 appendix ids in a {config} SDC ({sorted(ar_sdc_ids)})")
    secs = re.split(r"^# ---- ", sdc_t, flags=re.M)[1:]
    cmd = re.compile(r"^\s*(set_clock_groups|set_multicycle_path|set_input_delay|set_output_delay|set_clock_uncertainty|create_generated_clock)\b", re.M)
    unl = [s.splitlines()[0][:50] for s in secs if cmd.search(s) and "ASSUMPTION: A" not in s]
    check("C12", secs and not unl, f"C12 every SDC section with a timing command carries an ASSUMPTION tag ({len(secs)} sections" + (f"; untagged {unl}" if unl else ")"))

    # ---- C13 names
    def txt(rel):
        p = (ROOT / rel) if not Path(rel).is_absolute() else Path(rel)
        return strip_c(p.read_text(errors="replace"))
    top = txt({"sp": "experiments/D2-pocket-top/rtl/derived/d2_core_top_sp.sv", "spid": "experiments/SM1-spidman/rtl/derived/d2_core_top_spid.sv",
               "univ": "experiments/U1-universal/rtl/derived/d2_core_top_univ.sv", "au": "experiments/D2-pocket-top/rtl/derived/d2_core_top_au.sv",
               "au3": "experiments/D2-pocket-top/rtl/derived/d2_core_top_au3.sv", "rel": "experiments/U1-universal/rtl/derived/" + REL_TOPS_ALL[REL_PROFILE]}
              .get(config, "experiments/D2-pocket-top/rtl/d2_core_top.sv"))
    apf_top = (tpl / "apf/apf_top.v").read_text()
    core_v = txt("experiments/" + PCORE[REL_PROFILE] if config == "rel" and REL_PROFILE in FXB else   # lib/xfit (lib/ana: + ana)
                 "experiments/U1-universal/rtl/derived/s32_core_d2_univ.sv" if config in ("univ", "rel") else
                 "experiments/D2-pocket-top/rtl/derived/" + ("s32_core_d2_sp.sv" if config in ("sp", "spid", "au", "au3") else "s32_core_d2_fit.sv"))
    v60 = txt("experiments/D2-pocket-top/rtl/d2_v60_hw.sv")
    FXV = config == "rel" and REL_PROFILE in FXB   # lib/xfit (U11; lib/ana: + ana)
    fxv60 = txt("experiments/" + FX_V60) if FXV else ""
    fxv2 = txt("experiments/" + FX_CORE_V2) if FXV else ""
    sram = txt("experiments/D2-pocket-top/rtl/derived/d2_sram_port.sv")
    pll = txt("experiments/D2-pocket-top/rtl/mf_pll_ga2.v")
    sprite_ok = re.search(r"\bs32_sprite\b[^;]*?\)\s*sprite\s*\(", core_v, re.S) is not None
    names = {
        "apf_top: core_top ic": re.search(r"\bcore_top\s+ic\s*\(", apf_top) is not None,
        "core_top: mf_pll_ga2 mp": re.search(r"\bmf_pll_ga2\s+mp\s*\(", top) is not None,
        "mf_pll_ga2: pll_inst / altera_pll_i": "mf_pll_ga2_0002 pll_inst" in pll and ") altera_pll_i (" in pll,
        "core_top: altddio_out sdramclk_ddr": re.search(r"\)\s*sdramclk_ddr\s*\(", top) is not None,
        "core_top: d2_sram_port sram_port": re.search(r"\bd2_sram_port\s+sram_port\s*\(", top) is not None,
        "d2_sram_port: reg q": re.search(r"output\s+reg\s+\[15:0\]\s+q\b", sram) is not None,
        **({"s32_core: s32_v60 v60": re.search(r"\bs32_v60\b[^;]*?\)\s*v60\s*\(", core_v, re.S) is not None,
            "s32_v60: v2_core core": re.search(r"\bv2_core\b[^;]*?\)\s*core\s*\(", v60, re.S) is not None} if not FXV else {
            # lib/xfit (fx, U11 / U12): the fx core instantiates the generated wrapper s32_v60_fx as v60 (never s32_v60), the wrapper
            # v2_core_fx as core directly (no level between; never v2_core), v2_core_fx v2_useq_fx as useq (the post-map gate's store path), and
            # the project SDC names that hierarchy (s32_v60_fx:v60|v2_core_fx:core), never s32_v60:v60
            "s32_core: s32_v60_fx v60 (fx)": re.search(r"\bs32_v60_fx\b[^;]*?\)\s*v60\s*\(", core_v, re.S) is not None
                                              and re.search(r"\bs32_v60\b[^;]*?\)\s*v60\s*\(", core_v, re.S) is None,
            "s32_v60_fx: v2_core_fx core (fx)": re.search(r"\bmodule\s+s32_v60_fx\b", fxv60) is not None
                                              and len(re.findall(r"\bv2_core_fx\b[^;]*?\)\s*core\s*\(", fxv60, re.S)) == 1
                                              and re.search(r"\bv2_core\b[^;]*?\)\s*core\s*\(", fxv60, re.S) is None
                                              and len(re.findall(r"^\s*[A-Za-z_]\w*\s+(?:#\s*\(.*?\)\s*)?[A-Za-z_]\w*\s*\(", re.sub(r"\bmodule\b.*?\);", "", fxv60, count=1, flags=re.S), re.M | re.S)) == 1,
            "v2_core_fx: v2_useq_fx useq (fx)": re.search(r"\bmodule\s+v2_core_fx\b", fxv2) is not None
                                                 and len(re.findall(r"\bv2_useq_fx\b[^;]*?\)\s*useq\s*\(", fxv2, re.S)) == 1
                                                 and re.search(r"\bv2_useq\b[^;]*?\)\s*useq\s*\(", fxv2, re.S) is None,
            "core SDC: s32_v60_fx:v60|v2_core_fx:core (fx)": "s32_v60_fx:v60|v2_core_fx:core" in sdc_t and "s32_v60:v60|v2_core:core" not in sdc_t
                                                            and "s32_v60_fx:v60|v2_core:core" not in sdc_t}),
        "s32_core: s32_sprite sprite": sprite_ok,
        "core_top ports dram_clk / sram_dq": re.search(r"output[^;,]*\bdram_clk\b", top + apf_top) is not None and "sram_dq" in top,
    }
    if config in ("au", "au3"):   # the appendix's object names: wvps|sdr_p4_dout, the cram0_dq port
        wv = txt("experiments/D2-pocket-top/rtl/d2_wave_psram.sv")
        names["core_top: d2_wave_psram wvps"] = re.search(r"\bd2_wave_psram\s+wvps\s*\(", top) is not None
        names["d2_wave_psram: reg sdr_p4_dout"] = re.search(r"output\s+reg\s+\[15:0\]\s+sdr_p4_dout\b", wv) is not None
        names["core_top port cram0_dq"] = re.search(r"inout\s+wire\s+\[15:0\]\s+cram0_dq\b", top) is not None
    if config == "au3":   # the au3 appendix's object names: rmps|sdr_p3_dout, the cram1_dq port
        rp = txt("experiments/D2-pocket-top/rtl/d2_rom_psram.sv")
        names["core_top: d2_rom_psram rmps"] = re.search(r"\bd2_rom_psram\s+rmps\s*\(", top) is not None
        names["d2_rom_psram: reg sdr_p3_dout"] = re.search(r"output\s+reg\s+\[15:0\]\s+sdr_p3_dout\b", rp) is not None
        names["core_top port cram1_dq"] = re.search(r"inout\s+wire\s+\[15:0\]\s+cram1_dq\b", top) is not None
    check("C13", all(names.values()), "C13 SDC object names exist in the RTL" + "".join(f"; MISSING {k}" for k, v in names.items() if not v))

    # ---- C14 accepted PLL
    sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest() if Path(p).is_file() else None
    compiled = [p for n, p in files if p.name == "mf_pll_ga2.v" and p.is_file()]
    hashes = {"repo rtl/mf_pll_ga2.v": sha(D2 / "rtl/mf_pll_ga2.v"), "PLL-diag copy": sha(ROOT / "experiments/PLL-diag/pocket/mf_pll_ga2.v")}
    hashes.update({f"compiled {p.name}": sha(p) for p in compiled})
    check("C14", len(compiled) == 1 and all(h == ACCEPTED_PLL_SHA256 for h in hashes.values()),
          f"C14 mf_pll_ga2.v (repo, PLL-diag copy, {len(compiled)} compiled) sha256 == accepted {ACCEPTED_PLL_SHA256[:12]}..."
          + "".join(f"; {k} {h and h[:12]}" for k, h in hashes.items() if h != ACCEPTED_PLL_SHA256))

    # ---- C15 upstream pin
    r = subprocess.run([sys.executable, "-B", str(ROOT / "tools/check_upstream.py")], capture_output=True, text=True)
    check("C15", r.returncode == 0, "C15 references/s32 at its pin and clean: " + ((r.stdout + r.stderr).strip().splitlines() or ["?"])[-1][:120])

    # ---- C16 seed in the allowed set
    try:
        from ci_request import SEEDS
        allowed = SEEDS[SEED_JOB] if SEED_JOB else SEEDS[{"sp": "d2sp", "spid": "spid", "univ": "univ", "au": "d2au", "au3": "d2au3", "rel": "rel"}.get(config, "d2")]   # fit = d2 / d2rbf
    except Exception as e:                                           # noqa: BLE001
        allowed, _e = set(), e
    rs = run.get("seed") if run else None
    check("C16", bool(allowed) and rs in allowed and (seed is None or (seed in allowed and seed == rs)),
          f"C16 seed: run.json {rs}, requested {seed}, allowed by ci_request.py {sorted(allowed)}")

    # ---- C17 the univ-only SDC fragment (A12)
    if config in ("univ", "rel"):
        shared = src_sdc.read_bytes() + ((HERE / "d2_au_constraints.sdc").read_bytes() + (HERE / "d2_au3_constraints.sdc").read_bytes() if config == "rel" else b"")
        if config == "rel" and REL_PROFILE in prep.PROFILE_SDC_SUBST:   # lib/xfit (fx): the shared bytes as the profile's project has them (C4 checks the replacement)
            shared = prep.profile_sdc(shared, REL_PROFILE)
        got = core_sdc.read_bytes() if core_sdc.is_file() else b""
        pf = prep.PROFILE_SDC_FRAGMENT.get(REL_PROFILE) if config == "rel" else None   # lib/xfit HOLD_MULDIV (fx): A12, then A13 last
        if pf:
            pft = (ROOT / pf).read_text(errors="replace") if (ROOT / pf).is_file() else ""
            pf_b = pft.encode()
            ptail = got[len(got) - len(pf_b):] if pf_b and got.endswith(pf_b) else b""
            for label, text in (("repository profile fragment", pft), ("project core SDC, its last bytes", ptail.decode(errors="replace"))):
                code, cont = sdc_code(text)
                check("C17", tuple(code) == FX_FRAGMENT_CODE and not cont,
                      f"C17 {label}: code is exactly the approved {REL_PROFILE} A13 block ({len(FX_FRAGMENT_CODE)} lines)"
                      + (f"; comment continued by a backslash: {cont[:2]}" if cont else ""))
            wpf = {"path": pf, "sha256": sha(ROOT / pf) if (ROOT / pf).is_file() else None}
            check("C17", run.get("sdc_profile_fragment") == wpf, f"C17 run.json sdc_profile_fragment {run.get('sdc_profile_fragment')} == {wpf}")
            got = got[:len(got) - len(pf_b)] if ptail else got
        else:
            check("C17", "sdc_profile_fragment" not in run, f"C17 run.json records no profile SDC fragment (--config {config}, profile {REL_PROFILE})")
        tail = got[len(shared):] if got.startswith(shared) else got
        for label, text in (("repository fragment", frag_p.read_text(errors="replace") if frag_p.is_file() else ""),
                            ("project core SDC after the shared bytes", tail.decode(errors="replace"))):
            code, cont = sdc_code(text)
            extra = [l for l in code if l not in UNIV_FRAGMENT_CODE] + [l for l in UNIV_FRAGMENT_CODE if l not in code]
            check("C17", tuple(code) == UNIV_FRAGMENT_CODE and not cont,
                  f"C17 {label}: code is exactly the approved A12 block ({len(UNIV_FRAGMENT_CODE)} lines)"
                  + (f"; differs at {[x[:70] for x in extra[:3]]}" if extra else "") + (f"; comment continued by a backslash: {cont[:2]}" if cont else ""))
        want = {"path": prep.UNIV_SDC_FRAGMENT, "sha256": sha(frag_p) if frag_p.is_file() else None}
        check("C17", run.get("sdc_univ_fragment") == want and (config == "rel" and REL_PROFILE in prep.PROFILE_SDC_SUBST or "sdc_profile_subst" not in run),
              f"C17 run.json sdc_univ_fragment {run.get('sdc_univ_fragment')} == {want}")
        if config == "rel" and REL_PROFILE in prep.PROFILE_SDC_SUBST:   # lib/xfit (fx): the replacement is recorded
            wsub = [{"from": a, "to": b, "count": n} for a, b, n in prep.PROFILE_SDC_SUBST[REL_PROFILE]]
            check("C17", run.get("sdc_profile_subst") == wsub, f"C17 run.json sdc_profile_subst {run.get('sdc_profile_subst')} == {wsub}")
    else:
        check("C17", "sdc_univ_fragment" not in run and "sdc_profile_subst" not in run and "sdc_profile_fragment" not in run,
              f"C17 run.json records no univ-only or profile SDC fragment (--config {config})")
    return res


def report(res):
    fails = 0
    for cid, ok, msg in res:
        print(("ok    " if ok else "FAIL  ") + msg)
        fails += not ok
    return fails


# ---- negative controls --------------------------------------------------------------------------------------------------
def selftest(proj, tpl, tag, seed=None, pin=None, config="fit"):
    proj = proj.resolve()
    assert "build" in proj.parts, "negative controls write tampered copies; only inside build/"
    base = run_checks(proj, tpl, seed, pin, config)
    nbase = report(base)
    print(f"\nbaseline: {'PASS' if not nbase else 'FAIL'}\n")
    if nbase:
        return 1
    tampers = []

    def neg(name, expect, fn):
        tampers.append((name, expect, fn))      # fn(dir) may return a replacement pin path (tampered pins live next to the copy)

    def edit(f, fn):
        def go(d):
            p = d / f
            p.write_bytes(fn(p.read_bytes().decode()).encode())
        return go

    def qsf_sub(a, b, count=1):
        return edit("ga2_d2.qsf", lambda t: (_ for _ in ()).throw(AssertionError(a)) if a not in t else t.replace(a, b, count))

    neg("qsf-bare-lf", "C6", edit("ga2_d2.qsf", lambda t: t.replace("\r\n", "\n", 1)))
    for sn in synth_settings.SETS:               # the synthesis-settings experiment: every experimental set's QSF is refused
        if sn != synth_settings.PRODUCTION:
            neg(f"synth-set-{sn}", "C6", edit("ga2_d2.qsf", lambda t, sn=sn: synth_settings.apply(t, sn)))
    neg("synth-set-run-json", "C11", edit("run.json", lambda t: t.replace('"experiment": "D2",', '"experiment": "D2",\n  "synth_set": "bal",', 1)))
    neg("hex-flip", "C8", edit("v2_cstore.hex", lambda t: t[:-2] + ("0" if t[-2] != "0" else "1") + t[-1:]))
    neg("v25-microcode-flip", "C8", edit("microcode.bin", lambda t: ("1" if t[0] != "1" else "0") + t[1:]))
    neg("sdc-changed", "C4", edit("core/core_constraints.sdc", lambda t: t + "# tampered\n"))
    neg("sdc-file-added-to-qsf", "C4", edit("ga2_d2.qsf", lambda t: t + "set_global_assignment -name SDC_FILE core/core_constraints.sdc\n"))

    def second_sdc(d):
        (d / "core" / "extra.sdc").write_text("derive_clock_uncertainty\n")
        edit("ga2_d2.qsf", lambda t: t + "set_global_assignment -name SDC_FILE core/extra.sdc\n")(d)
    neg("second-sdc", "C4", second_sdc)
    neg("sdc-read-twice", "C4", edit("apf/apf_constraints.sdc", lambda t: t + '\nread_sdc "core/core_constraints.sdc"\n'))
    neg("sram-lvcmos", "C6", qsf_sub('IO_STANDARD "3.3-V LVTTL" -to sram_a[0]', 'IO_STANDARD "3.3-V LVCMOS" -to sram_a[0]'))
    neg("io-line-removed", "C6", qsf_sub("set_instance_assignment -name FAST_INPUT_REGISTER ON -to sram_dq[*]\r\n", ""))
    neg("pin-moved", "C6", edit("ga2_d2.qsf", lambda t: re.sub(r"(set_location_assignment PIN_\w+ -to sram_a\[0\])", lambda m: m.group(1).replace("PIN_", "PIN_X", 1), t, count=1)))

    def io_not_applied(d):
        kept = [l for l in (Path(tpl) / "ap_core.qsf").read_bytes().decode().splitlines(keepends=True) if not any(x in l for x in prep.DROP)]
        old = (d / "ga2_d2.qsf").read_bytes().decode()
        tail = old[old.index("\n# ---- D2 Pocket top (prepare_quartus_d2.py) ----"):]
        (d / "ga2_d2.qsf").write_bytes(("".join(kept) + tail).encode())
    neg("io-not-applied", "C6", io_not_applied)

    def pll_copy(mod):
        def go(d):
            t = (D2 / "rtl/mf_pll_ga2.v").read_text()
            (d / "mf_pll_ga2.v").write_text(mod(t))
            edit("d2_core.qip", lambda q: re.sub(r"\[file join \$::quartus\(qip_path\) \S*rtl/mf_pll_ga2\.v\]", "[file join $::quartus(qip_path) mf_pll_ga2.v]", q))(d)
        return go
    neg("pll-vco-infeasible", "C7", pll_copy(lambda t: t.replace('"96.634615 MHz"', '"100.000000 MHz"')))
    neg("pll-4-outputs", "C7", pll_copy(lambda t: t.replace('.output_clock_frequency4    ("12.079326 MHz")', '.output_clock_frequency4    ("0 MHz")')))

    def second_pll(d):
        t = (D2 / "rtl/mf_pll_ga2.v").read_text()
        (d / "extra_pll.v").write_text(t.replace("mf_pll_ga2", "mf_pll_extra"))
        edit("d2_core.qip", lambda q: q + "set_global_assignment -name VERILOG_FILE [file join $::quartus(qip_path) extra_pll.v]\n")(d)
    neg("second-pll", "C7", second_pll)
    neg("template-core-file", "C3", edit("ga2_d2.qsf", lambda t: t + "set_global_assignment -name VERILOG_FILE core/core_top.v\n"))
    neg("apf-common-changed", "C3", edit("apf/common.v", lambda t: t + "// tampered\n"))
    if config in prep.apf_overlay.CONFIGS:   # v0.3.0: the overlay must be present and exactly the verified one
        def apf_original(d):
            (d / "apf" / "io_pad_controller.v").write_bytes((tpl / "apf" / "io_pad_controller.v").read_bytes())
        neg("apf-overlay-missing", "C3", apf_original)
        neg("apf-overlay-tampered", "C3", edit("apf/io_pad_controller.v", lambda t: t.replace("cont_poll_done <= ~cont_poll_done;", "cont_poll_done <= 1'b1;", 1)))
        def apf_top_original(d):
            (d / "apf" / "apf_top.v").write_bytes((tpl / "apf" / "apf_top.v").read_bytes())
        neg("apf-top-original", "C3", apf_top_original)
    neg("signaltap-on", "C5", qsf_sub("ENABLE_SIGNALTAP OFF", "ENABLE_SIGNALTAP ON"))
    neg("wrong-device", "C5", qsf_sub("DEVICE 5CEBA4F23C8", "DEVICE 5CEBA2F23C8"))
    neg("no-synthesis-macro", "C1", qsf_sub('set_global_assignment -name VERILOG_MACRO "SYNTHESIS=1"\r\n', ""))
    neg("macro-in-qip", "C1", edit("d2_core.qip", lambda t: t + 'set_global_assignment -name VERILOG_MACRO "FOO=1"\n'))
    neg("qip-path-missing", "C2", edit("d2_core.qip", lambda t: t.replace("rtl/d2_ack_stub.sv", "rtl/d2_ack_stub_missing.sv", 1)))

    def qip_sub(a, b):
        return edit("d2_core.qip", lambda q: (_ for _ in ()).throw(AssertionError(a)) if a not in q else q.replace(a, b))

    def src_sub(rel, a, b):   # v050 INT-A (lib/ana Codex CX5 r1 #2): edit a generated RTL file's TEXT for one tampered run (_SRC_EDIT, cleared after it)
        def go(d):
            def f(t):
                if t.count(a) != 1:
                    raise AssertionError(f"{a!r} x{t.count(a)} in {rel}")
                return t.replace(a, b)
            f((ROOT / "experiments" / rel).read_text())   # applies? (raises here, inside fn, so the loop reports it)
            _SRC_EDIT[rel] = f
        return go
    def qip_add_r(rel_to_root):   # a file compiled IN ADDITION (moved up from the rel block: the std2 duplicate-module negative uses it earlier)
        def go(d):
            r_ = os.path.relpath(ROOT / rel_to_root, d).replace(os.sep, "/")
            edit("d2_core.qip", lambda q: q + f"set_global_assignment -name SYSTEMVERILOG_FILE [file join $::quartus(qip_path) {r_}]\n")(d)
        return go

    if config == "rel":   # release/s32-v1: au3's controls re-targeted to the rel top / univ core, + univ's
        U = "U1-universal/rtl/derived/"
        CORE_Q = PCORE.get(REL_PROFILE, U + "s32_core_d2_univ.sv")   # lib/xfit: fx (lib/ana: ana) compiles its core variant instead
        neg("s2-core", "C9", qip_sub(CORE_Q, "D2-pocket-top/rtl/derived/s32_core_d2.sv"))
        neg("fit-core", "C9", qip_sub(CORE_Q, "D2-pocket-top/rtl/derived/s32_core_d2_fit.sv"))
        neg("sp-core", "C9", qip_sub(CORE_Q, "D2-pocket-top/rtl/derived/s32_core_d2_sp.sv"))
        neg("window-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "sp_spriteram_win" not in l) + "\n"))
        neg("upstream-sdram", "C9", qip_sub("SP-sprite-path/rtl/derived/sp_sdram.sv", "references/s32/rtl/mem/sdram.sv"))
        neg("upstream-sprite", "C9", qip_sub("U1-universal/rtl/derived/s32_sprite_u1.sv", "references/s32/rtl/video/s32_sprite.sv"))
        neg("r3-sprite", "C9", qip_sub("U1-universal/rtl/derived/s32_sprite_u1.sv", "D2-pocket-top/rtl/derived/s32_sprite_d2.sv"))
        neg("ungated-sprite", "C9", qip_sub("U1-universal/rtl/derived/s32_sprite_u1.sv", "D2-pocket-top/rtl/derived/s32_sprite_d2_au3.sv"))   # A3-SR
        neg("sram-arb-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "u1_sram_arb.sv" not in l) + "\n"))
        neg("eng-if-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "u1_spr_eng_if.sv" not in l) + "\n"))
        neg("gun-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "u1_gun.sv" not in l) + "\n"))
        RT = "U1-universal/rtl/derived/" + REL_TOPS_ALL[REL_PROFILE]
        if REL_PROFILE in CDC_PROFS and REL_PROFILE != "ana":   # v050 INT-A: the coherent crossings (Codex CX6 #2 / r2 #10, CX4 #1); ana: lib/ana's own (same name, same edit)
            neg("u1-cdc-word-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "u1_cdc_word.sv" not in l) + "\n"))
        if REL_PROFILE in ("std", "a3"):
            neg(f"{REL_PROFILE}-ctl-perbit", "C9", src_sub(RT, "u1_cdc_word #(.W(20)) k2x (", "u1_cdc_word_x #(.W(20)) k2x ("))
            neg(f"{REL_PROFILE}-ctl-guard-unbounded", "C9", src_sub(RT, "q1 = r1 & ~g1 & {16{~hxg}}, q2 = r2 & ~g2 & {16{~hxg}},", "q1 = r1 & ~g1 & {16{~hx}}, q2 = r2 & ~g2 & {16{~hx}},"))
            neg(f"{REL_PROFILE}-ctl-rst-off", "C9", src_sub(RT, ".clk_74a(clk_74a), .rst(!locked_s), .key(cont1_key[15:0]),", ".clk_74a(clk_74a), .rst(1'b0), .key(cont1_key[15:0]),"))
            neg(f"{REL_PROFILE}-mouse-speed-perbit", "C9", src_sub(RT, "    wire  [3:0] ms_s = {ms_q, 2'b00};", "    reg   [3:0] ms_s = 4'd0; always @(posedge clk_sys) ms_s <= {ms_s[1:0], ms_74};"))
        if REL_PROFILE == "a3":
            neg("a3-gun-live-perbit", "C9", src_sub(RT, "wire [15:0] j2e = swap ? jy1 : j2_c;", "wire [15:0] j2e = swap ? jy1 : j2_s;"))
            neg("a3-gun-cdc-clock-off", "C9", src_sub(RT, ".clk_74a(clk_74a), .xrst(!locked_s),", ".clk_74a(clk_sys), .xrst(!locked_s),"))
        if REL_PROFILE == "fx":
            neg("fx-ctl-perbit", "C9", src_sub("U1-universal/rtl/fx_controls.sv", "u1_cdc_word #(.W(20)) k2x (", "u1_cdc_word_x #(.W(20)) k2x ("))
            neg("fx-ctl-guard-unbounded", "C9", src_sub("U1-universal/rtl/fx_controls.sv", "q1 = r1 & ~g1 & {16{~hg}}, q2 = r2 & ~g2 & {16{~hg}};", "q1 = r1 & ~g1 & {16{~hold}}, q2 = r2 & ~g2 & {16{~hold}};"))
            neg("fx-ctl-clock-off", "C9", src_sub(RT, ".clk_74a(clk_74a), .rst(!locked_s), .key(cont1_key[15:0]),", ".clk_74a(clk_sys), .rst(!locked_s), .key(cont1_key[15:0]),"))
        if REL_PROFILE in SRAM_DR_PROFS:   # v050 INT-A: Codex CX1 r2 #2
          if REL_PROFILE != "ana":   # ana: lib/ana's own negatives (same names, same edits)
              neg(f"{REL_PROFILE}-sram-mode-unfixed", "C9", src_sub(RT, "u1_sram_mode_dr sram_mode (", "u1_sram_mode sram_mode ("))
              neg(f"{REL_PROFILE}-sram-mode-wpend-off", "C9", src_sub(RT, ".w_pend(xw_busy),", ".w_pend(1'b0),"))
              neg(f"{REL_PROFILE}-sram-mode-dr-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "u1_sram_mode_dr.sv" not in l) + "\n"))
              neg(f"{REL_PROFILE}-sram-mode-dr-stale", "C9", src_sub(SRAM_DR, "(!sext || (arb_idle && !w_pend))", "(!sext || arb_idle)"))
        else:
            neg(f"{REL_PROFILE}-sram-mode-dr-added", "C9", edit("d2_core.qip", lambda q: q + "set_global_assignment -name SYSTEMVERILOG_FILE [file join $::quartus(qip_path) " + str(ROOT / "experiments" / SRAM_DR) + "]\n"))
        RT = U + REL_TOPS_ALL[REL_PROFILE]   # PROF: the profile's top
        neg("fit-top", "C9", qip_sub(RT, "D2-pocket-top/rtl/d2_core_top.sv"))
        neg("au3-top", "C9", qip_sub(RT, "D2-pocket-top/rtl/derived/d2_core_top_au3.sv"))
        neg("univ-top", "C9", qip_sub(RT, U + "d2_core_top_univ.sv"))
        if REL_PROFILE != "univ":   # PROF: the universal release top (or another profile's) instead of / beside this profile's, and the run.json record
            neg("prof-rel-top", "C9", qip_sub(RT, U + REL_TOPS["univ"]))
            neg("prof-other-top", "C9", qip_sub(RT, U + REL_TOPS["std" if REL_PROFILE == "a3" else "a3"]))
            neg("prof-run-json-profile-dropped", "C11", edit("run.json", lambda t: re.sub(r'\s*"rel_profile": "[a-z0-9]+",?', "", t, count=1)))
            neg("prof-run-json-profile-univ", "C11", edit("run.json", lambda t: t.replace(f'"rel_profile": "{REL_PROFILE}"', '"rel_profile": "univ"', 1)))
        if REL_PROFILE == "ana":    # lib/ana: its own files and core variant (the fx-base negatives below apply as well)
            neg("ana-fx-core", "C9", qip_sub(ANA_CORE, FX_CORE))
            neg("ana-univ-core", "C9", qip_sub(ANA_CORE, U + "s32_core_d2_univ.sv"))
            neg("ana-io-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "ana_io.sv" not in l) + "\n"))
            neg("ana-opreq-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "fx_opreq.sv" not in l) + "\n"))   # v0.4.0 operator entries
            neg("ana-fx-top", "C9", qip_sub(RT, U + "d2_core_top_fx.sv"))
            neg("ana-fx-bus", "C9", qip_sub(ANA_BUS, "U1-universal/rtl/derived/s32_v60_bus_fm.sv"))   # lever 1: fx's adapter instead of the posted-write one
            neg("ana-post-win-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "m32_post_win.sv" not in l) + "\n"))   # m32 CX1 #1
            neg("u1-cdc-word-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "u1_cdc_word.sv" not in l) + "\n"))   # CX4 #1 / CX6
            neg("ana-rst-drain-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "m32_rst_drain.sv" not in l) + "\n"))   # m32 CX1 #2
            # Codex CX5 r1 #2: the integration points themselves (generated top / core text, edited for one tampered run through _SRC_EDIT):
            # every reset cause disabled in turn, the post window bypassed or fed the wrong address, post_en tied off, the drain disconnected
            RW = "!vd_s[1] || !reset_n_s || !locked_s || !(wv_clear_done || wclr_to) || !rp_vf_done || !u1_ok || !wram_clr_done || u1_mhold;"
            for cn, cause in (("vd", "!vd_s[1]"), ("reset-n", "!reset_n_s"), ("locked", "!locked_s"), ("wave-clear", "!(wv_clear_done || wclr_to)"),
                              ("verify", "!rp_vf_done"), ("cfg-ok", "!u1_ok"), ("wram-clear", "!wram_clr_done"), ("mhold", "u1_mhold")):
                neg(f"ana-reset-cause-off-{cn}", "C9", src_sub(RT, RW, RW.replace(cause, "1'b0", 1)))
            neg("ana-rst-from-want", "C9", src_sub(RT, "if (rd_go) begin rst_r <= 1'b1;", "if (rd_want) begin rst_r <= 1'b1;"))
            neg("ana-core-reset-bypasses-drain", "C9", src_sub(RT, ".rst(rst_r), .video_rst(vrst_r),", ".rst(rst_r || !reset_n_s), .video_rst(vrst_r),"))   # CX5 r2
            neg("ana-drain-bypassed", "C9", src_sub(RT, ".now(!locked_s || rst_r),", ".now(1'b1),"))   # CX5 r2: every cause acts at once
            neg("ana-adapter-reset-off", "C9", src_sub(ANA_CORE, ".clk(clk_sys), .ce(ce_cpu), .rst(rst), .fast(u10_fast_ok),", ".clk(clk_sys), .ce(ce_cpu), .rst(1'b0), .fast(u10_fast_ok),"))   # CX5 r2
            neg("ana-drain-busy-off", "C9", src_sub(RT, ".busy(pw_busy), .go(rd_go)", ".busy(1'b0), .go(rd_go)"))
            neg("ana-core-pw-hold-off", "C9", src_sub(RT, ".pw_hold(rd_hold), .pw_busy(pw_busy),", ".pw_hold(1'b0), .pw_busy(pw_busy),"))
            neg("ana-post-window-bypassed", "C9", src_sub(ANA_CORE, ".post_en(u10_post_ok),", ".post_en(1'b1),"))
            neg("ana-post-en-tied-off", "C9", src_sub(ANA_CORE, ".post_en(u10_post_ok),", ".post_en(1'b0),"))
            neg("ana-post-window-address", "C9", src_sub(ANA_CORE, "m32_post_win post_win (.a(u10_ca),", "m32_post_win post_win (.a(24'd0),"))
            neg("ana-post-window-overridden", "C9", src_sub(ANA_CORE, "wire u10_post_ok;", "wire u10_post_ok; assign u10_post_ok = 1'b1;"))
            neg("ana-diag-at-screen", "C9", src_sub(RT, ".DIAG_ADDR(32'h9000001C)", ".DIAG_ADDR(32'h90000014)"))   # HW2 collision matrix
            neg("ana-diag-default", "C9", src_sub(RT, "fx_opreq #(.DIAG_ADDR(32'h9000001C)) opreq (", "fx_opreq opreq ("))   # fx's default = 0x90000014
            neg("ana-decodes-screen", "C9", src_sub(RT, "bridge_addr == 32'h90000018)", "bridge_addr == 32'h90000014)"))   # any decode at 0x14
            neg("ana-adapter-pw-hold-off", "C9", src_sub(ANA_CORE, ".pw_hold(pw_hold), .pw_busy(pw_busy),", ".pw_hold(1'b0), .pw_busy(pw_busy),"))
            # Codex CX1 r2 #2: the drained SRAM mode switch, and the shipped configurations against the top's compiled scope
            neg("ana-sram-mode-unfixed", "C9", src_sub(RT, "u1_sram_mode_dr sram_mode (", "u1_sram_mode sram_mode ("))
            neg("ana-sram-mode-wpend-off", "C9", src_sub(RT, ".w_pend(xw_busy),", ".w_pend(1'b0),"))
            neg("ana-sram-mode-dr-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "u1_sram_mode_dr.sv" not in l) + "\n"))
            neg("ana-sram-mode-dr-stale", "C9", src_sub(SRAM_DR, "(!sext || (arb_idle && !w_pend))", "(!sext || arb_idle)"))
            neg("ana-scope-sext-off", "C9", src_sub(RT, "u1_board_cfg_ana cfg (", "u1_board_cfg_ana #(.SCOPE_SEXT(1'b0)) cfg ("))   # lib/m32 T12's refusal
            neg("ana-scope-desc-dropped", "C9", src_sub(RT, "(dsc == 32'h80009008 && w[6] == 16'h0004) /* slipstrm / slipstrmh */) &&", "1'b0) &&"))   # slipstrm out of scope
            neg("ana-scope-only-jpark", "C9", src_sub(RT, "u1_board_cfg_ana cfg (", "u1_board_cfg_ana #(.SCOPE_ONLY(32'h83000408)) cfg ("))   # radm / radr / slipstrm refused
            # Codex CX7 r1 #1: spellings the former parser read as the default (SCOPE_SEXT 1) while the RTL elaborates 0, and overrides it cannot
            # account for (refused, never defaulted)
            neg("ana-scope-sext-space", "C9", src_sub(RT, "u1_board_cfg_ana cfg (", "u1_board_cfg_ana #(.SCOPE_SEXT (1'b0)) cfg ("))
            neg("ana-scope-sext-unsized", "C9", src_sub(RT, "u1_board_cfg_ana cfg (", "u1_board_cfg_ana #(.SCOPE_SEXT(0)) cfg ("))
            neg("ana-scope-sext-truncated", "C9", src_sub(RT, "u1_board_cfg_ana cfg (", "u1_board_cfg_ana #( .SCOPE_SEXT ( 2 ) ) cfg ("))   # [0:0]: 2 -> 0
            neg("ana-scope-positional", "C9", src_sub(RT, "u1_board_cfg_ana cfg (", "u1_board_cfg_ana #(32'd0, 1'b1, 1'b1) cfg ("))
            neg("ana-scope-expression", "C9", src_sub(RT, "u1_board_cfg_ana cfg (", "u1_board_cfg_ana #(.SCOPE_SEXT(1'b1 & 1'b1)) cfg ("))
            neg("ana-scope-defparam", "C9", src_sub(RT, "u1_board_cfg_ana cfg (", "defparam cfg.SCOPE_SEXT = 1'b0;\nu1_board_cfg_ana cfg ("))
        if REL_PROFILE == "std2":   # lib/ana: its own files and core variant
            neg("std2-univ-core", "C9", qip_sub(STD2_CORE, U + "s32_core_d2_univ.sv"))
            # Codex CX7 r1 #1: the std2 instance's scope, spelled as the former parser could not read it
            neg("std2-scope-only-space", "C9", src_sub(RT, ".SCOPE_ONLY(32'h83000026),", ".SCOPE_ONLY (32'h83000027),"))   # Arabian Fight out of scope
            neg("std2-scope-positional", "C9", src_sub(RT, "u1_board_cfg_std2 #(.SCOPE_ONLY(32'h83000026), .SCOPE_GUN(1'b0), .SCOPE_SEXT(1'b0)) cfg (",
                                                       "u1_board_cfg_std2 #(32'h83000026, 1'b0, 1'b0) cfg ("))
            neg("std2-opreq-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "fx_opreq.sv" not in l) + "\n"))   # v0.4.0 operator entries
            V25S = "U1-universal/rtl/derived/s32_v25_cpu_std2.sv"   # the divider / pause text the structure check reads (CX3 r2 N1 form)
            neg("std2-v25-pause-ungated", "C9", src_sub(V25S, "wire       v25_ce = v25_ce_q & ~pause_v25;", "wire       v25_ce = v25_ce_q;"))
            neg("std2-v25-pck-bypassed", "C9", src_sub(V25S, "v25_ce_q    <= v25_pck_cnt >= v25_pck_last;", "v25_ce_q    <= 1'b1;"))
            neg("std2-upstream-v25-also", "C9", qip_add_r("references/s32/rtl/cpu/v25/s32_v25_cpu.sv"))   # Quartus 10228 (fit 50478367725): duplicate modules
            neg("std2-v25-divider-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "s32_v25_cpu_std2.sv" not in l) + "\n"))
            neg("std2-p5owner-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "std2_p5_owner.sv" not in l) + "\n"))
            neg("std2-std-top", "C9", qip_sub(RT, U + "d2_core_top_std.sv"))
            def std2_obs(d):   # Codex CX3 #8: the simulation-only V25 observer put into the synthesis list must be refused (C9 want0)
                rel = os.path.relpath(ROOT / "experiments/ANA-profile/std2/std2_v25_obs.sv", d).replace(os.sep, "/")
                edit("d2_core.qip", lambda q: q + f"set_global_assignment -name SYSTEMVERILOG_FILE [file join $::quartus(qip_path) {rel}]\n")(d)
            neg("std2-v25-observer-in-qip", "C9", std2_obs)
        if REL_PROFILE in FXB:     # lib/xfit: the fx-only files and the core variant (lib/ana: the fx-base ones for ana too)
            if REL_PROFILE == "fx":
                neg("fx-univ-core", "C9", qip_sub(FX_CORE, U + "s32_core_d2_univ.sv"))
                neg("fx-controls-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "fx_controls.sv" not in l) + "\n"))
            neg("fx-pr-hold-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "fx_pr_hold.sv" not in l) + "\n"))
            if REL_PROFILE == "fx":
                neg("fx-opreq-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "fx_opreq.sv" not in l) + "\n"))   # FX2
            neg("fx-sdc-wrong-entity", "C4", edit("core/core_constraints.sdc", lambda s: s.replace("s32_v60_fx:v60|v2_core_fx:core", "s32_v60_fy:v60|v2_core_fx:core", 1)))
            neg("fx-sdc-u11-core-name", "C4", edit("core/core_constraints.sdc", lambda s: s.replace("s32_v60_fx:v60|v2_core_fx:core", "s32_v60_fx:v60|v2_core:core")))
            neg("fx-sdc-not-replaced", "C4", edit("core/core_constraints.sdc", lambda s: s.replace("s32_v60_fx:v60|v2_core_fx:core", "s32_v60:v60|v2_core:core")))
            neg("fx-sdc-extra-replacement", "C4", edit("core/core_constraints.sdc", lambda s: s.replace("s32_v60:v60|*", "s32_v60_fx:v60|*", 1)))
            neg("fx-sdc-one-of-two", "C4", edit("core/core_constraints.sdc", lambda s: s.replace("s32_v60_fx:v60|v2_core_fx:core", "s32_v60:v60|v2_core:core", 1)))
            neg("fx-sdc-subst-run-json", "C17", edit("run.json", lambda s: re.sub(r'\s*"sdc_profile_subst": \[[^\]]*\],?', "", s, count=1)))
            # HOLD_MULDIV: the fx-only fitter hold target A13 (C4 / C12 / C17)
            A13V = "set_min_delay -from $sys_clk -to $fx_md_dst 0.250"
            neg("fx-a13-missing", "C4", edit("core/core_constraints.sdc", lambda s: s[:s.rindex("# ---- xfit, profile fx only")]))
            neg("fx-a13-value", "C4", edit("core/core_constraints.sdc", lambda s: s.replace(A13V, A13V[:-5] + "0.050", 1)))
            neg("fx-a13-sta-too", "C4", edit("core/core_constraints.sdc", lambda s: s.replace('if {$::TimeQuestInfo(nameofexecutable) eq "quartus_fit"} {\n    set fx_md_dst', 'if {1} {\n    set fx_md_dst', 1)))
            neg("fx-a13-tag-removed", "C4", edit("core/core_constraints.sdc", lambda s: s.replace("ASSUMPTION: A13", "NOTE: A13", 1)))
            neg("fx-a13-before-a12", "C4", edit("core/core_constraints.sdc", lambda s: (lambda i, j: s[:j] + s[i:] + s[j:i])(s.rindex("# ---- xfit, profile fx only"), s.rindex("# ---- U1b, univ configuration only"))))
            neg("fx-a13-run-json", "C17", edit("run.json", lambda s: re.sub(r'\s*"sdc_profile_fragment": \{[^}]*\},?', "", s, count=1)))
            neg("fx-a13-run-json-sha", "C17", edit("run.json", lambda s: re.sub(r'("sdc_profile_fragment": \{\s*"path": "[^"]+",\s*"sha256": ")(.)', lambda m: m.group(1) + ("0" if m.group(2) != "0" else "1"), s, count=1)))
            neg("fx-v60-qip-swap", "C9", qip_sub(FX_V60, "D2-pocket-top/rtl/derived/s32_core_d2.sv"))
            neg("fx-core-v2-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "v2_core_fx.sv" not in l) + "\n"))
            neg("fx-sdram-fx-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "sp_sdram_fx.sv" not in l) + "\n"))   # U13S
            neg("fx-sdram-fx-twice", "C9", edit("d2_core.qip", lambda q: q + next(l for l in q.splitlines() if "sp_sdram_fx.sv" in l) + "\n"))
            neg("fx-decoder-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "v2_decode_fx.sv" not in l) + "\n"))
            def fx_obs_add(d):   # the simulation-only render-slack observer added to the synthesis list
                r_ = os.path.relpath(ROOT / "experiments/U10-throughput/tb/u13s_slack_obs.sv", d).replace(os.sep, "/")
                edit("d2_core.qip", lambda q: q + f"set_global_assignment -name SYSTEMVERILOG_FILE [file join $::quartus(qip_path) {r_}]\n")(d)
            neg("fx-slack-observer-synth", "C9", fx_obs_add)
            neg("fx-cs-hi-missing", "C8", lambda d: (d / prep.CS_HI_FILE).unlink())
            def cs_shift(d):     # the boundary moved by one word: the image's last word becomes the hi file's first, the hi file keeps its length
                lo_w, hi_w = (d / "v2_cstore.hex").read_text().split(), (d / prep.CS_HI_FILE).read_text().split()
                (d / "v2_cstore.hex").write_text("".join(x + "\n" for x in lo_w[:-1]))
                (d / prep.CS_HI_FILE).write_text("".join(x + "\n" for x in lo_w[-1:] + hi_w[:-1]))
            neg("fx-cs-hi-shifted", "C8", cs_shift)
            neg("fx-cs-hi-nonzero-padding", "C8", edit(prep.CS_HI_FILE, lambda t: t[:-2] + "1\n"))
            neg("fx-cs-hi-line-count", "C8", edit(prep.CS_HI_FILE, lambda t: t[:t.rindex("\n", 0, len(t) - 1) + 1]))
            def seq_image(d):    # LIB-U12 r1 #2: an image without sq (every dispatch word's JADDR zeroed) under SEQ_FX 1, with a pin
                lines = (d / "v2_cstore.hex").read_text().split()       # that matches it (so only the form check can catch it)
                out = []
                for x in lines:
                    w = int(x, 16)
                    out.append(f"{(w & ~(0xFFF << 8)) if w & 7 == 5 else w:0{len(x)}x}")
                (d / "v2_cstore.hex").write_text("".join(x + "\n" for x in out))
                pj = json.loads(Path(pin).read_text())
                pj["images_sha256"]["m1_cstore.hex"] = hashlib.sha256((d / "v2_cstore.hex").read_bytes()).hexdigest()
                q = d.parent / (d.name + ".pin.json")
                q.write_text(json.dumps(pj, indent=1, sort_keys=True) + "\n")
                return q
            if pin is not None:
                neg("fx-seq-image-without-sq", "C8", seq_image)
            neg("fx-seq-form-0", "C8", qsf_sub('set_global_assignment -name VERILOG_MACRO "SYNTHESIS=1"',
                                               'set_global_assignment -name VERILOG_MACRO "SYNTHESIS=1"\r\nset_global_assignment -name VERILOG_MACRO "U12_SEQ_FX=1\'b0"'))
            neg("fx-seq-run-json", "C11", edit("run.json", lambda t: t.replace('"seq_fx": 1', '"seq_fx": 0', 1)))
            neg("fx-image-check-run-json", "C11", edit("run.json", lambda t: t.replace(" offenders=0", " offenders=1", 1)))
            neg("fx-cs-run-json", "C11", edit("run.json", lambda t: re.sub(r'\s*"cs_split": \{[^}]*\},?', "", t, count=1)))
            neg("fx-useq-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "v2_useq_fx.sv" not in l) + "\n"))
            _pt = REL_TOPS_ALL[REL_PROFILE]   # lib/ana: the profile's own top (d2_core_top_fx.sv for fx, unchanged)
            neg("fx-std-top-beside", "C9", edit("d2_core.qip", lambda q: "".join(l + "\n" + (l.replace(_pt, "d2_core_top_std.sv") + "\n" if _pt in l else "")
                                                                      for l in q.splitlines())))
        neg("wq4-queue", "C9", qip_sub("rtl/derived/d2_load_wq3.sv", "rtl/derived/d2_load_wq4.sv"))
        neg("rom-psram-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "d2_rom_psram" not in l) + "\n"))
        neg("wave-psram-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "d2_wave_psram" not in l) + "\n"))
        neg("sound-i2s-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "sound_i2s" not in l) + "\n"))
        neg("t80-vhdl-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if not l.rstrip().endswith("T80s.vhd]")) + "\n"))
        neg("eeprom-variant", "C9", qip_sub("references/s32/rtl/io/s32_io.sv", "experiments/WC-sim/rtl/sim_variants/s32_io_eep_mame.sv"))
        neg("eep-readback-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "sm_eep_bridge_rd" not in l) + "\n"))
        neg("board-cfg-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "u1_board_cfg" not in l) + "\n"))
        neg("au3-top-also", "C9", qip_add_r("experiments/D2-pocket-top/rtl/derived/d2_core_top_au3.sv"))
        neg("sp-core-also", "C9", qip_add_r("experiments/D2-pocket-top/rtl/derived/s32_core_d2_sp.sv"))
        neg("univ-top-also", "C9", qip_add_r("experiments/U1-universal/rtl/derived/d2_core_top_univ.sv"))
        SC, UNC = "core/core_constraints.sdc", "set_clock_uncertainty -hold -add -enable_same_physical_edge -from $sys_clk -to $u1_ram_clk 0.050"
        def sdc_sub_r(a, b):
            return edit(SC, lambda s: (_ for _ in ()).throw(AssertionError(a)) if a not in s else s.replace(a, b))
        neg("rel-fragment-missing", "C4", lambda d: (d / SC).write_bytes((HERE / "d2_core_constraints.sdc").read_bytes() + (HERE / "d2_au_constraints.sdc").read_bytes()
                                                                       + (HERE / "d2_au3_constraints.sdc").read_bytes()) and None)
        neg("rel-au3-appendix-dropped", "C4", lambda d: (d / SC).write_bytes((HERE / "d2_core_constraints.sdc").read_bytes() + (HERE / "d2_au_constraints.sdc").read_bytes()
                                                                           + (ROOT / prep.UNIV_SDC_FRAGMENT).read_bytes()) and None)
        neg("rel-base-constraint-changed", "C4", edit(SC, lambda t: t.replace("-max 19.0 [get_ports {sram_dq[*]}]", "-max 9.0 [get_ports {sram_dq[*]}]", 1)))
        neg("rel-appendix-false-path", "C4", edit(SC, lambda t: t.replace("# ---- ", "set_false_path -to [get_ports {cram1_*}]\n# ---- ", 1) if False else t + "set_false_path -to [get_ports {cram1_*}]\n"))
        neg("rel-hold-value", "C17", sdc_sub_r(UNC, UNC.replace(" 0.050", " 0.150")))
        neg("rel-hold-also-setup", "C17", sdc_sub_r(UNC, UNC.replace("-hold ", "")))
        neg("rel-hold-wrong-direction", "C17", sdc_sub_r(UNC, UNC.replace("-from $sys_clk -to $u1_ram_clk", "-from $u1_ram_clk -to $sys_clk")))
        neg("rel-false-path-added", "C17", sdc_sub_r(UNC, UNC + "\n    set_false_path -from $sys_clk -to $u1_ram_clk"))
        neg("rel-fragment-run-json", "C17", edit("run.json", lambda s: re.sub(r'("sdc_univ_fragment": \{\s*"path": "[^"]+",\s*"sha256": ")(.)',
                                                                            lambda m: m.group(1) + ("1" if m.group(2) != "1" else "0"), s, count=1)))
        neg("rel-a12-tag-removed", "C12", sdc_sub_r("ASSUMPTION: A12", "NOTE: A12"))
        # Codex REL-1 r1 finding 4: the parents' remaining fragment / appendix tamper classes
        neg("rel-hold-replaces-derived", "C17", sdc_sub_r(UNC, UNC.replace("-add ", "")))
        neg("rel-hold-sign-off-too", "C17", sdc_sub_r('if {$::TimeQuestInfo(nameofexecutable) eq "quartus_fit"} {\n    set u1_ram_clk',
                                                      'if {$::TimeQuestInfo(nameofexecutable) ne "quartus_map"} {\n    set u1_ram_clk'))
        neg("rel-multicycle-added", "C17", sdc_sub_r(UNC, UNC + "\n    set_multicycle_path -hold 1 -from $sys_clk -to $u1_ram_clk"))
        neg("rel-comment-continuation", "C17", sdc_sub_r("    " + UNC, "    # note \\\n    " + UNC))
        neg("rel-au-appendix-dropped", "C4", lambda d: (d / SC).write_bytes((HERE / "d2_core_constraints.sdc").read_bytes() + (HERE / "d2_au3_constraints.sdc").read_bytes()
                                                                          + (ROOT / prep.UNIV_SDC_FRAGMENT).read_bytes()) and None)
        neg("rel-shared-sdc-changed", "C4", sdc_sub_r("-from $sys_clk -to $sys_clk 0.050", "-from $sys_clk -to $sys_clk 0.040"))
        neg("rel-ar-assumption-removed", "C12", edit(SC, lambda t: t.replace("ASSUMPTION: AR1", "NOTE: AR1")))
        neg("rel-au-assumption-removed", "C12", edit(SC, lambda t: t.replace("ASSUMPTION: AU1", "NOTE: AU1")))
    elif config in ("sp", "spid", "univ"):
        core_name = "U1-universal/rtl/derived/s32_core_d2_univ.sv" if config == "univ" else "s32_core_d2_sp.sv"
        core_rep = (lambda n: "D2-pocket-top/rtl/derived/" + n) if config == "univ" else (lambda n: n)
        neg("s2-core", "C9", qip_sub(core_name, core_rep("s32_core_d2.sv")))
        neg("fit-core", "C9", qip_sub(core_name, core_rep("s32_core_d2_fit.sv")))
        neg("window-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "sp_spriteram_win" not in l) + "\n"))
        neg("upstream-sdram", "C9", qip_sub("SP-sprite-path/rtl/derived/sp_sdram.sv", "references/s32/rtl/mem/sdram.sv"))
        neg("upstream-sprite", "C9", qip_sub("D2-pocket-top/rtl/derived/s32_sprite_d2.sv", "references/s32/rtl/video/s32_sprite.sv"))
        if config == "sp":
            neg("fit-top", "C9", qip_sub("rtl/derived/d2_core_top_sp.sv", "rtl/d2_core_top.sv"))
        elif config == "univ":
            U = "U1-universal/rtl/derived/"
            neg("fit-top", "C9", qip_sub(U + "d2_core_top_univ.sv", "D2-pocket-top/rtl/d2_core_top.sv"))
            neg("sp-top", "C9", qip_sub(U + "d2_core_top_univ.sv", "D2-pocket-top/rtl/derived/d2_core_top_sp.sv"))
            neg("spid-top", "C9", qip_sub(U + "d2_core_top_univ.sv", "SM1-spidman/rtl/derived/d2_core_top_spid.sv"))
            neg("sp-core", "C9", qip_sub(U + "s32_core_d2_univ.sv", "D2-pocket-top/rtl/derived/s32_core_d2_sp.sv"))
            neg("eeprom-variant", "C9", qip_sub("references/s32/rtl/io/s32_io.sv", "experiments/WC-sim/rtl/sim_variants/s32_io_eep_mame.sv"))
            neg("eep-readback-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "sm_eep_bridge_rd" not in l) + "\n"))
            neg("board-cfg-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "u1_board_cfg" not in l) + "\n"))
            def qip_add(rel_to_root):       # a second top / core compiled IN ADDITION to the univ one (the not-compiled list, not the once-each list)
                def go(d):
                    rel = os.path.relpath(ROOT / rel_to_root, d).replace(os.sep, "/")
                    edit("d2_core.qip", lambda q: q + f"set_global_assignment -name SYSTEMVERILOG_FILE [file join $::quartus(qip_path) {rel}]\n")(d)
                return go
            neg("sp-top-also", "C9", qip_add("experiments/D2-pocket-top/rtl/derived/d2_core_top_sp.sv"))
            neg("sp-core-also", "C9", qip_add("experiments/D2-pocket-top/rtl/derived/s32_core_d2_sp.sv"))
            neg("spid-top-also", "C9", qip_add("experiments/SM1-spidman/rtl/derived/d2_core_top_spid.sv"))
            # the univ-only SDC fragment A12 (C4 / C12 / C17): every tamper of the constraint, in the project's copy, fails
            SC, UNC = "core/core_constraints.sdc", "set_clock_uncertainty -hold -add -enable_same_physical_edge -from $sys_clk -to $u1_ram_clk 0.050"
            def sdc_sub(a, b):
                return edit(SC, lambda s: (_ for _ in ()).throw(AssertionError(a)) if a not in s else s.replace(a, b))
            def shared_only(d):            # the univ project with the shared SDC alone (returns None: no replacement pin)
                (d / SC).write_bytes((HERE / "d2_core_constraints.sdc").read_bytes())
            neg("univ-fragment-missing", "C4", shared_only)
            neg("univ-hold-value", "C17", sdc_sub(UNC, UNC.replace(" 0.050", " 0.150")))
            neg("univ-hold-also-setup", "C17", sdc_sub(UNC, UNC.replace("-hold ", "")))
            neg("univ-hold-replaces-derived", "C17", sdc_sub(UNC, UNC.replace("-add ", "")))
            neg("univ-hold-wrong-direction", "C17", sdc_sub(UNC, UNC.replace("-from $sys_clk -to $u1_ram_clk", "-from $u1_ram_clk -to $sys_clk")))
            neg("univ-hold-sign-off-too", "C17", sdc_sub('if {$::TimeQuestInfo(nameofexecutable) eq "quartus_fit"} {\n    set u1_ram_clk',
                                                         'if {$::TimeQuestInfo(nameofexecutable) ne "quartus_map"} {\n    set u1_ram_clk'))
            neg("univ-false-path-added", "C17", sdc_sub(UNC, UNC + "\n    set_false_path -from $sys_clk -to $u1_ram_clk"))
            neg("univ-multicycle-added", "C17", sdc_sub(UNC, UNC + "\n    set_multicycle_path -hold 1 -from $sys_clk -to $u1_ram_clk"))
            neg("univ-comment-continuation", "C17", sdc_sub("    " + UNC, "    # note \\\n    " + UNC))
            neg("univ-fragment-run-json", "C17", edit("run.json", lambda s: re.sub(r'("sdc_univ_fragment": \{\s*"path": "[^"]+",\s*"sha256": ")(.)',
                                                                             lambda m: m.group(1) + ("1" if m.group(2) != "1" else "0"), s, count=1)))
            neg("univ-a12-tag-removed", "C12", sdc_sub("ASSUMPTION: A12", "NOTE: A12"))
            neg("univ-shared-sdc-changed", "C4", sdc_sub("-from $sys_clk -to $sys_clk 0.050", "-from $sys_clk -to $sys_clk 0.040"))
        else:
            neg("fit-top", "C9", qip_sub("SM1-spidman/rtl/derived/d2_core_top_spid.sv", "D2-pocket-top/rtl/d2_core_top.sv"))
            neg("sp-top", "C9", qip_sub("SM1-spidman/rtl/derived/d2_core_top_spid.sv", "D2-pocket-top/rtl/derived/d2_core_top_sp.sv"))
            neg("eeprom-variant", "C9", qip_sub("references/s32/rtl/io/s32_io.sv", "experiments/WC-sim/rtl/sim_variants/s32_io_eep_mame.sv"))
            neg("eep-readback-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "sm_eep_bridge_rd" not in l) + "\n"))
    elif config in ("au", "au3"):
        neg("s2-core", "C9", qip_sub("s32_core_d2_sp.sv", "s32_core_d2.sv"))
        neg("fit-core", "C9", qip_sub("s32_core_d2_sp.sv", "s32_core_d2_fit.sv"))
        neg("window-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "sp_spriteram_win" not in l) + "\n"))
        neg("upstream-sdram", "C9", qip_sub("SP-sprite-path/rtl/derived/sp_sdram.sv", "references/s32/rtl/mem/sdram.sv"))
        neg("upstream-sprite", "C9", qip_sub("D2-pocket-top/rtl/derived/s32_sprite_d2" + ("_au3" if config == "au3" else "") + ".sv",
                                             "references/s32/rtl/video/s32_sprite.sv"))
        neg("fit-top", "C9", qip_sub("rtl/derived/d2_core_top_" + config + ".sv", "rtl/d2_core_top.sv"))
        if config == "au":   # AU negative controls (nested: the else below stays the fit branch)
            neg("sp-top", "C9", qip_sub("rtl/derived/d2_core_top_au.sv", "rtl/derived/d2_core_top_sp.sv"))
            neg("wave-psram-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "d2_wave_psram" not in l) + "\n"))
            neg("sound-i2s-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "sound_i2s" not in l) + "\n"))
            neg("t80-vhdl-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if not l.rstrip().endswith("T80s.vhd]")) + "\n"))
            neg("au-appendix-dropped", "C4", lambda d: (d / "core" / "core_constraints.sdc").write_bytes((HERE / "d2_core_constraints.sdc").read_bytes()) and None)
            neg("au-base-constraint-changed", "C4", edit("core/core_constraints.sdc", lambda t: t.replace("-max 19.0 [get_ports {sram_dq[*]}]", "-max 9.0 [get_ports {sram_dq[*]}]", 1)))
            neg("au-appendix-false-path", "C4", edit("core/core_constraints.sdc", lambda t: t + "set_false_path -to [get_ports {cram0_*}]\n"))
            neg("au-assumption-removed", "C12", edit("core/core_constraints.sdc", lambda t: t.replace("ASSUMPTION: AU1", "NOTE: AU1")))
        if config == "au3":   # AU3 negative controls (nested: the else below stays the fit branch)
            neg("au-top", "C9", qip_sub("rtl/derived/d2_core_top_au3.sv", "rtl/derived/d2_core_top_au.sv"))
            neg("r3-sprite", "C9", qip_sub("rtl/derived/s32_sprite_d2_au3.sv", "rtl/derived/s32_sprite_d2.sv"))   # au3 r4: the r3 engine is refused
            neg("sp-top", "C9", qip_sub("rtl/derived/d2_core_top_au3.sv", "rtl/derived/d2_core_top_sp.sv"))
            neg("wq4-queue", "C9", qip_sub("rtl/derived/d2_load_wq3.sv", "rtl/derived/d2_load_wq4.sv"))
            neg("rom-psram-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "d2_rom_psram" not in l) + "\n"))
            neg("wave-psram-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "d2_wave_psram" not in l) + "\n"))
            neg("sound-i2s-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "sound_i2s" not in l) + "\n"))
            neg("t80-vhdl-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if not l.rstrip().endswith("T80s.vhd]")) + "\n"))
            neg("au3-appendix-dropped", "C4", lambda d: (d / "core" / "core_constraints.sdc").write_bytes((HERE / "d2_core_constraints.sdc").read_bytes() + (HERE / "d2_au_constraints.sdc").read_bytes()) and None)
            neg("au-appendix-dropped-in-au3", "C4", lambda d: (d / "core" / "core_constraints.sdc").write_bytes((HERE / "d2_core_constraints.sdc").read_bytes() + (HERE / "d2_au3_constraints.sdc").read_bytes()) and None)
            neg("au3-base-constraint-changed", "C4", edit("core/core_constraints.sdc", lambda t: t.replace("-max 19.0 [get_ports {sram_dq[*]}]", "-max 9.0 [get_ports {sram_dq[*]}]", 1)))
            neg("au3-appendix-false-path", "C4", edit("core/core_constraints.sdc", lambda t: t + "set_false_path -to [get_ports {cram1_*}]\n"))
            neg("au3-ar-assumption-removed", "C12", edit("core/core_constraints.sdc", lambda t: t.replace("ASSUMPTION: AR1", "NOTE: AR1")))
            neg("au3-au-assumption-removed", "C12", edit("core/core_constraints.sdc", lambda t: t.replace("ASSUMPTION: AU1", "NOTE: AU1")))
    else:
        def s2_core(d):
            edit("d2_core.qip", lambda q: q.replace("s32_core_d2_fit.sv", "s32_core_d2.sv"))(d)
        neg("s2-core", "C9", s2_core)
        neg("standin-missing", "C9", edit("d2_core.qip", lambda q: "\n".join(l for l in q.splitlines() if "f2_xram_standin" not in l) + "\n"))
    neg("internal-wave-ram", "C9", edit("d2_core.qip", lambda q: re.sub(r"\S*s32_soundsys_d2(_au)?\.sv", "../../references/s32/rtl/audio/s32_soundsys.sv", q)))
    def sim_only(d):        # the path is rebased to the copy's depth under build/ (CI projects are build/D2/seed<N>, one level deeper than build/D2q)
        rel = os.path.relpath(D2 / "tb/d2_tb.sv", d).replace(os.sep, "/")
        edit("d2_core.qip", lambda q: q + f"set_global_assignment -name SYSTEMVERILOG_FILE [file join $::quartus(qip_path) {rel}]\n")(d)
    neg("sim-only-file", "C10", sim_only)
    if config != "univ":           # the univ-only fragment can never enter another configuration's project
        neg("univ-fragment-appended", "C4", edit("core/core_constraints.sdc", lambda s: s + (ROOT / prep.UNIV_SDC_FRAGMENT).read_text()))
    neg("assumption-tag-removed", "C12", edit("core/core_constraints.sdc", lambda t: t.replace("ASSUMPTION: A6", "NOTE: A6")))
    neg("pll-changed-one-comment", "C14", pll_copy(lambda t: t + "// edited\n"))
    neg("seed-not-allowed", "C16", edit("run.json", lambda t: re.sub(r'"seed":\s*\d+', '"seed": 9', t, count=1)))
    neg("run-json-hash", "C11", edit("run.json", lambda t: t.replace(f'"config": "{config}"', '"config": "s2"', 1)))
    if pin is not None:
        def pin_variant(mut):
            def go(d):
                pj = json.loads(Path(pin).read_text())
                mut(pj)
                q = d.parent / (d.name + ".pin.json")
                q.write_text(json.dumps(pj, indent=1, sort_keys=True) + "\n")
                return q
            return go
        flip = lambda h: ("1" if h[0] != "1" else "0") + h[1:]
        # the pin is part of the expectation: a different pin (or a damaged one) must fail the SAME project, in C8 and C11
        neg("pin-wrong-image-hash", "C8", pin_variant(lambda pj: pj["images_sha256"].__setitem__("m1_mode.hex", flip(pj["images_sha256"]["m1_mode.hex"]))))
        neg("pin-v25-differs-from-baseline", "C8", pin_variant(lambda pj: pj.__setitem__("v25_microcode_bin_sha256", flip(pj["v25_microcode_bin_sha256"]))))
        neg("pin-builder-sha-differs", "C11", pin_variant(lambda pj: pj.__setitem__("builder_sha256", flip(pj["builder_sha256"]))))
        neg("pin-missing", "C8", lambda d: d.parent / (d.name + ".no-such-pin.json"))
        neg("pin-extra-key", "C8", pin_variant(lambda pj: pj.__setitem__("note", "x")))
        neg("run-json-pin-sha", "C11", edit("run.json", lambda t: re.sub(r'("pin_sha256": ")(.)', lambda m: m.group(1) + ("1" if m.group(2) != "1" else "0"), t, count=1)))
        if "args" in json.loads(Path(pin).read_text()):
            neg("run-json-builder-args-dropped", "C11", edit("run.json", lambda t: re.sub(r'\s*"builder_args": \[[^\]]*\],?', "", t, count=1)))
            neg("run-json-builder-args-unpacked", "C11", edit("run.json", lambda t: re.sub(r',\s*"--mc-pack=[^"]*"', "", t, count=1)))
            neg("pin-args-unpacked", "C11", pin_variant(lambda pj: pj.update(args=["--reset-native"], command="m1_m11_microcode.py <out> --reset-native")))
            neg("pin-args-unknown", "C8", pin_variant(lambda pj: pj.update(args=["--reset-native", "--mc-pack=tail"], command="m1_m11_microcode.py <out> --reset-native --mc-pack=tail")))
        neg("run-json-no-pin", "C11", edit("run.json", lambda t: re.sub(r'\s*"pin_sha256": "[0-9a-f]{64}",?', "", t, count=1)))
    else:
        neg("run-json-pin-recorded-without-flag", "C11", edit("run.json", lambda t: t.replace('"v25_microcode_bin_sha256"', '"pin_sha256": "' + "0" * 64 + '",\n      "v25_microcode_bin_sha256"', 1)))

    bad = 0
    for name, expect, fn in tampers:
        d = proj.parent / f"{proj.name}_neg_{tag}_{name}"
        if d.exists():
            print(f"FAIL  negative control {name}: {d} exists (use another --neg-tag)")
            bad += 1
            continue
        shutil.copytree(proj, d)
        try:
            alt = fn(d)
        except AssertionError as e:
            print(f"FAIL  negative control {name}: tamper did not apply ({e})")
            bad += 1
            continue
        try:
            res = run_checks(d, tpl, seed, alt if alt is not None else pin, config)
        finally:
            _SRC_EDIT.clear()   # v050 INT-A
        failed = sorted({cid for cid, ok, _ in res if not ok})
        good = expect in failed
        print(("ok    " if good else "FAIL  ") + f"negative control {name}: expected {expect} to fail; failing checks {failed}")
        bad += not good
    print(f"\nNEGATIVE CONTROLS {'PASS' if not bad else 'FAIL'} ({len(tampers)} tampered copies, {bad} not detected)")
    return 1 if bad else 0


SEED_JOB = None   # --seed-job: C16 takes ci_request.py's SEEDS[SEED_JOB] (release/s32-v0.5: the xfit job passes --seed-job xfit, as lib/m32)


def main():
    # release/s32-v0.5 (consolidation, 2026-12-21): profile m32 is checked by lib/m32's own checker, byte for byte
    # (d2_project_check_m32.py = lib/m32 4ed0ae9e's d2_project_check.py), so its accepted checks and negatives are unchanged; every other
    # profile by this file (lib/v050-int + lib/ana, 9d782307, + --seed-job and u1_hiscore_n).
    av = sys.argv[1:]
    if any(x == "--rel-profile=m32" for x in av) or any(x == "--rel-profile" and y == "m32" for x, y in zip(av, av[1:])):
        import runpy
        runpy.run_path(str(Path(__file__).with_name("d2_project_check_m32.py")), run_name="__main__")
        return
    ap = argparse.ArgumentParser()
    ap.add_argument("project", type=Path)
    ap.add_argument("--template", type=Path, required=True)
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--neg-tag", default="1")
    ap.add_argument("--seed", type=int, help="the request seed (checked against ci_request.py's allowed set and run.json)")
    ap.add_argument("--microcode-pin", type=Path, help="expected microcode hashes from this pin (tools/microcode_pin.py) instead of BASELINE_S2.md section 9")
    ap.add_argument("--config", choices=("fit", "sp", "spid", "univ", "au", "au3", "rel"), default="fit", help="the configuration the project must be (default fit)")
    ap.add_argument("--seed-job", choices=("xfit",), help="C16: the seed set of this ci_request.py job instead of the configuration's (xfit)")
    ap.add_argument("--rel-profile", choices=tuple(REL_TOPS_ALL), default="univ", help="--config rel only (PROF): the build profile the project must be (default univ = the universal release top)")
    a = ap.parse_args()
    if a.rel_profile != "univ" and a.config != "rel":
        ap.error("--rel-profile is for --config rel only")
    global REL_PROFILE, SEED_JOB
    REL_PROFILE = a.rel_profile
    SEED_JOB = a.seed_job
    if a.selftest:
        return selftest(a.project, a.template, a.neg_tag, a.seed, a.microcode_pin, a.config)
    n = report(run_checks(a.project, a.template, a.seed, a.microcode_pin, a.config))
    print(f"\nD2 PROJECT CHECK {'PASS' if not n else 'FAIL (' + str(n) + ')'}")
    return 1 if n else 0


if __name__ == "__main__":
    sys.exit(main())
