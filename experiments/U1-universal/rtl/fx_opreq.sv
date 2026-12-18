// SPDX-License-Identifier: GPL-3.0-or-later
//
// fx_opreq (PROF fx, FX2): operator access from the Pocket core menu (design OP-M, docs/fx-operator-access-design.md), so that
// controller 1's L / R stay game buttons in every fx game. Compiled ONLY by the fx profile; std / a3 keep u1_controls' L / R mapping.
//
// Menu (interact.json): `action` entries write the request register REQ_ADDR (0x9000000C):
//   bits [1:0] code: 2'b01 TEST, 2'b10 SERVICE (2'b00 / 2'b11: no request);  bits [7:4] repeat count minus one (0 = one press).
// The repeat field lets the menu offer multi-press entries (e.g. "SERVICE x4") as a configuration-only change if the Pocket menu
// turns out to close after every action (fact F3); the RTL does not depend on F3. The register reads back 0 (the core returns 0 for
// every 0x9xxxxxxx read), so a host that rewrites every element each frame from its read-back writes 0 between selections.
//
// Request rule (Michael 2026-12-15: never drop an intentional consecutive selection, never duplicate a press from repeated writes):
//   a write of a valid code is a NEW request if the previous write carried a different value (0, the other code, another count), or
//   if it arrived at least GAP frames after the previous write; otherwise it is a DUPLICATE (merged, counted, no press). Writes before
//   the game runs (core reset, or fewer than LOADW frames since reset release) are ignored and counted: the platform writes menu
//   values at load (Alien3 H2'), and nobody can select an action then. Residual case (documented): a host that re-echoes the last
//   ACTION value every frame cannot be told apart from a repeated identical selection; the diagnostic shows that pattern at once.
// Queue: QN entries {count, code}, in order; a request that finds the queue full is counted (overflow), never silently lost.
// Playback: presses start only while the game runs (not paused by the Pocket menu: hold low) and SETTLE frames after the pause; each press
// is ON frames pressed then OFF frames released, so level-sampled and edge-triggered game code both see exactly one press per
// request. The outputs drive only SERVICE12 b0 (SERVICE) / b1 (TEST) through fx_controls, never a player, coin or start bit.
// Reset (rst: the CPU reset, also at every game load) clears the queue and any press in progress.
//
// Diagnostic (Michael 2026-12-15: built into FX2, off by default, release builds keep the logic with no menu entry): read-only
// counters for platform facts F1 / F2 / F4 (do action writes arrive, how often, when), shown by fx_opdiag as one text line while
// the core-menu checkbox at DIAG_ADDR (0x90000014) is on. The counters drive nothing else.
//
// Clock domains: the bridge write is captured in clk_74a (value + toggle, changing on the same clk_74a edge). In clk_sys the toggle
// passes two synchroniser flops plus two more stages, and the value two flops; the write pulse wr fires one full clk_sys period after
// the clk_sys edge that first saw the toggle, so the value sampled with it was captured at least one clk_sys period after v74 changed
// (FX2 review #1: with one stage less the value could be sampled on the same edge as the toggle and tear). This assumes the v74 -> vs1
// paths are shorter than one clk_sys period (the clock groups are asynchronous, so they are not timed; the SDC is shared with the
// std / a3 builds and is not changed). Host bridge writes are serialised (one 32-bit word per bridge transaction, microseconds apart).
// Reset: d74 (the diagnostic checkbox) is cleared while the host holds reset_n and powers up low; every clk_sys register is
// initialised by init (= PLL not locked), because initial values are power-up don't care in this flow (review #2 / #3).
`default_nettype none
module fx_opreq #(
    parameter logic [31:0] REQ_ADDR  = 32'h9000000C,
    parameter logic [31:0] DIAG_ADDR = 32'h90000014,
    parameter int GAP    = 4,     // frames: a same-value write at least GAP frames after the previous write is a new request
                                  // (review #5: merges host rewrites every <= 3 frames, 20 Hz and up; a person re-selecting takes 10+ frames)
    parameter int LOADW  = 60,    // frames after reset release during which writes are ignored (load window)
    parameter int SETTLE = 8,     // frames after the pause ends before playback
    parameter int ON     = 8,     // frames pressed
    parameter int OFF    = 8,     // frames released between presses
    parameter int QN     = 16
) (
    input  wire        clk_74a,
    input  wire        rst74_n,      // clk_74a: host reset (reset_n), clears the diagnostic checkbox
    input  wire        bridge_wr,
    input  wire [31:0] bridge_addr,
    input  wire [31:0] bridge_wr_data,
    input  wire        clk,          // clk_sys
    input  wire        init,         // clk_sys: PLL not locked; initialises every register below (power-up values are not relied on)
    input  wire        rst,          // CPU reset (game not running)
    input  wire        frame,        // one clk_sys pulse per video frame
    input  wire        hold,         // Pocket menu open (game paused)
    output reg         op_svc = 1'b0,
    output reg         op_test = 1'b0,
    output wire        diag_on,      // clk_sys
    output wire [127:0] diag         // counters (clk_sys), for fx_opdiag
);
    // ---------------- clk_74a: capture ----------------
    reg  [7:0] v74 = 8'd0; reg t74 = 1'b0;
    (* altera_attribute = "-name POWER_UP_LEVEL LOW" *) reg d74 = 1'b0;   // off at configuration, guaranteed (review #2)
always @(posedge clk_74a) if (bridge_wr && bridge_addr == REQ_ADDR) begin v74 <= bridge_wr_data[7:0]; t74 <= !t74; end
always @(posedge clk_74a) if (!rst74_n) d74 <= 1'b0; else if (bridge_wr && bridge_addr == DIAG_ADDR) d74 <= bridge_wr_data[0];
    // ---------------- clk_sys ----------------
    reg  [3:0] ts = 4'd0; reg [1:0] ds = 2'd0; reg [7:0] vs1 = 8'd0, vs2 = 8'd0;
always @(posedge clk) begin ts <= {ts[2:0], t74}; ds <= {ds[0], d74}; vs1 <= v74; vs2 <= vs1; if (init) ts <= {4{t74}}; end
    wire       wr  = ts[3] != ts[2];            // one pulse per host write; vs2 then holds v74 sampled one clk_sys after the toggle was seen
    wire [7:0] val = vs2;
    assign diag_on = ds[1];
    wire [1:0] code = val[1:0];
    wire       valid = code == 2'b01 || code == 2'b10;

    reg  [15:0] since = 16'hFFFF;               // frames since the last write (saturating)
    reg   [7:0] last = 8'd0;                    // value of the last write
    reg   [7:0] runf = 8'd0;                    // frames since reset release (saturating at LOADW)
    wire        loadw = rst || runf < 8'(LOADW);
    wire        newreq = valid && !loadw && (val != last || since >= 16'(GAP));
    // queue
    reg   [5:0] q [0:QN-1];                     // {count[3:0], code[1:0]}
    reg   [4:0] qh = 5'd0, qt = 5'd0;           // head / tail, one extra bit
    wire  [4:0] qn = qt - qh;
    wire        qfull = qn == 5'(QN), qempty = qn == 5'd0;
    // playback
    reg   [7:0] st = 8'd0;                      // settle frames since the pause ended
    reg   [7:0] ph = 8'd0;                      // frames in the current phase
    reg         on = 1'b0, busy = 1'b0;
    reg   [3:0] left = 4'd0;                    // presses left after the current one
    reg   [1:0] cur = 2'd0;
    // diagnostic counters
    reg  [15:0] n_wr = 16'd0, n_req = 16'd0, n_dup = 16'd0, min_gap = 16'hFFFF;
    reg   [7:0] n_load = 8'd0, n_ovf = 8'd0, n_paused = 8'd0, n_run = 8'd0, n_frame = 8'd0, max_frame = 8'd0, n_press = 8'd0;
always @(posedge clk) if (init) begin
    since <= 16'hFFFF; last <= 8'd0; runf <= 8'd0; qh <= 5'd0; qt <= 5'd0; st <= 8'd0; ph <= 8'd0; on <= 1'b0; busy <= 1'b0;
    left <= 4'd0; cur <= 2'd0; op_svc <= 1'b0; op_test <= 1'b0;
    n_wr <= 16'd0; n_req <= 16'd0; n_dup <= 16'd0; min_gap <= 16'hFFFF;
    n_load <= 8'd0; n_ovf <= 8'd0; n_paused <= 8'd0; n_run <= 8'd0; n_frame <= 8'd0; max_frame <= 8'd0; n_press <= 8'd0;
end else begin
    // frame bookkeeping
    if (frame) begin
        if (since != 16'hFFFF) since <= since + 16'd1;
        if (rst) runf <= 8'd0; else if (runf < 8'(LOADW)) runf <= runf + 8'd1;
        n_frame <= 8'd0;
        if (hold) st <= 8'd0; else if (st != 8'hFF) st <= st + 8'd1;
    end
    if (rst) runf <= 8'd0;
    // host writes
    if (wr) begin
        n_wr <= n_wr + 16'd1;
        if (n_wr != 16'd0 && since < min_gap) min_gap <= since;
        since <= 16'd0; last <= val;
        if (hold) begin if (n_paused != 8'hFF) n_paused <= n_paused + 8'd1; end
        else      begin if (n_run    != 8'hFF) n_run    <= n_run    + 8'd1; end
        if (frame) begin n_frame <= 8'd1; if (max_frame == 8'd0) max_frame <= 8'd1; end   // (review #10)
        else if (n_frame != 8'hFF) begin n_frame <= n_frame + 8'd1; if (n_frame + 8'd1 > max_frame) max_frame <= n_frame + 8'd1; end
        if (valid && loadw) begin if (n_load != 8'hFF) n_load <= n_load + 8'd1; end
        else if (valid && !newreq) n_dup <= n_dup + 16'd1;
        if (newreq) begin
            n_req <= n_req + 16'd1;
            if (qfull) begin if (n_ovf != 8'hFF) n_ovf <= n_ovf + 8'd1; end
            else begin q[qt[3:0]] <= {val[7:4], code}; qt <= qt + 5'd1; end
        end
    end
    // playback
    if (rst) begin busy <= 1'b0; on <= 1'b0; ph <= 8'd0; qh <= qt; end
    else if (!busy) begin
        on <= 1'b0;
        if (!qempty && !hold && st >= 8'(SETTLE)) begin
            busy <= 1'b1; on <= 1'b1; ph <= 8'd0; cur <= q[qh[3:0]][1:0]; left <= q[qh[3:0]][5:2]; qh <= qh + 5'd1;
            if (n_press != 8'hFF) n_press <= n_press + 8'd1;
        end
    end else if (frame && !hold) begin   // a press in progress is frozen (held, not counted) while the game is paused
        ph <= ph + 8'd1;
        if (on && ph + 8'd1 >= 8'(ON)) begin on <= 1'b0; ph <= 8'd0; end
        else if (!on && ph + 8'd1 >= 8'(OFF)) begin
            ph <= 8'd0;
            if (left != 4'd0 && st >= 8'(SETTLE)) begin left <= left - 4'd1; on <= 1'b1; if (n_press != 8'hFF) n_press <= n_press + 8'd1; end
            else if (left == 4'd0) busy <= 1'b0;   // (left != 0, still settling: wait, released)
        end
    end
    op_svc  <= busy && on && cur == 2'b10;
    op_test <= busy && on && cur == 2'b01;
end
    // A press in progress when the Pocket menu reopens stays pressed and frozen until the pause ends (the game is paused, so it sees
    // one continuous press of ON running frames; releasing it during the pause would make a second edge). New presses and repeats
    // start only while running and SETTLE frames after the pause.
    assign diag = {n_wr, n_req, n_dup, min_gap, n_load, n_ovf, n_paused, n_run, max_frame, last, n_press, {3'd0, qn}};
endmodule

// fx_opdiag: the diagnostic line (u1_in_diag's renderer and font, 10 groups of 4 hex digits = 300 px), DE lines ROW0 .. ROW0+8, black
// background, groups alternately amber / white; shown only while on_en. Every other pixel is unchanged. Values are quasi-static
// clk_sys counters, two-flop synchronised per bit into clk_vid (a torn word shows for one frame at most).
//   group 0 n_wr      host writes to the request register          group 4 n_load n_ovf    load-window writes | queue overflows
//   group 1 n_req     requests accepted                            group 5 n_paused n_run  writes while paused | while running
//   group 2 n_dup     duplicates merged                            group 6 max_frame last  most writes in one frame | last value
//   group 3 min_gap   fewest frames between two writes (FFFF: <2 writes)  group 7 n_press qn      presses played | queue fill
//   group 8 / 9       RAW cont1_key[15:0] / cont2_key[15:0] (bit 0 up .. 3 right, 4 A, 5 B, 6 X, 7 Y, 8 L, 9 R, 14 select, 15 start):
//                     the observation for FX-I1 (six buttons held at once on one controller) and for controller 2's keys.
module fx_opdiag #(
    parameter int ROW0 = 2
) (
    input  wire         clk_vid,
    input  wire         on_en,       // clk_sys level (synchronised here)
    input  wire [127:0] cnt,         // clk_sys
    input  wire  [31:0] keys,        // {cont1_key[15:0], cont2_key[15:0]} (clk_74a)
    input  wire  [23:0] rgb_in,
    input  wire         de, skip, vs,
    output wire  [23:0] rgb_out,
    output wire         in_dg
);
reg  [160:0] s_m = 161'd0, s_s = 161'd0;
always @(posedge clk_vid) begin s_m <= {on_en, cnt, keys}; s_s <= s_m; end
wire [159:0] v = s_s[159:0];
reg  [8:0] dy = 9'd0;
reg  [2:0] col = 3'd0, pos = 3'd0; reg [3:0] grp = 4'd0;
reg        dde = 1'b0;
always @(posedge clk_vid) begin
    dde <= de;
    if (vs) dy <= 9'd0;
    else if (dde && !de) dy <= dy + 1'b1;
    if (!de) begin col <= 3'd0; pos <= 3'd0; grp <= 4'd0; end
    else if (!skip && grp != 4'd10) begin
        if (col != 3'd5) col <= col + 3'd1;
        else begin
            col <= 3'd0;
            if (pos != 3'd4) pos <= pos + 3'd1; else begin pos <= 3'd0; grp <= grp + 4'd1; end
        end
    end
end
wire  [5:0] di  = {grp[3:0], pos[1:0]};                  // digit 0..39, group g = v[159-16g -: 16], most significant first
wire  [7:0] sh  = 8'd156 - {di, 2'b00};
wire  [3:0] nib = v[sh +: 4];
wire  [3:0] ry  = dy[3:0] - 4'(ROW0 + 1);
function automatic [34:0] glyph(input [3:0] c);
    case (c)
    4'd0:  glyph = 35'b01110_10001_10011_10101_11001_10001_01110;
    4'd1:  glyph = 35'b00100_01100_00100_00100_00100_00100_01110;
    4'd2:  glyph = 35'b01110_10001_00001_00010_00100_01000_11111;
    4'd3:  glyph = 35'b11111_00010_00100_00010_00001_10001_01110;
    4'd4:  glyph = 35'b00010_00110_01010_10010_11111_00010_00010;
    4'd5:  glyph = 35'b11111_10000_11110_00001_00001_10001_01110;
    4'd6:  glyph = 35'b00110_01000_10000_11110_10001_10001_01110;
    4'd7:  glyph = 35'b11111_00001_00010_00100_01000_01000_01000;
    4'd8:  glyph = 35'b01110_10001_10001_01110_10001_10001_01110;
    4'd9:  glyph = 35'b01110_10001_10001_01111_00001_00010_01100;
    4'd10: glyph = 35'b01110_10001_10001_11111_10001_10001_10001;
    4'd11: glyph = 35'b11110_10001_10001_11110_10001_10001_11110;
    4'd12: glyph = 35'b01110_10001_10000_10000_10000_10001_01110;
    4'd13: glyph = 35'b11100_10010_10001_10001_10001_10010_11100;
    4'd14: glyph = 35'b11111_10000_10000_11110_10000_10000_11111;
    default: glyph = 35'b11111_10000_10000_11110_10000_10000_10000;
    endcase
endfunction
wire [34:0] g = glyph(nib);
reg  [4:0] bits;
always @(*)
    case (ry[2:0])
    3'd0: bits = g[34:30]; 3'd1: bits = g[29:25]; 3'd2: bits = g[24:20]; 3'd3: bits = g[19:15];
    3'd4: bits = g[14:10]; 3'd5: bits = g[9:5];   default: bits = g[4:0];
    endcase
localparam [23:0] BLK = 24'h000000, AMB = 24'hFFC000, WHT = 24'hFFFFFF;
wire        in_rows = (dy >= 9'(ROW0)) && (dy < 9'(ROW0 + 9));
wire        box     = s_s[160] && de && !skip && in_rows && grp != 4'd10;
wire        g_row   = (dy > 9'(ROW0)) && (dy < 9'(ROW0 + 8));
wire        px      = g_row && pos != 3'd4 && col != 3'd0 && bits[3'd5 - col];
assign in_dg   = box;
assign rgb_out = box ? (px ? (grp[0] ? WHT : AMB) : BLK) : rgb_in;
endmodule
`default_nettype wire
