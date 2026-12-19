# Sega System 32 for Analogue Pocket

[![Support on Ko-fi](https://img.shields.io/badge/Ko--fi-support%20this%20project-FF5E5B?logo=ko-fi&logoColor=white)](https://ko-fi.com/mmnbass)

An openFPGA core for the Analogue Pocket that runs the following Sega System 32 arcade games:

| Game | Versions (MAME set) |
| --- | --- |
| **Golden Axe: The Revenge of Death Adder** | World, Rev B (`ga2`); US, Rev A (`ga2u`); Japan (`ga2j`) |
| **Spider-Man: The Videogame** | World (`spidman`); US, Rev A (`spidmanu`); Japan (`spidmanj`) |
| **SegaSonic the Hedgehog** | Japan, Rev C (`sonic`); Japan, prototype (`sonicp`) |
| **Alien3: The Gun** | World (`alien3`); US, Rev A (`alien3u`); Japan (`alien3j`) |
| **Super Visual Football: European Sega Cup** | Rev A (`svf`); original (`svfo`) |
| **Super Visual Soccer: Sega Cup** | US, Rev A (`svs`) |
| **The J.League 1994** | Japan, Rev A (`jleague`); Japan (`jleagueo`) |
| **Dark Edge** | World (`darkedge`); Japan (`darkedgej`) |
| **Burning Rival** | World (`brival`); Japan (`brivalj`) |
| **Dragon Ball Z: V.R. V.S.** | Japan, Rev A (`dbzvrvs`) |

You choose the game at launch with its Game file, named by its full title and version, for example
`Golden Axe - The Revenge of Death Adder (US, Rev A).json`.

**Current release: v0.4.1.**

## Status

- **Golden Axe, Spider-Man and SegaSonic (all eight sets):** build through the ROM plugin and play on hardware (Analogue Pocket
  with the Dock). Two-player play is verified on hardware for Golden Axe, Spider-Man and SegaSonic the Hedgehog (Rev C).
  
- **Alien3: The Gun (new in v0.3.0):** all three regional versions have been tested on Analogue Pocket hardware. The core supports
  D-pad, analog controller and Dock USB mouse aiming, including two-player configurations.
  
- **SegaSonic the Hedgehog on the Dock (new in v0.3.1):** analog sticks and a USB mouse or trackball control the trackball, tested on
  Analogue Pocket hardware with DualSense controllers and a USB mouse, including three-player play.
  
- **Super Visual Football / Soccer, The J.League 1994, Dark Edge, Burning Rival and Dragon Ball Z: V.R. V.S. (new in v0.4.0, ten
  sets):** tested on Analogue Pocket hardware with the Dock, in two test builds. The second carries the released `fx.rbf_r`; the
  first differed only in how L / R reach the operator menu. Every set reached gameplay and took a coin from each controller.
  Two-player controls were checked in Dark Edge, Burning Rival, Dragon Ball Z, Super Visual Football, Super Visual Soccer and
  The J.League 1994 (one version each); the operator menu and coin chute settings in Dark Edge, Burning Rival, Dragon Ball Z and the
  soccer games; operator settings kept across a power cycle in Dark Edge (World), Burning Rival (World), Dragon Ball Z and one soccer
  game. Golden Axe and Alien3 were re-checked with the released build.
  
- **SegaSonic the Hedgehog English Restoration (new in v0.4.1):** two optional entries, *SegaSonic the Hedgehog (English
  Restoration)* and *(English Restoration, SatAM Robotnik)*, next to the unchanged Japanese ones. The ROM builder makes their program
  images from your own rev. C set by switching on the English dialogue (and, in the second, the Western Robotnik graphics) left
  unused in that ROM (see Credits). They are restored localization variants, not dumps of an official international release. The
  original Japanese voice audio is retained. Each entry keeps its own save; tiles, sprites, sound and bitstream are rev. C's. Sonic,
  Ray and Mighty, their animations and the gameplay are unchanged. The SatAM entry shows Robotnik instead of Eggman (booth,
  cutscenes, game over, island map, ending) and its water-explosion line names Robotnik. Both entries boot and play on hardware;
  controls, multiplayer and the operator settings are rev. C's, with the same configuration. Not observed in testing: the ending's
  text boxes, the final control room and the island map.
  
- **Three or four players:** three-player SegaSonic the Hedgehog has been played on hardware (v0.3.1); other three- and
  four-player set-ups are validated in simulation, not yet on hardware. Community testing is welcome.
  
- **Operator settings:** each game's own operator (test) menu is reachable from the core menu, so cabinet size and coin chutes
  (common or individual) can be set as on the original board; the core follows them. Every set starts with its own factory settings.
  
- **High scores:** kept between sessions in Spider-Man, SegaSonic the Hedgehog (Rev C) and Alien3: The Gun (its TOP 15 ranking),
  verified on hardware. Dark Edge and Burning Rival keep their ranking in the save through the same mechanism; that is verified
  in simulation (save and restore), not yet observed on hardware. Golden Axe and the SegaSonic prototype keep no high-score table
  of their own; none has been found in the soccer games or Dragon Ball Z.
  
- **Other System 32 games:** Not currently supported, but under active investigation.

## Installing

1. **Install the core.**
  
   **With pupdate or Pocket Sync:** install or update Sega System 32 (`mmnbass.System32`) from the
   openFPGA Library like any other core, then continue with step 2.

   **By hand:** unzip `mmnbass.System32_0.4.1.zip`, then copy the folders inside it (`Cores`, `Platforms`, `Assets`)
   onto the root of the SD card, **merging** them with the folders already there. Never replace the existing `Cores`,
   `Platforms` or `Assets` folders: that deletes your other cores and their files. On macOS, hold Option while you drag the
   folders onto the card and choose **Merge** (never **Replace**). On Windows and Linux, the file manager merges folders when
   you copy them; if it asks about individual files, replacing those is fine. The zip adds:

   - `Cores/mmnbass.System32/`
   - `Platforms/segas32.json` and `Platforms/_images/segas32.bin`
   - `Assets/segas32/common/`: the README and every set's configuration file (`<set>_u1cfg.bin`)
   - `Assets/segas32/mmnbass.System32/`: one Game file per set

2. **Make the ROM images** from your own MAME ROM sets. They are not included and never will be. You supply the set zips you
   have (`ga2.zip`, `ga2u.zip`, `ga2j.zip`, `spidman.zip`, `spidmanu.zip`, `spidmanj.zip`, `sonic.zip`, `sonicp.zip`, `alien3.zip`,
   `alien3u.zip`, `alien3j.zip`, `svf.zip`, `svfo.zip`, `svs.zip`, `jleague.zip`, `jleagueo.zip`, `darkedge.zip`, `darkedgej.zip`,
   `brival.zip`, `brivalj.zip`, `dbzvrvs.zip`); the core zip from step 1 already provides the configuration files; the plugin below (or
   `build_roms.py`) makes four ROM images per set and, for an Alien3 set, its factory EEPROM file (see below).

   **Recommended: the [Sega System 32 ROMs plugin](https://github.com/mmnbass/pocket-plugin-System32)** for pupdate and
   Pocket Sync. It builds the images directly on the SD card, with the same checks as `build_roms.py` and byte for byte the
   same result, and needs no Python or terminal. The core recommends it: pupdate (5.9.0 or newer) offers to install it when it
   installs the core for the first time, and Pocket Sync (7.1 or newer) shows it under the core's suggested plugins. pupdate does
   not ask again when it updates an existing installation; install the plugin as in step 2.

   1. Copy your set zips into `Assets/segas32/common/` on the SD card. A split regional set also needs its parent's zip
      (`ga2.zip` for Golden Axe, `spidman.zip` for Spider-Man, `alien3.zip` for Alien3, `svf.zip` for the soccer sets and
      J.League, `darkedge.zip` for Dark Edge, `brival.zip` for Burning Rival).
   2. Install the plugin:
      - **pupdate:** open **Plugins**, choose **Install from GitHub...** and enter `mmnbass/pocket-plugin-System32`.
      - **Pocket Sync:** open **Plugins**, choose **Add Plugin** and enter `https://github.com/mmnbass/pocket-plugin-System32`.

      Already have the plugin? Update it to v0.4.1 instead (it installs from the plugin's latest release): in
      pupdate, **Plugins** > **Check for plugin updates**; in Pocket Sync, from its **Plugins** page. Images it has already
      verified are left as they are, so nothing is rebuilt.
   3. Run **Sega System 32 ROMs** (plugin v0.4.1 or newer for the SegaSonic English Restoration; v0.4.0 or newer for the games new in v0.4.0; v0.3.0 or newer for Alien3). It writes the ROM images into `Assets/segas32/common/`
      and reports each game as written and verified, already installed and verified, or not built (with the missing parts
      listed). It writes only the ROM images and the Alien3 factory EEPROM files: the configuration files come from the core
      zip, so leave them in place.

   **Manual alternative: `build_roms.py`.**

   1. Install Python 3.8 or newer from [python.org/downloads](https://www.python.org/downloads/) if you don't have it
      (on Windows, keep the option that installs the `py` launcher).
   2. Download `build_roms.py` from the release page. Put it in one folder together with your set zips (and, for a split
      regional set, its parent's zip).
   3. Open a terminal in that folder. On macOS, open Terminal, type `cd ` (with a space), drag the folder onto the window
      and press Return. On Windows, click the File Explorer address bar, type `cmd` and press Enter. On Linux, open a
      terminal in the folder. Then run, listing the zips you have. For example, for Golden Axe (US), Spider-Man (World),
      SegaSonic (Rev C) and Alien3 (World and US; `alien3u.zip` is a split set, so `alien3.zip` is listed too):

      macOS / Linux:

      ```
      python3 build_roms.py --out roms ga2u.zip spidman.zip sonic.zip alien3.zip alien3u.zip
      ```

      Windows:

      ```
      py build_roms.py --out roms ga2u.zip spidman.zip sonic.zip alien3.zip alien3u.zip
      ```

      For Alien3 only: `python3 build_roms.py --out roms alien3.zip alien3u.zip alien3j.zip` (Windows: `py` instead of
      `python3`).

   4. On the SD card, open **Assets**, then **segas32**, then **common**. Copy the `.bin` files from your `roms` folder (four
      per set, plus `<set>_eeprom.bin` for an Alien3 set) into that **common** folder, alongside `README.txt` and the `_u1cfg.bin` files. Not into `segas32` itself: the
      core only looks in `common`.

   - Merged, split and non-merged sets all work: every ROM part is found by its CRC32.
   - The tool checks every part and compares each finished image with the image tested on hardware.
   - It writes nothing for a game unless all four of that game's images are correct.
   - Missing or wrong parts are listed by name, size and CRC32.
   - It needs only Python's standard library: no other installs, and no copy of this repository.

   **Alien3's factory EEPROM file.** MAME's Alien3 sets contain the factory EEPROM of a calibrated board. The plugin and
   `build_roms.py` write it from your own set as `<set>_eeprom.bin` (for example `alien3u_eeprom.bin`), checked against the file
   tested on hardware. The core uses it only while the set has no save of its own, so your settings and calibration are never
   replaced. Without it, a new installation starts like a board with an erased EEPROM: the sights are unusable until you run
   GUN ADJUSTMENT in the game's operator menu.

5. **Play.** On the Pocket, open **Sega System 32** and pick a Game file. To change game, load another Game file from the core menu.

### Upgrading from v0.4.0

Merge the new zip's folders onto the card. v0.4.1 adds two Game files (the SegaSonic English Restoration) and updates the text
files; the bitstreams, the other Game files and the configuration files are unchanged, byte for byte, and your ROM images, saves and
settings are kept. To add the two new program images, put your complete `sonic` set zip in `Assets/segas32/common` and run the
ROM plugin v0.4.1: it adds the two new images and keeps the verified images already in place (on a card holding every
verified v0.4.0 image, it writes only these two). With `build_roms.py`
from this release, build `sonic` into an empty folder (`--out`) and copy only `sonic_en_main.bin` and `sonic_enr_main.bin` to
`Assets/segas32/common` (pointed at the card, it refuses the set because the four rev. C images already exist).

### Upgrading from v0.3.1 or v0.3.0

Merge the new zip's folders onto the card the same way (replacing individual files is fine). v0.4.0 replaces the earlier version in
place: same core, same Library entry. It adds a third bitstream (`fx.rbf_r`), ten Game files and their configuration files; the
eleven existing Game files, configuration files and both earlier bitstreams are unchanged, byte for byte. Your ROM images, saves,
high scores and core menu settings are kept. To play the new games, update the ROM plugin to v0.4.0 (or use `build_roms.py` from
this release); images already in place are left alone and only the new games' images are built.

### Upgrading from v0.2.0

Merge the new zip's folders onto the card the same way (replacing individual files is fine). v0.3.0 replaces v0.2.0 in place:
same core, same Library entry. The eight v0.2.0 Game files are replaced by new ones with the same names (they now select
their build of the core explicitly); their ROM image names, configuration files and save names are unchanged, so nothing needs
to be renamed, deleted or rebuilt, and each game's settings and high scores are kept. The new core menu
items (Mouse speed, Controller 1 + mouse) start at their defaults. To add Alien3, make its images with the ROM plugin v0.3.0 (or
`build_roms.py` from this release). The in-place upgrade from v0.2.0 was tested on hardware; existing operator settings and high
scores were kept.

### Upgrading from v0.1.0

First back up your saves: copy `Saves/segas32/mmnbass.System32/` from the SD card to your computer. Then merge the new zip's
folders onto the card the same way (replacing individual files is fine), and:

- **Remove the old Game files** `ga2u.json` and `spidman.json` from `Assets/segas32/mmnbass.System32/` if they are still there;
  otherwise those games are listed twice.
- **Keep your ROM images and saves.** The ROM image names are unchanged, so your images keep working. Saves are now named after
  the new Game files: to preserve the EEPROM data in your existing v0.1.0 saves, rename them in `Saves/segas32/mmnbass.System32/`:

  | Old file | New file |
  | --- | --- |
  | `Saves/segas32/mmnbass.System32/ga2u.sav` | `Saves/segas32/mmnbass.System32/Golden Axe - The Revenge of Death Adder (US, Rev A).sav` |
  | `Saves/segas32/mmnbass.System32/spidman.sav` | `Saves/segas32/mmnbass.System32/Spider-Man - The Videogame (World).sav` |

  v0.1.0 saves hold only the game's EEPROM data, no high scores. Rename a save only to its own set's name; never copy it to
  another regional set.

## Controls

| Pocket | Game |
| --- | --- |
| Select | Insert coin |
| Start | Start / join (Alien3: also the trigger) |
| A | Button 1 (Golden Axe: attack; SegaSonic: the button; Alien3: the trigger, hold to keep firing) |
| B | Button 2 (Golden Axe: jump; Alien3: the gun's second button) |
| X | Button 3 (Golden Axe: magic) |
| Y | Button 3 (Golden Axe); button 4 in the games new in v0.4.0 |
| D-pad | Move (SegaSonic: rolls the trackball; Alien3: aims the gun sight) |
| L / R | Service / Test on controller 1, while **Operator buttons** is on in the core menu; otherwise buttons 5 / 6 in the games new in v0.4.0 |

- With the Dock, controllers 1-4 are players 1-4. Handheld play is player 1 only.
- **SegaSonic the Hedgehog** on the Dock (new in v0.3.1):
  - **Analog stick:** a controller's left stick rolls its own player's trackball (controllers 1-3 are players 1-3). A small push
    rolls slowly and a full push fast, in any direction; the D-pad takes over while it is pressed.
  - **USB mouse or trackball (Dock):** rolls player 1's trackball, so the game can be played with the mouse alone. Left button =
    the game's button, right button = start / join (player 1), middle button = insert coin (player 1).
  - **Mouse speed** (core menu): Slow, Normal (default: one to one), Fast or Very fast. It is one setting shared with Alien3.
    Change it while the mouse is stationary: a change while the mouse is moving may briefly interrupt movement.
  - **Set-up:** connect the controllers and the mouse you want before launching the core; the Dock decides which controller is
    which player. After changing them, return to the Pocket menu and launch the core again. The mouse was tested in the Dock's
    rear-left USB port.
- **Alien3: The Gun** has two players (controllers 1 and 2). Handheld, the Pocket's own controls are player 1 and the D-pad aims.
  - **Controllers:** the D-pad aims; a docked analog controller's left stick also aims.
  - **USB mouse (Dock):** aims for player 1. Left button = trigger, right button = the gun's second button. Connect it to the
    Dock's rear-left USB port (the tested configuration).
  - **Mouse speed** (core menu): Slow, Normal (default), Fast or Very fast, kept for the next launch.
  - **Controller 1 + mouse** (core menu), for a mouse and a controller on the Dock together: Shares P1 (default: both control
    player 1) or Plays P2 (controller 1 is player 2, the mouse player 1), kept for the next launch.
  - **Controllers only, no mouse:** leave Controller 1 + mouse on Shares P1. Plays P2 is meant for a mouse and a controller
    together; with controllers alone, it can move controller 1 to player 2.
  - The sights' alignment is the game's own GUN ADJUSTMENT in its operator menu.
- If a Dock input device stops responding, or the mouse sight stays stuck at an edge of the screen, turn the Dock off and on
  again; the game can keep running. In testing this cleared both: once a mouse sight stuck at the left edge, which quitting and
  relaunching the core had not cleared, and once a controller and mouse that both stopped responding while the Pocket's own
  controls (undocked) still worked.
- **Super Visual Football / Soccer, J.League, Dark Edge, Burning Rival, Dragon Ball Z** (new in v0.4.0): two players
  (controllers 1 and 2). A, B, X, Y, L, R are the game's buttons 1-6 in its own order (Dark Edge uses five, Burning Rival six).
  With **Operator buttons** off (the default at every launch), L and R are game buttons; with it on, controller 1's L is Service
  and R is Test, as in the other games, while controller 2's L and R stay game buttons. The core menu items **Operator: SERVICE**
  and **Operator: TEST** do the same as one press of L or R; they work in these games only and do nothing in the others.
- A docked keyboard or mouse is not a player: in Golden Axe (US) and Spider-Man (US) it no longer reaches players 3 and 4 (fixed in v0.3.0).
- The game pauses while the Pocket menu is open.
- **Operator menu:** core menu > Operator buttons on, then R (Test) on controller 1 opens the game's own test menu, where cabinet
  type and coin chutes are set. In the menu, L moves the cursor and R selects. To return to the game, choose EXIT (from a
  submenu, EXIT first returns to the main test menu; choose EXIT there too). In the SegaSonic prototype's menu the buttons are
  reversed: R moves, L selects. Turn Operator buttons off again for normal play.
- **After leaving the operator menu** (Spider-Man, SegaSonic Rev C and Alien3, which keep high scores): let the game return to normal
  operation for a few seconds before you open the Pocket menu or quit. Opening the Pocket menu while the game is restarting can
  make it lose the saved high scores and keep its factory table.
- **Saves:** one per Game file: the game's operator settings and, for Spider-Man, SegaSonic (Rev C), Alien3, Dark Edge and Burning
  Rival, its high-score table (Dark Edge and Burning Rival: verified in simulation, not yet observed on hardware).
- Spider-Man may reassign existing credits when the cabinet size is changed with individual coin chutes, as the original arcade
  software does.

## Building from source

The core has three FPGA bitstreams; each Game file selects its own, and the Pocket loads it when the game starts. In v0.4.0 only
`fx.rbf_r` is new: `bitstream.rbf_r` is v0.3.1's and `a3.rbf_r` is v0.3.0's, byte for byte, and their corresponding source is the
tree of that tag:

| Bitstream | Games | Build profile | CI run, seed |
| --- | --- | --- | --- |
| `bitstream.rbf_r` | Golden Axe, Spider-Man, SegaSonic the Hedgehog | `std` | 49198660564, seed 3, unchanged since v0.3.1 (build and verify it from tag `v0.3.1`) |
| `a3.rbf_r` | Alien3: The Gun | `a3` | 47396085876, seed 2, unchanged since v0.3.0 (build and verify it from tag `v0.3.0`) |
| `fx.rbf_r` | Super Visual Football / Soccer, The J.League 1994, Dark Edge, Burning Rival, Dragon Ball Z: V.R. V.S. | `fx` | 49971668781, seed 2 (this tree) |

All three were built by the project's CI with Intel Quartus Prime Lite 25.1std.0 (build 1129) in the `ghcr.io/nikleberg/quartus`
image and its Cyclone V device image, pinned by digest in `experiments/V2-datapath-floor/toolchain.json` (key `pocket`). A build
profile selects the top-level file (`experiments/U1-universal/rtl/derived/d2_core_top_<profile>.sv`, generated by
`experiments/U1-universal/prof_derive.py`). The `fx` profile also compiles its own derived CPU, bus and sprite-path files (the
`*_fx.sv` files under `rtl/derived/`), its game files (`experiments/U1-universal/games_fx/`), its controls and operator-request
modules (`experiments/U1-universal/rtl/fx_*.sv`) and its timing additions (`experiments/FX-profile/`).

The release configuration uses Analogue's core template with two of its APF files (`apf/io_pad_controller.v`, `apf/apf_top.v`)
replaced by an additive overlay: one added output that marks a completed controller poll, so a Dock mouse report is taken only
when all its words have arrived. The overlay, its exact diffs and its pinned hashes are in `experiments/D2-pocket-top/pocket/apf_overlay/`
(`OVERLAY.md`); the build verifies it against Analogue's original files before applying it. No template line is changed or removed.

The CPU microcode is pinned:

- `experiments/D2-pocket-top/reference/microcode_pin_fx_public.json` records the builder arguments and the SHA-256 of the three
  microcode images. The project generator refuses to run unless they rebuild exactly.
- It has the same builder, arguments and image hashes as the pin of the released build (`microcode_pin_fx.json`, kept for reference).
  Only its record of the source tree differs.

```
git clone --recursive https://github.com/mmnbass/openfpga-System32
cd openfpga-System32
git clone https://github.com/open-fpga/core-template build/XFIT/template && git -C build/XFIT/template checkout da3a021b1eaf742604d86d8dc9b33a6666263e6a
T=$PWD/build/XFIT/template/src/fpga
python3 experiments/D2-pocket-top/gen_d2.py build/XFIT/gen --template "$T" --config rel --rel-profile fx
python3 experiments/D2-pocket-top/pocket/prepare_quartus_d2.py build/XFIT/gen build/XFIT/seed2 --template "$T" --seed 2 \
        --microcode-pin experiments/D2-pocket-top/reference/microcode_pin_fx_public.json
python3 tools/verify_release_inputs.py --profile fx      # prints RELEASE INPUTS IDENTICAL
# then compile build/XFIT/seed2/ga2_d2.qpf with Quartus Prime Lite, seed 2 (experiments/V2-datapath-floor/ci_quartus.sh)
```

Use `build/XFIT`, as the CI job did: the reference records its paths. `tools/verify_release_inputs.py` compares the prepared project
with the bitstream's configuration reference (`experiments/D2-pocket-top/reference/d2_rel_fx_seed2_config_reference.json`, made
from the fit's preserved records):

- **Identical:** all 198 source files, the 23 project files (including the two APF overlay files) and the three microcode images.
- **Accepted differences:** only the documented ones, each checked by the script:
  - the public pin's name and hash (two checks);
  - one research log under `experiments/M1-functional/results/` with a local path removed; the script checks the rest of that
    tree against `experiments/D2-pocket-top/reference/fitted_m1_functional_tree_fx.txt`;
  - `experiments/WC-sim/rtl` lacks one research simulation stub (`wc_v25_stub.sv`) that the release build does not read; the
    script checks the rest of that tree against `experiments/D2-pocket-top/reference/fitted_wc_sim_rtl_tree.txt`;
  - `experiments/FX-profile/XFIT.md`, research notes that no build step reads, has five references to private evidence
    locations replaced by a neutral phrase;
  - `references/s32` is commit `e967d72d`, the single child of the history-free snapshot `2b9c265d` of upstream `accd644`. It
    carries the same change as the upstream commit the release was built from (`accd644` with the V25 handshake texts
    removed from five files, `references-patches/s32/README.md`), without one diagnostic screenshot
    (`verif/modelsim_romboot/dump80.png`) that nothing builds or reads. The script checks its exact tree, so every other file is
    byte-identical to the built upstream's. Only the commit hash (in the gitlink, `UPSTREAM.lock` and the generated project's
    records) and the URL differ.
- **Paths:** the CI checkout root recorded in that reference is mapped onto your checkout before comparing.

To package the three fitted bitstreams: `experiments/U1-universal/pkg_rel/package_rel.sh <std ga2_d2.rbf> <outdir> <a3 ga2_d2.rbf> <fx ga2_d2.rbf>`
(it validates the package with `experiments/U1-universal/pkg_rel/validate_pkg.py`). The release's own bitstreams carry the CI's
provenance record (`<rbf>.provenance.json`), which the script checks; for bitstreams you fitted yourself, run it with
`PKG_LOCAL_FITS=1`. The released fits' SHA-256: std `76c5bb73002669e1e6d8cb15588df4fc0df5fa8e48a8b1b540327b0642106fa3` (v0.3.1, unchanged),
a3 `27f2eebcb0eaae85fb200735edd5184686694a3f2684754d872b6658e3edf5de` (v0.3.0, unchanged), fx
`0fb6fd2b0eb5b5ed62abcda20447c03b8f363a6d771b9fa0efbd6f9c46b79fc1` (v0.4.0); `validate_pkg.py <stage> --rbf <std> --rbf-a3 <a3> --rbf-fx <fx> --release-fits`
requires exactly these.

`tools/verify_release_inputs.py` checks the prepared project (the build inputs) only, independently of the installed Quartus
version: compile with the version named above (Quartus Prime Lite 25.1std.0, build 1129).

Several RTL files under `rtl/derived/` (and `experiments/P1-pocket-top/rtl/sim_variants/s32_core_p1.sv`) are generated from
upstream and from earlier stages by scripts in this tree: `experiments/P1-pocket-top/make_core_variant_p1.py`,
`experiments/D2-pocket-top/make_d2_derived.py`, `experiments/U1-universal/{univ_derive,u1_sprite_derive,rel_derive,prof_derive}.py`,
and the patch `experiments/SP-sprite-path/rtl/derived/sp_sdram.diff`. The committed files are the ones the release bitstreams
compiled. Running the generators in that order from a fresh clone reproduces every one of them, except one comment line in five
files that names the upstream commit: this repository's snapshot commit `e967d72d` instead of upstream's `accd644`. Because of that
comment, the regenerated files are not byte-identical to the compiled ones, and `make_d2_derived.py --check` reports a
difference. Use the committed files to reproduce the release.

The tree keeps the research layout (`experiments/...`) of the project it comes from. It contains the files the release build, its
checks and its packaging use. Where the build pins a whole directory (for example `experiments/M1-functional`, the CPU microcode
builder), that directory is included complete, research logs included, so it can be compared with the fitted tree.

## Support

This core is free and open source, and always will be. If you enjoy it and would like to support its development, you can do so on [Ko-fi](https://ko-fi.com/mmnbass). Donations are entirely optional; bug reports and hardware test results are just as welcome.

## Credits and license

- **License:** GPL-3.0-or-later (`LICENSE`).
- **Upstream:** the System 32 hardware model is based on the Sega System 32 MiSTer core by Meathax (`references/s32`, pinned;
  unmodified except that the V25 handshake texts are removed, `references-patches/s32/README.md`; GPL-3.0). It includes s80x86 (GPL-3.0), JT12 and T80.
- **Third-party notices:** `THIRD_PARTY_NOTICES.md`.
- **SegaSonic the Hedgehog English Restoration:** based on the research of Ryou, published on SUDDEN DESU: "Segasonic the
  Hedgehog - Debug Tools and So Much More" (2020), https://sudden-desu.net/entry/segasonic-the-hedgehog-stage-select-and-debug-tools/. The article
  documents the unused English dialogue and Western Robotnik graphics in the Japanese rev. C program ROM and the program-ROM edits
  that switch them on (its "English Patch" and "Robotnik Patch" MAME cheats). The ROM builder applies those edits to your own rev. C
  image, with one correction of ours (Ray's caged line). The symbol map of cheviman's SegaSonic decompilation
  (https://github.com/cheviman/segasonic-port) was consulted to check coverage. Neither project is affiliated with this one.
- **Thanks:** Special thanks to Jade for helping test multiplayer, to Ana and Dave for helping test three-player SegaSonic the
  Hedgehog on hardware, and to Ethan for providing the Razer DeathAdder V2 mouse used
  for testing Alien3!
  Thanks also to the MAME project for reference behavior and ROM set definitions.
- **Platform artwork:** a photograph of a Sega Astro City cabinet by "The real dog god" (Wikimedia Commons, public domain), with
  lettering added. Source and conversion: `experiments/U1-universal/pkg_rel/artwork/SOURCE.md`.
- **AI assistance:** Claude Code (Anthropic) wrote most of this project's code and documentation under the direction of mmnbass;
  OpenAI Codex served as an independent, read-only reviewer at development checkpoints. Project direction, design decisions, and
  hardware validation were led by mmnbass. The underlying System 32 hardware model is based on Meathax's work (see Upstream).

## Disclaimer

This is an independent, community-developed project. It is not affiliated with, endorsed by or sponsored by Sega, Marvel, Analogue or
their respective rights holders.

- **Trademarks:** Sega, System 32, Astro City, Golden Axe and SegaSonic are trademarks of Sega Corporation. Spider-Man is a trademark of Marvel. Alien3 is a
  trademark of its respective owner. Analogue and Analogue Pocket are trademarks of Analogue Enterprises Limited. All trademarks belong to their respective owners and are used here
  only to identify the hardware and games.
- **No ROMs:** No game ROM or BIOS images are included. Users are responsible for obtaining and using ROM images in accordance with applicable law.
