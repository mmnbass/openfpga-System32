// SPDX-License-Identifier: GPL-3.0-or-later
// PROF std2 (lib/ana): SIMULATION-ONLY observer of the real V25 (upstream s32_v25_cpu), bound into it (gen_d2.py --rel-profile std2,
// simulation file list only). Drives nothing. One line per video frame (the core's vbl_start, as the V60 monitor's VBLSTART):
//   V25F f=<frame> ce=<V25 clock enables> ins=<instructions started> romwait=<enables spent waiting for a program / data ROM response>
//        miss=<cache-line fetches over SDRAM port 5> lat_sum=<their clk_v25 cycles from request to response> lat_max=<...>
//        mbw=<V60 mailbox writes> mbr=<V60 mailbox reads>
// and at the end (final) the instruction-start IP histogram's 24 most frequent IPs (private run logs only; the idle loop for the
// effective-speed comparison with MAME) and the latency histogram.
// Since the STD2-1 V25-speed questions (coordinator 2026-12-18), also (private run logs only; values are game data, never committed):
//   V25H f=<frame> <ip>:<n> ...      every instruction-start IP of the frame with its count (poll loop vs work, per PC, against MAME)
//   MBV f= t= R|W o= v=              each V60 access to the logged mailbox ranges (V60 offsets 0x000-0x03F status, 0x0A0-0x0BF results,
//                                    0x100-0x11F handshake, 0x800-0x80F commands; o = V60 byte offset A[11:0], v = the byte), t = clk_sys
//   M25 f= t= o= v=                  each V25 write to those ranges, by byte (results / handshake / commands: every write; status: when
//                                    the byte changes); per frame "M25N f= n=" = all V25 mailbox writes
// Effective speed: enables not spent in ROM waits / all enables (the core's 10.000614 MHz cadence is upstream's; the s80x86 cycle
// counts per instruction are upstream's contract, documented against MAME separately).
module std2_v25_obs (
    input wire        clk_v25,
    input wire        rst_v25,
    input wire        core_ce,
    input wire        core_reset,
    input wire        do_ni,
    input wire [15:0] ip,
    input wire [3:0]  bus_state,
    input wire        rom_req,       // cache_rom_req (clk_v25 pulse)
    input wire        rom_ack,       // cache_rom_ack (clk_v25 pulse)
    input wire        clk,           // clk_sys
    input wire        cs,
    input wire        we,
    input wire [11:1] addr,          // V60 side
    input wire  [7:0] wdata,
    input wire  [7:0] rdata,
    input wire        dp_wren,       // V25 side (clk_v25)
    input wire  [9:0] dp_addr,
    input wire [15:0] dp_wdata,
    input wire  [1:0] dp_be
);
longint ce_n = 0, ins_n = 0, wait_n = 0, miss_n = 0, lat_sum = 0, mbw = 0, mbr = 0;
longint t_ce = 0, t_ins = 0, t_wait = 0, t_miss = 0, t_lat = 0;
int lat_max = 0, lat_c = 0, frame = 0; bit pend = 0;
int lat_h [0:127];
int iph [0:65535];
initial begin for (int i = 0; i < 128; i++) lat_h[i] = 0; for (int i = 0; i < 65536; i++) iph[i] = 0; end
always @(posedge clk_v25) if (!rst_v25 && !core_reset) begin
    if (core_ce) begin
        ce_n++;
        if (bus_state == 4'd1 || bus_state == 4'd3) wait_n++;   // BUS_I_ROM_WAIT / BUS_D_ROM_WAIT
        if (do_ni) begin ins_n++; iph[ip]++; end
    end
    if (pend) lat_c++;
    if (rom_req) begin pend <= 1'b1; lat_c = 0; miss_n++; end
    if (rom_ack && pend) begin pend <= 1'b0; lat_sum += lat_c; if (lat_c > lat_max) lat_max = lat_c; lat_h[lat_c > 127 ? 127 : lat_c]++; end
end
// ---- per-frame IP histogram, mailbox value log
int iphf [int];
longint tsys = 0;   // clk_sys cycles since the start of simulation
always @(posedge clk) tsys <= tsys + 1;
always @(posedge clk_v25) if (!rst_v25 && !core_reset && core_ce && do_ni) iphf[int'(ip)]++;
function automatic bit logged(input int o);   // V60 byte offset
    return (o < 'h40) || (o >= 'hA0 && o < 'hC0) || (o >= 'h100 && o < 'h120) || (o >= 'h800 && o < 'h810);
endfunction
reg [7:0] last25 [0:2047];
initial for (int i = 0; i < 2048; i++) last25[i] = 8'hxx;
int n25 = 0;
always @(posedge clk_v25) if (dp_wren) begin
    for (int l = 0; l < 2; l++) if (dp_be[l]) begin
        int o; logic [7:0] v; o = 2 * (2 * int'(dp_addr) + l); v = dp_wdata[8*l +: 8]; n25++;
        if (logged(o) && (o >= 'h40 || last25[o >> 1] !== v)) $display("M25 f=%0d t=%0d o=%03x v=%02x", frame, tsys, o, v);
        last25[o >> 1] = v;
    end
end
reg mb_cs_q = 1'b0; reg mb_we_q = 1'b0; reg [11:1] mb_a_q = 0; reg [7:0] mb_w_q = 0;
always @(posedge clk) begin
    mb_cs_q <= cs; mb_we_q <= we; mb_a_q <= addr; mb_w_q <= wdata;
    if (mb_cs_q && !cs && logged(2 * int'(mb_a_q)))   // end of the access: a read's byte is on rdata
        $display("MBV f=%0d t=%0d %s o=%03x v=%02x", frame, tsys, mb_we_q ? "W" : "R", 2 * int'(mb_a_q), mb_we_q ? mb_w_q : rdata);
end
reg cs_q = 1'b0, vbl_q = 1'b0;
always @(posedge clk) begin
    cs_q <= cs;
    if (cs && !cs_q) begin if (we) mbw++; else mbr++; end
    vbl_q <= $root.d2_tb.ic.core.vbl_start;
    if ($root.d2_tb.ic.core.vbl_start && !vbl_q) begin
        frame++;
        $display("V25F f=%0d ce=%0d ins=%0d romwait=%0d miss=%0d lat_sum=%0d lat_max=%0d mbw=%0d mbr=%0d", frame, ce_n - t_ce, ins_n - t_ins,
                 wait_n - t_wait, miss_n - t_miss, lat_sum - t_lat, lat_max, mbw, mbr);
        begin string sl; sl = ""; foreach (iphf[k]) sl = {sl, $sformatf(" %04x:%0d", k, iphf[k])}; $display("V25H f=%0d%s", frame, sl); iphf.delete(); end
        $display("M25N f=%0d n=%0d", frame, n25); n25 = 0;
        t_ce = ce_n; t_ins = ins_n; t_wait = wait_n; t_miss = miss_n; t_lat = lat_sum; lat_max = 0; mbw = 0; mbr = 0;
    end
end
final begin
    int top_ip [0:23]; int top_n [0:23];
    $display("V25END ce=%0d ins=%0d romwait=%0d miss=%0d lat_sum=%0d", ce_n, ins_n, wait_n, miss_n, lat_sum);
    for (int k = 0; k < 24; k++) begin top_n[k] = 0; top_ip[k] = -1; end
    for (int i = 0; i < 65536; i++) if (iph[i] > top_n[23]) begin
        int j; j = 23; while (j > 0 && iph[i] > top_n[j - 1]) begin top_n[j] = top_n[j - 1]; top_ip[j] = top_ip[j - 1]; j--; end
        top_n[j] = iph[i]; top_ip[j] = i;
    end
    for (int k = 0; k < 24; k++) if (top_ip[k] >= 0) $display("V25IP %04x %0d", top_ip[k], top_n[k]);
    for (int i = 0; i < 128; i++) if (lat_h[i] != 0) $display("V25LAT %0d %0d", i, lat_h[i]);
end
endmodule
bind s32_v25_cpu_std2 std2_v25_obs v25obs (.clk_v25(clk_v25), .rst_v25(rst_v25), .core_ce(core_ce), .core_reset(core_reset),
    .do_ni(cpu.do_next_instruction), .ip(cpu.ip_current), .bus_state(bus_state), .rom_req(cache_rom_req), .rom_ack(cache_rom_ack),
    .clk(clk), .cs(cs), .we(we), .addr(addr), .wdata(wdata), .rdata(rdata),
    .dp_wren(dpram_cpu_wren), .dp_addr(dpram_cpu_addr), .dp_wdata(dpram_cpu_wdata), .dp_be(dpram_cpu_byteena));
