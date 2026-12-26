// SPDX-License-Identifier: GPL-3.0-or-later
//
// fx_controls (PROF fx, lib/fx): the player inputs of the fx build profile (two-player digital boards with up to six buttons, some of
// them on the i8255 expansion ports). Compiled ONLY by the fx profile (gen_d2.py --rel-profile fx); the published profiles keep
// u1_controls (in their tops) and never see this file.
//
// Keys as u1_controls (Pocket contN_key, APF, clk_74a, active HIGH: 0 up, 1 down, 2 left, 3 right, 4 A, 5 B, 6 X, 7 Y, 8 L, 9 R,
// 14 select, 15 start), two-flop synchronised into clk. Controller 1 = player 1 (always counted, as u1_controls); controller 2 =
// player 2 only while its type field (key2[31:28]) is 2 or 3 (docked game controller; u1_controls' PT rule).
// Game buttons 1..6 = A B X Y L R, in the game's own order. Ports are active LOW and follow MAME 0.289 (segas32.cpp INPUT_PORTS):
//   profile 1 (system32_generic: svf / svs / jleague, holo, dbzvrvs)
//     P1_A / P2_A: b0 button 1, b1 button 2, b2 button 3, b3 released, b4 down, b5 up, b6 right, b7 left
//     Holosseum (MAME holo: PORT_MODIFY P1_A / P2_A, bits 2-3 IPT_UNUSED) has two buttons: two_btn keeps b2 released. The top drives
//     two_btn from the validated flip_y: in the fx scope (u1_board_cfg_fx, exact descriptors) flip_y is set for Holosseum only, so no
//     new configuration bit is needed (review LIB-FX finding 9).
//   profile 2 (darkedge, 5 buttons)
//     P1_A / P2_A: b0 released, b1 button 1, b2 button 2, b3 released, d-pad as above
//     8255 port B (EXTRA2): b0 / b1 / b2 = player 2 buttons 3 / 4 / 5; b5 / b4 / b7 = player 1 buttons 3 / 4 / 5; b3, b6 released
//   profile 3 (brival, 6 buttons)
//     P1_A / P2_A: as profile 1 (buttons 1-3)
//     8255 port B (EXTRA2): b0 / b1 / b2 = player 2 buttons 4 / 5 / 6; b5 / b4 / b7 = player 1 buttons 4 / 5 / 6; b3, b6 released
//   every profile: SERVICE12: b0 SERVICE, b1 TEST, b2 / b3 the coin lines (below), b4 START1, b5 START2 (start), b6 / b7 released;
//     8255 ports A and C (EXTRA1 / EXTRA3) read FF.
// Coin lines follow the game's own COIN CHUTE TYPE (FX2; cshared from u1_chute, which reads the game's EEPROM continuously, so an
// operator change in the game's own menu takes effect at once). Measured in MAME 0.289 2026-12-15 for every fx game that has the
// setting (darkedge, darkedgej, brival, brivalj, dbzvrvs, the latter in both cabinet types): with INDIVIDUAL the game credits
// COIN2 (b3) to PLAYER 1 and COIN1 (b2) to PLAYER 2, as Golden Axe 2P does (std MP4). So:
//   COMMON (cshared = 1; also every game without the setting: the soccer family, pooled credits): b2 = controller 1, b3 = controller 2;
//   INDIVIDUAL (cshared = 0): b3 = controller 1, b2 = controller 2. Each controller's coin credits its own player in both settings.
// Operator access, two ways (FX3, Michael 2026-12-16):
//   1. the dedicated core-menu entries (FX2, design OP-M): presses from fx_opreq (op_svc / op_test);
//   2. the shared "Operator buttons" checkbox (op_en, off at every launch), restored as in the published core and FX1 / FX1b: while it
//      is ON controller 1's L = SERVICE and R = TEST, and those two keys are NOT passed to the game as buttons 5 / 6 (one key never
//      means two things); while it is OFF they are plain game buttons. Controller 2's L / R are always game buttons.
//   SERVICE (b0) / TEST (b1) = the OR of both sources.
// Platform assumptions (docs/platform-assumption-gate.md; register in experiments/FX-profile/README.md, section 3). The PORT BIT POSITIONS
// above are MAME's (documented, and unit-tested against a table written from them: tb/tb_fx_units.sv). What the Pocket / Dock DELIVERS is not:
//   [I] FX-I1  one controller reports A, B, X, Y, L and R held at the same time (six simultaneous buttons, no ghosting / priority);
//   FX-I2 (L / R taken from player 1's buttons 5 / 6 while Operator buttons is ON) is the operator's choice: OFF by default (FX3).
//   FX-I1 is INFERRED, not observed on hardware: a private input readout comes before any qualification of a 5- / 6-button game.
//   (Controller 2's type rule and the key bit numbers are u1_controls' facts, unchanged.)
// Guard (u1_controls' sa_derive.py G): every key reads released while hold (pause) is high, and a key held during a pause stays
// masked after it until it reads released. Idle: every output FF.
// v0.5.0 INT-A (lib/v050-int; Codex CX6 #2 / r2 #10, as lib/ana's u1_controls): controller 2's {type, keys} crosses from clk_74a as
// ONE coherent word (rtl/u1_cdc_word.sv, W = 20), so the type gate and the keys it gates come from the same clk_74a edge (bit by
// bit, a type change could pair the new keys with the old type, or the reverse, for a clk_sys cycle and read as buttons).
// Controller 1 (not type-gated, independent levels) keeps its two flops. The crossing lengthens the latency to the guard, so the
// guard is bounded: every output stays released, and the guard keeps recording, for GUARD = 64 clk_sys after hold falls.
`default_nettype none
module fx_controls (
    input  wire        clk,
    input  wire        clk_74a,   // v050 INT-A: the controller registers' clock (controller 2 crosses as a coherent word)
    input  wire        rst,       // v050 INT-A: clk domain, the crossing's reset (u1_cdc_word rst_dst; the top: !locked_s)
    input  wire [15:0] key,
    input  wire [31:0] key2,
    input  wire  [1:0] profile,
    input  wire        hold,
    input  wire        op_svc,    // FX2: SERVICE / TEST presses from fx_opreq (active high)
    input  wire        op_test,
    input  wire        op_en,     // FX3: Operator buttons checkbox: controller 1 L = SERVICE, R = TEST while ON
    input  wire        two_btn,   // the board has two buttons: bit 2 of P1_A / P2_A stays released (Holosseum)
    input  wire        cshared,   // FX2: the game's COIN CHUTE TYPE: 1 = COMMON (or no setting), 0 = INDIVIDUAL
    output wire  [7:0] p1a, p2a, ppa, ppb, svc12, ppi_pc
);
    reg  [15:0] key_m = 16'd0, key_s = 16'd0;
    wire [19:0] k2_s;   // {type, keys}; v050 INT-A: one coherent word (u1_cdc_word), RST 0 = no controller
always @(posedge clk) begin
    key_m <= key; key_s <= key_m;
end
u1_cdc_word #(.W(20)) k2x (.clk_src(clk_74a), .d({key2[31:28], key2[15:0]}), .clk_dst(clk), .rst_dst(rst), .q(k2_s), .valid());
    wire [15:0] r1 = key_s;
    wire [15:0] r2 = (k2_s[19:16] == 4'd2 || k2_s[19:16] == 4'd3) ? k2_s[15:0] : 16'd0;
    reg  [15:0] g1 = 16'd0, g2 = 16'd0;   // resume guard
    // v050 INT-A (Codex CX6 r2 #10): bounded resume guard, lib/ana's derivation: a change just before hold falls commits at most two
    // u1_cdc_word rounds later (2 x 467.8 ns = 45.2 clk_sys) plus routes and controller 1's two flops: <= 48 clk_sys; GUARD = 64 clk_sys
    // (1.32 us) leaves 16. A press in the 1.32 us after a resume is treated as held through the pause (masked until released).
    localparam int GUARD = 64;
    reg   [6:0] gw = 7'd0;   // clk_sys left in the window after hold fell
    wire        hw = gw != 7'd0;
    wire        hg = hold || hw;
always @(posedge clk) gw <= hold ? 7'(GUARD) : (hw ? gw - 7'd1 : 7'd0);
always @(posedge clk) begin
    g1 <= hg ? (g1 | r1) : (g1 & r1);
    g2 <= hg ? (g2 | r2) : (g2 & r2);
end
    wire [15:0] q1 = r1 & ~g1 & {16{~hg}}, q2 = r2 & ~g2 & {16{~hg}};
    wire        dke = profile == 2'd2, brv = profile == 2'd3;
    // game buttons 1..6 (index 1 = button 1) = A B X Y L R
    wire  [6:1] b1 = {q1[9] & ~op_en, q1[8] & ~op_en, q1[7], q1[6], q1[5], q1[4]};   // FX3: L / R game buttons only while Operator buttons is OFF
    wire  [6:1] b2 = {q2[9], q2[8], q2[7], q2[6], q2[5], q2[4]};
    function automatic [7:0] pa(input [15:0] k, input [6:1] b, input dk, input two);   // player port, active low
        pa = ~{k[2], k[3], k[0], k[1], 1'b0, dk ? {b[2], b[1], 1'b0} : {b[3] & ~two, b[2], b[1]}};
    endfunction
    // the three buttons on the 8255: darkedge 3 / 4 / 5, brival 4 / 5 / 6 (index 1 = the lowest)
    wire  [3:1] x1 = dke ? b1[5:3] : brv ? b1[6:4] : 3'd0;
    wire  [3:1] x2 = dke ? b2[5:3] : brv ? b2[6:4] : 3'd0;
assign p1a    = pa(q1, b1, dke, two_btn);
assign p2a    = pa(q2, b2, dke, two_btn);
assign ppa    = 8'hff;
assign ppb    = ~{x1[3], 1'b0, x1[1], x1[2], 1'b0, x2[3], x2[2], x2[1]};
assign ppi_pc = 8'hff;
    wire        coin_b2 = cshared ? q1[14] : q2[14], coin_b3 = cshared ? q2[14] : q1[14];   // FX2: INDIVIDUAL swaps the lines
assign svc12  = ~{2'b00, q2[15], q1[15], coin_b3, coin_b2, op_test | (op_en & q1[9]), op_svc | (op_en & q1[8])};   // FX3: menu entries OR L / R
endmodule
`default_nettype wire
