#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""cfg_scope_gate.py (lib/m32, coordinator 2026-12-19 after T12): every SHIPPED m32 configuration must be ACCEPTED (reason 0) by the
configuration decoder of the derived m32 top, with that top's own instance parameters. T12 (SCOPE_SEXT 0, withdrawn) refused OutRunners'
own configuration (games_m32/orunners.json: "sprite_ram": "external" -> word 13 = 0x0002 -> reason 5) and no check saw it.

The configurations: experiments/M32-profile/games_m32/*.json through u1_cfg.make (the bytes the package ships; no ROM data).
Two judges:
  model (default; no simulator: the project check, CI) - a Python model of u1_board_cfg_m32 whose scope comes from the TOP's TEXT: the
        instance parameters (SCOPE_ONLY / SCOPE_GUN / SCOPE_SEXT, module defaults otherwise) and the descriptor list of scope_u;
        complete / magic / checksum / scope / rest in the RTL's order (reason 1-5)
  --rtl  the derived top's REAL decoder (module text + instance parameters) under Verilator, fed the same bytes through ld_en / ld_addr
Usage: cfg_scope_gate.py [--top FILE | --ref GITREF] [--rtl] [--selftest]
  --ref: the top at that commit (git show). Exit 0 only if every shipped configuration is accepted (and, with --rtl, the model agrees
  with the RTL on every configuration). --selftest: the shipped top passes; T12's instance (SCOPE_SEXT 0) and a scope list without
  OutRunners' descriptor are refused, by the model and (with --rtl) by the RTL, with reasons 5 and 4.
"""
import json, re, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TOP = "experiments/M32-profile/rtl/derived/d2_core_top_m32.sv"
sys.path.insert(0, str(ROOT / "experiments/U1-universal"))
import u1_cfg  # noqa: E402


def shipped():
    return {p.stem: u1_cfg.make(json.loads(p.read_text())) for p in sorted((HERE / "games_m32").glob("*.json"))}


def strip_c(t):
    return re.sub(r"//[^\n]*", "", re.sub(r"/\*.*?\*/", "", t, flags=re.S))


SCOPE_PARAMS = ("SCOPE_ONLY", "SCOPE_GUN", "SCOPE_SEXT")


class ScopeParseError(ValueError):
    """The top's decoder scope cannot be accounted for: the gate refuses rather than assume a default (Codex CX7 r1 #1)."""


def vnum(s, width=None):
    """Value of a Verilog constant the gate understands: unsized decimal (0, 1), sized or unsized based literal (1'b0, 'b0, 32'h8300_0009,
    'd5, 1 'b 0), whitespace allowed. Truncated to the literal's size, then to the parameter's width (a [0:0] parameter given 2 is 0).
    Anything else (identifiers, expressions, x / z digits, signed literals) is REFUSED."""
    t = re.sub(r"\s+", "", s)
    m = re.fullmatch(r"(?:(\d+)?'([hHdDbBoO]))?([0-9a-fA-F][0-9a-fA-F_]*)", t)
    if not m or (not m.group(2) and not re.fullmatch(r"[0-9_]+", m.group(3))):
        raise ScopeParseError(f"unsupported constant {s.strip()!r}")
    base = {"h": 16, "d": 10, "b": 2, "o": 8}[m.group(2).lower()] if m.group(2) else 10
    try:
        v = int(m.group(3).replace("_", ""), base)
    except ValueError:
        raise ScopeParseError(f"unsupported constant {s.strip()!r}") from None
    if m.group(1):
        v &= (1 << int(m.group(1))) - 1
    return v & ((1 << width) - 1) if width else v


def split_overrides(txt):
    """'.NAME (value), . NAME(value)' -> [(NAME, value)]; positional or malformed overrides are REFUSED."""
    items, depth, cur = [], 0, ""
    for ch in txt:
        depth += (ch == "(") - (ch == ")")
        if ch == "," and depth == 0:
            items.append(cur); cur = ""
        else:
            cur += ch
    if cur.strip() or items:
        items.append(cur)
    out = []
    for it in items:
        m = re.fullmatch(r"\s*\.\s*(\w+)\s*\((.*)\)\s*", it, re.S)
        if not m:
            raise ScopeParseError(f"unsupported parameter override {it.strip()!r} (only named .NAME(value))")
        out.append((m.group(1), m.group(2)))
    return out


def decoder(top):
    """(module text, instance parameter text, {param: value}, [descriptors]) of the top's u1_board_cfg_m32.
    STRICT (Codex CX7 r1 #1): exactly one module definition and one instance (named cfg); every declared parameter is one of SCOPE_PARAMS
    with a constant default; every instance override is a named SCOPE_PARAMS override with a constant vnum() evaluates (any spacing,
    sized or unsized); no defparam. Anything else raises ScopeParseError. The elaborated check (--rtl) is the independent judge."""
    t = strip_c(top)
    mods = list(re.finditer(r"\bmodule\s+u1_board_cfg_m32\b.*?\bendmodule\b", t, re.S))
    if len(mods) != 1:
        raise ScopeParseError(f"u1_board_cfg_m32 defined {len(mods)} times")
    mod = mods[0].group(0)
    rest = t[:mods[0].start()] + t[mods[0].end():]
    bal = r"(?:[^()]|\((?:[^()]|\([^()]*\))*\))*"
    insts = list(re.finditer(r"\bu1_board_cfg_m32\s*(#\s*\((" + bal + r")\))?\s*(\w+)\s*\(", rest))
    if len(insts) != 1 or insts[0].group(3) != "cfg" or len(re.findall(r"\bu1_board_cfg_m32\b", rest)) != 1:
        raise ScopeParseError(f"want exactly one u1_board_cfg_m32 instance named cfg, found "
                              f"{[i.group(3) for i in insts]} ({len(re.findall(r'u1_board_cfg_m32', rest))} mentions)")
    if re.search(r"\bdefparam\b", t):
        raise ScopeParseError("defparam in the top")
    hdr = re.match(r"module\s+u1_board_cfg_m32\s*#\s*\((" + bal + r")\)\s*\(", mod, re.S)
    if not hdr:
        raise ScopeParseError("u1_board_cfg_m32 has no #( ) parameter header")
    P, W = {}, {}
    for d in hdr.group(1).split(","):
        m = re.fullmatch(r"\s*parameter\s+(?:(?:logic|bit|reg)\s*)?(?:\[\s*(\d+)\s*:\s*0\s*\]\s*)?(\w+)\s*=\s*(.+?)\s*", d, re.S)
        if not m or not m.group(1):
            raise ScopeParseError(f"unsupported parameter declaration {d.strip()!r} (want parameter [N:0] NAME = constant)")
        W[m.group(2)] = int(m.group(1)) + 1
        P[m.group(2)] = vnum(m.group(3), W[m.group(2)])
    if sorted(P) != sorted(SCOPE_PARAMS):
        raise ScopeParseError(f"module parameters {sorted(P)} != {sorted(SCOPE_PARAMS)}")
    if re.search(r"\b(?:parameter|localparam)\s+(?:\w+\s*)?(?:\[[^\]]*\]\s*)?SCOPE_\w+", mod[hdr.end():]):
        raise ScopeParseError("a second SCOPE_ declaration in the module body")
    seen = set()
    for k, v in split_overrides(insts[0].group(2) or ""):
        if k not in SCOPE_PARAMS or k in seen:
            raise ScopeParseError(f"override of unknown or repeated parameter {k}")
        seen.add(k)
        P[k] = vnum(v, W[k])
    su = re.search(r"wire\s+scope_u\s*=\s*(.*?);", mod, re.S)
    if not su or len(re.findall(r"\bscope_u\s*(?:<?=)(?!=)", mod)) != 1:
        raise ScopeParseError("scope_u not found, or assigned more than once")
    # CX7 r2 #8: the WHOLE predicate must match the grammar the model implements (a negated or otherwise altered term is refused):
    #   scope_u = HEAD && w[6] == 16'd0 && ... && w[11] == 16'd0;  HEAD = DISJ | ( DISJ );  DISJ = TERM { || TERM };
    #   TERM = dsc == 32'hH | ( dsc == 32'hH )
    x = re.sub(r"\s+", "", su.group(1))
    term = r"(?:dsc==32'h[0-9a-fA-F_]+|\(dsc==32'h[0-9a-fA-F_]+\))"
    disj = term + r"(?:\|\|" + term + r")*"
    zeros = "".join(f"&&w\\[{i}\\]==16'd0" for i in range(6, 12))
    if not re.fullmatch(r"(?:" + disj + r"|\(" + disj + r"\))" + zeros, x):
        raise ScopeParseError(f"scope_u is not in the grammar the gate's model covers: {su.group(1).strip()[:200]!r}")
    dl = [int(h.replace("_", ""), 16) for h in re.findall(r"dsc==32'h([0-9a-fA-F_]+)", x)]
    # comment-stripped texts: the --rtl tb elaborates exactly the module and the override text this parser read
    return mod, insts[0].group(1) or "", P, dl


def model(b, P, dl):
    """reason (0-5) of u1_board_cfg_m32 (the derived top's text) for the configuration bytes b"""
    w = [b[2 * i] | (b[2 * i + 1] << 8) for i in range(len(b) // 2)] + [0] * 32
    complete = len(b) == 64
    magic_ok = w[0] == 0x3353 and w[1] == 0x4332 and w[2] == 1
    sum_ok = sum(w[:32]) & 0xFFFF == 0
    d0, d1, d2, d3 = w[4] & 255, w[4] >> 8, w[5] & 255, w[5] >> 8
    dsc = d0 | d1 << 8 | d2 << 16 | d3 << 24
    scope_u = dsc in dl and all(w[i] == 0 for i in range(6, 12))
    only = P["SCOPE_ONLY"] != 0
    scope_ok = scope_u and (not only or dsc == P["SCOPE_ONLY"]) and (P["SCOPE_GUN"] or not d0 & 8)
    if w[14] & 0x8000:   # m32_derive.py T14 HS-N (v0.5.0 INT-B): word 13 bits 15:2 = block 1, word 15 bits 15:10 = block 0's words - 1,
        # word 29 bits 12:10 = marker 0 on byte 1 / marker-1 passes - 1; word 15 bit 9 and word 29 bits 15:13 reserved
        hl, n0, b1 = w[15] & 0x1FF, w[15] >> 10, (w[13] >> 2) << 1
        two = b1 != 0
        hs_end = b1 + hl - n0 - 1 if two else (w[14] & 0x7FFF) + hl
        hs_ok = not w[15] & 0x300 and (w[29] >> 13) == 0 and w[30] != 0 and not hs_end & 0x8000 and (w[29] >> 1) & 0x1FF <= hl and \
            ((n0 < hl and b1 > (w[14] & 0x7FFF) + n0) if two else n0 == 0)
    else:
        hs_ok = w[14] == w[15] == w[28] == w[29] == w[30] == 0
    ch_ok = ((w[3] >> 12) & 3) == 0 and ((w[3] >> 6) & 3) == 0 if w[3] & 0x8000 else w[3] == 0
    cb_ok = (w[12] >> 2) == 0 and (w[12] & 3) != 0 and ((w[12] & 3) == 2) == (d2 == 3) and ((w[12] & 3) == 3) == (d2 == 2)
    rest_ok = cb_ok and ch_ok and ((w[13] >> 2) == 0 or bool(w[14] & 0x8000)) and (P["SCOPE_SEXT"] or not w[13] & 2) and hs_ok   # T14 HS-N
    return 1 if not complete else 2 if not magic_ok else 3 if not sum_ok else 4 if not scope_ok else 5 if not rest_ok else 0


def rtl(top, cfgs):
    """{name: (reason, cfg_ok, spr_ext)} from the top's real decoder under Verilator"""
    mod, prm, _, _ = decoder(top)
    loads = []
    for i, (n, b) in enumerate(cfgs.items()):
        loads.append(f"        // {n}\n        rst_n <= 1'b0; @(posedge clk); rst_n <= 1'b1;")
        for k in range(32):
            loads.append(f"        ld({k}, 16'h{b[2 * k] | b[2 * k + 1] << 8:04x}, {i});")
        loads.append(f'        repeat (3) @(posedge clk); $display("CFG {n} reason=%0d ok=%0d spr_ext=%0d", reason[{i}], ok[{i}], sx[{i}]);')
    n = len(cfgs)
    insts = "\n".join(f"u1_board_cfg_m32 {prm} c{i} (.clk(clk), .ld_en(en[{i}]), .ld_addr(a), .ld_data(dd), .cfg_seen(), .cfg_ok(ok[{i}]), "
                      f".reason(reason[{i}]), .spr_ext(sx[{i}]));" for i in range(n))
    tb = f"""`timescale 1ns/1ps
module cfg_gate_tb;
reg clk = 0; always #5 clk = ~clk;
reg rst_n = 1'b1; reg [{n - 1}:0] en = 0; reg [7:0] a = 0; reg [15:0] dd = 0;
wire [{n - 1}:0] ok, sx; wire [3:0] reason [0:{n - 1}];
{insts}
task automatic ld(input int k, input [15:0] v, input int i); begin @(posedge clk); en[i] <= 1'b1; a <= 8'(2 * k); dd <= v; @(posedge clk); en[i] <= 1'b0; end endtask
initial begin
{chr(10).join(loads)}
    $display("CFG_GATE_TB DONE"); $finish;
end
endmodule
"""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "dec.sv").write_text("`default_nettype none\n" + mod + "\n`default_nettype wire\n")
        (d / "tb.sv").write_text(tb)
        r = subprocess.run(["verilator", "--binary", "--timing", "-Wno-fatal", "-Wno-lint", "-Wno-style", "-Wno-PINMISSING", "--top-module",
                            "cfg_gate_tb", "--Mdir", str(d / "obj"), str(d / "dec.sv"), str(d / "tb.sv")], capture_output=True, text=True)
        assert r.returncode == 0, "verilator build failed:\n" + r.stdout[-2000:] + r.stderr[-2000:]
        o = subprocess.run([str(d / "obj/Vcfg_gate_tb")], capture_output=True, text=True)
        assert o.returncode == 0 and "CFG_GATE_TB DONE" in o.stdout, o.stdout[-2000:] + o.stderr[-1000:]
    res = {}
    for m in re.finditer(r"^CFG (\S+) reason=(\d+) ok=(\d+) spr_ext=(\d+)", o.stdout, re.M):
        res[m[1]] = (int(m[2]), int(m[3]), int(m[4]))
    assert set(res) == set(cfgs), (res, list(cfgs))
    return res


def judge(top, use_rtl, label):
    cfgs = shipped()
    _, _, P, dl = decoder(top)
    print(f"{label}: SCOPE_ONLY={P['SCOPE_ONLY']:#x} SCOPE_GUN={P['SCOPE_GUN']} SCOPE_SEXT={P['SCOPE_SEXT']} scope descriptors "
          + ", ".join(f"{x:08x}" for x in dl))
    R = rtl(top, cfgs) if use_rtl else {}
    bad = 0
    for n, b in cfgs.items():
        mr = model(b, P, dl)
        line = f"  {n}: word13={b[26] | b[27] << 8:#06x} model reason {mr}"
        if use_rtl:
            rr = R[n][0]
            want_sx = int(bool(P["SCOPE_SEXT"]) and mr == 0 and bool((b[26] | b[27] << 8) & 2))   # spr_ext = SCOPE_SEXT && cfg_ok && w13[1]
            line += f", RTL reason {rr} (cfg_ok {R[n][1]}, spr_ext {R[n][2]}, model spr_ext {want_sx})"
            bad += rr != 0 or rr != mr or R[n][1] != int(rr == 0) or R[n][2] != want_sx   # CX7 r1 #1: cfg_ok and spr_ext judged too
        bad += mr != 0
        print(line + ("" if mr == 0 and (not use_rtl or R[n][0] == 0) else "  REFUSED / DISAGREE"))
    return bad, {n: model(b, P, dl) for n, b in cfgs.items()}, R


def selftest(top, use_rtl):
    ok = judge(top, use_rtl, "shipped top")[0] == 0
    inst = re.search(r"^u1_board_cfg_m32\s*(#\s*\(.*?\))?\s*cfg\s*\(", top, re.S | re.M)
    assert inst and not inst.group(1), "selftest expects the shipped instance without overrides"

    def with_inst(ov):
        return top[:inst.start()] + "u1_board_cfg_m32 " + ov + " cfg (" + top[inst.end():]
    nod = top.replace("dsc == 32'h83000009", "dsc == 32'h83000001", 1)
    assert nod != top
    # T12 in every spelling the elaborator accepts (CX7 r1 #1: whitespace before '(' and unsized 0 were read as the default 1)
    neg = [("T12 instance (SCOPE_SEXT 0)", with_inst("#(.SCOPE_SEXT(1'b0))"), 5),
           ("T12 spelled .SCOPE_SEXT (1'b0)", with_inst("#(.SCOPE_SEXT (1'b0))"), 5),
           ("T12 spelled .SCOPE_SEXT(0)", with_inst("#(.SCOPE_SEXT(0))"), 5),
           ("T12 spelled # ( . SCOPE_SEXT ( 'b0 ) )", with_inst("# ( . SCOPE_SEXT ( 'b0 ) )"), 5),
           ("T12 spelled .SCOPE_SEXT(2) (truncated to [0:0])", with_inst("#(.SCOPE_SEXT(2))"), 5),
           ("scope list without 83000009", nod, 4)]
    for name, t, want in neg:
        b, mr, R = judge(t, use_rtl, name)
        got = mr.get("orunners")
        good = b != 0 and got == want and (not use_rtl or R["orunners"][0] == want)
        print(f"  negative {name}: orunners model reason {got}" + (f", RTL reason {R['orunners'][0]}" if use_rtl else "") +
              f", expected {want}: {'DETECTED' if good else 'NOT DETECTED'}")
        ok &= good
    # T14 HS-N (v0.5.0 INT-B): OutRunners' configuration with the score-block extension fields altered; the model and the RTL must
    # give the stated reason for each (a valid two-block table and marker 0 on byte 0 are accepted; the rest are refused, reason 5)
    base = shipped()["orunners"]

    def alt(words):
        w = [base[2 * i] | base[2 * i + 1] << 8 for i in range(32)]
        for k, f in words.items():
            w[k] = f(w[k]) & 0xFFFF
        w[31] = 0; w[31] = (-sum(w)) & 0xFFFF
        return bytes(x for v in w for x in (v & 255, v >> 8))
    hv = {"hsn_two_ok": (alt({13: lambda v: v | (0x7200 >> 1) << 2, 15: lambda v: v | 9 << 10}), 0),
          "hsn_m0_byte0": (alt({29: lambda v: v & ~0x400}), 0),
          "hsn_b1_low": (alt({13: lambda v: v | 0x4}), 5),
          "hsn_b1_top": (alt({13: lambda v: v | (0x7FFE >> 1) << 2}), 5),
          "hsn_n0_one": (alt({15: lambda v: v | 1 << 10}), 5),
          "hsn_n0_all": (alt({13: lambda v: v | (0x7200 >> 1) << 2, 15: lambda v: v | 29 << 10}), 5),
          "hsn_w15b9": (alt({15: lambda v: v | 0x200}), 5),
          "hsn_w15b8": (alt({15: lambda v: v | 0x100}), 5),   # V050-PUB #4: 257+ words (not double buffered in the 512-word buffer)
          "hsn_res29": (alt({29: lambda v: v | 0x2000}), 5)}
    assert u1_cfg.decode(hv["hsn_two_ok"][0], "fx")[0] in (0, 4, 5)   # the bytes are well formed (complete, magic, checksum)
    _, _, P, dl = decoder(top)
    RH = rtl(top, {k: v[0] for k, v in hv.items()}) if use_rtl else {}
    for k, (b, want) in hv.items():
        mr = model(b, P, dl)
        good = mr == want and (not use_rtl or RH[k][0] == want)
        print(f"  HS-N {k}: model reason {mr}" + (f", RTL reason {RH[k][0]}" if use_rtl else "") + f", expected {want}: {'OK' if good else 'WRONG'}")
        ok &= good
    # overrides / declarations the parser cannot account for are REFUSED, never defaulted
    loc = top.index("    parameter [0:0]  SCOPE_SEXT = 1'b1")
    unk = [("positional override", with_inst("#(32'd0, 1'b1, 1'b0)")),
           ("non-constant override", with_inst("#(.SCOPE_SEXT(EXT_OFF))")),
           ("expression override", with_inst("#(.SCOPE_SEXT(1'b1 - 1'b1))")),
           ("x literal", with_inst("#(.SCOPE_SEXT(1'bx))")),
           ("unknown parameter", with_inst("#(.SCOPE_EXT(1'b0))")),
           ("repeated override", with_inst("#(.SCOPE_SEXT(1'b1), .SCOPE_SEXT(1'b0))")),
           ("defparam", top + "\ndefparam cfg.SCOPE_SEXT = 1'b0;\n"),
           ("second instance", top + "\nu1_board_cfg_m32 #(.SCOPE_SEXT(0)) cfg2 ();\n"),
           ("untyped default", top[:loc] + "    parameter SCOPE_SEXT = 1'b1" + top[loc + len("    parameter [0:0]  SCOPE_SEXT = 1'b1"):]),
           ("extra scope_u term", top.replace("w[11] == 16'd0;", "w[11] == 16'd0 && w[12][2];", 1)),
           # CX7 r2 #8: the term count and descriptor list are unchanged, the polarity is not
           ("negated descriptor !(dsc == ...)", top.replace("(dsc == 32'h83000009", "(!(dsc == 32'h83000009)", 1)),
           ("negated descriptor dsc != ...", top.replace("(dsc == 32'h83000009", "(dsc != 32'h83000009", 1)),
           ("descriptor OR'd with 1", top.replace("(dsc == 32'h83000009", "(1'b1 || dsc == 32'h83000009", 1)),
           ("second scope_u assignment", top.replace("wire       scope_u   =", "wire       scope_u_x; assign scope_u = 1'b1;\n    wire       scope_u   =", 1))]
    for name, t in unk:
        assert t != top, name
        try:
            decoder(t)
            good = False
        except ScopeParseError as e:
            good, why = True, str(e)
        print(f"  unaccountable {name}: {'REFUSED (' + why + ')' if good else 'ACCEPTED (gate defect)'}")
        ok &= good
    print("CFG SCOPE GATE SELFTEST", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def main(a):
    if "--ref" in a:
        top = subprocess.run(["git", "-C", str(ROOT), "show", f"{a[a.index('--ref') + 1]}:{TOP}"], capture_output=True, text=True, check=True).stdout
    else:
        top = Path(a[a.index("--top") + 1] if "--top" in a else ROOT / TOP).read_text()
    use_rtl = "--rtl" in a
    if "--selftest" in a:
        return selftest(top, use_rtl)
    try:
        bad = judge(top, use_rtl, "top")[0]
    except ScopeParseError as e:   # never a default: a top the gate cannot account for FAILS
        print(f"top: REFUSED: {e}")
        bad = 1
    print("CFG SCOPE GATE", "PASS" if not bad else f"FAIL ({bad})")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
