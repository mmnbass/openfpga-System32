# Sega System 32 — v0.4.0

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
