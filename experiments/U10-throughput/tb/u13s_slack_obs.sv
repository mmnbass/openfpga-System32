// SPDX-License-Identifier: GPL-3.0-or-later
// TESTBENCH ONLY (lib/u13s, BRIVAL_SLACK): the tile renderer's line time split into its own work and its SDRAM blocking, per
// blocking client, bound into the fx top (core_top of d2_core_top_fx.sv; compiled only by gen_d2.py --rel-profile fx, simulation
// list only, never a synthesis list). README section 17.
//
// Every clk_ram edge of a rendered line (s32_tile_line_scheduler line_start .. line_done) is charged:
//   blocked  p1 is pending (sp_sdram_fx.p1_pend) and the controller is NOT in ST_IDLE and NOT serving p1: split by what it does
//            instead: p0 (V60), p2 (sprite ROM), fbw (framebuffer write / erase job), fbr (normal scanout read), fbu (urgent scanout
//            read), ref (refresh PRE / REF / wait), oth (p3 / p4 / p5 / download write). D = their sum = what sp_sdram_fx's rg_d
//            counts (rg_blk).
//   idle     p1 pending and the controller in ST_IDLE (the registered arbitration cycle).
//   W        = T - D: the line's own work (renderer states and emits, its own transfers, the arbitration cycles).
// Line slack as tb_d2.cpp: next render kick - line done, attributed when the kick arrives; per frame (vbl_start rising edge, the
// FL frame numbers) one line:
//   U13SL f=<frame> lines=<n> min_slack=<s> T= N= W= D= idle= p0= p2= fbw= fbr= fbu= ref= oth= g_p0= g_p2= g_fb= gate=   (the
//         minimum-slack line: T render clk_ram, N p1 bursts, g_* background grants started during it, gate = clk_ram with the guard
//         closed)
//         maxW= maxD= Dsum= p0sum= p2sum= fbsum= refsum= gl= gc= p0h= bgh=   (whole frame: max W / D over its lines, summed blocking
//         by client, lines in which the guard closed, clk_ram closed, clk_ram a p0 / any background request was pending while closed)
//         mgate= p0run= gx=   (review r1 #4: the longest closure of one line, the longest unbroken run of p0 pending while
//         closed, clk_ram closed outside a rendered line (expected 0))
//         ga= mga=   (p0 aging: aged p0 transfers started while closed in the frame, and in one line at most)
//         umin= urun= p0u=   (review r2 R2-1: minimum clk_ram between two urgent scanout grant starts, longest run of fr_urgent high
//         while closed, longest p0-pending run while closed in a line in which fr_urgent was high while closed; -1 = none)
// End of run also: U13SU umin= urun= p0u= over the whole run.
// End of run: U13SH histograms of W and D per line (bins of 64 clk_ram).
// Aggregates only: no address, data or program counter is printed.
module u13s_slack_obs (
    input        clk,
    input        kick, lstart, ldone, vbl,
    input  [4:0] st,
    input  [2:0] grant,
    input        p1_pend, p0_pend, p2_pend, fw_pend, fr_pend, p5_pend,
    input        fb_is_rd, fb_urg, p1_ack,
    input        gate, aged, urg
);
localparam ST_IDLE = 5'd0, ST_DISPATCH = 5'd1, ST_PRE_REF = 5'd10, ST_REF = 5'd11, ST_REFW = 5'd12;
wire in_svc = !(st == ST_IDLE || st == ST_PRE_REF || st == ST_REF || st == ST_REFW);
wire is_ref = (st == ST_PRE_REF || st == ST_REF || st == ST_REFW);
reg  kick_d = 0, ls_d = 0, ld_d = 0, vbl_d = 0, ack_d = 0, open = 0, done_pend = 0;
reg  [4:0] st_d = 0;
longint now = 0, t0 = 0, tdone = 0;
// current line
longint c_n, c_idle, c_p0, c_p2, c_fbw, c_fbr, c_fbu, c_ref, c_oth, c_g0, c_g2, c_gfb, c_gate;
// last completed line (waiting for its slack)
longint l_t, l_n, l_idle, l_p0, l_p2, l_fbw, l_fbr, l_fbu, l_ref, l_oth, l_g0, l_g2, l_gfb, l_gate;
// frame worst line and frame aggregates
longint w_s, w_t, w_n, w_idle, w_p0, w_p2, w_fbw, w_fbr, w_fbu, w_ref, w_oth, w_g0, w_g2, w_gfb, w_gate;
longint f_lines, f_maxw, f_maxd, f_d, f_p0, f_p2, f_fb, f_ref, f_gl, f_gc, f_p0h, f_bgh;
longint f_mgate, f_p0run, f_gx, p0r = 0, f_ga, f_mga, c_ga;
longint u_last = -1, f_umin, f_urun, f_p0u, ur = 0, c_p0r, g_umin = -1, g_urun = 0, g_p0u = -1; reg c_urg;
longint hw [0:127], hd [0:127];
integer frame = 0, i;
function automatic longint dsum(input longint p0, p2, fbw, fbr, fbu, rf, ot); return p0 + p2 + fbw + fbr + fbu + rf + ot; endfunction
task automatic clr_cur(); c_n = 0; c_idle = 0; c_p0 = 0; c_p2 = 0; c_fbw = 0; c_fbr = 0; c_fbu = 0; c_ref = 0; c_oth = 0;
    c_g0 = 0; c_g2 = 0; c_gfb = 0; c_gate = 0; c_ga = 0; c_p0r = 0; c_urg = 0; endtask
task automatic clr_frame(); w_s = 1 << 30; w_t = 0; w_n = 0; w_idle = 0; w_p0 = 0; w_p2 = 0; w_fbw = 0; w_fbr = 0; w_fbu = 0; w_ref = 0;
    w_oth = 0; w_g0 = 0; w_g2 = 0; w_gfb = 0; w_gate = 0; f_lines = 0; f_maxw = 0; f_maxd = 0; f_d = 0; f_p0 = 0; f_p2 = 0; f_fb = 0;
    f_ref = 0; f_gl = 0; f_gc = 0; f_p0h = 0; f_bgh = 0; f_mgate = 0; f_p0run = 0; f_gx = 0; f_ga = 0; f_mga = 0; f_umin = -1; f_urun = 0; f_p0u = -1; endtask
initial begin clr_cur(); clr_frame(); for (i = 0; i < 128; i++) begin hw[i] = 0; hd[i] = 0; end end
always @(posedge clk) begin
    now = now + 1;
    if (gate && p0_pend) begin p0r++; if (p0r > f_p0run) f_p0run = p0r; end else p0r = 0;
    if (gate && !open) f_gx++;
    if (st == ST_DISPATCH && st_d == ST_IDLE && grant == 3'd6 && fb_urg) begin
        if (u_last >= 0) begin
            if (f_umin < 0 || now - u_last < f_umin) f_umin = now - u_last;
            if (g_umin < 0 || now - u_last < g_umin) g_umin = now - u_last;
        end
        u_last = now;
    end
    if (gate && urg) begin ur++; if (ur > f_urun) f_urun = ur; if (ur > g_urun) g_urun = ur; if (open) c_urg = 1; end else ur = 0;
    if (open && p0r > c_p0r) c_p0r = p0r;
    if (open) begin
        if (p1_ack && !ack_d) c_n++;
        if (st == ST_DISPATCH && st_d == ST_IDLE) begin
            if (grant == 3'd0 && gate && aged) c_ga++;
            if (grant == 3'd0) c_g0++; else if (grant == 3'd2) c_g2++; else if (grant == 3'd6) c_gfb++;
        end
        if (gate) begin c_gate++; f_gc++; if (p0_pend) f_p0h++; if (p0_pend || p2_pend || fw_pend || fr_pend || p5_pend) f_bgh++; end
        if (p1_pend && !(in_svc && grant == 3'd1)) begin
            if (st == ST_IDLE) c_idle++;
            else if (is_ref) c_ref++;
            else case (grant)
                3'd0: c_p0++;
                3'd2: c_p2++;
                3'd6: if (!fb_is_rd) c_fbw++; else if (fb_urg) c_fbu++; else c_fbr++;
                default: c_oth++;
            endcase
        end
    end
    // tb_d2.cpp order: kick (attributes the previous line's slack), line start, line done, vblank
    if (kick && !kick_d && done_pend) begin
        longint s, d, w;
        s = now - tdone; done_pend = 0;
        d = dsum(l_p0, l_p2, l_fbw, l_fbr, l_fbu, l_ref, l_oth); w = l_t - d;
        f_lines++; f_d += d; f_p0 += l_p0; f_p2 += l_p2; f_fb += l_fbw + l_fbr + l_fbu; f_ref += l_ref; if (l_gate > 0) f_gl++; if (l_gate > f_mgate) f_mgate = l_gate;
        if (w > f_maxw) f_maxw = w; if (d > f_maxd) f_maxd = d;
        hw[w / 64 > 127 ? 127 : w / 64]++; hd[d / 64 > 127 ? 127 : d / 64]++;
        if (s < w_s) begin
            w_s = s; w_t = l_t; w_n = l_n; w_idle = l_idle; w_p0 = l_p0; w_p2 = l_p2; w_fbw = l_fbw; w_fbr = l_fbr; w_fbu = l_fbu;
            w_ref = l_ref; w_oth = l_oth; w_g0 = l_g0; w_g2 = l_g2; w_gfb = l_gfb; w_gate = l_gate;
        end
    end
    if (lstart && !ls_d) begin open = 1; t0 = now; clr_cur(); end
    if (ldone && !ld_d && open) begin
        open = 0; tdone = now; done_pend = 1; f_ga += c_ga; if (c_ga > f_mga) f_mga = c_ga;
        if (c_urg) begin if (c_p0r > f_p0u) f_p0u = c_p0r; if (c_p0r > g_p0u) g_p0u = c_p0r; end
        l_t = now - t0; l_n = c_n; l_idle = c_idle; l_p0 = c_p0; l_p2 = c_p2; l_fbw = c_fbw; l_fbr = c_fbr; l_fbu = c_fbu; l_ref = c_ref;
        l_oth = c_oth; l_g0 = c_g0; l_g2 = c_g2; l_gfb = c_gfb; l_gate = c_gate;
    end
    if (vbl && !vbl_d) begin
        frame++;
        if (f_lines > 0)
            $display("U13SL f=%0d lines=%0d min_slack=%0d T=%0d N=%0d W=%0d D=%0d idle=%0d p0=%0d p2=%0d fbw=%0d fbr=%0d fbu=%0d ref=%0d oth=%0d g_p0=%0d g_p2=%0d g_fb=%0d gate=%0d maxW=%0d maxD=%0d Dsum=%0d p0sum=%0d p2sum=%0d fbsum=%0d refsum=%0d gl=%0d gc=%0d p0h=%0d bgh=%0d mgate=%0d p0run=%0d gx=%0d ga=%0d mga=%0d umin=%0d urun=%0d p0u=%0d",
                frame, f_lines, w_s, w_t, w_n, w_t - dsum(w_p0, w_p2, w_fbw, w_fbr, w_fbu, w_ref, w_oth), dsum(w_p0, w_p2, w_fbw, w_fbr, w_fbu, w_ref, w_oth),
                w_idle, w_p0, w_p2, w_fbw, w_fbr, w_fbu, w_ref, w_oth, w_g0, w_g2, w_gfb, w_gate, f_maxw, f_maxd, f_d, f_p0, f_p2, f_fb, f_ref,
                f_gl, f_gc, f_p0h, f_bgh, f_mgate, f_p0run, f_gx, f_ga, f_mga, f_umin, f_urun, f_p0u);
        clr_frame();
    end
    kick_d <= kick; ls_d <= lstart; ld_d <= ldone; vbl_d <= vbl; ack_d <= p1_ack; st_d <= st;
end
final begin
    $write("U13SH W64"); for (i = 0; i < 128; i++) if (hw[i] != 0) $write(" %0d:%0d", i * 64, hw[i]); $write("\n");
    $display("U13SU umin=%0d urun=%0d p0u=%0d", g_umin, g_urun, g_p0u);
    $write("U13SH D64"); for (i = 0; i < 128; i++) if (hd[i] != 0) $write(" %0d:%0d", i * 64, hd[i]); $write("\n");
end
endmodule

bind core_top u13s_slack_obs u13s (   // core_top = the fx top's module (d2_core_top_fx.sv); this file is in the fx simulation list only
    .clk(clk_ram), .kick(core.tm_render_kick), .lstart(core.line_start_r), .ldone(core.tm_line_done), .vbl(core.vbl_start),
    .st(sdram.state), .grant(sdram.grant), .p1_pend(sdram.p1_pend), .p0_pend(sdram.p0_pend), .p2_pend(sdram.p2_pend),
    .fw_pend(sdram.fw_pend), .fr_pend(sdram.fr_pend), .p5_pend(sdram.p5_pend), .fb_is_rd(sdram.fb_is_rd), .fb_urg(sdram.fb_urg),
    .p1_ack(sdram.p1_ack), .gate(sdram.rg_gate), .aged(sdram.rg_p0aged), .urg(sdram.fr_urgent)
);
