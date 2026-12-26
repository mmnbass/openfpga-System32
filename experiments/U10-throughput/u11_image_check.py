#!/usr/bin/env python3
"""u11_image_check.py <mc dir> [--depth N] [--seq 0|1] [--ff 0|1] [--selftest]: fx-only gate for a control-store image against the fx store depth (U11).

Refuses (exit 1) an image that could address the store out of range:
  - more words than the depth;
  - any micro-address reachable from reset (word 0), from a dispatch-table entry or from a mode-table entry that is
    >= the image length: sequential fall-through (nxt 0, 2), jump / branch / call targets (nxt 1, 2, 3), the call's return
    address (upc + 1), the size-indexed jump (nxt 7: jaddr | size, all four sizes), and every dispatch / mode entry
    (nxt 5 / 6 targets).
  - (LIB-U10 review r1 #8) a dispatch table that is not exactly 256 entries or a mode table that is not exactly 512 (the
    sizes of v2_useq's dtab / mtab: a shorter file leaves entries undefined, a longer one is truncated);
  - (review r1 #8) a call / return imbalance: an exhaustive walk of (micro-address, return-address stack) from reset (word 0,
    empty stack), conditions free, every dispatch / mode entry at a dispatch / mode word, refuses a return with an empty stack
    (v2_useq would read the unreset stack) and a call with 4 return addresses held (the stack has 4 entries).
U12: the image must match the fx sequencer (v2_core_fx SEQ_FX, the wrapper's U12_SEQ_FX unless --seq N): with SEQ_FX = 1 every
dispatch word (NXT 5) carries its interrupt target (non-zero JADDR, an edge of every walk), and with SEQ_FX = 0 no word may use
the SEQ_FX forms (a NXT 5 JADDR, or CPOL on a NXT 1 jump); a mismatch is refused. (LIB-U12 review r1 #3) Static word checks, any
SEQ_FX: CPOL only on a branch (NXT 2) or, under SEQ_FX 1, on a jump (NXT 1, the exit form); an exit form carries none of the
fields the builder's sq rule excludes (SQ_UNSAFE: WR_DST, FLAG_UPD, REDIRECT, BUS_OP, MAR_LD, MD_START, IRQ_ACK, CONSUME, IMM_LD,
DEC_EA, MODM_SEL) and has IMM_OFS exactly 1 (the window position the dispatch word needs).
U13 (lib/u13, fast forms; README section 16): a dispatch entry may carry {ffm[6:0], ffb[8:0]} in bits 39:24; every set ffm bit k makes
word {ffb, k} a dispatch target (an edge of every walk and a root). The image must match the decoder (v2_decode_fx FF, the wrapper's
U13_SEQ_FF unless --ff N): with FF = 0 no entry may carry fast-form fields; with FF = 1 the image must have fast forms (LIB-U13 review
r1 #10: SEQ_FF 1 is only paired with an ff image) and a set ffm bit must name a non-empty word,
never on a two-byte opcode (fmt[6]) or under SEQ_FX 0, and opcodes that share a fast-form word must share their general routine
(uaddr), its operation / layout bits (fmt[11:7], fmt[5:4]), whether size 1 = size 2 (key 0) and the key: a template is built for one
routine. U13 2c (README 16.10): v2_decode_fx classifies opcodes >= 0xC0 by byte 1 with modm = opcode bit 0 (key 1); an ffm bit on a
class the decoder never produces for that opcode (key 1: slot 2, C0-CF at all, modm 1 opcodes only slots 1 / 3 / 4, modm 0 only 0 / 5 / 6)
is refused.
lib/m32 ff3 (--st 1: the m32 ST decoder, experiments/M32-profile/m32_derive.py DEC; run_d2.sh passes it when the build compiles
v2_decode_fx_m32.sv): a dispatch entry may also carry ffst (bit 40): the F2 D = 0 memory-destination classes 2-6 of a key-0 opcode
address words {ffb[8:1], 1, k}, so ffb must be even, the opcode below 0xC0, and those five words are fast-form targets (the same
checks as above). Without --st 1 any bit above 39 is refused (the fx decoder has 40-bit entries).
Since every target is < image length <= depth, the store index can never reach the depth. Run-time checks of the same in the
fx simulation list (tb/u10_obs.sv, added by review r1 #1): U11OOR (index >= depth) and U11STK (stack under- / overflow).
Depth default: the generated fx wrapper's U11_CS_DEPTH. Fail-closed in the committed fx path: run_d2.sh sim (profile fx) runs
this gate on the images of the run before the simulation starts.
Reads only the image files; prints counts, no addresses beyond the first offender's word index.
"""
import re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WRAP = HERE.parent / "U1-universal/rtl/derived/s32_v60_fx.sv"
sys.path.insert(0, str(HERE.parent / "V2-datapath-floor" / "sim"))
from microasm import FIELDS  # noqa: E402

XUNSAFE = ("WR_DST", "FLAG_UPD", "REDIRECT", "BUS_OP", "MAR_LD", "MD_START", "IRQ_ACK", "CONSUME", "IMM_LD", "DEC_EA", "MODM_SEL")


def fld(w, k):
    return (w >> FIELDS[k][0]) & ((1 << FIELDS[k][1]) - 1)


ST = 0   # lib/m32 ff3: the decoder has the store classes (--st 1)


def ff_targets(dt):
    """U13: {word: [opcodes]} of the fast-form targets of a dispatch table (ff3 under ST: + the store classes of bit 40)"""
    t = {}
    for op, e in enumerate(dt):
        m, b = (e >> 33) & 0x7F, (e >> 24) & 0x1FF
        for k in range(7):
            if (m >> k) & 1:
                t.setdefault((b << 3) | k, []).append(op)
        if ST and (e >> 40) & 1:
            for k in (2, 3, 4, 5, 6):
                t.setdefault((((b >> 1) << 1 | 1) << 3) | k, []).append(op)
    return t


def check(cw, dt, mt, depth, seq=0, ff=0):
    n = len(cw)
    bad = []
    FT = ff_targets(dt)
    if any(e >> 24 for e in dt) and not ff:
        bad.append(f"SEQ_FF 0: {sum(1 for e in dt if e >> 24)} dispatch entries carry fast-form fields (an ff image)")
    if ff and not FT:   # LIB-U13 review r1 #10: SEQ_FF 1 is only ever paired with an ff image (the pair a fit or a run uses is the pair the suites ran)
        bad.append("SEQ_FF 1: the image has no fast forms (pair SEQ_FF 1 only with an ff image; a non-ff image goes with SEQ_FF 0)")
    if any(e >> (41 if ST else 40) for e in dt) or any((e >> 24) and not (e >> 33) for e in dt):
        bad.append(f"dispatch entries with bits above {40 if ST else 39}, or an ffb without an ffm")
    sto = [o for o, e in enumerate(dt) if ST and (e >> 40) & 1]   # lib/m32 ff3
    if any((dt[o] >> 24) & 1 or o >= 0xC0 for o in sto):
        bad.append(f"ffst on opcode {[o for o in sto if (dt[o] >> 24) & 1 or o >= 0xC0][0]:02x}: an odd ffb (the store block is ffb | 1) or a key-1 opcode")
    if ff and FT:
        if not seq:
            bad.append("fast forms under SEQ_FX 0")
        for a, ops in sorted(FT.items()):
            if a >= n or cw[a] == 0:
                bad.append(f"fast-form slot word {a} (opcode {ops[0]:02x}) is empty or beyond the image"); break
            if any((dt[o] >> 18) & 1 for o in ops):
                bad.append(f"fast form on a two-byte opcode ({[f'{o:02x}' for o in ops if (dt[o] >> 18) & 1][0]})"); break
            w0 = cw[a]   # U13 2b: a slot word that loads from the window consumes past the last byte it loads, in the SAME word, so the core's
            #              fetch_short stall (CONSUME > avail) holds it until those bytes are queued (the dispatch itself waits only for byte 2 under
            #              key 0, bytes 0-1 under key 1)
            if fld(w0, "IMM_LD") and not (fld(w0, "IMM_OFS") + (1 << min(fld(w0, "IMM_SZ"), 2)) <= fld(w0, "CONSUME") <= 8):
                bad.append(f"fast-form slot word {a} loads window bytes {fld(w0, 'IMM_OFS')}.. beyond its CONSUME {fld(w0, 'CONSUME')} (not covered by fetch_short)"); break
            if len({(dt[o] & 0xFFF, (dt[o] >> 19) & 0x1F, (dt[o] >> 16) & 3, ((dt[o] >> 12) & 3) == ((dt[o] >> 14) & 3) if o < 0xC0 else None, o >= 0xC0)
                    for o in ops}) > 1:   # + size 1 = size 2 (MOV vs MOVZ; key 0 only: a key-1 routine has one operand size) + the key (2c)
                bad.append(f"fast-form word {a} shared by opcodes of different general routines / operations / keys ({' '.join(f'{o:02x}' for o in ops)})"); break
        # LIB-U13 review r1 #6: only a slot word may read the window or consume; every word reachable from a slot word before the dispatch
        # word (its continuations, ff_mid, fs_wb) runs after the instruction was consumed, so IMM_LD / CONSUME / DEC_EA / MODM_SEL there would
        # read the next instruction's bytes without a readiness rule
        # LIB-U13 review r2 #11: the walk carries the call stack (a return goes to the caller's i + 1, never assumed), and a fast form
        # may not use a mode dispatch (NXT 6), a multiway jump (NXT 7) or a return without a call: each is refused, not skipped
        slots = set(FT); seen_c, seen_s, todo_c, cflow = set(), set(), [(a, ()) for a in slots], []
        while todo_c:
            i, st = todo_c.pop()
            if (i, st) in seen_s or i >= n or (cw[i] & 7) == 5:
                continue
            seen_s.add((i, st)); seen_c.add(i); w = cw[i]; nx = w & 7; ja = (w >> 8) & 0xFFF
            nxt_ = [i + 1] if nx == 0 else [ja] if nx == 1 else [ja, i + 1] if nx in (2, 3) else [st[-1]] if nx == 4 and st else []   # 3: + the return address (LIB-U13C r2 R2-1)
            if any(x in slots for x in nxt_):   # LIB-U13C review r1 #3: a slot word is entered only from the dispatch (it reads the window / consumes)
                cflow.append(f"fast-form word {i} enters slot word {[x for x in nxt_ if x in slots][0]} (a slot word is entered only from the dispatch)"); continue
            if nx == 0: todo_c.append((i + 1, st))
            elif nx == 1: todo_c.append((ja, st))
            elif nx == 2: todo_c += [(ja, st), (i + 1, st)]
            elif nx == 3:
                if len(st) >= 4: cflow.append(f"fast-form word {i} calls deeper than 4"); continue
                todo_c.append((ja, st + (i + 1,)))
            elif nx == 4:
                if not st: cflow.append(f"fast-form word {i} returns without a call inside the fast form"); continue
                todo_c.append((st[-1], st[:-1]))
            else:
                cflow.append(f"fast-form word {i} uses NXT {nx} ({'mode dispatch' if nx == 6 else 'multiway jump'}), which the walk cannot follow")
        if cflow:
            bad.append(cflow[0])
        cbad = [i for i in sorted(seen_c - slots) if any(fld(cw[i], k) for k in ("IMM_LD", "CONSUME", "DEC_EA", "MODM_SEL"))]
        if cbad:
            bad.append(f"fast-form continuation word {cbad[0]} reads the window or consumes (" + ", ".join(k for k in ("IMM_LD", "CONSUME", "DEC_EA", "MODM_SEL") if fld(cw[cbad[0]], k)) + ")")
        for o, e in enumerate(dt):   # U13 2c: the decoder's two keys (v2_decode_fx: key 1 = opcode >= 0xC0, mode byte = byte 1, modm = opcode bit 0)
            m = (e >> 33) & 0x7F
            if not m:
                continue
            ok = 0x7F if o < 0xC0 else (0 if o < 0xD0 else (0b0011010 if o & 1 else 0b1100001))
            if m & ~ok:
                bad.append(f"ffm {m:07b} on opcode {o:02x}: class(es) {[k for k in range(7) if (m & ~ok) >> k & 1]} never produced for it by v2_decode_fx "
                           f"({'key 0' if o < 0xC0 else 'key 1, C0-CF have no specifier' if o < 0xD0 else 'key 1, modm %d' % (o & 1)})"); break
    d5 = [i for i, w in enumerate(cw) if (w & 7) == 5]
    xj = [i for i, w in enumerate(cw) if (w & 7) == 1 and (w >> 7) & 1]
    if seq and (not d5 or any(((cw[i] >> 8) & 0xFFF) == 0 for i in d5)):
        bad.append(f"SEQ_FX 1: {sum(((cw[i] >> 8) & 0xFFF) == 0 for i in d5)} of {len(d5)} dispatch words without an interrupt target (an image without the sq group)")
    if not seq and (xj or any((cw[i] >> 8) & 0xFFF for i in d5)):
        bad.append(f"SEQ_FX 0: the image uses the SEQ_FX forms ({len(xj)} exit jumps, {sum(bool((cw[i] >> 8) & 0xFFF) for i in d5)} dispatch words with a target)")
    cpb = [i for i, w in enumerate(cw) if fld(w, "CPOL") and fld(w, "NXT") not in ((1, 2) if seq else (2,))]
    if cpb:     # review r1 #3 (b); under SEQ_FX 0 a NXT 1 CPOL word is also reported by the inverse test above
        bad.append(f"CPOL on {len(cpb)} word(s) that are neither a branch{' nor a jump' if seq else ''} (first: word {cpb[0]}, nxt {fld(cw[cpb[0]], 'NXT')})")
    xf = [i for i in xj if fld(cw[i], "IMM_OFS") != 1 or any(fld(cw[i], k) for k in XUNSAFE)]
    if xf:      # review r1 #3 (c)
        bad.append(f"{len(xf)} exit form(s) with a side-effect field or IMM_OFS != 1 (first: word {xf[0]}: "
                   + ", ".join(k for k in XUNSAFE + ("IMM_OFS",) if (fld(cw[xf[0]], k) != 1 if k == "IMM_OFS" else fld(cw[xf[0]], k))) + ")")
    if n > depth:
        bad.append(f"image {n} words > store depth {depth}")
    roots = {0} | {e & 0xFFF for e in dt} | {e & 0xFFF for e in mt} | (set(FT) if ff else set())   # U13: + the fast-form targets
    seen, todo = set(), sorted(roots)
    for r in roots:
        if r >= n:
            bad.append(f"table / reset target word {r} >= image length {n}")
    while todo:
        i = todo.pop()
        if i in seen or i >= n:
            continue
        seen.add(i)
        w = cw[i]; nxt = w & 7; ja = (w >> 8) & 0xFFF
        tg = []
        if nxt in (0, 2, 3):
            tg.append(i + 1)            # fall-through, or the call's return address
        if nxt in (1, 2, 3):
            tg.append(ja)
        if nxt == 7:
            tg += [ja | s for s in range(4)]
        if nxt == 5 and ja:
            tg.append(ja)               # U12: the dispatch word's interrupt target
        for t in tg:
            if t >= n:
                bad.append(f"word {i} (nxt {nxt}) reaches word {t} >= image length {n}")
            else:
                todo.append(t)
    if len(dt) != 256:
        bad.append(f"dispatch table has {len(dt)} entries, not 256")
    if len(mt) != 512:
        bad.append(f"mode table has {len(mt)} entries, not 512")
    # call / return balance (review r1 #8)
    DT, MT = sorted({e & 0xFFF for e in dt} | (set(FT) if ff else set())), sorted({e & 0xFFF for e in mt})   # U13: + fast forms
    st_seen, work, maxd = set(), [(0, ())], 0
    while work and not any(b.startswith("stack") for b in bad):
        s = work.pop()
        if s in st_seen:
            continue
        st_seen.add(s)
        i, st = s
        if i >= n:
            continue                    # reported by the reachability walk above
        maxd = max(maxd, len(st))
        w = cw[i]; nxt = w & 7; ja = (w >> 8) & 0xFFF
        if nxt == 0:
            work.append((i + 1, st))
        elif nxt == 1:
            work.append((ja, st))
        elif nxt == 2:
            work += [(ja, st), (i + 1, st)]
        elif nxt == 3:
            if len(st) >= 4:
                bad.append(f"stack: word {i} calls with 4 return addresses held")
            else:
                work.append((ja, st + (i + 1,)))
        elif nxt == 4:
            if not st:
                bad.append(f"stack: word {i} returns with an empty stack")
            else:
                work.append((st[-1], st[:-1]))
        elif nxt == 5:
            work += [(x, st) for x in DT] + ([(ja, st)] if ja else [])     # U12: + the interrupt target
        elif nxt == 6:
            work += [(x, st) for x in MT]
        else:
            work += [(ja | k, st) for k in range(4)]
    return bad, (f"U11IMG depth={depth} seq_fx={seq} seq_ff={ff}{' st=1' if ST else ''} ff_words={len(FT)} dispatch_words={len(d5)} exit_jumps={len(xj)} image_words={n} reachable={len(seen)} roots={len(roots)} dispatch={len(dt)} mode={len(mt)} "
          f"stack_states={len(st_seen)} max_stack={maxd} offenders={len(bad)}")




def selftest(cw, dt, mt, depth, seq=0, ff=0):
    """negative controls: each mutated image must be refused (and the unmutated one accepted)"""
    def depths():
        d, seen, work = {}, set(), [(0, ())]
        DT, MT = sorted({e & 0xFFF for e in dt} | (set(ff_targets(dt)) if ff else set())), sorted({e & 0xFFF for e in mt})
        while work:
            s = work.pop()
            if s in seen or s[0] >= len(cw):
                continue
            seen.add(s); i, st = s; d.setdefault(i, set()).add(len(st)); w = cw[i]; nx = w & 7; ja = (w >> 8) & 0xFFF
            work += {0: [(i + 1, st)], 1: [(ja, st)], 2: [(ja, st), (i + 1, st)], 3: [(ja, st + (i + 1,))] if len(st) < 4 else [],
                     4: [(st[-1], st[:-1])] if st else [], 5: [(x, st) for x in DT] + ([(ja, st)] if ja else []), 6: [(x, st) for x in MT]}.get(nx, [(ja | k, st) for k in range(4)])
        return d
    d = depths()
    plain = [i for i in sorted(d) if cw[i] & 7 == 0 and i + 1 < len(cw)]
    at0 = next(i for i in plain if d[i] == {0}); at4 = next(i for i in plain if 4 in d[i])
    cases = {"unmutated": (cw, dt, mt, depth, False), "depth below length": (cw, dt, mt, len(cw) - 1, True),
             "target beyond image": ([w if i != at0 else (w & ~0xFFF07) | (len(cw) << 8) | 1 for i, w in enumerate(cw)], dt, mt, depth, True),
             "dispatch 255 entries": (cw, dt[:255], mt, depth, True), "mode 513 entries": (cw, dt, mt + [mt[0]], depth, True),
             "return at depth 0": ([w if i != at0 else (w & ~7) | 4 for i, w in enumerate(cw)], dt, mt, depth, True),
             "call at depth 4": ([w if i != at4 else (w & ~0xFFF07) | (at4 << 8) | 3 for i, w in enumerate(cw)], dt, mt, depth, True)}
    d5 = [i for i, w in enumerate(cw) if w & 7 == 5 and (w >> 8) & 0xFFF]
    if seq and d5:   # U12 (review r1 #11 iv): the dispatch word's interrupt target is an edge of the gate
        cases["dispatch interrupt target beyond image"] = ([w if i != d5[0] else (w & ~0xFFF00) | (len(cw) << 8) for i, w in enumerate(cw)], dt, mt, depth, True)
    # LIB-U12 review r1 #1 / #3: image vs SEQ_FX, both mismatches; CPOL on a non-branch; an exit form with a field
    cb = 1 << FIELDS["CPOL"][0]
    xj = [i for i, w in enumerate(cw) if w & 7 == 1 and w & cb]
    if seq and d5:
        cases["sq image under SEQ_FX 0"] = (cw, dt, mt, depth, True, 0)
        nsq = [w & ~0xFFF00 if w & 7 == 5 else (w & ~cb if w & 7 == 1 else w) for w in cw]   # the image without the sq forms
        cases["image without sq under SEQ_FX 1"] = (nsq, dt, mt, depth, True, 1)
    cases["CPOL on a fall-through word"] = ([w | cb if i == at0 else w for i, w in enumerate(cw)], dt, mt, depth, True)
    if seq and xj:
        for k, v in (("IMM_OFS 0", None), ("WR_DST 1", "WR_DST"), ("CONSUME 1", "CONSUME"), ("IMM_LD 1", "IMM_LD"), ("DEC_EA 1", "DEC_EA"), ("MODM_SEL 1", "MODM_SEL")):
            m = ((cw[xj[0]] & ~(7 << FIELDS["IMM_OFS"][0])) if v is None else cw[xj[0]] | (1 << FIELDS[v][0]))
            cases[f"exit form with {k}"] = ([m if i == xj[0] else w for i, w in enumerate(cw)], dt, mt, depth, True)
    FT = ff_targets(dt)
    if not FT:   # review r1 #10: a non-ff image under SEQ_FF 1
        cases["non-ff image under SEQ_FF 1"] = (cw, dt, mt, depth, True, seq, 1)
    if ST:   # lib/m32 ff3 negative controls
        so = [o for o in range(256) if (dt[o] >> 40) & 1]
        if so:
            cases["ffst on an odd ffb"] = (cw, [e ^ (1 << 24) if i == so[0] else e for i, e in enumerate(dt)], mt, depth, True)
            cases["ffst on a key-1 opcode"] = (cw, [e | (1 << 40) if i == 0xD8 else e for i, e in enumerate(dt)], mt, depth, True)
            sw = (((((dt[so[0]] >> 24) & 0x1FF) >> 1) << 1 | 1) << 3) | 5
            cases["ffst store word empty"] = ([0 if i == sw else w for i, w in enumerate(cw)], dt, mt, depth, True)
    if ff and FT:   # U13: fast-form negative controls
        a0, ops = sorted(FT.items())[0]
        cases["ff image under SEQ_FF 0"] = (cw, dt, mt, depth, True, seq, 0)
        cases["ff slot word emptied"] = ([0 if i == a0 else w for i, w in enumerate(cw)], dt, mt, depth, True)
        # a set mask bit on an empty slot word: a copy of ops[0]'s block with slot 6 emptied, appended, and ops[0] pointed at it (all of slots
        # 0..6 may be in use, U13 2b, so the empty slot is made rather than found)
        b0 = (dt[ops[0]] >> 24) & 0x1FF; cwp = cw + [0] * (-len(cw) % 8); nb = len(cwp) >> 3
        blk = [0 if k == 6 else cwp[(b0 << 3) | k] for k in range(8)]
        cases["ff bit on an empty slot"] = (cwp + blk, [(e & ~(0x1FF << 24)) | (nb << 24) | (1 << (33 + 6)) if i == ops[0] else e for i, e in enumerate(dt)],
                                            mt, depth, True)
        ldw = [x for x in sorted(FT) if fld(cw[x], "IMM_LD") and fld(cw[x], "IMM_OFS") >= 3]
        if ldw:   # a displacement loaded beyond the consume count (the word would read bytes fetch_short does not wait for)
            cases["ff displacement beyond CONSUME"] = ([(w & ~(((1 << FIELDS["CONSUME"][1]) - 1) << FIELDS["CONSUME"][0])) | (3 << FIELDS["CONSUME"][0])
                                                        if i == ldw[0] else w for i, w in enumerate(cw)], dt, mt, depth, True)
        cases["ff on a two-byte opcode"] = (cw, [e | (1 << 18) if i == ops[0] else e for i, e in enumerate(dt)], mt, depth, True)
        oth = next(o for o in range(256) if not (dt[o] >> 24) and (dt[o] & 0xFFF) != (dt[ops[0]] & 0xFFF))
        cases["ff word shared with another routine"] = (cw, [(e | (dt[ops[0]] >> 24 << 24)) if i == oth else e for i, e in enumerate(dt)], mt, depth, True)
        cases["ff target beyond image"] = (cw, [(e & ~(0x1FF << 24)) | (((len(cw) + 7) >> 3) << 24) if i == ops[0] else e for i, e in enumerate(dt)], mt, depth, True)
        cases["ff under SEQ_FX 0"] = (cw, dt, mt, depth, True, 0, 1)
        cases["ff image stripped of its fast forms under SEQ_FF 1"] = (cw, [e & 0xFFFFFF for e in dt], mt, depth, True, seq, 1)
        cont = sorted({(cw[x] >> 8) & 0xFFF for x in FT if (cw[x] & 7) == 1 and (cw[x] >> 8) & 0xFFF not in FT and (cw[(cw[x] >> 8) & 0xFFF] & 7) != 5})
        if cont:   # review r2 #11: control flow the walk refuses (on a reached continuation word)
            nf = FIELDS["NXT"]; ja_ = FIELDS["JADDR"]
            setj = lambda w, nx_, j_: (w & ~(((1 << nf[1]) - 1) << nf[0]) & ~(((1 << ja_[1]) - 1) << ja_[0])) | (nx_ << nf[0]) | (j_ << ja_[0])
            # LIB-U13C review r1 #3: a continuation that jumps into a slot word (here: the first continuation retargeted to another opcode's slot)
            sl2 = next(x for x in sorted(FT) if x != cont[0] and all(x != (cw[y] >> 8) & 0xFFF for y in FT if y == x))
            cases["ff continuation jumping into a slot word"] = ([setj(w, 1, sl2) if i_ == cont[0] else w for i_, w in enumerate(cw)], dt, mt, depth, True)
            # ... and a call chain deeper than 4 (a continuation word that calls itself)
            # LIB-U13C review r2 R2-1: a call whose return lands on a slot word (a slot word placed right after the calling continuation)
            sl3 = next(x for x in sorted(FT) if x - 1 not in FT)
            cases["ff call returning onto a slot word"] = ([setj(w, 3, (cw[cont[0]] >> 8) & 0xFFF if (cw[cont[0]] & 7) == 3 else cont[0] + 1) if i_ == sl3 - 1 else
                                                        setj(w, 1, sl3 - 1) if i_ == cont[0] else w for i_, w in enumerate(cw)], dt, mt, depth, True)
            cases["ff continuation calling deeper than 4"] = ([setj(w, 3, cont[0]) if i_ == cont[0] else w for i_, w in enumerate(cw)], dt, mt, depth, True)
            for v_, nm_ in ((6, "mode dispatch"), (7, "multiway jump"), (4, "return without a call")):
                c4 = next((x for x in cont if (cw[x] & 7) in (0, 1)), cont[0])
                cases[f"ff continuation word with a {nm_}"] = ([(w & ~(((1 << nf[1]) - 1) << nf[0])) | (v_ << nf[0]) if i_ == c4 else w for i_, w in enumerate(cw)], dt, mt, depth, True)
        if cont:   # review r1 #6: a continuation word that consumes / loads the window
            for k_ in ("CONSUME", "IMM_LD"):
                cases[f"ff continuation word with {k_}"] = ([w | (1 << FIELDS[k_][0]) if i == cont[0] else w for i, w in enumerate(cw)], dt, mt, depth, True)
        k1 = [o for o in range(0xC0, 0x100) if dt[o] >> 33]
        if k1:   # U13 2c: key-1 negatives
            o1 = next(o for o in k1 if o & 1); o0 = next(o for o in k1 if not o & 1)
            # a copy of o1's block (slot 2 filled with its slot-1 word) appended: only the key rule can refuse the bit-2 / C0-CF cases
            bk = (dt[o1] >> 24) & 0x1FF; cwq = cw + [0] * (-len(cw) % 8); nq = len(cwq) >> 3
            cpy = cwq + [cwq[(bk << 3) | (1 if k == 2 else k)] for k in range(8)]
            cases["fs ffm bit 2 on a key-1 opcode"] = (cpy, [(e & ~(0x1FF << 24)) | (nq << 24) | (1 << (33 + 2)) if i == o1 else e for i, e in enumerate(dt)],
                                                       mt, depth, True)
            cases["fs ffm on C0-CF (own block)"] = (cpy, [(dt[o1] & ~(0x1FF << 24) & ~0xFFFFFF) | (nq << 24) | (e & 0xFFFFFF) if i == 0xC6 else e
                                                          for i, e in enumerate(dt)], mt, depth, True)
            cases["fs modm-0 class on a modm-1 opcode"] = (cw, [e | (1 << 33) if i == o1 else e for i, e in enumerate(dt)], mt, depth, True)
            cases["fs modm-1 class on a modm-0 opcode"] = (cw, [e | (1 << (33 + 1)) if i == o0 else e for i, e in enumerate(dt)], mt, depth, True)
            cases["fs ffm on C0-CF"] = (cw, [(dt[o1] >> 24 << 24) | (e & 0xFFFFFF) if i == 0xC6 else e for i, e in enumerate(dt)], mt, depth, True)
            d1 = [x for x in sorted(FT) if x >> 3 == (dt[o0] >> 24) & 0x1FF and fld(cw[x], "IMM_LD")]
            cases["fs displacement beyond CONSUME"] = ([(w & ~(((1 << FIELDS["CONSUME"][1]) - 1) << FIELDS["CONSUME"][0])) | (2 << FIELDS["CONSUME"][0])
                                                        if i == d1[0] else w for i, w in enumerate(cw)], dt, mt, depth, True)
            g0 = next(o for o in range(0xC0) if dt[o] >> 33)
            cases["fs block on a key-0 opcode"] = (cw, [(dt[o1] >> 24 << 24) | (e & 0xFFFFFF) if i == g0 else e for i, e in enumerate(dt)], mt, depth, True)
    ok = True
    for k, (c, a, m, dp, want, *sq) in cases.items():
        bad, _ = check(c, a, m, dp, sq[0] if sq else seq, sq[1] if len(sq) > 1 else ff)
        r = bool(bad) == want; ok &= r
        print(f"  selftest {k}: {'refused' if bad else 'accepted'} ({'as required' if r else 'WRONG'})" + (f": {bad[0]}" if bad else ""))
    print("SELFTEST", "PASS" if ok else "FAIL"); return ok


def main():
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    mc = Path(a[0])
    depth = int(a[a.index("--depth") + 1]) if "--depth" in a else \
        int(re.search(r"`define U11_CS_DEPTH (\d+)", WRAP.read_text()).group(1))
    rd = lambda f: [int(l.split()[0], 16) for l in (mc / f).read_text().splitlines() if l.strip() and not l.startswith("//")]
    cw, dt, mt = rd("m1_cstore.hex"), rd("m1_dispatch.hex"), rd("m1_mode.hex")
    seq = int(a[a.index("--seq") + 1]) if "--seq" in a else \
        int(re.search(r"`define U12_SEQ_FX 1'b(\d)", WRAP.read_text()).group(1))
    ff = int(a[a.index("--ff") + 1]) if "--ff" in a else \
        int(re.search(r"`define U13_SEQ_FF 1'b(\d)", WRAP.read_text()).group(1))
    global ST
    ST = int(a[a.index("--st") + 1]) if "--st" in a else 0   # lib/m32 ff3
    if "--selftest" in a:
        sys.exit(0 if selftest(cw, dt, mt, depth, seq, ff) else 1)
    bad, line = check(cw, dt, mt, depth, seq, ff)
    print(line)
    for b in bad[:5]:
        print("  REFUSED:", b)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
