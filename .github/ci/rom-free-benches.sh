#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
#
# ROM-free benches: Verilator simulations and tool self-tests that need no ROM, BIOS, game image, save, trace or other game-derived
# data. Every input is source in this repository or the pinned upstream submodule (references/s32). Prints one line per bench and
# a summary; exit status 0 only if every bench passes.
#
#   .github/ci/rom-free-benches.sh [m1-seeds]      (default 20; the local M1.0 milestone used 100)
#
# Benches:
#   v2-units   shifter SHA-left result / carry / overflow and the bit-field first-set search against upstream's V60 semantics. This
#              bench reports the skeleton's known flag differences instead of hiding them (result 0, first_set 0, carry 74,
#              overflow 320 of 15,413 checks) and so exits non-zero by design; CI passes it only when the stimulus line and the
#              divergence counts equal that recorded baseline exactly (any new difference, or a fixed one, fails) AND the bench
#              exits with status 1, its own verdict for "differences reported" (any other status, e.g. a failure after the counts
#              were printed, fails). The random cases use the bench's own xorshift32 from a fixed seed, so every Verilator
#              version draws the same values (the earlier $random baseline, carry 71 / overflow 310, held only for the Verilator
#              that recorded it: 5.020 drew other values). The baseline is the prediction of the simulator-free model
#              experiments/V2-datapath-floor/sim/v2_units_model.py, checked equal to Verilator 5.020 and 5.050 output.
#   v2-units-wrapper  self-check of the v2-units wrapper on two stub commands: the baseline verdict with exit 1 passes; the same
#              verdict followed by an unexpected failure (exit 2) does not
#   v2-units-model  the simulator-free model's prediction equals the v2-units baseline
#   v2-smoke   V2 datapath connectivity smoke test, three variants, synthetic microprogram
#   m1-refs    upstream s32_v60 RTL against the Python V60 reference (ref/v60_ref.py): random programs from upstream's own generator
#              and the deterministic directed programs
#   build-roms tools/test_build_roms_variants.py without a ROM set (table checks and refusals on synthetic data)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
SEEDS="${1:-20}"
case "$SEEDS" in ''|*[!0-9]*) echo "m1-seeds must be a number"; exit 2 ;; esac
cd "$ROOT"
verilator --version
python3 --version
fail=0
summary=()
bench() {   # bench <name> <command...>
  local name="$1" t0 t1 rc
  shift
  echo "::group::$name"
  t0=$(date +%s)
  set +e
  "$@"
  rc=$?
  set -e
  t1=$(date +%s)
  echo "::endgroup::"
  if [ "$rc" -eq 0 ]; then
    summary+=("PASS $name ($((t1 - t0)) s)")
  else
    summary+=("FAIL $name (exit $rc, $((t1 - t0)) s)")
    fail=1
  fi
}
# shellcheck disable=SC2329   # invoked through bench below
v2_units_baseline() {   # v2_units_baseline [command...]   (default: the real bench)
  local out rc
  [ "$#" -gt 0 ] || set -- bash experiments/V2-datapath-floor/sim/run_units.sh
  if out=$("$@" 2>&1); then rc=0; else rc=$?; fi   # shell options untouched: the caller's bench records the verdict
  printf '%s\n' "$out" | tail -5
  echo "v2-units exit status $rc (baseline: 1)"
  [ "$rc" -eq 1 ] \
    && grep -qxF 'stimulus: xorshift32 seed 2545f491, 17000 draws, checksum fa25637e' <<<"$out" \
    && grep -qxF 'SHA< divergences vs upstream: result 0, carry 74 (of which count > width: 74), overflow 320 (count == width: 3, other: 317)' <<<"$out" \
    && grep -qxF 'first_set divergences: 0' <<<"$out" \
    && grep -qxF 'V2 UNITS DIFF: 394 of 15413 checks differ from the reference' <<<"$out"
}
# shellcheck disable=SC2329   # invoked through bench below
v2_units_wrapper_selfcheck() {
  local v='stimulus: xorshift32 seed 2545f491, 17000 draws, checksum fa25637e
SHA< divergences vs upstream: result 0, carry 74 (of which count > width: 74), overflow 320 (count == width: 3, other: 317)
first_set divergences: 0
V2 UNITS DIFF: 394 of 15413 checks differ from the reference'
  v2_units_baseline bash -c 'printf "%s\n" "$1"; exit 1' _ "$v" || { echo "control (verdict, exit 1) was rejected"; return 1; }
  if v2_units_baseline bash -c 'printf "%s\n" "$1"; exit 2' _ "$v"; then echo "verdict followed by exit 2 was accepted"; return 1; fi
  echo "wrapper self-check: control accepted, verdict + exit 2 rejected"
}
# shellcheck disable=SC2329   # invoked through bench below
v2_units_model_agrees() {   # the simulator-free model must predict exactly the baseline the v2-units bench is held to
  local m v
  m=$(python3 -I experiments/V2-datapath-floor/sim/v2_units_model.py)
  printf '%s\n' "$m"
  v2_units_baseline bash -c 'printf "%s\n" "$1"; exit 1' _ "$m"
}
bench v2-units-wrapper v2_units_wrapper_selfcheck
bench v2-units v2_units_baseline
bench v2-units-model v2_units_model_agrees
bench v2-smoke bash experiments/V2-datapath-floor/sim/run_smoke.sh
bench m1-refs bash experiments/M1-functional/run_refs.sh "$SEEDS"
bench build-roms python3 -I tools/test_build_roms_variants.py
printf '%s\n' "${summary[@]}"
if [ "$fail" -eq 0 ]; then echo "ROM-FREE BENCHES PASS"; else echo "ROM-FREE BENCHES FAIL"; fi
exit "$fail"
