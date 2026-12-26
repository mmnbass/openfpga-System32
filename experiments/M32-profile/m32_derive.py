#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""m32_derive.py [--check]                                                                                         (lib/m32, PROF m32)
The Multi 32 MEASUREMENT SKELETON (v0.5.0 Phase 0, gate M2: OutRunners on our CPU): a top and a core variant GENERATED from the fx
profile's generated files (experiments/U1-universal/rtl/derived/{d2_core_top_fx,s32_core_d2_fx}.sv, prof_derive.py) by exact
replacements (each must match exactly once; the inputs are never modified), so every std / a3 / fx source and derived file stays
byte-identical. Simulation bring-up and measurement only: no fit, no package, no hardware; nothing here is a product decision.

  rtl/derived/s32_core_d2_m32.sv   from s32_core_d2_fx.sv
    C1  parameter SYSTEM32_ONLY = 0 even under the global S32_SYSTEM32_ONLY macro: the Multi 32 hardware upstream already has
        (128 KB work RAM addressing A[16:1], palette 1 / mixer 1 at 0x680000 / 0x690000, the MultiPCM in s32_soundsys, the
        MultiPCM SDRAM port) is elaborated.
    C2  is_multi32 = 1 (this profile is Multi 32 only): the multi32 address decode (I/O chip 1 at 0xC80000, the second palette /
        mixer windows), the multi32 EEPROM wiring (I/O chip 1 port H, DO on its port F bit 7), the analog bank register
        (0xC00060), the multi32 sound decode (port B0 = MultiPCM bank, one YM3438) and interrupt controller.
    C3  A/D banking as MAME 0.289 (sega_multi32_analog_state): channels 0 / 1 = ANALOG1 / 2 always; channels 2 / 3 =
        ANALOG3 / 4 (bank 0) or ANALOG7 / 8 (bank 1). Upstream banks all four channels (channels 0 / 1 would read ANALOG5 / 6).
  rtl/derived/d2_core_top_m32.sv   from d2_core_top_fx.sv
    T1  the V70 clock enable: +27127 / 65536 of clk_sys (20.0 MHz, MAME MULTI32_CLOCK / 2; upstream Arcade-SegaSystem32.sv
        cpu_ce_inc for is_multi32) instead of System 32's +21848 (16.1 MHz).
    T2  s32_audio_ce .is_multi32(1): the Multi 32 Z80 / FM rates.
    T3  the configuration module u1_board_cfg_m32 (renamed copy of the appended u1_board_cfg_fx): the compiled scope is exactly
        OutRunners' descriptor 09 00 00 83 (multi32, has_adc, 16 MB sprite banks); any other file is refused (reason 4).
    T4  run_board: multi32 = 1, analog_profile = 0 (MAME's analog ports; no FF board, no trackball).
    T5  controls: m32_controls (experiments/M32-profile/rtl/m32_controls.sv) instead of fx_controls: seat A = controller 1 on
        I/O chip 0 and A/D channels 0-2, seat B = controller 2 on I/O chip 1 and A/D channels 3, 6, 7 (a SKELETON mapping).
  Later steps (entries below, each documented where it is defined): C4 / T7 (step 4c) display mode P2 full: the scanned sprite bank's
  monitor bit and mixer 1's picture, selected per frame from bridge 0x90000020 (Screen; T7); C5 / T8 / FBD (step 4d) side by side: screen B's own
  sprite line (sp_fb_sdram_m32's second fetch) into mixer 1 and both pictures as one 640 x 224 line (rtl/m32_sbs.sv).
  T5 also carries the Pedal range register (bridge 0x90000018, HW2 controls); T9 moves fx_opreq's diagnostic checkbox off
  0x90000014 to 0x9000001C. v0.5.0 INT-C (coordinator 2026-12-20): Screen is bridge 0x90000020, because the core menu is shared by
  every bitstream of the core and the released fx bitstream decodes 0x90000014 as its diagnostic overlay checkbox (fx_opreq
  DIAG_ADDR default); nothing in m32 decodes 0x90000014.
  Not modelled: the comm board (as System 32's HLE); PIR (OutRunners never reads it: CENSUS-orunners); s32_audio_mix keeps the fixed
  System 32 routing (global macro), so the MultiPCM is not in the audio mix.
  m32_derive.py --check   exit 1 unless both committed files equal the regenerated ones."""
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parents[1]; U1D = ROOT / "experiments/U1-universal/rtl/derived"
TAG = "   // PROF m32 (m32_derive.py)"

CORE = [
    ("    parameter SYSTEM32_ONLY = 1'b1\n",
     "    parameter SYSTEM32_ONLY = 1'b0" + TAG + " C1: the Multi 32 hardware is elaborated even under S32_SYSTEM32_ONLY\n"),
    ("wire is_multi32 = (SYSTEM32_ONLY || GAME_ONLY) ? 1'b0 : cfg_multi32;",
     "wire is_multi32 = 1'b1;" + TAG + " C2: this profile is Multi 32 only"),
    ("            .an0(adc_ch[{analog_bank[0], 2'd0}]), .an1(adc_ch[{analog_bank[0], 2'd1}]),",
     "            .an0(adc_ch[3'd0]), .an1(adc_ch[3'd1])," + TAG + " C3: MAME banks only channels 2 / 3 (ANALOG3 / 4 or 7 / 8)"),
    # C4 (step 4c, display mode P2 full): upstream's sprite engine already renders each Multi 32 sprite into framebuffer bank
    # {monitor, A/B} (s32_sprite.sv: fb_wr_buf = {d_mon, ~disp_buf[0]}) but scans out bank {0, A/B} only. scr_b (the top's display
    # mode) is taken once per frame at vblank start (s32_video's line-224 pulse, before the line-0 prefetch at line 261) as
    # scr_b_frame, which selects the scanned bank's monitor bit; the top shows mixer 1's rgb_b while it is set. (clk_sys -> clk_ram:
    # the same PLL group, a timed path, as spr_scan_buf's.)
    ("    output     [23:0] rgb_b,\n",
     "    output     [23:0] rgb_b,\n"
     "    input             scr_b," + TAG + " C4: display mode P2 full requested (the top's register, clk_sys)\n"
     "    output reg        scr_b_frame = 1'b0," + TAG + " C4: P2 full in effect for this frame\n"),
    ("    .vblank_start(vbl_start), .vblank_end(vbl_end)\n);\n",
     "    .vblank_start(vbl_start), .vblank_end(vbl_end)\n);\n"
     "always @(posedge clk_sys) if (rst) scr_b_frame <= 1'b0; else if (vbl_start) scr_b_frame <= scr_b;" + TAG + " C4\n"),
    ("            fb_rd_buf_r <= spr_scan_buf;\n",
     "            fb_rd_buf_r <= {scr_b_frame, spr_scan_buf[0]};" + TAG + " C4: screen B's sprite bank in P2 full\n"),
    # C5 (step 4d, side by side): sbs (the top's display mode 2 / 3) is taken at vblank start as sbs_frame, like scr_b_frame (C4). While it
    # is set the top's framebuffer client also fetches each line of bank {1, A/B} (sp_fb_sdram_m32 FBD, rd_pix2, same rd_x timing as
    # rd_pix) and mixer 1 takes it instead of screen A's line (upstream: fb_rd_pix_b = fb_rd_pix, "per-monitor framebuffer fetch is a
    # tracked deeper item"). Mode 0 and P2 full are unchanged: sbs_frame is 0 there. Codex CX4 r1 #4 (the side-by-side width contract):
    # side by side needs a 320-dot source (m32_sbs keeps 320 pixels per monitor); a frame for which the board's width register
    # ($1FF00 bit 15, mode_416) selects 416 dots at vblank start is shown as P1 full instead (u1_video's 416 x 224 raster, slot 1), never
    # clipped. The register is taken at vblank start like Screen; s32_video adopts it at the end of vblank (VTOTAL), so a width change
    # written inside that vblank reaches the side-by-side decision one frame later (one transitional frame).
    ("    output     [23:0] rgb_b,\n",
     "    output     [23:0] rgb_b,\n"
     "    input             sbs," + TAG + " C5: display mode side by side requested (the top's register, clk_sys)\n"
     "    output reg        sbs_frame = 1'b0," + TAG + " C5: side by side in effect for this frame\n"
     "    input             s43," + TAG + " C5: side by side 4:3 requested (Screen bit 0)\n"
     "    output reg        s43_frame = 1'b0," + TAG + " C5: its value for this frame, latched with sbs_frame (j4d: 3 -> 0 showed 2 frames of slot 2)\n"
     "    input      [15:0] fb_rd_pix2," + TAG + " C5: screen B's sprite line (sp_fb_sdram_m32 rd_pix2)\n"
     "    input             pw_hold," + TAG + " C6 (CX1 #2): a CPU reset is pending (the top's m32_rst_drain)\n"
     "    output            pw_busy," + TAG + " C6 (CX1 #2): a posted write is in flight\n"),
    # C6 (Codex CX1 r1 #1 / #2): posting excludes the VRAM control-register window (m32_post_win, rtl/m32_post_win.sv); the reset drain ports.
    ("wire u10_fast_ok = u10_fast && !(&u10_ca[15:2]) && !pause;   // #4 no straddle, #2 not while paused\n",
     "wire u10_fast_ok = u10_fast && !(&u10_ca[15:2]) && !pause;   // #4 no straddle, #2 not while paused\n"
     "wire u10_post_ok;" + TAG + " C6 (CX1 #1): no byte of the access in the VRAM register window (or a mirror)\n"
     "m32_post_win post_win (.a(u10_ca), .ok(u10_post_ok));" + TAG + " C6\n"),
    ("    .clk(clk_sys), .ce(ce_cpu), .rst(rst), .fast(u10_fast_ok),\n",
     "    .clk(clk_sys), .ce(ce_cpu), .rst(rst), .fast(u10_fast_ok),\n"
     "    .post_en(u10_post_ok), .pw_hold(pw_hold), .pw_busy(pw_busy)," + TAG + " C6 (CX1 #1 / #2)\n"),
    ("    .vblank_start(vbl_start), .vblank_end(vbl_end)\n);\n",
     "    .vblank_start(vbl_start), .vblank_end(vbl_end)\n);\n"
     "always @(posedge clk_sys) if (rst) begin sbs_frame <= 1'b0; s43_frame <= 1'b0; end else if (vbl_start) begin sbs_frame <= sbs && !mode_416; s43_frame <= s43; end" + TAG + " C5 (CX4 #4: a 416-dot frame falls back to P1 full)\n"),
    ("wire [15:0] fb_rd_pix_b = fb_rd_pix;", "wire [15:0] fb_rd_pix_b = sbs_frame ? fb_rd_pix2 : fb_rd_pix;" + TAG + " C5: screen B's own sprite line in side by side"),
]
# SBS (build-time option; coordinator 2026-12-18 after Michael's HW2 rule): True = side by side (T8: Screen 2 / 3, the FBD second
# fetch, m32_sbs); False = P1 full + P2 full only (Screen 2 / 3 show P1 full; the core's sbs input, the FBD dual fetch and the composer
# are tied off / not instantiated; m32_sbs.sv stays in the file list, uninstantiated). The source default is True; a no-sbs fit is a
# commit that sets False (CI's --check compares against this constant) and its revert.
SBS = True
# T14 HS-N (v0.5.0 INT-B, 2026-12-20): the score engine u1_hiscore_n with two blocks, one marker on block byte 1 and a marker-1 pass
# count (OutRunners writes its default table twice, frames 16 and 151: INT-B census), and its configuration fields in u1_board_cfg_m32
# (the same encoding as lib/ana's prof_derive U1_CFG_HSN / u1_cfg.py make: word 13 bits 15:2 = block 1's word address / 2, word 15
# bits 15:10 = block 0's words - 1, word 29 bit 10 = marker 0 on byte 1, bits 12:11 = marker-1 passes - 1; word 15 bit 9 stays
# reserved here: the buffer holds 512 words, as the 1,164-byte Save layout). Save slot size unchanged (1,164 bytes).
HSN_M32 = [
    ("    output wire  [8:0]  hs_lenm1,\n",
     "    output wire  [8:0]  hs_lenm1,\n"
     "    output wire [14:0]  hs_base1,         " + TAG + " T14 HS-N: block 1's work-RAM word address (0 = one block)\n"
     "    output wire  [5:0]  hs_n0m1,          " + TAG + " T14 HS-N: block 0's words - 1 (two blocks)\n"
     "    output wire         hs_m0hi,          " + TAG + " T14 HS-N: marker 0 on block byte 1\n"
     "    output wire  [1:0]  hs_m1np,          " + TAG + " T14 HS-N: marker-1 passes - 1\n"),
    ("    wire [15:0] hs_end   = {1'b0, w[14][14:0]} + {7'd0, w[15][8:0]};          // last word of the block\n"
     "    wire       hs_ok     = w[14][15] ? (w[15][15:9] == 7'd0 && w[29][15:10] == 6'd0 && w[30] != 16'd0 && !hs_end[15] &&\n"
     "                                        w[29][9:1] <= w[15][8:0])\n",
     "   " + TAG + " T14 HS-N: two blocks iff word 13 bits 15:2 are not 0; block 1 above block 0 and inside the work RAM\n"
     "    wire [14:0] hs_b1    = {w[13][15:2], 1'b0};\n"
     "    wire        hs_two   = w[13][15:2] != 14'd0;\n"
     "    wire [15:0] hs_end   = hs_two ? {1'b0, hs_b1} + {7'd0, w[15][8:0]} - {10'd0, w[15][15:10]} - 16'd1\n"
     "                                  : {1'b0, w[14][14:0]} + {7'd0, w[15][8:0]};          // last word of the table\n"
     "    wire [15:0] hs_end0  = {1'b0, w[14][14:0]} + {10'd0, w[15][15:10]};               // last word of block 0 (two blocks)\n"
     "    wire       hs_ok     = w[14][15] ? (w[15][9:8] == 2'd0 && w[29][15:13] == 3'd0 && w[30] != 16'd0 && !hs_end[15] &&   // V050-PUB #4: <= 256 words (double buffered)\n"
     "                                        w[29][9:1] <= w[15][8:0] &&\n"
     "                                        (hs_two ? ({3'd0, w[15][15:10]} < w[15][8:0] && {1'b0, hs_b1} > hs_end0) : w[15][15:10] == 6'd0))\n"),
    ("cb_ok && ch_ok && w[13][15:2] == 14'd0 && (SCOPE_SEXT", "cb_ok && ch_ok && (w[13][15:2] == 14'd0 || w[14][15]) && (SCOPE_SEXT"),
    ("assign hs_lenm1  = hs_en ? w[15][8:0] : 9'd0;\n",
     "assign hs_lenm1  = hs_en ? w[15][8:0] : 9'd0;\n"
     "assign hs_base1  = hs_en ? {w[13][15:2], 1'b0} : 15'd0;" + TAG + " T14 HS-N\n"
     "assign hs_n0m1   = hs_en ? w[15][15:10] : 6'd0;\n"
     "assign hs_m0hi   = hs_en && w[29][10];\n"
     "assign hs_m1np   = hs_en ? w[29][12:11] : 2'd0;\n"),
    ("reg  [9:0] u1_hs_m1_off = 10'd0; reg [15:0] u1_hs_tag = 16'd0;\n",
     "reg  [9:0] u1_hs_m1_off = 10'd0; reg [15:0] u1_hs_tag = 16'd0;\n"
     "wire [14:0] u1c_hs_base1; wire [5:0] u1c_hs_n0m1; wire u1c_hs_m0hi; wire [1:0] u1c_hs_m1np;" + TAG + " T14 HS-N\n"
     "reg  [14:0] u1_hs_base1 = 15'd0; reg [5:0] u1_hs_n0m1 = 6'd0; reg u1_hs_m0hi = 1'b0; reg [1:0] u1_hs_m1np = 2'd0;\n"
     "always @(posedge clk_sys) begin u1_hs_base1 <= u1c_hs_base1; u1_hs_n0m1 <= u1c_hs_n0m1; u1_hs_m0hi <= u1c_hs_m0hi; u1_hs_m1np <= u1c_hs_m1np; end\n"),
    (".hs_m1_off(u1c_hs_m1_off), .hs_tag(u1c_hs_tag),   // HS\n",
     ".hs_m1_off(u1c_hs_m1_off), .hs_tag(u1c_hs_tag),   // HS\n"
     "    .hs_base1(u1c_hs_base1), .hs_n0m1(u1c_hs_n0m1), .hs_m0hi(u1c_hs_m0hi), .hs_m1np(u1c_hs_m1np)," + TAG + " T14 HS-N\n"),
    ("u1_hiscore hiscore (.clk(clk_sys), .rst(rst_r), .vbl(vb && !hs_vb_q),\n"
     "    .en(u1_hs_en), .base(u1_hs_base), .lenm1(u1_hs_lenm1), .tag(u1_hs_tag), .m0(u1_hs_m0), .m1(u1_hs_m1), .m1_off(u1_hs_m1_off),\n",
     "u1_hiscore_n #(.NBLK(2), .AW(9)) hiscore (.clk(clk_sys), .rst(rst_r), .vbl(vb && !hs_vb_q)," + TAG + " T14 HS-N\n"
     "    .en(u1_hs_en), .base(u1_hs_base), .lenm1(u1_hs_lenm1), .tag(u1_hs_tag), .m0(u1_hs_m0), .m1(u1_hs_m1), .m1_off(u1_hs_m1_off),\n"
     "    .base1(u1_hs_base1), .n0m1(9'(u1_hs_n0m1)), .m0_hi(u1_hs_m0hi), .m1_np(u1_hs_m1np),\n"),
]


TOP = [
    ("    else begin {ce_acc, acc_cpu} <= {1'b0, acc_cpu} + 17'd21848;",
     "    else begin {ce_acc, acc_cpu} <= {1'b0, acc_cpu} + 17'd27127;" + TAG + " T1: the V70 at 20 MHz (Multi 32)\n   "),
    ("    .is_multi32(1'b0), .ce_z80(ce_z80_n), .ce_fm(ce_fm_n), .ce_pcm(ce_pcm_n));",
     "    .is_multi32(1'b1), .ce_z80(ce_z80_n), .ce_fm(ce_fm_n), .ce_pcm(ce_pcm_n));" + TAG + " T2"),
    ("u1_board_cfg_fx cfg (", "u1_board_cfg_m32 cfg (" + TAG + " T3"),
    # T13 (Codex CX1 r2 #2, 2026-12-19; replaces the withdrawn T12): the drained SRAM mode switch u1_sram_mode_dr (generated by
    # experiments/U1-universal/sram_mode_dr.py, shared byte for byte with lib/ana): the external -> window switch keeps the arbiter
    # granting until the work client's held write (u1_sram_work_if w_busy = xw_busy) is in the SRAM. Same two edits as lib/ana's
    # prof_derive REPS_ANA.
    ("u1_sram_mode sram_mode (.clk(clk_sys),", "u1_sram_mode_dr sram_mode (.clk(clk_sys)," + TAG + " T13: CX1 r2 #2 (sram_mode_dr.py)\n   "),
    (".arb_idle(xa_idle), .sext(u1_sext),", ".arb_idle(xa_idle), .w_pend(xw_busy), .sext(u1_sext),"),
    ("module u1_board_cfg_fx #(", "module u1_board_cfg_m32 #(" + TAG + " T3: renamed copy of the fx module;"),
    ("    wire       scope_u   = (dsc == 32'h83000000 /* svf / svfo / svs */ ||\n"
     "                            dsc == 32'h83060000 /* jleague / jleagueo */ ||\n"
     "                            dsc == 32'h81000200 /* holo */ ||\n"
     "                            dsc == 32'h83030020 /* darkedge / darkedgej */ ||\n"
     "                            dsc == 32'h83020020 /* brival / brivalj */ ||\n"
     "                            dsc == 32'h83052008 /* dbzvrvs */) &&\n",
     "    wire       scope_u   = (dsc == 32'h83000009 /* orunners: multi32, has_adc, 16 MB sprites */) &&" + TAG + " T3\n"),
    ("    run_board.analog_profile    = u1_adc ? ANALOG_ALL_FF : 2'd0;",
     "    run_board.multi32           = 1'b1;" + TAG + " T4\n    run_board.analog_profile    = 2'd0;" + TAG + " T4: MAME's analog ports"),
    ("generate for (gi = 4; gi < 8; gi = gi + 1) begin : g_adc",
     "generate for (gi = 4; gi < 6; gi = gi + 1) begin : g_adc" + TAG + " T5: channels 4 / 5 unused by orunners; 6 / 7 = seat B"),
    ("fx_controls ctl (.clk(clk_sys), .key(cont1_key[15:0]), .key2(cont2_key), .profile(u1_profile), .hold(pause_r),\n"
     "    .op_svc(fx_op_svc), .op_test(fx_op_test),   // FX2: SERVICE / TEST presses from fx_opreq (dedicated menu entries)\n"
     "    .op_en(op_en_s),   // FX3: Operator buttons checkbox restored: controller 1 L = SERVICE, R = TEST while ON\n"
     "    .two_btn(u1_flip),   // Holosseum (the only fx board with flip_y) has two buttons: MAME holo, P1_A / P2_A bits 2-3 unused\n"
     "    .cshared(u1_cshared),   // FX2: the game's COIN CHUTE TYPE (u1_chute); COMMON when the game has no such setting\n"
     "    .p1a(g_p1a), .p2a(g_p2a), .ppa(g_ppa), .ppb(g_ppb), .svc12(g_svc12), .ppi_pc(g_ppi_pc));\n",
     "    wire  [7:0] m_p1b, m_p2b, m_svc12b;" + TAG + " T5: m32_controls (rtl/m32_controls.sv), the skeleton's two seats\n"
     "    wire        m_wsamp;" + TAG + " T5: the wheel's sample event (the core's channel-0 load)\n"
     "// PROF m32 (m32_derive.py) T5 (step 4a): Pedals (as ana: bridge 0x90000010, list, persisted; 0 = Buttons, the default; 1 = the analog\n"
     "// triggers too, [D] until the HW1 readout). Not cleared by reset_n (the host writes persisted values before Reset Exit).\n"
     "    (* altera_attribute = \"-name POWER_UP_LEVEL LOW\" *) reg pd_74 = 1'b0;\n"
     "always @(posedge clk_74a) if (bridge_wr && bridge_addr == 32'h90000010) pd_74 <= bridge_wr_data[0];\n"
     "// PROF m32 (m32_derive.py) T5 (HW2 controls, Michael 2026-12-18): Pedal range (bridge 0x90000018, list, persisted; the trigger's\n"
     "// full-press point: 0 = C0, the default; 1 = FF; 2 = 80; 3 = 40). Not cleared by reset_n (persisted values arrive before Reset Exit).\n"
     "    (* altera_attribute = \"-name POWER_UP_LEVEL LOW\" *) reg [1:0] pr_74 = 2'd0;\n"
     "always @(posedge clk_74a) if (bridge_wr && bridge_addr == 32'h90000018) pr_74 <= bridge_wr_data[1:0];\n"
     "m32_controls ctl (.clk(clk_sys), .clk_74a(clk_74a), .rst(rst_r), .key(cont1_key[15:0]), .key2(cont2_key), .ty1(cont1_key[31:28]),\n"
     "    .lx1(cont1_joy[7:0]), .lx2(cont2_joy[7:0]), .trig1(cont1_trig), .trig2(cont2_trig), .pd_en(pd_74), .prange(pr_74), .vs(vs), .wsamp(m_wsamp),\n"
     "    .hold(pause_r), .op_svc(fx_op_svc), .op_test(fx_op_test),\n"
     "    .p1a(g_p1a), .p2a(g_p2a), .p1b(m_p1b), .p2b(m_p2b), .svc12(g_svc12), .svc12_b(m_svc12b),\n"
     "    .adc0(adc_ch[0]), .adc1(adc_ch[1]), .adc2(adc_ch[2]), .adc3(adc_ch[3]), .adc6(adc_ch[6]), .adc7(adc_ch[7]));\n"
     "assign g_ppa = 8'hff; assign g_ppb = 8'hff; assign g_ppi_pc = 8'hff;\n"),
    ("assign adc_ch[0] = 8'hff; assign adc_ch[1] = 8'hff; assign adc_ch[2] = 8'hff; assign adc_ch[3] = 8'hff;\n",
     "// PROF m32 (m32_derive.py) T5: A/D channels 0-3, 6, 7 from m32_controls (above)\n"),
    ("    .in_p1b(8'hff), .in_p2b(8'hff),\n    .in_portc_b(8'hff), .in_svc12_b(8'hff), .in_svc34_b(8'hff),",
     "    .in_p1b(m_p1b), .in_p2b(m_p2b)," + TAG + " T5: I/O chip 1 = seat B\n    .in_portc_b(8'hff), .in_svc12_b(m_svc12b), .in_svc34_b(8'hff),"),
    ("    .wheel_load_ch0(wheel_unused)", "    .wheel_load_ch0(m_wsamp)" + TAG + " T5 (step 4a): the wheels' sample event"),
    ("    wire         eep_modified_unused, wheel_unused;", "    wire         eep_modified_unused;" + TAG + " T5 (step 4a): the wheel load drives m_wsamp"),
    # T7 (step 4c, display mode): bridge 0x90000020 "Screen" (interact list, persisted; 0 = P1 full, the default; 1 = P2 full;
    # 2 / 3 = side by side: T8). Address: 0x90000014 until lib/m32 v0.5.0 INT-C; moved because the released fx bitstream (same core
    # menu) decodes 0x90000014 as its diagnostic overlay checkbox. 0x90000020 is decoded by no other bitstream of the core.
    # The core takes it at vblank start (C4); u1_video gets mixer 1's picture
    # while the core reports P2 full for the frame. Not cleared by reset_n (the host writes persisted values before Reset Exit).
    ("    wire [23:0]  rgb_a, rgb_b_unused;", "    wire [23:0]  rgb_a, rgb_b;" + TAG + " T7: rgb_b = screen B (mixer 1)\n"
     "    (* altera_attribute = \"-name POWER_UP_LEVEL LOW\" *) reg [1:0] scr_74 = 2'd0;" + TAG + " T7: Screen (bridge 0x90000020)\n"
     "always @(posedge clk_74a) if (bridge_wr && bridge_addr == 32'h90000020) scr_74 <= bridge_wr_data[1:0];\n"
     "    wire [1:0]  scr_s; wire scr_b_frame;\n"
     "u1_cdc_word #(.W(2)) scr_cdc (.clk_src(clk_74a), .d(scr_74), .clk_dst(clk_sys), .rst_dst(!locked_s), .q(scr_s), .valid());   // Codex CX4 r1 #1 / CX6: one coherent word into clk_sys (U1-universal/rtl/u1_cdc_word.sv), taken at vblank start; RST 0 = P1 full is the safe default (valid unused)"),
    ("    .rgb_a(rgb_a), .rgb_b(rgb_b_unused),", "    .rgb_a(rgb_a), .rgb_b(rgb_b), .scr_b(scr_s == 2'd1), .scr_b_frame(scr_b_frame)," + TAG + " T7"),
    ("    .clk_sys(clk_sys), .ce_pix(ce_pix), .rgb(rgb_a), .hs(hs), .vs(vs), .hblank(hb), .vblank(vb),",
     "    .clk_sys(clk_sys), .ce_pix(ce_pix), .rgb(scr_b_frame ? rgb_b : rgb_a), .hs(hs), .vs(vs), .hblank(hb), .vblank(vb)," + TAG + " T7"),
    # T8 (step 4d, side by side): Screen 2 = side by side 8:3, 3 = side by side 4:3 (scaler slots 2 / 3; video.json: 0 = 320 x 224 4:3,
    # 1 = 416 x 224 4:3, 2 = 640 x 224 8:3, 3 = 640 x 224 4:3; 640 x 224 whole-frame display [H], HW1 R1). The core takes scr_s[1] at
    # vblank start (C5); the framebuffer client fetches screen B's line too (FBD); m32_sbs (rtl/m32_sbs.sv) sends A then B as one 640-pixel
    # line, one source line late. The output selection is taken in clk_vid at u1_video's VS (frame boundary) and dropped at once in the
    # fallback raster; HS / VS stay u1_video's. The diagnostic band / readout / operator line stay after the selection (they draw over
    # the first 320 pixels of a 640 line).
    ("    wire         sp_fb_wr_busy; wire [15:0] sp_fb_rd_pix;",
     "    wire         sp_fb_wr_busy; wire [15:0] sp_fb_rd_pix;\n    wire [15:0]  sp_fb_rd_pix2; wire sbs_frame, s43_frame;" + TAG + " T8"),
    ("    .fb_rd_x(fb_rd_x_u), .fb_rd_pix(sp_fb_rd_pix),   // SP",
     "    .fb_rd_x(fb_rd_x_u), .fb_rd_pix(sp_fb_rd_pix),   // SP\n    .fb_rd_pix2(sp_fb_rd_pix2), .sbs(scr_s[1]), .sbs_frame(sbs_frame), .s43(scr_s[0]), .s43_frame(s43_frame)," + TAG + " T8\n"
     "    .pw_hold(rd_hold), .pw_busy(pw_busy)," + TAG + " T10 (CX1 #2)"),
    ("    .rd_x(fb_rd_x_u), .rd_pix(sp_fb_rd_pix),",
     "    .rd_x(fb_rd_x_u), .rd_pix(sp_fb_rd_pix), .dual(sbs_frame), .rd_pix2(sp_fb_rd_pix2)," + TAG + " T8 (FBD)"),
    ("    wire        vid_de, vid_skip, vid_hs, vid_vs, vid_fallback;",
     "    wire        vid_de, vid_skip, vid_hs, vid_vs, vid_fallback;\n    wire [23:0] u_rgb, s_rgb; wire u_de, u_skip, s_de;" + TAG + " T8: u1_video / m32_sbs outputs"),
    ("    .clk_vid(clk_vid), .video_rgb(vid_rgb_pre), .video_de(vid_de), .video_skip(vid_skip),",
     "    .clk_vid(clk_vid), .video_rgb(u_rgb), .video_de(u_de), .video_skip(u_skip)," + TAG + " T8"),
    ("    .video_hs(vid_hs), .video_vs(vid_vs), .fallback(vid_fallback), .n_blank_lines(vid_blank_lines));\n",
     "    .video_hs(vid_hs), .video_vs(vid_vs), .fallback(vid_fallback), .n_blank_lines(vid_blank_lines));\n"
     "    reg  [1:0]  sbs_v = 2'b00, s43_v = 2'b00; reg sbs_sel = 1'b0, s43_sel = 1'b0;" + TAG + " T8: side by side and its aspect, frame-latched at u1_video's VS\n"
     "always @(posedge clk_vid) begin\n"
     "    sbs_v <= {sbs_v[0], sbs_frame}; s43_v <= {s43_v[0], s43_frame};\n"
     "    if (vid_fallback) sbs_sel <= 1'b0; else if (vid_vs) begin sbs_sel <= sbs_v[1]; s43_sel <= s43_v[1]; end\n"
     "end\n"
     "m32_sbs sbs (" + TAG + " T8\n"
     "    .clk_sys(clk_sys), .ce_pix(ce_pix), .rgb_a(rgb_a), .rgb_b(rgb_b), .hblank(hb), .hs(hs), .vs(vs),\n"
     "    .clk_vid(clk_vid), .en(sbs_sel), .s43(s43_sel), .de(s_de), .rgb(s_rgb));\n"
     "assign vid_rgb_pre = sbs_sel ? s_rgb : u_rgb;\n"
     "assign vid_de      = sbs_sel ? s_de  : u_de;\n"
     "assign vid_skip    = sbs_sel ? 1'b0  : u_skip;\n"),
    # T6 (step 4b, the MultiPCM sample path; RPS above): slot 7 up to 6 MiB (data_loader ADDRESS_SIZE 23: Z80 region + the 4 MiB sample
    # ROM, m32_images.py), s32_core's p4 (the MultiPCM reads) served by rmps (d2_rom_psram_m32.sv, PSRAM chip 1) instead of wvps (the
    # RF5C68 wave RAM, which the Multi 32 board does not have: wvps keeps its clear and pads, its read port is tied off).
    ("    wire        l4_en; wire [21:0] l4_addr; wire [15:0] l4_data;\n"
     "data_loader #(.ADDRESS_MASK_UPPER_4(4'h7), .ADDRESS_SIZE(22), .OUTPUT_WORD_SIZE(2)) slot4_loader (",
     "    wire        l4_en; wire [22:0] l4_addr; wire [15:0] l4_data;" + TAG + " T6: 23-bit slot offset (6 MiB sound.bin)\n"
     "data_loader #(.ADDRESS_MASK_UPPER_4(4'h7), .ADDRESS_SIZE(23), .OUTPUT_WORD_SIZE(2)) slot4_loader ("),
    ("d2_wave_psram wvps (\n    .clk(clk_sys), .rst(!locked_s),\n"
     "    .sdr_p4_req(c_p4_req), .sdr_p4_addr(c_p4_addr_u), .sdr_p4_dout(c_p4_dout), .sdr_p4_ack(c_p4_ack),\n",
     "d2_wave_psram wvps (\n    .clk(clk_sys), .rst(!locked_s),\n"
     "    .sdr_p4_req(1'b0), .sdr_p4_addr(24'd0), .sdr_p4_dout(), .sdr_p4_ack()," + TAG + " T6: p4 = the MultiPCM, served by rmps\n"),
    ("    .sdr_p3_req(au_p3_req), .sdr_p3_addr(au_p3_addr), .sdr_p3_dout(au_p3_dout), .sdr_p3_ack(au_p3_ack),\n    .wd_p3(rp_wd_p3),",
     "    .sdr_p3_req(au_p3_req), .sdr_p3_addr(au_p3_addr), .sdr_p3_dout(au_p3_dout), .sdr_p3_ack(au_p3_ack),\n"
     "    .sdr_p4_req(c_p4_req), .sdr_p4_addr(c_p4_addr_u), .sdr_p4_dout(c_p4_dout), .sdr_p4_ack(c_p4_ack)," + TAG + " T6: the MultiPCM samples (RPS)\n"
     "    .wd_p3(rp_wd_p3),"),
    # T9 (HW2): fx_opreq's diagnostic checkbox defaults to bridge 0x90000014, which m32 used for Screen (T7) until INT-C; without this override
    # Screen = 1 / 3 also showed fx_opdiag's text line on the pins (h4c pin frames 1200 / 1300, rows 3-9). In m32 the diagnostic
    # checkbox moves to 0x9000001C (off unless written; no interact entry needed). Every m32 bridge register is distinct (project check C9).
    # Kept after Screen moved to 0x90000020 (INT-C): m32 then decodes nothing at 0x90000014, so fx's checkbox value never reaches it.
    # T10 (Codex CX1 r1 #2): the CPU reset waits for a posted write to drain (m32_rst_drain, rtl/m32_rst_drain.sv): while any reset
    # cause is present the bus accepts nothing new (pw_hold), and rst_r rises once the in-flight posted write has finished (at once on
    # PLL loss; at most TMO clk_sys otherwise). The SRAM mode switch waits for rst_r (u1_sram_mode cpu_held), so it drains too.
    ("    if (!vd_s[1] || !reset_n_s || !locked_s || !(wv_clear_done || wclr_to) || !rp_vf_done || !u1_ok || !wram_clr_done || u1_mhold) begin rst_r <= 1'b1; vrst_r <= 1'b1; vcnt_r <= 32'd0; end",
     "    if (rd_go) begin rst_r <= 1'b1; vrst_r <= 1'b1; vcnt_r <= 32'd0; end" + TAG + " T10: the reset causes (rd_want), after the drain\n"
     "    else if (rd_want) begin end" + TAG + " T10: draining: the state stands"),
    ("    reg  [31:0] vcnt_r = 32'd0;\n",
     "    reg  [31:0] vcnt_r = 32'd0;\n"
     "    wire        pw_busy, rd_go, rd_hold;" + TAG + " T10 (CX1 #2)\n"
     "    wire        rd_want = !vd_s[1] || !reset_n_s || !locked_s || !(wv_clear_done || wclr_to) || !rp_vf_done || !u1_ok || !wram_clr_done || u1_mhold;" + TAG + " T10\n"
     "m32_rst_drain rdrain (.clk(clk_sys), .want(rd_want), .now(!locked_s || rst_r), .busy(pw_busy), .go(rd_go), .hold(rd_hold));" + TAG + " T10\n"),
    ("fx_opreq opreq (.clk_74a(clk_74a),", "fx_opreq #(.DIAG_ADDR(32'h9000001C)) opreq (.clk_74a(clk_74a)," + TAG + " T9: 0x90000014 is fx's diagnostic checkbox, undecoded in m32\n   "),
    # T11 (primary 2026-12-19, HW2 area; Michael's std2 rule: the operator diagnostic only below about 17,900 ALMs): no fx_opdiag in m32.
    # fx_opdiag is a developer / platform-fact diagnostic (FX2 facts F1 / F2 / F4 / FX-I1, observed [H]); release packages never offer
    # its checkbox. fx_opreq stays (the operator-menu path REQ -> queue -> op_svc / op_test is untouched); its diag / diag_on outputs are
    # left open, so synthesis sweeps the counters and the checkbox register (DIAG_ADDR stays 0x9000001C, T9, decoded by nothing that
    # reaches an output). The picture after d2_freeze_band goes to the pins unchanged (fx_opdiag passed it through while off).
    ("    wire        fx_op_svc, fx_op_test, fx_dg_on; wire [127:0] fx_dg;\n",
     "    wire        fx_op_svc, fx_op_test;" + TAG + " T11: no fx_opdiag (fx_opreq's diag outputs open)\n"),
    ("    .diag_on(fx_dg_on), .diag(fx_dg));\n",
     "    .diag_on(), .diag());" + TAG + " T11: open, swept\n"),
    ("    wire [23:0] fx_ro_rgb; wire fx_dg_px;   // PROF fx (FX2): d2_freeze_band -> fx_opdiag -> pins\n",
     "    wire [23:0] fx_ro_rgb;" + TAG + " T11: d2_freeze_band -> pins (no fx_opdiag)\n"),
    ("    // PROF fx (FX2): the operator diagnostic line (fx_opdiag), shown only while its menu checkbox is on\n"
     "fx_opdiag #(.ROW0(2)) opdiag (.clk_vid(clk_vid), .on_en(fx_dg_on), .cnt(fx_dg), .keys({cont1_key[15:0], cont2_key[15:0]}),\n"
     "    .rgb_in(fx_ro_rgb), .de(vid_de), .skip(vid_skip), .vs(vid_vs), .rgb_out(video_rgb), .in_dg(fx_dg_px));\n",
     "assign video_rgb = fx_ro_rgb;" + TAG + " T11: no fx_opdiag overlay (it passed the picture through while its checkbox was off)\n"),
    ("   // PROF fx (FX2): -> fx_opdiag\n", "   // PROF fx (FX2); m32 T11: -> pins\n"),
    *HSN_M32,
]
if not SBS:   # P1 full + P2 full only: T8's core / FBD hookups tied off, the composer and the clk_vid selection left out
    _T8_OFF = {
        "    .fb_rd_x(fb_rd_x_u), .fb_rd_pix(sp_fb_rd_pix),   // SP":
            "    .fb_rd_x(fb_rd_x_u), .fb_rd_pix(sp_fb_rd_pix),   // SP\n    .fb_rd_pix2(), .sbs(1'b0), .sbs_frame(), .s43(1'b0), .s43_frame()," + TAG + " T8 off (SBS = False)\n"
            "    .pw_hold(rd_hold), .pw_busy(pw_busy)," + TAG + " T10 (CX1 #2)",
        "    .rd_x(fb_rd_x_u), .rd_pix(sp_fb_rd_pix),":
            "    .rd_x(fb_rd_x_u), .rd_pix(sp_fb_rd_pix), .dual(1'b0), .rd_pix2()," + TAG + " T8 off (SBS = False)",
    }
    _T8_DROP = ("    wire         sp_fb_wr_busy; wire [15:0] sp_fb_rd_pix;", "    wire        vid_de, vid_skip, vid_hs, vid_vs, vid_fallback;",
                "    .clk_vid(clk_vid), .video_rgb(vid_rgb_pre), .video_de(vid_de), .video_skip(vid_skip),",
                "    .video_hs(vid_hs), .video_vs(vid_vs), .fallback(vid_fallback), .n_blank_lines(vid_blank_lines));\n")
    TOP = [(a, _T8_OFF.get(a, b)) for a, b in TOP if a not in _T8_DROP]
HDR = ("// GENERATED by experiments/M32-profile/m32_derive.py from experiments/U1-universal/rtl/derived/{src} (PROF m32, lib/m32:\n"
       "// the Multi 32 measurement skeleton; simulation and measurement only). Edit the generator, not this file.\n")
# BUS (lib/m32 lever 1, design study section 15 item 3: posted writes): fx's bus adapter with a one-entry posted write. A WRITE of the plain-memory
# class (`fast` at acceptance) is acknowledged at its acceptance; its 16-bit cycles then run in the background. The adapter accepts nothing while
# busy (I_IDLE only), so a following access waits for the posted write: program order and read-after-write hold. Device / board-cadence writes
# and every read are unchanged (acknowledged at completion). The completion of a posted write never acknowledges the next request (post_r).
# Same module name: gen_d2.py --rel-profile m32 compiles this file INSTEAD of U1-universal/rtl/derived/s32_v60_bus_fm.sv (fx unchanged).
# Codex CX1 r1 #1: posting also needs post_en (the core's m32_post_win: no byte of the access may be in the VRAM control-register window
# 0x31FF00-0x31FFFF or a mirror); a fast write outside it still runs on clk_sys but is acknowledged at completion. #2: pw_hold (a CPU reset
# is pending: accept nothing new) and pw_busy (a posted write is still in flight): the top holds its reset until the entry has drained
# (m32_rst_drain), so an acknowledged write is never cut by a warm reset or by the SRAM mode hold.
# Codex CX1 r2 #9 (2026-12-19): posting needs FAST_EN. With FAST_EN = 0 a posted write's beats would wait on the board ce, which
# pause stops, so a warm reset during pause could reach m32_rst_drain's timeout and cut an acknowledged write; FAST_EN = 0 now
# gives the upstream adapter (acknowledge after the access's own cycles). Every m32 build has FAST_EN = 1 (no build overrides it).
BUS = [
    ("    input             fast,        // U10: address class of c_addr (1 = plain memory); latched at acceptance\n",
     "    input             fast,        // U10: address class of c_addr (1 = plain memory); latched at acceptance\n"
     "    input             post_en,     // M32 CX1 #1: posting allowed for this address (0 in the VRAM control-register window)\n"
     "    input             pw_hold,     // M32 CX1 #2: a reset is pending: accept nothing new\n"
     "    output            pw_busy,     // M32 CX1 #2: a posted write is still in flight\n"),
    ("        I_IDLE: if (c_req && c_req_armed && !c_ack) begin", "        I_IDLE: if (c_req && c_req_armed && !c_ack && !pw_hold) begin   // M32 CX1 #2: nothing new while a reset is pending"),
    ("reg        fast_r = 1'b0;\n", "reg        fast_r = 1'b0;\nreg        post_r = 1'b0;   // M32 BUS: the access in flight was acknowledged at acceptance (posted write)\n"
     "assign     pw_busy = post_r && (bst != I_IDLE);   // M32 CX1 #2\n"),
    ("        fast_r <= 1'b0;   // U10 review r1 #13\n", "        fast_r <= 1'b0;   // U10 review r1 #13\n        post_r <= 1'b0;   // M32 BUS\n"),
    ("            fast_r  <= fast;   // U10\n", "            fast_r  <= fast;   // U10\n            post_r  <= FAST_EN & c_we & fast & post_en;   // M32 BUS: a plain-memory write is posted (CX1 #1: not in the register window; CX1 r2 #9: only with the fast bus)\n"
                                             "            if (FAST_EN & c_we & fast & post_en) c_ack <= 1'b1;   // M32 BUS: acknowledged at acceptance\n"),
    ("                if (c_req) c_ack <= 1'b1;\n", "                if (c_req && !post_r) c_ack <= 1'b1;   // M32 BUS: a posted write was acknowledged already; never ack the next request\n"),
]
# ST (lib/m32 U16 ff3: register -> memory store fast forms; experiments/M32-profile/README.md "ff3"): fx's decoder and core with a 41-bit
# dispatch entry, {ffst, ffm[6:0], ffb[8:0], fmt[11:0], uaddr[11:0]}. ffst = 1 adds the F2 D = 0 MEMORY DESTINATION classes of the
# specifier (byte 2), which the U13 key never produces (its classes 3-6 need D = 1): [Rn] (modm 0, 011rrrrr) -> slot 2, [Rn+] (modm 1,
# 100) -> 3, [-Rn] (modm 1, 101) -> 4, d8[Rn] (modm 0, 000) -> 5, d16[Rn] (modm 0, 001) -> 6, in the block AFTER the opcode's own:
# ff_uaddr = {ffb[8:1], 1, slot} (the builder places that opcode's block at an even ffb and asserts it; u11_image_check.py --st 1 refuses
# anything else). These classes are disjoint from every U13 class (D = 0 there is register direct only), so with ffst = 0, or an image
# without bit 40, every dispatch is the fx decoder's. Key 1 (opcode >= 0xC0) never takes a store class. Module names kept:
# gen_d2.py --rel-profile m32 compiles these INSTEAD of U1-universal's v2_decode_fx.sv / v2_core_fx.sv (fx unchanged).
DEC = [
    ("    input      [(FF ? 39 : 23):0] tbl_wdata,   // U13: 40-bit dispatch entries with FF\n",
     "    input      [(FF ? 40 : 23):0] tbl_wdata,   // U13: 40-bit dispatch entries with FF (M32 ST: 41)\n"),
    ("    output reg [(FF ? 39 : 23):0] disp_entry,",
     "    output reg [(FF ? 40 : 23):0] disp_entry,   // M32 ST: {ffst, ffm, ffb, fmt, uaddr}\n                                 "),
    ("(* ramstyle = \"M10K\" *) reg [(FF ? 39 : 23):0] dtab [0:255];",
     "(* ramstyle = \"M10K\" *) reg [(FF ? 40 : 23):0] dtab [0:255];   // M32 ST: 256 x 41\n                                   "),
    ("wire [39:0] de40 = 40'(disp_entry);\n", "wire [40:0] de40 = 41'(disp_entry);   // M32 ST: 41 bits (name kept)\nwire        ffst = FF && de40[40];   // M32 ST: the store classes\n"),
    ("reg         ff_k1q;\n",
     "reg         ff_k1q;\n"
     "// M32 ST: F2 D = 0 with a memory destination (byte 2 = operand 2's mode byte, modm = byte 1 bit 6); slot in the block after ffb's\n"
     "wire        ff_sd   = !ffb1[7] && !ffb1[5];\n"
     "wire  [2:0] ff_scls = (!ffb1[6] && ffb2[7:5] == 3'b011) ? 3'd2 : (ffb1[6] && ffb2[7:5] == 3'b100) ? 3'd3 : (ffb1[6] && ffb2[7:5] == 3'b101) ? 3'd4 :\n"
     "                      (!ffb1[6] && ffb2[7:5] == 3'b000) ? 3'd5 : (!ffb1[6] && ffb2[7:5] == 3'b001) ? 3'd6 : 3'd7;\n"
     "wire        ff_st   = ff_sd && ff_scls != 3'd7;   // (then ff_cls = 7: no U13 class has D = 0 and a memory mode)\n"
     "reg         ff_stq;\n"),
    ("assign ff_hit   = (ff_slot != 3'd7) && ffm[ff_slot];\n",
     "assign ff_hit   = ff_stq ? ffst : ((ff_slot != 3'd7) && ffm[ff_slot]);   // M32 ST\n"),
    ("assign ff_any   = (ffm != 7'd0) && !ff_k1q;",
     "assign ff_any   = (ffm != 7'd0 || ffst) && !ff_k1q;   // M32 ST: + ffst"),
    ("assign ff_uaddr = FF ? {ffb, ff_slot} : 12'd0;\n",
     "assign ff_uaddr = FF ? {ffb[8:1], ffb[0] | ff_stq, ff_slot} : 12'd0;   // M32 ST: a store class -> the block after ffb's (ffb even)\n"),
    ("    ff_slot    <= FF ? (ff_k1 ? ff_cls1 : ff_cls) : 3'd7;",
     "    ff_slot    <= FF ? (ff_k1 ? ff_cls1 : ff_st ? ff_scls : ff_cls) : 3'd7;   // M32 ST: + the store classes (key 0)\n"
     "    ff_stq     <= FF && !ff_k1 && ff_st;   // M32 ST\n   "),
]
CFX = [
    ("    input      [(SEQ_FF ? 39 : 23):0] tbl_wdata   // U13: 40-bit dispatch entries with SEQ_FF\n",
     "    input      [(SEQ_FF ? 40 : 23):0] tbl_wdata   // U13: 40-bit dispatch entries with SEQ_FF (M32 ST: 41)\n"),
    ("wire [(SEQ_FF ? 39 : 23):0] disp_entry;", "wire [(SEQ_FF ? 40 : 23):0] disp_entry;   // M32 ST: 41 bits\n"),
]
OUT = {HERE / "rtl/derived/s32_core_d2_m32.sv": ("s32_core_d2_fx.sv", CORE), HERE / "rtl/derived/d2_core_top_m32.sv": ("d2_core_top_fx.sv", TOP),
       HERE / "rtl/derived/s32_v60_bus_fm_m32.sv": ("s32_v60_bus_fm.sv", BUS),
       HERE / "rtl/derived/v2_decode_fx_m32.sv": ("v2_decode_fx.sv", DEC), HERE / "rtl/derived/v2_core_fx_m32.sv": ("v2_core_fx.sv", CFX)}

# REGS (lib/m32, roadmap U6 recovery 3a, M3 fit 50279276073 at 308 / 308 M10K): the V60 register file as four byte-enable RAMs. Ported from
# exp/m10k-fit 9ef3a73e (make_d2_derived.py v2regs_m10k; measured there -8 M10K, Yosys formal equivalence, differential bench): the SAME two
# replacements on the same pinned source, so the generated body equals that branch's derived file byte for byte (checked: --check-port).
# Module name v2_regs kept; gen_d2.py --rel-profile m32 compiles it INSTEAD of experiments/V2-datapath-floor/rtl/v2_regs.sv (fx unchanged).
V2_REGS_SHA256 = "7007af8b455734819afc14f3bafca3c62a253fa2909a64b9718e69c390f87e9b"
REGS_OUT = HERE / "rtl/derived/v2_regs_m32.sv"


def regs_body():
    import hashlib
    raw = (ROOT / "experiments/V2-datapath-floor/rtl/v2_regs.sv").read_bytes()
    if hashlib.sha256(raw).hexdigest() != V2_REGS_SHA256:
        sys.exit("v2_regs: the V2 tree's file is not the pinned one")
    t = raw.decode()
    reps = [('(* ramstyle = "no_rw_check" *) reg [31:0] gpr_a [0:31];\n'
             '(* ramstyle = "no_rw_check" *) reg [31:0] gpr_b [0:31];\n'
             '(* ramstyle = "no_rw_check" *) reg [31:0] priv  [0:31];\n'
             '(* ramstyle = "no_rw_check" *) reg [31:0] temp  [0:15];\n',
             '(* ramstyle = "no_rw_check" *) logic [3:0][7:0] gpr_a [0:31];\n'
             '(* ramstyle = "no_rw_check" *) logic [3:0][7:0] gpr_b [0:31];\n'
             '(* ramstyle = "no_rw_check" *) logic [3:0][7:0] priv  [0:31];\n'
             '(* ramstyle = "no_rw_check" *) logic [3:0][7:0] temp  [0:15];\n'),
            ("integer k;\n"
             "always @(posedge clk) begin\n"
             "    for (k = 0; k < 4; k = k + 1) begin\n"
             "        if (gpr_we && w_be[k]) begin\n"
             "            gpr_a[w_addr][k*8 +: 8] <= w_data[k*8 +: 8];\n"
             "            gpr_b[w_addr][k*8 +: 8] <= w_data[k*8 +: 8];\n"
             "        end\n"
             "        if (priv_we && w_be[k]) priv[w_addr][k*8 +: 8] <= w_data[k*8 +: 8];\n"
             "        if (temp_we && w_be[k]) temp[wt_addr][k*8 +: 8] <= w_data[k*8 +: 8];\n"
             "        if (gpr_we && w_addr == 5'd31 && w_be[k]) sp[k*8 +: 8] <= w_data[k*8 +: 8];\n"
             "    end\n"
             "    ra_data <= gpr_a[ra_addr];\n"
             "    rb_data <= gpr_b[rb_addr];\n"
             "    rp_data <= priv[rp_addr];\n"
             "    rt_data <= temp[rt_addr];\n"
             "end\n"
             "\n"
             "endmodule\n",
             "".join(
                 f"// {note}\n"
                 "always @(posedge clk) begin\n"
                 f"    if ({we}) begin\n"
                 + "".join(f"        if (w_be[{i}]) {mem}[{wa}][{i}] <= w_data[{8 * i + 7}:{8 * i}];\n" for i in range(4))
                 + "    end\n"
                 f"    {q} <= {mem}[{ra}];\n"
                 "end\n"
                 "\n"
                 for note, we, mem, wa, q, ra in (
                     ("GPR copy A (read port A)", "gpr_we", "gpr_a", "w_addr", "ra_data", "ra_addr"),
                     ("GPR copy B (read port B): the same writes as copy A", "gpr_we", "gpr_b", "w_addr", "rb_data", "rb_addr"),
                     ("privileged file", "priv_we", "priv", "w_addr", "rp_data", "rp_addr"),
                     ("microcode temporaries", "temp_we", "temp", "wt_addr", "rt_data", "rt_addr")))
             + "// SP: flip-flop shadow of R31 (not a memory)\n"
               "always @(posedge clk) begin\n"
               "    if (gpr_we && w_addr == 5'd31) begin\n"
               "        if (w_be[0]) sp[7:0]   <= w_data[7:0];\n"
               "        if (w_be[1]) sp[15:8]  <= w_data[15:8];\n"
               "        if (w_be[2]) sp[23:16] <= w_data[23:16];\n"
               "        if (w_be[3]) sp[31:24] <= w_data[31:24];\n"
               "    end\n"
               "end\n"
               "\n"
               "endmodule\n")]
    for a, b in reps:
        if t.count(a) != 1:
            sys.exit(f"v2_regs: {t.count(a)} matches for {a[:60]!r}")
        t = t.replace(a, b)
    return t.replace("// SPDX-License-Identifier: GPL-3.0-or-later\n//\n", "//\n", 1)


def regs_text():
    return ("// SPDX-License-Identifier: GPL-3.0-or-later\n//\n"
            "// GENERATED by experiments/M32-profile/m32_derive.py (REGS, lib/m32 U6 recovery 3a) from experiments/V2-datapath-floor/rtl/v2_regs.sv\n"
            "// (pinned by sha256): the register file as four byte-enable RAMs, the body of exp/m10k-fit 9ef3a73e's derived v2_regs.sv byte for\n"
            "// byte (ports and behaviour unchanged, cycle for cycle; only the storage coding). Module name v2_regs kept; compiled INSTEAD of the\n"
            "// V2 tree's file in profile m32 only. Edit the generator, never this file.\n") + regs_body()


def derive(src, table):
    # release/s32-v0.5 (2026-12-21): the m32 top derives from lib/m32's fx top (4ed0ae9e), kept as src/d2_core_top_fx_m32base.sv: v0.5.0 INT-A
    # changed the released fx top (u1_sram_mode_dr, fx_controls' crossing), which m32 does not take (its own T13 / m32_controls already do
    # it); the m32 top therefore stays byte for byte lib/m32's accepted one. Every other source is the shared derived file, as before.
    t = (HERE / "src/d2_core_top_fx_m32base.sv" if src == "d2_core_top_fx.sv" else U1D / src).read_text()
    for a, b in table:
        n = t.count(a)
        if n != 1:
            sys.exit(f"{src}: {n} matches for {a[:90]!r}")
        t = t.replace(a, b)
    return HDR.format(src=src) + t


# CHK (lib/m32, SIMULATION ONLY): v2_sim_checks with one narrowing of the `hazard` rule. The shared checker counts the B operand selector
# as a register read whenever it names a register file (BSEL 0 = RA is also the field's DEFAULT value), also in a word whose ALU passes A
# and nothing else consumes B. XCH.W Rf, R0 (OutRunners 2P race) ends with such a word (R[fld1] <- T1: PASSA, BSEL 0, RA_SEL 0 = RCONST 0
# = R0) right after the word that writes R0: a reported hazard on a value nobody uses (README, "SIMCHECK hazard at XCH"). Here the B
# side of a word is not a read when the B bus is dead: result from the ALU (RES_SEL 0) with ALU_OP 9 = PASSA (v2_alu: res = a), no flag
# update, no MAR load, no mul/div start, no redirect. Every other rule and every A-side read is unchanged. gen_d2.py --rel-profile m32
# compiles it in the SIMULATION list instead of the shared file (never synthesised; std / a3 / fx lists unchanged).
CHK_OUT = HERE / "tb/derived/v2_sim_checks_m32.sv"
CHK = [
    ("wire       rd_ra = (asel == 4'd0) || (bsel == 4'd0);\n"
     "wire       rd_rb = (asel == 4'd1) || (bsel == 4'd1);\n"
     "wire       rd_rt = (asel == 4'd3) || (bsel == 4'd3) || (cw[`CW_AGU_BASE] == 3'd6);\n",
     "// lib/m32 CHK: the B bus is dead in a word that only passes A through the ALU (v2_alu op 9: res = a)\n"
     "wire       b_dead = (cw[`CW_RES_SEL] == 4'd0) && (cw[`CW_ALU_OP] == 4'd9) && (cw[`CW_FLAG_UPD] == 4'd0)\n"
     "                 && !cw[`CW_MAR_LD] && !cw[`CW_MD_START] && !cw[`CW_REDIRECT];\n"
     "wire       rd_ra = (asel == 4'd0) || (bsel == 4'd0 && !b_dead);\n"
     "wire       rd_rb = (asel == 4'd1) || (bsel == 4'd1 && !b_dead);\n"
     "wire       rd_rt = (asel == 4'd3) || (bsel == 4'd3 && !b_dead) || (cw[`CW_AGU_BASE] == 3'd6);\n"),
    ("wire       rd_psw = (asel == 4'd7) || (bsel == 4'd7);\n",
     "wire       rd_psw = (asel == 4'd7) || (bsel == 4'd7 && !b_dead);\n"),
    # the one other consumer of the B latch (v2_core ucond[12] = (opb == 0), tested by the word two issues later): a pending-write B read
    # exempted above and then tested by a cond-12 branch within three issues is still reported
    ("\nendmodule\n",
     "\n// lib/m32 CHK: an exempted (dead) B read must not reach a ucond-12 branch (opb == 0) within three issues\n"
     "wire       hz_b = uses && b_dead && ((bsel == 4'd0 && (gpr_w(cw1, wr_addr1, ra_addr) || gpr_w(cw2, wr_addr2, ra_addr) || gpr_w(cw3, wr_addr3, ra_addr))) ||\n"
     "                                     (bsel == 4'd1 && (gpr_w(cw1, wr_addr1, rb_addr) || gpr_w(cw2, wr_addr2, rb_addr) || gpr_w(cw3, wr_addr3, rb_addr))) ||\n"
     "                                     (bsel == 4'd3 && (tmp_w(cw1, cw[`CW_TADDR]) || tmp_w(cw2, cw[`CW_TADDR]) || tmp_w(cw3, cw[`CW_TADDR]))) ||\n"
     "                                     (bsel == 4'd7 && (psw_w(cw1) || psw_w(cw2) || psw_w(cw3))));\n"
     "reg  [2:0] bx = 3'b000;\n"
     "integer    b_exempt = 0;   // count of exempted B reads (reported by benches that print it)\n"
     "always @(posedge clk) begin\n"
     "    if (rst) bx <= 3'b000;\n"
     "    else if (adv) begin\n"
     "        if (nxt == 3'd2 && csel == 5'd12 && |bx) fail(\"hazard: a B operand exempted as dead is tested by a ucond-12 branch\");\n"
     "        bx <= {bx[1:0], hz_b};\n"
     "        if (hz_b) b_exempt = b_exempt + 1;\n"
     "    end\n"
     "end\n"
     "\nendmodule\n"),
]


def chk_text():
    t = (ROOT / "experiments/M1-functional/tb/v2_sim_checks.sv").read_text()
    for a, b in CHK:
        if t.count(a) != 1:
            sys.exit(f"CHK: {t.count(a)} matches for {a[:50]!r}")
        t = t.replace(a, b)
    return t.replace("// SPDX-License-Identifier: GPL-3.0-or-later\n//\n",
                     "// SPDX-License-Identifier: GPL-3.0-or-later\n//\n// GENERATED by experiments/M32-profile/m32_derive.py (CHK, lib/m32, simulation only) from\n"
                     "// experiments/M1-functional/tb/v2_sim_checks.sv: the hazard rule ignores the B selector of a word whose B bus is dead\n"
                     "// (ALU PASSA, no flags / MAR / mul-div / redirect). Edit the generator, never this file.\n//\n", 1)


# MIX (lib/m32, U6 / coordinator 2026-12-18): the output mixer with the MULTI 32 route fixed. The global S32_SYSTEM32_ONLY macro (every
# rel build) makes upstream's s32_audio_mix the System 32 route (YM1 + YM2 + RF5C68; the MultiPCM not mixed), which left the second
# YM3438 (jt12:fm2) and the RF5C68 synthesised in m32 although is_multi32 is 1'b1 in the m32 core. Here: the Multi 32 route only
# (MAME segas32.cpp multi32: YM 0.15 + MultiPCM 0.35, both cross-routed; divide by 20 = the exact divide-by-10 network then a signed
# halving, which truncates toward zero as `/ 20` does). fm2 / rf keep their ports and have no fanout, so synthesis removes them; the
# Z80 side (ports, timer A, IRQs) is unchanged. Module name kept; gen_d2.py --rel-profile m32 compiles it instead of upstream's.
MIX_OUT = HERE / "rtl/derived/s32_audio_mix_m32.sv"
MIX = [
    ("`ifdef S32_SYSTEM32_ONLY\n`define S32_FIXED_SYSTEM32_AUDIO\n`endif\n", "`define S32_M32_FIXED_AUDIO   // lib/m32 MIX: always the fixed (Multi 32) route\n"),
    ("`ifdef S32_FIXED_SYSTEM32_AUDIO\n// Dedicated revisions are fixed to single-screen System 32 boards.\n// Remove the Multi 32 routing cone at preprocessing time.\n"
     "wire signed [19:0] mix_l = (fm1_l_w <<< 1) + fm1_l_w\n"
     "                         + (fm2_l_w <<< 1) + fm2_l_w\n"
     "                         + (rf_l_w <<< 2);\n"
     "wire signed [19:0] mix_r = (fm1_r_w <<< 1) + fm1_r_w\n"
     "                         + (fm2_r_w <<< 1) + fm2_r_w\n"
     "                         + (rf_r_w <<< 2);\n",
     "`ifdef S32_M32_FIXED_AUDIO\n// lib/m32 MIX: the Multi 32 board only (one YM3438 + the MultiPCM, both cross-routed)\n"
     "wire signed [19:0] mix_l = (fm1_r_w <<< 1) + fm1_r_w + (mp_r_w <<< 3) - mp_r_w;\n"
     "wire signed [19:0] mix_r = (fm1_l_w <<< 1) + fm1_l_w + (mp_l_w <<< 3) - mp_l_w;\n"),
    ("`ifdef S32_FIXED_SYSTEM32_AUDIO\n// Exact unsigned divide-by-10", "`ifdef S32_M32_FIXED_AUDIO\n// Exact unsigned divide-by-10"),
    ("`ifdef S32_FIXED_SYSTEM32_AUDIO\n        scaled = divide_by_10_exact(sample);\n",
     "`ifdef S32_M32_FIXED_AUDIO\n        scaled = divide_by_10_exact(sample) / 20'sd2;   // lib/m32 MIX: / 20, truncating toward zero\n"),
    ("`ifdef S32_FIXED_SYSTEM32_AUDIO\n`undef S32_FIXED_SYSTEM32_AUDIO\n`endif\n", "`ifdef S32_M32_FIXED_AUDIO\n`undef S32_M32_FIXED_AUDIO\n`endif\n"),
]


def mix_text():
    t = (ROOT / "references/s32/rtl/audio/s32_audio_mix.sv").read_text()
    for a, b in MIX:
        if t.count(a) != 1:
            sys.exit(f"MIX: {t.count(a)} matches for {a[:60]!r}")
        t = t.replace(a, b)
    if "S32_FIXED_SYSTEM32_AUDIO" in t:
        sys.exit("MIX: an S32_FIXED_SYSTEM32_AUDIO guard is left")
    return ("// SPDX-License-Identifier: GPL-3.0-or-later\n//\n// GENERATED by experiments/M32-profile/m32_derive.py (MIX, lib/m32) from references/s32/rtl/audio/s32_audio_mix.sv:\n"
            "// the Multi 32 route fixed (one YM3438 + MultiPCM); the System 32 inputs (fm2, rf) are left without fanout. Edit the generator.\n//\n") + t


# RPS (lib/m32 step 4b, the MultiPCM sample path): d2_rom_psram (PSRAM chip 1) with a second read client, s32_core's p4 = the MultiPCM
# sample / descriptor reads (s32_core_d2_m32: sdr_p4_addr = SDR_MULTIPCM_BASE[24:1] + mpcm_ba[21:1], every byte lane picked by the core).
# Slot 7 (sound.bin) becomes up to 6 MiB: the Z80 region in bytes 0x000000-0x1FFFFF (OutRunners' 512 KB; the Multi 32 sound bank reaches
# 64 x 8 KB), the 4 MiB MultiPCM sample ROM at 0x200000-0x5FFFFF (m32_images.py); PSRAM words 0x000000-0x2FFFFF of die 0, so the top address
# 0x3FFFFF is still never reached. Changes: the loader offset 23 bits (data_loader ADDRESS_SIZE 23 in the top), the read-back clamp 6 MiB,
# client p4 (acc_who 3) with its own data register and 4-phase ack, served after the loader and BEFORE the Z80 (the MultiPCM's slot
# sequencer stalls while its read is outstanding: s32_multipcm.sv, tick advances only while !rom_req). Module name kept: gen_d2.py
# --rel-profile m32 compiles this file INSTEAD of experiments/D2-pocket-top/rtl/d2_rom_psram.sv (every other profile unchanged).
RPS_OUT = HERE / "rtl/derived/d2_rom_psram_m32.sv"
RPS = [
    ("    parameter [24:0]  ROM_BASE   = 25'h020_0000,   // SDR_SOUNDCPU_BASE (byte address; s32_pkg.sv:72): s32_core adds it to p3\n",
     "    parameter [24:0]  ROM_BASE   = 25'h020_0000,   // SDR_SOUNDCPU_BASE (byte address; s32_pkg.sv:72): s32_core adds it to p3\n"
     "    parameter [24:0]  MPCM_BASE  = 25'h0A0_0000,   // M32 RPS: SDR_MULTIPCM_BASE (byte address; s32_pkg.sv:74): s32_core adds it to p4\n"
     "    parameter [21:0]  MPCM_WORD  = 22'h10_0000,    // M32 RPS: PSRAM word of sample byte 0 (slot byte offset 0x200000)\n"),
    ("    input      [21:0] ld_addr,                     // byte offset in the slot (data_loader ADDRESS_SIZE 22)\n",
     "    input      [22:0] ld_addr,                     // byte offset in the slot (M32 RPS: data_loader ADDRESS_SIZE 23)\n"),
    ("    output reg        sdr_p3_ack = 1'b0,\n",
     "    output reg        sdr_p3_ack = 1'b0,\n"
     "    // M32 RPS: MultiPCM samples / descriptors (s32_core sdr_p4_*; 4-phase as p3)\n"
     "    input             sdr_p4_req,\n    input      [24:1] sdr_p4_addr,\n"
     "    output reg [15:0] sdr_p4_dout = 16'h0000,\n    output reg        sdr_p4_ack = 1'b0,\n"),
    ("reg  [36:0] wq_mem [0:WQ_D-1];                     // {word address [20:0], data [15:0]}\n",
     "reg  [37:0] wq_mem [0:WQ_D-1];                     // {word address [21:0], data [15:0]} (M32 RPS: 22-bit word address)\n"),
    ("wire [36:0] wq_head = wq_mem[wq_rp[WQ_LOG2-1:0]];\n", "wire [37:0] wq_head = wq_mem[wq_rp[WQ_LOG2-1:0]];\n"),
    ("wire [24:0] vb_c   = (vf_bytes > 25'h040_0000) ? 25'h040_0000 : vf_bytes;   // clamp to the 4 MiB region\n",
     "wire [24:0] vb_c   = (vf_bytes > 25'h060_0000) ? 25'h060_0000 : vf_bytes;   // M32 RPS: clamp to the 6 MiB region\n"),
    ("wire [21:0] vf_n_w = ((vb_q == 22'd0) ? 22'd1 : vb_q) << 2;                  // <= 0x200000 words\n",
     "wire [21:0] vf_n_w = ((vb_q == 22'd0) ? 22'd1 : vb_q) << 2;                  // <= 0x300000 words (M32 RPS)\n"),
    ("reg   [1:0] acc_who = 2'd0;                        // 0 loader write, 1 Z80 read, 2 verify read\n",
     "reg   [1:0] acc_who = 2'd0;                        // 0 loader write, 1 Z80 read, 2 verify read, 3 MultiPCM read (M32 RPS)\n"),
    ("wire start_rd = sdr_p3_req && !sdr_p3_ack;\n",
     "wire start_rd = sdr_p3_req && !sdr_p3_ack;\n"
     "/* verilator lint_off UNUSEDSIGNAL */\nwire [24:1] p4_off = sdr_p4_addr - MPCM_BASE[24:1];  // M32 RPS: [21:1] used (the 4 MiB sample ROM)\n/* verilator lint_on UNUSEDSIGNAL */\n"
     "wire start_p4 = sdr_p4_req && !sdr_p4_ack;          // M32 RPS\n"),
    ("    if (sdr_p3_ack && !sdr_p3_req) sdr_p3_ack <= 1'b0;\n",
     "    if (sdr_p3_ack && !sdr_p3_req) sdr_p3_ack <= 1'b0;\n    if (sdr_p4_ack && !sdr_p4_req) sdr_p4_ack <= 1'b0;   // M32 RPS\n"),
    ("        wq_mem[wq_wp[WQ_LOG2-1:0]] <= {ld_addr[21:1], ld_data};\n", "        wq_mem[wq_wp[WQ_LOG2-1:0]] <= {ld_addr[22:1], ld_data};\n"),
    ("            if (!acc_we) sdr_p3_dout <= cram_dq;\n",
     "            if (!acc_we && acc_who != 2'd3) sdr_p3_dout <= cram_dq;\n            if (acc_who == 2'd3) sdr_p4_dout <= cram_dq;   // M32 RPS\n"),
    ("            if (acc_who == 2'd1 && !acc_kill && !rst) sdr_p3_ack <= 1'b1;\n",
     "            if (acc_who == 2'd1 && !acc_kill && !rst) sdr_p3_ack <= 1'b1;\n            if (acc_who == 2'd3 && !acc_kill && !rst) sdr_p4_ack <= 1'b1;   // M32 RPS\n"),
    ("    else if (!rst && (start_wr || start_rd || start_vf)) begin\n", "    else if (!rst && (start_wr || start_p4 || start_rd || start_vf)) begin\n"),
    ("            {cram_a, dq_o} <= {1'b0, wq_head[36:16]};\n", "            {cram_a, dq_o} <= wq_head[37:16];\n"),
    ("        else if (start_rd) begin\n",
     "        else if (start_p4) begin                   // M32 RPS: the MultiPCM before the Z80 (its slot sequencer waits)\n"
     "            acc_we <= 1'b0; acc_who <= 2'd3;\n            {cram_a, dq_o} <= MPCM_WORD + {1'b0, p4_off[21:1]};\n        end\n"
     "        else if (start_rd) begin\n"),
    ("            {cram_a, dq_o} <= {1'b0, vf_iss[20:0]};\n", "            {cram_a, dq_o} <= vf_iss[21:0];\n"),
]


def rps_text():
    t = (ROOT / "experiments/D2-pocket-top/rtl/d2_rom_psram.sv").read_text()
    for a, b in RPS:
        if t.count(a) != 1:
            sys.exit(f"RPS: {t.count(a)} matches for {a[:70]!r}")
        t = t.replace(a, b)
    spdx = "// SPDX-License-Identifier: GPL-3.0-or-later\n"
    assert t.startswith(spdx)
    return (spdx + "//\n// GENERATED by experiments/M32-profile/m32_derive.py (RPS, lib/m32 step 4b) from experiments/D2-pocket-top/rtl/d2_rom_psram.sv:\n"
            "// + the MultiPCM sample client (p4), slot up to 6 MiB. Edit the generator, not this file.\n") + t[len(spdx):]


# FBD (lib/m32 step 4d, side by side): sp_fb_sdram with a second line fetch. While dual (the core's sbs_frame) is set when a line is
# requested, the client fetches the requested line of slot rd_buf into line_ram (as before), then the same line of slot {1, rd_buf[0]}
# (screen B: s32_sprite renders monitor 1 into slots 2 / 3) into line_ram2, and acknowledges after both; rd_pix2 reads line_ram2 at the
# same rd_x with the same latency. The two fetches are separate fr jobs (fr_req drops for one clock between them). With dual = 0
# every cycle is as the shared file's. Module name kept; gen_d2.py --rel-profile m32 compiles it instead of SP-sprite-path's.
FBD_OUT = HERE / "rtl/derived/sp_fb_sdram_m32.sv"
FBD = [
    ("        else if (rd_x == 9'd0 && fr_req && n_late_publish != 16'hFFFF)\n",
     "        else if (rd_x == 9'd0 && (fr_req || fr_go2) && n_late_publish != 16'hFFFF)   // m32 FBD (CX4 #3): also between the two fetches\n"),
    ("    output     [15:0] rd_pix,\n",
     "    output     [15:0] rd_pix,\n"
     "    input             dual,                   // m32 FBD: also fetch slot {1, rd_buf[0]}'s line (screen B) into rd_pix2\n"
     "    output     [15:0] rd_pix2,                // m32 FBD\n"),
    ("reg [15:0] fr_age;\n",
     "reg [15:0] fr_age;\n"
     "reg        fr_dual, fr_second, fr_go2, fr_buf0;   // m32 FBD\n"
     "reg  [7:0] fr_y;                                 // m32 FBD\n"),
    ("    .clk(clk), .we(fr_dv), .waddr({fill_bank, fr_dcol}), .wdata(fr_dout),\n    .raddr({scan_bank, rd_x}), .q(rd_pix));\n",
     "    .clk(clk), .we(fr_dv && !fr_second), .waddr({fill_bank, fr_dcol}), .wdata(fr_dout),\n    .raddr({scan_bank, rd_x}), .q(rd_pix));\n"
     "sp_ram_sdp #(.AW(10), .DW(16)) line_ram2 (   // m32 FBD: screen B's line\n"
     "    .clk(clk), .we(fr_dv && fr_second), .waddr({fill_bank, fr_dcol}), .wdata(fr_dout),\n    .raddr({scan_bank, rd_x}), .q(rd_pix2));\n"),
    ("        fr_req <= 1'b0; rd_ack <= 1'b0; fr_age <= 16'd0; n_late_publish <= 16'd0; fr_urg_r <= 1'b0;\n",
     "        fr_req <= 1'b0; rd_ack <= 1'b0; fr_age <= 16'd0; n_late_publish <= 16'd0; fr_urg_r <= 1'b0;\n"
     "        fr_dual <= 1'b0; fr_second <= 1'b0; fr_go2 <= 1'b0; fr_buf0 <= 1'b0; fr_y <= 8'd0;   // m32 FBD\n"),
    ("            if (fr_done) begin\n                fr_req <= 1'b0; line_ready <= 1'b1; rd_ack <= 1'b1;\n            end\n",
     "            if (fr_done) begin\n                fr_req <= 1'b0;\n"
     "                if (fr_dual && !fr_second) fr_go2 <= 1'b1;   // m32 FBD: screen B's line next\n"
     "                else begin line_ready <= 1'b1; rd_ack <= 1'b1; end\n            end\n"),
    ("        else if (read_pending) begin\n            fr_req <= 1'b1; fr_age <= 16'd0;\n            fr_page <= page_of(rd_buf, rd_y);\n",
     "        else if (fr_go2) begin                    // m32 FBD\n"
     "            fr_go2 <= 1'b0; fr_second <= 1'b1; fr_req <= 1'b1; fr_age <= 16'd0;\n"
     "            fr_page <= page_of({1'b1, fr_buf0}, fr_y);\n        end\n"
     "        else if (read_pending) begin\n            fr_req <= 1'b1; fr_age <= 16'd0;\n            fr_page <= page_of(rd_buf, rd_y);\n"
     "            fr_dual <= dual; fr_second <= 1'b0; fr_buf0 <= rd_buf[0]; fr_y <= rd_y;   // m32 FBD\n"),
]


def fbd_text():
    t = (ROOT / "experiments/SP-sprite-path/rtl/sp_fb_sdram.sv").read_text()
    for a, b in FBD:
        if t.count(a) != 1:
            sys.exit(f"FBD: {t.count(a)} matches for {a[:70]!r}")
        t = t.replace(a, b)
    spdx = "// SPDX-License-Identifier: GPL-3.0-or-later\n"
    assert t.startswith(spdx)
    return (spdx + "//\n// GENERATED by experiments/M32-profile/m32_derive.py (FBD, lib/m32 step 4d) from experiments/SP-sprite-path/rtl/sp_fb_sdram.sv:\n"
            "// + screen B's line fetch (dual / rd_pix2) for side by side. Edit the generator, not this file.\n") + t[len(spdx):]


# MPS (lib/m32 step 4b): upstream's s32_multipcm with a sequencer that does not stall on a sample read. Upstream advances its slot
# sequencer (8 ce per slot, 28 slots = 224 ce_pcm per output sample, MAME multipcm: clock / 224) only while no ROM read is outstanding,
# so every ce_pcm that arrives while a sample read waits for memory lengthens the output-sample period, and pitch and tempo fall by
# the same factor (measured: tb_mpcm_rps, README step 4b). Here a SAMPLE read may stay outstanding while the ticks of its own slot pass;
# the sequencer still waits (as upstream) at tick 0 (the next issue: never two reads in flight, rom_addr is held under the request) and at
# tick 7 of slot 27 (the output latch: every voice's sample is in acc_l / acc_r before out_l / out_r take them). Descriptor reads stall
# as upstream. With PSRAM latency (well under 7 ce) the period is exactly 224 ce except while a descriptor is fetched (key-on).
# Module name kept; gen_d2.py --rel-profile m32 compiles it instead of upstream's.
MPS_OUT = HERE / "rtl/derived/s32_multipcm_m32.sv"
MPS = [
    ("            else if (!rom_req) begin\n                tick <= tick + 1'b1;\n",
     "            // lib/m32 MPS: a sample read in flight does not stop the ticks of its own slot (m32_derive.py MPS)\n"
     "            else if (!rom_req || (!rom_is_desc && tick != 3'd0 && !(tick == 3'd7 && slot == 5'd27))) begin\n"
     "                tick <= tick + 1'b1;\n"),
    # Codex CX1 r1 #4: a slot's pan and level are taken when its sample read is ISSUED (the slot's tick 0, the instant its position
    # steps: MAME's multipcm applies the registers current at the slot's update), not when the response arrives. Upstream reads them
    # at the response; on its ideal memory that is the clock after the issue, here it is the PSRAM latency later, so a Z80 write in
    # between changed the byte's settings. A Z80 write on the issue clock itself lands after it (the issue reads the old value).
    ("reg [4:0] play_slot;\n", "reg [4:0] play_slot;\nreg [3:0] play_pan;   // lib/m32 MPS (CX1 #4): pan at the issue\nreg [6:0] play_tl;    // lib/m32 MPS (CX1 #4): level at the issue\n"),
    ("                tl = sreg[play_slot][5][7:1];\n", "                tl = play_tl;   // lib/m32 MPS (CX1 #4)\n"),
    ("                panned_l = pan_sample(attenuated, sreg[play_slot][0][7:4], 1'b1);\n                panned_r = pan_sample(attenuated, sreg[play_slot][0][7:4], 1'b0);\n",
     "                panned_l = pan_sample(attenuated, play_pan, 1'b1);   // lib/m32 MPS (CX1 #4)\n                panned_r = pan_sample(attenuated, play_pan, 1'b0);\n"),
    ("                    play_slot <= slot;\n",
     "                    play_slot <= slot;\n                    play_pan <= sreg[slot][0][7:4];   // lib/m32 MPS (CX1 #4)\n                    play_tl <= sreg[slot][5][7:1];\n"),
]


def mps_text():
    t = (ROOT / "references/s32/rtl/audio/s32_multipcm.sv").read_text()
    for a, b in MPS:
        if t.count(a) != 1:
            sys.exit(f"MPS: {t.count(a)} matches for {a[:60]!r}")
        t = t.replace(a, b)
    return ("// SPDX-License-Identifier: GPL-3.0-or-later\n//\n// GENERATED by experiments/M32-profile/m32_derive.py (MPS, lib/m32 step 4b) from references/s32/rtl/audio/s32_multipcm.sv:\n"
            "// the slot sequencer keeps the 224-ce output period while a sample read is outstanding. Edit the generator, not this file.\n//\n") + t


def main():
    bad = 0
    if "--check-port" in sys.argv:   # the REGS body against exp/m10k-fit's derived file (needs that commit in the repository)
        import subprocess
        ref = subprocess.run(["git", "-C", str(ROOT), "show", "9ef3a73e:experiments/D2-pocket-top/rtl/derived/v2_regs.sv"], capture_output=True, text=True, check=True).stdout
        mine = regs_body(); ok = mine[mine.index("\nmodule "):] == ref[ref.index("\nmodule "):]
        print(("PORT OK" if ok else "PORT DIFF") + " v2_regs body vs exp/m10k-fit 9ef3a73e"); return 0 if ok else 1
    for out, t in ((REGS_OUT, regs_text()), (CHK_OUT, chk_text()), (MIX_OUT, mix_text()), (RPS_OUT, rps_text()), (MPS_OUT, mps_text()), (FBD_OUT, fbd_text())):
        if "--check" in sys.argv:
            ok = out.is_file() and out.read_text() == t; bad += not ok
            print(f"{'OK  ' if ok else 'DIFF'} {out.relative_to(ROOT)}")
        else:
            out.parent.mkdir(parents=True, exist_ok=True); out.write_text(t); print(f"wrote {out.relative_to(ROOT)}")
    for out, (src, table) in OUT.items():
        t = derive(src, table)
        if "--check" in sys.argv:
            ok = out.is_file() and out.read_text() == t; bad += not ok
            print(f"{'OK  ' if ok else 'DIFF'} {out.relative_to(ROOT)}")
        else:
            out.parent.mkdir(parents=True, exist_ok=True); out.write_text(t); print(f"wrote {out.relative_to(ROOT)}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
