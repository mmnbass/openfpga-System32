#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""verify_release_inputs.py: show that a Quartus project prepared from this public repository has exactly the build inputs of one of
the six v0.5.0 bitstreams, using that bitstream's configuration reference (made from the preserved evidence of the CI fit that
produced it: its run.json, QSF, SDC, source hashes and bitstream provenance; the artifact digests are recorded in the reference):

    profile  bitstream          CI run       seed  build dir     reference (experiments/D2-pocket-top/reference/)
    std      bitstream.rbf_r    50911978041  2     build/D2REL   d2_v050_std_config_reference.json
    a3       a3.rbf_r           50911765431  1     build/D2REL   d2_v050_a3_config_reference.json
    fx       fx.rbf_r           50911633639  2     build/XFIT    d2_v050_fx_config_reference.json
    ana      ana.rbf_r          51167433874  1     build/XFIT    d2_v050_ana_config_reference.json
    std2     std2.rbf_r         50932086063  1     build/XFIT    d2_v050_std2_config_reference.json
    m32      m32.rbf_r          50932118832  1     build/XFIT    d2_v050_m32_config_reference.json   (synthesis set speedmux)

    python3 tools/verify_release_inputs.py --profile P [--project <build dir>/seedN] [--ci-root /home/runner/work/ga2-pocket-research/ga2-pocket-research]

Run it after the build steps in README.md for that profile (gen_d2.py <build dir>/gen --config rel --rel-profile P, then
prepare_quartus_d2.py <build dir>/gen <build dir>/seedN --seed N --microcode-pin experiments/D2-pocket-top/reference/microcode_pin_<pin>_public.json,
m32 with --synth-set speedmux). It runs tools/d2rbf_identity.py config against the profile's reference and requires:
  - C2 / C3 / C4 identical: the recorded source hashes (the five D2 inputs, and the fitted microcode pin for the xfit fits), the .qsf
    and .sdc, every source file and every project file (path-embedding files compared after rebasing this checkout's root onto the CI
    root), including the three V2 microcode images; the QIP's every file is hashed in the reference. No C2 / C3 / C4 difference is
    ever accepted.
  - every other difference to be one of the documented public-repository differences, each checked here; they are listed in
    experiments/D2-pocket-top/reference/v050_documented_differences.json (made by make_v050_differences.py in the research repository),
    each with its reason:
      0. the public microcode pin (C1 microcode.pin_sha256 / microcode.verified_against): the project is prepared with
         microcode_pin_<pin>_public.json; the fitted pin microcode_pin_<pin>.json is kept in this tree. Checked: the fitted pin's sha256 is
         the one the fit's run.json records; both pins are equal in every field except `source` (and `builder_sha256` where the builder is
         a documented difference); the public pin's builder_sha256 is this tree's builder and its `source` names this repository's
         experiments/M1-functional tree.
      1. trees (C5 experiments/M1-functional, experiments/U1-universal/rtl, experiments/WC-sim/rtl): the fitted tree's listing is kept in
         the differences file; its git tree id is recomputed here and must be the reference's; the public tree must differ from it in
         exactly the documented paths, each with its fitted and public object, and nothing else.
      2. blobs (scripts updated after a fit): C5 lines with exactly the documented reference and public object.
      3. tool fields (C1 microcode.builder_sha256, cs_split.image_check.tool_sha256): only where the tool itself is a documented
         difference, and the public value must be the sha256 of this tree's file.
      4. references/s32 is not the upstream commit the release was built from (b90ce892 = accd644 plus the documented O5 change,
         references-patches/s32/README.md) but its public snapshot: commit e967d72d, the single child of the history-free snapshot
         2b9c265d (accd644's tree minus the diagnostic image verif/modelsim_romboot/dump80.png, which no build, simulation or check reads)
         with the same O5 change. Accepted only when the submodule's HEAD is e967d72d with the single parent 2b9c265d, its tree is exactly
         SNAPSHOT_TREE, its work tree is clean (untracked files included), the gitlink is e967d72d and UPSTREAM.lock has the single row
         s32 / references/s32 / this repository / e967d72d. Then exactly these differences are accepted: C5 references/s32 and
         UPSTREAM.lock; C1 upstream_s32.commit / upstream_s32.pin; C1 gen_dir_files.sources.json, which after the identity tool's path
         rebase must contain the snapshot commit exactly once, as its "upstream_s32" line, and with that line set back to b90ce892 must
         hash to the reference's value.
It also requires a fresh report from this run (a private directory per invocation), and the files on disk under every path whose git
object the reference pins to be exactly HEAD's (each hashed as a git blob and compared with HEAD's tree, independent of the index;
added or deleted files count; only Python bytecode caches are ignored), with one documented exception, the fitted-source overlay:
      5. m32 only (its fit predates the v0.5.0 ana rebuild): experiments/U1-universal/rtl/u1_hiscore_n.sv on disk must be the text
         m32.rbf_r was compiled from, copied from experiments/M32-profile/fitted-source/u1_hiscore_n.sv (README.md there). Accepted
         only when the file on disk, that copy in HEAD and the fitted tree's object for the path (difference 1) are the same blob;
         C4 then finds every compiled source identical, and the project's run.json records the tree as dirty with exactly that
         one modified file (three C1 lines, accepted only then). Any other profile refuses the replaced file.
Prints RELEASE INPUTS IDENTICAL (exit 0) or the unexplained differences (exit 1)."""
import argparse, hashlib, json, re, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / "experiments/D2-pocket-top/reference"
DOC = REF / "v050_documented_differences.json"
PROFILES = {   # profile: (CI run, seed, build dir, pin, synthesis set, source files, project files, QIP files)
    "std": ("50911978041", 2, "build/D2REL", "rel", "speed", 191, 22, 184),
    "a3": ("50911765431", 1, "build/D2REL", "rel", "speed", 192, 22, 185),
    "fx": ("50911633639", 2, "build/XFIT", "fx", "speed", 201, 23, 194),
    "ana": ("51167433874", 1, "build/XFIT", "ana", "speed", 204, 23, 197),
    "std2": ("50932086063", 1, "build/XFIT", "std2", "speed", 192, 22, 185),
    "m32": ("50932118832", 1, "build/XFIT", "m32", "speedmux", 205, 23, 198),
}
XFIT_PIN_LINE = ("fx", "ana", "std2", "m32")   # the xfit job records the fitted pin as a sixth source_sha256 line
P = "experiments/D2-pocket-top"
SRC5 = [f"{P}/rtl/mf_pll_ga2.v", f"{P}/pocket/d2_pocket_io.py", f"{P}/pll_plan.py", f"{P}/pocket/d2_core_constraints.sdc", f"{P}/pocket/d2_timing.tcl"]
BUILDER = "experiments/M1-functional/m1_m11_microcode.py"
UPSTREAM_LOCK_BLOB = "9fb14261c1c1ae604d0eb3fd6039b062b0463bf2"      # UPSTREAM.lock: the single snapshot row (O5 child e967d72d)
FIT_UPSTREAM = "b90ce892041a0ae80855476bf38a024de6ebc64d"     # the upstream commit the release was built from: accd644 + the O5 change
FIT_UPSTREAM_TREE = "7a7d94e7d0453c4d529568d0ab9ffffa5c711e1b"  # its git tree
EXCLUDED = {"verif/modelsim_romboot/dump80.png": "e9ad5b1edff04fc523b7e647f2215e2025d209dc"}   # the one file not published (a game screenshot)
SNAPSHOT_BASE = "2b9c265d6278440fcbefe107773d1dd62b257791"    # the history-free snapshot of accd644 minus EXCLUDED
SNAPSHOT_TREE = "d567ec30adab329240fae176859d6b801b8d3225"    # = FIT_UPSTREAM_TREE minus EXCLUDED
SNAPSHOT = "e967d72d408d3ac4ec1b1343ed6bd116337bc671"         # SNAPSHOT_BASE's single child with the O5 change (references-patches/s32/README.md)
PUBLIC_URL = "https://github.com/mmnbass/openfpga-System32.git"


def git(*a):
    return subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True, check=True).stdout


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def tree_id(entries):
    """git tree id of a recursive listing [[mode, type, sha, relpath], ...] (blobs and gitlinks), computed without touching any repository."""
    root = {}
    for mode, _typ, h, path in entries:
        node = root; parts = path.split("/")
        for d in parts[:-1]: node = node.setdefault(d, {})
        node[parts[-1]] = (mode, h)
    def build(node):
        items = []
        for name, v in node.items():
            if isinstance(v, dict): items.append((name.encode() + b"/", b"40000 " + name.encode() + b"\0" + bytes.fromhex(build(v))))
            else: items.append((name.encode(), v[0].encode() + b" " + name.encode() + b"\0" + bytes.fromhex(v[1])))
        body = b"".join(e for _k, e in sorted(items))
        return hashlib.sha1(b"tree %d\0" % len(body) + body).hexdigest()
    return build(root)


def snapshot_problems():
    """[] when references/s32 is exactly the snapshot of accd644's tree; otherwise the reasons."""
    sub = ["git", "-C", str(ROOT / "references/s32")]
    run = lambda *a: subprocess.run([*sub, *a], capture_output=True, text=True).stdout.strip()
    p = []
    if run("rev-parse", "HEAD") != SNAPSHOT: p.append("references/s32 HEAD is not the snapshot commit")
    if run("rev-parse", "HEAD^{tree}") != SNAPSHOT_TREE: p.append("references/s32 tree is not the snapshot tree (the fitted upstream's minus EXCLUDED)")
    if run("rev-parse", "HEAD^") != SNAPSHOT_BASE or run("rev-list", "--parents", "-n", "1", "HEAD").split()[1:] != [SNAPSHOT_BASE]:
        p.append("references/s32 HEAD is not the single child of the accd644 snapshot")
    if run("status", "--porcelain", "--untracked-files=all"): p.append("references/s32 work tree is not clean")
    if git("ls-tree", "HEAD", "references/s32").split()[2:3] != [SNAPSHOT]: p.append("the gitlink is not the snapshot commit")
    rows = [l.split() for l in (ROOT / "UPSTREAM.lock").read_text().splitlines() if l.strip() and not l.startswith("#")]
    if rows != [["s32", "references/s32", PUBLIC_URL, SNAPSHOT]]: p.append("UPSTREAM.lock is not the single snapshot row")
    return p


def head_listing(obj):
    out = {}
    for l in git("ls-tree", "-r", "HEAD", "--", obj).splitlines():
        meta, p = l.split("\t", 1); mode, typ, h = meta.split(); out[p[len(obj) + 1:]] = [mode, typ, h]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", required=True, choices=list(PROFILES))
    ap.add_argument("--project", default=None, help="default <build dir>/seed<N> of the profile's fit")
    ap.add_argument("--ci-root", default="/home/runner/work/ga2-pocket-research/ga2-pocket-research")
    a = ap.parse_args()
    run_id, seed, bdir, pinname, sset, nsrc, nproj, nqip = PROFILES[a.profile]
    if a.project is None: a.project = f"{bdir}/seed{seed}"
    REFFILE = REF / f"d2_v050_{a.profile}_config_reference.json"
    ref = json.loads(REFFILE.read_text())
    doc = json.loads(DOC.read_text()); dp = doc["profiles"][a.profile]
    FIT_PIN, PUB_PIN = f"{P}/reference/microcode_pin_{pinname}.json", f"{P}/reference/microcode_pin_{pinname}_public.json"
    bad = []
    if (ref["source_run"]["ci_run"], ref["source_run"]["seed"], ref["source_run"]["profile"]) != (run_id, seed, a.profile):
        bad.append(f"{REFFILE.name} is not the reference of CI run {run_id}, seed {seed}, profile {a.profile}")
    src = SRC5 + ([FIT_PIN] if a.profile in XFIT_PIN_LINE else [])
    (ROOT / "build").mkdir(exist_ok=True)
    rdir = Path(tempfile.mkdtemp(prefix="verify_cfg_", dir=ROOT / "build"))   # a private report directory per invocation
    sha_txt = rdir / "source_sha256.txt"
    sha_txt.write_text("".join(f"{sha(ROOT / s)}  {s}\n" for s in src))
    out_json, out_txt = rdir / "verify_cfg.json", rdir / "verify_cfg.txt"
    r = subprocess.run([sys.executable, "-B", str(ROOT / "tools/d2rbf_identity.py"), "config", "--reference", str(REFFILE),
                        "--root", str(ROOT), "--project", a.project, "--rebase-root", str(ROOT), a.ci_root, "--source-sha", str(sha_txt),
                        "--out", str(out_json), "--text", str(out_txt)], capture_output=True, text=True, cwd=ROOT)
    if r.returncode not in (0, 1) or not out_txt.is_file() or not out_json.is_file():
        print(r.stdout + r.stderr); print(f"identity tool did not complete (exit {r.returncode}, no fresh report)"); print("RELEASE INPUTS DIFFER"); return 1
    text = out_txt.read_text()
    for need in (f"C2 source_sha256.txt: {len(src)} lines identical", f"C3 qsf sha256 {ref['qsf_sha256'][:16]}... identical",
                 f"C3 sdc sha256 {ref['sdc_sha256'][:16]}... identical", f"C4 the QIP lists {nqip} files, each one hashed in the reference",
                 f"C4 {nsrc} source files and {nproj} project files re-hashed from disk: identical"):
        if need not in text: bad.append(f"missing: {need}")
    if ref["run_json"].get("synth_set", "speed") != sset: bad.append(f"the reference's synthesis set is not {sset}")

    # the files on disk under every pinned path must be exactly HEAD's (5: except a documented fitted-source overlay, applied)
    overlays, applied = dp.get("overlays", {}), []
    def fitted_blob(path):
        for obj, t in dp["trees"].items():
            if path.startswith(obj + "/"):
                d = t["differs"].get(path[len(obj) + 1:])
                return d["fitted"][2] if d and d.get("fitted") else None
        return None
    dirty = []
    for top in sorted(k for k in ref["git_objects"] if k != "references/s32"):
        head = {}
        for l in git("ls-tree", "-r", "-z", "HEAD", "--", top).split("\0"):
            if l:
                meta, path = l.split("\t", 1); head[path] = meta.split()[2]
        disk = [str(f.relative_to(ROOT)) for f in ((ROOT / top).rglob("*") if (ROOT / top).is_dir() else [ROOT / top])
                if (f.is_file() or f.is_symlink()) and "__pycache__" not in f.parts and f.suffix != ".pyc"]
        for path in sorted(set(disk) | set(head)):
            if path not in head: dirty.append(f"?? {path}"); continue
            if path not in disk: dirty.append(f" D {path}"); continue
            got = subprocess.run(["git", "-C", str(ROOT), "hash-object", "--no-filters", "--", path], capture_output=True, text=True, check=True).stdout.strip()
            if got != head[path]:
                ov = overlays.get(path)
                if ov and got == ov["blob"] and git("rev-parse", f"HEAD:{ov['overlay']}").strip() == ov["blob"] and fitted_blob(path) == ov["blob"]:
                    applied.append(path); continue
                dirty.append(f" M {path}")
    if dirty: bad.append(f"the working tree differs from HEAD under the pinned paths: {dirty[:10]}")
    for path, ov in overlays.items():
        if path not in applied:
            bad.append(f"{path} is not the fitted text: copy {ov['overlay']} over it first ({ov['reason']})")

    snap = snapshot_problems()
    if snap: bad.append("upstream snapshot: " + "; ".join(snap))

    # 0. the public pin
    rpin = ref["run_json"]["microcode"]
    if rpin.get("verified_against") != FIT_PIN or rpin.get("pin_sha256") != sha(ROOT / FIT_PIN):
        bad.append(f"{FIT_PIN} is not the pin the {a.profile} fit verified its microcode against")
    fp, pp = json.loads((ROOT / FIT_PIN).read_text()), json.loads((ROOT / PUB_PIN).read_text())
    skip = {"source"} | ({"builder_sha256"} if "microcode.builder_sha256" in dp["tool_fields"] else set())
    if {k: v for k, v in fp.items() if k not in skip} != {k: v for k, v in pp.items() if k not in skip}:
        bad.append(f"the public pin differs from the fitted pin beyond {sorted(skip)}")
    if pp.get("builder_sha256") != sha(ROOT / BUILDER): bad.append("the public pin's builder_sha256 is not this tree's builder")
    if pp.get("source", {}).get("m1_functional_tree") != git("rev-parse", "HEAD:experiments/M1-functional").strip():
        bad.append("the public pin's source tree is not this repository's experiments/M1-functional tree")
    pub_pin_sha = sha(ROOT / PUB_PIN)

    go = ref["git_objects"]
    expected = [f"FAIL: C1 run.json differs at microcode.pin_sha256: reference '{rpin['pin_sha256']}', got '{pub_pin_sha}'",
                f"FAIL: C1 run.json differs at microcode.verified_against: reference '{FIT_PIN}', got '{PUB_PIN}'"]
    if applied:   # 5. the project was prepared with the overlay in place: its run.json records exactly that replaced file as the change
        expected += ["FAIL: C1 run.json differs at repo.dirty: reference False, got True",
                     "FAIL: C1 run.json differs at repo.dirty_tracked: reference [], got None"]
        expected += [f"FAIL: C1 run.json differs at repo.dirty_tracked[{i}]: reference None, got 'M {q}'" for i, q in enumerate(sorted(applied))]
    # 1. documented trees
    for obj, t in sorted(dp["trees"].items()):
        if t["reference"] != go.get(obj): bad.append(f"documented tree {obj} is not the reference's object"); continue
        fit = doc["trees"][t["reference"]]
        if tree_id(fit) != t["reference"]: bad.append(f"the fitted listing of {obj} does not hash to the reference tree {t['reference'][:12]}"); continue
        fd = {e[3]: e[:3] for e in fit}; nd = head_listing(obj)
        diff = {p for p in set(fd) | set(nd) if fd.get(p) != nd.get(p)}
        if diff != set(t["differs"]): bad.append(f"{obj} differs from the fitted tree in {sorted(diff ^ set(t['differs']))[:8]} beyond the documented paths")
        for p, d in t["differs"].items():
            if d["fitted"] != fd.get(p) or d["public"] != nd.get(p): bad.append(f"{obj}/{p}: not the documented fitted / public object")
            if not d.get("reason"): bad.append(f"{obj}/{p}: no documented reason")
        expected.append(f"FAIL: C5 git object {obj}: HEAD has {t['head']}, reference {t['reference']}")
    # 2. documented blobs
    for obj, b in sorted(dp["blobs"].items()):
        if b["reference"] != go.get(obj) or not b.get("reason"): bad.append(f"documented blob {obj} is not the reference's object or has no reason")
        expected.append(f"FAIL: C5 git object {obj}: HEAD has {b['head']}, reference {b['reference']}")
    # 3. tool fields
    for field, tf in sorted(dp["tool_fields"].items()):
        d = ref["run_json"]
        for k in field.split("."): d = d[k]
        tool = tf["tool"]; dirobj = tool.rsplit("/", 1)[0]
        documented = tool in dp["blobs"] or (dirobj in dp["trees"] and tool[len(dirobj) + 1:] in dp["trees"][dirobj]["differs"])
        if d != tf["reference"] or tf["public"] != sha(ROOT / tool) or not documented:
            bad.append(f"tool field {field}: not the documented values, or {tool} is not a documented difference")
        expected.append(f"FAIL: C1 run.json differs at {field}: reference '{tf['reference']}', got '{tf['public']}'")
    # 4. the upstream snapshot
    ref_sources = ref["run_json"]["gen_dir_files"]["sources.json"]
    proj = Path(a.project) if Path(a.project).is_absolute() else ROOT / a.project
    b = (proj.parent / "gen" / "sources.json").read_bytes().replace(str(ROOT).encode(), a.ci_root.encode())
    line = f'"upstream_s32": "{SNAPSHOT}"'.encode()
    if b.count(SNAPSHOT.encode()) != 1 or b.count(line) != 1 or \
       hashlib.sha256(b.replace(line, f'"upstream_s32": "{FIT_UPSTREAM}"'.encode())).hexdigest() != ref_sources:
        bad.append("sources.json differs beyond the upstream_s32 commit line")
    expected += [f"FAIL: C1 run.json differs at gen_dir_files.sources.json: reference '{ref_sources}', got '{hashlib.sha256(b).hexdigest()}'",
                 f"FAIL: C1 run.json differs at upstream_s32.commit: reference '{FIT_UPSTREAM}', got '{SNAPSHOT}'",
                 f"FAIL: C1 run.json differs at upstream_s32.pin: reference '{FIT_UPSTREAM}', got '{SNAPSHOT}'",
                 f"FAIL: C5 git object UPSTREAM.lock: HEAD has {UPSTREAM_LOCK_BLOB}, reference {go['UPSTREAM.lock']}",
                 f"FAIL: C5 git object references/s32: HEAD has {SNAPSHOT}, reference {FIT_UPSTREAM}"]
    fails = sorted(l.strip() for l in text.splitlines() if l.strip().startswith("FAIL"))
    for f in fails:
        if f not in expected: bad.append(f)
    for f in expected:
        if f not in fails: bad.append("expected documented difference not reported: " + f)
    print("\n".join(l for l in text.splitlines() if re.match(r"\s*(C2|C3|C4)", l)))
    if bad:
        print("UNEXPLAINED DIFFERENCES:\n  " + "\n  ".join(bad)); print("RELEASE INPUTS DIFFER"); return 1
    print(f"upstream: references/s32 = snapshot {SNAPSHOT[:8]} (child of {SNAPSHOT_BASE[:8]}), tree {SNAPSHOT_TREE[:8]} == the fitted upstream "
          f"{FIT_UPSTREAM[:8]}'s {FIT_UPSTREAM_TREE[:8]} (accd644 + O5) minus {sorted(EXCLUDED)} (every other upstream file byte-identical)")
    print(f"documented public-repository differences: exactly the {len(expected)} expected (public pin: 2; trees: {sorted(dp['trees'])}; "
          f"scripts updated after the fit: {len(dp['blobs'])}; tool fields: {sorted(dp['tool_fields'])}; upstream snapshot: 5), "
          f"each listed with its reason in {DOC.name}")
    for path in applied:
        print(f"fitted-source overlay: {path} on disk = {overlays[path]['overlay']} = the fitted tree's object {overlays[path]['blob'][:12]}")
    print(f"profile {a.profile}: CI run {run_id}, seed {seed}, reference {REFFILE.name}, rbf {ref['source_run']['rbf_sha256']}")
    print("RELEASE INPUTS IDENTICAL"); return 0


if __name__ == "__main__":
    sys.exit(main())
