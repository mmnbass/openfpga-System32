#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""verify_release_inputs.py: show that a Quartus project prepared from this public repository has exactly the build inputs of the
v0.4.0 fx bitstream, using that build's own configuration reference:

    fx  (fx.rbf_r, new in v0.4.0: Super Visual Football / Soccer, The J.League 1994, Dark Edge, Burning Rival, Dragon Ball Z V.R. V.S.):
        CI run 49971668781, seed 2, experiments/D2-pocket-top/reference/d2_rel_fx_seed2_config_reference.json (made from that run's
        preserved evidence: its run.json, QSF, SDC and source hashes; the artifact digests are recorded in the reference)
    std (bitstream.rbf_r: Golden Axe, Spider-Man, SegaSonic): UNCHANGED from v0.3.1 (byte-identical). Its corresponding source is the
        v0.3.1 tree: `git checkout v0.3.1` (then update the submodule) and run this tool with --profile std there.
    a3  (a3.rbf_r: Alien3: The Gun): UNCHANGED from v0.3.0 (byte-identical); verified at tag v0.3.0 in the same way.
    On this tree --profile std / a3 only print where their source is and exit 2.

    python3 tools/verify_release_inputs.py --profile fx [--project build/XFIT/seed2] [--ci-root /home/runner/work/ga2-pocket-research/ga2-pocket-research]

Run it after the build steps in README.md for that profile, in build/XFIT as the fit did (gen_d2.py build/XFIT/gen --config rel
--rel-profile fx, then prepare_quartus_d2.py build/XFIT/gen build/XFIT/seed2 --seed 2
with experiments/D2-pocket-top/reference/microcode_pin_fx_public.json). It runs tools/d2rbf_identity.py config
against the profile's reference and requires:
  - C2 / C3 / C4 identical: the 6 recorded source hashes (the five D2 inputs and the fitted microcode pin), the .qsf / .sdc (the
    project SDC with its appended fragments), all 198 source files and 23 project files (path-embedding files compared after
    rebasing this checkout's root onto the CI root), including the three V2 microcode images; the QIP's every file is hashed;
  - every other difference to be one of the documented public-repository differences, each checked here:
      0. C1 microcode.pin_sha256 / microcode.verified_against: the public pin microcode_pin_fx_public.json is used instead of the
         fitted pin microcode_pin_fx.json (kept in this tree: the fit's sixth source_sha256 line hashes it). Checked: the fitted pin's
         path and sha256 are the ones the fit's run.json records, and both pins are equal in every field except `source` (same
         builder sha256, arguments, command and the three image hashes; `source` names this repository's M1-functional tree).
      1. C5 experiments/M1-functional tree: the public tree differs from the fitted one (82967e06) only in research files that the
         build does not read. Checked: against fitted_m1_functional_tree_fx.txt, only the listed sanitized files differ; the builder
         m1_m11_microcode.py and mc_pack.py are byte-identical.
      2. references/s32 is not the upstream commit the release was built from (b90ce892 = accd644 plus the documented O5 change,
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
      3. C5 experiments/WC-sim/rtl tree: the public tree is the fitted tree without wc_v25_stub.sv, a research simulation stub that
         quotes the V25 handshake text (O5) and that the release build does not read. Checked: against
         fitted_wc_sim_rtl_tree.txt, exactly that one file differs (absent here), and the tree is WC_RTL_PUBLIC.
      (v0.4.0: experiments/U1-universal/rtl is the fitted tree exactly; v0.3.1's item 5, its readout removal, no longer applies.)
It also requires:
  - a fresh report from this run (in a private directory per invocation; an identity tool that does not complete is a failure) with the
    C2, C3 (qsf, sdc) and C4 (QIP coverage, 198 + 23 files re-hashed) results;
  - the files on disk under every path whose git object the reference pins (C5) to be exactly HEAD's: each file is hashed as a git
    blob and compared with HEAD's tree, independent of the index and its flags (assume-unchanged / skip-worktree); an added or
    deleted file counts too (only Python bytecode caches are allowed), so an `include`d header is covered;
  - exactly the ten expected FAIL lines, with their values pinned here (the XFIT.md research notes' blob, the M1-functional tree
    object and the sanitized log's blob, the UPSTREAM.lock blob, the snapshot commit, the WC-sim/rtl tree, the rebased sources.json digest): any other
    FAIL line, or a missing expected one, is a difference.
Prints RELEASE INPUTS IDENTICAL (exit 0) or the unexplained differences (exit 1)."""
import argparse, json, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / "experiments/D2-pocket-top/reference"
PROFILES = {"fx": ("d2_rel_fx_seed2_config_reference.json", "49971668781", 2, None, 198, 23, "build/XFIT")}   # fx.rbf_r (v0.4.0): reference, run, seed, QIP files (None = report), source files, project files, build directory (the CI job's: its paths are recorded)
NOTES = {"std": ("bitstream.rbf_r is unchanged from v0.3.1 (byte-identical). Its corresponding source is the v0.3.1 tree: run `git checkout v0.3.1`, "
                 "`git submodule update`, then this tool with --profile std there."),
         "a3": ("a3.rbf_r is unchanged from v0.3.0 (byte-identical). Its corresponding source is the v0.3.0 tree: run `git checkout v0.3.0`, "
                "`git submodule update`, then this tool with --profile a3 there.")}
FX_PIN = "experiments/D2-pocket-top/reference/microcode_pin_fx.json"   # fx: the fitted pin (the sixth source_sha256 line)
FX_PIN_PUBLIC = "experiments/D2-pocket-top/reference/microcode_pin_fx_public.json"   # the pin a public checkout builds with (`source` = this tree)
SANITIZED = {"results/r4b_identity_2026-11-04.json"}
SANITIZED_BLOB = "9926f4b65f28e4787828eeaa5067a39fcdc15509"          # its published blob (a local home path replaced by <repo>)
UPSTREAM_LOCK_BLOB = "9fb14261c1c1ae604d0eb3fd6039b062b0463bf2"      # UPSTREAM.lock: the single snapshot row (O5 child e967d72d)
ACCD644 = "accd644d139eb74110668b004abe2b48d8e4b07c"          # the upstream commit (meathax/s32)
FIT_UPSTREAM = "b90ce892041a0ae80855476bf38a024de6ebc64d"     # the upstream commit the release was built from: accd644 + the O5 change
FIT_UPSTREAM_TREE = "7a7d94e7d0453c4d529568d0ab9ffffa5c711e1b"  # its git tree: the content hash of every upstream file and mode
EXCLUDED = {"verif/modelsim_romboot/dump80.png": "e9ad5b1edff04fc523b7e647f2215e2025d209dc"}   # the one file not published (a game screenshot)
SNAPSHOT_BASE = "2b9c265d6278440fcbefe107773d1dd62b257791"    # the history-free snapshot of accd644 minus EXCLUDED (v0.1.0 / v0.2.0 source)
SNAPSHOT_TREE = "d567ec30adab329240fae176859d6b801b8d3225"    # = FIT_UPSTREAM_TREE minus EXCLUDED
SNAPSHOT = "e967d72d408d3ac4ec1b1343ed6bd116337bc671"         # SNAPSHOT_BASE's single child with the O5 change (references-patches/s32/README.md)
WC_RTL_REMOVED = {"wc_v25_stub.sv"}                           # experiments/WC-sim/rtl: the research simulation stub that quotes the V25 text,
WC_RTL_PUBLIC = "2ecbccb9a73ca40882099a95cd10a7fef309cda8"    # not published (O5); the public tree = the fitted tree minus it
XFIT_MD_PUBLIC = "05ded2f467c688ac10e9993e86266d0c287fe4f3"   # v0.4.0: experiments/FX-profile/XFIT.md (research notes, read by no build step) with five private evidence paths removed
M1_TREE_PUBLIC = "d0f6729ea210367c31f1f021bb28d496ff43d0b5"          # v0.4.0: experiments/M1-functional = the fx fitted tree 82967e06 with the sanitized blob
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
    ap.add_argument("--profile", required=True, choices=sorted(PROFILES) + sorted(NOTES))
    ap.add_argument("--project", default=None, help="default build/XFIT/seed2 (the fx fit's directory)")
    ap.add_argument("--ci-root", default="/home/runner/work/ga2-pocket-research/ga2-pocket-research")
    a = ap.parse_args()
    if a.profile in NOTES: print(NOTES[a.profile]); return 2
    if a.project is None: a.project = f"{PROFILES[a.profile][6]}/seed{PROFILES[a.profile][2]}"
    REFFILE = REF / PROFILES[a.profile][0]
    bad = []
    ref = json.loads(REFFILE.read_text())
    P = "experiments/D2-pocket-top"
    src = [f"{P}/rtl/mf_pll_ga2.v", f"{P}/pocket/d2_pocket_io.py", f"{P}/pll_plan.py", f"{P}/pocket/d2_core_constraints.sdc", f"{P}/pocket/d2_timing.tcl", FX_PIN]   # fx: the xfit job records the pin as a sixth line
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
    for need in ("C2 source_sha256.txt: 6 lines identical", f"C3 qsf sha256 {ref['qsf_sha256'][:16]}... identical",
                 f"C3 sdc sha256 {ref['sdc_sha256'][:16]}... identical", "files, each one hashed in the reference",
                 f"C4 {PROFILES[a.profile][4]} source files and {PROFILES[a.profile][5]} project files re-hashed from disk: identical"):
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
    rpin = ref["run_json"]["microcode"]
    if rpin.get("verified_against") != FX_PIN or rpin.get("pin_sha256") != hashlib.sha256((ROOT / FX_PIN).read_bytes()).hexdigest():
        bad.append(f"{FX_PIN} is not the pin the fx fit verified its microcode against")
    fp = json.loads((ROOT / FX_PIN).read_text()); pp = json.loads((ROOT / FX_PIN_PUBLIC).read_text())
    if {k: v for k, v in fp.items() if k != "source"} != {k: v for k, v in pp.items() if k != "source"}: bad.append("public pin differs from the fitted pin beyond `source`")
    if pp.get("source", {}).get("m1_functional_tree") != M1_TREE_PUBLIC: bad.append("the public pin's source tree is not this repository's M1-functional tree")
    pub_pin_sha = hashlib.sha256((ROOT / FX_PIN_PUBLIC).read_bytes()).hexdigest()
    fitted = {l.split("\t")[1]: l.split("\t")[0] for l in (REF / "fitted_m1_functional_tree_fx.txt").read_text().splitlines() if l.strip()}
    now = {l.split("\t")[1]: l.split("\t")[0] for l in git("ls-tree", "-r", "HEAD:experiments/M1-functional").splitlines() if l.strip()}
    diff = {p for p in set(fitted) | set(now) if fitted.get(p) != now.get(p)}          # mode, type and blob
    if diff != SANITIZED: bad.append(f"experiments/M1-functional differs from the fitted tree in {sorted(diff)}, expected exactly {sorted(SANITIZED)}")
    if now.get(next(iter(SANITIZED)), "").split()[-1:] != [SANITIZED_BLOB]: bad.append("the sanitized M1 research log is not the published one")
    wfit = {l.split("\t")[1]: l.split("\t")[0] for l in (REF / "fitted_wc_sim_rtl_tree.txt").read_text().splitlines() if l.strip()}
    wnow = {l.split("\t")[1]: l.split("\t")[0] for l in git("ls-tree", "-r", "HEAD:experiments/WC-sim/rtl").splitlines() if l.strip()}
    if {p for p in set(wfit) | set(wnow) if wfit.get(p) != wnow.get(p)} != WC_RTL_REMOVED or set(wnow) & WC_RTL_REMOVED:
        bad.append(f"experiments/WC-sim/rtl differs from the fitted tree other than by the removal of {sorted(WC_RTL_REMOVED)}")
    if git("rev-parse", "HEAD:experiments/WC-sim/rtl").strip() != WC_RTL_PUBLIC: bad.append("experiments/WC-sim/rtl is not the published tree")
    # fx: experiments/U1-universal/rtl is the fitted tree exactly (C5 compares it; no documented difference)
    ref_sources = ref["run_json"]["gen_dir_files"]["sources.json"]
    proj = Path(a.project) if Path(a.project).is_absolute() else ROOT / a.project
    b = (proj.parent / "gen" / "sources.json").read_bytes().replace(str(ROOT).encode(), a.ci_root.encode())   # where d2rbf_identity.py reads it
    line = f'"upstream_s32": "{SNAPSHOT}"'.encode()
    if b.count(SNAPSHOT.encode()) != 1 or b.count(line) != 1 or \
       hashlib.sha256(b.replace(line, f'"upstream_s32": "{FIT_UPSTREAM}"'.encode())).hexdigest() != ref_sources:
        bad.append("sources.json differs beyond the upstream_s32 commit line")
    go = ref["git_objects"]
    expected = sorted([
        f"FAIL: C1 run.json differs at microcode.pin_sha256: reference '{rpin['pin_sha256']}', got '{pub_pin_sha}'",
        f"FAIL: C1 run.json differs at microcode.verified_against: reference '{FX_PIN}', got '{FX_PIN_PUBLIC}'",
        f"FAIL: C1 run.json differs at gen_dir_files.sources.json: reference '{ref_sources}', got '{hashlib.sha256(b).hexdigest()}'",
        f"FAIL: C1 run.json differs at upstream_s32.commit: reference '{FIT_UPSTREAM}', got '{SNAPSHOT}'",
        f"FAIL: C1 run.json differs at upstream_s32.pin: reference '{FIT_UPSTREAM}', got '{SNAPSHOT}'",
        f"FAIL: C5 git object UPSTREAM.lock: HEAD has {UPSTREAM_LOCK_BLOB}, reference {go['UPSTREAM.lock']}",
        f"FAIL: C5 git object experiments/M1-functional: HEAD has {M1_TREE_PUBLIC}, reference {go['experiments/M1-functional']}",
        f"FAIL: C5 git object experiments/WC-sim/rtl: HEAD has {WC_RTL_PUBLIC}, reference {go['experiments/WC-sim/rtl']}",
        f"FAIL: C5 git object experiments/FX-profile/XFIT.md: HEAD has {XFIT_MD_PUBLIC}, reference {go['experiments/FX-profile/XFIT.md']}",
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
          f"experiments/WC-sim/rtl without {sorted(WC_RTL_REMOVED)}, experiments/FX-profile/XFIT.md without private evidence paths, upstream snapshot commit in the gitlink, UPSTREAM.lock, run.json upstream_s32 and sources.json)")
    print(f"profile {a.profile}: CI run {PROFILES[a.profile][1]}, seed {PROFILES[a.profile][2]}, reference {REFFILE.name}")
    print("RELEASE INPUTS IDENTICAL"); return 0


if __name__ == "__main__":
    sys.exit(main())
