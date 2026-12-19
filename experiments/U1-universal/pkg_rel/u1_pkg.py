#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""release/s32-v1 package (pkg_rel; copy of U1b's pkg with the release identity and the sound ROM slot): the per-game files of the one System32 core, made from experiments/U1-universal/games/<set>.json.
No ROM data: an instance JSON names files the user supplies; a configuration file holds the descriptor, input profile and checksums.

  u1_pkg.py write      writes pkg/Assets/s32univ/mmnbass.S32Univ/<set>.json for every game (the committed instance files)
  u1_pkg.py check      the committed instance files equal what `write` would produce, and there is one per game, nothing else
  u1_pkg.py cfg <dir>  writes <dir>/<set>_u1cfg.bin for every game (u1_cfg.make; package_rel.sh stages them in Assets/s32univ/common)
  u1_pkg.py check      also: one file per VARIANTS entry (the parent's instance with the program image replaced), its title and
                       file name equal to build_roms.py's GAMES[parent]["variants"]
  u1_pkg.py check-cfg-fx <dir>  v0.4.0: the fx sets' files in <dir> = u1_cfg.make(games_fx/<set>.json), sha256 = cfg_files_fx.sha256

Instance JSON (Analogue "instance json", fetched 2026-11-14; the pattern of a released multi-game core, TheDiscordian/openfpga-pacman:
data slot 0 "Game" with parameters 0x113 and extension json, ROM slots without filenames, instance files in the core folder,
data_path ""): magic APF_VER_1, data_path "" (the named files are found as each data slot would find them: data.json's ROM,
EEPROM and configuration slots are not core-specific, so Assets/s32univ/common), core_select {id <the set's bitstream>, select true} (explicit selection for EVERY bitstream, including 0: Michael 2026-12-05,
after RC4's in-menu black screen with {0, false}; docs/v0.3.0-rc4-switching-investigation.md),
data_slots = ids 1, 2, 3, 7 (<set>_main.bin, <set>_tiles.bin, <set>_sprites.bin, <set>_sound.bin), 6 (<set>_u1cfg.bin) and, where the game has one,
4 (its default-EEPROM file); no memory_writes. The save (slot 10) is never named here: APF names it after slot 0's file."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
U1 = HERE.parent
sys.path.insert(0, str(U1))
import u1_cfg  # noqa: E402

import os
PLATFORM, CORE = os.environ.get("PKG_PLATFORM", "segas32"), os.environ.get("PKG_CORE", "mmnbass.System32")   # SN: overridable (package_sn.sh)
INST_DIR = Path(os.environ.get("PKG_TEMPLATES", HERE)) / "Assets" / PLATFORM / CORE
EEPROM_DEFAULT = {"spidman": "spidman_eeprom.bin", "spidmanu": "spidmanu_eeprom.bin", "spidmanj": "spidmanj_eeprom.bin",          # SpidPlay1's optional factory-default image; GA2 has none
                  "alien3": "alien3_eeprom.bin", "alien3u": "alien3u_eeprom.bin", "alien3j": "alien3j_eeprom.bin"}   # A3: MAME's factory EEPROM (build_roms.py, from the user's set)


def rom_files(s):
    return {1: f"{s}_main.bin", 2: f"{s}_tiles.bin", 3: f"{s}_sprites.bin", 7: f"{s}_sound.bin"}   # rel: + the sound ROM (slot id 7)


def cfg_name(s):
    return f"{s}_u1cfg.bin"


# v0.4.0 (Michael 2026-12-17): the sets of the fx bitstream (core "fx", fx.rbf_r), each accepted on hardware with this bitstream.
# Their game files are experiments/U1-universal/games_fx/<set>.json (the fx profile's; never games/). games_fx also holds holo
# (Holosseum), which the fx RTL's compiled scope includes but which is NOT released (no hardware acceptance): it is not listed here.
FX_SETS = ("svf", "svfo", "svs", "jleague", "jleagueo", "darkedge", "darkedgej", "brival", "brivalj", "dbzvrvs")
FX_CFG_MANIFEST = HERE / "cfg_files_fx.sha256"   # the fx sets' configuration-file identity (games/cfg_files.sha256 holds the others)
CORE_PROFILE = {"std": "std", "alien3": "a3", "fx": "fx"}   # core.json core name -> build profile


def profile(s):   # the System 32 build profile a set runs on: a3 (Alien3), fx (FX_SETS) or std (every other set)
    return "a3" if s.startswith("alien3") else "fx" if s in FX_SETS else "std"


def release_mapping():
    """{profile: bitstream id} declared by the templates' core.json (Codex V030-PUB r1 #7: the ONE source of the mapping): several cores =
    each core's profile (CORE_PROFILE: std, alien3 -> a3, fx) -> its id; one core = None (every set id 0). PKG_BITSTREAMS, if set, must
    repeat exactly this mapping (it can never change it)."""
    cj = Path(os.environ.get("PKG_TEMPLATES", HERE)) / "Cores" / os.environ.get("PKG_CORE", "mmnbass.System32") / "core.json"
    cores = json.loads(cj.read_text())["core"]["cores"]
    m = None if len(cores) == 1 else {CORE_PROFILE[c["name"]]: c["id"] for c in cores}
    env = os.environ.get("PKG_BITSTREAMS", "")
    if env and (m is None or dict((k, int(i)) for k, i in (x.split(":") for x in env.split(","))) != m):
        sys.exit(f"refusing: PKG_BITSTREAMS={env!r} disagrees with the templates' core.json ({m})")
    return m


def bitstream_id(s):
    """The id of the bitstream that runs set s, from the templates' core.json (release_mapping); one bitstream = id 0."""
    m = release_mapping()
    return 0 if m is None else m[profile(s)]


def instance(s):
    slots = [{"id": i, "filename": f} for i, f in rom_files(s).items()]
    if s in EEPROM_DEFAULT:
        slots.append({"id": 4, "filename": EEPROM_DEFAULT[s]})
    slots.append({"id": 6, "filename": cfg_name(s)})
    return {"instance": {"magic": "APF_VER_1", "data_path": "", "core_select": {"id": bitstream_id(s), "select": True}, "data_slots": slots}}


def text(s):
    return json.dumps(instance(s), indent=2) + "\n"


def fx_released():   # FX_SETS while the templates declare the fx core; none otherwise
    m = release_mapping()
    return list(FX_SETS) if m and "fx" in m else []


def game_file(s):   # the game file of set s (games/ or, for an fx set, games_fx/)
    return U1 / ("games_fx" if s in FX_SETS else "games") / f"{s}.json"


def sets():
    return [p.stem for p in u1_cfg.games()] + fx_released()


def inst_name(s):   # the instance file of set s: its full title (u1_cfg.instance_stem)
    return u1_cfg.instance_stem(json.loads(game_file(s).read_text())) + ".json"


# v0.4.1 (Michael 2026-12-19): menu entries that are variants of a set, not sets. A variant's instance file is its parent's with the
# program image (slot 1) replaced by build_roms.py's variant image <parent>_<kind>.bin; tiles, sprites, sound, configuration file and
# bitstream are the parent's. Saves are per instance file (APF names the save after slot 0's file), so a variant never shares its
# parent's save. SegaSonic English restoration: RECONSTRUCTIONS from rev. C's unused English graphics (build_roms.py), menu names
# Michael's (2026-12-19).
VARIANTS = {   # entry -> (parent set, menu title = instance file stem, build_roms.py variant kind)
    "sonic_en": ("sonic", "SegaSonic the Hedgehog (English Restoration)", "en_main"),
    "sonic_enr": ("sonic", "SegaSonic the Hedgehog (English Restoration, SatAM Robotnik)", "enr_main"),
}


def variant_name(v):
    return VARIANTS[v][1] + ".json"


def variant_instance(v):
    parent, _, kind = VARIANTS[v]
    d = instance(parent)
    d["instance"]["data_slots"] = [({"id": 1, "filename": f"{parent}_{kind}.bin"} if x["id"] == 1 else x) for x in d["instance"]["data_slots"]]
    return d


def variant_text(v):
    return json.dumps(variant_instance(v), indent=2) + "\n"


def variants():   # the entries whose parent is released in these templates
    return [v for v, (parent, _, _) in VARIANTS.items() if parent in sets()]


def builder_variants():   # build_roms.py's variant table (the one source of titles and image names), {parent: {kind: title}}
    import importlib.util
    spec = importlib.util.spec_from_file_location("build_roms", U1.parent.parent / "tools" / "build_roms.py")
    b = importlib.util.module_from_spec(spec); spec.loader.exec_module(b)
    return {g: {k: t for k, (t, _, _) in d.get("variants", {}).items()} for g, d in b.GAMES.items()}


def main(a):
    if a and a[0] == "write":
        INST_DIR.mkdir(parents=True, exist_ok=True)
        for s in sets():
            (INST_DIR / inst_name(s)).write_text(text(s)); print(f"wrote {INST_DIR / inst_name(s)}")
        for v in variants():
            (INST_DIR / variant_name(v)).write_text(variant_text(v)); print(f"wrote {INST_DIR / variant_name(v)}")
        return 0
    if a and a[0] == "check":
        bad = 0
        have = sorted(p.name for p in INST_DIR.iterdir()) if INST_DIR.is_dir() else []
        want = sorted([inst_name(s) for s in sets()] + [variant_name(v) for v in variants()])
        if have != want:
            bad += 1; print(f"FAIL instance files {have} != {want}")
        for s in sets():
            p = INST_DIR / inst_name(s)
            ok = p.is_file() and p.read_text() == text(s); bad += not ok
            print(f"{'ok  ' if ok else 'FAIL'} {p.relative_to(INST_DIR.parents[2])} == generated")
        keys = [(VARIANTS[v][0], VARIANTS[v][2]) for v in VARIANTS]   # each entry its own program image (R4V relies on it)
        if len(keys) != len(set(keys)) or any(k[1] in ("main", "tiles", "sprites", "sound") for k in keys):
            bad += 1; print(f"FAIL VARIANTS entries do not each name their own program image: {keys}")
        bv = builder_variants()
        if {(VARIANTS[v][0], VARIANTS[v][2]): VARIANTS[v][1] for v in VARIANTS} != {(g, k): t for g, d in bv.items() for k, t in d.items()}:
            bad += 1; print(f"FAIL VARIANTS {VARIANTS} != build_roms.py's variant titles {bv}")
        for v in variants():
            p = INST_DIR / variant_name(v)
            ok = p.is_file() and p.read_text() == variant_text(v); bad += not ok
            print(f"{'ok  ' if ok else 'FAIL'} {p.relative_to(INST_DIR.parents[2])} == generated (variant of {VARIANTS[v][0]})")
        print("U1 PKG CHECK", "PASS" if not bad else f"FAIL ({bad})"); return 1 if bad else 0
    if len(a) == 2 and a[0] == "cfg":
        d = Path(a[1]); d.mkdir(parents=True, exist_ok=True)
        for s in sets():
            (d / cfg_name(s)).write_bytes(u1_cfg.make(json.loads(game_file(s).read_text())))
        print(f"{len(sets())} configuration files -> {d}"); return 0
    if len(a) == 2 and a[0] == "sets-not-fx":   # package_rel.sh: the configuration files u1_cfg.py check-files covers (games/ only)
        print("\n".join(str(Path(a[1]) / cfg_name(p.stem)) for p in u1_cfg.games())); return 0
    if len(a) == 2 and a[0] == "check-cfg-fx":   # v0.4.0: every released fx set's file in <dir> = u1_cfg.make(games_fx/<set>.json) = the manifest's sha256
        import hashlib
        want = dict(reversed(ln.split()) for ln in FX_CFG_MANIFEST.read_text().splitlines() if ln.strip())
        bad = 0 if sorted(want) == sorted(f"{s}.cfg" for s in FX_SETS) else 1
        if bad: print(f"FAIL {FX_CFG_MANIFEST.name} names {sorted(want)}, not the fx sets")
        for s in fx_released():
            made = u1_cfg.make(json.loads(game_file(s).read_text())); f = Path(a[1]) / cfg_name(s)
            ok = f.is_file() and f.read_bytes() == made and hashlib.sha256(made).hexdigest() == want.get(f"{s}.cfg"); bad += not ok
            print(f"{'ok  ' if ok else 'FAIL'} {cfg_name(s)} == made == {FX_CFG_MANIFEST.name}")
        print("FX CFG CHECK", "PASS" if not bad else f"FAIL ({bad})"); return 1 if bad else 0
    print(__doc__); return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
