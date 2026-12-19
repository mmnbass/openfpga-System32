# Sega System 32 — v0.4.1

## v0.4.1 — SegaSonic the Hedgehog English Restoration

Two new optional SegaSonic entries, next to the unchanged Japanese ones:

- **SegaSonic the Hedgehog (English Restoration):** the game with its unused English dialogue switched on: how to play, the caged
  characters' lines and Eggman's speeches.
- **SegaSonic the Hedgehog (English Restoration, SatAM Robotnik):** the same, with the unused Western Robotnik graphics in place of
  Eggman.

The original Japanese voice audio is retained. Both entries are restored localization variants made from your own rev. C (`sonic`)
set, not dumps of an official international release. They are based on the research of Ryou, published on SUDDEN DESU:
https://sudden-desu.net/entry/segasonic-the-hedgehog-stage-select-and-debug-tools/

Both English Restoration variants have been tested successfully on Analogue Pocket hardware. Each entry keeps its own save;
controls, multiplayer and settings are those of the Japanese version. No bitstream changed.

Upgrading from v0.4.0: put your complete `sonic` set zip in `Assets/segas32/common` and run the ROM plugin v0.4.1 to add the two new
program images. Details, and the `build_roms.py` route, in the README.

## v0.4.0 — System 32 Expansion

Five more System 32 games across ten ROM sets!

### New games

| Game | Supported versions |
|---|---|
| Super Visual Football: European Sega Cup | Original, Rev A |
| Super Visual Soccer: Sega Cup | US, Rev A |
| The J.League 1994 | Japan, Japan Rev A |
| Dark Edge | World, Japan |
| Burning Rival | World, Japan |
| Dragon Ball Z: V.R. V.S. | Japan, Rev A |

### Features

- Two-player multiplayer via the Analogue Dock.
- Native gameplay controls, including six-button support where applicable.
- Arcade operator menus, cabinet configurations and individual/common coin chutes where supported.
- Persistent operator settings for each ROM set.
- High-score persistence for Dark Edge and Burning Rival (verified in simulation; hardware confirmation pending).
- Operator buttons support across all games, with dedicated Service and Test menu options for the newly supported titles.

All ten new ROM sets have been tested on Analogue Pocket hardware. Existing games retain their original bitstreams.

### Installing and upgrading

Existing ROM images, saves and settings are preserved when upgrading from previous releases.

Update the ROM builder plugin to v0.4.0 or use the included `build_roms.py` to prepare the newly supported games.

For manual installation, merge the release ZIP contents with the existing folders on your SD card.

### Known limitations

- No high-score table has been identified in the soccer games or Dragon Ball Z: V.R. V.S.

No game ROM or BIOS images are included. See the README for installation instructions, controls, technical documentation and credits.

Enjoy!
