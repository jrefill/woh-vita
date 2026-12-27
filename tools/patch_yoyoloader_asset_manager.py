#!/usr/bin/env python3
"""Create a reversible YoYo Loader VPK with GetAssetManager JNI support.

YoYo Loader already hooks AAssetManager_fromJava() and AAssetManager_open(),
but its fake RunnerJNILib method table does not expose GetAssetManager.  Reuse
the GAMEPAD_DESCRIPTION object-return method ID: it returns a stable non-null
pointer, and AAssetManager_fromJava() deliberately ignores that object and
opens the active APK path itself.

This is deliberately a separate VPK; the input nightly is never modified.
"""

from __future__ import annotations

import argparse
import hashlib
import struct
import zipfile
import zlib
from pathlib import Path

from extract_vita_fself import (
    ELF_HEADER,
    PROGRAM_HEADER,
    SCE_HEADER,
    SCE_MAGIC,
    SEGMENT_INFO,
)


OLD = b"GamepadDescription\0"
NEW = b"GetAssetManager\0" + b"\0" * (len(OLD) - len(b"GetAssetManager\0"))
TARGETS = {"loader.bin", "loader2.bin"}
EBOOT = "eboot.bin"
GIT_VERSION_OLD = b"e32f68\0"
GIT_VERSION_NEW = b"dirty0\0"
PARAM_SFO = "sce_sys/param.sfo"
OLD_APP_VERSION = b"01.00"
NEW_APP_VERSION = b"01.05"
OLD_TITLE = b"YoYo Loader"
NEW_TITLE = b"YoYo AssetM"

# The loader initializes JNIEnv's CallStaticObjectMethodV slot (0x1CC), but
# this GameMaker runner invokes the non-V CallStaticObjectMethod slot (0x1C8)
# for GetAssetManager. Repurpose the unused CallStaticByteMethod assignment to
# populate 0x1C8 with the same CallStaticObjectMethodV-compatible trampoline.
# These Thumb-2 blocks are identical in the nightly's loader.bin and
# loader2.bin and preserve the executable layout.
OLD_STATIC_BYTE_ASSIGNMENT = bytes.fromhex(
    "41f61d73"  # movw r3,#0x1f1d (CallStaticByteMethod)
    "c8f20013"  # movt r3,#0x8100
    "c5f8e031"  # str.w r3,[r5,#0x1e0]
)
NEW_STATIC_OBJECT_ASSIGNMENT = bytes.fromhex(
    "47f2c953"  # movw r3,#0x75c9 (CallStaticObjectMethodV)
    "c8f20013"  # movt r3,#0x8100
    "c5f8c831"  # str.w r3,[r5,#0x1c8]
)

# GameMaker 2023.8 added a final dynamic-asset-delivery boolean to the native
# RunnerJNILib.Startup ABI.  This nightly YoYo Loader still calls the older
# six-argument signature, leaving the seventh argument undefined.  Redirect
# its call through the now-unused CallStaticByteMethod body (the assignment
# above repoints that JNI slot), set the missing stack argument to false, call
# the runner, restore the overwritten debug-string movw, and return to the
# instruction following it.
OLD_STARTUP_TRAMPOLINE = bytes.fromhex(
    "0ab9"      # cbnz r2,... (old CallStaticByteMethod body)
    "0020"      # movs r0,#0
    "7047"      # bx lr
    "48f2fc30"  # movw r0,#0x83fc
    "1146"      # mov r1,r2
)
NEW_STARTUP_TRAMPOLINE = bytes.fromhex(
    "0291"      # str r1,[sp,#8] (dynamicassetdelivery = false)
    "b847"      # blx r7 (RunnerJNILib.Startup)
    "49f60470"  # movw r0,#0x9f04 (restore following debug setup)
    "19f021ba"  # b.w 0x8101b36a
)
OLD_STARTUP_CALLSITE = bytes.fromhex(
    "b847"      # blx r7
    "49f60470"  # movw r0,#0x9f04
)
NEW_STARTUP_CALLSITE = bytes.fromhex(
    "e6f7dabd"  # b.w 0x81001f1c (Startup trampoline)
    "00bf"      # nop
)
OLD_STARTUP_TRAMPOLINE_LOADER2 = bytes.fromhex(
    "0ab90020704748f64c501146"
)
NEW_STARTUP_TRAMPOLINE_LOADER2 = bytes.fromhex(
    "0291b8474af6540019f025ba"
)
OLD_STARTUP_CALLSITE_LOADER2 = bytes.fromhex(
    "b8474af65400"
)
NEW_STARTUP_CALLSITE_LOADER2 = bytes.fromhex(
    "e6f7d6bd00bf"
)

STARTUP_PATCHES = {
    "loader.bin": (
        OLD_STARTUP_TRAMPOLINE,
        NEW_STARTUP_TRAMPOLINE,
        OLD_STARTUP_CALLSITE,
        NEW_STARTUP_CALLSITE,
    ),
    "loader2.bin": (
        OLD_STARTUP_TRAMPOLINE_LOADER2,
        NEW_STARTUP_TRAMPOLINE_LOADER2,
        OLD_STARTUP_CALLSITE_LOADER2,
        NEW_STARTUP_CALLSITE_LOADER2,
    ),
}

# Some newer runners query a large JNI method set during Startup.  YoYo
# Loader's fallback paths log every name it does not implement before
# returning method ID 0.  On the 2022.5 runner that diagnostic path corrupts
# the resolver's return chain (the observed saved LR becomes 0xffffffff).
# Skip only the diagnostic call; the original UNKNOWN return value remains.
UNKNOWN_METHOD_LOG_PATCHES = {
    "loader.bin": (
        bytes.fromhex("48f28c302946c8f22c10fff735ff"),
        bytes.fromhex("05e000bf00bf00bf00bf00bf00bf"),
        bytes.fromhex("48f2c0302946c8f22c10fff713ff"),
        bytes.fromhex("05e000bf00bf00bf00bf00bf00bf"),
    ),
    "loader2.bin": (
        bytes.fromhex("48f6dc402946c8f22c10fff735ff"),
        bytes.fromhex("05e000bf00bf00bf00bf00bf00bf"),
        bytes.fromhex("48f610502946c8f22c10fff713ff"),
        bytes.fromhex("05e000bf00bf00bf00bf00bf00bf"),
    ),
}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().upper()


def align(value: int, alignment: int) -> int:
    return (value + alignment - 1) & ~(alignment - 1)


def patch_fself(
    original: bytes,
    old: bytes = OLD,
    new: bytes = NEW,
    label: str = "GamepadDescription JNI slot",
) -> bytes:
    if len(old) != len(new):
        raise ValueError("FSELF replacement must preserve byte length")
    header = list(SCE_HEADER.unpack_from(original))
    if header[0] != SCE_MAGIC:
        raise ValueError("loader is not a Vita FSELF")

    header_len = header[5]
    elf_size = header[6]
    elf_offset = header[11]
    phdr_offset = header[12]
    section_info_offset = header[14]
    controlinfo_offset = header[16]
    elf_fields = list(ELF_HEADER.unpack_from(original, elf_offset))
    phoff = elf_fields[5]
    phentsize = elf_fields[9]
    phnum = elf_fields[10]
    if phentsize != PROGRAM_HEADER.size:
        raise ValueError(f"unsupported program-header size: {phentsize}")

    program_headers = [
        PROGRAM_HEADER.unpack_from(original, phdr_offset + index * phentsize)
        for index in range(phnum)
    ]
    segment_infos = [
        SEGMENT_INFO.unpack_from(
            original, section_info_offset + index * SEGMENT_INFO.size
        )
        for index in range(phnum)
    ]
    segments: list[bytearray] = []
    for index, (program_header, info) in enumerate(
        zip(program_headers, segment_infos)
    ):
        p_filesz = program_header[4]
        offset, length, compression, encryption = info
        if encryption != 2:
            raise ValueError(f"segment {index} is encrypted")
        packed = original[offset : offset + length]
        if compression == 2:
            raw = zlib.decompress(packed)
        elif compression == 1:
            raw = packed
        else:
            raise ValueError(f"segment {index} has unknown compression {compression}")
        if len(raw) < p_filesz:
            raise ValueError(f"segment {index} decompressed short")
        segments.append(bytearray(raw[:p_filesz]))

    matches: list[tuple[int, int]] = []
    for segment_index, segment in enumerate(segments):
        start = 0
        while True:
            found = segment.find(old, start)
            if found < 0:
                break
            matches.append((segment_index, found))
            start = found + 1
    if len(matches) != 1:
        raise RuntimeError(f"expected one {label}, found {len(matches)}")
    segment_index, offset = matches[0]
    segments[segment_index][offset : offset + len(old)] = new

    # Recreate the VELF image used by the fake SELF's digest record.
    elf_image = bytearray(elf_size)
    elf_image[: ELF_HEADER.size] = original[
        elf_offset : elf_offset + ELF_HEADER.size
    ]
    for index, (program_header, segment) in enumerate(zip(program_headers, segments)):
        raw_phdr = original[
            phdr_offset + index * phentsize : phdr_offset + (index + 1) * phentsize
        ]
        elf_image[
            phoff + index * phentsize : phoff + (index + 1) * phentsize
        ] = raw_phdr
        p_offset = program_header[1]
        elf_image[p_offset : p_offset + len(segment)] = segment
    elf_fields[6] = 0
    elf_fields[11] = 0
    elf_fields[12] = 0
    elf_fields[13] = 0
    elf_image[: ELF_HEADER.size] = ELF_HEADER.pack(*elf_fields)
    elf_digest = hashlib.sha256(elf_image).digest()

    rebuilt = bytearray(original[:header_len])
    cursor = header_len
    new_infos = []
    for segment, old_info in zip(segments, segment_infos):
        _, _, compression, encryption = old_info
        cursor = align(cursor, 16)
        if len(rebuilt) < cursor:
            rebuilt.extend(b"\0" * (cursor - len(rebuilt)))
        packed = zlib.compress(bytes(segment), level=9) if compression == 2 else bytes(segment)
        packed += b"\0" * (align(len(packed), 4) - len(packed))
        new_infos.append((cursor, len(packed), compression, encryption))
        rebuilt.extend(packed)
        cursor += len(packed)

    header[7] = len(rebuilt)
    SCE_HEADER.pack_into(rebuilt, 0, *header)
    for index, info in enumerate(new_infos):
        SEGMENT_INFO.pack_into(
            rebuilt, section_info_offset + index * SEGMENT_INFO.size, *info
        )

    cursor = controlinfo_offset
    control_end = controlinfo_offset + header[17]
    while cursor + 16 <= control_end:
        control_type, control_size, _, _ = struct.unpack_from("<4I", rebuilt, cursor)
        if control_size < 16 or cursor + control_size > control_end:
            raise ValueError("invalid FSELF control-info table")
        if control_type == 4:
            rebuilt[cursor + 0x24 : cursor + 0x44] = elf_digest
            break
        cursor += control_size
    else:
        raise ValueError("FSELF ELF-digest control record not found")

    return bytes(rebuilt)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    source = args.source.resolve()
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)

    patched: dict[str, tuple[str, str]] = {}
    with zipfile.ZipFile(source) as src, zipfile.ZipFile(output, "w") as dst:
        for entry in src.infolist():
            data = src.read(entry)
            if entry.filename in TARGETS:
                before = sha256(data)
                old_trampoline, new_trampoline, old_callsite, new_callsite = (
                    STARTUP_PATCHES[entry.filename]
                )
                data = patch_fself(data)
                data = patch_fself(
                    data,
                    OLD_STATIC_BYTE_ASSIGNMENT,
                    NEW_STATIC_OBJECT_ASSIGNMENT,
                    "CallStaticObjectMethod JNI slot",
                )
                data = patch_fself(
                    data,
                    old_callsite,
                    new_callsite,
                    "seven-argument Startup callsite",
                )
                data = patch_fself(
                    data,
                    old_trampoline,
                    new_trampoline,
                    "seven-argument Startup trampoline",
                )
                (
                    old_method_log,
                    new_method_log,
                    old_static_method_log,
                    new_static_method_log,
                ) = UNKNOWN_METHOD_LOG_PATCHES[entry.filename]
                data = patch_fself(
                    data,
                    old_method_log,
                    new_method_log,
                    "unknown JNI method diagnostic",
                )
                data = patch_fself(
                    data,
                    old_static_method_log,
                    new_static_method_log,
                    "unknown static JNI method diagnostic",
                )
                patched[entry.filename] = (before, sha256(data))
            elif entry.filename == EBOOT:
                before = sha256(data)
                data = patch_fself(
                    data,
                    GIT_VERSION_OLD,
                    GIT_VERSION_NEW,
                    "selector Git version",
                )
                patched[entry.filename] = (before, sha256(data))
            elif entry.filename == PARAM_SFO:
                if data.count(OLD_APP_VERSION) != 1:
                    raise RuntimeError("PARAM.SFO does not contain the expected app version")
                if data.count(OLD_TITLE) != 2:
                    raise RuntimeError("PARAM.SFO does not contain the expected titles")
                data = data.replace(OLD_APP_VERSION, NEW_APP_VERSION)
                data = data.replace(OLD_TITLE, NEW_TITLE)
            dst.writestr(entry, data)

    expected_targets = TARGETS | {EBOOT}
    if set(patched) != expected_targets:
        missing = sorted(expected_targets - set(patched))
        raise RuntimeError("VPK is missing loader targets: " + ", ".join(missing))

    with zipfile.ZipFile(output) as check:
        corrupt = check.testzip()
        if corrupt:
            raise RuntimeError(f"CRC failure in output VPK: {corrupt}")
        for name in TARGETS:
            data = check.read(name)
            old_trampoline, new_trampoline, old_callsite, new_callsite = (
                STARTUP_PATCHES[name]
            )
            # Re-run the parser as an integrity check. A second patch must fail
            # because the original JNI slot no longer exists.
            try:
                patch_fself(data)
            except RuntimeError as error:
                if "found 0" not in str(error):
                    raise
            else:
                raise RuntimeError(f"{name}: JNI method patch did not verify")
            try:
                patch_fself(
                    data,
                    OLD_STATIC_BYTE_ASSIGNMENT,
                    NEW_STATIC_OBJECT_ASSIGNMENT,
                    "CallStaticObjectMethod JNI slot",
                )
            except RuntimeError as error:
                if "found 0" not in str(error):
                    raise
            else:
                raise RuntimeError(
                    f"{name}: CallStaticObjectMethod slot patch did not verify"
                )
            for old, new, label in (
                (old_trampoline, new_trampoline,
                 "seven-argument Startup trampoline"),
                (old_callsite, new_callsite,
                 "seven-argument Startup callsite"),
            ):
                try:
                    # Verify the replacement is unique. The trampoline itself
                    # intentionally contains the original callsite sequence,
                    # so absence of the old bytes is not a valid assertion.
                    patch_fself(data, new, old, label + " replacement")
                except RuntimeError:
                    raise RuntimeError(f"{name}: {label} patch did not verify")
        try:
            patch_fself(
                check.read(EBOOT),
                GIT_VERSION_OLD,
                GIT_VERSION_NEW,
                "selector Git version",
            )
        except RuntimeError as error:
            if "found 0" not in str(error):
                raise
        else:
            raise RuntimeError("eboot.bin: auto-update patch did not verify")
        param = check.read(PARAM_SFO)
        if param.count(NEW_APP_VERSION) != 1 or param.count(NEW_TITLE) != 2:
            raise RuntimeError("patched PARAM.SFO did not verify")

    print(f"created {output}")
    print(f"source SHA-256 {sha256(source.read_bytes())}")
    print(f"output SHA-256 {sha256(output.read_bytes())}")
    for name in sorted(patched):
        print(f"{name} {patched[name][0]} -> {patched[name][1]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
