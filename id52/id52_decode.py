#!/usr/bin/env python3
"""Clean-room decoder scaffold for the Icom ID-52A/E PLUS firmware container.

Status: the container structure is fully reverse-engineered (see FIRMWARE_FORMAT.md)
and is parsed here directly from the official `.dat`. The per-byte body transform is a
real block cipher (compress-then-encrypt), proven not recoverable from ciphertext alone
(three images, no known plaintext). So this file does two things:

  1. `parse` / CLI `info`   -- works TODAY on a stock `.dat`: splits header, main
     segment (len = header word 0), static segment, and the 256-byte signature, and
     prints the map. No vendor bytes are embedded; supply your own `.dat`.

  2. `extract_from_ram`     -- works once you can DUMP RADIO RAM after an update: the
     bootloader decrypts the image into RAM, so the plaintext is sitting there in the
     clear. This scans a RAM dump for the decrypted ARM image (reset-vector table +
     low-entropy code) and carves it out, sidestepping the key entirely.

  3. `decrypt_body`         -- the hook to fill in when a flash/boot-ROM dump reveals
     the decrypt routine + key. It is a stub that raises until that algorithm is known;
     wiring it in is the only missing piece for a pure-`.dat` decode.

Nothing here reproduces Icom code or firmware bytes.
"""
from __future__ import annotations
import argparse
import struct
import math
from dataclasses import dataclass


HEADER_LEN = 0x5C
SUBHEADER_LEN = 0x10          # 16 bytes between word-0 payload and the next segment
SIG_LEN = 0x100              # 256-byte trailer (RSA-2048 signature / checksum) [INF]
MAGIC = bytes.fromhex("33886677")


@dataclass
class Container:
    magic: bytes
    version: str
    words: tuple               # 8 big-endian header words; word 0 = main-segment length
    main: bytes                # seg1, still encrypted
    static: bytes              # seg2, still encrypted (identical across versions)
    signature: bytes           # 256-byte trailer
    main_off: int
    static_off: int


def parse(data: bytes) -> Container:
    """Split a stock ID-52 PLUS `.dat` into its parts. Encryption is NOT undone."""
    if data[:4] != MAGIC:
        raise ValueError(f"bad magic {data[:4].hex()} (expected {MAGIC.hex()})")
    version = data[4:HEADER_LEN].split(b"\x00")[0].decode("latin1").rstrip()
    words = struct.unpack(">8I", data[0x3C:0x5C])
    main_len = words[0]
    main_off = HEADER_LEN
    static_off = HEADER_LEN + main_len + SUBHEADER_LEN
    main = data[main_off:static_off]
    static = data[static_off:len(data) - SIG_LEN]
    signature = data[len(data) - SIG_LEN:]
    return Container(data[:4], version, words, main, static, signature, main_off, static_off)


def _entropy(buf: bytes) -> float:
    if not buf:
        return 0.0
    hist = [0] * 256
    for b in buf:
        hist[b] += 1
    n = len(buf)
    return -sum((c / n) * math.log2(c / n) for c in hist if c)


# ARM 32-bit reset vector table: a run of `LDR pc,[pc,#imm]` = bytes `.. F0 9F E5`,
# which is how the RZ/A1 images start once decoded. The ID-52 CPU is not confirmed,
# so also look for a Cortex-M vector table (plausible 0x20000000-range initial SP).
_ARM_LDR_PC = bytes.fromhex("18F09FE5")


def extract_from_ram(ram: bytes, min_code: int = 0x4000) -> list[tuple[int, int, str]]:
    """Find decrypted-image candidates in a RAM dump.

    Returns (offset, length, reason) for regions that look like the plaintext firmware:
    an ARM/Thumb vector table, or a long low-entropy (code/data, not cipher) stretch.
    This is what you run after dumping RAM post-update; the plaintext is already there.
    """
    hits: list[tuple[int, int, str]] = []
    # 1) classic RZ/A1-style ARM vector table
    pos = ram.find(_ARM_LDR_PC)
    while pos != -1:
        hits.append((pos, 0, "arm ldr-pc vector table"))
        pos = ram.find(_ARM_LDR_PC, pos + 4)
    # 2) Cortex-M vector table: initial SP in a RAM range, reset vector odd (Thumb)
    for off in range(0, len(ram) - 8, 4):
        sp, rst = struct.unpack_from("<II", ram, off)
        if 0x20000000 <= sp <= 0x20200000 and 0x00000000 <= rst <= 0x20000000 and (rst & 1):
            hits.append((off, 0, "cortex-m vector table (SP+reset)"))
            break
    # 3) long low-entropy windows = plaintext code/data, not cipher (cipher ~8.0)
    win = 0x1000
    run_start = None
    for off in range(0, len(ram) - win, win):
        e = _entropy(ram[off:off + win])
        if e < 7.0:
            if run_start is None:
                run_start = off
        else:
            if run_start is not None and off - run_start >= min_code:
                hits.append((run_start, off - run_start, f"low-entropy region (~code/data)"))
            run_start = None
    if run_start is not None and len(ram) - run_start >= min_code:
        hits.append((run_start, len(ram) - run_start, "low-entropy region (~code/data)"))
    return hits


def decrypt_body(blob: bytes, key: bytes | None = None, routine=None) -> bytes:
    """Decrypt seg1/seg2. STUB.

    The body is compress-then-encrypt with a block cipher in a self-synchronising mode
    (FIRMWARE_FORMAT.md). The cipher and key are not recoverable from the `.dat`; they
    live in the radio's bootloader. Fill this in once a flash/boot-ROM dump reveals the
    algorithm, then the decompressed firmware comes straight from a stock `.dat`.
    """
    raise NotImplementedError(
        "ID-52 body cipher is unknown; supply the decrypt routine/key from a radio dump. "
        "Until then, use extract_from_ram() on a post-update RAM dump instead."
    )


def _cli():
    ap = argparse.ArgumentParser(description="ID-52 PLUS firmware container tool (clean-room).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_info = sub.add_parser("info", help="parse a stock .dat and print its layout")
    p_info.add_argument("dat")
    p_ram = sub.add_parser("ram", help="scan a RAM dump for the decrypted image")
    p_ram.add_argument("dump")
    args = ap.parse_args()

    if args.cmd == "info":
        data = open(args.dat, "rb").read()
        c = parse(data)
        print(f"magic     {c.magic.hex()}")
        print(f"version   {c.version!r}")
        print(f"words     {[hex(w) for w in c.words]}")
        print(f"main seg  0x{c.main_off:x} .. 0x{c.static_off:x}  (len 0x{len(c.main):x})  [encrypted]")
        print(f"static    0x{c.static_off:x} .. 0x{len(data) - SIG_LEN:x}  (len 0x{len(c.static):x})  [encrypted, static across versions]")
        print(f"signature 0x{len(data) - SIG_LEN:x} .. 0x{len(data):x}  (256 bytes)")
        print(f"main entropy  {_entropy(c.main[:1 << 20]):.3f}   static entropy {_entropy(c.static[:1 << 20]):.3f}")
    elif args.cmd == "ram":
        ram = open(args.dump, "rb").read()
        for off, length, why in extract_from_ram(ram):
            ln = f"len 0x{length:x}" if length else "marker"
            print(f"0x{off:08x}  {ln:<12} {why}")


if __name__ == "__main__":
    _cli()
