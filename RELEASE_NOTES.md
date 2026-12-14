# Sega System 32 — v0.3.1

SegaSonic the Hedgehog now supports analog sticks and a USB mouse or trackball on the Analogue Dock. This update is in place:
the games, ROM images, saves and settings from v0.3.0 are unchanged.

## New features

* SegaSonic the Hedgehog: each docked controller's left analog stick rolls its own player's trackball, at a speed that follows
  how far the stick is pushed, in any direction. The D-pad still works and takes over while it is pressed.
* SegaSonic the Hedgehog: a USB mouse or trackball on the Dock rolls Player 1's trackball. Left button: the game's button.
  Right button: start / join. Middle button: insert coin. The whole game can be played with the mouse alone.
* The core menu's Mouse speed setting (Slow, Normal, Fast, Very fast) now also applies to SegaSonic. Normal is one to one. It is
  one setting shared with Alien3.

## Notes

* Connect the controllers and the mouse you want before launching the core. The Dock decides which controller is which player;
  after changing them, return to the Pocket menu and launch the core again.
* Tested on hardware with DualSense controllers and a USB mouse, including three-player SegaSonic gameplay and mouse-only play
  with individual and common coin chutes.
* Golden Axe, Spider-Man and Alien3 play exactly as in v0.3.0. Alien3 uses the same FPGA bitstream as v0.3.0.

## Known limitations

* Connecting or reassigning controllers while the core is running may cause brief unintended player movement. Configure
  controllers before launching the core.
* Changing Mouse speed while moving the mouse may briefly interrupt movement. For best results, change sensitivity while the
  mouse is stationary.

## Installing and upgrading

v0.3.1 replaces v0.3.0 in place. Existing ROM images, operator settings, high scores and core menu settings are preserved.
The ROM plugin needs no update.

For manual installation, merge the contents of the release ZIP with the existing folders on your SD card. Do not replace the
entire Cores, Platforms or Assets folders.

## Additional notes

* No game ROM or BIOS images are included. For compatibility and testing, the source and standard bitstream retain a small number of game-derived values, including 18 numeric bytes of Golden Axe's protection reply, ROM verification checksums, and short test vectors and traces in the upstream snapshot. The protection reply's text is read from the user's own ROM at runtime.

See the README for complete installation instructions, controls, build documentation and credits.

Special thanks to Ana and Dave for helping test three-player SegaSonic the Hedgehog!

Enjoy!
