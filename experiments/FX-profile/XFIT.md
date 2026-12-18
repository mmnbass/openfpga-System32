# XFIT: the `xfit` CI job (experimental fit, measurement only), branch `lib/xfit`

Authority: Michael 2026-12-06, standing authorization for PRIVATE CI fits of new build profiles and architectural experiments. The job
measures; it never produces a programming file. Nothing here is a release configuration, and nothing is called timing-closed unless
all four corners are met in an actual fit.

## 1. What the job does

`.github/workflows/hw-build.yml`, job `xfit` (after `rel`). For the requested profile (closed list `tools/ci_request.py`
`PROFILES["xfit"]`, today `fx`):

1. checkout with the pinned upstream, `check_upstream.py`, the pinned core template (asserted), programming-file inventory;
2. derived-copy checks (`make_d2_derived`, `univ_derive`, `rel_derive`, `prof_derive --check`), the profile's configuration-scope check
   (`u1_cfg.py check-fx`; an unknown profile fails the step), `u1_cfg.py check-games` / `check-files`;
3. `gen_d2.py --config rel --rel-profile fx`, `check_synth_set.py`, `microcode_pin.py check --pin reference/microcode_pin_fx.json`,
   `prepare_quartus_d2.py --microcode-pin` (the fx pin);
4. `d2_project_check.py --config rel --rel-profile fx` and its negative controls (`--selftest`), the post-map gate / D2 gate /
   programming-file guard / report / pin unit tests;
5. synthesis-settings set: `speed` = the project above; any other set = the rel job's experiment project, which the project check must
   refuse for exactly the settings change (`xfit_report.py refusal`, the project-check half of `synth_settings.py refusal`);
6. Quartus map, post-map gate (informational), synthesis-settings post-map check, fit, sta, `d2_timing.tcl`, timing attribution and the
   PSRAM I/O reports (informational), report collection and `e1_report.py` (writes `timing.csv`);
7. D2 gate, recorded and INFORMATIONAL (its G6 timing criterion would otherwise decide the job);
8. `tools/xfit_report.py`: ALMs / registers / M10K / DSP (and memory bits, pins, PLLs) against the device and against std v0.3.0 (fit
   run 47616075468 seed 3: 17,749 ALMs, 21,414 registers, 297 M10K, 26 DSP); per corner and per clock the worst setup / hold / recovery
   / removal / minimum-pulse-width slack and TNS; Fmax; the worst setup and hold paths per corner; "TIMING <corner>: MET / NOT MET
   (failing rows) / UNKNOWN"; "timing-closed" only if all four corners are met. Copied to the run's step summary. Fails ONLY if the fit
   failed (no summary, status not Successful, resource lines unreadable);
9. `progfile_guard.py check` (always): fails the job if any `.sof` / `.rbf` / `.pof` exists beyond the template's inventoried samples, or
   an assembler ran;
10. one artifact: `xfit-fx-reports` (an experiment set S: `xfit-fx-exp-S-reports`), path `reports/XFIT/`.

## 2. Deliberately omitted compared with `rel`

| `rel` step | why it is not in `xfit` |
| --- | --- |
| configuration identity vs `d2_rel[_<profile>]_seedN_config_reference.json` | binds a project to a reviewed self-reference so its bitstream has an identity; xfit has no bitstream (and fx has no self-reference) |
| identity-check and d2rbf workflow self-tests (`test_d2rbf_identity.py`, `test_d2rbf_workflow.py`) | test the identity / assembler machinery; on `lib/fx` the REL / SP / AU / UNIV / SPID reference-state tests already fail because the builder changed (the rel pin's M1-functional tree is older), before and after this work (section 5) |
| U1 package checks (`u1_pkg.py check`, `validate_pkg.py --selftest`) and the budget-gate tests | packaging of a bitstream; the budget gate itself is replaced by the report |
| U1 budget gate (fails above 18,000 ALMs / 302 M10K) | replaced by `xfit_report.py`, which reports and never fails on a threshold |
| result identity vs run 42135281517 (`d2rbf_identity.py compare`) | bitstream identity; its resource / slack comparison is informational there too |
| pre-assembly guard, assembler, post-assembly collection, `.rbf` staging, `rbf_provenance.py`, guard in expected-output mode, bitstream artifact | no programming file is ever produced; the guard runs in `check` mode instead |
| `u1_cfg.py check-scope a3 / std` | those profiles' scope; xfit runs the requested profile's own scope check |

Kept: every pre-Quartus safety step that does not concern a bitstream (upstream pin, template pin, derived-copy checks, synthesis-set
check, the microcode pin, the static project check and its negative controls, the gate / guard tests, the synthesis-settings checks).

## 3. Requesting a run

Push to `lib/xfit` a commit that adds or modifies exactly one request file, `experiments/build-requests/xfit.json`:

```json
{"job": "xfit", "request_id": "<never used before>", "seed": 1, "branch": "lib/xfit", "profile": "fx", "approval": "<who, when>"}
```

Rules (`tools/ci_request.py`): accepted only on `lib/xfit`; seed 1, 2 or 3; `profile` REQUIRED and one of `PROFILES["xfit"]`; optional
`synth_set` (as rel); a PENDING approval, a reused `request_id`, two request files in one push, or any other job pushed to `lib/xfit`
is refused. Adding a profile = one entry in `PROFILES["xfit"]`, its pin `reference/microcode_pin_<profile>.json`, its scope check in the
job's `case`, and its top / core in `d2_project_check.py`.

## 4. Changes on the branch

| file | change |
| --- | --- |
| `tools/ci_request.py` | job `xfit`: `JOB_BRANCH["xfit"] = "lib/xfit"`, seeds 1-3, `PROFILES["xfit"] = ("fx",)`, `PROFILE_REQUIRED`, `SYNTH_JOBS` + xfit |
| `tools/test_ci_request.sh` | 51 xfit cases (section 5) |
| `.github/workflows/hw-build.yml` | job `xfit`, `lib/xfit` in the push branches, header lines |
| `tools/test_d2rbf_workflow.py` | the exact-configuration assertions updated for xfit (branches, JOB_BRANCH, PROFILES, SYNTH_JOBS, job order, U1 counts, pin users); new class `XFIT` (no assembler / bitstream / upload, guard inventory before and check after every Quartus step, no identity steps, the profile's pin, the project check and negatives, only the fit fails the measurement) |
| `tools/xfit_report.py`, `tools/test_xfit_report.py` | the report (and `refusal` mode) and 5 unit tests |
| `tools/microcode_pin.py`, `tools/test_microcode_pin.py` | ONE more allowed argument list, `GEN_FX` (release groups without `bs`, + `fx`); existing lists unchanged, still closed; near variants refused |
| `experiments/D2-pocket-top/reference/microcode_pin_fx.json` | made by `microcode_pin.py make` at df4a4dbd |
| `experiments/D2-pocket-top/pocket/d2_project_check.py` | `--rel-profile fx`: the fx top (`REL_TOPS_ALL`), the fx core variant instead of the univ core, `fx_controls.sv` / `fx_pr_hold.sv` compiled once, the univ core not compiled, `u1_board_cfg_fx cfg` defined once in the top, `fx_controls ctl` with the guard, `has_v25` constant 0 and the other fields run-time, no `u1_v25_text` instance, the a3 clk_v25 keep-register structure; four fx negatives (univ core instead, fx_controls / fx_pr_hold missing, std top beside) |

`gen_d2.py` needed no change (it already supports `--rel-profile fx`). The control store: no 2,000-word value is hard-coded in
`d2_project_check.py`, `prepare_quartus_d2.py` or `gen_d2.py`; images are checked by hash against the pin; `d2_postmap_gate.py` derives
the store shape from the RTL (`CS_DEPTH` 2048), so the 2,046-word image needs nothing profile-specific.

## 5. Local validation (evidence kept privately, not published)

- Microcode pin: `pin_make/`, `pin_check.txt`: images rebuilt from the committed source = the pin; cstore `584b46f9…` (2,046 words),
  dispatch `4e01116a…`, mode `4dfd6dbb…`, all three byte-identical (`cmp`) to the fx simulation build `sim/fx/b_fx4/mc`.
- Request checker: `test_ci_request.txt`, 238 cases (187 existing, all still pass; 51 new).
- Workflow self-test: the same 11 failures as at `lib/fx` 4ed992f6 (`wf_base.txt` vs `wf_after.txt`: reference-state tests of the
  published lines), 0 new; the 5 XFIT tests pass and each of three mutants (an assembler step, the guard in inventory mode, the rel pin)
  is detected.
- Replay of every pre-Quartus step of the job exactly as written (`tools/replay.py`: bash -e, the job env, `GITHUB_ENV`; only the
  checkout / disk steps skipped and the template cloned from the local copy at the pinned rev): `replay_fx_s1_speed/` all 7 steps exit
  0: project check PASS, negative controls PASS (98 tampered copies, 0 not detected), `check-fx` PASS (10 games, 431 negatives),
  pin check PASS, all unit tests OK, prof_derive / rel_derive / univ_derive / derived checks True. `replay_fx_s2_area/`: the area
  experiment is refused by exactly C6 / C6 / C11, `REFUSAL CHECK PASS`; the refusal check FAILS on a passing project check, on a
  wrong set name and on `speed`.
- Report: `report_selftest/std_s3.txt`, `xfit_report.py` on the archived std v0.3.0 reports (17,749 ALMs, all corners met).
- Published profiles unchanged (`proof/before` = the gen_d2.py and d2_project_check.py of 4ed992f6, `proof/after1` = this branch, same
  projects, script `tools/proof.sh`): for univ / a3 / std the generated file lists and logs are identical, the project-check and
  negative-control outputs are identical except the repository commit printed from run.json (0 differing lines after normalising it),
  and the projects differ only in run.json. On lib/fx the rel pin cannot be prepared (its M1-functional tree is older), so both
  checkers were run on projects prepared with the fx pin; the comparison is of the checker, the project being the same.
- YAML: PyYAML parses the workflow; `actionlint` and `shellcheck` are not installed.

## 6. Generated Quartus settings for fx (`replay_fx_s1_speed/reports/seed1/ga2_d2.qsf`, `core_constraints.sdc`)

- No std-only entity or file. `S32_GAME_ONLY_STD=1` is upstream's macro for the game-only System 32 core (in
  `references/s32/Arcade-SegaSystem32.qsf`), not the std profile. `S32_V25_HW=1` is set for every rel profile; fx sets `has_v25` to a
  constant 0, as a3 does, and keeps clk_v25 with the a3 keep register. `u1_board_cfg.sv` and `u1_v25_text.sv` are compiled but not
  instantiated in fx (as `u1_v25_text.sv` in a3). `GENERATE_RBF_FILE ON` comes from the template and acts only in the assembler, which
  never runs.
- Every hierarchy path in the SDC exists in the fx design: `ic|mp|pll_inst` (PLL), `ic|sdramclk_ddr`, `d2_sram_port:sram_port`,
  `d2_wave_psram:wvps`, `d2_rom_psram:rmps` (fx top, checked by C9 / C13), `s32_v60:v60|v2_core:core` and `s32_sprite:sprite`
  (instances in `s32_core_d2_fx.sv`, module `s32_core`, instance `core`). Each of these collections is guarded by `d2_require`, which
  raises an error in fit / STA when empty, so a missing path is not silently ignored; the only unguarded ones (`d2_sram_port|q[*]`
  multicycles) are in an unchanged shared module. The fx-only logic (`fx_controls`, `fx_pr_hold`) carries no constraint and needs none
  that we can see (single clk_sys domain; the keys come through the same synchronised path as u1_controls).

## 7. Known gaps (validated only by the first CI run)

- Quartus itself: map / fit / sta of the fx top, the post-map gate's au3 ranges (informational), `e1_report.py` / `timing.csv` on the fx
  netlist, the D2 gate's output, `xfit_report.py` on real fx reports, the artifact name expression, the guard's `check` verdict.
- The branch that changes the fx RTL / microcode merges into this one later: if it changes `experiments/M1-functional`, the fx pin must be
  regenerated (`microcode_pin.py make`, the same arguments) and compared with that branch's simulation image; `microcode_pin.py check`
  and `prepare_quartus_d2.py` refuse until then (fail closed). `prof_derive.py --check` must still pass.
- The 2,046-word image is 46 words over the 2,000-word policy ceiling (README section 4: the primary's decision); the fit measures it
  as is.
- For univ / a3 / std, `d2_project_check.py` does not list the fx top among the "not compiled" files (adding it would change their
  output); for fx, the three other tops are listed.

## 8. U11 fit path: fx instantiates `s32_v60_fx` (commits cabb3ee2 and the follow-up)

After lib/u10 was merged, fx's V60 is `core_top:ic|s32_core:core|s32_v60_fx:v60|v2_core:core|...` (generated wrapper
`experiments/U1-universal/rtl/derived/s32_v60_fx.sv`, 3,072-word store `U11_CS_DEPTH`, bus adapter `s32_v60_bus_fm:vbus`). Fits
47814709336 / 47814714721 were refused pre-Quartus by C13 ("MISSING s32_core: s32_v60 v60"). In the shared SDC, lines 51-52
(`d2_require` on `*|s32_v60:v60|v2_core:core|*`) would match nothing. Everything below applies to profile fx only.

- `prepare_quartus_d2.py`: `PROFILE_SDC_SUBST["fx"]` = exactly 2 x `s32_v60:v60|v2_core:core` -> `s32_v60_fx:v60|v2_core:core` in
  the project's copy of the core SDC (`profile_sdc`). It refuses if the count is not 2 or if the target is already present, and
  records `sdc_profile_subst` in run.json (fx only). The comment on line 48 (`s32_v60:v60|*`) is left unchanged.
- `d2_project_check.py`:
  - C4 (fx): `fx_sdc_ok` checks the result independently of prepare's function. It checks the counts on both sides and that undoing
    the replacement gives the shared bytes back exactly.
  - C9 (fx): requires `s32_v60_bus_fm.sv` and `s32_v60_fx.sv` to be compiled.
  - C13 (fx): `s32_core` must instantiate `s32_v60_fx v60` and must not instantiate `s32_v60 v60`; the wrapper must contain exactly
    one instance, `v2_core ... core`; the SDC must name the new path and not the old one.
  - C17: for fx, `sdc_profile_subst` must equal the table; for any other profile it must be absent.
  - Six fx-only negatives: `fx-sdc-wrong-entity`, `fx-sdc-not-replaced`, `fx-sdc-extra-replacement`, `fx-sdc-one-of-two`,
    `fx-sdc-subst-run-json`, `fx-v60-qip-swap`.
- `test_fx_sdc_subst.py` (new, standalone; it is outside the per-profile selftest so that std / a3 / univ output stays the same):
  - 10 tests, including the replacement applied for a non-fx profile (univ, a3, std, none), which is rejected;
  - 5 of 5 mutants of `fx_sdc_ok` / `profile_sdc` are killed.
- `d2_postmap_gate.py --rel-profile fx` (only with `--config rel`):
  - M3 requires the cstore at `|s32_v60_fx:v60|v2_core:core|v2_useq:useq|altsyncram:cstore`, with depth = the QSF macro
    `U11_CS_DEPTH`, or else the wrapper's `define (3072). The QSF is read from the seed directory.
  - M2 uses the fx ranges: bits 1,950,000-2,200,000 and planned M10K 282-294; the hard M10K limit is unchanged.
  - Any other profile is refused, and without the option the gate behaves exactly as before.
  - The xfit job passes `--rel-profile "$PROFILE"`.
  - `test_d2_postmap_gate.py`: 32 tests; 3 mutants killed.
- `tools/e1_report.py`: additive groups only. `s32_v60_fx` and `s32_v60_bus_fm` go under "V60 CPU"; `fx_pr_hold` goes under
  "Protection / HLE glue".

### Evidence (kept privately, not published)

- `replay_fx_s1/`: every xfit step before "Toolchain setup", run locally for fx seed 1. All 7 steps exit 0:
  - project check PASS (C4 fx, C13, C17 `sdc_profile_subst`);
  - negatives 104 tampered copies, 0 not detected;
  - `u11_image_check` depth 3072, 2,046 words, 0 offenders, and its selftest PASS;
  - microcode pin check PASS;
  - post-map gate and xfit_report tests OK;
  - the project SDC names `s32_v60_fx:v60|v2_core:core` on lines 51-52.
- `p2_before/` vs `p2_after/` (gen_d2, prepare and project_check taken from b4eb5035 vs HEAD; same worktree and pin), for
  univ / a3 / std:
  - generated lists, project file hashes (run.json and SDC included), check output and negative controls (90 / 94 / 94) are
    byte-identical;
  - only `ref.txt` differs.
- `nonfx_demo/`:
  - a std project with the fx SDC replacement applied fails C4 / C11 / C17;
  - a std run.json with `sdc_profile_subst` fails C17.
- `e1/`: the std e1 report is identical when replayed from saved reports. fx (seed 2 run 47741955802) differs only by the
  `fx_pr_hold` regrouping. A copy with the hierarchy renamed to `s32_v60_fx` keeps the "V60 CPU" group.
- `pm/`: post-map gate old vs new is identical on fx seed 2 and std (`--config rel`). `--rel-profile fx` on that pre-U11 fit FAILs
  M3, as it should (the store there is 2,048 deep under `s32_v60`).
- `test_d2rbf_workflow.py`: the same 11 failures at b4eb5035 and at HEAD (pin / self-reference state of other branches); no new
  failure. `test_ci_request.sh`, `test_xfit_report.py` (5) and `test_microcode_pin.py` (11) pass.

### What the SDC and the gates still do not see (fx)

- Only a real fit can confirm these:
  - Quartus map / fit / sta on the U11 netlist;
  - `d2_require` actually finding the V2 registers;
  - the RAM summary row and the real depth of the 3,072-word store (M3);
  - `e1_report` / `timing.csv` on an fx U11 netlist;
  - the M2 fx ranges, which are an estimate and not a measurement.
- `s32_v60_bus_fm:vbus` has no constraint and no `d2_require`. It is single-clock clk_sys logic like the `s32_v60_bus` it replaces,
  which had no constraint either.
- The 3,072-word store has no dedicated SDC constraint; neither did the 2,048-word one. Its paths are timed single-cycle, like every
  other V2 path.
- `d2_v60_hw.sv` (module `s32_v60`) is still compiled for fx but not instantiated (Quartus drops it). C13 asserts that it is not
  instantiated in `s32_core`.
- The SDC comment on line 48 still says `s32_v60:v60|*` in the fx project. It is a comment and is deliberately not replaced (the
  replacement count stays exact).
- `e1_gate.py` / `e1_compare.py` (`|s32_v60:v60` presence checks, parent lists) are not in the xfit path and are unchanged. They would
  call fx "V60 missing" if they were ever run on an fx netlist.

## 9. U12 fit path: v2_core_fx, the split store, the sq / fu image (local merge of lib/u10 ccb93da1)

lib/u10 ccb93da1 (U12 steps 1-2, under independent review) is merged LOCALLY into lib/xfit (b453a463, not pushed). fx's V60 is now
`s32_core:core|s32_v60_fx:v60|v2_core_fx:core|v2_useq_fx:useq|...`, with the generated wrapper defaults `U12_SEQ_FX 1'b1`,
`U12_CS_SPLIT 1'b1` and `U11_CS_DEPTH 3072`. The control store is two ROMs: `cstore` (2,048 x 101, `v2_cstore.hex`) and `cstore_hi`
(1,024 x 101, `v2_cstore_hi.hex`, zero-padded). All of the below is fx only.

- **SDC.** The counted replacement now targets the U12 name: `s32_v60:v60|v2_core:core` -> `s32_v60_fx:v60|v2_core_fx:core` (2 x).
  The U11 name `s32_v60_fx:v60|v2_core:core` would match nothing and is a negative (`fx-sdc-u11-core-name`).
- **C13 / C9.**
  - C13: the wrapper instantiates exactly one `v2_core_fx ... core` and no `v2_core ... core`; `v2_core_fx` instantiates exactly one
    `v2_useq_fx ... useq` and no `v2_useq`; the SDC names the U12 path and neither older name.
  - C9 requires `v2_core_fx.sv` and `v2_useq_fx.sv` (negatives `fx-core-v2-missing`, `fx-useq-missing`).
- **Split store, `prepare_quartus_d2.py`.**
  - After the pin-verified images are copied, `fx_cs_split` runs lib/u10's `cs_split.py` into the project directory. It refuses an
    unsplit store and refuses if `v2_cstore.hex` changes for an image of at most 2,048 words.
  - The store shape and sequencer form come from QSF macros, else the wrapper defaults. C1 admits only upstream's macros, so in the
    fit path they are the defaults.
  - `fx_image_check` runs `u11_image_check.py <mc> --depth D --seq S` on the built images and refuses on any refusal (LIB-U12 r1 #2).
  - run.json `cs_split` records: tool and sha, lo, depth, image_words, the hi file's sha256, split, seq_fx, form_from, and
    image_check (tool, sha, summary).
- **Project check.**
  - C8 fx: `fx_cs_pair`. For an image of at most 2,048 words, `v2_cstore.hex` is the pinned image byte for byte and the hi file is
    all zero words. For a longer one, the 2,048-line lo file plus the hi words before the zero padding hash to the pinned image.
  - C8 fx, `fx_seq_ok`, independent of the tool: every NXT 5 word has a non-zero JADDR under SEQ_FX 1, and a zero one under
    SEQ_FX 0; at least one dispatch word is required.
  - C11: `cs_split` equals the recomputed record, and `image_check` must be a pass line for this depth, form and image length.
  - Non-fx profiles: a `v2_cstore_hi.hex` fails the existing C8 line, and a `cs_split` record fails the existing C11 line. Both
    conditions are folded into the existing booleans, so the text is unchanged.
  - fx negatives:
    - `fx-cs-hi-missing`, `fx-cs-hi-shifted`, `fx-cs-hi-nonzero-padding`, `fx-cs-hi-line-count`, `fx-cs-run-json`;
    - `fx-seq-image-without-sq`: the dispatch word's JADDR zeroed, with a pin matching the tampered image, so only the form check can
      catch it;
    - `fx-seq-form-0` (QSF `U12_SEQ_FX=1'b0` over the sq image), `fx-seq-run-json`, `fx-image-check-run-json`.
- **Post-map gate (`--rel-profile fx`).**
  - M3 expects dtab and mtab under `s32_v60_fx:v60|v2_core_fx:core|v2_decode:dec`, `cstore` 2,048 x 101 and `cstore_hi`
    (depth - 2,048) x 101, each as one M10K block ROM. The patterns end at the array name (`cstore_rtl_0` never matches
    `cstore_hi_rtl_0`).
  - Rule for a removed hi ROM: zero `cstore_hi` rows pass ONLY when run.json `cs_split.image_words` is at most 2,048. The line then
    says "REMOVED by synthesis" and notes that the block counts EXCLUDE the hi ROM (1,024 x 101 = 103,424 bits, about 11 M10K) that a
    longer image needs. An unknown or longer image fails.
- **M9 (fx).**
  - Finding: d2_rom_psram's queue `wq_mem` (4 x 37, 148 bits) is the SAME shared source in every profile. In all 117 saved au3 / rel
    map reports on this machine (std and the release fits included), it is an inferred AUTO RAM that the fitter placed in one M10K.
    The shared rule "uses no RAM block" therefore FAILs on every one of them, since 92e05c95; it was an estimate that was never true.
    It is not an fx synthesis decision.
  - For fx, M9 now requires exactly that structure: one `rmps|altsyncram:wq_mem` row, 4 x 37, and nothing else under d2_rom_psram.
    It passes on the real fx fit 47741955802.
  - std / a3 / univ keep the shared (wrong) rule unchanged: changing it would change their gate output, which is outside this task.
    Proposed separately: either correct the shared rule to the measured structure, or put `(* ramstyle = "logic" *)` on `wq_mem` in
    the shared RTL, which saves 1 M10K in every profile but is an RTL change for the released profiles.
- **fx pin.**
  - `GEN_FX` = the U11 list + `,sq,fu`; the U11 list is no longer accepted (negatives `fx-u11-list`, `fx-sq-only`, `fx-fu-sq-order`).
  - Images: 2,036 words, cstore 8534f44d..., dispatch a73f8fa4..., mode ac3a2213..., equal to the primary's rebuild from ccb93da1.
  - The pin is made at b453a463 (the merge), whose M1-functional tree (f3ffe443) differs from ccb93da1's (5b0827f2) by lib/fx's
    review-r1 mutant switches (41e572a2, on lib/xfit only). The images are identical, and the builder sha differs (1a5bf15c vs
    94cefe4a). The ccb93da1 pin is kept privately for comparison.
- **Pinning another fx image (LIB-U12 r1 #11, the >2,048-word fit image).** ALLOWED_ARGS stays closed through the single `GEN_FX`
  constant:
  1. set `GEN_FX` (and its assert) to the named list;
  2. `python3 -B tools/microcode_pin.py make --repo . --commit HEAD --scratch <new dir> --out experiments/D2-pocket-top/reference/microcode_pin_fx.json.new --mc-pack tail,zero --gen <list> --pack-budget 20000`;
  3. move it into place, then run `microcode_pin.py check --pin ... --commit HEAD`.

  With an image over 2,048 words, M3 then requires the hi ROM row, and C8 / `fx_cs_pair` checks the concatenation. Both are
  unit-tested on synthetic images of 2,049 / 2,600 / 3,072 words.

### Evidence (kept privately, not published)

- `replay_fx_s1/`: all pre-Quartus xfit steps exit 0 at 4a0e9a68.
  - Project check PASS (C4 U12 name, C8 pair + form, C11 cs_split, C13); negative controls 116 tampered copies, 0 not detected.
  - `u11_image_check` PASS (depth 3072, seq_fx 1, 2,036 words, 0 offenders), and its selftest PASS.
  - Pin check PASS; the project SDC names `s32_v60_fx:v60|v2_core_fx:core` on lines 51-52.
- `p2_before/` vs `p2_after/` (scripts from b52e29f4 vs HEAD, same worktree and pin), univ / a3 / std: byte-identical except
  `ref.txt`.
- `pm/`:
  - The old and new gate give identical output on the saved fx U10 fit and the std rel fit (ro3 44852675883), with and without
    `--config rel`.
  - The new fx rules on the real fx fit: M9 (fx) ok; M3 fails, as it must (pre-U12 hierarchy).
  - The same report renamed to the U12 hierarchy: M3 all ok with the "REMOVED / EXCLUDE" note at image_words 2036, and FAIL at
    2600 or unknown.
- Tests and mutants:
  - `test_d2_postmap_gate.py` 34 OK. Mutants killed: hi always accepted, unknown length accepted, cstore pattern unanchored, either
    useq name, dtab under any core, M9 extra row accepted, M9 shared rule for fx.
  - `test_fx_cs_split_check.py` 10 OK. Mutants killed: no zero-padding check, no line-count check, no hash check, kmin, lo file
    length, prepare allowing an unsplit store, prepare without `--seq`, prepare ignoring the tool's exit code, and four `fx_seq_ok`
    mutants. One equivalent mutant: the final-LF test is implied by the line-count / hash checks.
  - `test_fx_sdc_subst.py` 11 OK; `test_microcode_pin.py`, `test_xfit_report.py` OK; `test_ci_request.sh` 238 / 0.
  - `test_d2rbf_workflow.py`: the same 11 pre-existing failures as b4eb5035.
- Non-fx demonstration (`nonfx_demo/`): a std project with a `v2_cstore_hi.hex` recorded in run.json fails C8; with a `cs_split`
  record it fails C11.

### Still not seen before a real fit

- Quartus's handling of the two `$readmemh` ROMs: whether `cstore_hi` is removed for the 2,036-word image (the gate accepts either,
  reported), and the real RAM summary names (`cstore_rtl_0` / `cstore_hi_rtl_0` assumed from the U10 fit's naming).
- The M2 fx ranges and planned M10K (E) assume the hi ROM is present. With it removed, the fit count lands about 11 M10K lower;
  the post-map gate reports that as a finding, not a failure.
- `s32_v60_bus_fm`, the two store ROMs and `v2_useq_fx` have no dedicated SDC constraints (single clk_sys, timed single-cycle, like
  every V2 path).
- The xfit that decides the split must use an image of more than 2,048 words (r1 #11); it needs `GEN_FX` set to that list as above.

## 10. U13 fit path and HOLD_MULDIV (2026-12-08)

lib/u13 eca6507d merged (`1488bc59`); fx pin = the 2,293-word image `rn_fs` (`3bf3a39a`); post-map gate M3 expects the decode ROMs
under `v2_decode_fx:dec`, dtab 256 x 40 with U13_SEQ_FF; `u13_path.tcl` reports the LIB-U13 review #1 dispatch path (informational).
Fits 48008197397 (seed 2) and 48008240364 (seed 3): fit successful; seed 3 failed sign-off hold by -0.062 ns at fast 0 C on
`opb[20] -> v2_muldiv:md|mb[20]~_Duplicate_1` (0 logic levels, 0.54 ns clock skew into a DSP input register).

**HOLD_MULDIV.** The fitter packs `ma` / `mb` (and duplicates) into the multiplier's DSP input registers; the DSP clock tap arrives
about 0.52-0.54 ns after the launching LAB flip-flop's, on the same global clk_sys (no gated or derived clock; the capture condition is
the DSP register's clock enable). Same packing in std v0.3.0 and every fx fit (132 packed, 66 duplicated). Known since F1
(`docs/v2-f1-hold-investigation.md`). The router added no hold delay on these paths in run 48008240364 despite A9. fx-only remedy
A13 (`experiments/FX-profile/fx_fit_hold.sdc`, appended after A12 by prepare for rel + fx only; checked by d2_project_check C4 / C12 / C17;
run.json `sdc_profile_fragment`). Not yet fitted.

| Id | Constraint | Value | Source | Pocket data? | What would verify it |
| --- | --- | --- | --- | --- | --- |
| A13 | fitter-only `set_min_delay -from clk_sys -to v2_muldiv:md\|ma[*] / mb[*]` (rel + fx only) | 0.250 ns | the measured skew into the DSP input registers (0.52-0.54 ns) and seed 3's -0.062 ns sign-off hold with A9's +0.050 ns fitter margin and no delay added by the router; 0.250 ns leaves > 0.1 ns over that estimate gap | no (tool-side target, no hardware claim; sign-off STA never evaluates it) | fx fits' sign-off hold on opa / opb -> ma / mb, the fit report's "Estimated Delay Added for Hold Timing Details" rows into v2_muldiv, fit.log's A13 message; remove if ma / mb stop being DSP-packed |

**A13 verified (2026-12-08).** Runs 48013905791 (seed 3) and 48017402696 (seed 2), U13 + A13: fit successful, every clock met at every
corner, post-map gate PASS, Stuck-at lists identical to the runs without A13. fit.log: A13 resolves 66 registers (map) / 132 (after
packing and duplication). Router hold delay clk_sys -> clk_sys 1,891.1 / 1,925.5 ns (1,795.3 without A13, seed 3); the details table
(top 100 rows) lists, seed 3: `opa[18]`, `opa[31]`, `opa[11]` -> `ma[..]~_Duplicate_1`, +1.49 to +1.55 ns; seed 2: `opb[7] -> mb[7]`,
`opa[2] -> ma[2]~_Duplicate_1`, `opb[3] -> mb[3]`, +1.43 to +1.48 ns, so the ORIGINAL packed copies receive delay as well as the duplicates
(LIB-A13 r1 #2). No v2_muldiv path is among the 10 worst hold paths of any
corner: sign-off hold on them >= +0.133 (seed 3) / +0.141 (seed 2) ns at fast 0 C, >= +0.159 to +0.386 ns elsewhere. ALMs 15,520 /
15,515, M10K 289 (unchanged). clk_sys setup slow 85 C: +2.936 (seed 3; +2.273 without A13) / +2.446 (seed 2; +2.642 without).

LIB-A13 review round 1 (`docs/reviews/LIB-A13-claude-review.md`):
- Setup on the A13 paths is not measured per path; it is at least the worst clk_sys setup slack of the A13 fits (+2.446 ns, seed 2 slow
  85 C), and no opa / opb -> ma / mb path is among the worst setup paths (the earlier "> 6 ns" was unsupported, #1).
- "Every clock met" is not margin everywhere: `dram_clk_out` setup (slow 85 C) is +0.003 (seed 2) / +0.020 (seed 3) ns. It is the SDRAM
  output path under assumption-based board delays (A3 / A4), informational in the gate; across the 11 fx fits in
  the project's private records it ranges -0.075 to +0.020 ns (5 negative), and across the 10 o2 std / a3 fits
  (private records) -0.075 to +0.023 ns (4 negative); std v0.3.0 itself (run 47616075468 seed 3): +0.010 ns.
  Not caused by A13, which constrains only clk_sys -> ma / mb (#3).
- A13 is a `set_min_delay` exception that replaces the hold relationship on its endpoints, a different mechanism from A9 / A12's additive
  hold uncertainty; no other exception in the core SDC touches v2_muldiv (#4).
- `experiments/FX-profile/a13_check.py` (xfit job step after Fit, fails on mismatch; selftest with 6 negative cases): A13's last
  (post-packing) matched count in fit.log == the distinct ma / mb nodes the fit report lists as Packed Register. Both A13 runs: 132 ==
  132 (66 originals + 66 duplicates); the pre-A13 run 48008240364 fails it (no A13 message), as it must (#5).
- `test_fx_sdc_subst.py` ProfileFragment: `rel_sdc()` / `profile_fragment_rec()` (prepare, refactored out of main) emit no fragment and
  no run.json key for rel std / a3 / univ / no profile or any other configuration (#6).
- The fragment's comments changed after the two fits (#1, #4); its code (d2_project_check FX_FRAGMENT_CODE) is unchanged, so its sha256
  differs from the fitted runs' run.json record (46c9773b...) while the constraint is byte-identical in code.

## 11. U13S render guard (lib/u13s 820f2736 merged, `502b5009`; xfit plumbing `98e76a36`)

C9 (rel / fx) accepts the fx top's `sp_sdram_fx #(.RG_EN(`U13S_RG_EN), .RG_BUDGET(`U13S_RG_BUDGET), .RG_AGE(`U13S_RG_AGE)) sdram`
instance only if its connections equal the sp top's `sp_sdram` instance plus `.rg_busy(tm_busy), .rg_lstart(tm_lstart)` and the
defaults are RG_EN 1'b1, RG_BUDGET 1024, RG_AGE 1024 (no QSF macro overrides them); `sp_sdram_fx.sv` and `v2_decode_fx.sv` compiled
once each, `u13s_slack_obs.sv` / `u10_obs.sv` never (C10's tb/ rule also refuses them). Negatives: 4 project (127 / 0 missed) + 10 unit
(`test_fx_sdc_subst.py` FxSdramInstance, incl. plain `sp_sdram` and guard disabled / other defaults). `u13_path.tcl` + rg_from / rg_to.

| | seed 3 (48107754645) | seed 2 (48107818799) | U13 + A13 seed 3 / seed 2 |
| --- | --- | --- | --- |
| ALMs / M10K | 15,526 / 289 | 15,575 / 289 | 15,520 / 15,515, 289 |
| clk_sys setup / hold (worst corner) | +2.888 / +0.101 | +2.408 / +0.119 | +2.936 / +0.120; +2.393 / +0.121 |
| clk_ram setup / hold | +0.464 / +0.131 | +0.942 / +0.123 | +0.657 / +0.127; +0.581 / +0.086 |
| dram_clk_out setup (slow 85 C, informational) | +0.009 | +0.026 | +0.020; +0.003 |
| a13_check / post-map gate | PASS 132 == 132 / PASS | PASS 132 == 132 / PASS | |
| Stuck-at (map) vs U13 + A13, same seed | 563, identical (sp_sdram -> sp_sdram_fx name normalised) | 563, identical | |
| guard paths slow 85 C: from rg_* / to rg_* | +4.647 (`rg_gate_r -> read_grant[1]`, 5 levels) / +4.586 (`lock_ram[1] -> rg_d`, reset) | +4.674 / +4.592 (`state.ST_IDLE -> rg_d`) | |

Every clock met at every corner in both fits. clk_ram's worst setup (seed 3 +0.464 ns) is a tilemap path (`name[14] -> lb_pix[13]`),
not the guard. The guard's counters and flags reset from `init` (~locked), as the `lock_ram -> rg_d` path shows; no new Stuck-at.
