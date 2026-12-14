// SPDX-License-Identifier: GPL-3.0-or-later
//
// u1_gun (dev/s32-alien3): Alien3: The Gun's positional guns on the Pocket (descriptor gun_aim + coin_swap; MAME segas32.cpp
// INPUT_PORTS_START(alien3), upstream Arcade-SegaSystem32.sv alien3_p1a / svc12_alien3). Active only when `en`; otherwise every output
// is the idle value the released sets see today (ADC channels 80, ports released) and the core top keeps u1_controls' outputs.
//
// The game reads each gun as an 8-bit X and Y on ADC channels 0-3 (P1 X, P1 Y, P2 X, P2 Y; X 0 = left, Y 0 = top) and draws its own
// sights, so the aim is kept directly in those ADC values (area, fit rel-a3-1: the screen-space adapter s32_lightgun is not needed):
//   * d-pad: relative, one step per frame (rising edge of `vs`): 6 ADC units in X and 8 in Y, about 7 pixels at 320 x 224 as the
//     JTFRAME / s32_lightgun step; saturating at 0 / 255 (X) and 1 / 255 (Y);
//   * left analog stick of a docked analog controller (type 3) outside a dead zone of +-23 around 0x80: absolute (stick deflection =
//     position, ADC = 0x80 + deflection); as in s32_lightgun, any change of the stick value, including back to the centre, is an
//     absolute event and a deflected stick holds the position; the d-pad moves the aim only while neither happens;
//   * a USB mouse on the Dock (openFPGA: the player-4 slot, controller type 5) aims for player 1. Report format as established ON
//     HARDWARE by two shipped openFPGA cores (Mazamars312/Analogue-Amiga KMIO/mouse_math.h "bits[15:8], sign-extended, with bits[7:0]
//     reserved/always zero"; danifunker/MacLC_pocket pocket_hid.v, hardware-corrected 2026-08-16): each relative delta is an 8-bit
//     SIGNED value in cont4_joy[15:8] (X) / cont4_trig[15:8] (Y), the low byte is NOT part of it; a new report is ANY change of the
//     16-bit counter cont4_key[15:0] (no byte order assumed, no +1 assumed); buttons cont4_joy[18:16] {middle, right, left}. (Analogue's
//     kbmouse example reads {v[7:0], v[15:8]}: wrong on hardware, a3t6 hardware report 2026-11-29.) Left button = trigger, right =
//     second button, middle = COIN1 (one fixed pulse per click, v0.3.0 rc2), resume-guarded like the keys (rc2: the menu
//     guard extended by 2 clocks).
//     Reports (v0.3.0, A3M2 r2 #1 option A, Michael 2026-11-30): the APF receiver writes cont4_key, cont4_joy and cont4_trig as
//     separate words paced by the Pocket (words 9 / 10 / 11 of a 12-word poll). The release top uses Analogue's receiver with one
//     ADDITIVE output (experiments/D2-pocket-top/pocket/apf_overlay): cont_poll_done (mpd here) toggles in the clk_74a cycle that
//     writes cont4_trig, i.e. once per COMPLETED poll. A toggle (two-flop synchronised, edge-detected) starts a 16-clock settle; then,
//     if the 16-bit counter differs from the last report taken (a new report; no byte order or +1 assumed), the two stable 8-bit
//     deltas of THAT poll are applied once. So every report is applied with its own X / Y, whatever the gaps between the Pocket's
//     words: an idle poll (same counter, payload kept or zeroed) changes nothing, and a poll the receiver abandons before word 11
//     (timeout, reset) produces no toggle, so its key word alone is never applied; a word-11 write on the same edge as a reset or
//     timeout still toggles, with that completed poll's words (coherent). The next completed poll carries a coherent report. While held the
//     counter is re-based (no movement from the menu is applied after it, A3M r2 #11).
//     First completed poll (Codex V030 r1 #1 / #4): when slot 4 becomes a mouse (type 5), the FIRST completed poll seen with it
//     (outside the menu) only establishes the baseline: its counter becomes the last report taken (its motion is not applied: the
//     counter value before it belonged to the slot's previous device), and its button bits, a fresh mouse joy word of that same
//     poll, are recorded in the guard. Buttons count only after that poll (m_ok), so a button held at connect, through the menu or
//     through any number of receiver timeouts stays masked until it reads released; the previous device's stale joy bits never
//     fire, as nothing is sampled before a completed type-5 poll. No timing bound is assumed. A stationary click after connect
//     works (polls complete every ~882 us whether or not the mouse moves).
//     Speed (Pocket core menu "Mouse speed", mspd): ADC units = deltas x K / 16 with the 4-bit fraction carried to the next report
//     (slow movement is not truncated away): Normal K = 6 (0.375 ADC = 0.47 px per count at 320 px, MiSTer upstream's s32_lightgun
//     dx >>> 1 px = 0.40 ADC; ~680 counts cross the screen), Slow 4, Fast 10, Very fast 16 (1 ADC per count). The ADC values clamp at
//     their limits (excess movement at an edge is not stored, as in upstream);
//   * Y never reads 0x00 (MAME alien3 ANALOG2 / ANALOG4 PORT_MINMAX(0x01, 0xff)).
// Buttons come from u1_controls (q1 / q2: synchronised, resume-guarded, released while held: the same keys and the same guard as the
// other games; player 2 = a docked game controller): P1_A / P2_A bit 0 = trigger (A or Start; upstream's alias), bit 1 = B; SERVICE12
// bit 3 = COIN1 (the serialized pulse of controller 1 Select and the mouse's middle click, rc2), bit 2 = COIN2 (controller 2 Select), bits 7:4 released (bit 4 = MAME's SERVICE2, released as in
// upstream), bits 1:0 = SERVICE / TEST from u1_controls (the operator buttons).
// v0.3.0 rc3 mixed devices (Michael 2026-12-01, option A; reworked after Codex V032 r1): with a USB mouse docked the Dock puts a
// single game controller in slot 1, which rc2 made a second player-1 controller. Core menu "Controller 1 + mouse" (bridge 0x90000008,
// persisted; mxs = 0 Plays P2, the default and the reset value; 1 Shares P1 = rc2). Registers (also u1_controls' inputs), all
// updated together at one clock per completed APF poll (snp: 16 clocks after the overlay's cont_poll_done toggle, when every word of
// that poll has passed the synchronisers), so they always describe ONE poll and change on the same clock as the slot-1 keys
// u1_controls takes at snp (the receiver writes slot 1 at word 0, slot 2 at word 3, slot 4 at word 9: deciding from live words
// would route a word-0 key with the previous poll's slot-2 / slot-4 state, e.g. a controller moved from slot 2 to slot 1 by the
// Dock with Select held would reach player 1 until its old slot read empty):
//   pm    = en (Alien3) && Plays P2, whatever is docked (Codex V032 r2 #3: deciding pm from the mouse let a mouse and a controller
//           with a key held that appear in the same poll expose word 0's key to player 1 live before word 9 showed the mouse):
//           slot 1's keys (u1_controls), type and stick (here) are the ones taken at snp, at most one completed poll later than
//           live (normally ~0.9 ms; longer after a receiver timeout or reset); otherwise (pm = 0: Shares P1, every other game) the
//           live values, exactly rc2;
//   p1off = pm && slot 4 a mouse (type 5) && slot 2 no docked controller (not type 2 / 3): player 1 reads nothing from slot 1
//           (the mouse alone);
//   swap  = p1off && slot 1 a docked controller (type 2 / 3): slot 1's keys are player 2's (u1_controls) and so are its type and
//           stick here (P2 aim, trigger, B, Start, Select = COIN2).
// Mouse + two controllers, or no mouse: p1off = swap = 0 (controller 1 player 1 (with the mouse), controller 2 player 2); mouse
// only: p1off = 1, swap = 0. en = 0 clears all at once. Any change of {p1off, swap} acts on players 1 / 2 like a menu pause in
// u1_controls (keys held across it stay masked until released); gx extends that guard for Alien3: 2 clocks after the menu and after
// a routing change (the key synchronisers' depth), and with pm after the menu and after reset until the snp of the SECOND poll
// completed after them (pw / pwn, Codex V032 r2 #1 / #2: the first one's word 0 may predate the menu's or the reset's end; a key
// pressed during the menu or the reset and first seen in either poll stays masked until released). A stick leaving a player at a change, also while the
// menu is open, does not recentre its aim (rb). COIN1 is then the middle click only (q1 = 0). The mouse path is untouched.
// hold (the Pocket menu is open): the aim does not move and the analog value used is the one before the menu (no recentring event).
// The controller types and stick values come from clk_74a through two-flop synchronisers (quasi-static values).
`default_nettype none
module u1_gun (
    input  wire        clk,               // clk_sys
    input  wire        rst,
    input  wire        en,                // descriptor gun_aim (Alien3)
    input  wire        hold,
    input  wire        vs,                // a frame pulse / level (the core's vertical sync)
    input  wire [15:0] q1, q2,            // u1_controls: guarded keys of players 1 / 2 (active high, 0 while held)
    input  wire  [3:0] ty1, ty2,          // APF cont1_key[31:28] / cont2_key[31:28] (clk_74a): controller types
    input  wire [15:0] joy1, joy2,        // APF cont1_joy[15:0] / cont2_joy[15:0] (clk_74a): left stick {Y, X}
    input  wire  [3:0] ty4,               // APF cont4_key[31:28] (clk_74a): 5 = mouse
    input  wire [15:0] mcnt,              // APF cont4_key[15:0] (clk_74a): the mouse report counter (a change = a new report)
    input  wire  [7:0] mdx, mdy,          // APF cont4_joy[15:8], cont4_trig[15:8] (clk_74a): the 8-bit signed deltas (read only when settled)
    input  wire        mpd,               // overlay io_pad_controller cont_poll_done (clk_74a): toggles once per completed poll
    input  wire        mxs,               // core menu Controller 1 + mouse (bridge 0x90000008, clk_74a): 0 Plays P2 (default), 1 Shares P1
    output reg         pm = 1'b0,         // rc3: slot 1 taken once per completed poll (see above); u1_controls' pm input
    output reg         p1off = 1'b0,      // rc3: player 1 reads nothing from slot 1 (see above); u1_controls' p1off input
    output reg         swap = 1'b0,       // rc3: slot 1 plays player 2 (see above); u1_controls' swap input
    output wire        snp,               // rc3: the clock a completed poll is taken (u1_controls takes slot 1's keys)
    output wire        gx,                // rc3: the players 1 / 2 guard extension (u1_controls' hx)
    input  wire  [1:0] mspd,              // core menu Mouse speed (bridge 0x90000004, clk_74a): 0 Normal, 1 Slow, 2 Fast, 3 Very fast
    input  wire  [2:0] mbtn,              // APF cont4_joy[18:16] (clk_74a): {middle, right, left}
    input  wire  [1:0] svc_test,          // u1_controls' SERVICE12 bits 1:0 (active low)
    output wire  [7:0] adc0, adc1, adc2, adc3,
    output wire  [7:0] p1a, p2a, svc12,
    // SNA (input/sn-analog, 2026-12-06): the Dock mouse as SegaSonic's player-1 trackball (std profile). ten enables the mouse report
    // decoder above ALONE (slot-4 type check, completed-poll settle, baseline, report take, button guard): every gun, routing and coin
    // output still requires en. ten = 0 (a3, rel, every non-trackball game) leaves the module exactly as before.
    input  wire        ten,               // SNA: trackball mouse enable (descriptor trackball profile)
    output wire        mtk,               // SNA: a new report taken (one clk_sys clock; = m_take)
    output wire signed [8:0] mux, muy,    // SNA: that report's deltas, -128..+127 counts (X right +, Y down +, as the aim)
    output wire  [2:0] mbq,               // SNA: the guarded buttons {middle, right, left}
    output wire        mco                // SNA2: player 1's coin from the trackball mouse's middle button (the COIN1 pulse below)
);
    reg  [3:0] t1_m = 4'd0, t1_s = 4'd0, t2_m = 4'd0, t2_s = 4'd0;
    reg [15:0] j1_m = 16'h0, j1_s = 16'h0, j2_m = 16'h0, j2_s = 16'h0;
    reg  [3:0] t4_m = 4'd0, t4_s = 4'd0; reg [15:0] mc_m = 16'd0, mc_s = 16'd0, mc_l = 16'd0; reg [2:0] mb_m = 3'd0, mb_s = 3'd0, mb_g = 3'd0;
    reg  [1:0] sp_m = 2'd0, sp_s = 2'd0;
    reg        mx_m = 1'b0, mx_s = 1'b0; reg [1:0] sw_q = 2'b00;   // rc3
    reg  [4:0] p_set = 5'd0; reg [3:0] st1 = 4'd0; reg [15:0] sj1 = 16'h0; reg snp_q = 1'b0, pw = 1'b0, rb = 1'b0; reg [1:0] cz = 2'b00, pwn = 2'b00;   // rc3
    reg  [2:0] pd_r = 3'd0;     // cont_poll_done: two-flop synchroniser + the previous value (edge = a completed poll)
    reg  [4:0] m_set = 5'd0;    // settle after a completed poll (16 clk_sys: the synchronised payload words are stable)
    reg        m_ok = 1'b0;     // the first completed type-5 poll has been seen (baseline set, buttons sampled; see above)
    reg  [7:0] dx_m = 8'd0, dx_s = 8'd0, dx_q = 8'd0, dy_m = 8'd0, dy_s = 8'd0, dy_q = 8'd0;   // 8-bit deltas: sync, last
    reg  [3:0] rx = 4'd0, ry = 4'd0;   // speed scaling: the carried fraction (1/16 ADC units)
    reg  [2:0] d_st = 3'd0;
    always @(posedge clk) begin
        t1_m <= ty1; t1_s <= t1_m; t2_m <= ty2; t2_s <= t2_m;
        j1_m <= joy1; j1_s <= j1_m; j2_m <= joy2; j2_s <= j2_m;
        t4_m <= ty4; t4_s <= t4_m; mc_m <= mcnt; mc_s <= mc_m; mb_m <= mbtn; mb_s <= mb_m; sp_m <= mspd; sp_s <= sp_m; mx_m <= mxs; mx_s <= mx_m;
    end
    wire       mouse = (en || ten) && t4_s == 4'd5;   // SNA: or the trackball mouse alone
    function automatic [7:0] addc(input [7:0] v, input signed [9:0] d, input [7:0] lo);   // v + d within [lo, 255]
        reg signed [10:0] r; begin r = $signed({3'b000, v}) + d;
            addc = (r > 11'sd255) ? 8'd255 : (r < $signed({3'b000, lo})) ? lo : r[7:0]; end
    endfunction
    always @(posedge clk) pd_r <= {pd_r[1:0], mpd};
    wire       pd_e = pd_r[2] != pd_r[1];
    // rc3: one clock per completed poll (any slot-4 type), its words settled; the routing and slot 1's type / stick taken there
    always @(posedge clk) if (!en) p_set <= 5'd0; else if (pd_e) p_set <= 5'd16; else if (p_set != 5'd0) p_set <= p_set - 5'd1;
    assign     snp = en && p_set == 5'd1;
    wire       pm_c = !mx_s;                                                        // Codex V032 r2 #3: Plays P2, any devices
    wire       p1off_c = pm_c && t4_s == 4'd5 && !(t2_s == 4'd2 || t2_s == 4'd3);
    wire       sw_c = p1off_c && (t1_s == 4'd2 || t1_s == 4'd3);
    always @(posedge clk)
        if (!en) begin pm <= 1'b0; p1off <= 1'b0; swap <= 1'b0; end
        else if (snp) begin pm <= pm_c; p1off <= p1off_c; swap <= sw_c; st1 <= t1_s; sj1 <= j1_s; end
    always @(posedge clk) sw_q <= {p1off, swap};
    wire       sw_chg = {p1off, swap} != sw_q;   // the clock a routing change takes effect
    wire [3:0] tq1 = pm ? st1 : t1_s;  wire [15:0] jy1 = pm ? sj1 : j1_s;   // slot 1 as taken (pm) or live
    wire [3:0] t1e = p1off ? 4'd0 : tq1, t2e = swap ? tq1 : t2_s;   // the player-1 / player-2 controller's type and stick
    wire [15:0] j2e = swap ? jy1 : j2_s;
    always @(posedge clk) begin   // the 8-bit deltas through two flops, then a stability filter (8 clocks without change)
        dx_m <= mdx; dx_s <= dx_m; dy_m <= mdy; dy_s <= dy_m;
        if (dx_s != dx_q || dy_s != dy_q) begin dx_q <= dx_s; dy_q <= dy_s; d_st <= 3'd7; end
        else if (d_st != 3'd0) d_st <= d_st - 3'd1;
    end
    wire       d_ok = d_st == 3'd0;
    // a report: a completed poll whose counter differs from the last report taken; its stable deltas applied once
    wire       m_new  = mc_s != mc_l;
    wire       m_set1 = mouse && !hold && m_set == 5'd1 && d_ok;                         // the settle point of a completed poll
    wire       m_take = m_set1 && m_ok && m_new;                                            // a new report (not the baseline poll)
    always @(posedge clk) begin
        if (hold || !mouse) begin mc_l <= mc_s; m_set <= 5'd0; end
        else if (pd_e) m_set <= 5'd16;
        else if (m_set1) begin mc_l <= mc_s; m_set <= 5'd0; end                            // taken, the baseline, or an idle poll
        else if (m_set > 5'd1) m_set <= m_set - 5'd1;                                      // waits at 1 until the deltas are stable
        if (!mouse) m_ok <= 1'b0; else if (m_set1) m_ok <= 1'b1;
    end
    wire signed [8:0] ux = $signed({dx_q[7], dx_q}), uy = $signed({dy_q[7], dy_q});   // this report's movement, -128..+127 counts
    function automatic signed [13:0] kmul(input signed [8:0] u, input [1:0] sp);   // u x K, K = 6 / 4 / 10 / 16 (shifts and adds)
        reg signed [13:0] w; begin w = {{5{u[8]}}, u};
            case (sp) 2'd1: kmul = w <<< 2; 2'd2: kmul = (w <<< 3) + (w <<< 1); 2'd3: kmul = w <<< 4; default: kmul = (w <<< 2) + (w <<< 1); endcase end
    endfunction
    wire signed [13:0] sx = kmul(ux, sp_s) + $signed({10'd0, rx}), sy = kmul(uy, sp_s) + $signed({10'd0, ry});   // + the carried fraction
    wire signed [9:0]  cx = sx[13:4], cy = sy[13:4];                                     // whole ADC units (floor), -256..+255
    always @(posedge clk) if (!mouse) begin rx <= 4'd0; ry <= 4'd0; end else if (m_take) begin rx <= sx[3:0]; ry <= sy[3:0]; end
    // mouse buttons {middle, right, left}: masked while held; a button seen pressed while the menu is open, or in or before the first
    // completed type-5 poll (m_ok, Codex V030 r1 #1), stays masked until it reads released
    // rc2 (Codex V031 r1 #3): the guard treats the menu as lasting 2 clocks longer (hold_e), the depth of the button / key
    // synchronisers, so a press whose raw bit entered the synchroniser while held is also masked until released
    reg  [1:0] hz = 2'd0, rz = 2'd0;   // hold / rst history
    always @(posedge clk) begin hz <= {hz[0], hold}; rz <= {rz[0], rst}; end
    wire       hold_e = hold || hz != 2'd0;
    // rc3: the players 1 / 2 guard extension (see above); rb: a routing change while held, so the first clock after the menu is
    // not a recentring event either
    always @(posedge clk) begin
        snp_q <= snp; cz <= {cz[0], sw_chg};
        // Codex V032 r2 #1 / #2: set by the menu AND by reset; cleared only after the snp of the SECOND poll completed after
        // them (its word 0 written after the first one's word 11, so after the menu / reset: a press made in the menu after a
        // poll's word 0 cannot appear fresh in the next poll)
        if (!en || hold || rst) pwn <= 2'd2; else if (pd_e && pwn != 2'd0) pwn <= pwn - 2'd1;
        pw <= !en ? 1'b0 : (hold || rst) ? 1'b1 : (snp_q && pwn == 2'd0) ? 1'b0 : pw;
        rb <= en && hold && (rb || sw_chg);
    end
    assign     gx = en && (hz != 2'd0 || cz != 2'd0 || (pm && pw));
    wire [2:0] mb_r = mouse ? mb_s : 3'b000;                                           // raw (the guard sees buttons held in the menu)
    always @(posedge clk) mb_g <= (hold_e || !m_ok) ? (mb_g | mb_r) : (mb_g & mb_r);
    wire [2:0] mb_q = mb_r & {3{m_ok}} & ~mb_g & {3{!hold_e}};
    // stick axis: signed around 0x80, dead zone +-23 (0 = centre)
    function automatic [7:0] stick(input [7:0] u, input bit ok);
        reg signed [8:0] c; begin c = $signed({1'b0, u}) - 9'sd128;
            stick = (!ok || (c > -9'sd24 && c < 9'sd24)) ? 8'd0 : c[7:0]; end
    endfunction
    wire [15:0] a1_l = {stick(jy1[15:8], en && t1e == 4'd3), stick(jy1[7:0], en && t1e == 4'd3)};
    wire [15:0] a2_l = {stick(j2e[15:8], en && t2e == 4'd3), stick(j2e[7:0], en && t2e == 4'd3)};
    reg vs_d = 1'b0;
    always @(posedge clk) vs_d <= vs;
    wire frame = vs && !vs_d;   // while held, q1 / q2 are 0 (u1_controls), so the d-pad cannot move the aim
    // saturating step: + n when inc, - n when dec (not both), within [lo, 255]
    function automatic [7:0] step(input [7:0] v, input bit inc, input bit dec, input [7:0] n, input [7:0] lo);
        begin
            if (inc && !dec) step = (v > 8'd255 - n) ? 8'd255 : v + n;
            else if (dec && !inc) step = (v < lo + n) ? lo : v - n;
            else step = v;
        end
    endfunction
    reg  [7:0] x1 = 8'h80, y1 = 8'h80, x2 = 8'h80, y2 = 8'h80;
    reg [15:0] a1_d = 16'h0, a2_d = 16'h0;          // the analog value last applied (kept through hold)
    wire [15:0] a1 = hold ? a1_d : a1_l, a2 = hold ? a2_d : a2_l;
    // an absolute stick event; rc3: a stick that leaves a player at a routing change (also one made while held: rb) is not a
    // recentring event (a deflected stick that arrives is, as any deflected stick)
    wire sup = sw_chg || rb;
    wire ev1 = ((a1 != a1_d) && !sup) || (|a1), ev2 = ((a2 != a2_d) && !sup) || (|a2);
    wire [7:0] ay1 = a1[15:8] + 8'h80, ay2 = a2[15:8] + 8'h80;
    // key layout (APF): 0 up, 1 down, 2 left, 3 right, 4 A, 5 B, 14 Select, 15 Start
    always @(posedge clk) begin
        if (rst || !en) begin
            x1 <= 8'h80; y1 <= 8'h80; x2 <= 8'h80; y2 <= 8'h80; a1_d <= 16'h0; a2_d <= 16'h0;
        end else begin
            a1_d <= a1; a2_d <= a2;
            if (ev1) begin x1 <= a1[7:0] + 8'h80; y1 <= (ay1 == 8'h00) ? 8'h01 : ay1; end
            else if (m_take) begin x1 <= addc(x1, cx, 8'd0); y1 <= addc(y1, cy, 8'd1); end
            else if (frame) begin x1 <= step(x1, q1[3], q1[2], 8'd6, 8'd0); y1 <= step(y1, q1[1], q1[0], 8'd8, 8'd1); end
            if (ev2) begin x2 <= a2[7:0] + 8'h80; y2 <= (ay2 == 8'h00) ? 8'h01 : ay2; end
            else if (frame) begin x2 <= step(x2, q2[3], q2[2], 8'd6, 8'd0); y2 <= step(y2, q2[1], q2[0], 8'd8, 8'd1); end
        end
    end
    assign adc0 = en ? x1 : 8'h80; assign adc1 = en ? y1 : 8'h80;
    assign adc2 = en ? x2 : 8'h80; assign adc3 = en ? y2 : 8'h80;
    // v0.3.0 rc2 COIN1 (Michael 2026-12-01; Codex V031 r1): ONE coin serializer for player 1's two coin inputs, the mouse's middle
    // button (guarded mb_q[2]) and controller 1 Select (u1_controls' guarded q1[14]). Every press of either (a rising edge, either
    // source, both on one clock = two) is one event; each event becomes ONE pulse of a fixed shape, whatever the press length: high
    // until the 3rd frame edge (2 to 3 frames: a sub-frame click is seen by the game's frame poll; a held button gives one pulse),
    // then low for 3 whole frames (Alien3 counts a coin on its release; batch a3-v031-p: 1-frame presses and 3 / 3 double presses
    // each counted). So overlapping inputs never merge into one coin. Capacity: one pulse in service plus 7 waiting (clamped after the
    // add and the start); at most 10 coins per second are delivered (6 frames each), and an event beyond 7 waiting is dropped.
    // No event is taken while the menu is open or reset is asserted, nor for 2 clocks after either (the synchroniser depth): the
    // edge registers keep following their inputs, so a press first seen then stays ignored until released. A forced clear of a
    // button (menu, disconnect, type change) is a falling edge and gives nothing. The edge registers are never reset (a button held
    // through a reset does not re-arm). The pulse is frozen while held (the CPU is paused: no coin lost or split by the menu);
    // rst / en = 0 clear the pulse and the queue. COIN2 (controller 2 Select) is unchanged (direct).
    reg        mc_p = 1'b0, sc_p = 1'b0, c_hi = 1'b0;
    reg  [1:0] c_t = 2'd0;    // frames left in the high phase / the gap
    reg  [2:0] c_pd = 3'd0;   // events waiting
    wire       c_blk = hold_e || rst || rz != 2'd0;
    // SNA2 (2026-12-07, Michael: middle click = coin, as Alien3): with ten alone the same serializer runs on the middle button
    // only (controller 1 Select keeps its own direct coin line in u1_controls, so it never enters here: ev_g needs en); the pulse
    // leaves on mco, never on the gun's svc12. ten = 0: cr = en, the logic exactly as before.
    wire       cr   = en || ten;
    wire       ev_m = mb_q[2] && !mc_p && !c_blk, ev_s = q1[14] && !sc_p && !c_blk;
    wire       ev_g = en && ev_s;   // SNA2: Select enters only with en
    wire       c_go = !c_hi && c_t == 2'd0 && c_pd != 3'd0 && !hold;
    wire [3:0] c_q  = {1'b0, c_pd} + {3'd0, ev_m} + {3'd0, ev_g} - {3'd0, c_go};   // SNA2: was c_n (ev_s)
    always @(posedge clk) begin
        mc_p <= mb_q[2]; sc_p <= q1[14];
        if (rst || !cr) begin c_hi <= 1'b0; c_t <= 2'd0; c_pd <= 3'd0; end
        else begin
            c_pd <= (c_q > 4'd7) ? 3'd7 : c_q[2:0];
            if (frame && !hold && c_t != 2'd0) begin
                if (c_hi && c_t == 2'd1) begin c_hi <= 1'b0; c_t <= 2'd3; end else c_t <= c_t - 2'd1;
            end
            if (c_go) begin c_hi <= 1'b1; c_t <= 2'd3; end
        end
    end
    wire trig1 = en && (q1[4] || q1[15] || mb_q[0]), b2_1 = en && (q1[5] || mb_q[1]), coin1 = en && c_hi;
    wire trig2 = en && (q2[4] || q2[15]), b2_2 = en && q2[5], coin2 = en && q2[14];
    assign p1a   = {6'h3f, ~b2_1, ~trig1};
    assign p2a   = {6'h3f, ~b2_2, ~trig2};
    assign svc12 = {4'hF, ~coin1, ~coin2, svc_test};
    assign mtk = m_take; assign mux = ux; assign muy = uy; assign mbq = mb_q;   // SNA
    assign mco = ten && c_hi;   // SNA2
endmodule
`default_nettype wire
