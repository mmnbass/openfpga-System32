# Sega System 32 — v0.3.0

I'm excited to bring Alien3: The Gun to the Analogue Pocket! With this release, the Sega System 32 core now supports four arcade titles across eleven regional, revision and prototype ROM sets.

Alien3 supports handheld and docked play, including USB mouse aiming and two-player gameplay.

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

* World — NEW
* US (Rev A) — NEW
* Japan — NEW

## New features

* Alien3: The Gun with one- and two-player support.
* Gun aiming using the D-pad, analog stick or a USB mouse connected to the Dock.
* Four adjustable mouse sensitivity settings: Slow, Normal, Fast and Very fast.
* Configurable mouse and controller assignments, allowing a mouse and controller to share Player 1 or control separate players.
* Persistent high scores (TOP 15), gun calibration and operator settings in Alien3.
* Support for Alien3's factory EEPROM, extracted from your own MAME ROM sets for immediate play without manual gun calibration.
* Updated ROM builder and companion ROM plugin supporting all eleven sets.
* ROM plugin recommendations integrated into supported versions of pupdate and Pocket Sync.
* New Sega System 32 platform artwork featuring the Sega Astro City arcade cabinet.

## Fixes and core improvements

* Two FPGA build profiles, automatically selected when loading a game. All eleven sets remain accessible through a single Sega System 32 core, with no manual bitstream selection required.
* Expanded V60 CPU instruction support.
* Additional sprite memory support for Alien3.
* Improved handling of USB mouse reports from the Dock.
* Fixed an issue where docked keyboards and mice could interfere with Players 3 and 4 in Golden Axe (US) and Spider-Man (US).
* Golden Axe's protection handshake text is now read at runtime from the user's own ROM image rather than embedded in the core.

## Installing and upgrading

v0.3.0 replaces v0.2.0 in place. Existing ROM images, operator settings and high scores are preserved. There is no need to rebuild your existing ROM images or rename your saves.

To play Alien3, update the [Sega System 32 ROMs plugin](https://github.com/mmnbass/pocket-plugin-System32) to v0.3.0 and run it with your own MAME ROM sets, or use the updated `build_roms.py` included with this release.

For manual installation, merge the contents of the release ZIP with the existing folders on your SD card. Do not replace the entire Cores, Platforms or Assets folders.

Users upgrading directly from v0.1.0 should follow the migration instructions in the README.

## Hardware testing

All eleven supported ROM sets have been tested on Analogue Pocket hardware across the development and qualification of this release.

Testing includes handheld and docked gameplay, two-player configurations, USB mouse aiming, regional game switching, automatic switching between FPGA build profiles, and preservation of existing saves and operator settings.

The in-place upgrade from v0.2.0 and ROM generation through pupdate have also been verified.

Three- and four-player configurations have been validated in simulation but have not yet been tested on physical hardware. Community testing is welcome!

## Additional notes

* For USB mouse aiming, the Dock's rear-left USB port is the tested configuration.
* If a Dock input device becomes unresponsive or the mouse sight becomes stuck at a screen edge, power cycle the Dock and reconnect the Pocket. This resolved the intermittent input issues encountered during testing.
* If an Alien3 factory EEPROM file is unavailable, calibrate the gun sights through GUN ADJUSTMENT in the game's operator menu.
* For controller-only Alien3 gameplay, leave Controller 1 + mouse set to Shares P1.
* After exiting the operator menu in a game with persistent high scores, allow the game to resume normal operation for a few seconds before opening the Pocket menu or quitting.
* Spider-Man may reassign existing credits when changing cabinet size in individual coin mode, consistent with the original arcade software.
* No game ROM or BIOS images are included. For compatibility and testing, the source and standard bitstream retain a small number of game-derived values, including 18 numeric bytes of Golden Axe's protection reply, ROM verification checksums, and short test vectors and traces in the upstream snapshot. The protection reply's text is read from the user's own ROM at runtime.

See the README for complete installation instructions, controls, build documentation and credits.

Special thanks to Ethan for providing the Razer DeathAdder V2 mouse used for testing this release — a fittingly named peripheral for this core!

Enjoy!
