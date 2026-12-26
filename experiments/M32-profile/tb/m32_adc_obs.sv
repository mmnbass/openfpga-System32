// SPDX-License-Identifier: GPL-3.0-or-later
// TESTBENCH ONLY (lib/m32 step 4a): the A/D values the game can read, bound into m32_controls (compiled only by
// gen_d2.py --rel-profile m32, simulation list only, never a synthesis list).
// The wheel reaches the game only through upstream's s32_driving_controls, which moves its output on the core's channel-0 load
// (wsamp, the game's own A/D cadence). This observer shows, per block of 60 frames (vs rising edges), that the load happens in game
// and what the six channels hold at those loads. One line per block in which anything was sampled, and at the end:
//   M32AD f=<frames so far> ws=<channel-0 loads in the block> w1=<min>..<max> a1=<max> b1=<max> w2=<min>..<max> a2=<max> b2=<max>
//   (w = wheel, a = accelerator, b = brake; 1 = seat A channels 0 / 1 / 2, 2 = seat B channels 3 / 6 / 7; hex, 0x80 = centre)
// Aggregates of input values only: no game data.
module m32_adc_obs (
    input       clk, rst, vs, wsamp,
    input [7:0] adc0, adc1, adc2, adc3, adc6, adc7
);
    integer f = 0, nb = 0, ws = 0;
    reg [7:0] w1lo = 8'hff, w1hi = 8'h00, a1hi = 8'h00, b1hi = 8'h00, w2lo = 8'hff, w2hi = 8'h00, a2hi = 8'h00, b2hi = 8'h00;
    reg vs_q = 1'b0, ws_q = 1'b0;
    task automatic emit;
        if (ws > 0)
            $display("M32AD f=%0d ws=%0d w1=%02x..%02x a1=%02x b1=%02x w2=%02x..%02x a2=%02x b2=%02x",
                     f, ws, w1lo, w1hi, a1hi, b1hi, w2lo, w2hi, a2hi, b2hi);
        nb = 0; ws = 0;
        w1lo = 8'hff; w1hi = 8'h00; a1hi = 8'h00; b1hi = 8'h00; w2lo = 8'hff; w2hi = 8'h00; a2hi = 8'h00; b2hi = 8'h00;
    endtask
    always @(posedge clk) begin
        vs_q <= vs; ws_q <= wsamp;
        if (!rst) begin
            if (ws_q) begin   // the values one clock after the load (s32_driving_controls has registered the new wheel)
                ws = ws + 1;
                if (adc0 < w1lo) w1lo = adc0; if (adc0 > w1hi) w1hi = adc0; if (adc1 > a1hi) a1hi = adc1; if (adc2 > b1hi) b1hi = adc2;
                if (adc3 < w2lo) w2lo = adc3; if (adc3 > w2hi) w2hi = adc3; if (adc6 > a2hi) a2hi = adc6; if (adc7 > b2hi) b2hi = adc7;
            end
            if (vs && !vs_q) begin f = f + 1; nb = nb + 1; if (nb == 60) emit(); end
        end
    end
    final emit();
endmodule

bind m32_controls m32_adc_obs m32ad (.clk(clk), .rst(rst), .vs(vs), .wsamp(wsamp),
    .adc0(adc0), .adc1(adc1), .adc2(adc2), .adc3(adc3), .adc6(adc6), .adc7(adc7));
