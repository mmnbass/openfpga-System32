#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Write the System 32 icon and platform image.
Icon: drawn from simple original shapes (a 5x7 pixel font of our own and a 'status band' motif), unchanged since v0.1.0.
Platform image (v0.3.0): converted from the committed master artwork/segas32_platform.png (8-bit grayscale, 521x165; a public
domain photograph with lettering, see artwork/SOURCE.md). Standard library only, so the build is deterministic.
Format: 16 bits per pixel as the byte pair (v, 0), stored rotated: columns from x = w-1 down to 0, each top to bottom.
Polarity: v = 255 - brightness (0 = white, 255 = black), as in the community platform images and the openFPGA Library's export
(measured 2026-12-05). The icon's bytes are unchanged since v0.1.0; its drawing code writes 255 for the background, which the
Pocket shows as black.
icon 36x36 = 2,592 bytes; platform image 521x165 = 171,930 bytes.
Usage: make_images.py <icon.bin out> <platform.bin out>"""
import struct
import sys
import zlib
from pathlib import Path

MASTER = Path(__file__).resolve().parent / "artwork" / "segas32_platform.png"

G = {
 "G": [".###.", "#...#", "#....", "#.###", "#...#", "#...#", ".###."],
 "A": [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
 "2": [".###.", "#...#", "....#", "...#.", "..#..", ".#...", "#####"],
 "D": ["####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."],
 "I": [".###.", "..#..", "..#..", "..#..", "..#..", "..#..", ".###."],
 "P": ["####.", "#...#", "#...#", "####.", "#....", "#....", "#...."],
 "L": ["#....", "#....", "#....", "#....", "#....", "#....", "#####"],
 "Y": ["#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."],
 "S": [".####", "#....", "#....", ".###.", "....#", "....#", "####."],          # SM1: added glyph (our own 5x7 shape)
 "3": ["####.", "....#", "....#", ".###.", "....#", "....#", "####."],          # U1: added glyphs (our own 5x7 shapes)
 "U": ["#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
 "N": ["#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#", "#...#"],
 "V": ["#...#", "#...#", "#...#", "#...#", ".#.#.", ".#.#.", "..#.."],
 "T": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."],          # rel: added glyphs (our own 5x7 shapes)
 "E": ["#####", "#....", "#....", "####.", "#....", "#....", "#####"],
 "M": ["#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"],
}

class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.px = [[255] * h for _ in range(w)]          # px[x][y]
    def rect(self, x0, y0, x1, y1, v=0):                 # x1, y1 exclusive
        for x in range(max(x0, 0), min(x1, self.w)):
            for y in range(max(y0, 0), min(y1, self.h)):
                self.px[x][y] = v
    def frame(self, t):
        self.rect(0, 0, self.w, t); self.rect(0, self.h - t, self.w, self.h)
        self.rect(0, 0, t, self.h); self.rect(self.w - t, 0, self.w, self.h)
    def text(self, s, x, y, scale, gap):
        for ch in s:
            if ch != " ":
                for r, row in enumerate(G[ch]):
                    for c, k in enumerate(row):
                        if k == "#":
                            self.rect(x + c * scale, y + r * scale, x + (c + 1) * scale, y + (r + 1) * scale)
            x += 5 * scale + gap
        return x
    def band(self, x, y, cell, n, step):                  # n small squares, the band motif (alternating fill)
        for i in range(n):
            if i % 2 == 0: self.rect(x + i * step, y, x + i * step + cell, y + cell)
            else:          # outline only
                self.rect(x + i * step, y, x + i * step + cell, y + cell)
                self.rect(x + i * step + 1, y + 1, x + i * step + cell - 1, y + cell - 1, 255)
    def bytes(self):
        out = bytearray()
        for x in reversed(range(self.w)):          # APF images are stored rotated 90 degrees: columns right to left (as the openFPGA
            for y in range(self.h):                # library's updater and Analogue-convention images such as openfpga-Jaguar's; v0.1 fix)
                out += bytes([self.px[x][y], 0])
        return bytes(out)

def icon():
    c = Canvas(36, 36); c.frame(2)
    c.text("S32", 3, 8, 2, 1)                  # 3 glyphs: 3*10 + 2*1 = 32 wide
    c.band(4, 26, 4, 7, 4 + 0)                 # 7 small cells, 4 px pitch (touching squares/outlines)
    return c.bytes()

def read_gray_png(path):
    """Minimal reader for an 8-bit grayscale, non-interlaced PNG. Returns (w, h, rows)."""
    b = Path(path).read_bytes()
    if b[:8] != b"\x89PNG\r\n\x1a\n": sys.exit(f"{path}: not a PNG")
    i, idat, hdr = 8, b"", None
    while i < len(b):
        n, t = struct.unpack(">I4s", b[i:i + 8]); c = b[i + 8:i + 8 + n]; i += 12 + n
        if t == b"IHDR": hdr = struct.unpack(">IIBBBBB", c)
        elif t == b"IDAT": idat += c
        elif t == b"IEND": break
    w, h, depth, ctype, _, _, interlace = hdr
    if (depth, ctype, interlace) != (8, 0, 0): sys.exit(f"{path}: need 8-bit grayscale, non-interlaced")
    raw, rows, prev = zlib.decompress(idat), [], bytearray(w)
    for y in range(h):
        f, line = raw[y * (w + 1)], bytearray(raw[y * (w + 1) + 1:(y + 1) * (w + 1)])
        for x in range(w):
            a = line[x - 1] if x else 0; up = prev[x]; ul = prev[x - 1] if x else 0
            if f == 1: line[x] = (line[x] + a) & 255
            elif f == 2: line[x] = (line[x] + up) & 255
            elif f == 3: line[x] = (line[x] + (a + up) // 2) & 255
            elif f == 4:
                pa, pb, pc = abs(up - ul), abs(a - ul), abs(a + up - 2 * ul)
                line[x] = (line[x] + (a if pa <= pb and pa <= pc else up if pb <= pc else ul)) & 255
            elif f != 0: sys.exit(f"{path}: bad filter {f}")
        rows.append(bytes(line)); prev = line
    return w, h, rows

def platform():
    w, h, rows = read_gray_png(MASTER)
    assert (w, h) == (521, 165)
    out = bytearray()
    for x in reversed(range(w)):
        for y in range(h):
            out += bytes([255 - rows[y][x], 0])
    return bytes(out)

if __name__ == "__main__":
    if len(sys.argv) != 3: sys.exit(__doc__)
    i, p = icon(), platform()
    assert len(i) == 2592 and len(p) == 171930
    Path(sys.argv[1]).write_bytes(i); Path(sys.argv[2]).write_bytes(p)
    print("icon", len(i), "platform", len(p))
