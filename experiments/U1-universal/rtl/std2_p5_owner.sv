// SPDX-License-Identifier: GPL-3.0-or-later
// PROF std2 (lib/ana, v0.5.0): owner of SDRAM port 5 in the std2 top (synthesizable; clk_ram domain).
// Port 5 serves two clients that are never active together:
//   * the boot read-back verifier (d2_slot_verify3), from the end of the load until verify_done;
//   * the V25 program fetch of the real V25 (upstream s32_v25_cpu: one request pulse per cache-line miss, held single-outstanding,
//     acknowledged by the stretched sp_sdram ack), only after the CPU / V25 reset is released, which the top gates on the verifier's
//     sums (so after verify_done).
// verify_done rises once per SDRAM initialisation (d2_slot_verify3: cleared only by its reset, ~sd_ready) and only after the last
// read-back burst has been accumulated, so no verifier request is pending at the switch, and the V25 has none before it. The owner
// flag is registered once so the switch never shortens a request or an ack in the cycle it happens. A lost PLL lock re-initialises
// the controller (all pends cleared) and the verifier together.
// Unit bench: experiments/ANA-profile/std2/tb_p5_owner.sv (run_p5_owner.sh), with negative controls.
`default_nettype none
module std2_p5_owner (
    input  wire        clk,            // clk_ram
    input  wire        verify_done,
    input  wire        v_req,          // verifier side
    input  wire [24:3] v_addr,
    output wire        v_ack,
    input  wire        c_req,          // core side (V25 program fetch)
    input  wire [24:3] c_addr,
    output wire        c_ack,
    output wire        p5_req,         // to sp_sdram port 5 (p5_dout goes to both clients unchanged)
    output wire [24:3] p5_addr,
    input  wire        p5_ack,
    output reg         owner_v25 = 1'b0
);
always @(posedge clk) owner_v25 <= verify_done;
assign p5_req  = owner_v25 ? c_req  : v_req;
assign p5_addr = owner_v25 ? c_addr : v_addr;
assign v_ack   = !owner_v25 && p5_ack;
assign c_ack   =  owner_v25 && p5_ack;
endmodule
`default_nettype wire
