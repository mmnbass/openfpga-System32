#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# System 32 release profile: prepare the Quartus project exactly as the release README of the source tree describes, then require
# tools/verify_release_inputs.py to print RELEASE INPUTS IDENTICAL (the released build's configuration reference) before Quartus.
#
#   s32-rel-prepare.sh <rel-profile> <microcode-pin>      e.g.  std experiments/D2-pocket-top/reference/microcode_pin_rel_public.json
#
# Environment (from quartus-repro.yml): SRC (source root), PROJECT_DIR (relative to SRC, e.g. build/D2REL/seed3), SEED, REPORTS.
set -euo pipefail
PROFILE="$1"; PIN="$2"
TEMPLATE_URL=https://github.com/open-fpga/core-template.git
TEMPLATE_REV=da3a021b1eaf742604d86d8dc9b33a6666263e6a          # Analogue core template v1.3.0, as in the release README
cd "$SRC"
B="$(dirname "$PROJECT_DIR")"
[ "$(basename "$PROJECT_DIR")" = "seed$SEED" ] || { echo "project directory must be <build dir>/seed$SEED"; exit 1; }
mkdir -p "$B"
git clone -q "$TEMPLATE_URL" "$B/template"
git -C "$B/template" checkout -q "$TEMPLATE_REV"
[ "$(git -C "$B/template" rev-parse HEAD)" = "$TEMPLATE_REV" ]
echo "template $TEMPLATE_REV" | tee "$REPORTS/template_rev.txt"
T="$PWD/$B/template/src/fpga"
python3 -B experiments/D2-pocket-top/gen_d2.py "$B/gen" --template "$T" --config rel --rel-profile "$PROFILE" > "$REPORTS/gen.log" 2>&1
python3 -B experiments/D2-pocket-top/pocket/prepare_quartus_d2.py "$B/gen" "$PROJECT_DIR" --template "$T" --seed "$SEED" \
    --microcode-pin "$PIN" > "$REPORTS/prepare.log" 2>&1
set +e
python3 -B tools/verify_release_inputs.py --profile "$PROFILE" --project "$PROJECT_DIR" > "$REPORTS/verify_release_inputs.txt" 2>&1
rc=$?
set -e
tail -3 "$REPORTS/verify_release_inputs.txt"
[ $rc -eq 0 ] && grep -qx "RELEASE INPUTS IDENTICAL" "$REPORTS/verify_release_inputs.txt"
# Files Quartus must not change (the workflow re-checks them after the assembler): the build-ID memory file the template ships
# with fixed values (no build time). (The QSF is compared before / after by the workflow itself, informationally: Quartus may
# update its version lines.) The template's PRE_FLOW_SCRIPT_FILE (apf/build_id_gen.tcl) would rewrite it
# with the current date, but only a `quartus_sh --flow` compile runs pre-flow scripts; the separate quartus_map / fit / sta / asm
# calls used here and by the released build do not. A changed hash here means that assumption no longer holds.
( cd "$PROJECT_DIR" && sha256sum apf/build_id.mif ) > "$REPORTS/pinned_project_files.sha256"
