// SPDX-License-Identifier: GPL-3.0-or-later
//
// u1_analog (input/sn-analog, 2026-12-06): shared analog-input front ends of the universal core. Game-independent: a profile selects
// what drives what; no game name decides anything here.
//
// Two halves (library-session request 2026-12-06: the analog family, driving / Jurassic Park / Multi 32, reuses the front half):
//   * u1_stick (FRONT, game-agnostic, one per Dock slot): the slot's left stick as a normalised signed value per axis, after centre,
//     dead zone, polarity and attenuation, plus act (the slot is an analog controller and the input is enabled). Parameters, with
//     the SegaSonic values as defaults: KEEP synchronised bits per axis, DZ dead zone, XINV / YINV polarity, ATT attenuation,
//     ATYPE the APF type of an analog controller. No adder or comparator: the shapes stay powers of two (area: std at 96 %).
//     The mouse front half is u1_gun's report decoder (ten): mtk (take strobe), mux / muy (deltas), mbq (guarded buttons).
//   * u1_trkin (BACK, the trackball profile): three u1_stick slots onto s32_trackball_adapter's p<n>_x / p<n>_y, and the mouse
//     take onto its mouse_dx / mouse_dy / mouse_strobe. A driving or ADC back half would map the same u1_stick outputs to its
//     channels instead.
//
// u1_trkin: Pocket / Dock analog inputs -> upstream s32_trackball_adapter (references/s32/rtl/io/s32_io.sv) for the trackball profile
// (SegaSonic). The adapter is used unchanged: per player it already takes d-pad directions (a fixed 30 counts per frame; the d-pad
// wins per axis: a pressed direction replaces the stick on its own axis only) OR a signed 8-bit analog value v (|v| < 8 ignored, else v >>> 2 counts per frame), and for player 1 a relative mouse stream added
// per report. This module only produces those inputs, with no arithmetic of its own (area: the std bitstream is at 96 %):
//   * stick: the LEFT stick of a docked analog controller (cont<n>_key[31:28] = 3) in slot n drives player n (n = 1..3: SegaSonic's
//     three players; slot n is also player n's d-pad and buttons in u1_controls for this profile). APF reports each axis unsigned,
//     centre 0x80 (X 0x00 = left, Y 0x00 = up: register entries S1 / S2, docs/sn-analog-input.md). The deflection c = v - 0x80 is
//     {~v[7], v[6:0]} (no adder). Dead zone: c in -16..+15 (c[7:4] = 0000 or 1111) gives 0. Outside it the adapter gets c with its two
//     low bits cleared (it discards them: >>> 2), so the speed is |c| / 4 counts per frame: 4 just past the dead zone, rising linearly to
//     31 (right / down) or 32 (left / up) at full deflection (the d-pad moves 30). Each axis is independent, so any direction, not
//     only eight, is possible. Only bits [7:2] of each axis are synchronised. For any other controller type, while the Pocket menu is
//     open (hold) or with en = 0 the value is 0 (no motion; the d-pad still works).
//   * mouse (MOUSE = 1): u1_gun's mouse report decoder (ten), unchanged: one take per new report of the Dock mouse (slot 4, type 5)
//     with its 8-bit signed deltas, passed to the adapter one count per count (the adapter adds them to player 1's counters at once).
//     Sign: X right + / Y down +, the aim convention established on hardware (Alien3 a3t6+); the adapter reverses X exactly as it
//     reverses the d-pad's right, so the mouse moves the trackball the same way as the d-pad. The strobe is the take itself, with u1_gun's
//     held deltas (stable while mtk; the adapter adds them on the strobe clock), so no copy is kept here (SNA-R1 #10a: 19 FF).
//     MOUSE = 0: no mouse output (strobe 0, deltas 0).
// The stick values and types come from clk_74a (asynchronous to clk_sys) through two-flop synchronisers, bit by bit; a clk_sys edge inside
// the bridge's update can capture a mix of old and new bits for one clock (SNA-R1 #1: e.g. 0x7F <-> 0x80 at rest read as +31 counts). So a
// third stage holds the previous synchronised word, and a value is used only when it equals it (type and both axes together): a torn
// word never repeats, so it gives at most one clock of 0 (no motion), never wrong motion. No platform timing is assumed (gate R2).
`default_nettype none
// FRONT: one Dock slot's left stick. Axis value v (APF, unsigned, centre 0x80: register S1 / S2); deflection c = v - 0x80 =
// {~v[7], v[6:0]}; only c[7:8-KEEP] is synchronised and used (the low bits read 0). Dead zone: c[7:DZ] all 0 or all 1, i.e.
// c in -2^DZ .. 2^DZ - 1, gives 0. Polarity: INV gives the ones' complement of the kept bits (-c - 2^(8-KEEP): one step of
// asymmetry, no adder). Attenuation: arithmetic shift right by ATT. act = enabled (ok) and the slot's type is ATYPE; else 0.
module u1_stick #(
    parameter int KEEP  = 6,              // synchronised bits per axis (precision 2^(8-KEEP)); 8 - KEEP <= DZ
    parameter int DZ    = 4,              // dead zone c in -2^DZ .. 2^DZ - 1 (SegaSonic: -16 .. 15)
    parameter bit XINV  = 1'b0,           // X polarity: 0 = APF's (X 0x00 = left -> negative)
    parameter bit YINV  = 1'b0,           // Y polarity: 0 = APF's (Y 0x00 = up -> negative)
    parameter int ATT   = 0,              // attenuation: >>> ATT
    parameter bit [3:0] ATYPE = 4'd3      // APF type of a docked controller with analog support
) (
    input  wire        clk,               // clk_sys
    input  wire        ok,                // enabled (profile on, Pocket menu closed)
    input  wire  [3:0] ty,                // APF cont<n>_key[31:28] (clk_74a)
    input  wire [15:0] joy,               // APF cont<n>_joy[15:0] (clk_74a): left stick {Y, X}
    output wire signed [7:0] x, y,        // normalised deflection, 0 inside the dead zone or when not act
    output wire        act                // the slot's stick is in use
);
    // parameter check without a system task (synthesis set): an invalid set instantiates a module that does not exist.
    // Explicit generate region: Quartus refuses a bare module-level generate if (readout fit 47810552848, error 10170; SNA-R1 #7).
    generate
        if (!(KEEP >= 2 && KEEP <= 8 && DZ >= 8 - KEEP && DZ <= 7)) begin : bad_params
            u1_stick_needs_8_minus_KEEP_le_DZ_le_7 never ();
        end
    endgenerate
    reg  [3:0] t_m = 4'd0, t_s = 4'd0, t_q = 4'd0;
    reg  [2*KEEP-1:0] j_m = '0, j_s = '0, j_q = '0;   // {Y[7:8-KEEP], X[7:8-KEEP]}
    always @(posedge clk) begin
        t_m <= ty; t_s <= t_m; t_q <= t_s;
        j_m <= {joy[15:16-KEEP], joy[7:8-KEEP]}; j_s <= j_m; j_q <= j_s;
    end
    wire coh = {t_s, j_s} == {t_q, j_q};   // SNA-R1 #1: two equal synchronised words in a row
    assign act = ok && coh && t_q == ATYPE;
    // one axis (explicit inputs only: no reference to module signals inside the function)
    function automatic [7:0] ax(input [KEEP-1:0] u, input bit inv, input bit on);
        reg [7:0] c, d; reg dz; begin
            c  = {~u[KEEP-1], u[KEEP-2:0], {(8-KEEP){1'b0}}};
            d  = inv ? {~c[7:8-KEEP], {(8-KEEP){1'b0}}} : c;
            dz = ~|c[7:DZ] || &c[7:DZ];
            ax = (!on || dz) ? 8'd0 : 8'($signed(d) >>> ATT); end
    endfunction
    assign x = ax(j_q[KEEP-1:0], XINV, act);
    assign y = ax(j_q[2*KEEP-1:KEEP], YINV, act);
endmodule

// BACK: the trackball profile (SegaSonic).
module u1_trkin #(
    parameter bit MOUSE = 1'b1            // the Dock mouse drives player 1 too
) (
    input  wire        clk,               // clk_sys
    input  wire        en,                // trackball profile (descriptor)
    input  wire        hold,              // the Pocket menu is open (pause_r)
    input  wire  [3:0] ty1, ty2, ty3,     // APF cont<n>_key[31:28] (clk_74a): controller types
    input  wire [15:0] joy1, joy2, joy3,  // APF cont<n>_joy[15:0] (clk_74a): left stick {Y, X}
    input  wire        mtk,               // u1_gun: a mouse report taken (clk_sys)
    input  wire signed [8:0] mux, muy,    // u1_gun: its deltas
    input  wire  [1:0] mspd,              // SNA3: core menu Mouse speed, clk_sys (the top's synchronised ms_s[3:2]): 0 Normal 1:1,
                                          //       1 Slow 1/2, 2 Fast 2x, 3 Very fast 4x (the mouse only; sticks and d-pad never)
    output wire  [7:0] sx1, sy1, sx2, sy2, sx3, sy3,   // adapter p<n>_x / p<n>_y (signed)
    output wire signed [8:0] mdx, mdy,                 // adapter mouse_dx / mouse_dy
    output wire        mstb                            // adapter mouse_strobe
);
    // the adapter discards the two low bits (>>> 2) and ignores |v| < 8: KEEP = 6 loses nothing it uses
    wire ok = en && !hold;
    u1_stick st1 (.clk(clk), .ok(ok), .ty(ty1), .joy(joy1), .x(sx1), .y(sy1), .act());
    u1_stick st2 (.clk(clk), .ok(ok), .ty(ty2), .joy(joy2), .x(sx2), .y(sy2), .act());
    u1_stick st3 (.clk(clk), .ok(ok), .ty(ty3), .joy(joy3), .x(sx3), .y(sy3), .act());
    // SNA3 (Michael 2026-12-08): the menu's Mouse speed scales the trackball mouse. Each axis keeps an accumulator in HALF counts:
    // a report adds its delta x 1 / 2 / 4 / 8 half counts (Slow / Normal / Fast / Very fast); whole counts leave towards zero, at
    // most 255 per clock (the adapter's 9-bit signed port), so a residual of -1..+1 half count (Slow's fraction) is carried to
    // the next report and a large Very fast report (up to 4 x 128 = 512 counts) leaves over at most 3 consecutive clocks, never
    // clipped and never with its sign changed. The strobe is asserted on a clock that moves at least one whole count on either
    // axis. Normal: the report's delta leaves whole on the same clock as mtk (the tested 1:1 behaviour, unchanged timing).
    // Nothing leaves while held (kept for after the menu); en = 0 (non-trackball game) clears everything.
    // SNA-R2 #1: a change of speed clears the residual (Slow's odd half count would otherwise never clear at the even-step
    // speeds, delaying a count at each reversal), so Normal is always exactly 1:1 whatever was selected before.
    function automatic signed [12:0] hscale(input signed [8:0] u, input [1:0] sp);   // u in half counts at speed sp
        reg signed [12:0] w; begin w = {{4{u[8]}}, u};
            case (sp) 2'd1: hscale = w; 2'd2: hscale = w <<< 2; 2'd3: hscale = w <<< 3; default: hscale = w <<< 1; endcase end
    endfunction
    function automatic signed [8:0] whole(input signed [12:0] h);   // whole counts of h (towards zero), within -255..+255
        reg signed [12:0] q; begin q = (h < 0) ? -((-h) >>> 1) : (h >>> 1);
            whole = (q > 13'sd255) ? 9'sd255 : (q < -13'sd255) ? -9'sd255 : q[8:0]; end
    endfunction
    reg  signed [12:0] hx = 13'sd0, hy = 13'sd0;
    reg         [1:0]  sp_q = 2'd0;
    wire        mok = MOUSE && en;
    wire signed [12:0] nx = hx + ((mok && mtk) ? hscale(mux, mspd) : 13'sd0), ny = hy + ((mok && mtk) ? hscale(muy, mspd) : 13'sd0);
    wire signed [8:0]  ox = whole(nx), oy = whole(ny);
    wire        go = mok && !hold && (ox != 9'sd0 || oy != 9'sd0);
    always @(posedge clk) sp_q <= mspd;
    always @(posedge clk)
        if (!mok || mspd != sp_q) begin hx <= 13'sd0; hy <= 13'sd0; end
        else begin hx <= go ? nx - {{3{ox[8]}}, ox, 1'b0} : nx; hy <= go ? ny - {{3{oy[8]}}, oy, 1'b0} : ny; end
    assign mstb = go;
    assign mdx = go ? ox : 9'sd0; assign mdy = go ? oy : 9'sd0;
endmodule
`default_nettype wire
