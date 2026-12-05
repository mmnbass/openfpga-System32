// SPDX-License-Identifier: GPL-3.0-or-later
//
// u1_sram_arb (A3-SR, dev/s32-alien3): the Pocket's asynchronous 128K x 16 SRAM shared by three clients in the EXTERNAL sprite-RAM
// mode (Alien3): the work-RAM path (bank 0, words 0x00000-0x0FFFF), the CPU's sprite-RAM accesses and the sprite engine's reads
// (bank 1, words 0x10000-0x1FFFF), plus an initialisation client that zeroes bank 1.
//
// Physical port (Codex A3-IMP r1 #3 / #7): this module does NOT drive the pins. It is a transaction front end of the core's own
// d2_sram_port (the v0.2.0 SRAM controller), which keeps every pin register, the FAST I/O registers, the DQ capture register `q` and
// its A8 timing exception in BOTH modes; only pin A16 comes from p_a16 (registered here at the grant, as the port registers A[15:0];
// constant 0 in the window mode). One transaction at a time, issued only while the port is idle, so the port's write queue is never
// used (its overlap counter stays 0):
//   grant edge G (S_IDLE): the request is presented combinationally and the port loads it at G (write: p_we is a one-clock pulse,
//          the port's rising-edge capture; read: p_rd is held until p_rdy);
//   read : the port samples DQ RD_EDGES edges after G and raises rdy; p_rd falls with rdy (the port releases OE at the next edge);
//          the arbiter takes q and raises `done` on G + RD_EDGES + 1;
//   write: the port's fixed cycle (G registers A / DQ / lanes, G+1 WE low, G+3 WE high, G+4 DQ released, idle); `done` on G+4.
//   The next grant is on the following edge: 5 clocks per read or write at RD_EDGES = 3, as the port's own CPU traffic.
// Clients: req (level, held until done), we, addr[16:0], wdata, be; done is a one-clock pulse that ends THAT transaction (rdata valid
// with it for a read). A client is never granted while its done is high (the request seen on that edge belongs to the finished
// transaction), so it may present its next request on the clock after done. A transaction is captured exactly once, at its grant.
// Arbitration: the init client has absolute priority while it runs (it runs while the CPU is held in reset); then round-robin over
// work (0), sprite CPU (1), engine (2), one halfword per grant: an eligible request waits for at most two other grants.
// Reset: rst is the MEMORY-SERVICE reset (PLL lock), not the CPU reset: a CPU warm reset never cuts a transaction, so an accepted
// write is completed exactly once (Codex A3-SR r1 #9, r2 #6). The port must be on the same reset in this mode (u1_sram_mode).
`default_nettype none
module u1_sram_arb (
    input  wire        clk,
    input  wire        rst,
    input  wire        stop,             // no new grant (u1_sram_mode drains the arbiter before it disconnects it)
    output wire        idle,             // no transaction in service
    // initialisation: zero bank 1 once after init_start (level), init_done stays high afterwards (until rst)
    input  wire        init_start,
    output reg         init_done = 1'b0,
    // clients 0 work, 1 sprite CPU, 2 engine
    input  wire  [2:0] req,
    input  wire  [2:0] we,
    input  wire [16:0] addr [0:2],
    input  wire [15:0] wdata [0:2],
    input  wire  [1:0] be [0:2],
    output reg   [2:0] done = 3'b000,
    output reg  [15:0] rdata = 16'h0,
    // d2_sram_port request side
    output wire [15:0] p_addr, p_wdata,
    output wire  [1:0] p_be,
    output wire        p_we, p_rd,
    input  wire [15:0] p_q,
    input  wire        p_rdy,
    output reg         p_a16 = 1'b0,     // pin A16 of the transaction the port holds
    // observation (simulation and benches)
    output reg   [1:0] owner = 2'd3,     // client of the transaction in service (3 = init or none)
    output reg  [31:0] n_grant [0:3]
);
    typedef enum logic [1:0] { S_IDLE, S_RD, S_W } st_t;
    st_t st = S_IDLE;
    reg  [2:0] cnt = 3'd0;
    reg  [1:0] last = 2'd2;              // last granted client (round-robin pointer)
    reg [15:0] ia = 16'h0;               // init sweep word within bank 1
    reg        init_run = 1'b0;
    initial for (int k = 0; k < 4; k++) n_grant[k] = 32'd0;
    wire [2:0] elig = req & ~done;
    // next client after `last` with an eligible request
    function automatic [2:0] pick(input [2:0] e, input [1:0] l);   // {valid, idx[1:0]}: l+1 first, then l+2, then l (mod 3)
        case (l)                                                     // (explicit: no modulo dividers, fit rel-a3-1 area)
        2'd0:    pick = e[1] ? 3'b101 : e[2] ? 3'b110 : e[0] ? 3'b100 : 3'b000;
        2'd1:    pick = e[2] ? 3'b110 : e[0] ? 3'b100 : e[1] ? 3'b101 : 3'b000;
        default: pick = e[0] ? 3'b100 : e[1] ? 3'b101 : e[2] ? 3'b110 : 3'b000;
        endcase
    endfunction
    wire [2:0] pk = pick(elig, last);
    wire       isel = (init_run || (init_start && !init_done)) && !init_done;   // init: absolute priority
    wire       gnt  = !rst && !stop && st == S_IDLE && (isel || pk[2]);
    assign idle = st == S_IDLE;
    wire [16:0] g_a  = isel ? {1'b1, ia} : addr[pk[1:0]];
    wire       g_we = isel ? 1'b1 : we[pk[1:0]];
    assign p_addr  = g_a[15:0];
    assign p_wdata = isel ? 16'h0000 : wdata[pk[1:0]];
    assign p_be    = isel ? 2'b11 : be[pk[1:0]];
    assign p_we    = gnt && g_we;
    assign p_rd    = (gnt && !g_we) || (st == S_RD && !p_rdy);
    always @(posedge clk) begin
        done <= 3'b000;
        if (rst) begin
            st <= S_IDLE; owner <= 2'd3; init_done <= 1'b0; init_run <= 1'b0; ia <= 16'h0; p_a16 <= 1'b0;
        end else case (st)
        S_IDLE: begin
            if (init_start && !init_done) init_run <= 1'b1;
            if (gnt) begin
                p_a16 <= g_a[16];
                if (isel) begin owner <= 2'd3; n_grant[3] <= n_grant[3] + 1; end
                else begin last <= pk[1:0]; owner <= pk[1:0]; n_grant[pk[1:0]] <= n_grant[pk[1:0]] + 1; end
                if (g_we) begin cnt <= 3'd3; st <= S_W; end else st <= S_RD;
            end
        end
        S_RD: if (p_rdy) begin rdata <= p_q; done[owner] <= 1'b1; owner <= 2'd3; st <= S_IDLE; end
        S_W: if (cnt == 3'd0) begin
                if (owner == 2'd3) begin
                    if (ia == 16'hFFFF) begin init_done <= 1'b1; init_run <= 1'b0; end
                    ia <= ia + 16'd1;
                end else done[owner] <= 1'b1;
                owner <= 2'd3; st <= S_IDLE;
             end else cnt <= cnt - 3'd1;
        default: st <= S_IDLE;
        endcase
    end
endmodule

// u1_sram_work_if: the work-RAM path's client of u1_sram_arb, with d2_sram_port's interface towards the core side (addr / wdata / be /
// we / rd -> q / rdy), so the CPU, u1_wram_pr and u1_wram_clear see the protocol they already use. Differences, all required by the
// sharing (Codex A3-SR r1 #8, r2 #4):
//   * a write cycle (`we` high) is captured ONCE into ONE holding register, which is the irrevocable acceptance: when `we` is high, the
//     register is free and this write cycle has not been taken yet; `w_busy` is high while it is occupied. A requester that holds its
//     write cycle (the core waits on w_busy before acknowledging) is therefore captured when the register frees, never dropped;
//   * a read waits until the held write is in the SRAM (program order), then is issued; its data is latched and `rdy` is held until
//     the requester drops `rd` (client-visible hold), while the physical port is already free;
//   * a read whose requester dropped `rd` before the data arrived (CPU warm reset) is discarded, never shown to a later read.
module u1_sram_work_if (
    input  wire        clk,
    input  wire        rst,
    input  wire [15:0] addr, wdata,
    input  wire  [1:0] be,
    input  wire        we, rd,
    output reg  [15:0] q = 16'h0,
    output reg         rdy = 1'b0,
    output wire        w_busy,
    output reg  [31:0] overlap = 0,      // write cycles that started while one was held (informational: they are captured when it frees)
    // to u1_sram_arb client 0
    output reg         a_req = 1'b0,
    output reg         a_we = 1'b0,
    output reg  [16:0] a_addr = 17'h0,
    output reg  [15:0] a_wdata = 16'h0,
    output reg   [1:0] a_be = 2'b00,
    input  wire        a_done,
    input  wire [15:0] a_rdata
);
    reg we_d = 1'b0, wpend = 1'b0, rpend = 1'b0, w_taken = 1'b0;
    reg rab = 1'b0;   // the outstanding read was abandoned (rd dropped before its data): its word is discarded even if a NEW read is
                      // asserted before or on its completion edge (Codex A3-IMP r1 #2)
    reg [15:0] w_addr = 16'h0, w_data = 16'h0;    // the held (accepted) write
    reg  [1:0] w_be = 2'b00;
    assign w_busy = wpend;
    wire w_new = we && !w_taken && !wpend;   // this write cycle is captured now (once)
    always @(posedge clk) begin
        we_d <= we;
        if (!we) w_taken <= 1'b0;
        if (rst) begin
            wpend <= 1'b0; rpend <= 1'b0; a_req <= 1'b0; rdy <= 1'b0; w_taken <= 1'b0; rab <= 1'b0;
        end else begin
            if (rpend && !rd) rab <= 1'b1;
            if (we && !we_d && wpend) overlap <= overlap + 1;   // a write cycle STARTED while one is held (requesters should wait first)
            if (w_new) begin wpend <= 1'b1; w_taken <= 1'b1; w_addr <= addr; w_data <= wdata; w_be <= be; end
            if (!rd) rdy <= 1'b0;
            if (a_done) begin
                a_req <= 1'b0;
                if (a_we) wpend <= 1'b0;
                else begin rpend <= 1'b0; rab <= 1'b0; if (rd && !rab) begin q <= a_rdata; rdy <= 1'b1; end end
            end
            // start the next transaction when none is outstanding: the held write first (program order), then a read
            if (!a_req || a_done) begin
                if (wpend && !(a_done && a_we)) begin
                    a_addr <= {1'b0, w_addr}; a_wdata <= w_data; a_be <= w_be; a_we <= 1'b1; a_req <= 1'b1;
                end
                else if (rd && !rdy && !rpend && !wpend && !w_new && !(a_done && !a_we)) begin
                    rpend <= 1'b1; a_addr <= {1'b0, addr}; a_we <= 1'b0; a_req <= 1'b1;
                end
            end
        end
    end
endmodule

// u1_sram_mode (Codex A3-IMP r1 #3): which request source drives the core's single SRAM controller (d2_sram_port), which owns the
// pins in both modes. Window mode: the work path (with the work-RAM clear in front of it) and the port's reset rst_r && clear done, as
// v0.2.0. External mode: u1_sram_arb's transactions, the port on the memory-service reset, pin A16 from the arbiter. The work-RAM
// clear (u1_wram_clear) starts at PLL lock, before the game's configuration may have arrived, and always runs in the window mode: the
// source (sext) changes ONLY while the CPU is held in reset AND at least QUIET clocks after the lower clear finished (its final write
// has left the port: a write takes 5 clocks), so the whole clear, including its final write, has one source; the CPU stays held
// (hold) while the configured mode and the source differ, and in the external mode until bank 1 is initialised. Window mode
// (cfg_ext = 0, the released sets): sext stays 0 and hold stays 0; the port sees exactly the inputs it saw before.
// Restarts (Codex A3-IMP r2 #1 / #2): a loss of PLL lock returns the source to the window path (the lower clear that follows has
// the port to itself); the arbiter and its work client are held in reset whenever the external source is not selected (arb_rst), so
// every reconnection restarts the bank-1 sweep from word 0 and the CPU stays held until it completes; a switch away from the
// external source first stops new grants (arb_stop) and waits for the arbiter to be idle, so no transaction is cut at the pins.
module u1_sram_mode #(parameter [4:0] QUIET = 5'd31) (
    input  wire        clk,
    input  wire        locked,           // memory-service reset released (PLL lock)
    input  wire        clr_done,         // u1_wram_clear done
    input  wire        cpu_held,         // the CPU is held in reset (rst_r)
    input  wire        cfg_ext,          // the decoded configuration's external sprite-RAM bit
    input  wire        init_done,        // u1_sram_arb: bank 1 initialised
    input  wire        arb_idle,         // u1_sram_arb: no transaction in service
    output reg         sext = 1'b0,
    output wire        hold,             // keep the CPU in reset
    output wire        arb_rst,          // u1_sram_arb / u1_sram_work_if reset
    output wire        arb_stop,         // u1_sram_arb: no new grant
    // window-mode source (the work path) and its port reset
    input  wire [15:0] w_addr, w_wdata,
    input  wire  [1:0] w_be,
    input  wire        w_we, w_rd, w_rst,
    // external-mode source (u1_sram_arb)
    input  wire [15:0] x_addr, x_wdata,
    input  wire  [1:0] x_be,
    input  wire        x_we, x_rd, x_a16,
    // to d2_sram_port
    output wire [15:0] p_addr, p_wdata,
    output wire  [1:0] p_be,
    output wire        p_we, p_rd, p_rst,
    output wire        a16               // pin A16 (with the port's A[15:0])
);
    reg [4:0] q = 5'd0;
    always @(posedge clk) begin
        q <= (!locked || !clr_done) ? 5'd0 : (q == QUIET) ? q : q + 5'd1;
        if (!locked) sext <= 1'b0;
        else if (cpu_held && q == QUIET && cfg_ext != sext && (!sext || arb_idle)) sext <= cfg_ext;
    end
    assign arb_stop = sext && cpu_held && q == QUIET && cfg_ext != sext;   // drain before disconnecting
    assign arb_rst  = !locked || !sext;
    assign hold    = (cfg_ext != sext) || (sext && !init_done);
    assign p_addr  = sext ? x_addr  : w_addr;
    assign p_wdata = sext ? x_wdata : w_wdata;
    assign p_be    = sext ? x_be    : w_be;
    assign p_we    = sext ? x_we    : w_we;
    assign p_rd    = sext ? x_rd    : w_rd;
    assign p_rst   = sext ? !locked : w_rst;
    assign a16     = x_a16;   // a register (pin-packable): u1_sram_arb is held in reset, p_a16 = 0, whenever sext = 0 (r2 answer 2); after a
                              // switch away the arbiter is idle (drained), so its last bank on the pin for one clock drives no access
endmodule
`default_nettype wire
