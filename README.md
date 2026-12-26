# Sega System 32 for Analogue Pocket

[![Support on Ko-fi](https://img.shields.io/badge/Ko--fi-support%20this%20project-FF5E5B?logo=ko-fi&logoColor=white)](https://ko-fi.com/mmnbass)

An openFPGA core for the Analogue Pocket that runs the following Sega System 32 and Sega Multi 32 arcade games:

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
| **Holosseum** | US, Rev A (`holo`) |
| **Rad Mobile** | World (`radm`); US (`radmu`) |
| **Rad Rally** | World (`radr`); US (`radru`); Japan (`radrj`) |
| **Slip Stream** | Brazil 950515 (`slipstrm`); Hispanic 950515 (`slipstrmh`) |
| **Arabian Fight** | World (`arabfgt`); US (`arabfgtu`); Japan (`arabfgtj`) |
| **OutRunners** (Multi 32) | World (`orunners`); US (`orunnersu`); Japan (`orunnersj`) |
| **Jurassic Park** | World, Rev A (`jpark`); Japan, Rev A, Deluxe (`jparkj`); Japan, Deluxe (`jparkja`); Japan, Rev A, Conversion (`jparkjc`) |

17 arcade titles in 16 game families (Super Visual Football and Super Visual Soccer are one family), 39 native ROM sets and
41 Game files (one per set, plus the two SegaSonic English Restoration entries).

You choose the game at launch with its Game file, named by its full title and version, for example
`Golden Axe - The Revenge of Death Adder (US, Rev A).json`.

**Current release: v0.5.0.**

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
  
- **New in v0.5.0: Holosseum, Jurassic Park, Rad Mobile, Rad Rally, Slip Stream, Arabian Fight and OutRunners**, with their
  regional versions. All seven games, and every regional version, have been played on Analogue Pocket hardware with the Dock.
  The core has six FPGA bitstreams, three of them new in v0.5.0. Each Game file selects the bitstream its game needs, and several
  games share one: Holosseum runs on `fx.rbf_r`, Jurassic Park and the three System 32 driving games on `ana.rbf_r`, Arabian Fight
  on `std2.rbf_r` and OutRunners on `m32.rbf_r`. Switching between games on all six bitstreams was tested on hardware.

  What was checked on hardware:
  - **Jurassic Park:** two players with their own sights and triggers. With INDIVIDUAL coin chutes (and at the factory
    setting), each controller's coin and Start go to its own player; with COMMON chutes, a coin from either controller lets
    either player start. In every setting, each player's aim and trigger follow only their own controller. The mouse alone
    plays player 1 (middle button = coin, right button = Start), with Controller 1 + mouse set to Shares P1 or Plays P2. The
    three Japanese versions boot and play.
  - **Rad Mobile, Rad Rally and Slip Stream:** the controls, the Pedals setting in both modes (Buttons and Analog) and Pedal
    range, with both settings kept across a power cycle.
  - **Holosseum:** two players.
  - **Arabian Fight:** two players, with the game's COMMON and INDIVIDUAL coin chute settings, and its operator menu.
  - **OutRunners:** all four screen modes, two-player play side by side, the operator menu, and the Screen Mode setting kept
    across a power cycle.
  - **Regional versions** (Jurassic Park Japan x 3, Rad Mobile US, Rad Rally US and Japan, Slip Stream Hispanic, Arabian Fight
    US and Japan, OutRunners US and Japan): each boots in its own region and plays from a coin and Start on controller 1; the
    operator menu was opened in one version of Jurassic Park, Rad Mobile, Arabian Fight and OutRunners; the OutRunners (Japan)
    warning screen was checked in side by side.

  Verified in simulation (not yet observed on hardware): the regional versions' multiplayer and coin-setting checks against
  their parent game, where applicable (INDIVIDUAL: each controller's coin credits only its own player; COMMON: credits are shared, and
  each player's controls still follow only their own controller), three- and four-player Arabian Fight, and saving and
  restoring the high-score tables.

- **Sega Multi 32 (new in v0.5.0):** OutRunners is the core's first Sega Multi 32 game. Multi 32 is the two-screen version of
  System 32: one board drives two monitors, one per player. The core shows one screen or both side by side (see Controls).
  
- **Three or four players:** three-player SegaSonic the Hedgehog has been played on hardware (v0.3.1); other three- and
  four-player set-ups, Arabian Fight's included, are validated in simulation, not yet on hardware. Community testing is welcome.
  
- **Operator settings:** each game's own operator (test) menu is reachable from the core menu, so cabinet size and coin chutes
  (common or individual) can be set as on the original board; the core follows them. Every set starts with its own factory settings.
  
- **High scores:** kept between sessions in Spider-Man, SegaSonic the Hedgehog (Rev C) and Alien3: The Gun (its TOP 15 ranking),
  verified on hardware. Dark Edge, Burning Rival, Rad Mobile, Rad Rally, Slip Stream, Arabian Fight and OutRunners (every
  version of each) keep their ranking in the save through the same mechanism; that is verified in simulation (save and restore),
  not yet observed on hardware. Golden Axe and the SegaSonic prototype keep no high-score table of their own; none has been found
  in the soccer games, Dragon Ball Z or Holosseum. Jurassic Park has none: it shows no score, and a completed game in MAME leaves
  its EEPROM and every candidate work-RAM block unchanged, in each version.
  
- **Other System 32 and Multi 32 games:** Not currently supported, but under active investigation.

### Known limitations

- **High scores of the games added from v0.4.0 on** (Dark Edge, Burning Rival and the v0.5.0 games that keep a table): saving and
  restoring the table is verified in simulation, not yet observed on hardware.
- **Three or four players** in Golden Axe, Spider-Man and Arabian Fight are verified in simulation, not yet on hardware.
- **Arabian Fight (US)** needs two credits to start a game at its factory settings (CREDIT TO START: 2 CREDITS in its COIN
  ASSIGNMENTS menu), as the original US board; one coin shows CREDIT 1 and the game waits for the second. The setting can be
  changed in the operator menu.
- **OutRunners:** two players on one Pocket with the Dock. Linking two cabinets (or two Pockets) is not supported.
- **Rad Mobile, Rad Rally and Slip Stream** play as single-seat (one-player) games; Rad Rally's linked-cabinet
  multiplayer is not supported yet.
- **Docked controller D-pad:** occasionally a docked second controller's D-pad may not register while its other buttons keep
  working (observed in Holosseum).
- **Switching between games with different input set-ups:** inputs may behave unexpectedly after switching between games that
  use different input configurations (observed when switching from Jurassic Park, with Controller 1 + mouse set to Plays P2, to
  Rad Mobile).
- If either happens, power-cycle the Pocket and the Dock.

## Installing

1. **Install the core.**
  
   **With pupdate or Pocket Sync:** install or update Sega System 32 (`mmnbass.System32`) from the
   openFPGA Library like any other core, then continue with step 2.

   **By hand:** unzip `mmnbass.System32_0.5.0.zip`, then copy the folders inside it (`Cores`, `Platforms`, `Assets`)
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
   `brival.zip`, `brivalj.zip`, `dbzvrvs.zip`, `holo.zip`, `radm.zip`, `radmu.zip`, `radr.zip`, `radru.zip`, `radrj.zip`,
   `slipstrm.zip`, `slipstrmh.zip`, `arabfgt.zip`, `arabfgtu.zip`, `arabfgtj.zip`, `orunners.zip`, `orunnersu.zip`,
   `orunnersj.zip`, `jpark.zip`, `jparkj.zip`, `jparkja.zip`, `jparkjc.zip`); the core zip from step 1 already provides the configuration files; the plugin below (or
   `build_roms.py`) makes four ROM images per set and, for an Alien3, Rad Mobile or Rad Rally set, its factory EEPROM file (see below).

   **Recommended: the [Sega System 32 ROMs plugin](https://github.com/mmnbass/pocket-plugin-System32)** for pupdate and
   Pocket Sync. It builds the images directly on the SD card, with the same checks as `build_roms.py` and byte for byte the
   same result, and needs no Python or terminal. The core recommends it: pupdate (5.9.0 or newer) offers to install it when it
   installs the core for the first time, and Pocket Sync (7.1 or newer) shows it under the core's suggested plugins. pupdate does
   not ask again when it updates an existing installation; install the plugin as in step 2.

   1. Copy your set zips into `Assets/segas32/common/` on the SD card. A split regional set also needs its parent's zip
      (`ga2.zip` for Golden Axe, `spidman.zip` for Spider-Man, `alien3.zip` for Alien3, `svf.zip` for the soccer sets and
      J.League, `darkedge.zip` for Dark Edge, `brival.zip` for Burning Rival, `radm.zip` for Rad Mobile, `radr.zip` for Rad
      Rally, `slipstrm.zip` for Slip Stream, `arabfgt.zip` for Arabian Fight, `orunners.zip` for OutRunners, `jpark.zip` for
      Jurassic Park).
   2. Install the plugin:
      - **pupdate:** open **Plugins**, choose **Install from GitHub...** and enter `mmnbass/pocket-plugin-System32`.
      - **Pocket Sync:** open **Plugins**, choose **Add Plugin** and enter `https://github.com/mmnbass/pocket-plugin-System32`.

      Already have the plugin? Update it to v0.5.0 instead (it installs from the plugin's latest release): in
      pupdate, **Plugins** > **Check for plugin updates**; in Pocket Sync, from its **Plugins** page. Images it has already
      verified are left as they are, so nothing is rebuilt.
   3. Run **Sega System 32 ROMs** (plugin v0.5.0 or newer for the games new in v0.5.0; v0.4.1 or newer for the SegaSonic English Restoration; v0.4.0 or newer for the games new in v0.4.0; v0.3.0 or newer for Alien3). It writes the ROM images into `Assets/segas32/common/`
      and reports each game as written and verified, already installed and verified, or not built (with the missing parts
      listed; a set whose parts given all belong to a set just built from the same files, such as `jparkj` inside `jparkjc.zip`,
      gets a note instead). It writes only the ROM images and the factory EEPROM files (Alien3, Rad Mobile, Rad Rally): the configuration files come from the core
      zip, so leave them in place.

   **Manual alternative: `build_roms.py`.**

   1. Install Python 3.8 or newer from [python.org/downloads](https://www.python.org/downloads/) if you don't have it
      (on Windows, keep the option that installs the `py` launcher).
   2. Download `build_roms.py` from the release page. Put it in one folder together with your set zips (and, for a split
      regional set, its parent's zip, as listed for the plugin).
   3. Open a terminal in that folder. On macOS, open Terminal, type `cd ` (with a space), drag the folder onto the window
      and press Return. On Windows, click the File Explorer address bar, type `cmd` and press Enter. On Linux, open a
      terminal in the folder. Then run, listing the zips you have. For example, for Golden Axe (US), Spider-Man (World),
      SegaSonic (Rev C, which also gives the two English Restoration program images) and Alien3 (World and US; `ga2u.zip` and `alien3u.zip` may be split sets, so `ga2.zip` and
      `alien3.zip` are listed too):

      macOS / Linux:

      ```
      python3 build_roms.py --out roms ga2.zip ga2u.zip spidman.zip sonic.zip alien3.zip alien3u.zip
      ```

      Windows:

      ```
      py build_roms.py --out roms ga2.zip ga2u.zip spidman.zip sonic.zip alien3.zip alien3u.zip
      ```

      For Alien3 only: `python3 build_roms.py --out roms alien3.zip alien3u.zip alien3j.zip` (Windows: `py` instead of
      `python3`).

   4. On the SD card, open **Assets**, then **segas32**, then **common**. Copy the `.bin` files from your `roms` folder (four
      per set, plus `<set>_eeprom.bin` for an Alien3, Rad Mobile or Rad Rally set, and, from `sonic.zip`, `sonic_en_main.bin`
      and `sonic_enr_main.bin` for the two SegaSonic English Restoration Game files) into that **common** folder, alongside `README.txt` and the `_u1cfg.bin` files. Not into `segas32` itself: the
      core only looks in `common`.

   - Merged, split and non-merged sets all work: every ROM part is found by its CRC32.
   - The tool checks every part and compares each finished image with its validated reference image (SHA-256).
   - It writes nothing for a game unless all four of that game's images are correct.
   - Missing or wrong parts are listed by name, size and CRC32.
   - It needs only Python's standard library: no other installs, and no copy of this repository.

   **Rad Rally:** some `radr` sets carry other dumps of two of its ROM parts (epr-14109 / epr-14110); the tools then list them as
   missing. MAME's dumps of those two parts are also in the `radm` set: put `radm.zip` next to `radr.zip` (or list both for
   `build_roms.py`).

   **Rad Mobile and Rad Rally** also get their set's factory EEPROM file, named after the set like the other images: `radm_eeprom.bin`, `radmu_eeprom.bin`
   (US), `radr_eeprom.bin`, `radru_eeprom.bin` (US) and `radrj_eeprom.bin` (Japan); the regional versions carry their parent's
   factory EEPROM contents. It is used only while
   the set has no save; without it, a new installation starts like a board with an erased EEPROM.

   **Alien3's factory EEPROM file.** MAME's Alien3 sets contain the factory EEPROM of a calibrated board. The plugin and
   `build_roms.py` write it from your own set as `<set>_eeprom.bin` (`alien3_eeprom.bin`, `alien3u_eeprom.bin` or `alien3j_eeprom.bin`), checked against the
   validated reference file. The core uses it only while the set has no save of its own, so your settings and calibration are never
   replaced. Without it, a new installation starts like a board with an erased EEPROM: the sights are unusable until you run
   GUN ADJUSTMENT in the game's operator menu.

3. **Play.** On the Pocket, open **Sega System 32** and pick a Game file. To change game, load another Game file from the core menu.

### Upgrading from v0.4.1, v0.4.0, v0.3.1 or v0.3.0

Merge the new zip's folders onto the card. v0.5.0 replaces the earlier version in place: same core, same Library entry. It adds
three FPGA bitstreams (`ana.rbf_r`, `std2.rbf_r`, `m32.rbf_r`) and, relative to v0.4.1, 18 Game files (v0.4.1 has 23, v0.5.0
has 41) and their 18 configuration files, and updates the text files, the core's settings files and the three earlier bitstreams. The earlier Game files and configuration files are unchanged,
byte for byte, and your ROM images, saves, high scores and core menu settings are kept (checked by file comparison when
installing over v0.4.1, v0.4.0, v0.3.1 and v0.3.0). To play the new games, update the ROM
plugin to v0.5.0 (or use `build_roms.py` from this release); images already in place are left alone and only the new games'
images are built. The new core menu items (Pedals, Pedal range, OutRunners Screen Mode) start at their defaults.

The sections below describe the earlier upgrades, for reference.

### Upgrading from v0.4.0 to v0.4.1

Merge the new zip's folders onto the card. v0.4.1 adds two Game files (the SegaSonic English Restoration) and updates the text
files; the bitstreams, the other Game files and the configuration files are unchanged, byte for byte, and your ROM images, saves and
settings are kept. To add the two new program images, put your complete `sonic` set zip in `Assets/segas32/common` and run the
ROM plugin v0.4.1: it adds the two new images and keeps the verified images already in place (on a card holding every
verified v0.4.0 image, it writes only these two). With `build_roms.py`
from this release, build `sonic` into an empty folder (`--out`) and copy only `sonic_en_main.bin` and `sonic_enr_main.bin` to
`Assets/segas32/common` (pointed at the card, it refuses the set because the four rev. C images already exist).

### Upgrading from v0.3.1 or v0.3.0 to v0.4.0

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
  - **Mouse speed** (core menu): Slow, Normal (default: one to one), Fast or Very fast. It is one setting shared with Alien3 and Jurassic Park.
    Change it while the mouse is stationary: a change while the mouse is moving may briefly interrupt movement.
  - **Set-up:** connect the controllers and the mouse you want before launching the core; the Dock decides which controller is
    which player. After changing them, return to the Pocket menu and launch the core again. The mouse was tested in the Dock's
    rear-left USB port.
- **Alien3: The Gun** has two players (controllers 1 and 2). Handheld, the Pocket's own controls are player 1 and the D-pad aims.
  - **Controllers:** the D-pad aims; a docked analog controller's left stick also aims.
  - **USB mouse (Dock):** aims for player 1. Left button = trigger, right button = the gun's second button. Connect it to the
    Dock's rear-left USB port (the tested configuration).
  - **Mouse speed** (core menu): Slow, Normal (default), Fast or Very fast, kept for the next launch (one setting shared with
    SegaSonic and Jurassic Park).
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
  and **Operator: TEST** do the same as one press of L or R; they work in these games and the v0.5.0 games, and do nothing in the
  others.
- **Holosseum** (new in v0.5.0): two players; A, B, X, Y, L, R are the game's buttons in its own order, as in the v0.4.0 games.
- **Rad Mobile, Rad Rally, Slip Stream** (new in v0.5.0): one player (single seat; Rad Rally's linked-cabinet multiplayer is
  not supported yet). Left stick or D-pad = steering wheel,
  A = gas, B = brake, X = light (Rad Mobile) or gear (Rad Rally, Slip Stream: a press toggles low / high), Y = wiper (Rad Mobile).
- **Arabian Fight** (new in v0.5.0): up to four players (controllers 1-4), D-pad and A / B; the coin slots follow the game's own
  settings. Two-player play has been tested on hardware; four-player play (the game's 4P cabinet setting) is verified in
  simulation, not yet on hardware.
- **Jurassic Park** (new in v0.5.0): two players (controllers 1 and 2), each with a gun sight. D-pad or left stick = aim, A = the
  trigger. A Dock USB mouse aims for player 1: left button = trigger, right button = Start, middle button = insert coin, so the
  game can be played with the mouse alone. **Mouse speed** (one setting shared with Alien3 and SegaSonic) and **Controller 1 + mouse** (core menu) work as in Alien3.
- **OutRunners** (new in v0.5.0, Sega Multi 32): two players, each with a screen of their own (controller 1 = player 1,
  controller 2 = player 2). A = gas, D-pad down = brake, left stick or D-pad = wheel, B / X = shift up / down, Y = music,
  L / R = the << / >> buttons.
  - **OutRunners Screen Mode** (core menu): P1 full (default: player 1's screen), P2 full (player 2's screen), Side by side 8:3 or
    Side by side 4:3 (both screens next to each other). Kept for the next launch.
    OutRunners (Japan) draws its opening warning screen at a wider resolution, so in the side-by-side modes that screen (about
    9 seconds after launch) is shown as player 1's screen alone; side by side resumes when it ends.
- **Pedals** and **Pedal range** (core menu, driving games: Rad Mobile, Rad Rally, Slip Stream, OutRunners):
  - **Pedals:** Buttons (default, the menu toggle off): the buttons only. A = gas in all four games; brake = B in Rad Mobile,
    Rad Rally and Slip Stream, D-pad down in OutRunners (where B shifts up). Analog (the toggle on): a docked controller's right
    trigger is proportional gas and its left trigger proportional brake; the gas and brake buttons keep working (the stronger of
    button and trigger counts).
  - **Pedal range:** Full at 75% travel (default), Full at 100% travel, Full at 50% travel or Full at 25% travel.
    Pedal range sets how far you press a trigger for full throttle or brake; lower values suit controllers whose triggers report
    a short range. Both settings are kept for the next launch.
- A docked keyboard or mouse is not a player: in Golden Axe (US) and Spider-Man (US) it no longer reaches players 3 and 4 (fixed in v0.3.0).
- The game pauses while the Pocket menu is open.
- **Known behaviour:** occasionally a docked second controller's D-pad may not register while its other buttons keep working
  (observed in Holosseum), and inputs may behave unexpectedly after switching between games that use different input
  configurations (observed when switching from Jurassic Park, with Controller 1 + mouse set to Plays P2, to Rad Mobile). If
  either happens, power-cycle the Pocket and the Dock.
- **Operator menu:** core menu > Operator buttons on, then R (Test) on controller 1 opens the game's own test menu, where cabinet
  type and coin chutes are set. In the menu, L moves the cursor and R selects. To return to the game, choose EXIT (from a
  submenu, EXIT first returns to the main test menu; choose EXIT there too). In the SegaSonic prototype's menu the buttons are
  reversed: R moves, L selects. Turn Operator buttons off again for normal play.
- **After leaving the operator menu** (Spider-Man, SegaSonic Rev C and Alien3, which keep high scores): let the game return to normal
  operation for a few seconds before you open the Pocket menu or quit. Opening the Pocket menu while the game is restarting can
  make it lose the saved high scores and keep its factory table.
- **Saves:** one per Game file: the game's operator settings and, for Spider-Man, SegaSonic (Rev C), Alien3, Dark Edge, Burning
  Rival, Rad Mobile, Rad Rally, Slip Stream, Arabian Fight and OutRunners, its high-score table (from Dark Edge on: verified in
  simulation, not yet observed on hardware).
- Spider-Man may reassign existing credits when the cabinet size is changed with individual coin chutes, as the original arcade
  software does.

## Building from source

The core has six FPGA bitstreams; each Game file selects its own, and the Pocket loads it when the game starts. All six are built
from this tree:

| Bitstream | Games | Build profile | CI run, seed | Build directory |
| --- | --- | --- | --- | --- |
| `bitstream.rbf_r` | Golden Axe, Spider-Man, SegaSonic the Hedgehog | `std` | 50911978041, seed 2 | `build/D2REL` |
| `a3.rbf_r` | Alien3: The Gun | `a3` | 50911765431, seed 1 | `build/D2REL` |
| `fx.rbf_r` | Super Visual Football / Soccer, The J.League 1994, Dark Edge, Burning Rival, Dragon Ball Z: V.R. V.S., Holosseum | `fx` | 50911633639, seed 2 | `build/XFIT` |
| `ana.rbf_r` | Rad Mobile, Rad Rally, Slip Stream, Jurassic Park | `ana` | 51167433874, seed 1 | `build/XFIT` |
| `std2.rbf_r` | Arabian Fight | `std2` | 50932086063, seed 1 | `build/XFIT` |
| `m32.rbf_r` | OutRunners | `m32` | 50932118832, seed 1, synthesis set `speedmux` | `build/XFIT` |

All six were built by the project's CI with Intel Quartus Prime Lite 25.1std.0 (build 1129) in the `ghcr.io/nikleberg/quartus`
image and its Cyclone V device image, pinned by digest in `experiments/V2-datapath-floor/toolchain.json` (key `pocket`). A build
profile selects the top-level file (`experiments/U1-universal/rtl/derived/d2_core_top_<profile>.sv`, generated by
`experiments/U1-universal/prof_derive.py`; m32: `experiments/M32-profile/rtl/derived/d2_core_top_m32.sv`, generated by
`experiments/M32-profile/m32_derive.py`) and the profile's own derived files, game files (`experiments/U1-universal/games_*/`,
`experiments/M32-profile/games_m32/`) and timing additions.

The release configuration uses Analogue's core template with two of its APF files (`apf/io_pad_controller.v`, `apf/apf_top.v`)
replaced by an additive overlay: one added output that marks a completed controller poll, so a Dock mouse report is taken only
when all its words have arrived. The overlay, its exact diffs and its pinned hashes are in `experiments/D2-pocket-top/pocket/apf_overlay/`
(`OVERLAY.md`); the build verifies it against Analogue's original files before applying it. No template line is changed or removed.

The CPU microcode is pinned:

- `experiments/D2-pocket-top/reference/microcode_pin_<pin>_public.json` (pin `rel` for std and a3, otherwise the profile's name)
  records the builder arguments and the SHA-256 of the three microcode images. The project generator refuses to run unless they
  rebuild exactly.
- It has the same arguments and image hashes as the pin of the released build (`microcode_pin_<pin>.json`, kept for reference).
  Only its record of the source tree differs and, for std, a3 and fx (fitted before the builder gained the m32 routines), the
  builder's SHA-256; the images it builds are the same bytes.

**m32 only:** `m32.rbf_r` was fitted before the Jurassic Park rebuild of `ana.rbf_r`, which changed the text of one file both
compile, `experiments/U1-universal/rtl/u1_hiscore_n.sv` (a parameter that only ana sets; inert in m32). Its fitted text is kept in
`experiments/M32-profile/fitted-source/`: copy it over the shared file before generating the m32 project, keep it there until the
bitstream is compiled and checked, and only then restore the shared file (`README.md` there). `tools/verify_release_inputs.py --profile m32` requires exactly that one replaced file.

For one profile (here ana; use the profile, seed and build directory of its row, and add `--synth-set speedmux` for m32):

```
git clone --recursive https://github.com/mmnbass/openfpga-System32
cd openfpga-System32
git clone https://github.com/open-fpga/core-template build/XFIT/template && git -C build/XFIT/template checkout da3a021b1eaf742604d86d8dc9b33a6666263e6a
T=$PWD/build/XFIT/template/src/fpga
python3 experiments/D2-pocket-top/gen_d2.py build/XFIT/gen --template "$T" --config rel --rel-profile ana
python3 experiments/D2-pocket-top/pocket/prepare_quartus_d2.py build/XFIT/gen build/XFIT/seed1 --template "$T" --seed 1 \
        --microcode-pin experiments/D2-pocket-top/reference/microcode_pin_ana_public.json
python3 tools/verify_release_inputs.py --profile ana      # prints RELEASE INPUTS IDENTICAL
# then compile build/XFIT/seed1/ga2_d2.qpf with Quartus Prime Lite, seed 1 (experiments/V2-datapath-floor/ci_quartus.sh)
```

Use the build directory of the profile's row, as the CI job did: the reference records its paths. Build one profile at a time in a
build directory (std and a3 share `build/D2REL`, the others `build/XFIT`; delete its `gen` and `seed*` directories before the next).
`tools/verify_release_inputs.py` compares the prepared project with the bitstream's configuration reference
(`experiments/D2-pocket-top/reference/d2_v050_<profile>_config_reference.json`, made from the fit's preserved records):

- **Identical:** every source file, every project file (including the two APF overlay files) and the three microcode images.
- **Accepted differences:** only the documented ones, each checked by the script and listed with its reason in
  `experiments/D2-pocket-top/reference/v050_documented_differences.json`:
  - the public pin's name and hash (two checks);
  - three directories compared file by file with the fitted tree, whose listing the script proves against the fit's tree id:
    `experiments/M1-functional` (one research log with a local path removed; for std, a3 and fx also the microcode builder, which
    gained the m32 routines after those fits), `experiments/U1-universal/rtl` (without one private input-readout diagnostic that no
    release build compiles; for std, a3 and fx also the files the later profiles added) and `experiments/WC-sim/rtl` (without one
    research simulation stub that the release build does not read); for ana, std2 and m32 also their game directories
    (`experiments/U1-universal/games_ana`, `experiments/U1-universal/games_std2`, `experiments/M32-profile/games_m32`: the
    regional versions' game files and, for std2, Arabian Fight's coin-chute and cabinet settings, added after the fits; game data
    for the Game files, not bitstream inputs);
  - for std, a3 and fx: eight generator and check scripts updated after those fits for the later profiles; for std2 and m32, the
    profile generator `experiments/U1-universal/prof_derive.py` (ana's new parameter). The generated files, every compiled source
    and the microcode images are byte-identical to the fit's;
  - for m32: `experiments/U1-universal/rtl/u1_hiscore_n.sv` replaced on disk by its fitted text from
    `experiments/M32-profile/fitted-source/` (the same object as the fitted tree's), and the project's record of that one modified file;
  - `references/s32` is commit `e967d72d`, the single child of the history-free snapshot `2b9c265d` of upstream `accd644`. It
    carries the same change as the upstream commit the release was built from (`accd644` with the V25 handshake texts
    removed from five files, `references-patches/s32/README.md`), without one diagnostic screenshot
    (`verif/modelsim_romboot/dump80.png`) that nothing builds or reads. The script checks its exact tree, so every other file is
    byte-identical to the built upstream's. Only the commit hash (in the gitlink, `UPSTREAM.lock` and the generated project's
    records) and the URL differ.
- **Paths:** the CI checkout root recorded in that reference is mapped onto your checkout before comparing.

The released fits' SHA-256 (`ga2_d2.rbf`, before the `.rbf_r` bit reversal): std `70749e7c…`, a3 `2925281c…`, fx `2c5957b3…`,
ana `058a6390…`, std2 `7213f2ba…`, m32 `8d73efd4…` (full values in each reference's `source_run.rbf_sha256`).

`tools/verify_release_inputs.py` checks the prepared project (the build inputs) only, independently of the installed Quartus
version: compile with the version named above (Quartus Prime Lite 25.1std.0, build 1129).

Several RTL files under `rtl/derived/` (and `experiments/P1-pocket-top/rtl/sim_variants/s32_core_p1.sv`) are generated from
upstream and from earlier stages by scripts in this tree: `experiments/P1-pocket-top/make_core_variant_p1.py`,
`experiments/D2-pocket-top/make_d2_derived.py`, `experiments/U1-universal/{univ_derive,u1_sprite_derive,rel_derive,prof_derive}.py`,
`experiments/M32-profile/m32_derive.py` (from `experiments/M32-profile/src/d2_core_top_fx_m32base.sv`), and the patch
`experiments/SP-sprite-path/rtl/derived/sp_sdram.diff`. The committed files are the ones the release bitstreams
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
  for testing Alien3! Thanks to u/BeyondWorld on Reddit for requesting the SegaSonic English support.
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
