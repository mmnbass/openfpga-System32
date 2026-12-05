# APF template overlay (release configuration, v0.3.0)

The release core (`--config rel`) builds Analogue's core template (open-fpga/core-template at `da3a021`, v1.3.0) with two files
changed by **added lines only**. Every other template file is used exactly as Analogue publishes it.

| File | Change | Upstream SHA-256 (template `da3a021`) |
| --- | --- | --- |
| `apf/io_pad_controller.v` | one output, `cont_poll_done`: a toggle in the clock cycle that writes `cont4_trig` | `70cda74a...` |
| `apf/apf_top.v` | the wire and the two port connections that pass `cont_poll_done` to `core_top` | `6c24aa45...` |

The modified files, the exact unified diffs (`*.patch`) and the pinned hashes (`overlay.json`) are in this directory.
`../apf_overlay.py` is the single definition of the insertions.

## Why

The Pocket delivers a docked mouse report as three separate words of a 12-word poll: `cont4_key` (the counter), then
`cont4_joy` (X and the buttons), then `cont4_trig` (Y). The Pocket's microcontroller paces them; the receiver waits for each
word's edges, bounded only by its 28 ms exchange timeout. The unmodified receiver gives a core no way to tell when a report's
last word has landed.

The test candidates up to a3t7 therefore took each report a fixed 170 us after its counter word. If a word arrived later than
that, the report was applied with the previous report's value (Codex review A3M2, round 2, finding 1).

With `cont_poll_done`, the core (`experiments/U1-universal/rtl/u1_gun.sv`) takes a report when its poll has completed:
- every report is applied with its own X and Y, whatever the gaps between words (the first completed poll after the slot becomes a
  mouse only sets the baseline: its counter and buttons are recorded, its motion is not applied);
- an idle poll (same counter) changes nothing;
- a poll the receiver abandons before its 12th word produces no toggle, so a counter word is never applied alone.

The toggle marks the actual write of the 12th word (`cont4_trig`). If that write falls on the same clock edge as a reset or a
receiver timeout, the receiver still performs it, and the toggle comes with it: the three slot-4 words are then those of the
completed poll, so the report is coherent (Codex review V030, round 1, finding 5). The receiver bench drives reset pulses
around the end of the 12th word to cover this.

## What is not changed

The receiver's timing (BITLEN), polling (the poll request word and its 882 us period, the heartbeat), word decoding and
register writes, timeout and reset behaviour are all unchanged. The added register has a power-up value and no reset; a core uses
only its changes.

`experiments/D2-pocket-top/tb/run_tb_pad_overlay.sh` runs Analogue's receiver and the overlay side by side on the same Pocket-side
traffic. The traffic includes complete and abandoned polls, reset pulses, gaps up to 500 us, idle polls, counter wraparound and
device-type changes. The bench checks that:
- every original output is equal on every clock;
- the toggle flips exactly once per completed poll;
- at each toggle, the controller words are that poll's words;
- the toggle changes on exactly the clocks where the original receiver writes `cont4_trig` (P4), including resets swept across the
  end of the 12th word.

## How it is checked (nothing is waived)

- **`apf_overlay.py verify`:** the template files must have their pinned upstream hashes and the overlay files their pinned
  hashes. Each overlay must be byte-for-byte the template file plus the declared insertions; each patch must be exactly that diff
  and must remove no line. `apf_overlay.py selftest` holds 10 negative controls.
- **`prepare_quartus_d2.py`:** for `rel` only, it copies the template's `apf/` and then replaces the two files through
  `apf_overlay.apply`, which verifies first and refuses on any mismatch. `run.json` records the manifest hash.
- **`d2_project_check.py` C3:** for `rel`, the overlay must verify, and the two files must equal the verified overlay. Every other
  `apf/` file must still be byte-identical to the template. Negative controls: original file left in place, overlay tampered,
  original `apf_top.v`, another `apf/` file changed.
- **`tools/d2rbf_identity.py` (self-reference):** the two files are frozen to the overlay's pinned hashes only after checking that
  the base holds Analogue's originals. Every other frozen file is unchanged, and the overlay directory is a git object of the
  reference.

## Attribution and licence

Both files are Analogue Enterprises Limited's, from the Analogue Pocket Framework (APF), under Analogue's APF software licence,
whose header is kept unchanged at the top of each file. The inserted lines are marked `mmnbass` and dated. The overlay is
distributed with the core's source under the same terms as the unmodified APF files.
