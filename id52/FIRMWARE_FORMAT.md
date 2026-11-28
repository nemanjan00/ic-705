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
  the same two-stage shape as the IC-705.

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

## Version-to-version behaviour [FW]

- 1.12 vs 1.13 differ in 99.09% of bytes; longest identical run is 607 bytes; first
  diff at offset 6 (inside the version text). This avalanche confirms a chained
  transform (plaintext/position feedback) wrapping a compressor — consistent with a
  one-byte source change cascading through compression + keystream.

## Status / next instrument

The container is characterized but the exact obfuscation+compression is not yet
inverted. Blind brute force of the feedback polynomial is a large space; the
efficient next instrument (per METHODOLOGY: switch instruments early) is the ID-52
bootloader/updater that unpacks the image on the radio or on the PC, which decodes
the transform directly. Not in hand yet.

Evidence tags: [HW] measured on the official images; [FW] derived from those bytes.
