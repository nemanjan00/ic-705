# ID-52A/E PLUS firmware container format

Facts extracted from the official Icom update images (supply your own; nothing
vendor-owned is reproduced here). The question this answers: **is the ID-52 PLUS
image the same format our `icom_rza1_decode.py` reads for the IC-705 / IC-9700 /
IC-905 (RZ/A1 family)?** Answer: **no — related family, different container, not
decodable by the IC-705 tool.**

## Samples [HW]

| File | Ver | Date | Size | SHA-256 (of the .zip) |
|---|---|---|---|---|
| 52PLUSE113.dat | 1.13 | 2025-12-25 | 0x88308b | ac082aea116a6ba341cd49049d28f457dbe05dfa9695a104b0361d368ded18cc |
| 52PLUSE112.dat | 1.12 | 2025-08-29 | 0x882ef9 | (downloaded locally; gitignored) |

Source: icomjapan.com firmware posts 4523 (1.13) and 4440 (1.12); the post lists
ID-52A PLUS and ID-52E PLUS together, one `.dat` per package.

## Header [FW]

Plaintext, not obfuscated:

- `0x00`: 4-byte magic `33 88 66 77`. (IC-705 is `44 00 77 55`; different.)
- `0x04..0x3b`: space-padded version text, e.g. `3.31    2.20-E003.01-0000.101   0.101   1.00    1.00`.
  IC-705 uses fixed-width text instead; the first field tracks the package version
  (`3.21` in 1.12 -> `3.31` in 1.13).
- `0x3c..0x5b`: eight big-endian 32-bit words. In 1.13:
  `161999 1f8000 4d6d 8000 23a0a 40000 6f8ddd 1000000`.
  - **word 0 = payload length.** Between 1.12 and 1.13 it is the *only* header word
    that changes (`0x161807` -> `0x161999`), and the change (`+0x192`) equals the
    file-size growth exactly. So word 0 sizes the compressed payload; the other
    seven words are a fixed layout (addresses `1f8000`, `8000`, `40000`, `1000000`
    and constants), unchanged across versions. [FW]
- Body starts after the header (around `0x5c`).

## Body [FW]

- Max entropy: every 512 KB block is 8.0 bits/byte. So compressed or encrypted.
- **Not strong encryption:** ~38,000 repeated 8-byte sequences exist, at every byte
  alignment (not just 8-byte boundaries), clustered in ~300 regions. A good block
  cipher (ECB) or AES-CTR would have essentially none. Dominant repeat spacing is
  0x1100 (4352) bytes — plaintext row structure, not a cipher period (column-mode
  and XOR-period tests at 4352/2176 show no keystream).
- **Compressed, and obfuscated before compression:** straight Okumura LZSS on the
  body (and every ring-size / cursor / threshold / flag-order variant tried) yields
  only zero-fill garbage, so an obfuscation layer sits ahead of the compressor —
  a two-stage shape (obfuscation + compression), though the exact stages differ from the IC-705.

## Why the IC-705 tool fails [FW]

- No `0xFF` padding ramp anywhere (longest run of consecutive -1 byte deltas is 4;
  no +1 ramp either). The IC-705 decoder derives its per-model KEY from that ramp,
  so it aborts with "no 0xFF padding ramp found".
- The IC-705 autokey (plaintext-feedback, absolute-position: `plain[i] =
  stored[i] XOR ((prev_plain + i - KEY) & 255)`) was brute-forced over all 256 keys
  x 256 seeds at body offsets `0x3c/0x5c/0x60/0x64`; **no** combination yields a
  valid LZSS stream. Single-step ciphertext-feedback XOR variants (8 formulas x 256
  keys) give no entropy drop either. So the ID-52 obfuscation is a different
  transform, not just a different key.

## Container is multi-segment [FW]

Comparing 1.12 and 1.13 **aligned at the end** instead of the start overturns the
first (wrong) read of a whole-file avalanche:

- Aligned at offset 0 they look 99.09% different, but that is an alignment artifact:
  1.13 is 402 bytes longer and the tail is simply shifted down by 402.
- Aligned at the end (or 1.13 shifted back by 402) they are **99.99% identical**
  over the last ~7.3 MB.
- The only real change is the first ~0x161a00 bytes: the common prefix ends at
  offset 6 (the version text), and from b-offset 0x161a05 onward 1.13 equals 1.12
  shifted by +402, matching at 99.9966%.

So the image is **header + concatenated segments**:

| Region | Offset (1.13) | Size | Between versions |
|---|---|---|---|
| Header | 0x00 | 0x5c | word 0 bumped by +0x192 |
| Segment 1 (main program) | 0x5c | word 0 = 0x161999 | changed (code update), grew 402 bytes |
| Segment 2 (static data) | ~0x1619f5 | ~7.3 MB | byte-identical, only shifted |

There is no per-segment magic; segment 2 starts straight into high-entropy bytes,
its boundary fixed by header word 0.

## What changed 1.12 -> 1.13, exactly [FW]

Diffing under the +402 shift isolates every real change to three places; the rest
of segment 2 is a *pure offset* (byte-identical once moved):

1. **Header word 0 = length.** `0x161807 -> 0x161999`, up by `0x192` (402) = the
   file-size growth, and the only header word that moves. The other seven words
   (`0x1f8000`, `0x8000`, `0x40000`, `0x1000000`, ...) are load/RAM addresses and
   constants and do **not** change: appending data moves the length field, not the
   memory map.
2. **Segment 1** (the main program) is the actual code update; it grew 402 bytes.
   Changed region is `[0x6, 0x161a05)` in the 1.13 file.
3. **The final 256 bytes** differ completely (256/256 bytes, entropy ~7.1), while
   the 16 bytes just before them are identical across versions. A 256-byte trailer
   re-computed every release over the whole image = an **RSA-2048 signature or
   checksum block** [INF].

Boundary note: segment 2 content begins at `0x161a05`; `0x5c + word0 = 0x1619f5`,
16 bytes earlier, so segment 1 carries a small (~16-byte) header/alignment beyond
the word-0 payload length.

## The transform is position-independent [FW]

Segment 2 is byte-for-byte identical across versions **even though it now sits 402
bytes lower in the file**. A transform keyed on absolute file position could not do
that, so the obfuscation does **not** depend on absolute offset — it is either
position-independent (e.g. feedback on the ciphertext) or reset per segment. This
also explains the ~38,000 repeated 8-byte sequences: equal plaintext encodes to
equal bytes regardless of where it sits.

## What has been ruled out [FW]

Scored by whether de-obfuscation yields a decodable Okumura-LZSS stream (output
byte-variety), none of these crack segment 1 or 2:

- IC-705 autokey, absolute **and** segment-relative position, all 256 keys x 256
  seeds, at offsets 0x3c/0x5c/0x60/0x64.
- Single-tap feedback families (plaintext- and ciphertext-feedback, additive and
  XOR, no position term) x 256 keys x seeds.
- LZSS parameter sweeps (ring size, cursor, threshold, flag bit order) — raw and
  after each de-obfuscation above.

Statistical attack is weak here because the plaintext is compressed (max entropy,
no exploitable redundancy) and the transform form is unknown with several free
parameters.

## Status / next instrument

Container structure is solved (header + main-program segment sized by word 0 +
static segment); the per-byte obfuscation and the compressor are not yet inverted.
Because the plaintext is compressed and the transform is position-independent with
unknown form, blind cracking is unproductive. The efficient next instrument (per
METHODOLOGY: switch instruments early) is the ID-52 unpacker itself — the on-radio
bootloader or the PC updater that decodes the container — which is not in hand yet.
The compression is almost certainly not the IC-705's Okumura LZSS as-is (every
variant tried fails), so it may be a different codec; identify it from the unpacker.

## Three-version structural confirmation [HW]

| Ver | Size | word0 (seg1 len) | seg2 len | seg2 bytes |
|---|---|---|---|---|
| 1.11 | 0x883077 | 0x161985 | 0x721586 | identical |
| 1.12 | 0x882ef9 | 0x161807 | 0x721586 | identical |
| 1.13 | 0x88308b | 0x161999 | 0x721586 | identical |

seg2 is **byte-for-byte identical across all three versions** (100.0000% over 7.4 MB)
and its length `0x721586` never changes: a fully static ~7.47 MB object (DV/callsign
database or similar). seg1 end = `0x5c + word0 + 0x10`, so word0 is the main-segment
length past a 16-byte sub-header. Only seg1 and the 256-byte trailer change per release.

## Nature of the transform: block cipher or custom block codec, not standard compression [FW]

- **Near-uniform bytes.** Both segments: entropy 8.0, max byte frequency 0.41%
  (uniform = 0.39%), `00`/`ff` counts at the mean, chi-square ~820 over 7.4 MB. Any
  standard compressor (deflate/lzma/...) leaves far larger byte bias; this does not.
- **Exact repeated blocks on a 0x880 / 0x1100 grid.** The longest internal exact
  repeat is 14650 bytes; the GCD of all repeat deltas is 0x1100 (4352), deltas are
  multiples of 0x880 (2176), and the two copies of a repeat share the same residue
  mod 256. So identical input blocks map to identical output blocks on a fixed grid
  (position-independent) — the hallmark of ECB-mode encryption or block-independent
  coding, and the reason a range/entropy coder (lzma/gzip/zstd/brotli) is excluded
  (those leave no repeats).
- **Local, bounded edits.** A single firmware change produced a 221-byte,
  non-16-aligned ciphertext change within one block — not a whole-file avalanche and
  not clean 16-byte ECB blocks, so if it is a cipher the block is small and the
  record grid (0x880) is a container/page size, not the cipher block.
- **Everything standard fails.** IC-705 autokey (abs + relative position), single-tap
  plaintext/ciphertext feedback, period-0x1100 XOR keystream, raw LZSS (all param
  variants), deflate/gzip/zlib, lzma (raw/alone/xz), lz4, zstd, brotli — none decode
  either segment.

## Conclusion / next instrument [INF]

The ID-52 PLUS body is **not the IC-705 autokey+LZSS scheme**; it behaves like real
per-block encryption (or a custom block codec) with a per-model key, which is why no
public decoder exists and why ciphertext-only attacks fail. Three images without
known plaintext cannot invert it. The viable instruments are (a) the on-radio
bootloader that decrypts the image at update time, or (b) an official Icom tool —
neither in hand. Statistical/brute-force cracking from the images alone is not
expected to succeed.

## Decompression attempts (all negative) and why [FW]

Goal: recover the plaintext (ARM image) from seg1. The 256x17 = 0x1100 repeat grid
(and the factor 17 = a 1-flag + 8-token LZSS group) argued for an LZSS-family codec,
so the search centred there. Everything below was scored by whether the output is a
sane low-entropy image (not the all-zero garbage a wrong LZSS framing emits on random
input), at segment starts 0x3c/0x5c/0x60/0x64:

- Okumura/LZSS, full framing sweep: flag-bit polarity, MSB/LSB flag order, literal
  size (1-byte and fixed 2-byte / 17-byte groups), offset byte order, length nibble
  hi/lo, threshold 1-3, ring 4096/2048, cursor init 0/0xFEE/win-1. All -> zero-garbage.
- Pre-transforms before LZSS: IC-705 autokey (absolute and segment-relative position,
  256 keys x 256 seeds); single-tap plaintext- and ciphertext-feedback (xor/add, +/-K);
  keyless self-syncing transforms (running xor, running difference, 2-tap xor). None
  yield a decodable stream.
- Whole-stream codecs: zlib/raw-deflate/gzip (every wbits, dense+sparse offset scan),
  lzma (raw lc/lp/pb variants, alone, xz), lz4, zstd, brotli. All fail.
- Period-XOR keystream at P in {0x1100, 0x880, divisors}: column-mode keystream
  recovered and removed -> entropy stays 7.999. The 0x1100 region is a repeating
  plaintext *record*, not a keystream (no small-lag periodicity: lags 1-128 ~0.5%,
  lag 17/34/136 exactly 0%, lag 2176 = 94%, lag 4352 = 100%).

Why it resists: the obfuscation is **position-independent and self-synchronising**
(an insertion causes a pure shift; identical input blocks -> identical output blocks),
which hides the codec's byte structure, and it carries a per-model key/table that
ciphertext-only analysis of three images without known plaintext cannot recover.

## Proof the cipher is not shallow: cross-validation [FW]

A self-synchronising cipher with short (1-2 byte) ciphertext feedback would be
breakable by tabulating the keystream from ciphertext frequency. It is not:

- Keystream-table recovery with 2-byte ciphertext context (combiner XOR, keystream =
  per-context mode, assuming the plaintext has a dominant byte) looks promising
  *in-sample*: decrypt zero-fraction 0.085, entropy 7.93.
- But it **does not generalise**. Training the table on the first half of the body
  and applying it to the second half gives zero-fraction 0.023 (entropy 7.999),
  versus a shuffled-table control of 0.0039. The in-sample structure was overfitting.
- Depth-1 context is weaker still (mode-fraction 0.012 vs 0.004 uniform). The trend
  shows the real dependency is deeper than can be tabulated: at 3-byte context there
  are 16M contexts for 7.4M samples (sparser than one sample each), so frequency
  recovery is impossible.

- Adding data makes it *worse*, not better: a depth-2 table trained on the pooled
  v11+v12 bodies (272 samples/context, all 65536 contexts filled) applied to held-out
  v13 seg1 gives zero-fraction 0.0133 (lower than the single-version 0.023), entropy
  7.986. Real structure improves with more training data; this regresses toward the
  0.004 noise floor — conclusive that the depth-2 dependency is noise, not a cipher of
  that order.

This is the signature of a real block cipher used in a self-synchronising mode
(CFB/CBC-like): the keystream byte is a pseudo-random function of many previous
ciphertext bytes under a key, not a small lookup table. Ciphertext-only recovery of
such a function from three images, with no known plaintext, is not feasible.

(Note: the recovered output is `plaintext XOR plaintext_mode`; its ~7.9 entropy and
~5% max byte frequency indicate the plaintext under the cipher is itself compressed,
so the pipeline is **compress -> block-cipher encrypt**, double-protected.)

## The only viable instrument: extract the on-radio decoder [INF]

Decompression/decryption from the .dat alone is not expected to succeed. The image is
decoded at update time by the radio's bootloader (and/or a loader stub), which holds
the algorithm and key. The viable routes, all requiring the physical ID-52:

1. Dump the radio's internal flash / boot ROM and read the decode routine + key
   directly (same approach that made the IC-705 tractable via its decoded image).
2. Trace the update in a debugger: let the bootloader decode the SD .dat into RAM,
   then dump the plaintext image from RAM (sidesteps needing the key at all).
3. If an official Icom host tool ever decodes the image off-radio, capture it.

Until one of these provides known plaintext or the routine, the format stays
characterised (this document) but not inverted.

Evidence tags: [HW] measured on the official images; [FW] derived from those bytes.
