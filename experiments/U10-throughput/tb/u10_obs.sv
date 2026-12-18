// SPDX-License-Identifier: GPL-3.0-or-later
// TESTBENCH ONLY (lib/u10, U10 stage 1): cost breakdown of V2's clk_sys cycles per first opcode byte, bound into the fx core variant
// (s32_core_d2_fx; compiled only by gen_d2.py --rel-profile fx, simulation list only, never a synthesis list).
//
// Every clk_sys edge (the microsequencer has ce = 1) after reset is charged to the instruction current in E0 (the one started by the
// last opcode dispatch, adv && cw.NXT == 5, as v2_sim_observer), in this priority:
//   bus    v2_core.data_busy (= v2_bus.want_d): the whole pipeline is frozen on a data access, from the issue of the bus operation
//          until the adapter's acknowledge is consumed; split by the class of the data address (v2_bus.mar[23:0]):
//          rom (< 0x200000, 0xFxxxxx), wram (0x2xxxxx), vid (0x3xxxxx tile / text VRAM, 0x4xxxxx sprite RAM, 0x6xxxxx palette and
//          mixer), oth (everything else: I/O, interrupt controller, sprite control, shared RAM, comms, protection)
//   iter   v2_core.sh_busy (iterative shifter) or a microcode self-wait on condition 9 (multiply / divide)
//   fetch  v2_core.fetch_short (frozen: the queue holds fewer bytes than the step consumes) or a microcode self-wait on condition 7
//          (whole short instruction queued) or 27 (decode-ready poll): starved by instruction fetch
//   step   every other cycle: microcode steps
// Also per opcode: data accesses accepted by the bus adapter by size (byte / half / word; unaligned = address bit 0 set with size >
// byte) and 16-bit board cycles (rising edges of m_req), charged to the instruction current in E0 when they are seen.
// Frames: rising edges of the core's vbl_start after reset (the testbench's FL frame numbers count the same event).
// Output: with +u10blk=<N> (N frames, default 0 = off) one table per block of N frames:
//     U10B <first frame> <last frame + 1> retired=<obs retired count at the block start> cycles=<clk_sys>
//     U10O op=<xx> n= cyc= step= iter= fetch= b_rom= b_wram= b_vid= b_oth= a_b= a_h= a_w= a_un= c16=     (opcodes with n or cyc > 0)
// Aggregates by opcode only: no program counter, address or data value is printed.
`include "v2_pkg.svh"
module u10_obs (
    input             clk,
    input             rst,
    input             adv,
    input  [`CW_W-1:0] cw,
    input      [11:0] upc,
    input      [31:0] ucond,
    input       [7:0] op_now,
    input             data_busy,
    input             sh_busy,
    input             fetch_short,
    input      [31:0] mar,
    input             vbl,
    input      [31:0] retired,
    // bus adapter (s32_v60_bus / s32_v60_bus_fm instance vbus)
    input       [1:0] bst,         // vbus state (0 I_IDLE, 1 I_CYC, 2 I_WAIT)
    input       [1:0] size_r,      // vbus latched size / address bit 0 of the accepted access
    input             a0_r,
    input             m_req,
    input      [23:0] mode_entry   // v2_decode's mode-table output (desc, uaddr), sampled at a mode dispatch (step profile only)
);
integer blk = 0;
initial if (!$value$plusargs("u10blk=%d", blk)) blk = 0;
longint n [0:255], cyc [0:255], st [0:255], it [0:255], fe [0:255], br [0:255], bw [0:255], bv [0:255], bo [0:255];
longint ab [0:255], ah [0:255], aw [0:255], au [0:255], c16 [0:255];
integer cur = -1;                  // opcode of the instruction current in E0 (-1 before the first dispatch)
integer frame = 0, f0 = 0;
longint bcyc = 0;
reg     vbl_d = 1'b0, m_req_d = 1'b0;
reg [1:0] bst_d = 2'd0;
wire    accept = bst_d == 2'd0 && bst == 2'd1;   // the adapter accepted an access at the previous edge
integer k;
wire [4:0] csel = {cw[`CW_COND_HI], cw[`CW_COND]};
wire self_wait = adv && cw[`CW_NXT] == 3'd2 && cw[`CW_JADDR] == upc && (ucond[csel] ^ cw[`CW_CPOL]);
wire md_wait = self_wait && csel == 5'd9;
wire fetch_wait = self_wait && (csel == 5'd7 || csel == 5'd27);
wire [23:0] ma = mar[23:0];
wire [1:0] mcls = (ma < 24'h200000 || ma[23:20] == 4'hF) ? 2'd0 : (ma[23:20] == 4'h2) ? 2'd1 :
                  (ma[23:20] == 4'h3 || ma[23:20] == 4'h4 || ma[23:20] == 4'h6) ? 2'd2 : 2'd3;
task automatic clear;
    for (k = 0; k < 256; k++) begin
        n[k] = 0; cyc[k] = 0; st[k] = 0; it[k] = 0; fe[k] = 0; br[k] = 0; bw[k] = 0; bv[k] = 0; bo[k] = 0;
        ab[k] = 0; ah[k] = 0; aw[k] = 0; au[k] = 0; c16[k] = 0;
    end
    bcyc = 0;
endtask
task automatic dump(input integer fa, input integer fb);
    $display("U10B %0d %0d retired=%0d cycles=%0d", fa, fb, retired, bcyc);
    for (k = 0; k < 256; k++)
        if (n[k] != 0 || cyc[k] != 0)
            $display("U10O op=%02x n=%0d cyc=%0d step=%0d iter=%0d fetch=%0d b_rom=%0d b_wram=%0d b_vid=%0d b_oth=%0d a_b=%0d a_h=%0d a_w=%0d a_un=%0d c16=%0d",
                     k[7:0], n[k], cyc[k], st[k], it[k], fe[k], br[k], bw[k], bv[k], bo[k], ab[k], ah[k], aw[k], au[k], c16[k]);
endtask
initial clear();
// ---- U10 step profile (+u10ph=<first frame>:<last frame + 1>, off by default). Inside the window, per instruction:
//   every STEP cycle (class `step` above) is counted under (opcode, root, upc): root = the target of the outermost microcode call
//   in progress (0 at top level; the call stack is tracked from NXT 3 / 4, reset at each opcode dispatch). A post-processor maps
//   root and upc to routines with the builder's symbol table (phases).
//   for the opcodes in the mode-pair set (1b 2d 1d f3 b8 c6): per instruction the mode-table entries of its first two mode
//   dispatches (NXT 6), m1 / m2 (0 = none), with the instruction's step and total cycles.
// Output at the end: U10P op= root= upc= st=   and   U10M op= m1= m2= n= st= cyc=   (microcode addresses and mode-table
// descriptors only; no program counter, address or data value).
integer ph0 = 0, ph1 = 0;
string  phs;
initial if ($value$plusargs("u10ph=%s", phs)) void'($sscanf(phs, "%d:%d", ph0, ph1));
longint pst [int unsigned];
longint mn [longint], mst [longint], mcy [longint];
integer depth = 0, nmd = 0;
reg [11:0] root = 12'd0;
reg [23:0] m1 = 24'd0, m2 = 24'd0;
longint ist = 0, icy = 0;
integer pcur = -1;                 // own copy of the current opcode (cur is written by the other always block: no race)
wire in_ph = ph1 > ph0 && frame >= ph0 && frame < ph1;
function automatic bit mp_op(input integer o);
    return o == 8'h1b || o == 8'h2d || o == 8'h1d || o == 8'hf3 || o == 8'hb8 || o == 8'hc6;
endfunction
always @(posedge clk) if (rst) pcur = -1; else begin
    if (pcur >= 0 && in_ph) begin
        icy++;
        if (!data_busy && !(sh_busy || md_wait) && !(fetch_short || fetch_wait)) begin
            pst[{pcur[7:0], root, upc}]++; ist++;
        end
    end
    if (adv) case (cw[`CW_NXT])
        3'd3: begin if (depth == 0) root <= cw[`CW_JADDR]; depth <= depth + 1; end
        3'd4: begin depth <= (depth > 0) ? depth - 1 : 0; if (depth <= 1) root <= 12'd0; end
        3'd6: begin if (nmd == 0) m1 <= mode_entry; else if (nmd == 1) m2 <= mode_entry; nmd <= nmd + 1; end
        3'd5: begin
            if (pcur >= 0 && in_ph && mp_op(pcur)) begin
                mn[{8'(pcur), m1, m2}]++; mst[{8'(pcur), m1, m2}] += ist; mcy[{8'(pcur), m1, m2}] += icy;
            end
            pcur = op_now; ist = 0; icy = 0; depth <= 0; root <= 12'd0; nmd <= 0; m1 <= 24'd0; m2 <= 24'd0;
        end
        default: ;
    endcase
end
final if (ph1 > ph0) begin
    foreach (pst[k_]) $display("U10P op=%02x root=%0d upc=%0d st=%0d", k_[31:24], k_[23:12], k_[11:0], pst[k_]);
    foreach (mn[k_]) $display("U10M op=%02x m1=%06x m2=%06x n=%0d st=%0d cyc=%0d", k_[55:48], k_[47:24], k_[23:0], mn[k_], mst[k_], mcy[k_]);
end
always @(posedge clk) begin
    if (rst) begin
        cur = -1; vbl_d <= 1'b0; m_req_d <= 1'b0; bst_d <= 2'd0;
    end else begin
        if (cur >= 0) begin
            cyc[cur]++; bcyc++;
            if (data_busy) case (mcls) 2'd0: br[cur]++; 2'd1: bw[cur]++; 2'd2: bv[cur]++; default: bo[cur]++; endcase
            else if (sh_busy || md_wait) it[cur]++;
            else if (fetch_short || fetch_wait) fe[cur]++;
            else st[cur]++;
            if (accept) begin
                case (size_r) 2'd0: ab[cur]++; 2'd1: ah[cur]++; default: aw[cur]++; endcase
                if (a0_r && size_r != 2'd0) au[cur]++;
            end
            if (m_req && !m_req_d) c16[cur]++;
        end
        if (adv && cw[`CW_NXT] == 3'd5) begin cur = op_now; n[cur]++; end
        m_req_d <= m_req; bst_d <= bst;
        vbl_d <= vbl;
        if (vbl && !vbl_d) begin
            frame = frame + 1;
            if (blk > 0 && frame % blk == 0) begin dump(f0, frame); clear(); f0 = frame; end
        end
    end
end
final if (blk > 0) dump(f0, frame);
endmodule

bind s32_core u10_obs u10 (   // the fx core file s32_core_d2_fx.sv keeps the module name s32_core; this file is in the fx list only
    .clk(clk_sys), .rst(rst), .adv(v60.core.adv), .cw(v60.core.cw_obs), .upc(v60.core.upc), .ucond(v60.core.ucond),
    .op_now(v60.core.window[7:0]), .data_busy(v60.core.data_busy), .sh_busy(v60.core.sh_busy), .fetch_short(v60.core.fetch_short),
    .mar(v60.core.busu.mar), .vbl(vbl_start), .retired(v60.core.obs.retired),
    .bst(vbus.bst), .size_r(vbus.size_r), .a0_r(vbus.addr_r[0]), .m_req(m_req), .mode_entry(v60.core.mode_entry)
);

// U11 (lib/u10): fx-only control-store check over the WHOLE depth (the shared d2_v2_monitor's UCLOAD compares words 0-2047 only and
// is compiled by std / a3, so it is not changed). Compares v2_useq's ROM image with <+mc>/m1_cstore.hex at time 0 and prints
//   U11CS depth=<CS_DEPTH> image_words=<words in the file> mismatches=<n> words_above_2047=<image words at addresses >= 2048>
`include "v2_pkg.svh"
module u11_cs_check;
string mc;
reg [`CW_W-1:0] w;
string ln;
integer fd, nw, mm, hi, depth;
reg done = 1'b0;
always @(posedge core.clk) if (!done) begin   // first clock edge: after every $readmemh; one word per line, no address records
    done <= 1'b1;
    depth = core.useq.CS_DEPTH;   // U12 M10K: the store may be two arrays (cstore, cstore_hi)
    if ($value$plusargs("mc=%s", mc)) begin
        fd = $fopen({mc, "/m1_cstore.hex"}, "r"); nw = 0; mm = 0; hi = 0;
        while (fd != 0 && $fgets(ln, fd) > 0) if ($sscanf(ln, "%h", w) == 1) begin
            if (nw >= 2048) hi++;
            if (nw >= depth || (nw < $size(core.useq.cstore) ? core.useq.cstore[nw] : core.useq.cstore_hi[nw - $size(core.useq.cstore)]) !== w) mm++;
            nw++;
        end
        if (fd != 0) $fclose(fd);
        $display("U11CS depth=%0d image_words=%0d mismatches=%0d words_above_2047=%0d", depth, nw, mm, hi);
    end
end
// LIB-U10 review r1 #1 / #8: run-time checks, every clock after reset (they did not exist before this fix although the record said so):
//   U11OOR  the control-store read index (v2_useq.next) >= the store depth: prints and stops the simulation ($fatal)
//   U11STK  a return with no call outstanding, or a fifth nested call (the stack holds 4): prints and stops ($fatal)
// Negative controls (bench only): +u11chk_lim=<n> lowers the U11OOR limit to n; +u11chk_stk=<n> lowers the stack limit to n.
integer lim = -1, slim = 4, sdep = 0;
initial begin
    if (!$value$plusargs("u11chk_lim=%d", lim)) lim = -1;   // -1: the store depth
    if (!$value$plusargs("u11chk_stk=%d", slim)) slim = 4;
end
always @(posedge core.clk) if (done) begin
    if (lim < 0) lim = depth;
    if (core.rst) sdep = 0;
    else begin
        if (core.useq.next >= lim) begin
            $display("U11OOR index=%0d limit=%0d depth=%0d upc=%0d", core.useq.next, lim, depth, core.useq.upc); $fatal(1, "U11OOR");
        end
        if (!core.useq.stall && core.useq.ce && core.useq.nxt == 3'd4) begin
            if (sdep == 0) begin $display("U11STK return with an empty stack upc=%0d", core.useq.upc); $fatal(1, "U11STK"); end
            sdep = sdep - 1;
        end
        if (!core.useq.stall && core.useq.ce && core.useq.nxt == 3'd3) begin
            if (sdep >= slim) begin $display("U11STK call with %0d held (limit %0d) upc=%0d", sdep, slim, core.useq.upc); $fatal(1, "U11STK"); end
            sdep = sdep + 1;
        end
    end
end
endmodule
bind s32_v60_fx u11_cs_check u11cs ();

// LIB-U10 review r1 #3: SRAM write-loss checks in every fx run; each prints and stops ($fatal):
//   U10SRAMOV  d2_sram_port's overlap counter > 0: a write request edge arrived while its single holding register was occupied
//              (the window-mode hazard; in the external mode u1_sram_arb issues one transaction at a time, so it must stay 0)
//   U10WLOST   u1_sram_work_if (external mode): a write cycle (`we` high) ended without being captured. Its own overlap counter
//              (a write cycle that STARTED while one was held) is informational by design: such a cycle is held by its requester
//              (the core does not acknowledge while w_busy) and captured when the register frees; it is printed, not checked.
// Final line: U10SRAMCHK sram_overlap=<n> work_if_overlap=<n> work_write_cycles=<n> lost=<n>.
// Negative controls (bench only, plumbing): +u10chk_ovl=-1 makes U10SRAMOV fire on any count (including 0); +u10chk_wlost makes
// U10WLOST treat every write cycle as not captured.
module u10_sram_chk (input clk, input [31:0] ov, input [31:0] xov, input wi_we, input wi_we_d, input wi_taken);
integer lim = 0, wl = 0, ncyc = 0, lost = 0;
initial begin if (!$value$plusargs("u10chk_ovl=%d", lim)) lim = 0; wl = $test$plusargs("u10chk_wlost"); end
always @(posedge clk) begin
    if ($signed({1'b0, ov}) > lim) begin
        $display("U10SRAMOV sram_overlap=%0d work_if_overlap=%0d limit=%0d", ov, xov, lim); $fatal(1, "U10SRAMOV");
    end
    if (wi_we && !wi_we_d) ncyc = ncyc + 1;
    if (wi_we_d && !wi_we && (!wi_taken || wl != 0)) begin
        lost = lost + 1; $display("U10WLOST work-path write cycle ended uncaptured (cycles %0d)", ncyc); $fatal(1, "U10WLOST");
    end
end
final $display("U10SRAMCHK sram_overlap=%0d work_if_overlap=%0d work_write_cycles=%0d lost=%0d", ov, xov, ncyc, lost);
endmodule
bind core_top u10_sram_chk u10sc (.clk(clk_sys), .ov(sram_overlap), .xov(xw_overlap),
    .wi_we(sram_work.we), .wi_we_d(sram_work.we_d), .wi_taken(sram_work.w_taken));
