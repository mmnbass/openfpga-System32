// SPDX-License-Identifier: GPL-3.0-or-later
// TESTBENCH ONLY (lib/m32 step 4b): the MultiPCM's output-sample cadence, bound into upstream's s32_multipcm (compiled only by
// gen_d2.py --rel-profile m32, simulation list only, never a synthesis list).
// Upstream's s32_multipcm advances its slot sequencer (8 ticks per slot, 28 slots per output sample = 224 ce_pcm) only while no ROM read
// is outstanding, so ce_pcm that arrive while a read waits stretch the output-sample period (pitch and tempo fall by the same factor);
// the m32 copy (m32_derive.py MPS) keeps 224 except while a descriptor is fetched. This observer measures the period against 224.
// An output sample ends when (tick, slot) goes from (7, 27) to (0, 0) (the out_l / out_r latch).
// Every 4,096 output samples (and at the end) one line:
//   M32MP n=<samples so far> ce/s=<mean ce_pcm per output sample in the block> max=<max> act=<mean sample reads issued per output
//         sample> amax= rd=<sample reads> dr=<descriptor reads> lat=<mean request-to-ack clk_sys> lmax= busy=<mean ce_pcm per sample
//         with a read outstanding> long=<samples longer than 224 ce>
// Aggregates only: no sample data or address is printed.
module m32_mpcm_obs (
    input       clk, rst, ce, rom_req, rom_ack, rom_is_desc,
    input [2:0] tick,
    input [4:0] slot
);
    integer n = 0, b_n = 0, b_ce = 0, b_max = 0, b_act = 0, b_amax = 0, b_rd = 0, b_dr = 0, b_lat = 0, b_lmax = 0, b_st = 0, b_nl = 0, b_long = 0;
    integer ce_s = 0, act_s = 0, lat = 0;
    reg req_q = 1'b0, req_qq = 1'b0, ce_q = 1'b0, started = 1'b0; reg [2:0] tick_q = 3'd0; reg [4:0] slot_q = 5'd0;
    task automatic emit;
        if (b_n > 0)
            $display("M32MP n=%0d ce/s=%0d.%02d max=%0d act=%0d.%02d amax=%0d rd=%0d dr=%0d lat=%0d.%02d lmax=%0d busy=%0d.%02d long=%0d",
                     n, b_ce / b_n, (b_ce % b_n) * 100 / b_n, b_max, b_act / b_n, (b_act % b_n) * 100 / b_n, b_amax, b_rd, b_dr,
                     b_nl ? b_lat / b_nl : 0, b_nl ? (b_lat % b_nl) * 100 / b_nl : 0, b_lmax, b_st / b_n, (b_st % b_n) * 100 / b_n, b_long);
        b_n = 0; b_ce = 0; b_max = 0; b_act = 0; b_amax = 0; b_rd = 0; b_dr = 0; b_lat = 0; b_lmax = 0; b_st = 0; b_nl = 0; b_long = 0;
    endtask
    // sampled on the falling edge: the values the last rising edge produced
    always @(negedge clk) begin
        if (rst) begin ce_s = 0; act_s = 0; started = 1'b0; lat = 0; end
        else begin
            if (rom_req && !req_q) begin lat = 0; if (rom_is_desc) b_dr = b_dr + 1; else begin b_rd = b_rd + 1; act_s = act_s + 1; end end
            if (req_q) begin lat = lat + 1; if (!rom_req) begin b_lat = b_lat + lat; b_nl = b_nl + 1; if (lat > b_lmax) b_lmax = lat; end end
            if (ce_q) begin ce_s = ce_s + 1; if (req_qq) b_st = b_st + 1; end
            if (tick_q == 3'd7 && slot_q == 5'd27 && tick == 3'd0 && slot == 5'd0) begin
                if (started) begin
                    n = n + 1; b_n = b_n + 1; b_ce = b_ce + ce_s; if (ce_s > b_max) b_max = ce_s; if (ce_s > 224) b_long = b_long + 1;
                    b_act = b_act + act_s; if (act_s > b_amax) b_amax = act_s;
                    if (b_n == 4096) emit();
                end
                started = 1'b1; ce_s = 0; act_s = 0;
            end
        end
        req_q <= rom_req; req_qq <= rom_req;   // req_qq: the request before the next rising edge
        ce_q <= ce; tick_q <= tick; slot_q <= slot;
    end
    final emit();
endmodule

bind s32_multipcm m32_mpcm_obs m32mp (.clk(clk), .rst(rst), .ce(ce), .rom_req(rom_req), .rom_ack(rom_ack), .rom_is_desc(rom_is_desc),
    .tick(tick), .slot(slot));
