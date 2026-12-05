// SPDX-License-Identifier: GPL-3.0-or-later
//
// u1_spr_eng_if (A3-SR): the sprite engine's sprite-RAM read port in the EXTERNAL mode, as client 2 of u1_sram_arb.
//
// Contract towards the engine (s32_sprite, clk_ram): the engine's slist_data is a REGISTERED read, so the word it consumes in a
// fetch-W state (R_FETCHW / R_INDTABW / R_RAMDATAW) is the word of the address it presented in its PREVIOUS executed cycle. With the
// window that word is always there one clock later. Here it may not be: `ok` says whether `data` is that word now. The engine stalls
// its fetch substate locally while it is in a W state and `ok` is low (it neither consumes nor advances `slist_addr`), so a stalled
// cycle is not an executed cycle: `areq` (the address whose word is owed) is latched on every clk_ram edge whose cycle was NOT stalled.
// Fetch: whenever the response register does not hold the word of `areq`, one fetch is issued (one outstanding); a later areq waits
// for it. A fetch in flight across an engine reset completes normally: its word is the memory word of its own address (`ok` checks
// the address, CPU writes invalidate it), so delivering it is correct (bench mutant `nodiscard`, Codex A3-IMP r1).
// Coherence with CPU writes (Codex A3-IMP r1 #1): the response register can hold a word for a long time (the engine presents its
// base+8 lookahead while it draws), so every completed CPU sprite-RAM write (cw_done, either byte lane) to the held address clears
// the held word; it is then fetched again. A write that completes while a fetch is in flight was granted before that read (the
// arbiter serves one transaction at a time), so the read already returns the written word: no in-flight handling is needed.
// The window's dual-port RAM gives the engine the word as of the cycle before consumption; here the consumed word is at most the
// write-to-invalidation latency (about 4 clk_sys) older than that, i.e. only a genuinely concurrent write can be missed.
// Clock crossing: clk_ram = 2 x clk_sys, phase aligned (related clocks, timed). The request level and address are clk_ram registers
// held until the response; done is a one-clk_sys pulse = two clk_ram cycles, taken once by an edge detector.
`default_nettype none
module u1_spr_eng_if (
    input  wire        clk_ram,
    input  wire        rst_ram,          // engine reset (clk_ram)
    input  wire [15:0] addr,             // the engine's slist_addr
    input  wire        stall,            // this clk_ram cycle is a stalled W cycle (the engine computes it from ok)
    output wire [15:0] data,
    output wire        ok,
    // u1_sram_arb client (clk_sys side)
    output reg         a_req = 1'b0,
    output wire [16:0] a_addr,
    input  wire        a_done,
    input  wire [15:0] a_rdata,
    // completed CPU sprite-RAM writes (clk_sys): the arbiter's client-1 done of a write transaction, and its word address in bank 1
    input  wire        cw_done,
    input  wire [15:0] cw_addr,
    // observation
    output reg  [31:0] n_fetch = 0,
    output reg  [31:0] n_stall = 0
);
    reg [15:0] areq = 16'h0, ra = 16'h0, rd = 16'h0, fa = 16'h0;
    reg        rv = 1'b0, busy = 1'b0, done_d = 1'b0, cw_d = 1'b0;
    assign data = rd;
    assign ok = rv && (ra == areq);
    assign a_addr = {1'b1, fa};
    wire done_rise = a_done && !done_d;
    wire cw_rise = cw_done && !cw_d;               // one CPU write completion (a one-clk_sys pulse), taken once
    always @(posedge clk_ram) begin
        done_d <= a_done; cw_d <= cw_done;
        if (cw_rise && cw_addr == ra) rv <= 1'b0;    // the held word was overwritten
        if (stall) n_stall <= n_stall + 1;
        if (!stall) areq <= addr;                     // the word owed for the next consumption
        if (done_rise) begin
            busy <= 1'b0; a_req <= 1'b0;
            if (!rst_ram) begin rv <= 1'b1; ra <= fa; rd <= a_rdata; end
        end
        if (rst_ram) rv <= 1'b0;
        // one outstanding fetch: issue for areq when the response register does not hold it
        else if (!busy && !(done_rise) && !(rv && ra == areq)) begin
            busy <= 1'b1; fa <= areq; a_req <= 1'b1; n_fetch <= n_fetch + 1;
        end
    end
endmodule
`default_nettype wire
