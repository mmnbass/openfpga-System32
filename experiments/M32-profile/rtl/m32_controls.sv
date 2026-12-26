// SPDX-License-Identifier: GPL-3.0-or-later
//
// m32_controls (PROF m32, lib/m32): the player inputs of the Multi 32 skeleton (OutRunners first).
// The BUTTON layout is the skeleton's, not the product control scheme (the primary session designs the controls). The analog path
// follows ana's driving design (lib/ana experiments/U1-universal/rtl/ana_io.sv, experiments/ANA-profile/README.md "Driving cabinets"),
// once per seat. Platform facts (HW1 readout, docs/hw1-readout-2026-12-18.md): docked analog controllers are type 3, their sticks rest
// within 7E-8A and reach FF [H]; type 2 (digital pads) read JOY 7F7F7F7F constantly [H], so only type 3 reads the stick; the analog
// triggers reached at most 4B / 41 / 36 / 30 / 1C / B9 / 45, never FF [H] (whether a full press reaches FF is open), so the
// trigger path has an explicit, operator-chosen range (Michael 2026-12-18: predictable and proportional, never learned); it stays
// behind the default-off Pedals switch until the in-game hardware check (HW2).
//
// Two seats, one per Pocket controller (controller 2 only when its type nibble says a docked controller, as fx_controls).
// Ports follow MAME 0.289 segas32.cpp INPUT_PORTS_START( orunners ) / multi32_generic (active low):
//   SERVICE12_A (I/O chip 0 port E): bit 0 SERVICE1, bit 1 TEST, bit 2 COIN1 (controller 1 select), bit 4 START1 (controller 1 start)
//   SERVICE12_B (I/O chip 1 port E): bit 0 SERVICE2, bit 1 TEST (Service Mode 2), bit 2 COIN2 (controller 2 select),
//                                    bit 4 START2 (controller 2 start; the OutRunners census: seat B starts from chip 1 bit 4)
//   P1_A / P1_B (chip 0 / chip 1 port A): bit 0 shift up (B), bit 1 shift down (X)
//   P2_A / P2_B (chip 0 / chip 1 port B): bit 0 DJ / music (Y), bit 1 << (L), bit 2 >> (R)
//   A/D (MSM6253, MAME m_analog_ports[bank * 4 + channel] = ANALOG1..8): adc[0] seat A wheel, adc[1] seat A accelerator, adc[2] seat
//   A brake, adc[3] seat B wheel, adc[6] seat B accelerator, adc[7] seat B brake; channels 4 / 5 are not wired in MAME orunners (0x80).
// Per seat (lib/m32 step 4a):
//   wheel  the docked analog controller's left stick X (type 3, more than DZ = 16 from 0x80; the HW1 rest spread is up to 10), rescaled
//          past the dead zone (e = |x - 0x80| - DZ, 0x80 +- min(127, 6 + e + e/8 + e/16): the 6 cancels upstream's dead zone, so the
//          wheel leaves the centre by 1 at DZ + 1 (continuous), full lock from |x - 0x80|
//          = 118), else the d-pad ramp (left / right move the position RAMP per frame; released returns to centre by 2 x RAMP per frame);
//          then upstream's s32_driving_controls (unchanged: dead zone, at most 0x38 per sample) sampled on the core's channel-0 load
//          (wsamp): the game's own A/D cadence, both seats.
//   accel  A, full press; brake  d-pad down, full press (always: the digital fallback). With the Pedals switch (pd_en, default off)
//          the larger of the button value and the analog trigger ([15:8] right = accelerator, [7:0] left = brake) through a FIXED
//          linear map (Michael 2026-12-18; no history, nothing learned): t <= PREST (0x08) = 0; t >= the full-press point F = FF (full
//          press); between, (t - PREST) x K >> 8 with K = 255 x 256 / (F - PREST) rounded (FF: 264, C0: 355, 80: 544, 40: 1166; at
//          most 253 below F). F from the Pedal range menu (prange, persisted): 0 = C0 (the default, so an unwritten register is C0),
//          1 = FF, 2 = 80, 3 = 40. One shared multiplier, round robin over the four triggers (4 clk_sys per update).
// The operator SERVICE / TEST requests of the fx core menu (fx_opreq) act on seat A's SERVICE / TEST bits.
// Clock crossings (Codex CX4 r1 #1; Michael 2026-12-18: one reusable crossing, Codex CX6): every input is clk_74a, written by the APF
// bridge as a whole word. The multi-bit values cross as COHERENT words through the shared u1_cdc_word (experiments/U1-universal/rtl/
// u1_cdc_word.sv, the same bytes as lib/ana: a clk_74a hold register, a req / ack toggle handshake and a 16-clk_sys settle before the
// capture), one instance per controller slot: seat A {Pedals, Pedal range, type, stick X, triggers} (as lib/ana's ana_io), seat B
// {buttons, type, stick X, triggers}: seat B's buttons count only while its type says docked pad (c2), so they must come from the same
// APF report as the type (Codex CX6 r1 #2: a type 3 -> 4 change could otherwise pair the new report's bits with the old pad type).
// Seat A's buttons do not depend on its type (each bit is used on its own) and keep two flops per bit. q only ever holds a word the
// source register held at one clk_74a edge, so a torn stick (7F -> 80 read as FF or 00: full lock) or a torn type / range can never be
// used; latency under 1 us. rst (rst_r, high whenever !locked_s) is each crossing's rst_dst (Codex CX6 r1 #1): after it the first
// transfer is discarded and q holds RST until the first real capture; valid is not used because RST is the idle input (stick 0x80,
// triggers 0, buttons 0, type 0 = no controller, Pedals off, Pedal range C0).
// Integrator requirement (u1_cdc_word's start-up envelope, lib/ana 3b4c302a): S >= 16 (S < 16 is refused at elaboration) AND
// T_src <= 2 T_dst; here clk_src = clk_74a (74.25 MHz), clk_dst = clk_sys (48.317307 MHz): T_src / T_dst = 0.651. The Screen crossing in
// the top (scr_cdc, same clocks) meets it the same way.
// Driving left / right are mutually exclusive per frame edge (kl / kr): a reversal pressed on both within one
// frame gives one neutral ramp step, as upstream's driving inputs.
// Live A/D: each trigger's mapped value is refreshed every 4 clk_sys (round robin), so a load in that interval reads the value mapped
// before the last change (bounded memory, one value per trigger, never more than 4 clocks + the crossing old); after settling the
// map has no history. The resume guard (hold) masks the buttons held during the pause until each is released. It is BOUNDED (Codex CX6
// r2 #10): it keeps recording held buttons for GUARD clk_sys after hold falls, because a button pressed shortly before the resume can
// reach clk_sys after it (seat B: the xin2 snapshot in flight, at most about two transfer rounds = 2 x ((S + 3) T_dst + 3 T_src), under
// 44 clk_sys; seat A: its two flops, 2-3 clk_sys). GUARD = 64 covers both with margin (the same value as lib/ana). A button that first
// reaches clk_sys during that window is masked until released, like one held through the pause; outputs stay released in the window.
`default_nettype none
module m32_controls #(
    parameter [7:0] RAMP = 8'd12,
    parameter [7:0] DZ = 8'd16,       // stick dead zone about 0x80 (HW1: rest within +-10)
    parameter [7:0] PREST = 8'h08,    // trigger rest threshold: at or below = released
    parameter int   GUARD = 64        // resume guard window after hold falls, clk_sys (Codex CX6 r2 #10)
) (
    input  wire        clk,
    input  wire        clk_74a,   // the source clock of the inputs below (APF bridge / controller registers)
    input  wire        rst,
    input  wire [15:0] key,       // controller 1 (cont1_key[15:0])
    input  wire [31:0] key2,      // controller 2 (cont2_key, type nibble in [31:28])
    input  wire  [3:0] ty1,       // cont1_key[31:28] (clk_74a): controller 1 type
    input  wire  [7:0] lx1, lx2,  // cont1_joy[7:0] / cont2_joy[7:0] (clk_74a): left stick X, 0x80 = centre
    input  wire [15:0] trig1, trig2,   // cont1_trig / cont2_trig (clk_74a): [7:0] left, [15:8] right trigger ([D])
    input  wire        pd_en,     // menu: analog-trigger pedals (clk_74a, quasi-static)
    input  wire  [1:0] prange,    // menu: Pedal range (clk_74a, quasi-static): full press at 0 = C0, 1 = FF, 2 = 80, 3 = 40
    input  wire        vs,        // the core's vertical sync (frame pulse for the d-pad ramp)
    input  wire        wsamp,     // the core's channel-0 load pulse (wheel_load_ch0)
    input  wire        hold,      // pause: inputs released, then held keys masked until released (fx_controls' resume guard)
    input  wire        op_svc, op_test,
    output wire  [7:0] p1a, p2a, p1b, p2b, svc12, svc12_b,
    output wire  [7:0] adc0, adc1, adc2, adc3, adc6, adc7
);
    reg  [15:0] key_m = 16'd0, key_s = 16'd0;
    wire [30:0] xw1;   // seat A word (coherent, clk_sys)
    wire [43:0] xw2;   // seat B word: its buttons travel with its type (Codex CX6 r1 #2)
u1_cdc_word #(.W(31), .RST({1'b0, 2'd0, 4'd0, 8'h80, 16'd0})) xin1 (.clk_src(clk_74a), .d({pd_en, prange, ty1, lx1, trig1}), .clk_dst(clk), .rst_dst(rst), .q(xw1), .valid());
u1_cdc_word #(.W(44), .RST({16'd0, 4'd0, 8'h80, 16'd0})) xin2 (.clk_src(clk_74a), .d({key2[15:0], key2[31:28], lx2, trig2}), .clk_dst(clk), .rst_dst(rst), .q(xw2), .valid());
    wire        pd   = xw1[30];
    wire  [1:0] pr_s = xw1[29:28];
    wire  [3:0] t1_s = xw1[27:24], t2_s = xw2[27:24];
    wire  [7:0] x1_s = xw1[23:16], x2_s = xw2[23:16];
    wire [15:0] r1_t = xw1[15:0],  r2_t = xw2[15:0];
    wire [15:0] k2_s = xw2[43:28];
always @(posedge clk) begin key_m <= key; key_s <= key_m; end
    wire        c2 = t2_s == 4'd2 || t2_s == 4'd3;   // controller 2 is a docked controller
    wire [15:0] r1 = key_s;
    wire [15:0] r2 = c2 ? k2_s[15:0] : 16'd0;
    reg  [15:0] g1 = 16'd0, g2 = 16'd0;   // resume guard
    reg   [6:0] gw = 7'd0;                // guard window: GUARD clk_sys after hold falls
    wire        grec = hold || gw != 7'd0;
always @(posedge clk) begin
    gw <= hold ? 7'(GUARD) : (gw != 7'd0 ? gw - 7'd1 : 7'd0);
    g1 <= grec ? (g1 | r1) : (g1 & r1);
    g2 <= grec ? (g2 | r2) : (g2 & r2);
end
    wire [15:0] q1 = r1 & ~g1 & {16{~grec}}, q2 = r2 & ~g2 & {16{~grec}};
    // Pocket key bits: 0 up, 1 down, 2 left, 3 right, 4 A, 5 B, 6 X, 7 Y, 8 L, 9 R, 14 select, 15 start
    reg vs_d = 1'b0; always @(posedge clk) vs_d <= vs;
    wire frame = vs && !vs_d;
    // ---------------------------------------------------------------------------------------------- per-seat wheel and pedals
    function automatic [7:0] ramp_next(input [7:0] r, input bit kl, input bit kr);
        if (kl)              ramp_next = (r < RAMP) ? 8'h00 : r - RAMP;
        else if (kr)         ramp_next = (r > 8'hFF - RAMP) ? 8'hFF : r + RAMP;
        else if (r > 8'h80)  ramp_next = (r - 8'h80 < {RAMP[6:0], 1'b0}) ? 8'h80 : r - {RAMP[6:0], 1'b0};
        else if (r < 8'h80)  ramp_next = (8'h80 - r < {RAMP[6:0], 1'b0}) ? 8'h80 : r + {RAMP[6:0], 1'b0};
        else                 ramp_next = r;
    endfunction
    reg  [7:0] ramp1 = 8'h80, ramp2 = 8'h80;
    wire kl1 = q1[2] && !q1[3], kr1 = q1[3] && !q1[2], kl2 = q2[2] && !q2[3], kr2 = q2[3] && !q2[2];
always @(posedge clk) begin
    if (rst) begin ramp1 <= 8'h80; ramp2 <= 8'h80; end
    else if (frame && !hold) begin ramp1 <= ramp_next(ramp1, kl1, kr1); ramp2 <= ramp_next(ramp2, kl2, kr2); end
end
    function automatic [7:0] stick_map(input [7:0] x);   // outside the dead zone only
        reg [7:0] d, e; reg [8:0] m;
        d = x[7] ? x - 8'h80 : 8'h80 - x;
        e = d - DZ;
        m = 9'd6 + {1'b0, e} + {4'd0, e[7:3]} + {5'd0, e[7:4]};   // + 6: upstream's own wheel dead zone, so steering starts at DZ + 1
        if (m > 9'd127) m = 9'd127;
        stick_map = x[7] ? 8'h80 + m[7:0] : 8'h80 - m[7:0];
    endfunction
    wire       st1 = t1_s == 4'd3 && (x1_s > 8'h80 + DZ || x1_s < 8'h80 - DZ) && !hold;
    wire       st2 = t2_s == 4'd3 && (x2_s > 8'h80 + DZ || x2_s < 8'h80 - DZ) && !hold;
    wire [7:0] w1 = st1 ? stick_map(x1_s) : ramp1, w2 = st2 ? stick_map(x2_s) : ramp2;   // offset binary, 0x80 = centre
    wire [7:0] d_wheel1, d_accel1, d_brake1, d_wheel2, d_accel2, d_brake2;
    s32_driving_controls drive1 (   // upstream, unchanged: source 0 (left_x, signed), normal sensitivity, no d-pad endpoints
        .clk(clk), .rst(rst), .wheel_sample(wsamp), .capture_wheel(1'b0),
        .left_x(w1 ^ 8'h80), .paddle(8'h80), .spinner(9'd0), .mouse(25'd0), .wheel_source(2'd0), .steering_sensitivity(2'd0),
        .right_y(8'd0), .digital_accel(q1[4]), .digital_brake(q1[1]), .digital_left(1'b0), .digital_right(1'b0),
        .wheel(d_wheel1), .accel(d_accel1), .brake(d_brake1));
    s32_driving_controls drive2 (
        .clk(clk), .rst(rst), .wheel_sample(wsamp), .capture_wheel(1'b0),
        .left_x(w2 ^ 8'h80), .paddle(8'h80), .spinner(9'd0), .mouse(25'd0), .wheel_source(2'd0), .steering_sensitivity(2'd0),
        .right_y(8'd0), .digital_accel(q2[4]), .digital_brake(q2[1]), .digital_left(1'b0), .digital_right(1'b0),
        .wheel(d_wheel2), .accel(d_accel2), .brake(d_brake2));
    // analog triggers, fixed linear map. Channel 0 / 1 = seat A right / left, 2 / 3 = seat B right / left.
    wire  [7:0] pfull = pr_s == 2'd1 ? 8'hFF : pr_s == 2'd2 ? 8'h80 : pr_s == 2'd3 ? 8'h40 : 8'hC0;
    wire [10:0] pk    = pr_s == 2'd1 ? 11'd264 : pr_s == 2'd2 ? 11'd544 : pr_s == 2'd3 ? 11'd1166 : 11'd355;
    reg   [7:0] pv0 = 8'd0, pv1 = 8'd0, pv2 = 8'd0, pv3 = 8'd0;   // mapped values
    reg   [1:0] pch = 2'd0;
    wire  [7:0] tv0 = r1_t[15:8], tv1 = r1_t[7:0], tv2 = r2_t[15:8], tv3 = r2_t[7:0];
    wire  [7:0] tsel = pch == 2'd0 ? tv0 : pch == 2'd1 ? tv1 : pch == 2'd2 ? tv2 : tv3;
    wire  [7:0] toff = tsel - PREST;
    wire [18:0] pprod = toff * pk;
    wire  [7:0] pmap = (tsel <= PREST) ? 8'd0 : (tsel >= pfull) ? 8'hFF : pprod[15:8];
always @(posedge clk) begin
    if (rst) begin pv0 <= 8'd0; pv1 <= 8'd0; pv2 <= 8'd0; pv3 <= 8'd0; pch <= 2'd0; end
    else begin
        case (pch) 2'd0: pv0 <= pmap; 2'd1: pv1 <= pmap; 2'd2: pv2 <= pmap; default: pv3 <= pmap; endcase
        pch <= pch + 2'd1;
    end
end
    // only with the Pedals switch, only for a docked controller (seat B: c2), released while paused
    wire [7:0] ta1 = (pd && !hold) ? pv0 : 8'd0, tb1 = (pd && !hold) ? pv1 : 8'd0;
    wire [7:0] ta2 = (pd && !hold && c2) ? pv2 : 8'd0, tb2 = (pd && !hold && c2) ? pv3 : 8'd0;
assign p1a     = ~{6'd0, q1[6], q1[5]};
assign p1b     = ~{6'd0, q2[6], q2[5]};
assign p2a     = ~{5'd0, q1[9], q1[8], q1[7]};
assign p2b     = ~{5'd0, q2[9], q2[8], q2[7]};
assign svc12   = ~{3'd0, q1[15], 1'b0, q1[14], op_test, op_svc};
assign svc12_b = ~{3'd0, q2[15], 1'b0, q2[14], 2'b00};
assign adc0    = d_wheel1;
assign adc1    = (ta1 > d_accel1) ? ta1 : d_accel1;
assign adc2    = (tb1 > d_brake1) ? tb1 : d_brake1;
assign adc3    = d_wheel2;
assign adc6    = (ta2 > d_accel2) ? ta2 : d_accel2;
assign adc7    = (tb2 > d_brake2) ? tb2 : d_brake2;
endmodule

`default_nettype wire
