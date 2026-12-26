// SPDX-License-Identifier: GPL-3.0-or-later
//
// m32_post_win (PROF m32, lib/m32; Codex CX1 r1 #1): may a write starting at byte address a be POSTED (acknowledged at acceptance by the
// m32 bus adapter, lever 1)? Not if any of its bytes (an access is at most 4 bytes) can fall in the VRAM control-register window:
// s32_vram decodes cpu_addr = A[16:1] >= 0xFF80 as registers (display width / format, tile bank, flips, scroll, zoom, clips:
// references/s32/rtl/video/s32_vram.sv), i.e. byte offsets 0x1FF00-0x1FFFF of every 128 KB mirror of 0x300000-0x3FFFFF (sel_vram =
// A[23:20] == 3). Excluded: a start in the window, or in the 4 bytes before it (0x1FEFC-0x1FEFF: a word store from 0x1FEFD crosses
// into it). Such a write keeps the fast class (clk_sys cadence) and is acknowledged at completion, so the register's effect stays in
// program order relative to the instruction stream. Everything else is unchanged.
`default_nettype none
module m32_post_win (
    input  wire [23:0] a,
    output wire        ok
);
    wire vram  = a[23:20] == 4'h3;
    wire win   = a[16:8] == 9'h1FF;                  // in the register window
    wire edge4 = a[16:8] == 9'h1FE && &a[7:2];       // the last 4 bytes before it
    assign ok = !(vram && (win || edge4));
endmodule
`default_nettype wire
