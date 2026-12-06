#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Regenerates rtl/sim_variants/s32_core_p1.sv: a SIMULATION-ONLY derived copy of references/s32/rtl/s32_core.sv for the
P1 Pocket-top sim (stage S2). Two edit groups, each replacement must match exactly the stated number of times:
  (1) the WC-sim V25 stub (identical text to experiments/WC-sim/make_core_variant.py; checked below against the committed
      WC-sim variant, so the V25 part is byte-for-byte the configuration that drew the milestone);
  (2) external work RAM: the on-chip work_ram (s32_big_dpram, port A = CPU) is removed and its CPU port is brought out as
      wram_ext_* ports; a CPU read of work RAM is acknowledged only after the external port reports the sample is ready
      (wram_ext_rdy) instead of after the fixed one-cycle rd_wait. Port B (protection) is unused on GA2 (PROT_NONE): it
      reads open bus and a sim-only check reports any write to it. Writes are unchanged (acknowledged on the first cycle).
Usage: make_core_variant_p1.py <out.sv> | --check"""
import subprocess, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
V = HERE / "rtl/sim_variants/s32_core_p1.sv"
WCV = ROOT / "experiments/WC-sim/rtl/sim_variants/s32_core_v25stub.sv"
src = (ROOT / "references/s32/rtl/s32_core.sv").read_text()
# the upstream commit the copied s32_core.sv comes from: HEAD, or, when HEAD is the v0.3.0 O5 downstream commit (it changes no file
# used here; docs/v0.3.0-o2-feasibility.md section 7), its parent, so derived files keep naming upstream's commit. The parent is read
# from the commit object itself, which a shallow (depth-1) CI checkout also has.
_obj = subprocess.run(["git", "-C", str(ROOT / "references/s32"), "cat-file", "-p", "HEAD"], capture_output=True, text=True, check=True).stdout
_msg = _obj.split("\n\n", 1)[1]
_parents = [l.split()[1] for l in _obj.split("\n\n", 1)[0].splitlines() if l.startswith("parent ")]
head = _parents[0] if _msg.startswith("O5 (downstream") and len(_parents) == 1 else \
    subprocess.run(["git", "-C", str(ROOT / "references/s32"), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()

# (1) verbatim from experiments/WC-sim/make_core_variant.py
V25 = [
 ("// CPU read mux + ack\n", """// CPU read mux + ack
// WC-SIM VARIANT: V25 handshake window 0xA00100-0xA0015E answered by the trace-derived stub (wc_v25_stub), reads only
wire        v25_stub_sel = m_req && !m_we && sel_v25 && (A[11:1] >= 11'h080) && (A[11:1] <= 11'h0AF);
wire [15:0] v25_stub_q;
wc_v25_stub v25_stub (.clk(clk_sys), .sel(v25_stub_sel), .we(1'b0), .addr(A[11:1]), .rdata(v25_stub_q));
""", 1),
 ("rmux <= cfg_has_v25 ? {8'hff, v25_q} : 16'hffff;",
  "rmux <= v25_stub_sel ? v25_stub_q : (cfg_has_v25 ? {8'hff, v25_q} : 16'hffff);   // WC-SIM VARIANT", 2),
]

# (2) external work RAM
WORK_RAM_INST = """s32_big_dpram #(
    .ADDR_WIDTH(WRAM_ADDR_WIDTH), .NUM_WORDS(WRAM_WORDS)
) work_ram (
    .clock_a(clk_sys), .address_a(wram_a),
    .data_a(m_wdata), .byteena_a(m_be),
    .wren_a(m_req && m_we && sel_wram), .q_a(wram_q),
    .clock_b(clk_sys), .address_b(work_pr_addr),
    .data_b(work_pr_wdata), .byteena_b(work_pr_be),
    .wren_b(work_pr_we), .q_b(pr_q)
);
"""
SRAM = [
 ("    input      [15:0] fb_rd_pix,\n", """    input      [15:0] fb_rd_pix,

    // P1-POCKET-TOP VARIANT: work RAM on an external SRAM port (replaces the on-chip work_ram CPU port)
    output     [15:0] wram_ext_addr,   // word address ({0, A[15:1]} on System 32)
    output     [15:0] wram_ext_wdata,
    output      [1:0] wram_ext_be,
    output            wram_ext_we,     // level: CPU write cycle to work RAM in progress (acked on its first cycle, as before)
    output            wram_ext_rd,     // level: CPU read cycle to work RAM in progress
    input      [15:0] wram_ext_q,      // read data; must hold the word for this read while wram_ext_rdy is high
    input             wram_ext_rdy,    // the external port has sampled the data for the current read
""", 1),
 (WORK_RAM_INST, """// P1-POCKET-TOP VARIANT: no on-chip work RAM. The CPU port goes to the external SRAM port (wram_ext_*). Port B
// (protection) is unused on GA2 (PROT_NONE): it reads open bus; a write to it is reported in simulation.
assign wram_ext_addr  = 16'(wram_a);
assign wram_ext_wdata = m_wdata;
assign wram_ext_be    = m_be;
assign wram_ext_we    = m_req && m_we && sel_wram;
assign wram_ext_rd    = m_req && !m_we && sel_wram;
assign wram_q         = wram_ext_q;
assign pr_q           = 16'hffff;
`ifdef SIMULATION
always @(posedge clk_sys) if (work_pr_we) $display("P1 VARIANT ERROR: write to work-RAM port B (protection), which this variant does not have");
`endif
""", 1),
 ("        else if (!m_we && !rd_wait) rd_wait <= 1'b1;\n        else begin\n",
  "        else if (!m_we && !rd_wait) rd_wait <= 1'b1;\n"
  "        else if (!m_we && sel_wram && !wram_ext_rdy) begin end   // P1-POCKET-TOP VARIANT: wait for the external SRAM sample\n"
  "        else begin\n", 1),
]

def apply(text, reps):
    for a, b, n in reps:
        assert text.count(a) == n, (a[:60], text.count(a), n)
        text = text.replace(a, b)
    return text

# the V25 group alone must reproduce the committed WC-sim variant body (same edit, same upstream)
wc_body = apply(src, V25)
assert WCV.read_text().endswith(wc_body), "V25 edit differs from experiments/WC-sim/rtl/sim_variants/s32_core_v25stub.sv"
out = apply(wc_body, SRAM)
hdr = f"""// SPDX-License-Identifier: GPL-3.0-or-later
//
// *** P1-POCKET-TOP SIMULATION-ONLY VARIANT. NOT A HARDWARE DECISION. ***
// Derived copy of references/s32/rtl/s32_core.sv (upstream meathax/s32 @ {head}); the pinned tree is untouched.
// Generated by experiments/P1-pocket-top/make_core_variant_p1.py (each replacement must match exactly):
//   (1) WC-sim V25 stub, identical to experiments/WC-sim/rtl/sim_variants/s32_core_v25stub.sv (checked by the generator):
//       reads of 0xA00100-0xA0015E answered by wc_v25_stub.
//   (2) external work RAM: + ports wram_ext_addr/wdata/be/we/rd (out), wram_ext_q/rdy (in) after fb_rd_pix;
//       the work_ram s32_big_dpram instance is replaced by assigns to those ports (port B unused on GA2, reads FFFF);
//       a work-RAM READ is acknowledged when wram_ext_rdy is high (after the one rd_wait cycle) instead of after rd_wait alone.
// Nothing else differs from upstream.
"""
if "--check" in sys.argv:
    ok = V.read_text() == hdr + out
    print("variant equals regenerated:", ok); sys.exit(0 if ok else 1)
Path(sys.argv[1]).parent.mkdir(parents=True, exist_ok=True)
Path(sys.argv[1]).write_text(hdr + out)
print(f"upstream {head}; V25 group (== WC-sim variant) + external work-RAM group applied")
