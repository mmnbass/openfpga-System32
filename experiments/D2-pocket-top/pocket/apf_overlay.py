#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""APF template overlay for the release configuration (rel): two of Analogue's core-template files with ADDITIVE changes only.

v0.3.0 (Michael 2026-11-30, A3M2 r2 #1, option A): the pad receiver (apf/io_pad_controller.v) exports one toggle, cont_poll_done,
which flips in the clk_74a cycle that writes cont4_trig, the 12th and last word of a completed poll; apf/apf_top.v passes it to
core_top. With it the Dock mouse report is taken when its X and Y words have landed, for any timing of the Pocket's words.

The overlay is defined by INSERTIONS into the pinned template files (TEMPLATE_REV); no template line is changed or removed:
  apf_overlay.py write  <core-template>/src/fpga      regenerate apf_overlay/<file> and <file>.patch from the template
  apf_overlay.py verify <core-template>/src/fpga      exit 0 only if every check below passes
  apf_overlay.py apply  <core-template>/src/fpga <project apf dir>   verify, then copy the overlay files over the project's copies
  apf_overlay.py selftest <core-template>/src/fpga    negative controls (each must make verify fail)
verify checks, per file:
  1. the template file's SHA-256 is the pinned upstream_sha256 (Analogue's file at TEMPLATE_REV, unmodified);
  2. the overlay file's SHA-256 is the pinned overlay_sha256;
  3. the overlay is byte-for-byte the template file with exactly the INSERTIONS below applied (same line endings);
  4. the committed unified diff (<file>.patch) is exactly difflib's diff of template -> overlay, and it has no removed line;
  5. the manifest (overlay.json) names exactly these files, this template revision and these hashes.
Analogue's licence header and attribution are kept unchanged at the top of each file; the inserted lines are marked "mmnbass"."""
import difflib, hashlib, json, shutil, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DIR = HERE / "apf_overlay"
MANIFEST = DIR / "overlay.json"
TEMPLATE_REV = "da3a021b1eaf742604d86d8dc9b33a6666263e6a"
CONFIGS = ("rel",)
# (anchor line, where, inserted lines); an anchor must occur exactly once; "before" / "after" the anchor line
INSERTIONS = {
    "apf/io_pad_controller.v": [
        ("// 2020-08-17 Analogue", "after", [
            "//",
            "// Modified 2026-11-30 by mmnbass (openfpga-System32, v0.3.0): ADDITIVE change only. One output, cont_poll_done, toggles",
            "// in the clock cycle that writes cont4_trig (the 12th and last word of a completed poll), so a core can tell when a",
            "// docked mouse report (cont4_key, cont4_joy, cont4_trig) is complete. Nothing else is changed: timing, polling, decoding",
            "// and reset behaviour are Analogue's. See experiments/D2-pocket-top/pocket/apf_overlay/OVERLAY.md.",
        ]),
        ("output  reg             rx_timed_out", "before", [
            "output  reg             cont_poll_done = 1'b0,   // mmnbass: toggles once per completed poll (with the cont4_trig write)",
        ]),
        ("                cont4_trig <= rx_word[15:0];", "after", [
            "                cont_poll_done <= ~cont_poll_done;   // mmnbass",
        ]),
    ],
    "apf/apf_top.v": [
        ("// controller data (pad) controller.", "before", [
            "// Modified 2026-11-30 by mmnbass (openfpga-System32, v0.3.0): ADDITIVE change only: cont_poll_done from io_pad_controller",
            "// to core_top (see experiments/D2-pocket-top/pocket/apf_overlay/OVERLAY.md). Nothing else is changed.",
        ]),
        ("    wire    [15:0]  cont4_trig;", "after", [
            "    wire            cont_poll_done;   // mmnbass",
        ]),
        ("    .cont4_trig         ( cont4_trig )", "before", [
            "    .cont_poll_done     ( cont_poll_done ),   // mmnbass",
        ]),
        ("    .cont4_trig             ( cont4_trig )", "before", [
            "    .cont_poll_done         ( cont_poll_done ),   // mmnbass",
        ]),
    ],
}


def sha(b):
    return hashlib.sha256(b).hexdigest()


def overlay_path(f, d=None):
    """the ONE overlay file for template destination f (Codex V030 r1 #2): verify, apply and d2_project_check C3 all use it"""
    return Path(d or DIR) / Path(f).name


def verified_overlays(tpl):
    """{destination: overlay bytes} after a full verify; raises SystemExit otherwise (apply and C3 use exactly these bytes)"""
    errs = verify(tpl, quiet=True)
    if errs:
        raise SystemExit(f"refusing: the APF overlay does not verify: {errs[0]}")
    return {f: overlay_path(f).read_bytes() for f in INSERTIONS}


def overlay_bytes(tb, ins):
    """the template bytes with the insertions applied, in the file's own line ending; raises on a missing / repeated anchor"""
    nl = b"\r\n" if b"\r\n" in tb else b"\n"
    lines = tb.split(nl)
    for anchor, where, new in ins:
        hits = [i for i, l in enumerate(lines) if l.decode("utf-8") == anchor]
        if len(hits) != 1:
            raise ValueError(f"anchor {anchor!r} occurs {len(hits)} times")
        i = hits[0] + (1 if where == "after" else 0)
        lines[i:i] = [x.encode("utf-8") for x in new]
    return nl.join(lines)


def patch_text(f, tb, ob):
    a = tb.decode("utf-8").splitlines(keepends=True); b = ob.decode("utf-8").splitlines(keepends=True)
    return "".join(difflib.unified_diff(a, b, f"template/{f}", f"overlay/{f}", n=2))


def write(tpl):
    tpl = Path(tpl); DIR.mkdir(exist_ok=True)
    man = {"what": "APF template overlay (additive): see apf_overlay.py / OVERLAY.md", "template_rev": TEMPLATE_REV,
           "configs": list(CONFIGS), "files": {}}
    for f, ins in INSERTIONS.items():
        tb = (tpl / f).read_bytes(); ob = overlay_bytes(tb, ins); name = Path(f).name
        (DIR / name).write_bytes(ob)
        (DIR / (name + ".patch")).write_text(patch_text(f, tb, ob), newline="")
        man["files"][f] = {"overlay": name, "patch": name + ".patch", "upstream_sha256": sha(tb), "overlay_sha256": sha(ob),
                           "inserted_lines": sum(len(x[2]) for x in ins)}
    MANIFEST.write_text(json.dumps(man, indent=1) + "\n")
    print(f"wrote {MANIFEST}")


def verify(tpl, d=DIR, quiet=False):
    tpl, d = Path(tpl), Path(d); errs = []
    try:
        man = json.loads((d / "overlay.json").read_text())
    except Exception as e:
        return [f"manifest unreadable: {e}"]
    if man.get("template_rev") != TEMPLATE_REV: errs.append(f"manifest template_rev {man.get('template_rev')} != {TEMPLATE_REV}")
    if man.get("configs") != list(CONFIGS): errs.append(f"manifest configs {man.get('configs')} != {list(CONFIGS)}")
    if sorted(man.get("files", {})) != sorted(INSERTIONS): errs.append(f"manifest files {sorted(man.get('files', {}))} != {sorted(INSERTIONS)}")
    for f, ins in INSERTIONS.items():
        m = man.get("files", {}).get(f, {})
        tp, op, pp = tpl / f, overlay_path(f, d), d / (Path(f).name + ".patch")
        if m.get("overlay") != op.name or m.get("patch") != pp.name:   # Codex V030 r1 #2: no other file name is accepted
            errs.append(f"{f}: manifest names overlay {m.get('overlay')!r} / patch {m.get('patch')!r}, not {op.name!r} / {pp.name!r}")
        if not (tp.is_file() and op.is_file() and pp.is_file()):
            errs.append(f"{f}: missing template / overlay / patch file"); continue
        tb, ob = tp.read_bytes(), op.read_bytes()
        if sha(tb) != m.get("upstream_sha256"): errs.append(f"{f}: template sha256 {sha(tb)[:12]} != pinned upstream {str(m.get('upstream_sha256'))[:12]}")
        if sha(ob) != m.get("overlay_sha256"): errs.append(f"{f}: overlay sha256 {sha(ob)[:12]} != pinned {str(m.get('overlay_sha256'))[:12]}")
        try:
            want = overlay_bytes(tb, ins)
        except ValueError as e:
            errs.append(f"{f}: {e}"); continue
        if ob != want: errs.append(f"{f}: the overlay is not exactly the template plus the declared insertions")
        pt = pp.read_bytes().decode("utf-8")
        if pt != patch_text(f, tb, ob): errs.append(f"{f}: {pp.name} is not the diff template -> overlay")
        body = [l for l in pt.splitlines() if not l.startswith(("---", "+++", "@@"))]
        if any(l.startswith("-") for l in body): errs.append(f"{f}: the patch removes or changes a template line")
        if sum(l.startswith("+") for l in body) != sum(len(x[2]) for x in ins): errs.append(f"{f}: added-line count differs from the insertions")
    if not quiet:
        for e in errs: print("FAIL", e)
        print("APF OVERLAY " + ("VERIFIED" if not errs else f"FAILED ({len(errs)})"))
    return errs


def apply(tpl, apf_dir):
    ov = verified_overlays(tpl); man = json.loads(MANIFEST.read_text()); out = {}
    for f, b in ov.items():
        dst = Path(apf_dir) / Path(f).relative_to("apf")
        if sha(dst.read_bytes()) != man["files"][f]["upstream_sha256"]:
            raise SystemExit(f"refusing: {dst} is not the pinned template file")
        dst.write_bytes(b); out[f] = sha(b)
        if out[f] != man["files"][f]["overlay_sha256"]:
            raise SystemExit(f"refusing: {dst} written with unexpected bytes")
    return {"manifest_sha256": sha(MANIFEST.read_bytes()), "files": out}


def selftest(tpl):
    tpl = Path(tpl); bad = 0
    if verify(tpl, quiet=True):
        print("selftest: the real overlay does not verify"); return 1
    def neg(name, mut):
        nonlocal bad
        with tempfile.TemporaryDirectory() as t:
            t = Path(t); shutil.copytree(DIR, t / "o"); tt = t / "tpl"; shutil.copytree(tpl / "apf", tt / "apf")
            mut(t / "o", tt)
            e = verify(tt, t / "o", quiet=True)
            print(f"negative {name}: {'caught: ' + e[0][:90] if e else 'NOT CAUGHT'}"); bad += not e
    def edit(p, a, b):
        s = p.read_bytes(); assert s.count(a) == 1, (p, a); p.write_bytes(s.replace(a, b))
    neg("overlay_changes_a_template_line", lambda o, t: edit(o / "io_pad_controller.v", b"BITLEN = 60", b"BITLEN = 61"))
    neg("overlay_extra_logic", lambda o, t: edit(o / "io_pad_controller.v", b"cont_poll_done <= ~cont_poll_done;", b"cont_poll_done <= ~cont_poll_done; rx_timed_out <= 0;"))
    neg("overlay_line_endings", lambda o, t: (o / "apf_top.v").write_bytes((o / "apf_top.v").read_bytes().replace(b"\r\n", b"\n")))
    neg("template_not_pinned", lambda o, t: edit(t / "apf" / "apf_top.v", b"core_top ic (", b"core_top  ic ("))
    neg("patch_file_edited", lambda o, t: (o / "apf_top.v.patch").write_bytes((o / "apf_top.v.patch").read_bytes() + b" "))
    neg("manifest_wrong_rev", lambda o, t: (o / "overlay.json").write_text((o / "overlay.json").read_text().replace(TEMPLATE_REV, "0" * 40)))
    neg("manifest_overlay_hash", lambda o, t: (o / "overlay.json").write_text(
        (o / "overlay.json").read_text().replace(json.loads((o / "overlay.json").read_text())["files"]["apf/apf_top.v"]["overlay_sha256"], "0" * 64)))
    neg("overlay_file_missing", lambda o, t: (o / "io_pad_controller.v").unlink())
    def other_name(o, t):   # Codex V030 r1 #2: a manifest naming another file (a copy of the real overlay) is refused
        shutil.copyfile(o / "apf_top.v", o / "apf_top_other.v")
        m = json.loads((o / "overlay.json").read_text()); m["files"]["apf/apf_top.v"]["overlay"] = "apf_top_other.v"
        (o / "overlay.json").write_text(json.dumps(m, indent=1) + "\n")
    neg("manifest_other_overlay_name", other_name)
    def extra_file(o, t):   # a third destination in the manifest is refused
        m = json.loads((o / "overlay.json").read_text()); m["files"]["apf/common.v"] = dict(m["files"]["apf/apf_top.v"], overlay="common.v", patch="common.v.patch")
        (o / "overlay.json").write_text(json.dumps(m, indent=1) + "\n")
    neg("manifest_third_file", extra_file)
    print("APF OVERLAY SELFTEST " + ("PASS" if not bad else f"FAIL ({bad} not caught)"))
    return 1 if bad else 0


if __name__ == "__main__":
    cmd, tpl = sys.argv[1], sys.argv[2]
    if cmd == "write": write(tpl)
    elif cmd == "verify": sys.exit(1 if verify(tpl) else 0)
    elif cmd == "apply": print(json.dumps(apply(tpl, sys.argv[3])))
    elif cmd == "selftest": sys.exit(selftest(tpl))
    else: sys.exit(__doc__)
