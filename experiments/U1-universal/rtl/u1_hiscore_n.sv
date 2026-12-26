// SPDX-License-Identifier: GPL-3.0-or-later
//
// u1_hiscore_n (HS-N, v0.5.0 INT-B): the score engine of rtl/u1_hiscore.sv generalised to one or two work-RAM blocks and a buffer of
// 2^AW words. ONLY the new profiles compile this file (gen_d2.py: ana, m32); every released profile (univ / a3 / std / fx) and std2
// compile rtl/u1_hiscore.sv (e962b048) and instantiate u1_hiscore, unchanged. Everything rtl/u1_hiscore.sv's header describes (markers,
// quiet time, restore / capture order, dirty / commit, the zero sweep, the load window, read-back, the save format) applies here, with
// these additions:
//   Two blocks (NBLK = 2 and base1 != 0): block 0 = words base .. base + n0m1, block 1 = words base1 .. base1 + (lenm1 - n0m1 - 1),
//   block 1 above block 0 (u1_board_cfg checks it). The engine works on the CONCATENATION, block 0 then block 1, as on one block of
//   lenm1 + 1 words: virtual word k is base + k for k <= n0m1, else base1 + (k - n0m1 - 1); markers, restore / capture, dirty / commit,
//   the save format and read-back use the virtual index; m1_off is a byte offset into the concatenation. The zero sweep is ascending in
//   the virtual index, which is ascending in address, so a start-up RAM clear is still recognised; writes between the blocks are outside
//   the table. (Slip Stream: two blocks 25 KB apart, 1,346 bytes. OutRunners: ONE 30-word block, marker 0 on byte 1, two passes.)
//   m0_hi: marker 0 is block byte 1 (the high byte of virtual word 0) instead of byte 0, for a table that starts at an odd byte.
//   m1_np: the game writes its default table in m1_np + 1 separate PASSES and only the last is final: marker 1 counts once it has been
//   written with its value in m1_np + 1 different frames (writes in one frame count once; a write whose first port clock is the clock of
//   vbl belongs to the frame that begins there; a write's later port clocks are never a new pass) since the reset or the last zero sweep. A write of another value clears m1_ok, the count is kept. The count
//   saturates at 4 (m1_np <= 3), so further writes of the value in the same or later frames keep m1_ok set (V050-PUB #3).
//   Sizes: the save layout is unchanged for every table of up to 512 words (end mark at word index 516, the 1,164-byte file); 513 to
//   1,024 words: end mark at index 1,028 (a 2,188-byte file); 1,025 to 2,048 at 2,052 (no shipped decoder allows it: ana <= 1,024 words,
//   m32 <= 256). Double buffering needs lenm1 < 2^(AW-1): every shipped decoder refuses a larger table (u1_cfg.py and u1_board_cfg:
//   ana <= 1,024 words with AW = 11, m32 <= 256 with AW = 9), so a rejected capture never touches the committed copy (V050-PUB #4).
//   Layout words (V050-PUB #1, exact): with two blocks the save carries {1, base1} at the word after the end mark and {1, n0m1} at the
//   word before it; with one block the word after the end mark is 0 (as in every earlier one-block save). ld_ok requires both to equal
//   the configuration, so a save with block 1 elsewhere, another split, or the other block count is refused like a foreign one even with
//   the same tag, header and length. The word before the end mark is the last score-part word, never a table word: the decoders refuse a
//   two-block table whose total length fills its size class (512 or 1,024 words).
//   Configuration change (V050-PUB #2): see key below.
//   CFG_DROP_LOAD (Codex V050-PUB R2-1, v0.5.0 full scope; ana only): a configuration change that drops the held table (cchg) also
//   forgets the loaded file's header (l_magic), so after A -> B -> A on one FPGA the A header loaded at boot cannot revalidate (ld_ok)
//   and restore what the buffer then holds (B's captures): A is captured afresh, as after a boot without a save. Default 0 = the
//   released behaviour, so the m32 top (m32_derive.py, no parameter; R2-1 for m32 stays at its next revision) is unchanged.
`default_nettype none
module u1_hiscore_n #(
    parameter [5:0] QUIET_VBL  = 6'd32,
    parameter [5:0] COMMIT_VBL = 6'd2,
    parameter int   NBLK       = 1,        // 1 or 2 blocks
    parameter int   AW         = 9,        // buffer: 2^AW words (9: 512 words, one M10K)
    parameter bit   CFG_DROP_LOAD = 1'b0   // R2-1: a configuration change also forgets the loaded header (see the header)
) (
    input  wire        clk,
    input  wire        rst,                // CPU reset (level)
    input  wire        vbl,                // one pulse per frame
    input  wire        en,
    input  wire [14:0] base,
    input  wire [AW-1:0] lenm1,            // total words - 1 (both blocks)
    input  wire [14:0] base1,              // N: block 1's work-RAM word address (0 = one block; ignored with NBLK = 1)
    input  wire [AW-1:0] n0m1,             // N: block 0's words - 1 (with two blocks)
    input  wire        m0_hi,              // N: marker 0 on block byte 1
    input  wire  [1:0] m1_np,              // N: marker-1 passes - 1 (see the header)
    input  wire [15:0] tag,
    input  wire  [7:0] m0, m1,
    input  wire   [AW:0] m1_off,
    // the SRAM port as driven (after u1_wram_pr): every write to the work RAM, the engine's own included
    input  wire        x_we,
    input  wire [15:0] x_addr, x_wdata,
    input  wire  [1:0] x_be,
    // work-RAM second-port client (through u1_pr_mux)
    output reg         hs_req = 1'b0,
    output reg         hs_we = 1'b0,
    output wire [15:0] hs_addr, hs_wdata,
    input  wire [15:0] hs_q,
    input  wire        hs_ack,
    // Save slot load (data_loader, this clock): word index past the EEPROM image
    input  wire        ld_start,           // the Save slot's first word (file word 0) is being written: a new load begins
    input  wire        ld_en,
    input  wire   [AW:0] ld_idx,
    input  wire [15:0] ld_data,
    // Save slot read-back
    input  wire        rb_act,             // a read-back owns the buffer's read port
    input  wire   [AW:0] rb_idx,
    output reg  [15:0] rb_data = 16'd0,
    output wire  [2:0] dbg_state,
    output wire        dbg_have
);
    localparam [2:0] S_WAIT = 3'd0, S_RS_RD = 3'd1, S_RS_REQ = 3'd2, S_CP_REQ = 3'd3, S_LIVE = 3'd4;
    reg  [2:0] st = S_WAIT;
    localparam int HB = AW - 1;           // the half-buffer select bit
    localparam [AW:0] DEND = (AW + 1)'(4 + (1 << AW));   // file word index past the largest block (516 for AW = 9)
    localparam [AW:0] E0 = (AW + 1)'(516), E1 = (AW + 1)'(1028), E2 = (AW + 1)'(2052);   // end-mark indices (512 / 1,024 / 2,048 words)
    wire       two   = NBLK > 1 && base1 != 15'd0;
    reg  [AW-1:0] cur = '0;
    reg [15:0] wd = 16'd0;
    reg  [1:0] rdw = 2'd0;
    reg        m0_ok = 1'b0, m1_ok = 1'b0;
    reg  [2:0] m1_n = 3'd0;                  // marker-1 passes seen (saturating at 4, the most m1_np allows; V050-PUB #3a)
    reg        m1_v = 1'b1;                  // a frame has begun since the last counted pass
    reg        h1q = 1'b0;                   // hit1 in the previous clock: x_we is held while the port takes the request, so one write hits for several clocks
    wire       m1_vn = (m1_v || vbl) && !h1q; // V050-PUB #3b: a write whose FIRST clock is the vbl clock belongs to the frame that
                                             // begins there; a write's later clocks are never a new pass (a vbl there must not count it again)
    wire [2:0] m1_pn = m1_n + {2'd0, m1_vn}; // passes including this write (if it has marker 1's value), at most 5
    reg  [5:0] qcnt = 6'd0;
    reg        have_cap = 1'b0;
    // V050-PUB #2: the layout the held table was captured / restored with. A configuration that changes it (another tag, address, length
    // or split) while the FPGA keeps running drops the table (have_cap, csel), as if nothing had been captured: it is never restored to the
    // new addresses nor exported under the new header. Taken only in WAIT / LIVE (no transfer in flight); with en = 0 nothing is decided.
    wire [77:0] key  = {tag, base, 16'(lenm1), (two ? base1 : 15'd0), (two ? 16'(n0m1) : 16'd0)};
    reg  [77:0] key_c = '0;
    wire        cchg = have_cap && key != key_c && (st == S_WAIT || st == S_LIVE);
    // header of the loaded file
    reg        l_magic = 1'b0, l_data = 1'b0, l_end = 1'b0;
    reg [15:0] l_tag = 16'd0, l_base = 16'd0, l_len = 16'd0;
    reg  [AW-1:0] l_last = '0;
    reg        l_end1 = 1'b0, l_end2 = 1'b0;
    // V050-PUB #1: the layout words, exact. A: the word after the end mark = {1, base1} with two blocks, 0 with one (every one-block
    // save has 0 there: the file's padding word); B: the word before the end mark = {1, n0m1} with two blocks (the last score-part word,
    // never a table word: u1_board_cfg refuses a two-block table that fills its size class). FFFF until the load delivers the word
    // (neither value can be FFFF: base1 is even, n0m1 < 64).
    reg [15:0] l_sa0 = 16'hFFFF, l_sa1 = 16'hFFFF, l_sa2 = 16'hFFFF, l_sb0 = 16'hFFFF, l_sb1 = 16'hFFFF, l_sb2 = 16'hFFFF;
    // the end mark's place for the configured length (always 516 when AW = 9)
    wire       big1  = AW >= 10 && lenm1 >= AW'(512);
    wire       big2  = AW >= 11 && lenm1 >= AW'(1024);
    wire [AW:0] eidx = big2 ? E2 : big1 ? E1 : E0;
    wire       l_e   = big2 ? l_end2 : big1 ? l_end1 : l_end;
    wire [15:0] sga  = two ? {1'b1, base1} : 16'h0000;           // layout word A (after the end mark)
    wire [15:0] sgb  = {1'b1, 15'(n0m1)};                         // layout word B (before the end mark; two blocks only)
    wire [15:0] l_sa = big2 ? l_sa2 : big1 ? l_sa1 : l_sa0;
    wire [15:0] l_sb = big2 ? l_sb2 : big1 ? l_sb1 : l_sb0;
    wire       ld_ok = l_magic && l_data && l_tag == tag && l_base == {1'b0, base} && l_len == 16'(lenm1) + 16'd1 && l_last >= lenm1 && l_e &&
                       l_sa == sga && (!two || l_sb == sgb);
    wire       have  = en && (have_cap || ld_ok);
assign dbg_state = st;
assign dbg_have  = have;

// ---- the SRAM port's writes, registered once (keeps the range compare off the port's address path)
    reg        s_we = 1'b0;
    reg [15:0] s_addr = 16'd0, s_data = 16'd0;
    reg  [1:0] s_be = 2'd0;
always @(posedge clk) begin s_we <= x_we && en; s_addr <= x_addr; s_data <= x_wdata; s_be <= x_be; end
    wire [15:0] s_off = s_addr - {1'b0, base};
    wire [15:0] s_off1 = s_addr - {1'b0, base1};
    wire [AW-1:0] lim0 = two ? n0m1 : lenm1;                  // block 0's last word
    wire [AW-1:0] lim1 = lenm1 - n0m1 - AW'(1);               // block 1's last word (two blocks)
    wire        s_in0 = s_we && !s_addr[15] && s_addr[14:0] >= base && s_off[14:0] <= 15'(lim0);
    wire        s_in1 = two && s_we && !s_addr[15] && s_addr[14:0] >= base1 && s_off1[14:0] <= 15'(lim1);
    wire        s_in  = s_in0 || s_in1;
    wire [AW-1:0] s_idx = s_in1 ? s_off1[AW-1:0] + n0m1 + AW'(1) : s_off[AW-1:0];   // the virtual index
    // double buffering: csel = the committed half, tsel = the half a capture fills
    reg         csel = 1'b0, dirty = 1'b0, rearm = 1'b0;
    reg  [AW:0] zc = '0;                                      // zero sweep: block words 0 .. zc-1 swept so far
    wire        dbl   = !lenm1[HB];
    wire        tsel  = dbl ? !csel : csel;
    function automatic [AW-1:0] adr(input h, input [AW-1:0] o); adr = dbl ? {h, o[AW-2:0]} : o; endfunction
    wire        zw     = s_in && s_be == 2'b11 && s_data == 16'h0000;   // counted only while LIVE / capturing (zc is held at 0 otherwise)
    wire        z_adv  = zw && {1'b0, s_idx} == zc;
    wire        z_rep  = zw && zc != '0 && {1'b0, s_idx} == zc - (AW + 1)'(1);
    wire        sweep_done = z_adv && s_idx == lenm1;

// ---- buffer: 512 x 16, byte lanes; port A write, port B registered read
    (* ramstyle = "M10K" *) reg [1:0][7:0] mem [0:(1 << AW) - 1];
    reg [15:0] mem_q = 16'd0;
    // Load window (review HS round 2): a Save load is taken only before the first capture / restore of this configuration
    // (have_cap = 0) and while the engine waits. Later loads change nothing: the buffer then belongs to the running game.
    // Every load starts with ld_start, which forgets the previous load's header, so an EEPROM-only file loaded after a
    // file with scores leaves no valid block.
    wire        ld_open = !have_cap && st == S_WAIT;
    // A load is accepted or rejected AS A WHOLE, at its ld_start (review HS round 3): ld_acc is set only by an ld_start seen
    // inside the window and dropped as soon as the engine leaves WAIT, so a load whose start was rejected, or that was cut by
    // the first transfer, cannot deliver its remaining words after a core reset has brought the engine back to WAIT.
    reg         ld_acc = 1'b0;
    wire        ld_e    = ld_en && ld_acc && ld_open;
    wire        ld_dat  = ld_e && ld_idx >= (AW + 1)'(4) && ld_idx < DEND;
    wire [AW:0] ld_off  = ld_idx - (AW + 1)'(4);
    wire        cap_wr  = (st == S_CP_REQ) && hs_ack;
    // A loaded word is stored at its plain file offset, independent of the configuration (sn5 hardware regression 2026-11-25:
    // the Pocket loads the Save slot BEFORE the Configuration slot, so lenm1 / dbl are still 0 / 1 while the save arrives; sn5
    // stored only offsets <= lenm1 = 0 and restored a zeroed block). The block length is interpreted only by ld_ok, once the
    // configuration has arrived. Plain offsets are the committed half's addresses: inside the load window csel is always 0
    // (csel changes only when a capture completes, which sets have_cap and closes the window for good), and adr(0, o) = o for
    // every block word o <= lenm1 in both layouts. File words past a short block land in the other half, which a capture
    // overwrites completely before it is ever read.
    wire        ld_wr   = ld_dat;
    wire        a_wr    = ld_wr || cap_wr;
    wire [AW-1:0] a_addr = ld_wr ? ld_off[AW-1:0] : adr(tsel, cur);
    wire [15:0] a_data  = ld_wr ? ld_data : hs_q;
    wire [AW:0] rb_off  = rb_idx - (AW + 1)'(4);
    wire [AW-1:0] b_addr = rb_act ? adr(csel, rb_off[AW-1:0]) : adr(csel, cur);
always @(posedge clk) begin
    if (a_wr) mem[a_addr] <= a_data;
    mem_q <= mem[b_addr];
end

// ---- Save slot load: header words and the "whole block arrived" flag
always @(posedge clk) begin
    if (ld_start) ld_acc <= ld_open; else if (st != S_WAIT) ld_acc <= 1'b0;
    if ((ld_start && ld_open) || (ld_e && ld_idx == '0)) begin
        l_sa0 <= 16'hFFFF; l_sa1 <= 16'hFFFF; l_sa2 <= 16'hFFFF; l_sb0 <= 16'hFFFF; l_sb1 <= 16'hFFFF; l_sb2 <= 16'hFFFF;
    end
    if (ld_start && ld_open) begin l_magic <= 1'b0; l_data <= 1'b0; l_end <= 1'b0; l_end1 <= 1'b0; l_end2 <= 1'b0; end
  if (ld_e) begin
    if (ld_idx == '0) begin l_magic <= ld_data == 16'h5348; l_data <= 1'b0; l_end <= 1'b0; l_end1 <= 1'b0; l_end2 <= 1'b0; end
    if (ld_idx == (AW + 1)'(1)) l_tag  <= ld_data;
    if (ld_idx == (AW + 1)'(2)) l_base <= ld_data;
    if (ld_idx == (AW + 1)'(3)) l_len  <= ld_data;
    if (ld_dat) begin l_data <= 1'b1; l_last <= ld_off[AW-1:0]; end
    if (ld_idx == E0) l_end <= ld_data == 16'h4548;
    if (AW >= 10 && ld_idx == E1) l_end1 <= ld_data == 16'h4548;
    if (AW >= 11 && ld_idx == E2) l_end2 <= ld_data == 16'h4548;
    if (ld_idx == E0 + (AW + 1)'(1)) l_sa0 <= ld_data;
    if (AW >= 10 && ld_idx == E1 + (AW + 1)'(1)) l_sa1 <= ld_data;
    if (AW >= 11 && ld_idx == E2 + (AW + 1)'(1)) l_sa2 <= ld_data;
    if (NBLK > 1 && ld_idx == E0 - (AW + 1)'(1)) l_sb0 <= ld_data;
    if (NBLK > 1 && AW >= 10 && ld_idx == E1 - (AW + 1)'(1)) l_sb1 <= ld_data;
    if (NBLK > 1 && AW >= 11 && ld_idx == E2 - (AW + 1)'(1)) l_sb2 <= ld_data;
  end
    // R2-1: never in the same clock as a load write (ld_open needs have_cap = 0, cchg needs have_cap = 1)
    if (CFG_DROP_LOAD && en && cchg) l_magic <= 1'b0;
end

// ---- read-back data (registered; rb_idx is held by the reader for several clocks)
    reg  [AW:0] rb_idx_q = '0;
always @(posedge clk) begin
    rb_idx_q <= rb_idx;
    rb_data  <= !have ? 16'd0 :
                rb_idx_q == '0 ? 16'h5348 : rb_idx_q == (AW + 1)'(1) ? tag : rb_idx_q == (AW + 1)'(2) ? {1'b0, base} :
                rb_idx_q == (AW + 1)'(3) ? 16'(lenm1) + 16'd1 : rb_idx_q == eidx ? 16'h4548 :
                (two && rb_idx_q == eidx + (AW + 1)'(1)) ? sga :
                (two && rb_idx_q == eidx - (AW + 1)'(1)) ? sgb :
                (rb_idx_q >= (AW + 1)'(4) && rb_idx_q - (AW + 1)'(4) <= {1'b0, lenm1}) ? mem_q : 16'd0;
end

// ---- markers, quiet timer, sequence
    wire hit0 = s_in && s_idx == '0 && s_be[m0_hi];
    wire hit1 = s_in && s_idx == m1_off[AW:1] && s_be[m1_off[0]];
    wire [7:0] d0 = m0_hi ? s_data[15:8] : s_data[7:0];
    wire [7:0] d1 = m1_off[0] ? s_data[15:8] : s_data[7:0];
assign hs_addr  = (two && cur > n0m1) ? {1'b0, base1} + 16'(cur) - 16'(n0m1) - 16'd1 : {1'b0, base} + 16'(cur);
assign hs_wdata = wd;
always @(posedge clk) begin
    if (rst || !en || cchg) begin
        if (en && cchg) begin have_cap <= 1'b0; csel <= 1'b0; end   // V050-PUB #2 (see key)
        st <= S_WAIT; m0_ok <= 1'b0; m1_ok <= 1'b0; qcnt <= 6'd0; hs_req <= 1'b0; hs_we <= 1'b0; cur <= '0; rdw <= 2'd0;
        zc <= '0; rearm <= 1'b0; dirty <= 1'b0; m1_n <= 3'd0; m1_v <= 1'b1; h1q <= 1'b0;
    end else begin
        if (hit0) m0_ok <= d0 == m0;
        h1q <= hit1;
        if (vbl) m1_v <= 1'b1;
        if (hit1) begin
            m1_ok <= d1 == m1 && m1_pn > {1'b0, m1_np};
            if (d1 == m1 && m1_vn) begin m1_n <= (m1_pn > 3'd4) ? 3'd4 : m1_pn; m1_v <= 1'b0; end
        end
        if (sweep_done) begin m1_n <= 3'd0; m1_v <= 1'b1; end
        if (s_in) qcnt <= 6'd0; else if (vbl && qcnt != 6'd63) qcnt <= qcnt + 6'd1;
        // zero sweep (see the header): only while LIVE or capturing
        if (st != S_LIVE && st != S_CP_REQ) zc <= '0;
        else if (s_in) zc <= z_adv ? zc + (AW + 1)'(1) : z_rep ? zc : (zw && s_idx == '0) ? (AW + 1)'(1) : '0;
        // The sweep itself writes 0 over both marker bytes, so the markers count again only once the initialisation that
        // follows has written them, also when the engine is still finishing a capture then (the re-arm is taken after it).
        if (sweep_done) rearm <= 1'b1;
        // any block write outside WAIT (during a transfer too, the engine's own restore writes included) is committed later
        if (st != S_WAIT && s_in) dirty <= 1'b1;
        case (st)
        S_WAIT: if (m0_ok && m1_ok && qcnt >= QUIET_VBL && !s_in) begin
            cur <= '0; rdw <= 2'd0;
            if (have) st <= S_RS_RD; else begin hs_req <= 1'b1; hs_we <= 1'b0; st <= S_CP_REQ; end
        end
        S_RS_RD: if (rb_act) rdw <= 2'd0;                       // the read-back owns the read port: start the read again after it
                 else if (rdw != 2'd2) rdw <= rdw + 2'd1;
                 else begin wd <= mem_q; hs_req <= 1'b1; hs_we <= 1'b1; st <= S_RS_REQ; end
        S_RS_REQ: if (hs_ack) begin
            hs_req <= 1'b0; hs_we <= 1'b0; rdw <= 2'd0;
            if (cur == lenm1) begin have_cap <= 1'b1; key_c <= key; st <= S_LIVE; end else begin cur <= cur + AW'(1); st <= S_RS_RD; end
        end
        S_CP_REQ: if (hs_ack) begin
            if (cur == lenm1) begin
                hs_req <= 1'b0;
                if (rearm || sweep_done) begin                    // the block was swept during the capture: discard it, re-arm
                    st <= S_WAIT; rearm <= 1'b0; dirty <= 1'b0;
                end else if (dirty || s_in) begin                 // the block was written during the scan (Codex sn5 review finding 5):
                    st <= S_LIVE; dirty <= 1'b1;                  // the copy may mix two moments, keep the committed copy, retry.
                    // This also covers a sweep under way (zc != 0 or z_adv): zc is 0 when a scan starts and only advances on a
                    // block write during it, which sets dirty, so the former separate sweep deferral was redundant (it survived
                    // as an equivalent mutant, no_defer, 2026-11-25) and is removed.
                end else begin
                    have_cap <= 1'b1; key_c <= key; csel <= tsel; st <= S_LIVE;
                end
            end else cur <= cur + AW'(1);
        end
        S_LIVE: if (rearm || sweep_done) begin                    // re-initialisation without a reset: as after a reset
                    st <= S_WAIT; rearm <= 1'b0; dirty <= 1'b0;
                end else if (dirty && !s_in && qcnt >= COMMIT_VBL) begin
                    cur <= '0; hs_req <= 1'b1; hs_we <= 1'b0; dirty <= 1'b0; st <= S_CP_REQ;
                    zc <= '0;   // a sweep never stops for COMMIT_VBL frames: a partial one that has is not a sweep
                end
        default: st <= S_WAIT;
        endcase
    end
end
`ifdef SIMULATION
integer n_mir = 0, n_pre = 0, n_commit = 0, n_rearm = 0;
always @(posedge clk) if (ld_wr && csel) $display("HS ERROR: Save load write while csel = 1");
always @(posedge clk) begin
    if (!rst && en && st == S_CP_REQ && hs_ack && cur == lenm1 && have_cap) begin
        n_commit <= n_commit + 1;
        if (n_commit < 50) $display("HS %s", (rearm || sweep_done) ? "COMMIT discarded (sweep)" : (zc != '0 || z_adv) ? "COMMIT deferred (sweep in progress)" : (dirty || s_in) ? "COMMIT deferred (written during the scan)" : "COMMIT");
    end
    if (!rst && en && (st == S_LIVE || st == S_CP_REQ) && sweep_done) begin n_rearm <= n_rearm + 1; $display("HS REARM (zero sweep of the block, state %0d)", st); end
    if (!rst && en && st == S_WAIT && m0_ok && m1_ok && qcnt >= QUIET_VBL && !s_in) $display("HS %s start", have ? "RESTORE" : "CAPTURE");
    if (st != S_LIVE && !rst && en && ((st == S_RS_REQ && hs_ack && cur == lenm1) || (st == S_CP_REQ && hs_ack && cur == lenm1))) $display("HS live words=%0d", cur + 1);
    if (s_in && st != S_WAIT && n_mir < 200) begin n_mir <= n_mir + 1; $display("HS write idx=%0d data=%04x be=%0d state=%0d", s_idx, s_data, s_be, st); end
    if (s_in && st == S_WAIT && n_pre < 600) begin n_pre <= n_pre + 1; $display("HS prewrite idx=%0d data=%04x be=%0d", s_idx, s_data, s_be); end
end
final $display("HSSUM en=%0d state=%0d have=%0d ld_ok=%0d m0_ok=%0d m1_ok=%0d commits=%0d rearms=%0d", en, st, have, ld_ok, m0_ok, m1_ok, n_commit, n_rearm);
`endif
endmodule
`default_nettype wire
