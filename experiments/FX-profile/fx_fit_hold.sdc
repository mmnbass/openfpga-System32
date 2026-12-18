# ---- xfit, profile fx only: fitter-only hold target into v2_muldiv's DSP-packed operand registers -----------------------------
# Appended to the core SDC by experiments/D2-pocket-top/pocket/prepare_quartus_d2.py for --config rel --rel-profile fx ONLY, after the
# univ fragment (A12); every other configuration and profile keeps its SDC byte for byte (this file is experiments/FX-profile/fx_fit_hold.sdc).
# ASSUMPTION: A13 0.250 ns minimum delay (fitter only) from clk_sys into v2_muldiv's operand registers ma / mb. The fitter packs
# ma / mb (and their duplicates) into the DSP input registers (AX / AY / BX / BY); the DSP clock tap arrives about 0.52-0.54 ns after
# the launching LAB flip-flop (opa / opb, 0 logic levels), so the hold margin is a placement accident: F1 -0.013 ns
# (docs/v2-f1-hold-investigation.md), U12 fx seed 2 +0.028 ns, U13 fx seed 3 -0.062 ns at fast 0 C (run 48008240364), and the fitter's
# hold fixing added NO delay on these paths (fit report "Estimated Delay Added for Hold Timing Details") despite A9's +0.050 ns: its
# estimate and sign-off differ by more than 0.11 ns here. A13 makes the fitter's target 0.250 ns above the hold requirement on exactly
# these endpoints, so the router adds the route delay. Setup on them: not measured per path; bounded below by the worst clk_sys setup
# slack of the A13 fits (+2.446 ns, run 48017402696 seed 2, slow 85 C), and no opa / opb -> ma / mb path is among the worst setup paths
# (LIB-A13 r1 #1). Mechanism (LIB-A13 r1 #4): unlike A9 / A12 (additive hold UNCERTAINTY on a clock transfer), A13 is a set_min_delay
# EXCEPTION that replaces the 0 ns hold relationship on these endpoints; no other exception (multicycle, false path, min / max delay) in
# the core SDC touches v2_muldiv, so it overrides nothing, and A9 still adds to it. Fitter-only: quartus_map and quartus_sta evaluate
# nothing in this block; sign-off hold is unchanged and decides. A tool-side target, not board or silicon data. The endpoints must
# resolve in the fitter (d2_require errors otherwise), so the block can never be a silent no-op; its message is in fit.log, and the xfit
# job's a13_check.py compares its post-packing count with the fit report's packed ma / mb copies (LIB-A13 r1 #5).
if {$::TimeQuestInfo(nameofexecutable) eq "quartus_fit"} {
    set fx_md_dst [get_registers -nowarn {*|s32_v60_fx:v60|v2_core_fx:core|v2_muldiv:md|ma[*] *|s32_v60_fx:v60|v2_core_fx:core|v2_muldiv:md|mb[*]}]
    d2_require [expr {[get_collection_size $sys_clk] == 1 && [get_collection_size $fx_md_dst] > 0}] "clk_sys and the fx v2_muldiv operand registers ma / mb (FX A13)"
    set_min_delay -from $sys_clk -to $fx_md_dst 0.250
    post_message -type info "FX: fitter hold target 0.250 ns min delay clk_sys -> v2_muldiv ma / mb ([get_collection_size $fx_md_dst] registers) (A13)"
}
