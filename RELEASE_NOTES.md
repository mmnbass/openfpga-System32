# Sega System 32 — v0.3.0

This release introduces Alien3: The Gun, with gun aiming by D-pad, analog stick or a USB mouse on the Dock.

## Supported games

Golden Axe: The Revenge of Death Adder

* World (Rev B)
* US (Rev A)
* Japan

Spider-Man: The Videogame

* World
* US (Rev A)
* Japan

SegaSonic the Hedgehog

* Japan (Rev C)
* Japan (Prototype)

Alien3: The Gun

* World — New
* US (Rev A) — New
* Japan — New

## New features

* Alien3: The Gun for one or two players, each aiming a gun sight with the D-pad or a docked analog controller's left stick.
* USB mouse aiming on the Dock for player 1 (left button = trigger, right button = the gun's second button).
* Mouse speed in the core menu (Slow, Normal, Fast, Very fast), kept for the next launch.
* Controller 1 + mouse in the core menu, for a mouse and a controller on the Dock together: Shares P1 (default: both control
  player 1) or Plays P2 (controller 1 is player 2), kept for the next launch.
* Persistent TOP 15 high scores in Alien3.
* Alien3's factory EEPROM (calibrated guns and factory settings) from your own MAME set: the ROM plugin and `build_roms.py` write it
  as `<set>_eeprom.bin`, and the core uses it only while the set has no save of its own.
* Updated ROM builder and ROM plugin (v0.3.0) supporting all eleven ROM sets.
* The core now recommends the ROM plugin: pupdate (5.9.0 or newer) offers to install it when it installs the core for the first
  time, and Pocket Sync (7.1 or newer) lists it among the core's suggested plugins.

* New platform artwork for the Pocket's library: a photograph of a Sega Astro City cabinet (public domain, Wikimedia Commons).

## Fixes

* Golden Axe (US) and Spider-Man (US) no longer pass a docked keyboard or mouse to players 3 and 4.

## Core improvements

* Expanded V60 CPU instruction support for Alien3.
* Alien3 runs on its own build of the core, selected automatically by its Game file; the other eight sets keep theirs. It is still
  one core with one entry in the Pocket's library.
* Alien3's sprite RAM in the Pocket's SRAM (Alien3 only).
* Dock mouse reports are taken when the Pocket's controller poll has completed: a small, additive change to two of Analogue's
  framework files, documented in `experiments/D2-pocket-top/pocket/apf_overlay/OVERLAY.md` and `THIRD_PARTY_NOTICES.md`.

## Upgrading from v0.2.0

Merge the new zip's folders onto the SD card as before (replacing individual files is fine). v0.3.0 replaces v0.2.0 in place.
The eight v0.2.0 Game files are replaced by new ones with the same names (they now select their build of the core
explicitly); their ROM images, configuration files and save names are unchanged: nothing needs to be renamed, deleted or rebuilt,
and each game's settings and high scores are kept. The new core menu items start at their defaults. To play
Alien3, build its images with the ROM plugin v0.3.0 or `build_roms.py` from this release.
<!-- PENDING(smoke test, D3): one sentence on the hardware upgrade test, added only after the public smoke test passes. -->

Upgrading from v0.1.0: follow the v0.1.0 steps in the README (remove the old Game files `ga2u.json` and `spidman.json`, and
rename the two saves).

## Hardware testing

* All three regional versions of Alien3: The Gun have been tested on Analogue Pocket hardware. The core supports D-pad, analog
  controller and Dock USB mouse aiming, including two-player configurations. Connect the mouse to the Dock's rear-left USB port (the tested
  configuration).
<!-- PENDING(smoke test, D5): one line on the public package's hardware smoke test, added only after it passes. -->

## Additional notes

* Without the factory EEPROM file, a new Alien3 installation starts like a board with an erased EEPROM: calibrate the guns with
  GUN ADJUSTMENT in the game's operator menu.
* Three- and four-player configurations have been validated in simulation but have not yet been tested
  on physical hardware. Community testing is welcome.
* No ROM or BIOS images are included. For compatibility and testing, the source and the `bitstream.rbf_r` bitstream keep a few small game-derived values: 18 numeric bytes of the reply of Golden Axe's sound / protection microcontroller that the core supplies in its place (`experiments/D2-pocket-top/rtl/derived/wc_v25_stub_hw.sv`; the reply's text is read from your own main ROM image at run time), ROM checksums used to verify your files and, in the upstream snapshot, short test vectors and traces. None of them is a ROM image.
* Spider-Man may reassign existing credits when changing cabinet size in individual coin mode. This is consistent with the
  original arcade software.

Enjoy!
