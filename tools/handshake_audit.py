#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Distribution audit for the removed V25 handshake texts (v0.3.0 D7 / O2-min + O5-min, docs: references-patches/s32/README.md).

This tool carries NO copy of either text. It holds only SHA-256 digests of every 16-byte window of Golden Axe's 48-byte text
(the windows lying wholly inside the game's public title, which files legitimately name, are left out), of the same
windows case-folded, and of Arabian Fight's 13-character text (exact and case-folded); they were made
privately from the original upstream file. Each scanned file is decoded into byte streams and every 16-byte and 13-byte window of
every stream is hashed and looked up:
  raw      the file's bytes, and the same bytes lower-cased (ASCII)
  hex      separate hex byte tokens in order of appearance: "77", "0x77", "8'h77", "\\x77" (not part of a longer word), and every
           run of 26 or more hex digits decoded at both alignments
  dec      decimal byte tokens 0-255 in order of appearance (not part of a longer word)
  chars    quoted single characters in order of appearance: "w" or 'w'
Zip, tar and gzip members are scanned recursively. A hit names the file (and member), the decoder and the byte offset in that
stream; it never prints the matched bytes. Exit 0 = CLEAN, 1 = hits, 2 = usage or refused input.
Fail-closed (Codex V030-O2-IMPL #6): a missing path, a directory without files, an unreadable file or archive member, or a corrupt
zip / gzip / tar refuses the audit (exit 2, "REFUSED"), never CLEAN. Every decoder has a positive control (raw, folded, hex tokens,
hex runs at both alignments, decimal, quoted characters, nested zip / tar.gz / gzip): tools/handshake_audit_controls.py in the
private research repository, run by its release compliance gate before this audit is trusted.

Usage: handshake_audit.py <path> [<path> ...]      (directories recursively; .git directories skipped)
       handshake_audit.py --selftest-digests       prints the digest counts (no scanning)
"""
import gzip
import hashlib
import io
import re
import sys
import tarfile
import zipfile
import zlib
from pathlib import Path

GA2_W16 = frozenset("""
1002c2cd25701b3987ddf532837dfb62c9ca40ea1a77d944c33b6e16a64fa2f7
3675846004c5453f559e17ce8a3df24a3dda3ce6d08cc28fae5da107696bbd7a
40930fa05fc58e16004a56e5f9570d4c40f6f8f47716daac76afdf984f210ada
4e691117d612c192a36278a57d6c1003aa959153629ca16de43a8f6a35f18f18
55fdc0d412209ec65d9b557d4b35549f0ce66d7e4bddc302e351eea76819fa59
5ba38cf6b9fa7e173567bd3763e1067e9b86e7ab0fcfe691e4511b77d775f47c
6662391aaf239f1ae9416522a123ac2634b40e4933b78924a6f227f0a4757932
6ac5354ebd78901afac784c6768902439819ceeb2e212d0d10917bfedf05459b
761d510d85c0dec01031ef341d401e9cbd3b98af1b0d6034c90efb7cddc0ff6f
9efa5d0f6697dd81c2b5ee1381565efa81dd625ad5985cd74de5fcf5b2dcecd8
a980a811e4c79f3088c5d4714fc210e5ce0c16a6aa6d696ef396996dbe48bc04
ae2a59dc77aea506b406c250dda995b4a2c9d349c5a5644e17e1bf0f4c1bdb57
c125c520febb2f3e71eb2e69152d53c739bf00b5b3e5b21046dcccb74c8a8683
c4c46d58fe8e779a2365204514aef0313d792d1a65cc17ec12111311a12bbc04
c8d40e66135dc5b6cc4141163eb63ae050a47fe83a15e0cb3ef9d9498a5ae3bf
f7756891766f8097399b595f8036c56adbab2847e743409c3111068c2b611e5c
fb0886da30478b4e60d53c79aba12d839033b440236d455c95ed6becff97dc04
""".split())
GA2_W16_FOLD = frozenset("""
0115eeb2cbda01f1a0f48a973cfa510de6297ea76af17895e5ede3efe05f26b8
0fef17c60903612615de9b6b695a30ef2d280eea39fc0aa8a1c7532ddfecc196
2ec9290282e0395f5e675fa8970d85ca64dbbf2899be631cdebdbbe16fb0d591
3776c57bcc8ce9c2c68b8c1faceca2b5c66aeb3223ab8cfea11d5660dd4bcd00
4403ea20224155a27830b966ab034f5a3b7f5b126d02241100d96edc1ed49de7
4f9c40cc17a293d5fe45afce958739db1188cd8ba84dcff216a763a3d238bd54
509ad3e6bcdde9f8e13ffa44d6868b0ac450fc8a44e5bb5693329bb506000d3c
75c4738aed7fd7f7223963bb25dd2f4a5b5b62d4725f9626f915b230b32195a2
8696047a95c291ae2444644193c8df56e1a49e792a598e3f8222d1c6080a4b44
89163093ff6b4eb4191af712734ca67ab3d1f0919439a3fbb8a37e09c08a3dec
94458daff277bc2092da9f399d7816e8c4458ca836e3a630ecd70693bd892151
9fed96b813232330b16e4979e6149f72b716db8c2e17725291b9843c7fa2b3ee
a34cfb127c9b0f93b39d25ac3b8f582414d407cdb676dc65b3aeeae853c0ba97
ae379b0e0761a86fc47078c37046c73b7ea947fcc458cc73572f2359430e30b6
b095b0edf1f24c2b601730e80bc858a29fb166c96e8987e4e56fac13340f146d
db07821ebb1c7a2bc5b37fd3bb26101ad120905b320d11e18bc5cdd4afb1c26a
e0f82d782da464a003e1fdbcbd14bf0b445739c33727463f77f3cdf18a30f87b
""".split())
ARF_W13 = frozenset("""
2e851ced7689a6af03f2480543c17dff0da714ca1b74f6019d9eb0fe662c311d
b2fe2dfa98f22635bf63776190582ac55295a7f811726cf5d7df5885a328af9c
""".split())
DIGESTS = {16: GA2_W16 | GA2_W16_FOLD, 13: ARF_W13}

HEX_TOK = re.compile(rb"(?:\\x|(?<![0-9A-Za-z_])(?:0x|8'h)?)([0-9A-Fa-f]{2})(?![0-9A-Za-z_])")   # \x escapes may abut
HEX_RUN = re.compile(rb"[0-9A-Fa-f]{26,}")
DEC_TOK = re.compile(rb"(?<![0-9A-Za-z_.])(\d{1,3})(?![0-9A-Za-z_.])")
CHR_TOK = re.compile(rb"([\"'])([\x20-\x7e])\1")


def streams(data):
    yield "raw", data
    yield "raw-fold", data.lower()
    yield "hex", bytes(int(m.group(1), 16) for m in HEX_TOK.finditer(data))
    for m in HEX_RUN.finditer(data):
        r = m.group(0)
        for a in (0, 1):
            s = r[a:]
            yield f"hexrun@{m.start()}+{a}", bytes.fromhex(s[: len(s) // 2 * 2].decode())
    yield "dec", bytes(v for v in (int(m.group(1)) for m in DEC_TOK.finditer(data)) if v <= 255)
    ch = bytes(m.group(2)[0] for m in CHR_TOK.finditer(data))
    yield "chars", ch
    yield "chars-fold", ch.lower()


def hits_in(data):
    out = []
    for name, s in streams(data):
        for w, dg in DIGESTS.items():
            for i in range(len(s) - w + 1):
                if hashlib.sha256(s[i:i + w]).hexdigest() in dg:
                    out.append((name, i)); break
    return out


class Refused(Exception):
    pass


def scan_bytes(label, data, report):
    # an input NAMED as an archive must open as that archive (Codex V030-O2-IMPL r2 #6): a zero-length or non-zip .zip, or a
    # .tar.gz / .tgz / .tar whose tar layer does not open, is refused instead of falling through to the raw scanner
    nm = label.rsplit("!", 1)[-1].lower()
    want = ("zip" if nm.endswith((".zip", ".jar")) else "tgz" if nm.endswith((".tar.gz", ".tgz")) else "tar" if nm.endswith(".tar")
            else "gz" if nm.endswith(".gz") else None)
    if want == "zip" and data[:4] not in (b"PK\x03\x04", b"PK\x05\x06"):
        raise Refused(f"not a zip archive {label}")
    if want in ("tgz", "gz") and data[:2] != b"\x1f\x8b":
        raise Refused(f"not a gzip stream {label}")
    if want == "tar":
        try:
            t = tarfile.open(fileobj=io.BytesIO(data), mode="r:")
        except (tarfile.TarError, OSError, EOFError) as e:
            raise Refused(f"corrupt tar {label}: {type(e).__name__}")
        try:
            with t:
                for m in t.getmembers():
                    if m.isfile():
                        scan_bytes(f"{label}!{m.name}", t.extractfile(m).read(), report)
        except (tarfile.TarError, OSError, EOFError) as e:
            raise Refused(f"corrupt tar {label}: {type(e).__name__}")
        return
    if data[:4] in (b"PK\x03\x04", b"PK\x05\x06"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for n in z.namelist():
                    if not n.endswith("/"):
                        scan_bytes(f"{label}!{n}", z.read(n), report)
        except (zipfile.BadZipFile, zipfile.LargeZipFile, OSError, EOFError, ValueError, zlib.error) as e:
            raise Refused(f"corrupt zip {label}: {type(e).__name__}")
        return
    if data[:2] == b"\x1f\x8b":
        try:
            raw = gzip.decompress(data)
        except (OSError, EOFError, zlib.error) as e:
            raise Refused(f"corrupt gzip {label}: {type(e).__name__}")
        try:
            t = tarfile.open(fileobj=io.BytesIO(raw), mode="r:")
        except (tarfile.TarError, OSError, EOFError) as e:
            if want == "tgz":
                raise Refused(f"corrupt tar {label}: {type(e).__name__}")
            scan_bytes(f"{label}!gunzip", raw, report); return
        try:
            with t:
                for m in t.getmembers():
                    if m.isfile():
                        scan_bytes(f"{label}!{m.name}", t.extractfile(m).read(), report)
        except (tarfile.TarError, OSError, EOFError, zlib.error) as e:
            raise Refused(f"corrupt tar {label}: {type(e).__name__}")
        return
    for name, off in hits_in(data):
        report.append(f"HIT {label} [{name} @ {off}]")


def main(args):
    if args == ["--selftest-digests"]:
        print(f"digests: GA2 16-byte {len(GA2_W16)} + folded {len(GA2_W16_FOLD)}, ARF 13-byte {len(ARF_W13)}")
        return 0
    if not args:
        print(__doc__); return 2
    report, n = [], 0
    try:
        for a in args:
            p = Path(a)
            if p.is_file():
                files = [p]
            elif p.is_dir():
                files = [f for f in sorted(p.rglob("*")) if f.is_file() and ".git" not in f.relative_to(p).parts]
                if not files:
                    raise Refused(f"directory without files: {a}")
            else:
                raise Refused(f"missing input: {a}")
            for f in files:
                n += 1
                try:
                    data = f.read_bytes()
                except OSError as e:
                    raise Refused(f"unreadable {f}: {type(e).__name__}")
                scan_bytes(str(f), data, report)
    except Refused as e:
        print(f"handshake audit: REFUSED ({e})")
        return 2
    for r in report:
        print(r)
    print(f"handshake audit: {n} files, {len(report)} hits: {'CLEAN' if not report else 'FOUND'}")
    return 0 if not report else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
