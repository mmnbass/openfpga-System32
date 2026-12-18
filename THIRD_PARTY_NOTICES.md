# Third-party notices

Sega System 32 for Analogue Pocket (`mmnbass.System32`). Files written for this project are licensed GPL-3.0-or-later (`LICENSE`).
Third-party material keeps its own terms, listed below. Nothing here is relabelled.

No ROM or BIOS images are included. Users make the ROM images from their own MAME ROM sets with
`tools/build_roms.py`. That tool contains only layouts, CRC32 values and SHA-256 hashes, no ROM data.

Game-derived values (not ROM images): `experiments/D2-pocket-top/rtl/derived/wc_v25_stub_hw.sv`, compiled into `bitstream.rbf_r`, holds
18 numeric bytes that Golden Axe's sound / protection microcontroller leaves in the shared RAM (a 16-byte stage-start table and 2
bytes), taken from a MAME dump; the core answers the main CPU with them in place of that microcontroller. The microcontroller's
48-byte handshake text is not included: from v0.3.0 the core reads it at load time from your own main ROM image
(`experiments/U1-universal/rtl/u1_v25_text.sv`). The ROM checksums in the build tools and configuration files only verify the user's
own files. The upstream snapshot keeps three small test items of its own (SegaSonic stage order, a Golden Axe V25 trace with its
handshake text redacted, a 4-byte MRA patch); none is compiled.

In `a3.rbf_r` and `fx.rbf_r` the Golden Axe block is disabled (`has_v25` is a constant 0); its 18 bytes may still be present there.
The protection responders of the games added in v0.4.0 (upstream `references/s32/rtl/prot/s32_prot.sv`, compiled into `fx.rbf_r`)
are behavioural: the Burning Rival and The J.League 1994 responders read their tables from the user's own ROM at run time, and the
Dark Edge and Dragon Ball Z: V.R. V.S. responders move or update values in the game's work RAM using work-RAM addresses and a few
small constants. None holds game data.

## Upstream System 32 core (`references/s32`, git submodule, modified)

| | |
| --- | --- |
| Project | Sega System 32 MiSTer core by **Meathax** (originally `github.com/meathax/s32`; unavailable since about 2026-11-05) |
| Pinned upstream commit | `accd644d139eb74110668b004abe2b48d8e4b07c` (author meathax, 2026-10-16) |
| Snapshot | branch `upstream/s32-accd644` of this repository, commit `2b9c265d6278440fcbefe107773d1dd62b257791`: one commit whose tree is the tree of `accd644` (git tree `1f410d4ad0418c15c450e127df60e06bcb25ae1e`) with exactly one file removed: `verif/modelsim_romboot/dump80.png`, a simulation screenshot of game graphics that nothing builds or reads. Every other upstream file, including every copyright and licence notice, is byte-for-byte unchanged and nothing is added (snapshot tree `d06cd5281ce6fc956c000136f209df99e3123348`). It keeps the upstream author and date. The upstream history is not included |
| Modification (v0.3.0, O5) | commit `e967d72d408d3ac4ec1b1343ed6bd116337bc671` (tree `d567ec30adab329240fae176859d6b801b8d3225`), a child of `2b9c265d` on the same branch: five files change so that the source no longer quotes the V25 handshake texts (the HLE fallback's `wake_ga2` / `wake_arf` tables become placeholders, two benches and one trace follow). Each modified file carries a dated notice naming its `accd644` blob; every other file is unchanged. Record, with each file's original and modified blob: `references-patches/s32/README.md`. `2b9c265d` stays the source of v0.1.0 and v0.2.0 |
| Licence | GNU GPL v3 (`references/s32/LICENSE`) |

The upstream README's License and Credits sections apply in full. The upstream files this core's build compiles are:

| Upstream files in the build | Licence / notice |
| --- | --- |
| `rtl/s32_pkg.sv`, `rtl/cpu/v60/s32_v60_bus.sv`, `rtl/audio/s32_{audio_ce,audio_mix,multipcm,rf5c68}.sv`, `rtl/video/s32_*.sv` (video, tilemap, mixer, palette, VRAM, line buffers, retime, lightgun overlay), `rtl/io/s32_{io,lightgun,jpark_gun_gain}.sv`, `rtl/mem/s32_sdram_write_mux2.sv`, `rtl/prot/s32_prot.sv` | GPL-3.0 (Meathax) |
| `rtl/cpu/v25/` (V25 wrapper and **s80x86** by Jamie Iles) | GPL-3.0-or-later (`rtl/cpu/v25/s80x86/COPYING`) |
| `rtl/audio/jt12/` (**JT12** by Jose Tejada Gomez / Jotego) | GPL-3.0 (`rtl/audio/jt12/LICENSE`) |
| `rtl/audio/T80/` (**T80** Z80 by Daniel Wallner, MikeJ, TobiFlex, Sean Riddle, Sorgelig and others) | BSD-style terms in each file's header |
| `rtl/io/s32_driving_controls.sv` (adapted from meathax/s32multi) | GPL-3.0 |
| `rtl/io/s32_guncon_snac.sv` (transport reference from misteraddons/SYSTEM11_MiSTer) | donor GPL-2.0-or-later; attribution retained in the file; the file remains in the GPLv3 core |
| `rtl/crt_adjust.sv` (from rmonic79 / asturur MiSTer-CRT-Adjust) | GPL-3.0-or-later; provenance in `verif/donors/README.md` |

### Files derived from upstream, in this repository

The following are upstream files with documented, minimal patches. Each carries a header naming the upstream file, the pinned commit and
the change. They remain GPL-3.0.

- `experiments/D2-pocket-top/rtl/derived/` and `experiments/U1-universal/rtl/derived/`: the `*_d2*` / `*_univ` / `*_rel` / `*_u1` copies,
  generated by `experiments/D2-pocket-top/make_d2_derived.py` and `experiments/U1-universal/{univ_derive,rel_derive,u1_sprite_derive}.py`
  from `references/s32`, and the two build-profile tops `d2_core_top_std.sv` / `d2_core_top_a3.sv`, generated by
  `experiments/U1-universal/prof_derive.py` from `d2_core_top_rel.sv`.
- `experiments/P1-pocket-top/rtl/sim_variants/s32_core_p1.sv`, generated by `experiments/P1-pocket-top/make_core_variant_p1.py` from
  `references/s32/rtl/s32_core.sv` (the base of the `s32_core_d2*` copies).
- `experiments/SP-sprite-path/rtl/derived/sp_sdram.sv`, derived from `references/s32/rtl/mem/sdram.sv`.
- `experiments/M1-functional/ref/` (`v60_ref.py`, `compare.py`, `gen_diff_program.py`): copies of `references/s32/verif/cosim/`
  (test references; not part of the bitstream).

## Analogue Pocket openFPGA framework (core template; fetched by the build)

The build fetches Analogue's core template from `https://github.com/open-fpga/core-template` at the pinned revision `da3a021b1eaf742604d86d8dc9b33a6666263e6a` (v1.3.0). Its `src/fpga/apf/` files and `src/fpga/core/core_bridge_cmd.v` go into the bitstream. The template is not included here, except two APF files in modified form (next section).

- **No repository licence:** the template has no LICENSE file at that revision. Its README has a "Legal" note about the development
  programme.
- **APF files** (`apf_top.v`, `common.v`, `io_bridge_peripheral.v`, `io_pad_controller.v` and others): each carries Analogue Enterprises
  Limited's "Software License Agreement". It licenses the APF for creating applications for Analogue's products, refers to the
  Analogue EULA, and states that where use of the APF requires the MIT License or the GNU General Public License, the terms of those
  licences prevail over inconsistent APF terms.
- **Megafunction wrappers** generated by Intel Quartus (`mf_*.v`): Intel's notices are in their headers.
- **This repository's `core_top`** (`experiments/U1-universal/rtl/derived/d2_core_top_rel.sv`): its port list and safe pin defaults
  follow the template's `core_top.v` skeleton. The rest is this project's code.

## Analogue Pocket Framework (APF) files, modified (v0.3.0)

Two files of Analogue's core template (open-fpga/core-template `da3a021b1eaf742604d86d8dc9b33a6666263e6a`, v1.3.0) are
distributed here with an ADDITIVE modification, for the release configuration only. Analogue's licence header (the APF Software
License Agreement and the Analogue EULA, https://www.analogue.link/pocket-eula; where the GNU GPL or MIT licence applies and is
inconsistent with those terms, the GPL or MIT terms prevail) is kept unchanged at the top of each file. The inserted lines are
marked `mmnbass` and dated 2026-11-30. Every other APF file is used unmodified, from the pinned template.

| File here | Original (template `da3a021`) | Original SHA-256 | Changes |
| --- | --- | --- | --- |
| `experiments/D2-pocket-top/pocket/apf_overlay/io_pad_controller.v` | `src/fpga/apf/io_pad_controller.v` | `70cda74a...` | + output `cont_poll_done` (a toggle with the cont4_trig write of a completed poll), 7 added lines (5 comment) |
| `experiments/D2-pocket-top/pocket/apf_overlay/apf_top.v` | `src/fpga/apf/apf_top.v` | `6c24aa45...` | + the wire and two port connections passing it to core_top, 5 added lines (2 comment) |

The exact diffs are `apf_overlay/*.patch`; `experiments/D2-pocket-top/pocket/apf_overlay/OVERLAY.md` documents the purpose and the
checks. No template line is changed or removed.

## MIT-licensed openFPGA helpers by Adam Gastineau (agg23)

These are copied unchanged, except where noted, with their MIT licence text kept in the file. They came by way of the author's earlier
Analogue Pocket core.

| File | Upstream | Change |
| --- | --- | --- |
| `experiments/P1-pocket-top/rtl/third_party/data_loader.sv` | agg23 openFPGA examples | none (one provenance line added) |
| `experiments/D2-pocket-top/rtl/third_party/sound_i2s.sv` | agg23 openFPGA-SNES / examples | none (provenance header added) |
| `experiments/D2-pocket-top/rtl/third_party/sync_fifo.sv` | agg23 openFPGA-SNES / examples | dcfifo `use_eab` "ON" -> "OFF" (stated in its header) |

## Platform artwork photograph

`Platforms/_images/segas32.bin` is made from "Sega astro city candy cab.jpg" by "The real dog god" on Wikimedia Commons
(https://commons.wikimedia.org/wiki/File:Sega_astro_city_candy_cab.jpg), which its author released into the public domain. The
photograph, the composed master image and the conversion scripts are in `experiments/U1-universal/pkg_rel/artwork/` (see `SOURCE.md`
there). The "Sega / System 32" lettering was rendered with Helvetica Neue; only the resulting pixels are included, not the font.

## Tools used to build, not distributed

- Intel Quartus Prime Lite 25.1std.0, via the `ghcr.io/nikleberg/quartus` images pinned in `experiments/V2-datapath-floor/toolchain.json` (key `pocket`; key `de10`, `raetro/quartus:17.1`, is an earlier research board): Intel's terms.
- Python 3 (PSF licence). Verilator (LGPL-3.0 / Artistic-2.0) is used for simulation only.

## Trademarks

Sega, System 32, Astro City and Golden Axe are trademarks of Sega Corporation. Spider-Man is a trademark of Marvel. Alien3 is a trademark of its
respective owner. Analogue and Analogue Pocket are trademarks of Analogue Enterprises Limited. These names are used only to identify the hardware and games. This project is not affiliated
with or endorsed by any of them.
