#!/usr/bin/env python3
"""Extract the ELF payload from an unencrypted Vita FSELF.

This intentionally supports the VitaSDK-style fake SELF files used by
homebrew.  It is a small diagnostic helper, not a general SELF decryptor.
"""

from __future__ import annotations

import argparse
import struct
import zlib
from pathlib import Path


SCE_MAGIC = 0x454353
SCE_HEADER = struct.Struct("<IIHHI13Q")
ELF_HEADER = struct.Struct("<16sHHIIIIIHHHHHH")
PROGRAM_HEADER = struct.Struct("<8I")
SEGMENT_INFO = struct.Struct("<4Q")


def extract_fself_bytes(data: bytes) -> bytes:
    """Extract an ELF image from VitaSDK FSELF bytes."""

    if len(data) < SCE_HEADER.size:
        raise ValueError("file is too small to be a Vita FSELF")

    header = SCE_HEADER.unpack_from(data)
    if header[0] != SCE_MAGIC:
        raise ValueError("input is not a Vita FSELF")

    elf_size = header[6]
    elf_offset = header[11]
    phdr_offset = header[12]
    section_info_offset = header[14]

    elf_header = bytearray(data[elf_offset : elf_offset + ELF_HEADER.size])
    elf_fields = list(ELF_HEADER.unpack(elf_header))
    phoff = elf_fields[5]
    phentsize = elf_fields[9]
    phnum = elf_fields[10]
    if phentsize != PROGRAM_HEADER.size:
        raise ValueError(f"unsupported program-header size: {phentsize}")

    output = bytearray(elf_size)
    output[: len(elf_header)] = elf_header

    program_headers = []
    for index in range(phnum):
        raw = data[
            phdr_offset + index * phentsize : phdr_offset + (index + 1) * phentsize
        ]
        if len(raw) != phentsize:
            raise ValueError("truncated program-header table")
        output[phoff + index * phentsize : phoff + (index + 1) * phentsize] = raw
        program_headers.append(PROGRAM_HEADER.unpack(raw))

    for index, program_header in enumerate(program_headers):
        p_offset = program_header[1]
        p_filesz = program_header[4]
        info_offset = section_info_offset + index * SEGMENT_INFO.size
        segment_offset, segment_length, compression, encryption = SEGMENT_INFO.unpack_from(
            data, info_offset
        )
        if encryption != 2:
            raise ValueError(f"segment {index} is encrypted")
        packed = data[segment_offset : segment_offset + segment_length]
        if compression == 2:
            unpacked = zlib.decompress(packed)
        elif compression == 1:
            unpacked = packed
        else:
            raise ValueError(f"segment {index} has unknown compression {compression}")
        if len(unpacked) < p_filesz:
            raise ValueError(f"segment {index} decompressed short")
        output[p_offset : p_offset + p_filesz] = unpacked[:p_filesz]

    # Section tables are not present in FSELF payloads.
    elf_fields[6] = 0
    elf_fields[11] = 0
    elf_fields[12] = 0
    elf_fields[13] = 0
    output[: ELF_HEADER.size] = ELF_HEADER.pack(*elf_fields)
    return bytes(output)


def extract_fself(source: Path) -> bytes:
    return extract_fself_bytes(source.read_bytes())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_bytes(extract_fself(args.source))
    print(f"Extracted {args.output} ({args.output.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
