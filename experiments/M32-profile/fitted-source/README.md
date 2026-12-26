# m32.rbf_r: the fitted text of one shared file

`m32.rbf_r` (CI run 50932118832, seed 1) was fitted before the v0.5.0 Jurassic Park rebuild of `ana.rbf_r`. One file that both
profiles compile, `experiments/U1-universal/rtl/u1_hiscore_n.sv`, changed after that fit: the new text adds the parameter
`CFG_DROP_LOAD` (default 0) and one register update under it. Only `ana.rbf_r` sets the parameter to 1; the m32 top does not set
it, so with the default 0 the change is inert in m32 (a formal equivalence check of the module with m32's parameters, old text
against new text, proves the two equivalent).

`u1_hiscore_n.sv` in this directory is the exact text `m32.rbf_r` was compiled from (SHA-256
`27025e723bbce4f7fe65bdca30c392dfe9eee6d3977aec4f8f810065fdc48434`, the value in
`experiments/D2-pocket-top/reference/d2_v050_m32_config_reference.json`). No build reads it from here.

To rebuild `m32.rbf_r` from exactly its fitted source, copy it over the shared file BEFORE generating the m32 project and keep it
there until the build has finished: the prepared project reads the shared path, so the copy must still be in place when Quartus
compiles. Restore the shared file only after the bitstream is built and checked:

```
cp experiments/M32-profile/fitted-source/u1_hiscore_n.sv experiments/U1-universal/rtl/u1_hiscore_n.sv
# 1. gen_d2.py / prepare_quartus_d2.py for m32 as in README.md
python3 tools/verify_release_inputs.py --profile m32      # accepts exactly this one replaced file
# 2. compile and assemble the prepared project as in README.md, and check the rbf's SHA-256 (README.md, "fits")
# 3. only then:
git checkout -- experiments/U1-universal/rtl/u1_hiscore_n.sv
```

A separate checkout used only for m32 can keep the copy in place permanently.

Every other bitstream uses the file in `experiments/U1-universal/rtl/` as it is in this tree.
