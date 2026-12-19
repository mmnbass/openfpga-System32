#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate the release/s32-v1 package tree (mmnbass.System32 / segas32: ONE bitstream, the game chosen by an APF instance file; <out>/stage
from package_rel.sh). U1b's validator (experiments/U1-universal/pkg) with the release identity, the sound ROM slot id 7 and the release top.
  validate_pkg.py <pkgdir> [--rbf <input.rbf>]   exit 0 = every check passed, 1 = at least one failed
  validate_pkg.py --selftest <fresh-workdir>     package a clearly FAKE placeholder .rbf, validate it, then run the negative controls
                                                 (tampered copies; each must FAIL with its expected message)

What it can establish: the package is internally consistent with the RTL that is fitted (slot ids, bridge windows, sizes and the
datatable position parsed from experiments/U1-universal/rtl/derived/d2_core_top_rel.sv) and with Analogue's documented data.json /
instance-json rules (fetched 2026-11-14), and each game's instance file selects that game's own files and its own, identity-checked
configuration file. What it cannot: how the Pocket's firmware resolves instance file names, names saves under an instance, or sequences
the slot loads. Those are hardware observations (U1c).

Rules (each one a check below):
  R1  file set exactly: the core's JSON files, info.txt, icon.bin, bitstream.rbf_r; the platform JSON and image; the common README; one
      configuration file <set>_u1cfg.bin per game in Assets/s32univ/common; one instance file per game in the core folder, named by the game's full title
      Assets/s32univ/mmnbass.S32Univ (and nothing else: no ROM-like file can hide).
  R2  core.json: platform segas32, author.shortname = the folder, version VERSION, names both supported games and no other, the framework block, ONE
      bitstream (cores = [default, id 0, bitstream.rbf_r]).
  R3  data.json order = [Game 0, Program 1, Tile 2, Sprite 3, Save 10, EEPROM default 4, Configuration 6, Sound 7]:
      * slot 0 "Game": the only slot with the Instance JSON bit (4), which Analogue requires in the FIRST slot together with the
        core-specific bit (1); extensions ["json"]; required; parameters 0x113 (+ reloadable 0 + full reload 8, the released pattern);
      * the Save slot's datatable entry 2 * index + 1 equals the RTL's datatable_addr (the size APF reads back on exit comes from it),
        so with the Game slot first the Save slot must stay at index 4;
      * every slot reloadable in the core UI (bit 0) also requests a full core reload (bit 8) (owner decision 2026-11-05: the read-back
        verifier latches done);
      * ROM (incl. the sound ROM, id 7 at the RTL's 0x7000_0000 / 4 MiB) / EEPROM-default / configuration slots: bridge address and size from the RTL, no default filename (only the instance names
        files, so no file can be shared by both games through a default), not core-specific (common folder), not reloadable;
      * Save: nonvolatile, filename cloned from slot 0 (bit 2) so each instance file gives its own save, bit 5 clear, 0x84 (as SpidPlay1
        and the released core), ["sav"], 1,164 bytes = the RTL datatable value (HS: the 128-byte 93C46 image + the score part), optional;
      * EEPROM default: optional, read-only, not nonvolatile; configuration: required, 64 bytes, inside the loader's window, and
        size_exact 0x40 (U1b review finding 1: APF writes whole 32-bit words, so a 61-63-byte file would reach the core as 64 bridge
        bytes and pass the RTL's "every word written" completeness check; with size_exact APF loads only a 64-byte file [D]). No
        other slot sets size_exact.
  R4  each game (experiments/U1-universal/games/<set>.json) has its instance file (<full title>.json): magic, data_path "", core_select id 0 / select true (explicit selection, Michael 2026-12-05; RC4's {0, false} failed an in-menu switch);
      data_slots name ids 1, 2, 3, 6, 7 (and 4 only if the game has a default-EEPROM file), each once, never 0 or 10, ids that data.json
      declares; flat ASCII names; no file name is used by two games; the id-6 file is in the package, equals u1_cfg.make(<set>) byte
      for byte and its sha256 is the games/cfg_files.sha256 entry (configuration identity), decodes with reason 0 (u1_cfg's reference
      model of u1_board_cfg) and carries the game's own descriptor; the ROM names appear in the common README.
  R4V v0.4.1: each variant entry (u1_pkg.VARIANTS whose parent is released) has its instance file, equal to the parent's instance with
      only the program image (slot 1) replaced by <parent>_<kind>.bin; that file is named by no other instance and is described in the
      common README (the other files are the parent's, so configuration identity and bitstream follow from R4 on the parent).
  R5  instance file names differ case-insensitively (APF names each save after slot 0's file: one save per game).
  R6  video / input / platform / images / bitstream as the GA2Play8 and SpidPlay1 validators (input = GA2Play8's six mappings).
  R7 / R8 (release identity mmnbass.System32 only; ported from release/s32-v0.1 for v0.2.0): LICENSE.txt = the complete GPL-3.0
      text, THIRD_PARTY_NOTICES.txt holds every compiled T80 / agg23 notice verbatim (extracted from the sources; --upstream or
      S32_UPSTREAM for a worktree without references/s32), updaters.json = {"plugins": PLUGINS, "declare_ai": DECLARE_AI}; input labels game-neutral.
  DUAL (v0.3.0 two-bitstream release, PKG_BITSTREAMS="std:0,a3:1", Michael 2026-12-05): core.json cores = [std id 0 bitstream.rbf_r,
      alien3 id 1 a3.rbf_r]; R1 adds a3.rbf_r; R4 core_select = {the set's bitstream id, true}; R6 checks a3.rbf_r against --rbf-a3;
      R9 reads the configuration values from the a3 top (the interact menu is shared; the std top has no mouse registers).
  TRIPLE (v0.4.0, Michael 2026-12-17; templates with three cores, PKG_BITSTREAMS "std:0,a3:1,fx:2"): + core fx id 2 fx.rbf_r (R1, R2,
      R6 against --rbf-fx, all three bitstreams distinct); the ten fx sets (u1_pkg.FX_SETS, games_fx/) on id 2 with their configuration
      files (identity: cfg_files_fx.sha256); the fx top's RTL contract (slots, windows, datatable) equals the a3 top's; R9: the three
      tops decode the same Operator buttons / Mouse speed / Controller 1 + mouse addresses, the fx top's operator requests
      (fx_opreq REQ_ADDR) are the "Operator: SERVICE" (2) and "Operator: TEST" (1) actions, and the std / a3 tops decode no write
      to that address (there the entries do nothing); the fx diagnostic checkbox (DIAG_ADDR) is never in a release menu."""
import hashlib, json, os, re, shutil, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
U1 = HERE.parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(U1))
import u1_cfg  # noqa: E402

RTL = U1 / "rtl" / "derived" / "d2_core_top_rel.sv"
if os.environ.get("PKG_RTL"):   # PROF (prof/a3-spec): the profile top the package's bitstream is fitted from (package_a3.sh: the a3 top)
    RTL = Path(os.environ["PKG_RTL"]) if os.path.isabs(os.environ["PKG_RTL"]) else ROOT / os.environ["PKG_RTL"]
RTL_STD = U1 / "rtl" / "derived" / "d2_core_top_std.sv"
RTL_FX = U1 / "rtl" / "derived" / "d2_core_top_fx.sv"      # TRIPLE
OPREQ_RTL = U1 / "rtl" / "fx_opreq.sv"                      # TRIPLE: the request / diagnostic register addresses (parameters)
import u1_pkg  # noqa: E402  (TRIPLE: FX_SETS, game files, the fx configuration manifest)
RELEASE_FITS = {"std": "76c5bb73002669e1e6d8cb15588df4fc0df5fa8e48a8b1b540327b0642106fa3",   # unchanged since v0.3.1: fit run 49198660564 seed 3 (bitstream.rbf_r)
                "a3": "27f2eebcb0eaae85fb200735edd5184686694a3f2684754d872b6658e3edf5de",    # unchanged since v0.3.0: fit run 47396085876 seed 2 (a3.rbf_r; rebuilt byte-identical by run 47616104547)
                "fx": "0fb6fd2b0eb5b5ed62abcda20447c03b8f363a6d771b9fa0efbd6f9c46b79fc1"}    # v0.4.0: fit run 49971668781 seed 2 (fx.rbf_r), hardware-accepted (FX3)
RELEASE_FITS_REQUIRED = "--release-fits" in sys.argv   # DUAL: the std bitstream's profile top
def _tpl_mapping():   # DUAL from the committed templates (never from the package under test, never from the environment; Codex V030-PUB r1 #7)
    t = Path(os.environ.get("PKG_TEMPLATES", Path(__file__).resolve().parent)) / "Cores" / os.environ.get("PKG_CORE", "mmnbass.System32") / "core.json"
    cores = json.loads(t.read_text())["core"]["cores"]
    if len(cores) == 1: return ""
    ids = {c["name"]: c["id"] for c in cores}
    return f"std:{ids['std']},a3:{ids['alien3']}" + (f",fx:{ids['fx']}" if "fx" in ids else "")
_MAP = _tpl_mapping()
def _parse_map(v):   # Codex V030-PUB r2 #15: "a3:1,std:0" and "std:0,a3:1" are the same mapping
    return dict((k, int(i)) for k, i in (x.split(":") for x in v.split(","))) if v else {}
if _parse_map(os.environ.get("PKG_BITSTREAMS", _MAP)) != _parse_map(_MAP):
    sys.exit(f"refusing: PKG_BITSTREAMS={os.environ['PKG_BITSTREAMS']!r} disagrees with the templates' core.json ({_MAP or 'one bitstream'})")
if _MAP: os.environ["PKG_BITSTREAMS"] = _MAP
if os.environ.get("PKG_BITSTREAMS") and not os.environ.get("PKG_RTL"):
    RTL = U1 / "rtl" / "derived" / "d2_core_top_a3.sv"   # DUAL: the shared interact menu follows the a3 top (R9)
VIDEO_RTL = ROOT / "experiments" / "P1-pocket-top" / "rtl" / "ga2_video.sv"
CORE_DIR, PLATFORM = os.environ.get("PKG_CORE", "mmnbass.System32"), os.environ.get("PKG_PLATFORM", "segas32")   # SN: overridable (package_sn.sh)
VERSION = os.environ.get("PKG_VERSION", "0.4.1")   # v0.4.1 (SegaSonic English Restoration entries); v0.4.0 (the fx games); v0.3.1 (SegaSonic sticks + mouse); v0.3.0 (Alien3; v0.2.0 2026-11-24, v0.1.0 = the first public release); SN / A3: overridable
GAME_TITLES = ("Golden Axe: The Revenge of Death Adder", "Spider-Man: The Videogame", "SegaSonic The Hedgehog")
FX_TITLES = ("Super Visual Football", "Super Visual Soccer", "The J.League 1994", "Dark Edge", "Burning Rival", "Dragon Ball Z: V.R. V.S.")   # TRIPLE: R2
INST = f"Assets/{PLATFORM}/{CORE_DIR}"
COMMON = f"Assets/{PLATFORM}/common"
ORDER = [0, 1, 2, 3, 10, 4, 6, 7]
EEPROM_DEFAULT_GAMES = {"spidman", "spidmanu", "spidmanj",            # games whose instance names a default-EEPROM file (SpidPlay1's optional image); GA2 has none
                        "alien3", "alien3u", "alien3j"}               # A3: the set's factory EEPROM from MAME's set (build_roms.py)
ICON_BYTES, PLAT_BYTES = 36 * 36 * 2, 521 * 165 * 2
ROMLIKE_EXT = {".bin", ".rom", ".zip", ".7z", ".mra", ".j64", ".jag", ".abs", ".cof", ".sav", ".mpr", ".epr", ".hex"}
ROMLIKE_SIZES = {1 << 20, 2 << 20, 4 << 20, 8 << 20, 16 << 20, 512 << 10, 256 << 10, 128 << 10}
DECLARE_AI = ["Claude Code", "OpenAI Codex"]          # R8 (release identity only)
PLUGINS = ["https://github.com/mmnbass/pocket-plugin-System32"]   # R8 (v0.3.0): the recommended ROM plugin. pupdate >= 5.9.0
# offers it on a fresh install, Pocket Sync >= 7.1 lists it as suggested; Pocket Sync matches the URL as an exact string, so this
# canonical form (https, github.com, no trailing slash, no .git) is required, and a wrong type breaks Pocket Sync's list for every core
WANT_NAMES = ["Button 1", "Button 2", "Button 3", "Button 3 (alt)", "Service (operator buttons on)", "Test (operator buttons on)", "Start", "Coin"]   # release: game-neutral labels (v0.1), + operator L / R
WANT_NAMES_TRIPLE = ["Button 1", "Button 2", "Button 3", "Btn 4 / Btn 3 alt", "Btn 5 / Service", "Btn 6 / Test", "Start", "Coin"]   # v0.4.0: Y / L / R are buttons 4-6 in the fx games (labels as hardware-tested in FX3)
GPL3_SHA256 = "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986"   # the canonical GNU GPL v3 text (gpl-3.0.txt)
SOURCE_URL = "https://github.com/mmnbass/openfpga-System32"
MIT_FILES = ("experiments/P1-pocket-top/rtl/third_party/data_loader.sv", "experiments/D2-pocket-top/rtl/third_party/sound_i2s.sv",
             "experiments/D2-pocket-top/rtl/third_party/sync_fifo.sv")
T80_FILES = ("T80.vhd", "T80_ALU.vhd", "T80_MCode.vhd", "T80_Reg.vhd", "T80pa.vhd", "T80s.vhd")   # the T80 files the release compiles
UPSTREAM = [ROOT / "references" / "s32"]                     # --upstream overrides (a worktree without the submodule checked out)
RELEASE = CORE_DIR == "mmnbass.System32"   # R7 / R8 / labels apply to the public identity (the SN test identity is unchanged)
BITSTREAMS = os.environ.get("PKG_BITSTREAMS", "")   # DUAL: "std:0,a3:1"; TRIPLE: "std:0,a3:1,fx:2"
DUAL = bool(BITSTREAMS)
TRIPLE = "fx" in _parse_map(BITSTREAMS)
WANT_CORES = ([{"name": "std", "id": 0, "filename": "bitstream.rbf_r"}, {"name": "alien3", "id": 1, "filename": "a3.rbf_r"}] if DUAL
              else [{"name": "default", "id": 0, "filename": "bitstream.rbf_r"}]) + ([{"name": "fx", "id": 2, "filename": "fx.rbf_r"}] if TRIPLE else [])
RBF_FILES = ("bitstream.rbf_r",) + (("a3.rbf_r",) if DUAL else ()) + (("fx.rbf_r",) if TRIPLE else ())   # the bitstreams (exact paths)
def bs_id(s):   # the bitstream a set runs on (u1_pkg.bitstream_id)
    return _parse_map(BITSTREAMS)[u1_pkg.profile(s)] if DUAL else 0
WANT_MAP = [(0, "pad_btn_a"), (1, "pad_btn_b"), (2, "pad_btn_x"), (3, "pad_btn_y"), (4, "pad_trig_l"), (5, "pad_trig_r"), (20, "pad_btn_start"), (21, "pad_btn_select")]   # MP: L / R = Service / Test (operator buttons)
FRAMEWORK = {"target_product": "Analogue Pocket", "version_required": "1.1", "sleep_supported": False,
             "dock": {"supported": True, "analog_output": False}, "hardware": {"link_port": False, "cartridge_adapter": -1}}


def _uncomment(lines, mark):
    out = []
    for l in lines:
        l = l.rstrip()
        if not l:
            out.append(""); continue                              # a blank line between comment lines (the agg23 headers)
        if not l.startswith(mark): raise ValueError(f"not a {mark} comment line: {l!r}")
        l = l[len(mark):]
        out.append(l[1:] if l.startswith(" ") else l)
    return out


def notice_blocks():
    """[(source, text that THIRD_PARTY_NOTICES.txt must contain verbatim)], from the compiled source files themselves."""
    req = []
    t80 = UPSTREAM[0] / "rtl" / "audio" / "T80"
    for n in T80_FILES:
        L = (t80 / n).read_text().splitlines(); h = []
        for l in L:
            if l.startswith("--") or not l.strip(): h.append(l)
            else: break
        h = _uncomment([l for l in h if l.strip()], "--")
        a = next(i for i, l in enumerate(h) if l.startswith("Copyright (c)") and "Daniel Wallner" in l)
        b = next(i for i, l in enumerate(h) if "POSSIBILITY OF SUCH DAMAGE." in l)
        req.append((f"T80 {n} notice", "\n".join(h[a:b + 1])))
        req += [(f"T80 {n} copyright line", l) for l in h if l.startswith("Copyright (c)")]
    for f in MIT_FILES:
        L = [l.rstrip() for l in (ROOT / f).read_text().splitlines()]
        a = L.index("// MIT License"); b = next(i for i in range(a, len(L)) if L[i] == "// SOFTWARE.")
        req.append((f"MIT {Path(f).name} notice", "\n".join(_uncomment(L[a:b + 1], "//"))))
    return req


def iname(s):   # a set's instance file name: its full title (u1_cfg.instance_stem); the Pocket lists it and names the save after it
    return u1_cfg.instance_stem(games()[s]) + ".json"


def games():   # TRIPLE: + the released fx sets (games_fx/<set>.json)
    g = {p.stem: json.loads(p.read_text()) for p in u1_cfg.games()}
    if TRIPLE:
        g.update({s: json.loads(u1_pkg.game_file(s).read_text()) for s in u1_pkg.FX_SETS})
    return g


def cfg_manifest():
    m = dict(reversed(ln.split()) for ln in (U1 / "games" / "cfg_files.sha256").read_text().splitlines() if ln.strip())
    if TRIPLE:
        m.update(dict(reversed(ln.split()) for ln in u1_pkg.FX_CFG_MANIFEST.read_text().splitlines() if ln.strip()))
    return m


def rtl_constants():
    t = RTL.read_text()
    # LD1: bridge nibbles 1-6 share one data_loader (slots_loader); a slot's nibble is then the one its strobe selects from the
    # address bits 27:25, and only counts if the shared loader and its nibble remap are present as generated.
    LD1 = {"slot1_loader": "l1", "slot2_loader": "l2", "slot3_loader": "l3", "cfg_loader": "cf", "eepdef_loader": "ed", "eepsave_loader": "es"}
    ld1 = ("wire [31:0] ldm_badr = {ldm_sel ? 4'h1 : 4'h0, ldm_nib[2:0], bridge_addr[24:0]};" in t
           and "wire        ldm_sel  = ldm_nib >= 4'h1 && ldm_nib <= 4'h6;" in t
           and re.search(r"data_loader #\(\.ADDRESS_MASK_UPPER_4\(4'h1\), \.ADDRESS_SIZE\(28\), \.OUTPUT_WORD_SIZE\(2\)\) slots_loader \(\s*"
                         r"\.clk_74a\(clk_74a\), \.clk_memory\(clk_sys\), \.bridge_wr\(bridge_wr\), \.bridge_endian_little\(bridge_endian_little\),\s*"
                         r"\.bridge_addr\(ldm_badr\), \.bridge_wr_data\(bridge_wr_data\),\s*"
                         r"\.write_en\(ldm_en\), \.write_addr\(ldm_addr\), \.write_data\(ldm_data\)\);", t) is not None)
    def ld1_sig(name):
        m = re.findall(rf"assign {LD1[name]}_en = ldm_en && ldm_addr\[27:25\] == 3'd([1-6]); assign {LD1[name]}_addr = ldm_addr\[(\d+):0\]; assign {LD1[name]}_data = ldm_data;", t)
        assert ld1 and len(m) == 1, f"no loader for {name}"
        return int(m[0][0]), int(m[0][1]) + 1
    def nib(name):
        m = re.search(rf"ADDRESS_MASK_UPPER_4\(4'h([0-9a-fA-F])\)[^;]*?\)\s*{name}\s*\(", t)
        return (int(m.group(1), 16) if m else ld1_sig(name)[0]) << 28
    c = {"ids": sorted(set(int(x) for x in re.findall(r"dataslot_requestwrite_id\s*==\s*16'd(\d+)", t)))}
    c["addr"] = {i: nib(f"slot{i}_loader") for i in (1, 2, 3)}
    c["snd"] = nib("slot4_loader")                      # rel: the sound-ROM loader keeps GA2Audio3's name slot4_loader (rel_derive.py C)
    c["hdr"] = {int(m.group(1)): (int(m.group(2).replace("_", ""), 16), int(m.group(3)) << 20)
                for m in re.finditer(r"id (\d) [^,(]*\((?:bridge )?(0x[0-9A-Fa-f_]+), (\d+) MB\)", t)}
    c["cfg"] = nib("cfg_loader")
    m = re.search(r"ADDRESS_SIZE\((\d+)\)[^;]*?\)\s*cfg_loader\s*\(", t)
    c["cfg_window"] = 1 << (int(m.group(1)) if m else ld1_sig("cfg_loader")[1])
    c["eep_def"], c["eep_save"] = nib("eepdef_loader"), nib("eepsave_loader")
    c["eep_rd"] = int(re.search(r"u1_save_rd #\(\.ADDRESS_MASK_UPPER_4\(4'h([0-9a-fA-F])\)", t).group(1), 16) << 28
    c["eep_mux"] = int(re.search(r"32'h([0-9a-fA-F])xxxxxxx: bridge_rd_data <= eep_bridge_rd_data", t).group(1), 16) << 28
    c["dt_addr"] = int(re.search(r"datatable_addr = 10'd(\d+)", t).group(1))
    c["dt_size"] = int(re.search(r"datatable_data = 32'd(\d+)", t).group(1))
    c["cfg_gate"] = re.search(r"\|\|\s*!u1_ok\b(?:\s*\|\|\s*!?[A-Za-z_][A-Za-z0-9_]*)*\)\s*begin\s*rst_r\s*<=\s*1'b1", t) is not None   # the CPU reset waits for a valid file (WC: further OR terms may follow; A3-SR: + u1_mhold)
    v = VIDEO_RTL.read_text()
    c["w"] = int(re.search(r"H_PIXELS\s*=\s*(\d+)", v).group(1)); c["h"] = int(re.search(r"V_LINES\s*=\s*(\d+)", v).group(1))
    return c


def reverse_bits(b):
    return b.translate(bytes(int(f"{i:08b}"[::-1], 2) for i in range(256)))


def P(s):
    try:
        return int(str(s.get("parameters")), 16)
    except Exception:
        return None


def validate(pkg, rbf=None, rbf_a3=None, rbf_fx=None):
    pkg = Path(pkg); errs = []; E = errs.append
    try:
        K = rtl_constants()
    except Exception as e:
        return [f"cannot parse RTL constants: {e}"]
    if DUAL:
        global RTL
        r0 = RTL; RTL = RTL_STD
        try:
            Ks = rtl_constants()
        except Exception as e:
            Ks = f"cannot parse: {e}"
        finally:
            RTL = r0
        if Ks != K: E(f"DUAL: the std top's RTL contract differs from the a3 top's ({RTL_STD.name} vs {RTL.name})")
    if TRIPLE:
        r0 = RTL; RTL = RTL_FX
        try:
            Kf = rtl_constants()
        except Exception as e:
            Kf = f"cannot parse: {e}"
        finally:
            RTL = r0
        if Kf != K: E(f"TRIPLE: the fx top's RTL contract differs from the a3 top's ({RTL_FX.name} vs {RTL.name})")
    G = games()
    VARS = [v for v, (parent, _, _) in u1_pkg.VARIANTS.items() if parent in G]   # v0.4.1: variant entries of released sets
    # ---- the RTL contract the package depends on
    if K["ids"] != [1, 2, 3, 7]: E(f"RTL requestwrite size latches {K['ids']} != [1, 2, 3, 7]")
    if K["snd"] != 0x70000000 or K["hdr"].get(7) != (0x70000000, 4 << 20): E(f"RTL sound ROM window {K['snd']:#x} / header {K['hdr'].get(7)} != 0x70000000, 4 MiB")
    if K["addr"] != {1: 0x10000000, 2: 0x20000000, 3: 0x30000000}: E(f"RTL ROM windows {K['addr']}")
    if K["hdr"] != {1: (0x10000000, 2 << 20), 2: (0x20000000, 4 << 20), 3: (0x30000000, 16 << 20), 7: (0x70000000, 4 << 20)}: E(f"RTL header slot sizes {K['hdr']}")
    if (K["cfg"], K["eep_def"], K["eep_save"], K["eep_rd"], K["eep_mux"]) != (0x60000000, 0x40000000, 0x50000000, 0x50000000, 0x50000000):
        E(f"RTL windows cfg/default/save/read-back/mux {K['cfg']:#x}/{K['eep_def']:#x}/{K['eep_save']:#x}/{K['eep_rd']:#x}/{K['eep_mux']:#x}")
    if K["cfg_window"] < 64: E(f"RTL configuration loader window {K['cfg_window']} bytes < 64")
    if not K["cfg_gate"]: E("RTL: the CPU reset does not wait for a valid configuration (u1_ok)")
    if (K["dt_addr"] - 1) % 2 or K["dt_size"] != 1164: E(f"RTL datatable entry {K['dt_addr']} / size {K['dt_size']} (expected an odd size entry, 1164)")
    save_index = (K["dt_addr"] - 1) // 2
    # ---- R1 file set
    files = {str(p.relative_to(pkg)).replace(os.sep, "/") for p in pkg.rglob("*") if p.is_file()}
    expected = {f"Cores/{CORE_DIR}/{n}" for n in ("core.json", "data.json", "video.json", "input.json", "audio.json", "interact.json",
                                                   "variants.json", "info.txt", "icon.bin") + RBF_FILES + (("LICENSE.txt", "THIRD_PARTY_NOTICES.txt", "updaters.json") if RELEASE else ())} | {
        f"Platforms/{PLATFORM}.json", f"Platforms/_images/{PLATFORM}.bin", f"{COMMON}/README.txt"} | {
        f"{COMMON}/{s}_u1cfg.bin" for s in G} | {f"{INST}/{iname(s)}" for s in G} | {f"{INST}/{u1_pkg.variant_name(v)}" for v in VARS}
    for f in sorted(expected - files): E(f"R1 missing file: {f}")
    for f in sorted(files - expected): E(f"R1 unexpected file: {f}")
    for f in sorted(files):
        p = pkg / f; n = p.stat().st_size
        if f in {f"Cores/{CORE_DIR}/{n}" for n in RBF_FILES}: continue   # the bitstreams (exact paths)
        if f.endswith("_u1cfg.bin"):
            if n != 64: E(f"R1 configuration file {f} is {n} bytes, not 64")
            continue
        if p.suffix.lower() in ROMLIKE_EXT and f not in expected: E(f"R1 ROM-like file extension: {f}")
        if n in ROMLIKE_SIZES: E(f"R1 ROM-like file size {n}: {f}")
        if n > (1 << 20): E(f"R1 file larger than 1 MiB (not the bitstream): {f}")
    cdir = pkg / "Cores" / CORE_DIR

    def J(rel):
        try:
            return json.loads((pkg / rel).read_text())
        except Exception as e:
            E(f"{rel}: unreadable or invalid JSON ({e})"); return None
    for n, key in (("core", "core"), ("data", "data"), ("video", "video"), ("input", "input"), ("audio", "audio"), ("interact", "interact"),
                   ("variants", "variants")):
        d = J(f"Cores/{CORE_DIR}/{n}.json")
        if d is not None and (key not in d or d[key].get("magic") != "APF_VER_1"): E(f"{n}.json: missing '{key}' or magic != APF_VER_1")
    # ---- R2 core.json
    d = J(f"Cores/{CORE_DIR}/core.json")
    if d and "core" in d:
        c = d["core"]; m = c.get("metadata", {})
        if m.get("platform_ids") != [PLATFORM]: E(f"R2 core.json platform_ids {m.get('platform_ids')} != ['{PLATFORM}']")
        if f"{m.get('author')}.{m.get('shortname')}" != CORE_DIR: E("R2 core.json author.shortname != core directory name")
        if m.get("version") != VERSION: E(f"R2 core.json version {m.get('version')} != {VERSION}")
        info = (cdir / "info.txt").read_text(errors="replace") if (cdir / "info.txt").is_file() else ""
        if not all(t.replace(": ", " - ") in info for t in GAME_TITLES + (FX_TITLES if TRIPLE else ())): E("R2 info.txt does not name every supported game")
        for k, lim in (("shortname", 31), ("author", 31), ("version", 31), ("description", 63), ("url", 63)):   # Analogue's documented limits (2026-12-19)
            if len(str(m.get(k, ""))) > lim: E(f"R2 core.json metadata.{k} longer than {lim} characters")
        if not re.fullmatch(r"[a-z0-9][a-z0-9_]{0,14}", PLATFORM): E(f"R2 platform id {PLATFORM!r}: Analogue allows a-z 0-9 _, at most 15, not starting with _")
        for k in ("url", "date_release"):
            if not m.get(k): E(f"R2 core.json metadata.{k} missing")
        if c.get("framework") != FRAMEWORK: E(f"R2 core.json framework {c.get('framework')} != {FRAMEWORK}")
        if c.get("cores") != WANT_CORES: E(f"R2 core.json cores {c.get('cores')} != {WANT_CORES}")
    # ---- R3 data.json
    d = J(f"Cores/{CORE_DIR}/data.json")
    slots = d["data"].get("data_slots", []) if d and "data" in d else []
    ids = [s.get("id") for s in slots]
    byid = {s.get("id"): s for s in slots}
    if ids != ORDER: E(f"R3 data.json slot order {ids} != {ORDER}")
    if len(slots) > 32: E("R3 more than 32 data slots")
    for s in slots:
        if len(str(s.get("name", ""))) > 15: E(f"R3 slot {s.get('id')} name longer than 15 characters")
        ex = s.get("extensions", [])
        if len(ex) > 4 or any(len(x) > 7 for x in ex): E(f"R3 slot {s.get('id')} extensions {ex}: at most 4, each at most 7 characters")
        pr = P(s)
        if pr is None: E(f"R3 slot {s.get('id')} parameters unreadable"); continue
        if pr & 0x001 and not pr & 0x100: E(f"R3 slot {s.get('id')} is reloadable in the core UI (bit 0) without the full-reload bit 0x100")
        if pr & 0x010 and s is not (slots[0] if slots else None): E(f"R3 slot {s.get('id')} sets the Instance JSON bit 4 but is not the first slot")
    if slots:
        g0 = slots[0]; p0 = P(g0)
        if p0 is None or not p0 & 0x010: E(f"R3 first slot {g0.get('id')} lacks the Instance JSON bit 4 (Analogue: only valid in the first slot)")
        if p0 is None or not p0 & 0x002: E(f"R3 first slot {g0.get('id')} lacks the core-specific bit 1 (Analogue: an instance slot must be core-specific)")
        if (g0.get("id"), g0.get("name"), p0, g0.get("extensions"), g0.get("required")) != (0, "Game", 0x113, ["json"], True):
            E(f"R3 first slot must be id 0 'Game', parameters 0x113, extensions ['json'], required: {g0}")
        if "filename" in g0 or "address" in g0: E("R3 the Game slot has a filename or an address (the instance file is read by APF, not loaded into the core)")
    if 10 in ids and ids.index(10) != save_index:
        E(f"R3 Save slot at index {ids.index(10)}: its datatable entry {2 * ids.index(10) + 1} != RTL datatable_addr {K['dt_addr']} (index {save_index})")
    for i, base, size in ((1, K["addr"].get(1), K["hdr"].get(1, (0, 0))[1]), (2, K["addr"].get(2), K["hdr"].get(2, (0, 0))[1]),
                          (3, K["addr"].get(3), K["hdr"].get(3, (0, 0))[1]), (4, K["eep_def"], 128), (10, K["eep_save"], K["dt_size"]),
                          (6, K["cfg"], 64), (7, K["snd"], K["hdr"].get(7, (0, 0))[1])):
        s = byid.get(i)
        if s is None: E(f"R3 slot id {i} missing"); continue
        if s.get("address") != f"0x{base:08X}": E(f"R3 slot {i} address {s.get('address')} != RTL 0x{base:08X}")
        if s.get("size_maximum") != f"0x{size:X}": E(f"R3 slot {i} size_maximum {s.get('size_maximum')} != RTL {size:#x}")
        if "filename" in s: E(f"R3 slot {i} has a default filename {s['filename']!r}: only the instance may name files (no file shared by both games)")
        pr = P(s) or 0
        if pr & 0x002: E(f"R3 slot {i} is core-specific (bit 1): the files live in {COMMON}")
        if pr & 0x001: E(f"R3 slot {i} is reloadable in the core UI (bit 0): only the Game slot is")
        if i == 6:
            if s.get("size_exact") != "0x40": E(f"R3 slot 6 size_exact {s.get('size_exact')!r} != '0x40' (a 61-63-byte file would pass the RTL's completeness check)")
        elif "size_exact" in s: E(f"R3 slot {i} sets size_exact (only the configuration slot needs it)")
    for i in (1, 2, 3, 6, 7):
        s = byid.get(i, {})
        if s.get("required") is not True: E(f"R3 slot {i} not required")
        if P(s) != 0x108 or s.get("extensions") != ["bin"]: E(f"R3 slot {i} must be parameters 0x108 (read-only, full reload) with extensions ['bin']: {s}")
        if s.get("nonvolatile"): E(f"R3 slot {i} nonvolatile")
    sd, sv = byid.get(4, {}), byid.get(10, {})
    if sd.get("required") is not False or P(sd) != 0x08 or "nonvolatile" in sd:
        E(f"R3 EEPROM default (id 4) must be optional, parameters 0x08 (read-only), not nonvolatile: {sd}")
    ps = P(sv)
    if sv.get("nonvolatile") is not True or sv.get("required") is not False or sv.get("extensions") != ["sav"]:
        E(f"R3 Save (id 10) must be nonvolatile, optional, extensions ['sav']: {sv}")
    if ps is None or not ps & 0x004: E(f"R3 Save parameters {sv.get('parameters')}: bit 2 (filename cloned from slot 0) missing: saves would not be per game")
    if ps is not None and ps & 0x020: E(f"R3 Save parameters {sv.get('parameters')} set bit 5 (initialise with 0xFF): a missing save would override the default")
    if ps != 0x84: E(f"R3 Save parameters {sv.get('parameters')} != 0x84 (SpidPlay1's and the released multi-game core's save slot)")
    # ---- R4 / R5 instance files
    readme = (pkg / COMMON / "README.txt").read_text() if (pkg / COMMON / "README.txt").is_file() else ""
    man = cfg_manifest(); used = {}
    declared = set(ids) - {0}
    for s, g in sorted(G.items()):
        rel = f"{INST}/{iname(s)}"; d = J(rel) if (pkg / rel).is_file() else None
        if d is None: E(f"R4 {s}: no instance file {rel}"); continue
        it = d.get("instance", {})
        if it.get("magic") != "APF_VER_1": E(f"R4 {s}: instance magic {it.get('magic')!r}")
        if it.get("data_path") != "": E(f"R4 {s}: data_path {it.get('data_path')!r} != '' (files are found as their data slots would find them)")
        if it.get("core_select") != {"id": bs_id(s), "select": True}: E(f"R4 {s}: core_select {it.get('core_select')} != {{'id': {bs_id(s)}, 'select': True}} (the set's bitstream, explicit selection is canonical)")
        if it.get("memory_writes"): E(f"R4 {s}: memory_writes present (the configuration comes from the id-6 file, as simulated)")
        extra = set(it) - {"magic", "data_path", "core_select", "data_slots"}
        if extra: E(f"R4 {s}: unexpected instance keys {sorted(extra)}")
        ds = it.get("data_slots", [])
        sid = [x.get("id") for x in ds]
        want = {1, 2, 3, 6, 7} | ({4} if s in EEPROM_DEFAULT_GAMES else set())
        if len(sid) != len(set(sid)): E(f"R4 {s}: a data slot id appears twice: {sid}")
        if set(sid) != want: E(f"R4 {s}: instance data slot ids {sorted(set(sid))} != {sorted(want)}")
        for x in ds:
            i, fn = x.get("id"), x.get("filename")
            if i in (0, 10): E(f"R4 {s}: instance names slot {i} (the Game slot / the save are never named by an instance)")
            if i not in declared: E(f"R4 {s}: slot {i} is not declared in data.json")
            if not isinstance(fn, str) or not fn or not fn.isascii() or "/" in fn or "\\" in fn or len(fn) > 255:
                E(f"R4 {s}: slot {i} filename {fn!r} must be a flat ASCII name"); continue
            if fn in used and used[fn] != s: E(f"R4 {s}: file {fn} is also named by {used[fn]} (a file shared by two games)")
            used.setdefault(fn, s)
            if i in (1, 2, 3, 7) and fn not in readme: E(f"R4 {s}: ROM file {fn} is not described in {COMMON}/README.txt")
            if i == 4 and fn != f"{s}_eeprom.bin": E(f"R4 {s}: default-EEPROM file {fn} must be {s}_eeprom.bin (its own set's)")
            if i == 4 and fn not in readme: E(f"R4 {s}: default-EEPROM file {fn} is not described in {COMMON}/README.txt")
        cfn = next((x.get("filename") for x in ds if x.get("id") == 6), None)
        if cfn:
            cp = pkg / COMMON / cfn
            if not cp.is_file(): E(f"R4 {s}: its configuration file {COMMON}/{cfn} is not in the package")
            else:
                b = cp.read_bytes(); made = u1_cfg.make(g)
                if b != made: E(f"R4 {s}: {cfn} is not u1_cfg.make({s}) (configuration identity)")
                if hashlib.sha256(b).hexdigest() != man.get(f"{s}.cfg"): E(f"R4 {s}: {cfn} sha256 != games/cfg_files.sha256 entry {s}.cfg")
                sc = "fx" if u1_pkg.profile(s) == "fx" else "univ"   # TRIPLE: an fx set against the fx bitstream's compiled scope (u1_board_cfg_fx)
                r, _f = u1_cfg.decode(b, sc)
                if r != 0: E(f"R4 {s}: {cfn} decodes with reason {r} ({u1_cfg.REASONS.get(r)}) in scope {sc}: the CPU would stay in reset")
                if b[8:24] != bytes.fromhex(g["descriptor"]): E(f"R4 {s}: {cfn} carries descriptor {b[8:24].hex()} != the game's {g['descriptor']}")
    for v in VARS:   # ---- R4V variant entries
        rel = f"{INST}/{u1_pkg.variant_name(v)}"; d = J(rel) if (pkg / rel).is_file() else None
        if d is None: E(f"R4V {v}: no instance file {rel}"); continue
        if d != u1_pkg.variant_instance(v): E(f"R4V {v}: {rel} is not {u1_pkg.VARIANTS[v][0]}'s instance with only the program image replaced: {d}")
        fn = f"{u1_pkg.VARIANTS[v][0]}_{u1_pkg.VARIANTS[v][2]}.bin"
        if fn in used: E(f"R4V {v}: its program image {fn} is also named by {used[fn]}")
        used[fn] = f"variant {v}"
        if fn not in readme: E(f"R4V {v}: its program image {fn} is not described in {COMMON}/README.txt")
    stems = [p.stem.lower() for p in (pkg / INST).glob("*.json")] if (pkg / INST).is_dir() else []
    if len(stems) != len(set(stems)): E(f"R5 instance file names not distinct case-insensitively: {sorted(stems)} (saves are named after them)")
    # ---- R6 video / input / platform / images / bitstream
    d = J(f"Cores/{CORE_DIR}/video.json")
    sm = d.get("video", {}).get("scaler_modes", []) if d else []
    # SN2: slot 0 = the 320 mode, slot 1 = the board's 416 mode (u1_video.sv selects it by the end-of-line word), both 4:3
    got_sm = [(m.get("width"), m.get("height"), m.get("aspect_w"), m.get("aspect_h"), m.get("rotation"), m.get("mirror")) for m in sm]
    if got_sm != [(K["w"], K["h"], 4, 3, 0, 0), (416, K["h"], 4, 3, 0, 0)]:
        E(f"R6 video.json scaler modes {sm} != [{K['w']}x{K['h']} 4:3, 416x{K['h']} 4:3]")
    d = J(f"Cores/{CORE_DIR}/input.json")
    try:
        cs = d["input"]["controllers"]; got = [(m["id"], m["key"]) for m in cs[0]["mappings"]] if len(cs) == 1 and cs[0].get("type") == "default" else None
    except Exception:
        got = None
    if got != WANT_MAP: E(f"R6 input.json mappings {got} != {WANT_MAP}")
    if RELEASE:
        try:
            names = [m["name"] for m in d["input"]["controllers"][0]["mappings"]]
        except Exception:
            names = None
        wn = WANT_NAMES_TRIPLE if TRIPLE else WANT_NAMES
        if names != wn: E(f"R6 input.json labels {names} != {wn} (game-neutral)")
    # R9 (MP; A3; rc3): the core menu has exactly the "Operator buttons" check box, the "Mouse speed" list and the "Controller 1 + mouse" list; the check box is, written (never read back, not persisted) to the address the RTL decodes
    ij = pkg / "Cores" / CORE_DIR / "interact.json"
    try:
        iv = json.loads(ij.read_text())["interact"]["variables"]
    except (OSError, ValueError, KeyError):
        iv = None
    rtl_op = re.search(r"bridge_wr && bridge_addr == 32'h([0-9A-Fa-f]{8})\) op_74 <=", RTL.read_text())
    if DUAL:   # Codex V030-PUB r1 #8: one interact.json drives both bitstreams, so every menu register's address must be the same in both tops
        for reg in ("op_74", "ms_74", "mx_74"):
            ad = [re.findall(r"bridge_wr && bridge_addr == 32'h([0-9A-Fa-f]{8})\) " + reg + " <=", f.read_text()) for f in (RTL, RTL_STD)]
            if len(ad[0]) != 1 or ad[0] != ad[1]:
                E(f"R9 DUAL: {reg}'s bridge address differs between {RTL.name} {ad[0]} and {RTL_STD.name} {ad[1]}")
            if TRIPLE:
                af = re.findall(r"bridge_wr && bridge_addr == 32'h([0-9A-Fa-f]{8})\) (?:op_74 <= 1'b0; else if \(bridge_wr && bridge_addr == 32'h([0-9A-Fa-f]{8})\) )?" + reg + " <=", RTL_FX.read_text())
                af = [x[1] or x[0] for x in af] if af and isinstance(af[0], tuple) else af
                if af != ad[0]: E(f"R9 TRIPLE: {reg}'s bridge address differs between {RTL.name} {ad[0]} and {RTL_FX.name} {af}")
    want_iv = [{"name": "Operator buttons", "id": 1, "type": "check", "enabled": True, "persist": False, "writeonly": True,
                "address": f"0x{rtl_op.group(1).upper() if rtl_op else 'MISSING'}", "defaultval": 0, "value": 1, "value_off": 0}]
    # A3 (2026-11-29): the "Mouse speed" list, persisted, written to the address the RTL decodes; value 0 = Normal = the RTL's reset value
    rtl_ms = re.search(r"bridge_wr && bridge_addr == 32'h([0-9A-Fa-f]{8})\) ms_74 <=", RTL.read_text())
    want_iv.append({"name": "Mouse speed", "id": 2, "type": "list", "enabled": True, "persist": True, "writeonly": True,
                    "address": f"0x{rtl_ms.group(1).upper() if rtl_ms else 'MISSING'}", "defaultval": 0,
                    "options": [{"value": 0, "name": "Normal"}, {"value": 1, "name": "Slow"}, {"value": 2, "name": "Fast"}, {"value": 3, "name": "Very fast"}]})
    # no "mask": a set mask bit is PRESERVED by the UI (Analogue interact.json), so a mask over [1:0] would freeze the speed (A3M2 #1);
    # Normal first, so option index 0 and value 0 are both the default
    # rc3 (2026-12-01): "Controller 1 + mouse", persisted, written to the address the RTL decodes; Plays P2 = value 0 = the RTL's reset
    # value and the default (Michael), Shares P1 = 1; no mask (as Mouse speed)
    rtl_mx = re.search(r"bridge_wr && bridge_addr == 32'h([0-9A-Fa-f]{8})\) mx_74 <=", RTL.read_text())
    # PROF a3 F2 / default (Michael 2026-12-04): each list's defaultval is its register's configuration value, read from the RTL's
    # declaration (the initialiser; when the declaration carries a POWER_UP_LEVEL assignment it must agree with the initialiser);
    # rel / std: 0 and 0 as before; a3: Mouse speed 0 (Normal), Controller 1 + mouse 1 (Shares P1)
    def cfgval(reg, w):
        # Codex A3-MXFIX r1 #6: the attribute is parsed wherever it is attached (same line or the lines above, any whitespace):
        # every (* ... *) between the previous statement's ';' and the declaration belongs to it
        t = RTL.read_text()
        ds = list(re.finditer(r"\breg\s*(?:\[1:0\]\s*)?" + reg + r"\s*=\s*" + w + r"'[bd](\d)\s*;", t))
        if len(ds) != 1:
            E(f"R9 {RTL.name}: expected one declaration of {reg} with its configuration value, found {len(ds)}"); return -1
        m = ds[0]; v = int(m.group(1))
        # Codex A3-MXFIX r2 #6: both comment forms are stripped before the previous statement's ';' is located
        pre = re.sub(r"/\*.*?\*/|//[^\n]*", " ", t[max(0, m.start() - 2000):m.start()], flags=re.S); pre = pre[pre.rfind(";") + 1:]
        lv = re.findall(r'POWER_UP_LEVEL\s+(\w+)', " ".join(re.findall(r"\(\*(.*?)\*\)", pre, re.S)))
        if len(lv) > 1 or (lv and lv[0] not in ("LOW", "HIGH")):
            E(f"R9 {RTL.name}: {reg}: POWER_UP_LEVEL {lv} (one LOW or HIGH expected)")
        elif lv and (lv[0] == "HIGH") != (v != 0):
            E(f"R9 {RTL.name}: {reg} POWER_UP_LEVEL {lv[0]} disagrees with its initialiser {v} (simulation and hardware would differ)")
        if DUAL and RTL != RTL_STD and not lv:   # Codex V030-PUB r1 #8: PROF a3 F2 guarantees the configuration value with the attribute
            E(f"R9 {RTL.name}: {reg} has no POWER_UP_LEVEL attribute (the a3 top must guarantee its configuration value)")
        if lv == ["HIGH"] and w == "2":
            E(f"R9 {RTL.name}: {reg}: a 2-bit POWER_UP_LEVEL HIGH is not a single value")
        return v
    want_iv[1]["defaultval"] = cfgval("ms_74", "2")
    want_iv.append({"name": "Controller 1 + mouse", "id": 3, "type": "list", "enabled": True, "persist": True, "writeonly": True,
                    "address": f"0x{rtl_mx.group(1).upper() if rtl_mx else 'MISSING'}", "defaultval": cfgval("mx_74", "1"),
                    "options": [{"value": 0, "name": "Plays P2"}, {"value": 1, "name": "Shares P1"}]})
    if TRIPLE:   # v0.4.0: the fx top's operator requests (fx_opreq REQ_ADDR, decoded only there) as two action entries; the diagnostic never
        ot = OPREQ_RTL.read_text(); ft = RTL_FX.read_text()
        req = re.search(r"parameter logic \[31:0\] REQ_ADDR\s*=\s*32'h([0-9A-Fa-f]{8})", ot)
        diag = re.search(r"parameter logic \[31:0\] DIAG_ADDR\s*=\s*32'h([0-9A-Fa-f]{8})", ot)
        if not re.search(r"\bfx_opreq\s+opreq\s*\(", ft) or re.search(r"fx_opreq\s*#", ft): E("R9 TRIPLE: the fx top does not instantiate fx_opreq with its default addresses")
        ra = f"0x{req.group(1).upper()}" if req else "MISSING"
        for f in (RTL, RTL_STD):
            if req and re.search(r"32'h" + req.group(1), f.read_text(), re.I): E(f"R9 TRIPLE: {f.name} decodes {ra} (the operator entries must do nothing there)")
        want_iv += [{"name": "Operator: SERVICE", "id": 4, "type": "action", "enabled": True, "address": ra, "value": 2},
                    {"name": "Operator: TEST", "id": 5, "type": "action", "enabled": True, "address": ra, "value": 1}]
        if diag and iv and any(str(x.get("address", "")).upper() == f"0X{diag.group(1).upper()}" for x in iv):
            E("R9 TRIPLE: the fx diagnostic checkbox is in the release menu")
    if iv != want_iv: E(f"R9 interact.json variables {iv} != {want_iv} (operator buttons, mouse speed, controller 1 + mouse, RTL addresses)")
    pj = pkg / "Platforms" / f"{PLATFORM}.json"
    if pj.is_file():
        try:
            p = json.loads(pj.read_text())["platform"]
            for k in ("category", "name", "year", "manufacturer"):
                if k not in p: E(f"R6 platform json lacks {k}")
        except Exception as e:
            E(f"R6 platform json invalid: {e}")
    for f, n in ((f"Cores/{CORE_DIR}/icon.bin", ICON_BYTES), (f"Platforms/_images/{PLATFORM}.bin", PLAT_BYTES)):
        if (pkg / f).is_file():
            b = (pkg / f).read_bytes()
            if len(b) != n: E(f"R6 {f}: {len(b)} bytes, expected {n}")
            elif any(b[1::2]): E(f"R6 {f}: nonzero high bytes")
            elif len(set(b[0::2])) < 2: E(f"R6 {f}: blank image")
    rp = cdir / "bitstream.rbf_r"
    if DUAL and rbf is None: E("R6 DUAL: no --rbf given: bitstream.rbf_r cannot be checked against its fit")   # Codex V030-PUB r1 #6
    if DUAL:   # Codex V030-PUB r2 #6: an accepted release fit given as the other profile's rbf is refused; with --release-fits both must be exactly the accepted fits
        given = ((rbf, "std"), (rbf_a3, "a3")) + (((rbf_fx, "fx"),) if TRIPLE else ())
        for arg, want in given:
            if arg is None: continue
            hs = hashlib.sha256(Path(arg).read_bytes()).hexdigest()
            for other in [o for _a, o in given if o != want]:
                if hs == RELEASE_FITS[other]: E(f"R6 DUAL: the {want} rbf given is the accepted {other} fit ({hs[:8]}): arguments swapped")
            if RELEASE_FITS_REQUIRED and hs != RELEASE_FITS[want]: E(f"R6 DUAL --release-fits: the {want} rbf {hs[:8]} is not the accepted {want} fit {RELEASE_FITS[want][:8]}")
    if rp.is_file():
        r = rp.read_bytes()
        if not r: E("R6 bitstream.rbf_r is empty")
        if rbf is not None:
            src = Path(rbf).read_bytes()
            if reverse_bits(src) != r: E("R6 bitstream.rbf_r is NOT the bit-reversal of the given rbf")
            if r == src: E("R6 bitstream.rbf_r equals the un-reversed rbf")
    if DUAL:
        ap = cdir / "a3.rbf_r"
        if ap.is_file():
            r = ap.read_bytes()
            if not r: E("R6 a3.rbf_r is empty")
            if rbf_a3 is None: E("R6 DUAL: no --rbf-a3 given: a3.rbf_r cannot be checked against its fit")
            else:
                src = Path(rbf_a3).read_bytes()
                if reverse_bits(src) != r: E("R6 a3.rbf_r is NOT the bit-reversal of the given a3 rbf")
                if r == src: E("R6 a3.rbf_r equals the un-reversed rbf")
            if rp.is_file() and rp.read_bytes() == r: E("R6 DUAL: bitstream.rbf_r and a3.rbf_r are identical")
    if TRIPLE:
        fp = cdir / "fx.rbf_r"
        if fp.is_file():
            r = fp.read_bytes()
            if not r: E("R6 fx.rbf_r is empty")
            if rbf_fx is None: E("R6 TRIPLE: no --rbf-fx given: fx.rbf_r cannot be checked against its fit")
            else:
                src = Path(rbf_fx).read_bytes()
                if reverse_bits(src) != r: E("R6 fx.rbf_r is NOT the bit-reversal of the given fx rbf")
                if r == src: E("R6 fx.rbf_r equals the un-reversed rbf")
            for other in ("bitstream.rbf_r", "a3.rbf_r"):
                if (cdir / other).is_file() and (cdir / other).read_bytes() == r: E(f"R6 TRIPLE: {other} and fx.rbf_r are identical")
    if RELEASE:
        # ---- R7 licence notices (the bitstream is a synthesized form of GPL, BSD-style (T80) and MIT (agg23) sources)
        lp, np_ = cdir / "LICENSE.txt", cdir / "THIRD_PARTY_NOTICES.txt"
        if lp.is_file() and hashlib.sha256(lp.read_bytes()).hexdigest() != GPL3_SHA256: E("R7 LICENSE.txt is not the complete GNU GPL v3 text")
        if lp.is_file() and (ROOT / "LICENSE").is_file() and lp.read_bytes() != (ROOT / "LICENSE").read_bytes(): E("R7 LICENSE.txt differs from the repository LICENSE")
        if np_.is_file():
            nt = np_.read_text()
            if SOURCE_URL not in nt: E(f"R7 THIRD_PARTY_NOTICES.txt does not name the source address {SOURCE_URL}")
            if "LICENSE.txt" not in nt: E("R7 THIRD_PARTY_NOTICES.txt does not refer to LICENSE.txt")
            try:
                req = notice_blocks()
            except (OSError, ValueError, StopIteration) as ex:
                E(f"R7 cannot read the notice sources (references/s32 checked out? --upstream): {ex}"); req = []
            for what, blk in req:
                if blk not in nt: E(f"R7 THIRD_PARTY_NOTICES.txt lacks the verbatim {what}")
        # ---- R8 AI-use declaration (openFPGA Library updaters.json)
        up = cdir / "updaters.json"
        if up.is_file():
            try:
                u = json.loads(up.read_text())
            except ValueError as ex:
                E(f"R8 updaters.json is not valid JSON: {ex}"); u = ValueError
            if u is not ValueError and u != {"plugins": PLUGINS, "declare_ai": DECLARE_AI}:   # V040-PUB r1 #2: a JSON null is checked too
                E(f"R8 updaters.json is not exactly {{\"plugins\": {PLUGINS}, \"declare_ai\": {DECLARE_AI}}}: {u}")
    return errs


# ------------------------------------------------------------------ self test and negative controls
def selftest(work):
    work = Path(work)
    if work.exists():
        sys.exit(f"refusing: {work} exists (use a fresh directory)")
    work.mkdir(parents=True)
    fake = work / "FAKE_PLACEHOLDER_NOT_A_BITSTREAM.rbf"
    fake.write_bytes(b"FAKE PLACEHOLDER - NOT A BITSTREAM - for package validation only\n" + bytes(range(256)) * 16)
    fake_a3 = work / "FAKE_PLACEHOLDER_A3_NOT_A_BITSTREAM.rbf"   # DUAL: a second, different placeholder
    fake_a3.write_bytes(b"FAKE A3 PLACEHOLDER - NOT A BITSTREAM - for package validation only\n" + bytes(range(255, -1, -1)) * 6001)   # > 1 MiB: the positive exercises the bitstream size exemption
    fake_fx = work / "FAKE_PLACEHOLDER_FX_NOT_A_BITSTREAM.rbf"   # TRIPLE: a third, different placeholder
    fake_fx.write_bytes(b"FAKE FX PLACEHOLDER - NOT A BITSTREAM - for package validation only\n" + bytes(range(0, 256, 3)) * 7000)
    for f, prof in ((fake, "std"), (fake_a3, "a3"), (fake_fx, "fx")):   # DUAL: package_rel.sh requires each rbf's provenance sidecar to name its profile
        Path(f"{f}.provenance.json").write_text(json.dumps({"profile": prof, "rbf_sha256": hashlib.sha256(f.read_bytes()).hexdigest()}))
    if DUAL:   # Codex V030-PUB r1 #6: the two rbfs given in the wrong order are refused before anything is staged
        r = subprocess.run([str(HERE / os.environ.get("PKG_SCRIPT", "package_rel.sh")), str(fake_a3), str(work / "pkg_swapped"), str(fake)] + ([str(fake_fx)] if TRIPLE else []), capture_output=True, text=True)
        hit = r.returncode != 0 and "provenance" in r.stderr and not (work / "pkg_swapped").exists()
        print(f"NEGATIVE dual_rbf_args_swapped: {'FAILS as required' if hit else 'NOT CAUGHT'}  ({r.stderr.strip()[:150]})"); nswap_ok = hit
    r = subprocess.run([str(HERE / os.environ.get("PKG_SCRIPT", "package_rel.sh")), str(fake), str(work / "pkg")] + ([str(fake_a3)] if DUAL else []) + ([str(fake_fx)] if TRIPLE else []), capture_output=True, text=True)
    print(r.stdout[-1200:], r.stderr[-400:])
    if r.returncode:
        sys.exit("package_rel.sh failed")
    stage = work / "pkg" / "stage"
    e = validate(stage, fake, fake_a3 if DUAL else None, fake_fx if TRIPLE else None)
    print("POSITIVE:", "PASS" if not e else f"FAIL {e}")
    ok = not e and (nswap_ok if DUAL else True)
    if DUAL:
        e2 = validate(stage, None, fake_a3, fake_fx if TRIPLE else None); hit = any("no --rbf given" in x for x in e2)
        print(f"NEGATIVE dual_no_std_rbf: {'FAILS as required' if hit else 'NOT CAUGHT'}"); ok &= hit
    cd = f"Cores/{CORE_DIR}"

    def data(fn):
        def f(d):
            p = d / cd / "data.json"; j = json.loads(p.read_text()); a = j["data"]["data_slots"]
            fn({s["id"]: s for s in a}, a); p.write_text(json.dumps(j, indent=2))
        return f

    def inst(s, fn):
        def f(d):
            p = d / INST / iname(s); j = json.loads(p.read_text()); fn(j["instance"], {x["id"]: x for x in j["instance"]["data_slots"]})
            p.write_text(json.dumps(j, indent=2))
        return f

    def swap(i, k):
        return data(lambda b, a: a.__setitem__(slice(None), [a[k] if n == i else a[i] if n == k else x for n, x in enumerate(a)]))

    def cfgfile(s, fn):
        def f(d):
            p = d / COMMON / f"{s}_u1cfg.bin"; p.write_bytes(fn(p.read_bytes()))
        return f

    def put(rel, b):
        def f(d):
            (d / rel).parent.mkdir(parents=True, exist_ok=True); (d / rel).write_bytes(b)
        return f

    def move(a, b):
        def f(d):
            (d / b).parent.mkdir(parents=True, exist_ok=True); (d / a).rename(d / b)
        return f

    def flip(d):
        p = d / cd / "bitstream.rbf_r"; b = bytearray(p.read_bytes()); b[100] ^= 1; p.write_bytes(bytes(b))

    ga2cfg = u1_cfg.make(games()["ga2u"])
    cases = [
        ("game_slot_not_first", swap(0, 1), "Instance JSON bit 4 but is not the first slot"),
        ("game_slot_no_instance_bit", data(lambda b, a: b[0].update(parameters="0x103")), "lacks the Instance JSON bit 4"),
        ("game_slot_not_core_specific", data(lambda b, a: b[0].update(parameters="0x111")), "lacks the core-specific bit 1"),
        ("game_slot_reload_without_full_reload", data(lambda b, a: b[0].update(parameters="0x013")), "without the full-reload bit"),
        ("game_slot_extension", data(lambda b, a: b[0].update(extensions=["bin"])), "first slot must be"),
        ("instance_bit_on_a_rom_slot", data(lambda b, a: b[2].update(parameters="0x118")), "not the first slot"),
        ("save_moved_to_index_5", swap(4, 5), "datatable entry"),
        ("save_wrong_size", data(lambda b, a: b[10].update(size_maximum="0x100")), "slot 10 size_maximum"),
        ("save_init_ff_bit5", data(lambda b, a: b[10].update(parameters="0xA4")), "bit 5"),
        ("save_not_named_from_slot0", data(lambda b, a: b[10].update(parameters="0x80")), "bit 2"),
        ("save_not_nonvolatile", data(lambda b, a: b[10].pop("nonvolatile")), "Save (id 10) must be"),
        ("rom_slot_default_filename", data(lambda b, a: b[2].update(filename="tiles.bin")), "default filename"),
        ("rom_slot_core_specific", data(lambda b, a: b[1].update(parameters="0x10A")), "core-specific"),
        ("rom_slot_reloadable", data(lambda b, a: b[3].update(parameters="0x109")), "reloadable in the core UI (bit 0): only the Game slot"),
        ("rom_slot_wrong_address", data(lambda b, a: b[3].update(address="0x80000000")), "slot 3 address"),
        ("tile_slot_wrong_size", data(lambda b, a: b[2].update(size_maximum="0x200000")), "slot 2 size_maximum"),
        ("cfg_slot_wrong_address", data(lambda b, a: b[6].update(address="0x80000000")), "slot 6 address"),
        ("cfg_slot_wrong_size", data(lambda b, a: b[6].update(size_maximum="0x80")), "slot 6 size_maximum"),
        ("cfg_slot_optional", data(lambda b, a: b[6].update(required=False)), "slot 6 not required"),
        ("cfg_slot_no_size_exact", data(lambda b, a: b[6].pop("size_exact")), "slot 6 size_exact"),
        ("cfg_slot_size_exact_63", data(lambda b, a: b[6].update(size_exact="0x3F")), "slot 6 size_exact"),
        ("rom_slot_size_exact", data(lambda b, a: b[1].update(size_exact="0x200000")), "slot 1 sets size_exact"),
        ("eeprom_default_filename", data(lambda b, a: b[4].update(filename="spidman_eeprom.bin")), "default filename"),
        ("eeprom_default_nonvolatile", data(lambda b, a: b[4].update(nonvolatile=True)), "EEPROM default (id 4) must be"),
        ("extra_slot", data(lambda b, a: a.append({"name": "Extra", "id": 8, "required": False, "parameters": "0x08", "address": "0x80000000"})), "slot order"),
        ("sound_slot_rc1_window", data(lambda b, a: b[7].update(address="0x40000000")), "slot 7 address"),
        ("sound_slot_wrong_size", data(lambda b, a: b[7].update(size_maximum="0x200000")), "slot 7 size_maximum"),
        ("sound_slot_optional", data(lambda b, a: b[7].update(required=False)), "slot 7 not required"),
        ("sound_slot_core_specific", data(lambda b, a: b[7].update(parameters="0x10A")), "slot 7 is core-specific"),
        ("sound_slot_default_filename", data(lambda b, a: b[7].update(filename="sound.bin")), "slot 7 has a default filename"),
        ("sound_slot_before_save", data(lambda b, a: a.insert(4, a.pop(7))), "datatable entry"),
        ("ga2_without_sound", inst("ga2u", lambda i, b: i["data_slots"].remove(b[7])), "instance data slot ids"),
        ("spidman_uses_ga2_sound", inst("spidman", lambda i, b: b[7].update(filename="ga2u_sound.bin")), "also named by ga2u"),
        ("version_changed", lambda d: (d / cd / "core.json").write_text((d / cd / "core.json").read_text().replace(f'"{VERSION}"', '"9.9.9"')), "version"),
        ("info_drops_a_game", lambda d: (d / cd / "info.txt").write_text((d / cd / "info.txt").read_text().replace("Spider-Man - The Videogame", "Spider-Man")), "every supported game"),
        ("description_too_long", lambda d: (d / cd / "core.json").write_text(re.sub(r'"description": "[^"]*"', '"description": "' + "x" * 64 + '"', (d / cd / "core.json").read_text())), "description longer than 63"),
        ("spidman_uses_ga2_cfg", inst("spidman", lambda i, b: b[6].update(filename="ga2u_u1cfg.bin")), "also named by ga2u"),
        ("spidman_cfg_bytes_are_ga2s", cfgfile("spidman", lambda b: ga2cfg), "configuration identity"),
        ("ga2_uses_spidman_tiles", inst("ga2u", lambda i, b: b[2].update(filename="spidman_tiles.bin")), "spidman_tiles.bin is also named by ga2u"),
        ("cfg_check_word_broken", cfgfile("ga2u", lambda b: b[:9] + bytes([b[9] ^ 1]) + b[10:]), "reason 3"),
        ("cfg_truncated", cfgfile("ga2u", lambda b: b[:32]), "not 64"),
        ("cfg_missing", lambda d: (d / COMMON / "spidman_u1cfg.bin").unlink(), "not in the package"),
        ("instance_missing_tiles", inst("ga2u", lambda i, b: i["data_slots"].remove(b[2])), "instance data slot ids"),
        ("instance_names_save", inst("ga2u", lambda i, b: i["data_slots"].append({"id": 10, "filename": "ga2u.sav"})), "never named by an instance"),
        ("instance_names_undeclared_slot", inst("ga2u", lambda i, b: i["data_slots"].append({"id": 8, "filename": "x.bin"})), "not declared"),
        ("instance_data_path", inst("spidman", lambda i, b: i.update(data_path="spidman/")), "data_path"),
        ("instance_core_select", inst("ga2u", lambda i, b: i.update(core_select={"id": 1, "select": True})), "core_select"),
        ("instance_core_select_implicit", inst("spidman", lambda i, b: i.update(core_select={"id": 0, "select": False})), "core_select"),
        ("instance_memory_writes", inst("ga2u", lambda i, b: i.update(memory_writes=[{"address": "0x60000000", "data": "0x0"}])), "memory_writes"),
        ("instance_subfolder_name", inst("ga2u", lambda i, b: b[1].update(filename="ga2u/ga2u_main.bin")), "flat ASCII"),
        ("instance_missing", lambda d: (d / INST / iname("spidman")).unlink(), "no instance file"),
        ("alien3_no_eeprom_default", inst("alien3", lambda i, b: i["data_slots"].remove(b[4])), "instance data slot ids"),
        ("alien3j_uses_world_eeprom", inst("alien3j", lambda i, b: b[4].update(filename="alien3_eeprom.bin")), "must be alien3j_eeprom.bin"),
        ("ga2_gains_eeprom_default", inst("ga2", lambda i, b: i["data_slots"].append({"id": 4, "filename": "ga2_eeprom.bin"})), "instance data slot ids"),
        ("instance_in_common", move(INST + "/" + iname("ga2u"), COMMON + "/" + iname("ga2u")), "unexpected file"),
        ("instance_extra", put(f"{INST}/ga2u.json", (stage / INST / iname("ga2u")).read_bytes()), "unexpected file"),   # an obsolete short-name instance file
        ("rom_included", put(f"{COMMON}/ga2u_main.bin", bytes(2 << 20)), "ROM-like"),
        ("variant_missing", lambda d: (d / INST / u1_pkg.variant_name("sonic_enr")).unlink(), "R1 missing file"),
        ("variant_names_parents_main", lambda d: (d / INST / u1_pkg.variant_name("sonic_en")).write_text((d / INST / u1_pkg.variant_name("sonic_en")).read_text().replace("sonic_en_main.bin", "sonic_main.bin")), "R4V sonic_en"),
        ("variant_own_cfg", lambda d: (d / INST / u1_pkg.variant_name("sonic_enr")).write_text((d / INST / u1_pkg.variant_name("sonic_enr")).read_text().replace("sonic_u1cfg.bin", "sonicp_u1cfg.bin")), "R4V sonic_enr"),
        ("variant_on_a3", lambda d: (d / INST / u1_pkg.variant_name("sonic_en")).write_text((d / INST / u1_pkg.variant_name("sonic_en")).read_text().replace('"id": 0,', '"id": 1,', 1)), "R4V sonic_en"),
        ("variant_readme_unlisted", lambda d: (d / COMMON / "README.txt").write_text((d / COMMON / "README.txt").read_text().replace("sonic_enr_main.bin", "sonic_xxx_main.bin")), "R4V sonic_enr"),
        ("readme_missing_rom_name", lambda d: (d / COMMON / "README.txt").write_text("no names\n"), "not described"),
        ("extra_bitstream", lambda d: (d / cd / "core.json").write_text(__import__("json").dumps({"core": {**__import__("json").loads((d / cd / "core.json").read_text())["core"],
            "cores": __import__("json").loads((d / cd / "core.json").read_text())["core"]["cores"] + [{"name": "b", "id": 7, "filename": "b.rbf_r"}]}}, indent=2)), "R2 core.json cores"),
        ("platform_mismatch", lambda d: (d / cd / "core.json").write_text((d / cd / "core.json").read_text().replace(f'"{PLATFORM}"', '"ga2rc1"', 1)), "platform_ids"),
        ("operator_persisted", lambda d: (d / cd / "interact.json").write_text((d / cd / "interact.json").read_text().replace('"persist": false', '"persist": true')), "R9"),
        ("operator_address", lambda d: (d / cd / "interact.json").write_text((d / cd / "interact.json").read_text().replace("0x90000000", "0x80000000")), "R9"),
        ("operator_default_on", lambda d: (d / cd / "interact.json").write_text((d / cd / "interact.json").read_text().replace('"defaultval": 0', '"defaultval": 1')), "R9"),
        ("operator_missing", lambda d: (d / cd / "interact.json").write_text('{"interact": {"magic": "APF_VER_1", "variables": [], "messages": []}}'), "R9"),
        ("mouse_speed_address", lambda d: (d / cd / "interact.json").write_text((d / cd / "interact.json").read_text().replace("0x90000004", "0x90000008")), "R9"),
        ("mouse_speed_not_persisted", lambda d: (d / cd / "interact.json").write_text((d / cd / "interact.json").read_text().replace('"persist": true', '"persist": false')), "R9"),
        ("mouse_speed_masked", lambda d: (d / cd / "interact.json").write_text((d / cd / "interact.json").read_text().replace('"address": "0x90000004",', '"address": "0x90000004",\n        "mask": "0x00000003",')), "R9"),
        ("mx_address", lambda d: (d / cd / "interact.json").write_text((d / cd / "interact.json").read_text().replace('"address": "0x90000008"', '"address": "0x9000000C"')), "R9"),
        ("mx_not_persisted", lambda d: (d / cd / "interact.json").write_text(__import__("re").sub(r'("Controller 1 \+ mouse"[\s\S]*?"persist": )true', r'\g<1>false', (d / cd / "interact.json").read_text())), "R9"),
        ("mx_default_flipped", lambda d: (d / cd / "interact.json").write_text(__import__("re").sub(r'("Controller 1 \+ mouse"[\s\S]*?"defaultval": )(\d)', lambda m: m.group(1) + str(1 - int(m.group(2))), (d / cd / "interact.json").read_text())), "R9"),
        ("mx_options_swapped", lambda d: (d / cd / "interact.json").write_text((d / cd / "interact.json").read_text().replace('"name": "Plays P2"', '"name": "TMP"').replace('"name": "Shares P1"', '"name": "Plays P2"').replace('"name": "TMP"', '"name": "Shares P1"')), "R9"),
        ("mx_missing", lambda d: (d / cd / "interact.json").write_text(__import__("json").dumps({"interact": {**__import__("json").loads((d / cd / "interact.json").read_text())["interact"], "variables": __import__("json").loads((d / cd / "interact.json").read_text())["interact"]["variables"][:2]}})), "R9"),
        ("mouse_speed_default_fast", lambda d: (d / cd / "interact.json").write_text(__import__("re").sub(r'("Mouse speed"[\s\S]*?"defaultval": )0', r'\g<1>2', (d / cd / "interact.json").read_text())), "R9"),
        ("input_mapping_changed", lambda d: (d / cd / "input.json").write_text((d / cd / "input.json").read_text().replace("pad_btn_x", "pad_btn_l")), "mappings"),
        ("rbf_r_flipped_bit", flip, "NOT the bit-reversal"),
        ("missing_icon", lambda d: (d / cd / "icon.bin").unlink(), "missing file"),
    ]
    if RELEASE:
        cases += [
            ("license_missing", lambda d: (d / cd / "LICENSE.txt").unlink(), "missing file: Cores/mmnbass.System32/LICENSE.txt"),
            ("license_truncated", lambda d: (d / cd / "LICENSE.txt").write_bytes((d / cd / "LICENSE.txt").read_bytes()[:-200]), "complete GNU GPL v3"),
            ("notices_missing", lambda d: (d / cd / "THIRD_PARTY_NOTICES.txt").unlink(), "missing file: Cores/mmnbass.System32/THIRD_PARTY_NOTICES.txt"),
            ("notices_t80_condition_dropped", lambda d: (d / cd / "THIRD_PARTY_NOTICES.txt").write_text((d / cd / "THIRD_PARTY_NOTICES.txt").read_text().replace(
                "Redistributions in synthesized form must reproduce the above copyright\nnotice", "Redistributions in synthesized form may reproduce the above copyright\nnotice")), "verbatim T80"),
            ("notices_t80_disclaimer_dropped", lambda d: (d / cd / "THIRD_PARTY_NOTICES.txt").write_text((d / cd / "THIRD_PARTY_NOTICES.txt").read_text().replace(
                "POSSIBILITY OF SUCH DAMAGE.", "")), "verbatim T80"),
            ("notices_sorgelig_dropped", lambda d: (d / cd / "THIRD_PARTY_NOTICES.txt").write_text((d / cd / "THIRD_PARTY_NOTICES.txt").read_text().replace(
                "Copyright (c) 2018 Sorgelig", "")), "copyright line"),
            ("notices_t80_reg_year", lambda d: (d / cd / "THIRD_PARTY_NOTICES.txt").write_text((d / cd / "THIRD_PARTY_NOTICES.txt").read_text().replace(
                "Copyright (c) 2002 Daniel Wallner", "Copyright (c) 2001-2002 Daniel Wallner")), "T80 T80_Reg.vhd"),
            ("notices_mit_dropped", lambda d: (d / cd / "THIRD_PARTY_NOTICES.txt").write_text((d / cd / "THIRD_PARTY_NOTICES.txt").read_text().replace(
                "Copyright (c) 2022 Adam Gastineau", "")), "verbatim MIT"),
            ("notices_no_source_url", lambda d: (d / cd / "THIRD_PARTY_NOTICES.txt").write_text((d / cd / "THIRD_PARTY_NOTICES.txt").read_text().replace(
                SOURCE_URL, "the project page")), "source address"),
            ("updaters_missing", lambda d: (d / cd / "updaters.json").unlink(), "missing file: Cores/mmnbass.System32/updaters.json"),
            ("updaters_codex_dropped", lambda d: (d / cd / "updaters.json").write_text('{"plugins": ["https://github.com/mmnbass/pocket-plugin-System32"], "declare_ai": ["Claude Code"]}\n'), "R8 updaters.json is not exactly"),
            ("updaters_plugin_dropped", lambda d: (d / cd / "updaters.json").write_text('{"declare_ai": ["Claude Code", "OpenAI Codex"]}\n'), "R8 updaters.json is not exactly"),
            ("updaters_plugin_url_noncanonical", lambda d: (d / cd / "updaters.json").write_text('{"plugins": ["https://github.com/mmnbass/pocket-plugin-System32/"], "declare_ai": ["Claude Code", "OpenAI Codex"]}\n'), "R8 updaters.json is not exactly"),
            ("updaters_plugin_not_a_list", lambda d: (d / cd / "updaters.json").write_text('{"plugins": "https://github.com/mmnbass/pocket-plugin-System32", "declare_ai": ["Claude Code", "OpenAI Codex"]}\n'), "R8 updaters.json is not exactly"),
            ("updaters_null", lambda d: (d / cd / "updaters.json").write_text('null\n'), "R8 updaters.json is not exactly"),   # V040-PUB r1 #2
            ("updaters_invalid_json", lambda d: (d / cd / "updaters.json").write_text('{"declare_ai": ["Claude Code", "OpenAI Codex"]\n'), "R8 updaters.json is not valid JSON"),
            ("label_game_specific", lambda d: (d / cd / "input.json").write_text((d / cd / "input.json").read_text().replace('"Button 1"', '"Button 1 (Attack)"')), "game-neutral"),
        ]
    if DUAL:
        def flip_a3(d):
            p = d / cd / "a3.rbf_r"; b = bytearray(p.read_bytes()); b[100] ^= 1; p.write_bytes(bytes(b))
        cases += [
            ("dual_large_extra_file", lambda d: (d / cd / "a3x.rbf_r").write_bytes(b"x" * ((1 << 20) + 17)), "larger than 1 MiB"),
            ("dual_a3_missing", lambda d: (d / cd / "a3.rbf_r").unlink(), "missing file: Cores/mmnbass.System32/a3.rbf_r"),
            ("dual_a3_flipped_bit", flip_a3, "a3.rbf_r is NOT the bit-reversal"),
            ("dual_a3_equals_std", lambda d: (d / cd / "a3.rbf_r").write_bytes((d / cd / "bitstream.rbf_r").read_bytes()), "identical"),
            ("dual_one_core", lambda d: (d / cd / "core.json").write_text(__import__("re").sub(r',\s*\{\s*"name": "alien3"[^}]*\}', "", (d / cd / "core.json").read_text())), "R2 core.json cores"),
            ("dual_core_ids_swapped", lambda d: (d / cd / "core.json").write_text((d / cd / "core.json").read_text().replace('"id": 1', '"id": 9').replace('"id": 0', '"id": 1').replace('"id": 9', '"id": 0')), "R2 core.json cores"),
            ("dual_alien3_on_std", inst("alien3", lambda i, b: i.update(core_select={"id": 0, "select": True})), "core_select"),
            ("dual_alien3j_implicit", inst("alien3j", lambda i, b: i.update(core_select={"id": 1, "select": False})), "core_select"),
            ("dual_std_on_a3", inst("sonic", lambda i, b: i.update(core_select={"id": 1, "select": True})), "core_select"),
            ("dual_mx_default_std", lambda d: (d / cd / "interact.json").write_text(__import__("re").sub(r'("Controller 1 \+ mouse"[\s\S]*?"defaultval": )1', r'\g<1>0', (d / cd / "interact.json").read_text())), "R9"),
        ]
    if TRIPLE:
        def flip_fx(d):
            p = d / cd / "fx.rbf_r"; b = bytearray(p.read_bytes()); b[100] ^= 1; p.write_bytes(bytes(b))
        ia = lambda d: (d / cd / "interact.json")
        cases += [
            ("triple_fx_missing", lambda d: (d / cd / "fx.rbf_r").unlink(), "missing file: Cores/mmnbass.System32/fx.rbf_r"),
            ("triple_fx_flipped_bit", flip_fx, "fx.rbf_r is NOT the bit-reversal"),
            ("triple_fx_equals_a3", lambda d: (d / cd / "fx.rbf_r").write_bytes((d / cd / "a3.rbf_r").read_bytes()), "identical"),
            ("triple_fx_core_dropped", lambda d: (d / cd / "core.json").write_text(re.sub(r',\s*\{\s*"name": "fx"[^}]*\}', "", (d / cd / "core.json").read_text())), "R2 core.json cores"),
            ("triple_svf_on_std", inst("svf", lambda i, b: i.update(core_select={"id": 0, "select": True})), "core_select"),
            ("triple_darkedge_on_a3", inst("darkedge", lambda i, b: i.update(core_select={"id": 1, "select": True})), "core_select"),
            ("triple_holo_shipped", put(f"{INST}/Holosseum (US, Rev A).json", (stage / INST / iname("svf")).read_bytes()), "unexpected file"),
            ("triple_fx_cfg_bytes_are_svfs", cfgfile("brival", lambda b: (stage / COMMON / "svf_u1cfg.bin").read_bytes()), "configuration identity"),
            ("triple_fx_cfg_missing", lambda d: (d / COMMON / "dbzvrvs_u1cfg.bin").unlink(), "not in the package"),
            ("triple_info_drops_fx", lambda d: (d / cd / "info.txt").write_text((d / cd / "info.txt").read_text().replace("Dark Edge", "DE")), "every supported game"),
            ("triple_op_diag_shipped", lambda d: ia(d).write_text(json.dumps({"interact": {**json.loads(ia(d).read_text())["interact"], "variables": json.loads(ia(d).read_text())["interact"]["variables"] + [
                {"name": "Op diagnostic", "id": 6, "type": "check", "enabled": True, "persist": False, "address": "0x90000014", "defaultval": 0, "value": 1, "value_off": 0}]}}, indent=2)), "R9"),
            ("triple_op_service_value", lambda d: ia(d).write_text(ia(d).read_text().replace('"value": 2', '"value": 3')), "R9"),
            ("triple_op_entries_missing", lambda d: ia(d).write_text(json.dumps({"interact": {**json.loads(ia(d).read_text())["interact"], "variables": json.loads(ia(d).read_text())["interact"]["variables"][:3]}}, indent=2)), "R9"),
            ("triple_labels_v031", lambda d: (d / cd / "input.json").write_text((d / cd / "input.json").read_text().replace("Btn 5 / Service", "Service (operator buttons on)")), "game-neutral"),
        ]
    for name, edit, want in cases:
        dst = work / f"neg_{name}"; shutil.copytree(stage, dst)
        before = {p: p.read_bytes() for p in dst.rglob("*") if p.is_file()}
        try:
            edit(dst)
            after = {p: p.read_bytes() for p in dst.rglob("*") if p.is_file()}
            if after == before: raise ValueError("the tamper changed no file")
        except Exception as ex:                                   # noqa: BLE001
            print(f"NEGATIVE {name}: tamper did not apply ({ex!r})"); ok = False; continue
        e = validate(dst, fake, fake_a3 if DUAL else None, fake_fx if TRIPLE else None)
        hit = any(want in x for x in e)
        print(f"NEGATIVE {name}: {'FAILS as required' if hit else 'NOT CAUGHT'}  ({next((x for x in e if want in x), e[0] if e else 'no error')[:150]})")
        ok &= hit
    # R9 against the RTL (Codex A3-MXFIX r1 #6): an attribute that disagrees with the initialiser, in the layouts Verilog allows
    global RTL
    rtl0 = RTL; t0 = rtl0.read_text(); nr = 0
    dm = re.search(r"\n([ \t]*)(?:\(\*[^\n]*?\*\)\s*)?reg\s*mx_74\s*=\s*1'b(\d)\s*;[^\n]*", t0)
    if not dm:
        print("NEGATIVE rtl_*: mx_74's declaration not found"); ok = False
    else:
        v = int(dm.group(2)); wrong = "LOW" if v else "HIGH"
        for name, decl in (("rtl_attr_line_above", f'(* altera_attribute="-name POWER_UP_LEVEL {wrong}" *)\n    reg mx_74 = 1\'b{v};'),
                           ("rtl_attr_spaces", f'(*  altera_attribute =  "-name POWER_UP_LEVEL {wrong}"  *)   reg   mx_74   =   1\'b{v} ;'),
                           ("rtl_attr_two_lines", f'(* altera_attribute = "-name POWER_UP_LEVEL {wrong}" *)\n    // configuration value\n    reg mx_74 = 1\'b{v};'),
                           ("rtl_attr_block_comment", f'(* altera_attribute = "-name POWER_UP_LEVEL {wrong}" *)\n    /* persisted; applies on first load */\n    reg mx_74 = 1\'b{v};')):
            nr += 1
            f = work / f"{name}.sv"; f.write_text(t0[:dm.start()] + "\n    " + decl + t0[dm.end():])
            RTL = f
            try:
                e = validate(stage, fake, fake_a3 if DUAL else None, fake_fx if TRIPLE else None)
            finally:
                RTL = rtl0
            hit = any("disagrees with its initialiser" in x for x in e)
            print(f"NEGATIVE {name}: {'FAILS as required' if hit else 'NOT CAUGHT'}  ({next((x for x in e if 'disagrees' in x), e[0] if e else 'no error')[:150]})")
            ok &= hit
    if DUAL:   # Codex V030-PUB r1 #8: a std-only menu-address change, and an a3 attribute removed while its initialiser stays
        global RTL_STD
        s0 = RTL_STD; ts = s0.read_text(); f = work / "rtl_std_op_address.sv"
        f.write_text(ts.replace("bridge_addr == 32'h90000000) op_74", "bridge_addr == 32'h90000010) op_74")); RTL_STD = f
        try:
            e = validate(stage, fake, fake_a3, fake_fx if TRIPLE else None)
        finally:
            RTL_STD = s0
        hit = f.read_text() != ts and any("op_74's bridge address differs" in x for x in e); nr += 1
        print(f"NEGATIVE rtl_std_op_address: {'FAILS as required' if hit else 'NOT CAUGHT'}"); ok &= hit
        for reg in ("mx_74", "ms_74"):
            f = work / f"rtl_attr_removed_{reg}.sv"
            t1 = re.sub(r'\(\*\s*altera_attribute\s*=\s*"-name POWER_UP_LEVEL \w+"\s*\*\)\s*(reg\s*(?:\[1:0\]\s*)?' + reg + r'\b)', r"\1", t0, count=1)
            f.write_text(t1); RTL = f
            try:
                e = validate(stage, fake, fake_a3, fake_fx if TRIPLE else None)
            finally:
                RTL = rtl0
            hit = t1 != t0 and any(f"{reg} has no POWER_UP_LEVEL" in x for x in e); nr += 1
            print(f"NEGATIVE rtl_attr_removed_{reg}: {'FAILS as required' if hit else 'NOT CAUGHT'}"); ok &= hit
        nr += 2   # dual_rbf_args_swapped, dual_no_std_rbf
    print(f"SELFTEST: {'PASS' if ok else 'FAIL'} (positive + {len(cases) + nr} negative controls)")
    return 0 if ok else 1


if __name__ == "__main__":
    a = sys.argv[1:]
    if "--upstream" in a:
        UPSTREAM[0] = Path(a[a.index("--upstream") + 1]).expanduser().resolve(); os.environ["S32_UPSTREAM"] = str(UPSTREAM[0])
    elif os.environ.get("S32_UPSTREAM"):
        UPSTREAM[0] = Path(os.environ["S32_UPSTREAM"])
    if len(a) >= 2 and a[0] == "--selftest":
        sys.exit(selftest(a[1]))
    if not a or a[0].startswith("--"):
        sys.exit(__doc__)
    rbf = a[a.index("--rbf") + 1] if "--rbf" in a else None
    rbf_a3 = a[a.index("--rbf-a3") + 1] if "--rbf-a3" in a else None
    rbf_fx = a[a.index("--rbf-fx") + 1] if "--rbf-fx" in a else None
    errs = validate(a[0], rbf, rbf_a3, rbf_fx)
    for x in errs:
        print("FAIL:", x)
    print("VALIDATION", "FAILED" if errs else "PASSED", f"({len(errs)} problem(s))")
    sys.exit(1 if errs else 0)
