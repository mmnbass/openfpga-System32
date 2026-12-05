# SPDX-License-Identifier: GPL-3.0-or-later
# Compare sha256sum output for the mounted Cyclone V device tree with the
# audited listing of the pinned 25.1-cyclonev image. Exit 1 on any mismatch.
import gzip, sys
got = {}
for l in open(sys.argv[1]):
    h, p = l.rstrip("\n").split("  ", 1)
    got[p] = h
want, links = {}, {}
for l in gzip.open(sys.argv[2], "rt"):
    p, t, size, h, mode = l.rstrip("\n").split("\t")
    if t == "f":
        want[p] = h
    elif t == "h":                 # rdfind hard link: same content as its target
        links[p] = h
for p, tgt in links.items():
    want[p] = want[tgt]
match = sum(got.get(p) == h for p, h in want.items())
extra = len(set(got) - set(want))
print(f"devinfo files audited={len(want)} mounted={len(got)} identical={match} unexpected={extra}")
sys.exit(0 if match == len(want) and extra == 0 else 1)
