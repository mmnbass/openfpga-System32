// SPDX-License-Identifier: GPL-3.0-or-later
//
// ana_io (lib/ana, v0.5.0 analog family; profile `ana` only): the game-facing inputs of the four analog boards in scope
// (experiments/ANA-profile/README.md): Jurassic Park (gun board), Rad Mobile, Rad Rally and Slip Stream (driving cabinets).
// Layouts from MAME 0.289 segas32.cpp INPUT_PORTS (jpark, radm, radr, slipstrm) and the pinned upstream top
// (references/s32/Arcade-SegaSystem32.sv: jpark_p1a, radm_p1a, gear_toggle_p1a, the adc_ch assignments); the wheel / pedal
// conversion is upstream's s32_driving_controls (references/s32/rtl/io, adapted there from meathax/s32multi; compiled unchanged),
// and the gun ADC gain is upstream's s32_jpark_gun_gain (unchanged).
//
//   gun (Jurassic Park, descriptor gun_aim):   P1_A / P2_A bit 0 = that player's trigger (u1_gun_ana: A or the mouse's left
//       button; Start is NOT a trigger alias here, as upstream), bits 7:1 released (MAME jpark: unused); SERVICE12 = u1_controls'
//       (coins, starts, operator buttons) with the mouse's middle button as an extra COIN1 (u1_gun_ana's serializer, bit 3 of its
//       Alien3 layout) and, INT-E (v0.5.0, mouse-only play), the mouse's right button as an extra START1 (bit 4: u1_gun_ana's
//       second serializer, GUN_ANA_START in prof_derive.py; World wiring START1 = SERVICE12 bit 4); ADC 0-3 = u1_gun_ana's aim
//       through s32_jpark_gun_gain (half span about 0x80, upstream's calibration).
//       PORT C (JP drive board, the piston driver): bits 3:0 = ~(G[7:4] & G[3:0]) of the I/O chip's port G output, bits 7:4
//       released. This is the board's answer to the main board's handshake as the game checks it (MAIN BD / DRIVE BD test,
//       150 consecutive answers): established in headless MAME 2026-12-18 with the ROM UNPATCHED (MAME and upstream patch the
//       check out instead), README "Drive board". The user's ROM is never modified.
//   driving (drv):   ADC 0 = wheel, 1 = accelerator, 2 = brake (s32_driving_controls: wheel slewed by at most 0x38 per channel-0
//       load, Rad Mobile's acceptance window), ADC 3 = FF; P2_A released (MAME: unused); SERVICE12 START2 released.
//       Wheel source (HW2 controls, Michael 2026-12-18, the same design as lib/m32's m32_controls): the docked analog controller's
//       left stick X (type 3 only: type 2 pads read 7F7F7F7F [H] and use the d-pad; more than DZ = 16 from 0x80, the HW1 rest spread
//       being up to 10 [H]), rescaled past the dead zone (e = |x - 0x80| - DZ, 0x80 +- min(127, 6 + e + e/8 + e/16): the 6 cancels
//       upstream's own wheel dead zone, so steering leaves the centre at DZ + 1; the map saturates (127) at |x - 0x80| = 119, 126 at 118;
//       full lock is the game's own steering clamp, CX5 #7), else the d-pad
//       ramp (left / right move the position RAMP per frame, released returns to centre by 2 x RAMP per frame). Paused: the ramp.
//       Pedals: A = accelerator, B = brake, full press (always: the digital fallback). With the menu switch pd_en (Pedals, default
//       off) the larger of the button value and the analog trigger (cont1_trig [15:8] right = accelerator, [7:0] left = brake;
//       HW1: triggers reached at most 4B / 41 / 36 / 30 / 1C / B9 / 45, never FF [H]) through a FIXED linear map (no history,
//       nothing learned): t <= PREST (0x08) = 0; t >= the full-press point F = FF; between, (t - PREST) x K >> 8 with
//       K = 255 x 256 / (F - PREST) rounded (FF: 264, C0: 355, 80: 544, 40: 1166). F from the Pedal range menu (prange, bridge
//       0x90000018, persisted per instance): 0 = C0 (the default, so an unwritten register is C0), 1 = FF, 2 = 80, 3 = 40. One
//       multiplier, alternating between the two triggers (2 clk_sys per update). Released while paused.
//       P1_A: Rad Mobile (dprof 1): bit 1 Light = X, bit 2 Wiper = Y, others released; Rad Rally / Slip Stream (gear): bit 0 =
//       the Gear Change toggle (X press toggles; MAME PORT_TOGGLE), others released.
//   neither (any other configuration of the profile cannot reach the core: the scope refuses it): the u1_controls ports, ADC 80.
`default_nettype none
module ana_io #(
    parameter [7:0] RAMP = 8'd12,
    parameter [7:0] DZ = 8'd16,        // stick dead zone about 0x80 (HW1: rest within +-10)
    parameter [7:0] PREST = 8'h08      // trigger rest threshold: at or below = released
) (
    input  wire        clk,            // clk_sys
    input  wire        clk_74a,        // the APF bridge clock: the source domain of pd_en, prange, ty1, lx1, trig1
    input  wire        rst,
    input  wire        hold,           // pause (Pocket menu): the ramp stands still
    input  wire        vs,             // a frame pulse / level (the core's vertical sync)
    input  wire        gun,            // descriptor gun_aim (Jurassic Park in this profile)
    input  wire        drv,            // descriptor analog_profile = ANALOG_DRIVING
    input  wire  [1:0] dprof,          // descriptor digital_profile (1 = Rad Mobile)
    input  wire        gear_en,        // descriptor gear_toggle (Rad Rally, Slip Stream)
    input  wire        pd_en,          // menu: analog-trigger pedals (clk_74a, quasi-static; synchronised here)
    input  wire  [1:0] prange,         // menu: Pedal range (clk_74a, quasi-static): full press at 0 = C0, 1 = FF, 2 = 80, 3 = 40
    input  wire [15:0] q1,             // u1_controls' guarded keys of player 1 (APF layout: 0 up 1 down 2 left 3 right 4 A 5 B 6 X 7 Y)
    input  wire  [3:0] ty1,            // cont1_key[31:28] (clk_74a): controller type
    input  wire  [7:0] lx1,            // cont1_joy[7:0] (clk_74a): left stick X, 0x80 = centre
    input  wire [15:0] trig1,          // cont1_trig (clk_74a): [7:0] left, [15:8] right trigger ([D])
    input  wire        wsamp,          // the core's channel-0 load pulse (wheel_load_ch0)
    input  wire  [7:0] pg,             // the I/O chip's port G output (JP drive board)
    input  wire  [7:0] g_p1a, g_p2a, g_svc12,   // u1_controls
    input  wire  [7:0] gn_p1a, gn_p2a, gn_svc12, // u1_gun_ana
    input  wire  [7:0] gn_adc0, gn_adc1, gn_adc2, gn_adc3,
    output wire  [7:0] p1a, p2a, svc12, portc,
    output wire  [7:0] adc0, adc1, adc2, adc3
);
    // ---------------------------------------------------------------------------------------- synchronisers (clk_74a -> clk_sys)
    // The clk_74a inputs (menu switch Pedals, Pedal range, controller 1's type, stick X and triggers) reach clk_sys as ONE coherent word
    // through u1_cdc_word (Michael 2026-12-18: one reusable crossing; Codex CX4 #1): a per-bit synchroniser could tear a stick step
    // 7F -> 80 into 00 / FF (map saturation), a trigger step into an unrelated value, or a Pedal range change 0 <-> 3 into 1 / 2, for a sample.
    // One instance for the whole controller-slot word: each field is coherent, and the fields are mutually consistent at one clk_74a edge.
    wire [30:0] xw;
    u1_cdc_word #(.W(31), .RST({1'b0, 2'd0, 4'd0, 8'h80, 16'd0})) xin (.clk_src(clk_74a), .d({pd_en, prange, ty1, lx1, trig1}), .clk_dst(clk), .rst_dst(rst), .q(xw), .valid());   // rst: rst_r, high whenever !locked_s (CX6 #1)
    wire       pd   = xw[30];
    wire [1:0] pr_s = xw[29:28];
    wire [3:0] ty_s = xw[27:24];
    wire [7:0] lx_s = xw[23:16];
    wire [15:0] tr_s = xw[15:0];
    reg vs_d = 1'b0; always @(posedge clk) vs_d <= vs;
    wire frame = vs && !vs_d;
    // ---------------------------------------------------------------------------------------- wheel source
    reg  [7:0] ramp = 8'h80;
    wire       kl = q1[2] && !q1[3], kr = q1[3] && !q1[2];
    always @(posedge clk) begin
        if (rst || !drv) ramp <= 8'h80;
        else if (frame && !hold) begin
            if (kl)      ramp <= (ramp < RAMP) ? 8'h00 : ramp - RAMP;
            else if (kr) ramp <= (ramp > 8'hFF - RAMP) ? 8'hFF : ramp + RAMP;
            else if (ramp > 8'h80) ramp <= (ramp - 8'h80 < {RAMP[6:0], 1'b0}) ? 8'h80 : ramp - {RAMP[6:0], 1'b0};
            else if (ramp < 8'h80) ramp <= (8'h80 - ramp < {RAMP[6:0], 1'b0}) ? 8'h80 : ramp + {RAMP[6:0], 1'b0};
        end
    end
    function automatic [7:0] stick_map(input [7:0] x);   // outside the dead zone only (m32_controls' map)
        reg [7:0] d, e; reg [8:0] m;
        d = x[7] ? x - 8'h80 : 8'h80 - x;
        e = d - DZ;
        m = 9'd6 + {1'b0, e} + {4'd0, e[7:3]} + {5'd0, e[7:4]};   // + 6: upstream's own wheel dead zone, so steering starts at DZ + 1
        if (m > 9'd127) m = 9'd127;
        stick_map = x[7] ? 8'h80 + m[7:0] : 8'h80 - m[7:0];
    endfunction
    wire       stick_on = ty_s == 4'd3 && (lx_s > 8'h80 + DZ || lx_s < 8'h80 - DZ) && !hold;
    wire [7:0] wsrc = stick_on ? stick_map(lx_s) : ramp;   // offset binary, 0x80 = centre
    wire [7:0] d_wheel, d_accel, d_brake;
    s32_driving_controls drive (   // upstream, unchanged: source 0 (left_x, signed), normal sensitivity, no d-pad endpoints
        .clk(clk), .rst(rst || !drv), .wheel_sample(wsamp), .capture_wheel(1'b0),
        .left_x(wsrc ^ 8'h80), .paddle(8'h80), .spinner(9'd0), .mouse(25'd0), .wheel_source(2'd0), .steering_sensitivity(2'd0),
        .right_y(8'd0), .digital_accel(q1[4]), .digital_brake(q1[5]), .digital_left(1'b0), .digital_right(1'b0),
        .wheel(d_wheel), .accel(d_accel), .brake(d_brake));
    // analog triggers, fixed linear map (m32_controls' map; one multiplier: channel 0 = right / accelerator, 1 = left / brake)
    wire  [7:0] pfull = pr_s == 2'd1 ? 8'hFF : pr_s == 2'd2 ? 8'h80 : pr_s == 2'd3 ? 8'h40 : 8'hC0;
    wire [10:0] pk    = pr_s == 2'd1 ? 11'd264 : pr_s == 2'd2 ? 11'd544 : pr_s == 2'd3 ? 11'd1166 : 11'd355;
    reg   [7:0] pv0 = 8'd0, pv1 = 8'd0; reg pch = 1'b0;
    wire  [7:0] tsel = pch ? tr_s[7:0] : tr_s[15:8];
    wire  [7:0] toff = tsel - PREST;
    wire [18:0] pprod = toff * pk;
    wire  [7:0] pmap = (tsel <= PREST) ? 8'd0 : (tsel >= pfull) ? 8'hFF : pprod[15:8];
    always @(posedge clk) begin
        if (rst) begin pv0 <= 8'd0; pv1 <= 8'd0; pch <= 1'b0; end
        else begin if (pch) pv1 <= pmap; else pv0 <= pmap; pch <= ~pch; end
    end
    wire [7:0] ta = (pd && !hold) ? pv0 : 8'd0, tb = (pd && !hold) ? pv1 : 8'd0;
    wire [7:0] accel = (ta > d_accel) ? ta : d_accel;
    wire [7:0] brake = (tb > d_brake) ? tb : d_brake;
    // ---------------------------------------------------------------------------------------- gear toggle (X)
    reg        gear = 1'b0, gx_d = 1'b0;
    always @(posedge clk) begin
        gx_d <= q1[6];
        if (rst || !gear_en) gear <= 1'b0; else if (q1[6] && !gx_d) gear <= ~gear;
    end
    // ---------------------------------------------------------------------------------------- JP gun gain (upstream, unchanged)
    wire [7:0] j0, j1, j2, j3;
    s32_jpark_gun_gain gain (.enable(1'b1), .p1_x_in(gn_adc0), .p1_y_in(gn_adc1), .p2_x_in(gn_adc2), .p2_y_in(gn_adc3),
        .p1_x_out(j0), .p1_y_out(j1), .p2_x_out(j2), .p2_y_out(j3));
    // ---------------------------------------------------------------------------------------- ports
    wire       radm = drv && dprof == 2'd1;
    assign p1a   = gun ? {7'h7f, gn_p1a[0]}
                 : radm ? {5'h1f, ~q1[7], ~q1[6], 1'b1}
                 : (drv && gear_en) ? {7'h7f, ~gear}
                 : drv ? 8'hff : g_p1a;
    assign p2a   = gun ? {7'h7f, gn_p2a[0]} : drv ? 8'hff : g_p2a;
    // JP-COIN (fix/jp-coin-swap, 2026-12-22): Jurassic Park's coin chutes are SWAPPED on SERVICE12: player 1's coin (u1_controls'
    // bit 2 plus the mouse's middle-button COIN1) goes to bit 3, player 2's coin to bit 2; starts (bits 4 / 5), triggers and the
    // driving branch are unchanged. Evidence (work RAM, INDIVIDUAL chute, EEPROM 0x19 = 01; identical in this core and in headless
    // MAME 0.289 with system32_generic's unswapped port map): a coin on bit 2 credits SEAT 2 (0x20F1E2 = 1) and only player 2's
    // Start then starts (active mask 0x20F00A = 2); a coin on bit 3 credits seat 1 (0x20F1E0 = 1) and player 1's Start starts it.
    // So the game's seat-1 chute is bit 3 [I: not observed on a cabinet]. Same convention as Alien3, where MAME and this core
    // already swap (segas32.cpp INPUT_PORTS alien3: 0x04 = COIN2, 0x08 = COIN1; rtl/u1_gun.sv svc12). Under COMMON the credits pool,
    // so the swap changes nothing after the coin frame (V050-INT-A 9.x).
    wire [7:0] gsv   = g_svc12 & {3'h7, gn_svc12[4], 1'b1, gn_svc12[3], 2'b11};   // u1_controls' ports + the mouse COIN1 / START1 (INT-E)
    assign svc12 = gun ? {gsv[7:4], gsv[2], gsv[3], gsv[1:0]} : drv ? (g_svc12 | 8'h20) : g_svc12;   // gun: coins swapped (JP-COIN)
    assign portc = gun ? {4'hF, ~(pg[7:4] & pg[3:0])} : 8'hff;
    assign adc0  = gun ? j0 : drv ? d_wheel : 8'h80;
    assign adc1  = gun ? j1 : drv ? accel   : 8'h80;
    assign adc2  = gun ? j2 : drv ? brake   : 8'h80;
    assign adc3  = gun ? j3 : drv ? 8'hff   : 8'h80;
endmodule
`default_nettype wire
