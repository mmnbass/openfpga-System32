#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Synthesis-settings experiment (Michael 2026-12-02: identical RTL, controlled seeds, compare speed / balanced / area settings; the
production settings must not change). ONE table of named sets; each set replaces only the named GLOBAL assignments of the generated
QSF. Every other assignment (physical synthesis, router duplication, fast I/O registers, the SDC, the seed) is untouched.

  set        OPTIMIZATION_MODE            OPTIMIZATION_TECHNIQUE   MUX_RESTRUCTURE
  speed      "HIGH PERFORMANCE EFFORT"    SPEED                    OFF       the PRODUCTION set: the QSF is returned unchanged, byte for byte
  bal        "BALANCED"                   BALANCED                 OFF
  balmux     "BALANCED"                   BALANCED                 ON
  area       "AGGRESSIVE AREA"            AREA                     ON
  speedmux   "HIGH PERFORMANCE EFFORT"    SPEED                    AUTO
  speedmuxpk "HIGH PERFORMANCE EFFORT"    SPEED                    AUTO      + ALM_REGISTER_PACKING_EFFORT HIGH (ADDED; m32 only)

ADDED keys (lib/m32, primary 2026-12-19): fitter assignments the production QSF does NOT make (Quartus's default applies). A set
naming one ADDS exactly one global line after MUX_RESTRUCTURE's; apply() refuses a base QSF that already assigns it. speedmuxpk is
speedmux + ALM_REGISTER_PACKING_EFFORT HIGH (dense ALM register packing; the fitter spreads logic at 100 % of LABs, h1 fits); only
m32 may request it (tools/ci_request.py SET_PROFILES). Its post-fit check (`postfit` below) reads the fit report and log and FAILS
unless the Fitter Settings table reports the ALM register packing effort as High and no warning / error names the assignment.

A set other than speed is an EXPERIMENT: its project is refused by d2_project_check.py (C6 and the explicit synth-set check) and by
the configuration identity (the QSF hash), run.json carries "synth_set", and the CI artifacts carry the set in their names.

Value strings, provenance:
  [M] "HIGH PERFORMANCE EFFORT" / SPEED / OFF: the production QSF; Quartus 25.1std Lite reports them as "High Performance Effort
      optimization mode selected" (Info 16303), "Optimization Technique ; Speed", "Restructure Multiplexers ; Off" (rc3 fits).
  [D] "AGGRESSIVE AREA" / AREA / ON: the pinned upstream's own project references/s32/verif/quartus_v60/area/v60_area.qsf.
  [D] BALANCED (technique) / AUTO (multiplexers): the DEFAULT column of the same 25.1std map report ("Balanced", "Auto");
      "BALANCED" (mode): Quartus's documented default optimization mode.
  None of the experimental strings has been compiled by this project's toolchain yet. A wrong string must fail the run, never fall
  back silently: `postmap` below reads the map report and log of the run and FAILS unless Quartus reports exactly the requested
  technique, multiplexer setting and optimization mode, and no message mentions one of the three assignments.

  synth_settings.py experiment --set S --base <speed project> --exp <project made with --synth-set S>
        the experimental project is the production project + the set, nothing else: same files, every file identical except
        ga2_d2.qsf and run.json; the QSF differs in exactly the set's lines (and equals apply(base QSF, S)); run.json differs only by
        "synth_set" and the QSF's hash. Exit 1 otherwise. (speed: both projects identical in every file.)
  synth_settings.py postmap --set S --map-rpt ga2_d2.map.rpt --map-log map.log
        Quartus used the requested settings (see above). Exit 1 otherwise.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
PRODUCTION = "speed"
KEYS = ("OPTIMIZATION_MODE", "OPTIMIZATION_TECHNIQUE", "MUX_RESTRUCTURE")
BASE = {"OPTIMIZATION_MODE": '"HIGH PERFORMANCE EFFORT"', "OPTIMIZATION_TECHNIQUE": "SPEED", "MUX_RESTRUCTURE": "OFF"}
SETS = {
    "speed": {},
    "bal": {"OPTIMIZATION_MODE": '"BALANCED"', "OPTIMIZATION_TECHNIQUE": "BALANCED"},
    "balmux": {"OPTIMIZATION_MODE": '"BALANCED"', "OPTIMIZATION_TECHNIQUE": "BALANCED", "MUX_RESTRUCTURE": "ON"},
    "area": {"OPTIMIZATION_MODE": '"AGGRESSIVE AREA"', "OPTIMIZATION_TECHNIQUE": "AREA", "MUX_RESTRUCTURE": "ON"},
    "speedmux": {"MUX_RESTRUCTURE": "AUTO"},
    "speedmuxpk": {"MUX_RESTRUCTURE": "AUTO", "ALM_REGISTER_PACKING_EFFORT": "HIGH"},
}
ADDED = ("ALM_REGISTER_PACKING_EFFORT",)   # absent from the production QSF (value None = not assigned); a set may add one line
# Where Quartus records an ADDED fitter assignment: the flow report's "Flow Non-Default Global Settings" row (Assignment Name ; Value ;
# ...). The fit report's Fitter Settings table does NOT list ALM_REGISTER_PACKING_EFFORT (Quartus 25.1std Lite, measured on xfit p1 seed 3,
# run 50477952510: no row, while ga2_d2.flow.rpt has '; ALM_REGISTER_PACKING_EFFORT ; High ;'); the first form of this check read the fit
# report and therefore failed closed on every run.
FLOW_ROW = {"ALM_REGISTER_PACKING_EFFORT": re.compile(r"(?m)^;\s*(ALM_REGISTER_PACKING_EFFORT)\s*;\s*([^;]*?)\s*;")}
QSF, RUN = "ga2_d2.qsf", "run.json"
# what Quartus reports (map report "Analysis & Synthesis Settings" rows; Info 16303 in the map log)
REPORT_ROW = {"OPTIMIZATION_TECHNIQUE": "Optimization Technique", "MUX_RESTRUCTURE": "Restructure Multiplexers"}
MAP_START = re.compile(r"(?m)^Info: Running Quartus Prime Analysis & Synthesis\s*$")
MAP_DONE = re.compile(r"(?m)^Info: Quartus Prime Analysis & Synthesis was successful\. 0 errors")
MODE_MSG = re.compile(r"(?m)^\s*Info \(\d+\): (.+?) optimization mode selected")   # Info (16303) in 25.1std


class SetError(Exception):
    pass


def values(name):
    """-> {key: QSF value} of the set (all three keys)."""
    if name not in SETS:
        raise SetError(f"unknown synthesis-settings set {name!r} (known: {', '.join(SETS)})")
    return {**BASE, **{k: None for k in ADDED}, **SETS[name]}


def line(key, value):
    return f"set_global_assignment -name {key} {value}"


def _find(lines, key):
    """Indices of the GLOBAL assignment lines of key (comment lines never match: the line must start with set_global_assignment)."""
    rx = re.compile(r"^\s*set_global_assignment\s+-name\s+" + re.escape(key) + r"(\s|$)")
    return [i for i, ln in enumerate(lines) if rx.match(ln)]


def apply(qsf, name):
    """The QSF text with the set applied. speed: the SAME object, unchanged. Any other set: each of the set's keys must be assigned
    exactly once, with exactly the production value (so a template change is noticed, never silently overridden); only that value
    changes, line endings and every other byte stay."""
    vals = values(name)
    if name == PRODUCTION:
        return qsf
    lines = qsf.split("\n")                      # a trailing "\r" stays on each line (the template's CRLF)
    for key in KEYS:
        idx = _find(lines, key)
        if len(idx) != 1:
            raise SetError(f"{key}: {len(idx)} global assignments in the QSF (want exactly 1)")
        body = lines[idx[0]].rstrip("\r")
        if body != line(key, BASE[key]):
            raise SetError(f"{key}: the QSF has {body!r}, the production line is {line(key, BASE[key])!r}")
        if key in SETS[name]:
            lines[idx[0]] = line(key, vals[key]) + lines[idx[0]][len(body):]
    for key in ADDED:                            # absent in production; a set naming it adds one line after MUX_RESTRUCTURE's
        if _find(lines, key):
            raise SetError(f"{key}: the QSF already assigns it (the production QSF must not)")
    at = _find(lines, "MUX_RESTRUCTURE")[0]
    eol = "\r" if lines[at].endswith("\r") else ""
    for key in reversed([k for k in ADDED if k in SETS[name]]):
        lines.insert(at + 1, line(key, vals[key]) + eol)
    return "\n".join(lines)


def qsf_values(qsf):
    """-> {key: value text or None} as the QSF has them (None unless assigned exactly once)."""
    lines = qsf.split("\n")
    out = {}
    for key in KEYS:
        idx = _find(lines, key)
        out[key] = lines[idx[0]].rstrip("\r").split(f"-name {key}", 1)[1].strip() if len(idx) == 1 else None
    for key in ADDED:                            # None = not assigned (production); more than one line never matches a set
        idx = _find(lines, key)
        out[key] = None if not idx else lines[idx[0]].rstrip("\r").split(f"-name {key}", 1)[1].strip() if len(idx) == 1 else "<several>"
    return out


def which_set(qsf):
    """Name of the set whose three values the QSF has, or None."""
    got = qsf_values(qsf)
    for name in SETS:
        if got == values(name):
            return name
    return None


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


CHECK_OUTPUTS = ("files_synth_checked.f",)   # base-relative paths written into a project by d2_project_check.py (not by prepare_quartus_d2.py)


def experiment(base, exp, name):
    """-> (fails, notes): exp is base + the set and nothing else."""
    base, exp = Path(base), Path(exp)
    fails, notes = [], []
    vals = values(name)
    # files_synth_checked.f is the output of d2_project_check.py (its C10 list), written into whichever project it checked; the
    # production project is checked before the experiment is built, so it is not a project file of either (as C4 of the check
    # already treats it). Nothing else is ignored.
    # Exempt by exact project-root path only (Codex E2 r1 #5): a file of the same name anywhere else is compared like any other.
    fb = sorted(r for r in (p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file()) if r not in CHECK_OUTPUTS)
    # Only the BASE may carry it (it alone was checked before this comparison; Codex E2 r2 #5): a copy in the experiment is a difference.
    fe = sorted(p.relative_to(exp).as_posix() for p in exp.rglob("*") if p.is_file())
    if fb != fe:
        fails.append(f"E1 file lists differ: only in base {sorted(set(fb) - set(fe))[:5]}, only in exp {sorted(set(fe) - set(fb))[:5]}")
    else:
        notes.append(f"E1 same {len(fb)} files in both projects")
    may = {QSF, RUN} if name != PRODUCTION else set()
    diff = [f for f in fb if f in fe and (base / f).read_bytes() != (exp / f).read_bytes()]
    extra = [f for f in diff if f not in may]
    if extra:
        fails.append(f"E2 files other than {sorted(may)} differ: {extra[:8]}")
    else:
        notes.append(f"E2 every file identical except {sorted(diff) if diff else 'none'}")
    qb, qe = (base / QSF).read_bytes().decode(), (exp / QSF).read_bytes().decode()
    try:
        want = apply(qb, name)
    except SetError as e:
        fails.append(f"E3 the base QSF is not the production QSF: {e}")
        want = None
    if want is not None:
        if qe != want:
            fails.append("E3 the experimental QSF is not apply(base QSF, set)")
        lb, le = qb.split("\n"), qe.split("\n")
        added = [b.rstrip("\r") for b in le if any(re.match(r"^\s*set_global_assignment\s+-name\s+" + k + r"(\s|$)", b) for k in ADDED)]
        le = [b for b in le if b.rstrip("\r") not in added]
        want_added = [line(k, vals[k]) for k in ADDED if k in SETS[name]]
        if added != want_added:
            fails.append(f"E3 QSF lines added {added}, want exactly {want_added}")
        elif added:
            notes.append(f"E3 QSF: {len(added)} line(s) added, exactly the set's: " + "; ".join(a.split("-name ")[1] for a in added))
        changed = [(a.rstrip("\r"), b.rstrip("\r")) for a, b in zip(lb, le) if a != b] if len(lb) == len(le) else None
        expect = [(line(k, BASE[k]), line(k, vals[k])) for k in KEYS if k in SETS[name] and vals[k] != BASE[k]]
        if changed is None or sorted(changed) != sorted(expect):
            fails.append(f"E3 QSF lines changed {changed}, want exactly {expect}")
        else:
            notes.append(f"E3 QSF: {len(changed)} line(s) changed, exactly the set's: " + "; ".join(f"{a.split('-name ')[1]} -> {b.split('-name ')[1]}" for a, b in changed))
        if which_set(qe) != name:
            fails.append(f"E3 the experimental QSF reads as set {which_set(qe)!r}, want {name!r}")
    rb, re_ = json.loads((base / RUN).read_text()), json.loads((exp / RUN).read_text())
    if "synth_set" in rb:
        fails.append(f"E4 the base run.json carries synth_set {rb['synth_set']!r} (the base must be the production project)")
    if name == PRODUCTION:
        if rb != re_:
            fails.append("E4 run.json differs (speed: must be identical)")
    else:
        if re_.get("synth_set") != name:
            fails.append(f"E4 the experimental run.json has synth_set {re_.get('synth_set')!r}, want {name!r}")
        if re_.get("project_files", {}).get(QSF) != sha(exp / QSF):
            fails.append("E4 the experimental run.json does not hash its own QSF")
        strip = lambda r: {**{k: v for k, v in r.items() if k != "synth_set"}, "project_files": {k: v for k, v in r.get("project_files", {}).items() if k != QSF}}
        if strip(rb) != strip(re_):
            fails.append("E4 run.json differs beyond synth_set and the QSF hash: " + ", ".join(sorted(k for k in set(rb) | set(re_) if rb.get(k) != re_.get(k) and k != "synth_set"))[:300])
    if not [f for f in fails if f.startswith("E4")]:
        notes.append("E4 run.json: identical" if name == PRODUCTION else f"E4 run.json: identical except synth_set = {name!r} and the QSF hash")
    return fails, notes


def report_rows(map_rpt):
    """-> {row name: setting text} for the two settings rows of the map report (first occurrence; None when absent)."""
    out = {}
    for row in REPORT_ROW.values():
        m = re.search(r"(?m)^;\s*" + re.escape(row) + r"\s*;\s*([^;]*?)\s*;", map_rpt)
        out[row] = m.group(1) if m else None
    return out


def postmap(map_rpt, map_log, name):
    """-> (fails, notes): Quartus compiled with exactly the requested set."""
    vals = values(name)
    fails, notes = [], []
    # P0 (Codex E2 r1 #3): absence of evidence is not evidence. The map log must be the complete log of a successful run, so that
    # "no mode announced" (Balanced) and "no warning names a setting" are read from a whole log, never from an empty or cut one.
    starts, dones = [m.start() for m in MAP_START.finditer(map_log)], [m.start() for m in MAP_DONE.finditer(map_log)]
    if not (len(starts) == 1 and len(dones) == 1 and starts[0] < dones[0]):   # one invocation, in order (Codex E2 r2 N3)
        fails.append("P0 the map log is missing, empty or incomplete (needs exactly one 'Running Quartus Prime Analysis & "
                     "Synthesis' followed by exactly one 'Quartus Prime Analysis & Synthesis was successful'); P2 / P3 cannot be judged")
        return fails, notes
    if not map_rpt.strip():
        fails.append("P0 the map report is missing or empty")
        return fails, notes
    notes.append("P0 complete map log of a successful run, map report present")
    rows = report_rows(map_rpt)
    for key, row in REPORT_ROW.items():
        want = vals[key].strip('"')
        got = rows[row]
        if got is None or got.upper() != want.upper():
            fails.append(f"P1 map report '{row}' = {got!r}, want {want!r}")
        else:
            notes.append(f"P1 map report '{row}' = {got}")
    want_mode = vals["OPTIMIZATION_MODE"].strip('"')
    modes = MODE_MSG.findall(map_log)
    if want_mode == "BALANCED":                  # the default mode: Quartus announces a mode only when one was selected
        other = [m for m in modes if m.upper() != want_mode]
        if other:
            fails.append(f"P2 map log announces optimization mode {other[0]!r}, want Balanced (the default, or announced as such)")
        else:
            notes.append("P2 map log: " + ("Balanced optimization mode selected" if modes else "no optimization mode announced (Balanced is the default)"))
    elif not modes or any(m.upper() != want_mode for m in modes):
        fails.append(f"P2 map log announces optimization mode {modes[:2]}, want {want_mode!r} (Info 16303: '<mode> optimization mode selected')")
    else:
        notes.append(f"P2 map log: {modes[0]} optimization mode selected")
    bad = [ln.strip()[:200] for ln in map_log.splitlines()
           if re.match(r"\s*(Warning|Critical Warning|Error)\b", ln) and any(k in ln for k in KEYS)]
    if bad:
        fails.append(f"P3 the map log has {len(bad)} warning / error line(s) naming a settings assignment: {bad[0]}")
    else:
        notes.append("P3 no warning or error names " + ", ".join(KEYS))
    bad = [ln.strip()[:200] for ln in map_log.splitlines() if re.match(r"\s*(Warning|Critical Warning|Error)\b", ln) and any(k in ln for k in ADDED)]
    if bad:
        fails.append(f"P3 the map log has {len(bad)} warning / error line(s) naming an added assignment: {bad[0]}")
    return fails, notes


FIT_START = re.compile(r"(?m)^Info: Running Quartus Prime Fitter\s*$")
FIT_DONE = re.compile(r"(?m)^Info: Quartus Prime Fitter was successful\. 0 errors")


def postfit(flow_rpt, fit_log, name):
    """-> (fails, notes): the fitter used exactly the set's ADDED assignments (none: the Quartus default, no row asserted)."""
    vals = values(name)
    fails, notes = [], []
    starts, dones = FIT_START.findall(fit_log), FIT_DONE.findall(fit_log)
    if len(starts) != 1 or len(dones) != 1 or not flow_rpt.strip():
        return ["F0 the fit log / report is missing, empty or incomplete (one 'Running Quartus Prime Fitter', one 'Fitter was "
                "successful', a flow report)"], notes
    notes.append("F0 complete fit log of a successful run, flow report present")
    for key in ADDED:
        rows = FLOW_ROW[key].findall(flow_rpt)
        if vals[key] is None:
            notes.append(f"F1 {key} not assigned by set {name!r}: the Quartus default (flow report rows {rows[:1] or 'none'})")
        elif len(rows) != 1 or rows[0][1].upper() != vals[key].upper():
            fails.append(f"F1 flow report non-default global {key} rows {rows}, want exactly one = {vals[key]!r}")
        else:
            notes.append(f"F1 flow report non-default global '{rows[0][0]}' = {rows[0][1]}")
    bad = [ln.strip()[:200] for ln in fit_log.splitlines() if re.match(r"\s*(Warning|Critical Warning|Error)\b", ln) and any(k in ln for k in ADDED)]
    if bad:
        fails.append(f"F2 the fit log has {len(bad)} warning / error line(s) naming an added assignment: {bad[0]}")
    else:
        notes.append("F2 no warning or error names " + ", ".join(ADDED))
    return fails, notes


ID_ALLOWED = (   # (pattern, required): the ONLY configuration-identity failures an experiment may cause
    (re.compile(r"^C1 run\.json differs at synth_set: reference None, got '(?P<set>[a-z]+)'$"), True),
    (re.compile(r"^C3 qsf sha256 [0-9a-f]{64} != reference [0-9a-f]{64}$"), True),
    (re.compile(r"^C1 run\.json differs at project_files\.ga2_d2\.qsf: "), False),
    (re.compile(r"^C4 project file ga2_d2\.qsf differs from the reference "), False),
)
PC_ALLOWED = (
    (re.compile(r"^FAIL  C11 run\.json carries synth_set '(?P<set>[a-z]+)': a synthesis-settings EXPERIMENT"), True),
    (re.compile(r"^FAIL  C6 synthesis settings are the production set .*the QSF reads as set '(?P<set>[a-z]+)'"), True),
    (re.compile(r"^FAIL  C6 the QSF begins with d2_pocket_io\.apply"), False),
)


def refusal(identity_json, project_check_txt, name):
    """-> (fails, notes): the experimental project was refused for exactly the settings change (Codex E2 r1 #2). The identity verdict
    must be a structured FAIL whose failures are all of the expected kinds, with the synth_set and QSF-hash ones present and naming
    this set; the project check must fail C11 and the C6 settings line for this set, and nothing else."""
    fails, notes = [], []
    if name == PRODUCTION:
        return [f"R0 set {name!r} is production: nothing to refuse"], notes
    try:
        j = json.loads(Path(identity_json).read_text())
    except (OSError, ValueError) as e:
        return [f"R1 no structured identity verdict ({e.__class__.__name__}): a tool error is not a refusal"], notes
    if j.get("kind") != "CONFIGURATION" or j.get("result") != "FAIL" or not j.get("failures"):
        fails.append(f"R1 identity verdict kind={j.get('kind')!r} result={j.get('result')!r} with {len(j.get('failures') or [])} failure(s), want a CONFIGURATION FAIL")
    pc = Path(project_check_txt).read_text(errors="replace") if Path(project_check_txt).is_file() else ""
    pcf = [ln.rstrip() for ln in pc.splitlines() if ln.startswith("FAIL")]
    # the report must be complete: its final verdict, counting exactly the FAIL lines read (Codex E2 r2 N2)
    verdict = re.findall(r"(?m)^D2 PROJECT CHECK FAIL \((\d+)\)\s*$", pc)
    if len(verdict) != 1 or int(verdict[0]) != len(pcf):
        fails.append(f"R1 project-check report incomplete or inconsistent: final verdicts {verdict}, {len(pcf)} FAIL line(s) read")
    for label, items, allowed in (("identity", list(j.get("failures") or []), ID_ALLOWED), ("project check", pcf, PC_ALLOWED)):
        seen = [False] * len(allowed)
        for it in items:
            hit = [i for i, (rx, _) in enumerate(allowed) if rx.search(it)]
            if not hit:
                fails.append(f"R2 unexpected {label} failure (not caused by the settings change): {it[:200]}")
                continue
            m = allowed[hit[0]][0].search(it)
            if "set" in m.groupdict() and m.group("set") != name:
                fails.append(f"R2 {label} failure names set {m.group('set')!r}, want {name!r}: {it[:160]}")
            seen[hit[0]] = True
        for i, (rx, req) in enumerate(allowed):
            if req and not seen[i]:
                fails.append(f"R3 required {label} failure missing: /{rx.pattern[:70]}/")
        if not [f for f in fails if label in f]:
            notes.append(f"R {label}: {len(items)} failure(s), all caused by set {name!r}, the required ones present")
    return fails, notes


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("experiment"); e.add_argument("--set", required=True); e.add_argument("--base", type=Path, required=True); e.add_argument("--exp", type=Path, required=True)
    p = sub.add_parser("postmap"); p.add_argument("--set", required=True); p.add_argument("--map-rpt", type=Path, required=True); p.add_argument("--map-log", type=Path, required=True)
    f = sub.add_parser("postfit"); f.add_argument("--set", required=True); f.add_argument("--flow-rpt", type=Path, required=True); f.add_argument("--fit-log", type=Path, required=True)
    r = sub.add_parser("refusal"); r.add_argument("--set", required=True); r.add_argument("--identity-json", type=Path, required=True); r.add_argument("--project-check", type=Path, required=True)
    a = ap.parse_args(argv)
    title = {"experiment": "SYNTH-SETTINGS PROJECT CHECK", "postmap": "SYNTH-SETTINGS POST-MAP CHECK", "postfit": "SYNTH-SETTINGS POST-FIT CHECK", "refusal": "SYNTH-SETTINGS REFUSAL CHECK"}[a.cmd]
    try:
        if a.cmd == "experiment":
            fails, notes = experiment(a.base, a.exp, a.set)
        elif a.cmd == "refusal":
            values(a.set)
            fails, notes = refusal(a.identity_json, a.project_check, a.set)
        elif a.cmd == "postfit":
            rd = lambda f: f.read_text(errors="replace") if f.is_file() else ""
            fails, notes = postfit(rd(a.flow_rpt), rd(a.fit_log), a.set)
        else:
            rd = lambda f: f.read_text(errors="replace") if f.is_file() else ""
            fails, notes = postmap(rd(a.map_rpt), rd(a.map_log), a.set)
    except SetError as x:
        print(f"FAIL  {x}")
        print(f"\n{title} FAIL (1)")
        return 1
    print(f"set {a.set}" + (" (PRODUCTION)" if a.set == PRODUCTION else " (EXPERIMENT: not a release configuration)"))
    for n in notes:
        print("ok    " + n)
    for f in fails:
        print("FAIL  " + f)
    print(f"\n{title} {'PASS' if not fails else 'FAIL (' + str(len(fails)) + ')'}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
