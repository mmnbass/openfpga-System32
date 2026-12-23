#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Remove tool run-time and machine data from Quartus logs and reports before they are shown or uploaded.

    redact.py filter                 stdin -> stdout (console output of a Quartus step)
    redact.py tree <dir>             every *.log / *.rpt / *.txt / *.summary under <dir>, in place; deletes *.flow.rpt
    redact.py check <dir>            exit 1 if any file under <dir> still has a removed item (fail-closed guard)

The public reports describe the design (resources, timing slack, gate verdicts, hashes). They carry no measurement of the tools
themselves: no elapsed, CPU or wall times, memory figures, processor counts, machine host names or OS details. Those are removed
line by line, and the report sections that consist of them are removed whole.
"""
import re, sys
from pathlib import Path

LINE = re.compile("|".join([
    r"[Ee]lapsed [Tt]ime", r"CPU [Tt]ime", r"[Pp]eak [Vv]irtual [Mm]emory", r"Processing (started|ended)",
    r"[Pp]arallel compilation", r"processors? (detected|used)", r"Number detected on machine", r"Average Processors Used",
    r"NUM_PARALLEL_PROCESSORS", r"Number of processors", r"Machine Hostname", r"\bHost(name| ID| id)\b", r"\bseconds\b.*\b(real|user|sys)\b",
    r"\b\d+(\.\d+)? ?(MB|GB|megabytes|gigabytes)\b.*\b(memory|RAM)\b", r"\b(memory|RAM)\b.*\b\d+(\.\d+)? ?(MB|GB|megabytes|gigabytes)\b",
]))
SECTION = re.compile(r"Elapsed Time|OS Summary|Parallel Compilation", re.I)
HEADER = re.compile(r"^; (.+?) +;$")


def redact(text):
    out, skip = [], False
    for l in text.splitlines():
        m = HEADER.match(l.rstrip())
        if m and l.count(";") == 2:                  # a section title (one cell); table rows have more cells
            skip = bool(SECTION.search(m.group(1)))
        if skip or LINE.search(l):
            continue
        out.append(l)
    return "\n".join(out) + ("\n" if text.endswith("\n") else "")


def files(d):
    return [p for p in Path(d).rglob("*") if p.is_file() and p.suffix in (".log", ".rpt", ".txt", ".summary", ".md", ".json", ".diff", ".qsf", ".before")]


def main(a):
    if a[:1] == ["filter"]:
        for l in sys.stdin:
            if not LINE.search(l): sys.stdout.write(l)
        return 0
    if a[:1] == ["tree"]:
        for p in Path(a[1]).rglob("*.flow.rpt"): p.unlink()
        for p in files(a[1]):
            t = p.read_text(encoding="latin-1"); r = redact(t)
            if r != t: p.write_text(r, encoding="latin-1")
        return 0
    if a[:1] == ["check"]:
        bad = [f"{p.name}:{i}" for p in files(a[1]) for i, l in enumerate(p.read_text(encoding="latin-1").splitlines(), 1) if LINE.search(l)]
        bad += [p.name for p in Path(a[1]).rglob("*.flow.rpt")]
        print(f"redaction check: {len(bad)} remaining item(s)" + (": " + ", ".join(bad[:20]) if bad else ""))
        return 1 if bad else 0
    print(__doc__); return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
