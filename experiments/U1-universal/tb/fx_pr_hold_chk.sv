// SPDX-License-Identifier: GPL-3.0-or-later
//
// fx_pr_hold_chk (PROF fx, lib/fx; SIMULATION ONLY: listed in files_sim.f by gen_d2.py --rel-profile fx, never in a synthesis list).
// Bound into every fx_pr_hold instance (review LIB-FX finding 7). The holder captures a client request only while it holds none, so a
// request that appears while one is held and goes away before the holder is free again would be dropped without a trace. No present
// client does that (they hold their request, or raise the next one only after an acknowledge); this checker reports it if one ever does.
//   FXPRCHK request while held        a NEW client request (c_req rising, or its address / direction / byte enables / write data
//                                     changing) in a clock in which the holder already holds one
//   FXPRCHK request never served      such a request went away (or changed) before the holder captured it: LOST
//   FXPRCHKSUM (final)                both counts, + open_at_end: a request captured and still not acknowledged when the run ends
// A request that arrives while one is held and STAYS until the holder is free is captured then: counted in while_held only.
`default_nettype none
module fx_pr_hold_chk (
    input wire        clk, rst,
    input wire        c_req, c_we,
    input wire [15:0] c_addr, c_wdata,
    input wire  [1:0] c_be,
    input wire        held, h_ack
);
    integer n_wh = 0, n_lost = 0;
    reg        req_d = 1'b0, pend = 1'b0;
    reg [34:0] cur_d = 35'd0, p_r = 35'd0;
    wire [34:0] cur = {c_we, c_be, c_addr, c_we ? c_wdata : 16'd0};
    wire arrive = held && c_req && (!req_d || cur != cur_d);        // a new request while one is held
    wire cap    = !held && c_req;                                    // the holder captures c_* at this edge
always @(posedge clk) begin
    if (rst) begin req_d <= 1'b0; pend <= 1'b0; end
    else begin
        req_d <= c_req; cur_d <= cur;
        if (pend) begin
            if (cap && cur == p_r) pend <= 1'b0;                     // captured after all
            else if (!c_req || cur != p_r) begin
                pend <= 1'b0; n_lost <= n_lost + 1;
                if (n_lost < 8) $display("FXPRCHK request never served: %s word=%04x", p_r[34] ? "W" : "R", p_r[31:16]);
            end
        end
        if (arrive) begin
            pend <= 1'b1; p_r <= cur; n_wh <= n_wh + 1;
            if (n_wh < 8) $display("FXPRCHK request while held: %s word=%04x", c_we ? "W" : "R", c_addr);
        end
    end
end
final $display("FXPRCHKSUM requests_while_held=%0d requests_never_served=%0d open_at_end=%0d", n_wh, n_lost + (pend ? 1 : 0), held ? 1 : 0);
endmodule
bind fx_pr_hold fx_pr_hold_chk chk (.clk(clk), .rst(rst), .c_req(c_req), .c_we(c_we), .c_addr(c_addr), .c_wdata(c_wdata), .c_be(c_be),
                                    .held(held), .h_ack(h_ack));
`default_nettype wire
