// SPDX-License-Identifier: GPL-3.0-or-later
// Alien3 external-SRAM feasibility monitor v2 (SIMULATION ONLY; included inside module d2_tb; active with +a3traffic).
// Revised after Codex A3-SR round 1 (findings 1-6, 10): every counter has ONE writer (its own clock domain); each domain reports its
// own per-frame line at its own detection of the vblank-start pulse; engine traffic counts CONSUMED responses, not state occupancy.
//
// Engine (clk_ram = ic.core.clk_ram): s32_sprite consumes slist_data (registered, one clock after its address) in R_FETCHW (list
// words, 8 per entry), R_INDTABW (indirect-table words) and R_RAMDATAW (pixel words, 8 per 16-byte line). A consumed response is
// one clk_ram cycle in one of those three states; its address is slist_addr of the PREVIOUS cycle. Each is classified by the route
// the window gave that address on its sampling clock: M mapped (window hit), F first-allocation forwarding, Z page never written
// with non-zero data (a read the window answers 0000 legitimately), X otherwise (data a full RAM would return; the window loses it).
// A per-frame FNV-1a hash of the consumed (address, data) stream lets two runs (window / full RAM) be compared frame by frame.
// Frame protocol (engine): vblank_rise while rs != R_IDLE (launch deferred), launch = R_DELAY exit, R_DONE entry, return to
// R_IDLE, and at every present_rise whether ready_valid was set (a completion on that same edge is too late).
// CPU / work RAM (clk_sys = ic.core.clk_sys): CPU sprite-RAM bus requests (rising edge of the write qualifier; the existing read
// strobe), external SRAM controller starts (n_reads / n_writes deltas) and busy clocks (st != S_IDLE).
// +a3trace_from=<frame> +a3trace_to=<frame>: within that engine-frame range, a timestamped event trace (one line per event; time =
// tc, a clk_ram cycle counter written only by the clk_ram process, read by the clk_sys process: +-1 clk_ram on simultaneous edges):
//   T E <tc> <kind L|I|R> <addr hex> <data hex> <route>      engine consumed response
//   T C <tc> <W|R> <addr hex> <be>                           CPU sprite-RAM bus request
//   T S <tc> <R|W> <addr hex>                                external SRAM controller start (owner: work RAM path)
//   T F <tc> <event>                                         frame events (vbl, vbl_busy, launch, done, idle, present <ready>)
// Engine state numbers = s32_sprite's rs enum order (R_IDLE 0, R_DELAY 23, R_FETCHW 7, R_INDTABW 12, R_RAMDATAW 18, R_DONE 22).
`ifdef S32_REL   // A3-IMP r1 #5: the objects it observes exist only in the rel build
bit a3t_on = 1'b0;
int a3_tr_from = -1, a3_tr_to = -1;
initial begin
    a3t_on = $test$plusargs("a3traffic");
    void'($value$plusargs("a3trace_from=%d", a3_tr_from));
    void'($value$plusargs("a3trace_to=%d", a3_tr_to));
end
// ---------------------------------------------------------------- clk_ram domain (engine): single writer of every e_* counter
longint tc = 0;
int     e_frame = 0;
bit     e_vbl_d = 1'b0;
int     e_rs, e_rs_d = 0;
logic [15:0] e_addr_d = 16'h0;
bit     e_vb_d = 1'b0, e_fw_d = 1'b0, e_dem_d = 1'b0;
longint e_cons[3], e_route[5], e_vbl_busy, e_launch_t, e_done_t, e_idle_t, e_present, e_present_late;
longint e_render_cyc, e_delay_cyc, e_erase_cyc, e_busy_cyc, e_last_launch;
longint e_stall_cyc = 0, e_vrise_busy = 0, e_tot_stall = 0, e_tot_vrise_busy = 0;
longint e_tot_cons[3], e_tot_route[5], e_tot_vbl_busy = 0, e_tot_present = 0, e_tot_late = 0, e_max_launch_done = 0;
bit [63:0] e_hash;
bit     e_tr;
bit     e_pres_d = 1'b0;
// A3-IMP r1 #9: command outcome and presentation slack (per frame): publishable completions (R_DONE left with publish_on_done),
// unpublished ones (abandoned list / multi-32), framebuffer-drain clocks in R_DONE, and the clk_ram cycles a published frame waited
// for its presentation (min / max; -1 = none)
longint e_pub = 0, e_unpub = 0, e_drain = 0, e_pub_t = -1, e_slack_min = -1, e_slack_max = -1;
longint e_tot_pub = 0, e_tot_unpub = 0, e_tot_slack_min = -1;
initial begin
    for (int k = 0; k < 3; k++) begin e_cons[k] = 0; e_tot_cons[k] = 0; end
    for (int k = 0; k < 5; k++) begin e_route[k] = 0; e_tot_route[k] = 0; end
    e_vbl_busy = 0; e_launch_t = -1; e_done_t = -1; e_idle_t = -1; e_present = 0; e_present_late = 0;
    e_render_cyc = 0; e_delay_cyc = 0; e_erase_cyc = 0; e_busy_cyc = 0; e_last_launch = -1; e_hash = 64'hcbf29ce484222325;
end
function automatic bit [63:0] fnv(input bit [63:0] h, input logic [31:0] v);
    bit [63:0] x; x = h;
    for (int b = 0; b < 4; b++) begin x = x ^ 64'(v[8*b +: 8]); x = x * 64'h100000001b3; end
    return x;
endfunction
always @(posedge ic.core.clk_ram) if (a3t_on) begin
    tc++;
    e_rs = int'(ic.core.sprite.rs);
    e_tr = (a3_tr_from >= 0) && (e_frame >= a3_tr_from) && (e_frame <= a3_tr_to);
    // consumed responses: the data of the address presented in the previous EXECUTED cycle (A3-IMP r1 #8: a stalled cycle neither
    // consumes nor moves the owed address, exactly as u1_spr_eng_if's areq)
    if ((e_rs == 7 || e_rs == 12 || e_rs == 18) && !ic.core.sprite.slist_stall) begin   // v3: a stalled W cycle consumes nothing
        int kind, route;
        kind  = (e_rs == 7) ? 0 : (e_rs == 12) ? 1 : 2;
        route = ic.core.spr_ext ? 4 : e_vb_d ? 0 : e_fw_d ? 1 : !e_dem_d ? 2 : 3;   // 4 = E: the external sprite RAM
        e_cons[kind]++; e_route[route]++;
        e_hash = fnv(e_hash, {e_addr_d, ic.core.sprite.slist_data});
        if (e_tr) $display("T E %0d %s %04x %04x %s", tc, kind == 0 ? "L" : kind == 1 ? "I" : "R", e_addr_d, ic.core.sprite.slist_data,
                           route == 0 ? "M" : route == 1 ? "F" : route == 2 ? "Z" : route == 3 ? "X" : "E");
    end
    if (!ic.core.sprite.slist_stall) e_addr_d <= ic.core.sprite.slist_addr;
    e_vb_d   <= ic.core.sprite_ram.vb;
    e_fw_d   <= ic.core.sprite_ram.alloc && (ic.core.sprite_ram.address_a == ic.core.sprite_ram.address_b);
    e_dem_d  <= ic.core.sprite_ram.pg_dem[ic.core.sprite.slist_addr[15:10]];
    // frame protocol
    if (ic.core.sprite.slist_stall) e_stall_cyc++;                                     // v3: external-mode fetch stalls
    if (ic.core.sprite.vblank_rise && e_rs != 0) e_vrise_busy++;                       // v3 (Codex A3-SR r2 #1): busy at the launch edge
    if (e_rs != 0) e_busy_cyc++;
    if (e_rs == 23) e_delay_cyc++;
    if (e_rs == 3 || e_rs == 4) e_erase_cyc++;
    if (e_rs_d == 23 && e_rs != 23) begin e_launch_t = tc; e_last_launch = tc; if (e_tr) $display("T F %0d launch", tc); end
    if (e_rs == 22 && e_rs_d != 22) begin e_done_t = tc; if (e_tr) $display("T F %0d done", tc);
        if (e_last_launch >= 0 && tc - e_last_launch > e_max_launch_done) e_max_launch_done = tc - e_last_launch; end
    if (e_rs == 0 && e_rs_d != 0) begin e_idle_t = tc; if (e_tr) $display("T F %0d idle", tc); end
    // presentation first (Codex A3-IMP r2 #5): on an edge that presents the ready buffer AND publishes a new one, the slack belongs to
    // the buffer being presented (published at the previous e_pub_t)
    if (ic.core.sprite.present_rise && !e_pres_d && ic.core.sprite.ready_valid && e_pub_t >= 0) begin
        longint sl; sl = tc - e_pub_t;
        if (e_slack_min < 0 || sl < e_slack_min) e_slack_min = sl; if (sl > e_slack_max) e_slack_max = sl;
    end
    if (e_rs == 22) begin
        if (ic.core.sprite.fb_busy) e_drain++;
        else if (ic.core.sprite.publish_on_done) begin e_pub++; e_pub_t = tc; end else e_unpub++;
    end
    e_pres_d <= ic.core.sprite.present_rise;
    if (ic.core.sprite.present_rise && !e_pres_d) begin
        e_present++; if (!ic.core.sprite.ready_valid) e_present_late++;
        if (e_tr) $display("T F %0d present %0d", tc, ic.core.sprite.ready_valid);
    end
    e_rs_d = e_rs;
    // frame boundary in this domain: rising edge of the clk_sys vblank-start pulse, seen on clk_ram
    if (ic.core.vbl_start && !e_vbl_d) begin
        if (e_rs != 0) begin e_vbl_busy++; if (e_tr) $display("T F %0d vbl_busy", tc); end else if (e_tr) $display("T F %0d vbl", tc);
        $display("A3E f=%0d list=%0d ind=%0d ram=%0d route_M=%0d route_F=%0d route_Z=%0d route_X=%0d route_E=%0d busy=%0d delay=%0d erase=%0d vbl_busy=%0d present=%0d present_late=%0d launch_to_done=%0d stall=%0d vrise_busy=%0d pub=%0d unpub=%0d drain=%0d slack_min=%0d slack_max=%0d hash=%016x",
            e_frame, e_cons[0], e_cons[1], e_cons[2], e_route[0], e_route[1], e_route[2], e_route[3], e_route[4], e_busy_cyc, e_delay_cyc, e_erase_cyc,
            e_vbl_busy, e_present, e_present_late, (e_launch_t >= 0 && e_done_t >= e_launch_t) ? e_done_t - e_launch_t : -1, e_stall_cyc, e_vrise_busy,
            e_pub, e_unpub, e_drain, e_slack_min, e_slack_max, e_hash);
        e_tot_pub += e_pub; e_tot_unpub += e_unpub;
        if (e_slack_min >= 0 && (e_tot_slack_min < 0 || e_slack_min < e_tot_slack_min)) e_tot_slack_min = e_slack_min;
        e_pub = 0; e_unpub = 0; e_drain = 0; e_slack_min = -1; e_slack_max = -1;
        e_tot_stall += e_stall_cyc; e_tot_vrise_busy += e_vrise_busy; e_stall_cyc = 0; e_vrise_busy = 0;
        for (int k = 0; k < 3; k++) begin e_tot_cons[k] += e_cons[k]; e_cons[k] = 0; end
        for (int k = 0; k < 5; k++) begin e_tot_route[k] += e_route[k]; e_route[k] = 0; end
        e_tot_vbl_busy += e_vbl_busy; e_tot_present += e_present; e_tot_late += e_present_late;
        e_vbl_busy = 0; e_present = 0; e_present_late = 0; e_busy_cyc = 0; e_delay_cyc = 0; e_erase_cyc = 0;
        e_launch_t = -1; e_done_t = -1; e_hash = 64'hcbf29ce484222325;
        e_frame++;
    end
    e_vbl_d <= ic.core.vbl_start;
end
// ---------------------------------------------------------------- clk_sys domain (CPU, work RAM): single writer of every s_* counter
int     s_frame = 0;
longint s_cw = 0, s_cr = 0, s_busy = 0, s_r0 = 0, s_w0 = 0, s_tot_cw = 0, s_tot_cr = 0;
bit     s_sw_d = 1'b0;
int     s_st_d = 0;
longint s_g0 [0:3]; longint s_cwait = 0, s_cwait_max = 0, s_cw_run = 0, s_ret0 = 0;
longint s_xr = 0, s_xw = 0, s_rw_own [0:3], s_rw_run = 0, s_rw_max = 0, s_tot_rw_own [0:3];   // external mode: work reads / writes, read wait by owner
initial for (int k = 0; k < 4; k++) begin s_g0[k] = 0; s_rw_own[k] = 0; s_tot_rw_own[k] = 0; end
always @(posedge ic.core.clk_sys) if (a3t_on) begin
    bit sw, sr, tr;
    sw = ic.core.m_req && ic.core.m_we && ic.core.sel_sprram;
    sr = ic.core.m_req && !ic.core.m_we && ic.core.sel_sprram && !ic.core.spr_rd_d;
    tr = (a3_tr_from >= 0) && (s_frame >= a3_tr_from) && (s_frame <= a3_tr_to);
    if (sw && !s_sw_d) begin s_cw++; if (tr) $display("T C %0d W %04x %0d", tc, ic.core.A[16:1], ic.core.m_be); end
    if (sr) begin s_cr++; if (tr) $display("T C %0d R %04x 3", tc, ic.core.A[16:1]); end
    s_sw_d <= sw;
    if (ic.u1_sext ? (int'(ic.sram_arb.st) != 0) : (int'(ic.sram_port.st) != 0)) s_busy++;   // A3-IMP r1 #8: the controller that owns the pins
    if (ic.xa_done[0]) begin if (ic.xa_we[0]) s_xw++; else s_xr++; end
    if (ic.xa_req[0] && !ic.xa_we[0] && !ic.xa_done[0]) begin s_rw_own[ic.xa_owner]++; s_rw_run++; if (s_rw_run > s_rw_max) s_rw_max = s_rw_run; end else s_rw_run = 0;
    if (ic.xa_req[1] && !ic.xa_done[1]) begin s_cwait++; s_cw_run++; if (s_cw_run > s_cwait_max) s_cwait_max = s_cw_run; end else s_cw_run = 0;
    if (tr && s_st_d == 0 && int'(ic.sram_port.st) != 0)
        $display("T S %0d %s %05x", tc, (int'(ic.sram_port.st) == 1) ? "R" : "W", ic.sram_a);   // the pins (A16 = bank, r2 #5)
    s_st_d = int'(ic.sram_port.st);
    if (ic.core.vbl_start && ic.u1_gunm) $display("A3G f=%0d adc=%02x %02x %02x %02x p1a=%02x p2a=%02x svc12=%02x", s_frame,
        ic.adc_ch[0], ic.adc_ch[1], ic.adc_ch[2], ic.adc_ch[3], ic.gn_p1a, ic.gn_p2a, ic.gn_svc12);   // Alien3 gun inputs as the game reads them
    if (ic.core.vbl_start) begin
        $display("A3S f=%0d spr_cpu_wr=%0d spr_cpu_rd=%0d wram_rd=%0d wram_wr=%0d wram_busy=%0d arb_work=%0d arb_spr=%0d arb_eng=%0d arb_init=%0d spr_wait=%0d spr_wait_max=%0d rdwait_self=%0d rdwait_sprcpu=%0d rdwait_eng=%0d rdwait_idle=%0d rdwait_max=%0d retired=%0d",
            s_frame, s_cw, s_cr, ic.u1_sext ? s_xr : ic.sram_port.n_reads - s_r0, ic.u1_sext ? s_xw : ic.sram_port.n_writes - s_w0, s_busy,
            ic.xa_ngrant[0] - s_g0[0], ic.xa_ngrant[1] - s_g0[1], ic.xa_ngrant[2] - s_g0[2], ic.xa_ngrant[3] - s_g0[3], s_cwait, s_cwait_max,
            s_rw_own[0], s_rw_own[1], s_rw_own[2], s_rw_own[3], s_rw_max,
            ic.core.v60.core.obs.retired - s_ret0);
        for (int k = 0; k < 4; k++) s_g0[k] = ic.xa_ngrant[k];
        s_cwait = 0; s_cwait_max = 0; s_ret0 = ic.core.v60.core.obs.retired;
        for (int k = 0; k < 4; k++) begin s_tot_rw_own[k] += s_rw_own[k]; s_rw_own[k] = 0; end
        s_xr = 0; s_xw = 0; s_rw_max = 0;
        s_tot_cw += s_cw; s_tot_cr += s_cr; s_cw = 0; s_cr = 0; s_busy = 0;
        s_r0 = ic.sram_port.n_reads; s_w0 = ic.sram_port.n_writes;
        s_frame++;
    end
end
final if (a3t_on) begin
    $display("A3ESUM frames=%0d list=%0d ind=%0d ram=%0d route_M=%0d route_F=%0d route_Z=%0d route_X=%0d route_E=%0d vbl_busy=%0d present=%0d present_late=%0d max_launch_to_done=%0d stall=%0d vrise_busy=%0d pub=%0d unpub=%0d slack_min=%0d",
        e_frame, e_tot_cons[0], e_tot_cons[1], e_tot_cons[2], e_tot_route[0], e_tot_route[1], e_tot_route[2], e_tot_route[3], e_tot_route[4],
        e_tot_vbl_busy, e_tot_present, e_tot_late, e_max_launch_done, e_tot_stall, e_tot_vrise_busy, e_tot_pub, e_tot_unpub, e_tot_slack_min);
    $display("A3WSUM work_read_wait_clk self=%0d sprite_cpu=%0d engine=%0d idle_or_init=%0d", s_tot_rw_own[0], s_tot_rw_own[1], s_tot_rw_own[2], s_tot_rw_own[3]);
    $display("A3XSUM work_if_overlap=%0d arb_init=%0d init_done=%0d", ic.xw_overlap, ic.xa_ngrant[3], ic.sx_init_done);
    $display("A3SSUM frames=%0d spr_cpu_wr=%0d spr_cpu_rd=%0d", s_frame, s_tot_cw, s_tot_cr);
end
`endif
