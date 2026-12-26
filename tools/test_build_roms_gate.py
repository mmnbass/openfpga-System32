#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Checks of build_roms.py's gate on the sets not yet validated: the regional versions (GATED_CLONES / VALIDATED_CLONES) and the
games deferred to a later release (GATED_GAMES: Jurassic Park).

    python3 -I tools/test_build_roms_gate.py

On synthetic data only (random part contents under the table's CRC32 keys, the SHA-256 checks of the sets involved neutralised): a
complete regional version not yet validated is named and nothing is written for it, its parent is built as usual (unless the parent
is a gated game too); a complete gated game is named as not yet validated and nothing is written for it; once validated (here only in
this test) each is built. No ROM data in this file.
"""
import contextlib
import importlib.util
import io
import os
import random
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("build_roms", os.path.join(HERE, "build_roms.py"))
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)

fails = []


def check(cond, what):
    print(("PASS " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


PARENT = {"jparkj": "jpark", "jparkja": "jpark", "jparkjc": "jpark", "radmu": "radm", "radru": "radr", "radrj": "radr",
          "slipstrmh": "slipstrm", "arabfgtu": "arabfgt", "arabfgtj": "arabfgt", "orunnersu": "orunners", "orunnersj": "orunners"}

# the regional versions validated in this release (each: in VALIDATED_CLONES, its own image SHA-256 pinned, no longer "untested")
VALID = {"orunnersu", "orunnersj", "jparkj", "slipstrmh", "arabfgtu", "jparkja", "arabfgtj", "jparkjc", "radmu", "radru", "radrj"}
# 1. the gate's tables: every regional version is in GATED_CLONES; the untested ones are exactly those not validated
check(set(b.GATED_CLONES) == set(PARENT) and {n for n, g in b.GAMES.items() if g.get("untested")} == set(PARENT) - VALID,
      "GATED_CLONES == the regional versions; untested == those not validated")
check(b.VALIDATED_CLONES == VALID, f"VALIDATED_CLONES == {sorted(VALID)}")
check(all(isinstance(b.GAMES[c]["images"]["main"][2], str) and len(b.GAMES[c]["images"]["main"][2]) == 64 for c in VALID),
      "each validated regional version pins its program image SHA-256")
check(all(isinstance(img[2], str) and len(img[2]) == 64 for c in VALID for img in b.GAMES[c]["images"].values()),
      "each validated regional version pins the SHA-256 of EVERY image it writes (own sound program included, e.g. jparkjc)")
# the games deferred to a later release: none in this release (Jurassic Park, the parent set, is validated; its regional versions
# are gated clones)
DEFERRED = ()
check(tuple(b.GATED_GAMES) == DEFERRED and not b.GAMES["jpark"].get("untested") and b.validated("jpark"),
      "GATED_GAMES is empty; jpark is a set with tested images and is written")
check(all(b.validated(n) for n in b.GAMES if (n not in PARENT or n in VALID) and n not in DEFERRED)
      and not any(b.validated(n) for n in [c for c in PARENT if c not in VALID] + list(DEFERRED)), "validated(): every other set")


def run(game_ids, args=(), drop=()):
    """build_roms.main() on synthetic parts of the given sets (their SHA-256 neutralised); returns (rc, log, files written)."""
    rnd = random.Random(sum(map(ord, "".join(game_ids))))
    found = {}
    for gid in game_ids:
        for crc, (name, size) in b.GAMES[gid]["parts"].items():
            found.setdefault(crc, (rnd.randbytes(size), f"synthetic:{name}"))
    for crc in drop:
        found.pop(crc, None)
    saved = {gid: {k: v for k, v in b.GAMES[gid]["images"].items()} for gid in b.GAMES}
    for gid in b.GAMES:
        b.GAMES[gid]["images"] = {k: (st, sz, None) for k, (st, sz, _) in b.GAMES[gid]["images"].items()}
    scan = b.scan
    b.scan = lambda sources: found
    try:
        with tempfile.TemporaryDirectory() as out:
            log = io.StringIO()
            with contextlib.redirect_stdout(log):
                rc = b.main(["--out", out, "synthetic", *args])
            return rc, log.getvalue(), sorted(os.listdir(out))
    finally:
        b.scan = scan
        for gid, imgs in saved.items():
            b.GAMES[gid]["images"] = imgs


def files(gid):
    return [f"{gid}_{k}.bin" for k in b.ORDER]


def game_note(gid):
    g = b.GAMES[gid]
    return (f"{g['title']}: all {len(g['parts'])} parts found, but this game is not yet validated in this release: nothing written "
            f"for it (MAME set {g['sets']}); it is coming in a later release")


for gid in DEFERRED:
    title, note = b.GAMES[gid]["title"], game_note(gid)
    # 5. the gated game complete alone: named as not yet validated, nothing written, exit status 1
    rc, log, out = run([gid])
    check(rc == 1 and note in log and out == [] and f"{title}: written" not in log and "No game built" not in log,
          f"{gid}: complete alone -> refused as not yet validated, nothing written, exit status 1")
    rc, log, out = run([gid], ["--game", gid])
    check(rc == 1 and note in log and out == [], f"{gid}: --game {gid} -> refused, nothing written, exit status 1")
    # 6. next to another complete set: that set is built (exit status 0), the gated game refused, nothing of it written
    rc, log, out = run([gid, "radm"])
    check(rc == 0 and note in log and not any(f.startswith(gid + "_") for f in out) and all(f in out for f in files("radm")),
          f"{gid}: complete next to radm -> radm built, {gid} refused, nothing of it written")
    # 7. validated (in this test only): built as usual
    b.VALIDATED_CLONES.add(gid)
    try:
        rc, log, out = run([gid])
    finally:
        b.VALIDATED_CLONES.discard(gid)
    check(rc == 0 and f"{title}: written and verified" in log and all(f in out for f in files(gid)) and note not in log,
          f"{gid}: validated (test only) -> built")

for clone in sorted(VALID):
    parent, title = PARENT[clone], b.GAMES[clone]["title"]
    # validated: built with its parent and alone (--game), verified against its pinned images, no refusal note
    rc, log, out = run([clone, parent])
    check(rc == 0 and f"{title}: written and verified" in log and all(f in out for f in files(clone) + files(parent))
          and "not yet validated" not in log, f"{clone}: validated -> built next to {parent}")
    rc, log, out = run([clone, parent], ["--game", clone])
    check(rc == 0 and f"{title}: written and verified" in log and all(f in out for f in files(clone)), f"{clone}: --game {clone} -> built")

for clone, parent in PARENT.items():
    if clone in VALID:
        continue
    title = b.GAMES[clone]["title"]
    note = f"{title}: all {len(b.GAMES[clone]['parts'])} parts found, but this regional version is not yet validated in this release: nothing written for it"
    # 2. complete, with its parent: the parent (and any other complete set) is built, the clone named and nothing of it written;
    # a gated parent (Jurassic Park) is refused too, so nothing at all is written (exit status 1)
    rc, log, out = run([clone, parent])
    if parent in DEFERRED:
        check(rc == 1 and note in log and game_note(parent) in log and out == [] and f"{title}: written" not in log,
              f"{clone}: complete, not validated -> refused; its parent {parent} (gated game) refused too, nothing written")
    else:
        check(rc == 0 and note in log and not any(f.startswith(clone + "_") for f in out) and all(f in out for f in files(parent))
              and f"{title}: written" not in log, f"{clone}: complete, not validated -> refused, {parent} built")
    # 3. the clone alone (--game): refused, nothing written, a failure exit status
    rc, log, out = run([clone, parent], ["--game", clone])
    check(rc == 1 and note in log and out == [], f"{clone}: --game {clone} -> refused, nothing written, exit status 1")
    # 4. validated (in this test only): built from the set definition, with the untested note
    b.VALIDATED_CLONES.add(clone)
    try:
        rc, log, out = run([clone, parent])
    finally:
        b.VALIDATED_CLONES.discard(clone)
    check(rc == 0 and f"{title}: written and verified" in log and f"note: {clone} is built from the MAME set definition" in log
          and all(f in out for f in files(clone)) and note not in log,
          f"{clone}: validated (test only) -> built")


# 9. a set every one of whose given parts belongs to a set built from the same files (jparkjc's zip holds jparkj's program EPROM, the
#    same program): information, exit status 0; a genuinely incomplete set still exits 1 (coordinator 2026-12-25)
JC, JJ = b.GAMES["jparkjc"]["title"], b.GAMES["jparkj"]["title"]
rc, log, out = run(["jparkjc"])
check(rc == 0 and f"{JC}: written and verified" in log and all(f in out for f in files("jparkjc")) and "NOT built" not in log
      and f"note: {JJ} (MAME set" in log and not any(f.startswith("jparkj_") for f in out),
      "jparkjc complete alone -> built, exit status 0; jparkj (only parts of jparkjc given) named as information, not NOT built")
rc, log, out = run(["jparkjc"], drop=[0xFA710CA6])
check(rc == 1 and f"{JC}: NOT built" in log and f"{JJ}: NOT built" in log and out == [] and "note: " not in log,
      "jparkjc missing a part it shares with jpark (mpr-16398) -> jparkjc and jparkj NOT built, nothing written, exit status 1")
rc, log, out = run(["jparkjc"], drop=[0x955855EB])
check(rc == 1 and f"{JJ}: NOT built" in log and out == [] and "note: " not in log,
      "jparkjc without its own sound program (nothing built) -> jparkj NOT built, not a note, nothing written, exit status 1")
rc, log, out = run(["jparkjc"], ["--game", "jparkj"])
check(rc == 1 and f"{JJ}: NOT built" in log and out == [],
      "--game jparkj with only jparkjc's parts -> jparkj NOT built (a requested set), exit status 1")
rc, log, out = run(["jparkjc", "radm"], drop=[0xFA710CA6])
check(rc == 1 and f"{JC}: NOT built" in log and all(f in out for f in files("radm")) and f"note: {JJ}" not in log,
      "jparkjc incomplete next to a complete radm -> radm built, jparkjc NOT built, exit status 1")

print(("ALL PASS" if not fails else f"{len(fails)} FAILED") + f" ({len(fails)} failures)")
sys.exit(1 if fails else 0)
