// SPDX-License-Identifier: GPL-3.0-or-later
//
// m32_sbs (PROF m32, lib/m32 step 4d): the Multi 32 side-by-side display, screen A and screen B as one 640 x 224 picture.
//
// Platform fact: a 640 x 224 picture on u1_video's raster (769 clk_vid per line, 640 pixels one per clock, then the APF end-of-line
// word "set scaler slot" 2 = 640 x 224 8:3 or 3 = 640 x 224 4:3) is shown whole on the Pocket screen and on the Dock [H] (HW1
// readout R1, docs/hw1-readout-2026-12-18.md; RDO1 raster: 640 pixels from clock 80 after HS).
//
// Source (clk_sys): the two mixers' pixels arrive together on ce_pix (320 mode: one per 7.5 clk_sys = 1.875 clk_vid), hblank latched
// with the pixel exactly as u1_video takes them. A line is 600 clk_vid of pixels in a 768.75-clock line, so A and B (640 pixels at one
// per clock) cannot leave in the line that produces them: each source line is sent ONE LINE LATER, from a buffer.
//   * Storage: the mixer output is expand5 of 5-bit channels (s32_mixer P6), so 15 bits per pixel are lossless (the read side
//     re-expands). One 1024 x 15 RAM (two M10K): A at 0..319, B ping-pong at 320..639 / 640..959. A and B are written on consecutive
//     clk_sys clocks (ce_pix is at least 7 clk_sys apart), so one write port serves both.
//   * A is single-buffered: line n's A pixel x is read at HS(n+1) + X0 + x, line n+1's A pixel x is written at HS(n+1) + ~124 + 1.875 x
//     (s32_video: hsync at dot 344 of 410, the active line starts at dot 0), so every read precedes the overwrite (44 clocks at x = 0,
//     more after). B is read later (from X0 + 320) and therefore ping-pongs; the write half toggles at the hblank RISE (end of the
//     line's pixels), 24 dots = 45 clk_vid before HS, and the reader takes the other half at HS through two flops.
// Output (clk_vid): HS / VS stay u1_video's (the top keeps them); this module drives DE / RGB for the window lines V_START + 1 ..
// V_START + V_LINES (each carries the previous source line, so the 224 lines are source lines 0..223, as u1_video's window), 640 pixels
// from HS + X0 (no skip), then the end-of-line word with the slot. Lines are counted from HS / VS as u1_video counts them.
// en (clk_vid, the top's frame-latched selection) gates the outputs; the writes run always (cheap, and the first line after a switch
// is already in the buffer). Only the 320-pixel mode is buffered (pixels 320+ of a 416 line are not stored).
`default_nettype none
module m32_sbs #(
    parameter int V_START = 28,      // as u1_video: HS count after the VS line of source line 0
    parameter int V_LINES = 224,
    parameter int X0      = 80       // first DE clock after HS (RDO1's [H] raster)
) (
    input  wire        clk_sys,
    input  wire        ce_pix,
    input  wire [23:0] rgb_a, rgb_b,
    input  wire        hblank,
    input  wire        hs, vs,
    input  wire        clk_vid,
    input  wire        en,           // clk_vid: side by side for this frame
    input  wire        s43,          // clk_vid: 1 = scaler slot 3 (640 x 224 at 4:3), else slot 2 (8:3)
    output reg         de  = 1'b0,
    output reg  [23:0] rgb = 24'h0
);
    // ------------------------------------------------------------------------------------------ write side (clk_sys)
    (* ramstyle = "M10K, no_rw_check" *) reg [14:0] mem [0:1023];
    reg  [8:0] wx = 9'd0;
    reg        wp = 1'b0, hb_q = 1'b1, bw_pend = 1'b0;
    reg  [9:0] b_addr = 10'd0, wa = 10'd0;
    reg [14:0] b_hold = 15'd0, wd = 15'd0;
    reg        we = 1'b0;
    function automatic [14:0] pack(input [23:0] c); pack = {c[23:19], c[15:11], c[7:3]}; endfunction
    function automatic [9:0] bbase(input bit h); bbase = h ? 10'd640 : 10'd320; endfunction
always @(posedge clk_sys) begin   // one registered write port: A on the ce_pix clock, B on the next
    bw_pend <= 1'b0; we <= 1'b0;
    if (bw_pend) begin we <= 1'b1; wa <= b_addr; wd <= b_hold; end
    if (ce_pix) begin
        hb_q <= hblank;
        if (!hblank) begin
            if (wx < 9'd320) begin
                we <= 1'b1; wa <= {1'b0, wx}; wd <= pack(rgb_a);
                b_hold <= pack(rgb_b); b_addr <= bbase(wp) + {1'b0, wx}; bw_pend <= 1'b1;
            end
            if (wx != 9'h1FF) wx <= wx + 9'd1;
        end else begin
            wx <= 9'd0;
            if (!hb_q) wp <= ~wp;                                  // hblank rise: this line's B is complete, the next goes to the other half
        end
    end
end
always @(posedge clk_sys) if (we) mem[wa] <= wd;
    // ------------------------------------------------------------------------------------------ read side (clk_vid)
    reg  [1:0] hs_s = 2'b00, vs_s = 2'b00, wp_s = 2'b00;
    reg        hs_q = 1'b0, vs_q = 1'b0, vs_pend = 1'b0;
    reg  [9:0] vline = 10'h3FF;
    reg [10:0] hc = 11'h7FF;
    reg        line_on = 1'b0, rhalf = 1'b0;
    reg  [9:0] rx = 10'd0;                                         // 0..639: A 0..319, then B
    reg        rd = 1'b0, rd_q = 1'b0, eol = 1'b0, eol_q = 1'b0, eol_q2 = 1'b0;
    reg  [9:0] raddr = 10'd0;
    reg [14:0] q = 15'd0;
    function automatic [7:0] x5(input [4:0] v); x5 = {v, v[4:2]}; endfunction
    wire hs_rise = hs_s[1] && !hs_q, vs_rise = vs_s[1] && !vs_q;
    wire [9:0] vnext = vs_pend ? 10'd0 : (vline == 10'h3FF ? vline : vline + 10'd1);
always @(posedge clk_vid) begin
    hs_s <= {hs_s[0], hs}; vs_s <= {vs_s[0], vs}; wp_s <= {wp_s[0], wp};
    hs_q <= hs_s[1]; vs_q <= vs_s[1];
    if (vs_rise) vs_pend <= 1'b1;
    if (hc != 11'h7FF) hc <= hc + 11'd1;
    rd <= 1'b0; eol <= 1'b0;
    if (hs_rise) begin
        if (vs_pend) vs_pend <= 1'b0;
        vline <= vnext; hc <= 11'd0;
        line_on <= (vnext >= 10'(V_START + 1)) && (vnext <= 10'(V_START + V_LINES));
        rhalf <= ~wp_s[1];                                         // the half the line just finished went to
        rx <= 10'd0;
    end else if (line_on && hc >= 11'(X0) && rx != 10'd640) begin
        rd <= 1'b1; raddr <= (rx < 10'd320) ? rx : bbase(rhalf) + (rx - 10'd320);
        rx <= rx + 10'd1;
        if (rx == 10'd639) eol <= 1'b1;
    end
    q <= mem[raddr];                                               // registered read: q follows raddr by one clock
    rd_q <= rd; eol_q <= eol; eol_q2 <= eol_q;   // the word follows the last pixel's DE clock
    de  <= en && rd_q;
    rgb <= !en ? 24'h0 : rd_q ? {x5(q[14:10]), x5(q[9:5]), x5(q[4:0])} : (eol_q2 ? {9'd0, 1'b1, s43, 10'd0, 3'd0} : 24'h0);
end
endmodule
`default_nettype wire
