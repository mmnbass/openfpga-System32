# Downstream changes to the upstream s32 snapshot

The upstream core is meathax/s32 at **accd644d139eb74110668b004abe2b48d8e4b07c** (GPL-3.0). This repository publishes it as the
history-free snapshot `2b9c265d` (branch `upstream/s32-accd644`: accd644's tree minus `verif/modelsim_romboot/dump80.png`), which stays
the source of v0.1.0 and v0.2.0. No history is rewritten.

## O5 (v0.3.0, 2026-12-05): V25 handshake texts removed

- **Commit:** `e967d72d408d3ac4ec1b1343ed6bd116337bc671` (tree `d567ec30adab329240fae176859d6b801b8d3225`), a single child of `2b9c265d`
  on the same branch, pinned in `UPSTREAM.lock` and the `references/s32` gitlink. The v0.3.0 bitstreams were built from the same five
  patched files on top of accd644 itself (commit `b90ce892041a0ae80855476bf38a024de6ebc64d`); `tools/verify_release_inputs.py` checks
  that the two are the same change.
- **Why:** the upstream source carries, as literal tables, the text two games' protection MCUs answer at boot: Golden Axe 2, 48
  bytes, and Arabian Fight, 13 bytes. From v0.3.0, the core reads Golden Axe's text from the user's own main ROM image at load
  time (`experiments/U1-universal/rtl/u1_v25_text.sv`), so the distributed source no longer needs it.
- **Where it applies:** both shipped bitstream profiles define `S32_V25_HW`, so no shipped bitstream instantiates the HLE that
  used the tables.

This record deliberately has **no unified diff**: its removed lines would carry the text. Each file is pinned instead by its
accd644 blob and its patched blob, which anyone holding accd644 can verify:

```
git -C references/s32 rev-parse accd644:<path>   # = "accd644 blob"
git -C references/s32 rev-parse HEAD:<path>      # = "patched blob"
```

| path | accd644 blob | patched blob | change | effect |
| --- | --- | --- | --- | --- |
| `rtl/prot/s32_prot.sv` | `97a1d19135e8cef552de56200e25892c4f0136b4` | `34b66bdcc3811d662e1408dfe54496b6f3dcd9d5` | `wake_ga2` returns 8'h20 and `wake_arf` returns 8'h2E for every index (distinct per game, so upstream's selector test still works); the two comment lines name the games instead of quoting them | the upstream HLE V25 fallback (simulation without `S32_V25_HW`) no longer answers the handshake; no shipped bitstream is affected |
| `verif/common/tb_v25_firmware.sv` | `3bd6ee4c7ddf4a854f5e3ab78b2c44177f074fe0` | `a8d8d3bb2bafcef765cbbc87f8e66e43e6ce7e3f` | the 48-byte expected table becomes one CRC-32 (`ABE6610C`) of the 48 observed bytes in address order | the bench still detects every single-byte error; its polling loop and timeout are unchanged |
| `verif/common/tb_core_ga2path.sv` | `e3760a4333cf313941aa0157b1988551e0d1234d` | `70c46b7bd11e22e74d6042bb50742d1baafd990d` | neutral comments; the character checks expect the placeholder 8'h20 | still tests the bus path |
| `verif/common/tb_v25_dpram.sv` | `bba766f5c74c2f92c0c39bc29a6981fd2c7dafff` | `2f84470e306805304cd69ece052a602b88c89a8d` | the checks expect 8'h20 (GA2) and 8'h2E (Arabian Fight) | still tests the table selector |
| `verif/mame/ga2_v25_ref.txt` | `8051f4007f204952ccfb6a9e083b2c68b1067dd0` | `a1258a132ef795559a0b74317e895dce4da071df` | the 48 nonzero text write records and the text bytes of `DPRAMFINAL` are redacted, under a one-line header | the evidence for the 18 retained numeric bytes (words 0-15 and the 0x7FE / 0x7FF stack writes) is kept |

Each modified file keeps its authorship, copyright and licence lines. Under its header it carries a dated modification notice
naming its accd644 blob (GPL-3.0 section 5(a)). Every other upstream file is byte-identical to accd644.

**Audit:** `tools/handshake_audit.py` checks the tree, the source archive and every package member for the removed texts. It
looks for literal, case-folded, hexadecimal, decimal and character-by-character forms, using digests only, so the tool contains
no copy of the text.
