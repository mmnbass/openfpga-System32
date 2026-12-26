// SPDX-License-Identifier: GPL-3.0-or-later
//
// m32_rst_drain (PROF m32, lib/m32; Codex CX1 r1 #2): the CPU reset never cuts a posted write. The m32 bus adapter acknowledges a
// plain-memory write at acceptance and runs its 16-bit beats afterwards (lever 1); the top's rst_r resets the adapter (and, through
// u1_sram_mode cpu_held, permits the SRAM mode switch). While a reset cause is present (want), `hold` stops the adapter accepting
// anything new; `go` (raise rst_r) waits until the in-flight posted write has drained (busy low), except at once when `now` (PLL
// loss, or the CPU already held in reset) or after TMO clk_sys of waiting (a write that never completes must not block reset forever;
// a posted write drains in a few beats, far below TMO).
`default_nettype none
module m32_rst_drain #(
    parameter [9:0] TMO = 10'd1023
) (
    input  wire clk,
    input  wire want,     // any reset cause (combinational in the top)
    input  wire now,      // reset at once: PLL lost, or already in reset
    input  wire busy,     // a posted write is in flight (the adapter's pw_busy)
    output wire go,       // raise the CPU reset on this edge
    output wire hold      // the adapter accepts nothing new
);
    reg [9:0] w = 10'd0;
always @(posedge clk) if (!want) w <= 10'd0; else if (w != TMO) w <= w + 10'd1;
    assign hold = want;
    assign go   = want && (now || !busy || w == TMO);
endmodule
`default_nettype wire
