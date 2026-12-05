# Platform artwork: source and conversion

`Platforms/_images/segas32.bin` (521 × 165) is made from a photograph of a Sega Astro City arcade cabinet. The Astro City is the cabinet
type that housed many System 32 games.

| | |
| --- | --- |
| File | `Sega_astro_city_candy_cab.jpg` (in this directory, unmodified) |
| Source | https://commons.wikimedia.org/wiki/File:Sega_astro_city_candy_cab.jpg |
| Author | "The real dog god" (Wikimedia Commons user), photographed 2010 |
| Licence | Public domain: released by the author ({{PD-self}} on the file page, checked 2026-12-05). No attribution is required; it is credited here anyway |
| Size | 1798 × 2759, 749,923 bytes |
| SHA-1 | `0441d59981ec15182ca5d8a5ff0ee586726d8f10` (matches the value Wikimedia Commons publishes for the file) |
| SHA-256 | `aab783c3a56738ab995247ef75391baf0cc69870f5cc716e166a7885fef81adf` |

The photograph shows the cabinet's own markings ("SEGA", "ASTRO CITY", "FLAT SQUARE 29"). They are trademarks of Sega Corporation,
shown only as part of the photographed hardware. The lettering "Sega / System 32" was added for this project. No logo was added.

## How it is made

1. `compose_platform_artwork.py` (run once by the maintainer; needs Pillow and the macOS font Helvetica Neue) makes the master
   `segas32_platform.png`: an 8-bit grayscale image, 521 × 165. The script's header gives the crop, tone, darkening and lettering
   parameters. The master is committed, and the font is not distributed. The script checks the photograph's SHA-1.
2. `../make_images.py` (standard library only, run by `package_rel.sh` on every build) converts the master into the Pocket format.
   Each pixel is stored as the byte pair (255 − brightness, 0); the image is stored rotated, columns from right to left. The icon
   is unchanged.

Expected hashes: master PNG SHA-256 `4e4fb87e65ecf4d86878981772688cefa04910cc694857c41484e5dfae7d6bd9`; `segas32.bin` SHA-256
`2cd7b7e0bdeef7d0a7b6df048aa54e43fa0863b9e92ecc8bfee4b7cc15189b43`.
