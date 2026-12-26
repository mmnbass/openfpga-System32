// SPDX-License-Identifier: GPL-3.0-or-later
//
// u1_cdc_word: a W-bit word from a source clock domain (clk_src: clk_74a, the APF bridge / controller registers) into a destination clock
// domain (clk_dst: clk_sys), delivered as a COHERENT word: every value q takes is RST or a word the source register held at one source
// clock edge and launched after the last reset (no mix of bits from two words), and q always reaches the source's latest value
// (intermediate values may be skipped).
// One shared, reusable module (Michael 2026-12-18: one robust implementation for the multi-bit controller and menu crossings; the same
// bytes on lib/ana, lib/m32 and later lib/v050).
//
// Mechanism: a source-domain hold register and a two-phase toggle handshake.
//   clk_src  when the channel is idle (req == the synchronised ack): data_q <= d, req <= ~req. data_q changes ONLY on that edge, so
//            every req toggle is a launch of the word d held at that edge.
//   clk_dst  req passes two synchroniser flops (rq1, rq2); when rq2 != ack a transfer is pending: a settle counter runs S clk_dst edges,
//            then q <= data_q, ack <= rq2 and valid <= 1 on the same edge (after a reset, the first one is acknowledged only).
//   clk_src  ack passes two synchroniser flops (ak1, ak2); the channel is idle again when ak2 == req.
// The source resends continuously (every idle round, whether or not d changed): q is refreshed about every (S + 3) clk_dst + 3 clk_src
// periods, so q reaches the source's latest value without a comparator, and a lost or skipped value is repaired by the next round
// (latest-value semantics: values held for less than a round may be skipped).
//
// Start-up and reset (Codex CX6 #1). Quartus treats power-up values as don't care, so no register's initial value is relied on. From an
// ARBITRARY state the handshake is out of step: req != ack with a data_q that was never loaded, a counter already at S, or garbage in
// ak1 / ak2 that makes the source launch on consecutive clk_src edges (req pulses shorter than T_dst that rq1 may miss while a
// transfer is being counted). Every completed transfer AFTER the first acknowledge is in step: ack then changes only at a capture,
// so the source launches exactly once per acknowledge and data_q is stable from its launch until its capture. rst_dst therefore
// arms a discard: while rst_dst is high, q = RST, valid = 0, cnt = 0 and armed = 0; the first transfer that completes its settle
// count after that is acknowledged WITHOUT a capture (armed <= 1), and only later transfers are captured (valid rises with the first).
// The source and the synchronisers need no reset: whatever their state, the source has stopped launching (it waits for the
// acknowledge) within three clk_src edges, and the discard's acknowledge puts the two sides in step. Cost: one transfer round (under
// 0.5 us) after each reset. rst_dst may be asserted again at any time (q = RST, valid = 0, a fresh discard). Requirement: rst_dst is
// synchronous to clk_dst and high for at least one clk_dst edge after clk_dst starts (for example !locked_s, the core's PLL-locked reset).
// Supported start-up envelope (Codex CX6 r2 #1): S >= 16 AND T_src <= 2 T_dst. The argument (Codex CX6 r2): after the last rst_dst edge,
// ack stays constant for the next S + 1 clk_dst periods; the source's stable request must reach rq2 before the discard ends that window,
// and the source must have stopped launching, which takes at most 4 T_src + 3 T_dst plus both control flight times (one late
// observation each way) after the reset edge. That must be under (S + 1) T_dst: here 4 x 13.468 + 3 x 20.697 = 116 ns, about 120 ns
// with the fitted control delays (run 50451737554: req -> rq1 <= 2.4 ns, ack -> ak1 <= 2.0 ns), against 351.8 ns. With S >= 16 and
// T_src <= 2 T_dst the window is >= 17 T_dst against <= 11 T_dst + flight times, so the envelope keeps a margin of over 5 T_dst for
// flight times and clock skew. The bare inequality 3 T_src < (S + 1) T_dst is NOT sufficient: Codex's counterexample (S = 0, T_src =
// 0.32 T_dst, initial req = ak1 = ak2 = ack = 0 and rq1 = 1, reset sampled at clk_dst edge 0) discards on the stale rq1 at edge 1,
// captures at edge 2 on the request sampled at edge 0, and a launch at 1.95 T_dst tears that capture with a bit delay of 0.10 T_dst.
// S below 16 is refused at elaboration (g_s_envelope below: an instance of a module that does not exist, an error in every tool,
// Quartus, Yosys and Verilator, and only when S < 16). The clock ratio cannot be checked at elaboration: it is the integrator's
// requirement (this project: clk_74a 74.25 MHz, clk_sys 48.317307 MHz, T_src = 0.651 T_dst).
//
// Timing (the only assumption; Codex CX6 #3, r2 #12). Times are at the registers' clock pins; ins(x) is register x's clock insertion
// delay; tSU / tH are the flops' setup / hold, and a transition inside a flop's aperture (tSU before to tH after its edge) may resolve
// to either level. A launch at clk_src edge t0 changes data_q and req together.
//   Earliest recognition: rq1 can take the new req at the first clk_dst edge t1 whose aperture the transition reaches:
//        t1 + ins(rq1) + tH(rq1)  >  t0 + ins(req) + tCO(req) + dmin_req, so t1 > t0 - (ins(rq1) - ins(req)) - tH(rq1) (tCO and
//        dmin_req are positive). From t1 the edges are guaranteed: rq2 at t1 + T_dst, the counter first counts at t1 + 2 T_dst, and the
//        capture is at tc = t1 + (S + 2) T_dst (no earlier: a late rq1 or ak1 observation only delays it; in step, req toggles once per
//        acknowledge, so no toggle is too short to be seen). So tc - t0 > (S + 2) T_dst - e_src, with e_src = ins(rq1) - ins(req) +
//        tH(rq1); nominally (S + 2) T_dst = 372.5 ns (S = 16, clk_sys 48.317307 MHz, T_dst = 20.697 ns).
//   Setup, latest data + setup, each data_q bit i:
//        t0 + ins(data_q) + tCO(data_q) + dmax_i + tSU(q)  <=  tc + ins(q)
//        sufficient:  tCO + dmax_i  <=  (S + 1) T_dst = 351.8 ns, leaving one T_dst (20.7 ns) for e_src, tSU(q), the insertion
//                     difference ins(data_q) - ins(q), clock uncertainty and jitter (each well under 1 ns on chip).
//   Hold, earliest next data - hold: ack changes at tc; ak1 can take it at the first clk_src edge e1 with e1 > tc - (ins(ak1) - ins(ack))
//        - tH(ak1) (as above); ak2 follows at e1 + T_src and the load edge (req == ak2) at e1 + 2 T_src, so data_q changes again no
//        earlier than t2 > tc + 2 T_src - e_dst, with e_dst = ins(ak1) - ins(ack) + tH(ak1). The next word must reach q after the
//        capture plus hold:
//        t2 + ins(data_q) + tCO(data_q) + dmin_i  >=  tc + ins(q) + tH(q)
//        sufficient:  2 T_src = 26.9 ns (clk_74a 74.25 MHz) > e_dst + tH(q) + (ins(q) - ins(data_q)) (each well under 1 ns on chip);
//                     a longer dmin_i only helps.
// clk_74a / clk_sys are an asynchronous clock group in the SDC (pocket/d2_core_constraints.sdc: set_clock_groups -asynchronous), so the
// fitter does not time these paths and nothing enforces the setup budget: it is a budget with an allowance, checked after each fit by
// the route report (experiments/ANA-profile/cdc_route.tcl: the longest and shortest fitted data_q -> q delays), not a timing
// constraint. The 351.8 ns budget is far above any on-chip route (a few ns); the ana_qsync predecessor relied on the bit skew staying
// under 3 clk_sys periods.
// Glitches: data_x is a register-to-register net with no logic; the module makes no claim about a pulse injected on it at the capture
// edge.
// Metastability: only req (rq1) and ack (ak1) are sampled asynchronously; rq1 and ak1
// each have a full period, less the rq1 -> rq2 path and rq2's setup, to resolve (two-flop synchronisers marked for Quartus' synchroniser
// identification; the fitted report_metastability gives the MTBF). Continuous resend makes req and ack toggle about every 430 ns, about
// 2.3 M transitions/s per control signal: the rate to use for the MTBF, set on the first stages (SYNCHRONIZER_TOGGLE_RATE 2300000)
// so that the fitter's report_metastability uses it. The q flops never sample a changing input under the budget above.
// S: 16 clk_dst (as u1_gun's 16-clock settle after an APF poll). Latency, write to q: <= one round in flight + one round, about
// 2 x ((S + 3) x T_dst + 3 x T_src), under 1 us at clk_sys 48.3 MHz / clk_74a 74.25 MHz.
// Cost per instance (registers): 2W data (data_q, q) + req, ak1, ak2, ack, rq1, rq2, armed, valid + ceil(log2(S + 1)) counter
// = 2W + 8 + CW (S = 16: 2W + 13). Logic: the settle counter and its compare, the idle compare, the reset and discard muxes (no data
// comparator). Use one instance per source word (for example one per controller slot), not one per field.
`default_nettype none
module u1_cdc_word #(
    parameter int        W   = 8,
    parameter [W-1:0]    RST = '0,
    parameter int        S   = 16
) (
    input  wire          clk_src,
    input  wire [W-1:0]  d,          // clk_src register (or a value stable in clk_src)
    input  wire          clk_dst,
    input  wire          rst_dst,    // clk_dst, synchronous, active high: at least one clk_dst edge after clk_dst starts (see above)
    output reg  [W-1:0]  q = RST,    // clk_dst, coherent; RST during rst_dst and until the first capture after it
    output reg           valid = 1'b0   // clk_dst: q holds a captured word (0 during rst_dst and until the first capture after it)
);
    localparam int CW = (S < 1) ? 1 : $clog2(S + 1);
    generate if (S < 16) begin : g_s_envelope   // outside the supported start-up envelope (header): refused at elaboration
        u1_cdc_word_S_below_16_is_outside_the_startup_envelope refuse ();
    end endgenerate
    // ---------------- clk_src: hold register, request toggle
    reg [W-1:0] data_q = RST;
    reg         req = 1'b0;
    (* altera_attribute = "-name ADV_NETLIST_OPT_ALLOWED NEVER_ALLOW; -name SYNCHRONIZER_IDENTIFICATION FORCED_IF_ASYNCHRONOUS; -name DONT_MERGE_REGISTER ON; -name PRESERVE_REGISTER ON; -name SYNCHRONIZER_TOGGLE_RATE 2300000" *) reg ak1 = 1'b0;
    (* altera_attribute = "-name ADV_NETLIST_OPT_ALLOWED NEVER_ALLOW; -name SYNCHRONIZER_IDENTIFICATION FORCED_IF_ASYNCHRONOUS; -name DONT_MERGE_REGISTER ON; -name PRESERVE_REGISTER ON" *) reg ak2 = 1'b0;
    reg         ack = 1'b0;
    always @(posedge clk_src) begin
        ak1 <= ack; ak2 <= ak1;
        if (req == ak2) begin data_q <= d; req <= ~req; end   // idle: launch the current word (continuous resend)
    end
    // ---------------- clk_dst: request synchroniser, settle, capture (or the discard after a reset), acknowledge
    reg         armed = 1'b0;   // the first transfer after rst_dst has been acknowledged (discarded)
    (* altera_attribute = "-name ADV_NETLIST_OPT_ALLOWED NEVER_ALLOW; -name SYNCHRONIZER_IDENTIFICATION FORCED_IF_ASYNCHRONOUS; -name DONT_MERGE_REGISTER ON; -name PRESERVE_REGISTER ON; -name SYNCHRONIZER_TOGGLE_RATE 2300000" *) reg rq1 = 1'b0;
    (* altera_attribute = "-name ADV_NETLIST_OPT_ALLOWED NEVER_ALLOW; -name SYNCHRONIZER_IDENTIFICATION FORCED_IF_ASYNCHRONOUS; -name DONT_MERGE_REGISTER ON; -name PRESERVE_REGISTER ON" *) reg rq2 = 1'b0;
    reg [CW-1:0] cnt = '0;
    wire [W-1:0] data_x = data_q;   // the clock-domain-crossing net (a bench may force a per-bit skew model onto it)
    always @(posedge clk_dst) begin
        rq1 <= req; rq2 <= rq1;
        if (rst_dst) begin q <= RST; valid <= 1'b0; armed <= 1'b0; cnt <= '0; end
        else if (rq2 == ack) cnt <= '0;
        else if (cnt != CW'(S)) cnt <= cnt + 1'b1;
        else begin
            if (armed) begin q <= data_x; valid <= 1'b1; end   // settled: capture (armed), then acknowledge (same edge)
            armed <= 1'b1; ack <= rq2; cnt <= '0;
        end
    end
endmodule
`default_nettype wire
