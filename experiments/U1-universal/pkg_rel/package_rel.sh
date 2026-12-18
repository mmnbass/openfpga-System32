#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Assemble the release/s32-v1 package (Sega System 32 for Analogue Pocket, mmnbass.System32: one bitstream, GA2 + Spider-Man by instance
# file; pkg_rel = U1b's pkg with the release identity and the sound ROM slot id 7). Does NOT build, stage
# or deploy anything.
#   experiments/U1-universal/pkg_rel/package_rel.sh <ga2_d2.rbf> <outdir> [<a3 ga2_d2.rbf> [<fx ga2_d2.rbf>]]
# v0.3.0 (Michael 2026-12-05): when the templates' core.json declares two cores, the package is the two-bitstream core:
# <ga2_d2.rbf> = the std fit (bitstream.rbf_r, id 0), the third argument = the a3 fit (a3.rbf_r, id 1, required), and
# PKG_BITSTREAMS=std:0,a3:1 for the instance check and the validator.
# v0.4.0 (Michael 2026-12-17): when the templates declare three cores, the fourth argument = the fx fit (fx.rbf_r, id 2, required).
# <outdir> must not exist (nothing is ever overwritten or removed). Result:
#   <outdir>/stage/                        the SD-card tree (Cores/, Platforms/, Assets/)
#   <outdir>/mmnbass.System32_0.9.0-rc1.zip     the same tree, zipped
#   <outdir>/MANIFEST.sha256               sha256 of every file in stage/, the zip, and the input rbf
# As SpidPlay1 / GA2Play8 package_d2.sh: the .rbf is bit-reversed into bitstream.rbf_r, icon.bin and the platform image are drawn.
# Added for U1: the per-game instance files (committed, checked by u1_pkg.py check) and the per-game 64-byte configuration files
# (made by u1_pkg.py cfg from games/*.json, checked against games/cfg_files.sha256). No ROM data is ever included.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
RBF="${1:-}"; OUT="${2:-}"; RBF_A3="${3:-}"; RBF_FX="${4:-}"
[ -n "$RBF" ] && [ -n "$OUT" ] || { echo "usage: package_rel.sh <std ga2_d2.rbf> <outdir> [<a3 ga2_d2.rbf> [<fx ga2_d2.rbf>]]" >&2; exit 2; }
[ -f "$RBF" ] && [ -s "$RBF" ] || { echo "refusing: no bitstream: '$RBF' is not a non-empty file" >&2; exit 2; }
[ ! -e "$OUT" ] || { echo "refusing: outdir '$OUT' already exists (use a fresh directory)" >&2; exit 2; }
CORE=${PKG_CORE:-mmnbass.System32}; PLAT=${PKG_PLATFORM:-segas32}; TPL=${PKG_TEMPLATES:-$HERE}   # SN: package_sn.sh sets these (as release/s32-v1-diag / -ro did)
NCORES=$(python3 -I -c 'import json,sys; print(len(json.load(open(sys.argv[1]))["core"]["cores"]))' "$TPL/Cores/$CORE/core.json")
if [ "$NCORES" = 2 ] || [ "$NCORES" = 3 ]; then
  [ -f "$RBF_A3" ] && [ -s "$RBF_A3" ] || { echo "refusing: two-bitstream templates need the a3 rbf as the third argument" >&2; exit 2; }
  if [ "$NCORES" = 3 ]; then [ -f "$RBF_FX" ] && [ -s "$RBF_FX" ] || { echo "refusing: three-bitstream templates need the fx rbf as the fourth argument" >&2; exit 2; }
  else [ -z "$RBF_FX" ] || { echo "refusing: a fourth argument with two-bitstream templates" >&2; exit 2; }; fi
  # Codex V030-PUB r1 #6 / #7: the mapping is the templates' (u1_pkg.py / validate_pkg.py refuse a PKG_BITSTREAMS that differs), and
  # each rbf must be the profile its argument names: its provenance sidecar (tools/rbf_provenance.py) records the profile and the
  # rbf's sha256, checked before anything is staged
  # A bitstream you fitted yourself has no CI provenance: PKG_LOCAL_FITS=1 skips the sidecar check (you are responsible for the
  # order: std first, a3 third); the validator still refuses the two released fits given in swapped order (Codex V030-PUB r2 #14)
  [ "${PKG_LOCAL_FITS:-}" = 1 ] && echo "note: PKG_LOCAL_FITS=1: no provenance check; argument 1 must be the std fit, argument 3 the a3 fit" >&2
  [ "${PKG_LOCAL_FITS:-}" = 1 ] || for pr in "std:$RBF" "a3:$RBF_A3" ${RBF_FX:+"fx:$RBF_FX"}; do
    python3 -I - "${pr%%:*}" "${pr#*:}" <<'PY' || exit 2
import hashlib, json, sys
prof, rbf = sys.argv[1], sys.argv[2]
try:
    p = json.load(open(rbf + ".provenance.json"))
except (OSError, ValueError) as e:
    sys.exit(f"refusing: no readable provenance for the {prof} rbf ({rbf}.provenance.json): {e}")
if p.get("profile") != prof or p.get("rbf_sha256") != hashlib.sha256(open(rbf, "rb").read()).hexdigest():
    sys.exit(f"refusing: {rbf} is not the {prof} bitstream by its provenance (profile {p.get('profile')!r})")
PY
  done
else
  [ -z "$RBF_A3$RBF_FX" ] || { echo "refusing: a third argument with one-bitstream templates" >&2; exit 2; }
fi
VER=${PKG_VERSION:-$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["core"]["metadata"]["version"])' "$TPL/Cores/$CORE/core.json")}   # default: the version in core.json (as release/s32-v0.1)
python3 -B "$HERE/u1_pkg.py" check
mkdir -p "$OUT/stage"
cp -R "$TPL/Cores" "$TPL/Platforms" "$TPL/Assets" "$OUT/stage/"
[ "$CORE" = mmnbass.System32 ] && cp "$HERE/../../../LICENSE" "$OUT/stage/Cores/$CORE/LICENSE.txt"   # the GPL-3.0 text travels with the bitstream (release/s32-v0.1, R7)
python3 -B "$HERE/u1_pkg.py" cfg "$OUT/stage/Assets/$PLAT/common"
( cd "$OUT/stage/Assets/$PLAT/common" && python3 -B "$HERE/../u1_cfg.py" check-files "$HERE/../games/cfg_files.sha256" $(python3 -B "$HERE/u1_pkg.py" sets-not-fx .) )   # v0.4.0: games/ sets only (relative names: no spaces)
[ "$NCORES" = 3 ] && python3 -B "$HERE/u1_pkg.py" check-cfg-fx "$OUT/stage/Assets/$PLAT/common"
mkdir -p "$OUT/stage/Platforms/_images"
python3 -I "$HERE/make_images.py" "$OUT/stage/Cores/$CORE/icon.bin" "$OUT/stage/Platforms/_images/$PLAT.bin"
rev() { python3 -I - "$1" "$2" <<'PY'
import sys
from pathlib import Path
src, dst = Path(sys.argv[1]), Path(sys.argv[2])
table = bytes(int(f"{b:08b}"[::-1], 2) for b in range(256))
dst.write_bytes(src.read_bytes().translate(table))
PY
}
rev "$RBF" "$OUT/stage/Cores/$CORE/bitstream.rbf_r"
[ "$NCORES" -ge 2 ] && rev "$RBF_A3" "$OUT/stage/Cores/$CORE/a3.rbf_r"
[ "$NCORES" = 3 ] && rev "$RBF_FX" "$OUT/stage/Cores/$CORE/fx.rbf_r"
find "$OUT/stage" -name '.*' -print | grep . && { echo "unexpected dotfile in stage" >&2; exit 1; } || true
( cd "$OUT/stage" && zip -qrX "../${CORE}_${VER}.zip" . -x ".*" )
python3 -I - "$OUT" "$RBF" "${CORE}_${VER}.zip" "$RBF_A3" "$RBF_FX" <<'PY'
import hashlib, sys
from pathlib import Path
out, rbf, zipname = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
rbf_a3 = Path(sys.argv[4]) if len(sys.argv) > 4 and sys.argv[4] else None
rbf_fx = Path(sys.argv[5]) if len(sys.argv) > 5 and sys.argv[5] else None
h = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
lines = [f"{h(p)}  stage/{p.relative_to(out / 'stage')}" for p in sorted((out / "stage").rglob("*")) if p.is_file()]
lines.append(f"{h(out / zipname)}  {zipname}")
lines.append(f"{h(rbf)}  INPUT {rbf.name} (not part of the package)")
if rbf_a3: lines.append(f"{h(rbf_a3)}  INPUT a3 {rbf_a3.name} (not part of the package)")
if rbf_fx: lines.append(f"{h(rbf_fx)}  INPUT fx {rbf_fx.name} (not part of the package)")
(out / "MANIFEST.sha256").write_text("\n".join(lines) + "\n")
PY
python3 -B "$HERE/validate_pkg.py" "$OUT/stage" --rbf "$RBF" ${RBF_A3:+--rbf-a3 "$RBF_A3"} ${RBF_FX:+--rbf-fx "$RBF_FX"} ${S32_UPSTREAM:+--upstream "$S32_UPSTREAM"} || {
  rm -f "$OUT/${CORE}_${VER}.zip"; echo "validation failed: no zip left in $OUT" >&2; exit 1; }   # Codex V030-PUB r2 #15
echo "built $OUT/${CORE}_${VER}.zip"; cat "$OUT/MANIFEST.sha256"
