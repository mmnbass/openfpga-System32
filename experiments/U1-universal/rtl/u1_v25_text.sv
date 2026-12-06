// SPDX-License-Identifier: GPL-3.0-or-later
//
// u1_v25_text: Golden Axe's V25 handshake text, captured at load time from the user's own main ROM image (v0.3.0 O2-min,
// Michael 2026-12-05; docs/v0.3.0-o2-feasibility.md sections 2 and 8). Instantiated by the std profile top only (prof_derive.py);
// the core's wc_v25_stub serves text_b for the main CPU's reads of 0xA00100-0xA0015E when text_ok is 1, else 00.
//
// The 48-byte text sits in the main image (slot 1) at byte offset B = 0x1009FF (ga2, ga2u: window W) or 0x100A59 (ga2j:
// window J). Both offsets are odd, so each window is the 25 loader words [B & ~1, (B & ~1) + 50). The configuration (slot 6)
// arrives AFTER slot 1, so BOTH windows are captured unconditionally and the set is selected at read time.
//   write:  l_en word at byte offset l_addr in a window -> local word (l_addr - (B & ~1)) >> 1, data unchanged ({b1, b0}:
//           bridge_endian_little = 0, the even file byte in [7:0]); the first text byte is word 0 [15:8], the last word 24 [7:0]
//   read:   text index i = ra - 0x080 (0..47; the stub's idx) -> local word (i + 1) >> 1, [15:8] for even i, [7:0] for odd i
// Validity (text_ok), the contract of section 8: the SELECTED window's 25 words were all written by the CURRENT slot-1 load
// (mask cleared on every slot-1 request event, exactly one per request assertion; on the slot-1 write at offset 0; and while the
// PLL is unlocked; no power-up value is relied on), the declared slot-1 size reaches the window's end, and the configuration's
// expected slot-1 checksum is one of the three known Golden Axe sets. Nothing else of the image is checked (existing behaviour; no
// read-back enforcement).
`default_nettype none
module u1_v25_text (
    input  wire        clk_74a,
    input  wire        req_74,      // clk_74a: a slot-1 dataslot_requestwrite (start of a slot-1 load)
    input  wire [24:0] size_74,     // clk_74a: the slot-1 size latched at that request (quasi-static, as the top's size1 path)
    input  wire        clk,         // clk_sys
    input  wire        locked,      // clk_sys PLL lock (synchronised); clears the mask while low
    input  wire        l_en,        // the slot-1 loader word strobe (clk_sys)
    input  wire [24:0] l_addr,      // its byte offset in slot 1
    input  wire [15:0] l_data,
    input  wire [31:0] exp_sum0,    // the configuration's expected slot-1 checksum (clk_sys, static after the load)
    input  wire [11:1] ra,          // the core's V25 DPRAM word address (combinational from the CPU address)
    output wire  [7:0] text_b,      // the text byte for ra (combinational: MLAB asynchronous read, as the stub's case ROM was)
    output reg         text_ok = 1'b0
);
    localparam [24:0] W0 = 25'h1009FE, J0 = 25'h100A58;            // B & ~1 for windows W and J
    localparam [24:0] W_END = W0 + 25'd50, J_END = J0 + 25'd50;     // the declared size must reach these
    localparam [31:0] SUM_GA2 = 32'ha72610d2, SUM_GA2U = 32'ha54f8e76, SUM_GA2J = 32'hb1f57526;

    // slot-1 request event into clk_sys (toggle + 3-flop synchroniser); the bridge raises the request before any data of the slot.
    // The toggle flips once per request ASSERTION (its rising edge in clk_74a): with the ack tied 1, core_bridge_cmd holds
    // dataslot_requestwrite for 2 clk_74a cycles (ST_PARSE -> ST_DONE_CODE -> ST_IDLE). A toggle per high cycle flipped twice and
    // left a 13.5 ns level the clk_sys synchroniser could miss (Codex V030-O2-IMPL #1: 140 of 400 phases missed).
    reg       req_d = 1'b0, tgl_74 = 1'b0;
always @(posedge clk_74a) begin req_d <= req_74; if (req_74 && !req_d) tgl_74 <= ~tgl_74; end
    reg [2:0] tgl_s = 3'b000;
always @(posedge clk) tgl_s <= {tgl_s[1:0], tgl_74};
    wire      req_ev = tgl_s[2] ^ tgl_s[1];
    // the declared size: quasi-static (written at the request, long before the window's words), plain two-register copy
    reg [24:0] size_m = 25'd0, size_r = 25'd0;
always @(posedge clk) begin size_m <= size_74; size_r <= size_m; end

    wire       in_w = l_addr >= W0 && l_addr < W_END;
    wire       in_j = l_addr >= J0 && l_addr < J_END;
    wire [4:0] wi_w = 5'((l_addr - W0) >> 1);
    wire [4:0] wi_j = 5'((l_addr - J0) >> 1);
    // no_rw_check: a window word is written only during the slot-1 load, while the main CPU (the only reader) is held in reset, so a
    // read and a write of the same word never coincide; without it Quartus leaves the arrays as 800 registers plus read muxes
    // (std fit 47591419725: "uninferred due to unsupported read-during-write behavior", 502 ALMs)
    (* ramstyle = "MLAB, no_rw_check" *) reg [15:0] mem_w [0:24];
    (* ramstyle = "MLAB, no_rw_check" *) reg [15:0] mem_j [0:24];
always @(posedge clk) begin
    if (l_en && in_w) mem_w[wi_w] <= l_data;
    if (l_en && in_j) mem_j[wi_j] <= l_data;
end
    reg [24:0] mask_w = 25'd0, mask_j = 25'd0;
always @(posedge clk)
    if (!locked || req_ev || (l_en && l_addr == 25'd0)) begin mask_w <= 25'd0; mask_j <= 25'd0; end
    else if (l_en) begin
        if (in_w) mask_w[wi_w] <= 1'b1;
        if (in_j) mask_j[wi_j] <= 1'b1;
    end

    // read side
    wire [5:0] idx = 6'(ra - 11'h080);
    wire [5:0] wn  = (idx + 6'd1) >> 1;
    wire [4:0] wr  = wn > 6'd24 ? 5'd0 : wn[4:0];                      // outside the window: any word (the stub ignores text_b)
    reg        sel_j = 1'b0;
    wire [15:0] word = sel_j ? mem_j[wr] : mem_w[wr];
    assign text_b = idx[0] ? word[7:0] : word[15:8];
    // validity (static after the load; registered)
    wire known = exp_sum0 == SUM_GA2 || exp_sum0 == SUM_GA2U || exp_sum0 == SUM_GA2J;
    wire sj    = exp_sum0 == SUM_GA2J;
always @(posedge clk) begin
    sel_j   <= sj;
    text_ok <= locked && known && (sj ? (&mask_j && size_r >= J_END) : (&mask_w && size_r >= W_END));
end
endmodule
`default_nettype wire
