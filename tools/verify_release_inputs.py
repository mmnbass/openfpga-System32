#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""verify_release_inputs.py: show that a Quartus project prepared from this public repository has exactly the build inputs of one of
the released v0.3.1 std bitstream, using that build's own configuration reference:

    std (bitstream.rbf_r: Golden Axe, Spider-Man, SegaSonic): CI run 49198660564, seed 3,
        experiments/D2-pocket-top/reference/d2_rel_std_seed3_config_reference.json
    a3  (a3.rbf_r: Alien3: The Gun): UNCHANGED from v0.3.0 (byte-identical). Its corresponding source is the v0.3.0 tree, so it is
        verified there: `git checkout v0.3.0` (then update the submodule) and run this tool with --profile a3. On this tree
        --profile a3 only prints that and exits 2.

    python3 tools/verify_release_inputs.py --profile std   (a3: at tag v0.3.0) [--project build/D2REL/seed<N>] [--ci-root /home/runner/work/ga2-pocket-research/ga2-pocket-research]

Run it after the build steps in README.md for that profile (gen_d2.py --config rel --rel-profile <profile>, then
prepare_quartus_d2.py --seed 3 with experiments/D2-pocket-top/reference/microcode_pin_rel_public.json). It runs
tools/d2rbf_identity.py config against the profile's reference (the fitted build's reference, unchanged) and requires:
  - C2 / C3 / C4 identical: the 5 recorded source hashes, the .qsf / .sdc, all 189 source files and 22 project files
    (std v0.3.1: 190 source files, the QIP lists 183; path-embedding files compared after rebasing this checkout's root onto the
    CI root), including the three V2 microcode images;
  - every other difference to be one of the documented public-repository differences, each checked here:
      1. C1 microcode.pin_sha256 / microcode.verified_against: the public pin microcode_pin_rel_public.json is used instead of the
         fitted pin. Checked: both pins are equal in every field except `source` (same builder sha256, arguments, command and the
         three image hashes).
      2. C5 experiments/M1-functional tree: the public tree differs from the fitted one (21f9109b) only in research files that the
         build does not read. Checked: against fitted_m1_functional_tree.txt, only the listed sanitized files differ; the builder
         m1_m11_microcode.py and mc_pack.py are byte-identical.
      3. references/s32 is not the upstream commit the release was built from (b90ce892 = accd644 plus the documented O5 change,
         references-patches/s32/README.md) but its public snapshot: commit e967d72d, the single child of the history-free snapshot
         2b9c265d (accd644's tree minus the diagnostic screenshot verif/modelsim_romboot/dump80.png, which no build, simulation or
         check reads) with the same O5 change. Accepted only when ALL of these hold: the submodule's HEAD is e967d72d and its only
         parent is 2b9c265d, its tree is exactly SNAPSHOT_TREE (d567ec30 = b90ce892's tree minus dump80.png; every other upstream
         file byte-identical), its work tree is clean (untracked files included), the superproject's gitlink is e967d72d, and
         UPSTREAM.lock has the single row s32 / references/s32 / this repository / e967d72d. Then exactly these differences are
         accepted, nothing else:
           - C5 git object references/s32 (the gitlink): reference b90ce892, here the snapshot commit;
           - C5 git object UPSTREAM.lock: the commit, URL and comments;
           - C1 run.json upstream_s32.commit and upstream_s32.pin: reference b90ce892, here the snapshot commit;
           - C1 run.json gen_dir_files.sources.json: after the same path rebase the identity tool uses, the file must contain the
             snapshot commit exactly once, as its "upstream_s32" line; with that one line set back to b90ce892 its sha256 must equal
             the reference's. Any other change to sources.json is refused.
      4. C5 experiments/WC-sim/rtl tree: the public tree is the fitted tree without wc_v25_stub.sv, a research simulation stub that
         quotes the V25 handshake text (O5) and that the release build does not read. Checked: against
         fitted_wc_sim_rtl_tree.txt, exactly that one file differs (absent here), and the tree is WC_RTL_PUBLIC.
      5. C5 experiments/U1-universal/rtl tree (v0.3.1): the public tree is the fitted tree without u1_in_diag.sv, a private input
         readout used only in separate diagnostic builds (never in a release build: it is in no synthesis list, and the release
         guard refuses it). Checked: the file is absent here, the tree is U1_RTL_PUBLIC, and this tree with that one file's blob
         added (git mktree --missing) has exactly the fitted tree's hash, so nothing else differs.
It also requires:
  - a fresh report from this run (in a private directory per invocation; an identity tool that does not complete is a failure) with the
    C2, C3 (qsf, sdc) and C4 (QIP coverage, 189 + 22 files re-hashed) results;
  - the files on disk under every path whose git object the reference pins (C5) to be exactly HEAD's: each file is hashed as a git
    blob and compared with HEAD's tree, independent of the index and its flags (assume-unchanged / skip-worktree); an added or
    deleted file counts too (only Python bytecode caches are allowed), so an `include`d header is covered;
  - exactly the ten expected FAIL lines, with their values pinned here (the public pin's sha256 and path, the M1-functional tree
    object and the sanitized log's blob, the UPSTREAM.lock blob, the snapshot commit, the WC-sim/rtl tree, the rebased sources.json digest): any other
    FAIL line, or a missing expected one, is a difference.
Prints RELEASE INPUTS IDENTICAL (exit 0) or the unexplained differences (exit 1)."""
import argparse, json, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / "experiments/D2-pocket-top/reference"
PROFILES = {"std": ("d2_rel_std_seed3_config_reference.json", "49198660564", 3, 183, 190)}   # bitstream.rbf_r (v0.3.1): reference, run, seed, QIP files, source files
A3_NOTE = ("a3.rbf_r is unchanged from v0.3.0 (byte-identical). Its corresponding source is the v0.3.0 tree: run `git checkout v0.3.0`, "
           "`git submodule update`, then this tool with --profile a3 there.")
SANITIZED = {"results/r4b_identity_2026-11-04.json"}
SANITIZED_BLOB = "9926f4b65f28e4787828eeaa5067a39fcdc15509"          # its published blob (a local home path replaced by <repo>)
M1_TREE_PUBLIC = "704ceb5a1cf3e853b6c8d8888d1117628dc6e21c"          # experiments/M1-functional in this repository = the fitted tree 21f9109b with that one blob
UPSTREAM_LOCK_BLOB = "9fb14261c1c1ae604d0eb3fd6039b062b0463bf2"      # UPSTREAM.lock: the single snapshot row (O5 child e967d72d)
PUBLIC_PIN_SHA = "825cc3c0a10f8a5c804fbf51f0ba148c7d66c094bc9324e4cc204960cd05f418"  # microcode_pin_rel_public.json     # relative to experiments/M1-functional   # a research log: a local home path replaced by <repo>
ACCD644 = "accd644d139eb74110668b004abe2b48d8e4b07c"          # the upstream commit (meathax/s32)
FIT_UPSTREAM = "b90ce892041a0ae80855476bf38a024de6ebc64d"     # the upstream commit the release was built from: accd644 + the O5 change
FIT_UPSTREAM_TREE = "7a7d94e7d0453c4d529568d0ab9ffffa5c711e1b"  # its git tree: the content hash of every upstream file and mode
EXCLUDED = {"verif/modelsim_romboot/dump80.png": "e9ad5b1edff04fc523b7e647f2215e2025d209dc"}   # the one file not published (a game screenshot)
SNAPSHOT_BASE = "2b9c265d6278440fcbefe107773d1dd62b257791"    # the history-free snapshot of accd644 minus EXCLUDED (v0.1.0 / v0.2.0 source)
SNAPSHOT_TREE = "d567ec30adab329240fae176859d6b801b8d3225"    # = FIT_UPSTREAM_TREE minus EXCLUDED
SNAPSHOT = "e967d72d408d3ac4ec1b1343ed6bd116337bc671"         # SNAPSHOT_BASE's single child with the O5 change (references-patches/s32/README.md)
WC_RTL_REMOVED = {"wc_v25_stub.sv"}                           # experiments/WC-sim/rtl: the research simulation stub that quotes the V25 text,
WC_RTL_PUBLIC = "2ecbccb9a73ca40882099a95cd10a7fef309cda8"    # not published (O5); the public tree = the fitted tree minus it
U1_RTL_REMOVED = {"u1_in_diag.sv": "5324eee41cac861188bad5d3249f9c54d5559e4c"}   # experiments/U1-universal/rtl (v0.3.1): the private input readout (diagnostic builds only) and its blob,
U1_RTL_PUBLIC = "ffab60efa0b00bbef8a0667ef5cd391fd743a440"    # not published; the public tree = the fitted tree minus it
PUBLIC_URL = "https://github.com/mmnbass/openfpga-System32.git"


def git(*a):
    return subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True, check=True).stdout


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", required=True, choices=sorted(PROFILES) + ["a3"])
    ap.add_argument("--project", default=None, help="default build/D2REL/seed<N>, N = the profile's fitted seed")
    ap.add_argument("--ci-root", default="/home/runner/work/ga2-pocket-research/ga2-pocket-research")
    a = ap.parse_args()
    if a.profile == "a3": print(A3_NOTE); return 2
    if a.project is None: a.project = f"build/D2REL/seed{PROFILES[a.profile][2]}"
    REFFILE = REF / PROFILES[a.profile][0]
    bad = []
    ref = json.loads(REFFILE.read_text())
    P = "experiments/D2-pocket-top"
    src = [f"{P}/rtl/mf_pll_ga2.v", f"{P}/pocket/d2_pocket_io.py", f"{P}/pll_plan.py", f"{P}/pocket/d2_core_constraints.sdc", f"{P}/pocket/d2_timing.tcl"]
    import hashlib
    sha_txt = ROOT / "build/verify_source_sha256.txt"; sha_txt.parent.mkdir(exist_ok=True)
    sha_txt.write_text("".join(f"{hashlib.sha256((ROOT / s).read_bytes()).hexdigest()}  {s}\n" for s in src))
    import tempfile
    rdir = Path(tempfile.mkdtemp(prefix="verify_cfg_", dir=ROOT / "build"))   # a private report directory per invocation (never an earlier or a concurrent run's report)
    out_json, out_txt = rdir / "verify_cfg.json", rdir / "verify_cfg.txt"
    r = subprocess.run([sys.executable, "-B", str(ROOT / "tools/d2rbf_identity.py"), "config", "--reference", str(REFFILE),
                        "--root", str(ROOT), "--project", a.project, "--rebase-root", str(ROOT), a.ci_root, "--source-sha", str(sha_txt),
                        "--out", str(out_json), "--text", str(out_txt)], capture_output=True, text=True, cwd=ROOT)
    if r.returncode not in (0, 1) or not out_txt.is_file() or not out_json.is_file():
        print(r.stdout + r.stderr); print(f"identity tool did not complete (exit {r.returncode}, no fresh report)"); print("RELEASE INPUTS DIFFER"); return 1
    text = out_txt.read_text()
    for need in ("C2 source_sha256.txt: 5 lines identical", f"C3 qsf sha256 {ref['qsf_sha256'][:16]}... identical",
                 f"C3 sdc sha256 {ref['sdc_sha256'][:16]}... identical", f"C4 the QIP lists {PROFILES[a.profile][3]} files, each one hashed in the reference",
                 f"C4 {PROFILES[a.profile][4]} source files and 22 project files re-hashed from disk: identical"):
        if need not in text: bad.append(f"missing: {need}")

    # Every git object the reference pins is compared by its HEAD object (C5); require the files on disk to be exactly HEAD's,
    # so an edited, added or deleted file under those paths (for example an `include`d header) cannot pass. Only Python bytecode
    # caches, which no build step compiles, are ignored.
    paths = sorted(k for k in ref["git_objects"] if k != "references/s32")
    dirty = []
    for top in paths:   # every file on disk is hashed as a git blob and compared with HEAD's tree, independent of the index (and of
        # any assume-unchanged / skip-worktree flag); extra files on disk count too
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
            if got != head[path]: dirty.append(f" M {path}")
    if dirty: bad.append(f"the working tree differs from HEAD under the pinned paths: {dirty[:10]}")

    fails = sorted(l.strip() for l in text.splitlines() if l.strip().startswith("FAIL"))
    snap = snapshot_problems()
    if snap: bad.append("upstream snapshot: " + "; ".join(snap))
    pin_sha = hashlib.sha256((REF / "microcode_pin_rel_public.json").read_bytes()).hexdigest()
    if pin_sha != PUBLIC_PIN_SHA: bad.append(f"microcode_pin_rel_public.json sha256 {pin_sha}, expected {PUBLIC_PIN_SHA}")
    fp = json.loads((REF / "microcode_pin_rel.json").read_text()); pp = json.loads((REF / "microcode_pin_rel_public.json").read_text())
    if {k: v for k, v in fp.items() if k != "source"} != {k: v for k, v in pp.items() if k != "source"}: bad.append("public pin differs from the fitted pin beyond `source`")
    if ref["microcode_pin"]["sha256"] != hashlib.sha256((REF / "microcode_pin_rel.json").read_bytes()).hexdigest(): bad.append("microcode_pin_rel.json is not the fitted pin")
    fitted = {l.split("\t")[1]: l.split("\t")[0] for l in (REF / "fitted_m1_functional_tree.txt").read_text().splitlines() if l.strip()}
    now = {l.split("\t")[1]: l.split("\t")[0] for l in git("ls-tree", "-r", "HEAD:experiments/M1-functional").splitlines() if l.strip()}
    diff = {p for p in set(fitted) | set(now) if fitted.get(p) != now.get(p)}          # mode, type and blob
    if diff != SANITIZED: bad.append(f"experiments/M1-functional differs from the fitted tree in {sorted(diff)}, expected exactly {sorted(SANITIZED)}")
    if now.get(next(iter(SANITIZED)), "").split()[-1:] != [SANITIZED_BLOB]: bad.append("the sanitized M1 research log is not the published one")
    wfit = {l.split("\t")[1]: l.split("\t")[0] for l in (REF / "fitted_wc_sim_rtl_tree.txt").read_text().splitlines() if l.strip()}
    wnow = {l.split("\t")[1]: l.split("\t")[0] for l in git("ls-tree", "-r", "HEAD:experiments/WC-sim/rtl").splitlines() if l.strip()}
    if {p for p in set(wfit) | set(wnow) if wfit.get(p) != wnow.get(p)} != WC_RTL_REMOVED or set(wnow) & WC_RTL_REMOVED:
        bad.append(f"experiments/WC-sim/rtl differs from the fitted tree other than by the removal of {sorted(WC_RTL_REMOVED)}")
    if git("rev-parse", "HEAD:experiments/WC-sim/rtl").strip() != WC_RTL_PUBLIC: bad.append("experiments/WC-sim/rtl is not the published tree")
    if "experiments/U1-universal/rtl" in ref["git_objects"]:
        top = [l for l in git("ls-tree", "HEAD:experiments/U1-universal/rtl").splitlines() if l.strip()]
        if any(l.split("\t")[1] in U1_RTL_REMOVED for l in top): bad.append(f"experiments/U1-universal/rtl contains {sorted(U1_RTL_REMOVED)}")
        rebuilt = subprocess.run(["git", "-C", str(ROOT), "mktree", "--missing"], input="".join(l + "\n" for l in top) +
                                 "".join(f"100644 blob {b}\t{n}\n" for n, b in U1_RTL_REMOVED.items()), capture_output=True, text=True, check=True).stdout.strip()
        if rebuilt != ref["git_objects"]["experiments/U1-universal/rtl"]:
            bad.append(f"experiments/U1-universal/rtl plus {sorted(U1_RTL_REMOVED)} is {rebuilt}, not the fitted tree")
    if git("rev-parse", "HEAD:experiments/U1-universal/rtl").strip() != U1_RTL_PUBLIC: bad.append("experiments/U1-universal/rtl is not the published tree")
    ref_sources = ref["run_json"]["gen_dir_files"]["sources.json"]
    proj = Path(a.project) if Path(a.project).is_absolute() else ROOT / a.project
    b = (proj.parent / "gen" / "sources.json").read_bytes().replace(str(ROOT).encode(), a.ci_root.encode())   # where d2rbf_identity.py reads it
    line = f'"upstream_s32": "{SNAPSHOT}"'.encode()
    if b.count(SNAPSHOT.encode()) != 1 or b.count(line) != 1 or \
       hashlib.sha256(b.replace(line, f'"upstream_s32": "{FIT_UPSTREAM}"'.encode())).hexdigest() != ref_sources:
        bad.append("sources.json differs beyond the upstream_s32 commit line")
    go = ref["git_objects"]
    expected = sorted([
        f"FAIL: C1 run.json differs at gen_dir_files.sources.json: reference '{ref_sources}', got '{hashlib.sha256(b).hexdigest()}'",
        f"FAIL: C1 run.json differs at microcode.pin_sha256: reference '{ref['microcode_pin']['sha256']}', got '{PUBLIC_PIN_SHA}'",
        "FAIL: C1 run.json differs at microcode.verified_against: reference 'experiments/D2-pocket-top/reference/microcode_pin_rel.json', "
        "got 'experiments/D2-pocket-top/reference/microcode_pin_rel_public.json'",
        f"FAIL: C1 run.json differs at upstream_s32.commit: reference '{FIT_UPSTREAM}', got '{SNAPSHOT}'",
        f"FAIL: C1 run.json differs at upstream_s32.pin: reference '{FIT_UPSTREAM}', got '{SNAPSHOT}'",
        f"FAIL: C5 git object UPSTREAM.lock: HEAD has {UPSTREAM_LOCK_BLOB}, reference {go['UPSTREAM.lock']}",
        f"FAIL: C5 git object experiments/M1-functional: HEAD has {M1_TREE_PUBLIC}, reference {go['experiments/M1-functional']}",
        f"FAIL: C5 git object experiments/WC-sim/rtl: HEAD has {WC_RTL_PUBLIC}, reference {go['experiments/WC-sim/rtl']}",
        f"FAIL: C5 git object experiments/U1-universal/rtl: HEAD has {U1_RTL_PUBLIC}, reference {go['experiments/U1-universal/rtl']}",
        f"FAIL: C5 git object references/s32: HEAD has {SNAPSHOT}, reference {FIT_UPSTREAM}"])
    for f in fails:
        if f not in expected: bad.append(f)
    for f in expected:
        if f not in fails: bad.append("expected documented difference not reported: " + f)
    print("\n".join(l for l in text.splitlines() if re.match(r"\s*(C2|C3|C4)", l)))
    if bad:
        print("UNEXPLAINED DIFFERENCES:\n  " + "\n  ".join(bad)); print("RELEASE INPUTS DIFFER"); return 1
    print(f"upstream: references/s32 = snapshot {SNAPSHOT[:8]} (child of {SNAPSHOT_BASE[:8]}), tree {SNAPSHOT_TREE[:8]} == the fitted upstream "
          f"{FIT_UPSTREAM[:8]}'s {FIT_UPSTREAM_TREE[:8]} (accd644 + O5) minus {sorted(EXCLUDED)} (every other upstream file byte-identical)")
    print(f"documented public-repository differences: exactly the {len(expected)} expected (public pin identity, experiments/M1-functional research file(s) {sorted(SANITIZED)}, "
          f"experiments/WC-sim/rtl without {sorted(WC_RTL_REMOVED)}, experiments/U1-universal/rtl without {sorted(U1_RTL_REMOVED)}, upstream snapshot commit in the gitlink, UPSTREAM.lock, run.json upstream_s32 and sources.json)")
    print(f"profile {a.profile}: CI run {PROFILES[a.profile][1]}, seed {PROFILES[a.profile][2]}, reference {REFFILE.name}")
    print("RELEASE INPUTS IDENTICAL"); return 0


if __name__ == "__main__":
    sys.exit(main())
