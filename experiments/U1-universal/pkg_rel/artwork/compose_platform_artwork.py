#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compose the System 32 platform artwork master (segas32_platform.png, 521x165, 8-bit grayscale) from the source photograph.

Run once by the maintainer; the package build does not run it. make_images.py converts the committed master PNG to the Pocket
format with the standard library only, so the build does not need this script, Pillow or the font.

Source photograph: Sega_astro_city_candy_cab.jpg, Wikimedia Commons, by 'The real dog god', public domain (PD-self). See SOURCE.md.
Steps (they reproduce the approved browser preview, D14 round 5):
  1. scale the photo to 521 px wide; take the 165-row band centred at 16 % of the scaled height (Lanczos);
  2. grayscale with Rec. 709 weights, then contrast 1.25 about mid-grey, then brightness 0.95 (CSS filter definitions, clamped);
  3. darken the right side: black at 0 % opacity at x = 368, rising linearly to 82 % at x = 433, constant to the right edge;
  4. "Sega" over "System 32" in white Helvetica Neue Medium, 20 px, both lines centred on x = 458, 3 px apart,
     the block centred vertically as in the preview (glyph ink spans rows 62-103). The text is drawn at 4x with a 1 px stroke
     (0.25 px at 1x) and box-reduced, then laid over the photo as coverage: this matches the weight of the macOS browser
     rendering in the approved preview (lettering ink within 1 %; Pillow's plain 1x rendering was 14 % lighter).
Requires Pillow and /System/Library/Fonts/HelveticaNeue.ttc (macOS). Usage: compose_platform_artwork.py <photo.jpg> <out.png>"""
import hashlib
import sys

from PIL import Image, ImageDraw, ImageFont

W, H = 521, 165
PHOTO_SHA1 = "0441d59981ec15182ca5d8a5ff0ee586726d8f10"     # as published by Wikimedia Commons for the file
CENTRE_Y, CONTRAST, BRIGHTNESS = 0.16, 1.25, 0.95
RAMP_X0, RAMP_X1, DARK = 368, 433, 0.82
TEXT_X, SIZE, GAP = 458, 20, 3
SUPERSAMPLE, STROKE = 4, 1
TEXT_DY = -2   # Pillow's 'mm' anchor sits 2 px below the canvas 'middle' baseline used in the approved preview (measured)
FONT, FACE = "/System/Library/Fonts/HelveticaNeue.ttc", 10   # face 10 = Helvetica Neue Medium (CSS weight 500)


def clamp(v):
    return 0.0 if v < 0 else 1.0 if v > 1 else v


def main(photo, out):
    data = open(photo, "rb").read()
    if hashlib.sha1(data).hexdigest() != PHOTO_SHA1:
        sys.exit("unexpected source photograph (SHA-1 mismatch)")
    src = Image.open(photo).convert("RGB")
    s = W / src.width
    hd = src.height * s
    y0 = min(0.0, max(H - hd, H / 2 - CENTRE_Y * hd))      # top of the scaled photo, in strip pixels
    top = -y0 / s
    band = src.resize((W, H), Image.LANCZOS, box=(0, top, src.width, top + H / s))
    px = band.load()
    out_img = Image.new("L", (W, H))
    o = out_img.load()
    for y in range(H):
        for x in range(W):
            r, g, b = (c / 255 for c in px[x, y])
            v = clamp(0.2126 * r + 0.7152 * g + 0.0722 * b)
            v = clamp((v - 0.5) * CONTRAST + 0.5)
            v = clamp(v * BRIGHTNESS)
            a = 0.0 if x <= RAMP_X0 else DARK if x >= RAMP_X1 else DARK * (x - RAMP_X0) / (RAMP_X1 - RAMP_X0)
            o[x, y] = round(255 * v * (1 - a))
    mask = Image.new("L", (W * SUPERSAMPLE, H * SUPERSAMPLE))
    d = ImageDraw.Draw(mask)
    f = ImageFont.truetype(FONT, SIZE * SUPERSAMPLE, index=FACE)
    assert f.getname() == ("Helvetica Neue", "Medium"), f.getname()
    block_top = H / 2 - (2 * SIZE + GAP) / 2
    for i, line in enumerate(("Sega", "System 32")):
        cy = block_top + i * (SIZE + GAP) + SIZE / 2 + TEXT_DY
        d.text((TEXT_X * SUPERSAMPLE, cy * SUPERSAMPLE), line, fill=255, font=f, anchor="mm",
               stroke_width=STROKE, stroke_fill=255)
    m = mask.reduce(SUPERSAMPLE).load()
    for y in range(H):
        for x in range(W):
            a = m[x, y] / 255
            o[x, y] = round(o[x, y] * (1 - a) + 255 * a)
    out_img.save(out, optimize=False)
    print(out, hashlib.sha256(open(out, "rb").read()).hexdigest())


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
