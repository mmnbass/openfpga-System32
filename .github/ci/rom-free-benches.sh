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
#              bench reports the skeleton's known flag differences instead of hiding them (experiments/V2-datapath-floor/README.md:
#              result 0, first_set 0, carry 71, overflow 310 of 15,413 checks) and so exits non-zero by design; CI passes it only
#              when the divergence counts equal that recorded baseline exactly (any new difference, or a fixed one, fails)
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
v2_units_baseline() {
  local out
  out=$(bash experiments/V2-datapath-floor/sim/run_units.sh 2>&1) || true
  printf '%s\n' "$out" | tail -4
  grep -qxF 'SHA< divergences vs upstream: result 0, carry 71 (of which count > width: 71), overflow 310 (count == width: 4, other: 306)' <<<"$out" \
    && grep -qxF 'first_set divergences: 0' <<<"$out" \
    && grep -qxF 'V2 UNITS DIFF: 381 of 15413 checks differ from the reference' <<<"$out"
}
bench v2-units v2_units_baseline
bench v2-smoke bash experiments/V2-datapath-floor/sim/run_smoke.sh
bench m1-refs bash experiments/M1-functional/run_refs.sh "$SEEDS"
bench build-roms python3 -I tools/test_build_roms_variants.py
printf '%s\n' "${summary[@]}"
if [ "$fail" -eq 0 ]; then echo "ROM-FREE BENCHES PASS"; else echo "ROM-FREE BENCHES FAIL"; fi
exit "$fail"
