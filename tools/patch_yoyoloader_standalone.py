#!/usr/bin/env python3
"""Patch the YoYo Loader standalone FSELF for the Loop Cat Android runner.

The World of Horror Android port uses Loop Cat 1.1.2's GMS 2022.5 ARMv7
runner.  That runner needs compatibility changes which are not present in
the current YoYo Loader standalone binary:

* expose RunnerJNILib.GetAssetManager through a stable object-return method;
* resolve RunnerJNILib.OpenURL to a harmless unimplemented method ID;
* populate JNI's non-V CallStaticObjectMethod slot without sacrificing the
  existing CallStaticByteMethod entry;
* pass the seventh ``dynamicassetdelivery`` argument to Startup; and
* silence two unsafe unknown-method diagnostics while preserving UNKNOWN.

All replacements are fixed-width and uniquely matched.  ``patch_fself``
rebuilds the compressed Vita FSELF and refreshes its ELF digest after every
replacement, so the result remains directly packageable as ``eboot.bin``.
"""

from __future__ import annotations

import argparse
import hashlib
import struct
from pathlib import Path

from extract_vita_fself import extract_fself_bytes
from patch_yoyoloader_asset_manager import patch_fself


EXPECTED_SOURCE_SHA256 = (
    "C0AE05E07F280FE6B0A78D368987F659B506F6AA84BA5EA653B72FACB253794C"
)

GAMEPAD_DESCRIPTION = b"GamepadDescription\0"
GET_ASSET_MANAGER = b"GetAssetManager\0".ljust(len(GAMEPAD_DESCRIPTION), b"\0")

# This runner resolves OpenURL during Startup. Returning UNKNOWN (method ID 0)
# leaves its JNI return path unstable and a hardware core caught it returning
# into fake_vm. The existing release ID has no implementation in any call
# handler, so renaming its sole table string is an exact-size safe no-op.
RELEASE_METHOD = b"release\0"
OPEN_URL_METHOD = b"OpenURL\0"


def thumb_b_w(source: int, target: int) -> bytes:
    """Encode an unconditional Thumb-2 B.W between two linked addresses."""

    displacement = target - (source + 4)
    if displacement & 1 or not -(1 << 24) <= displacement < (1 << 24):
        raise ValueError("Thumb B.W target is out of range or misaligned")
    immediate = displacement & 0x1FFFFFF
    sign = (immediate >> 24) & 1
    i1 = (immediate >> 23) & 1
    i2 = (immediate >> 22) & 1
    j1 = 1 ^ i1 ^ sign
    j2 = 1 ^ i2 ^ sign
    first = 0xF000 | (sign << 10) | ((immediate >> 12) & 0x3FF)
    second = 0x9000 | (j1 << 13) | (j2 << 11) | ((immediate >> 1) & 0x7FF)
    return struct.pack("<HH", first, second)

# The standalone build keeps fake_env in r6. Detour the existing
# CallStaticByteMethod assignment through verified executable padding so the
# original 0x1e0 entry remains valid and the non-V object slot at 0x1c8 can be
# added alongside it. Its MOVW/MOVT relocation records are moved to the cave;
# otherwise Vita's loader would rewrite the branch as though it were still the
# original instruction pair (the second hardware core proved this happens).
STATIC_BYTE_ASSIGNMENT = bytes.fromhex(
    "41f61d73"  # movw r3,#0x1f1d
    "c8f20013"  # movt r3,#0x8100
    "c6f8e031"  # str.w r3,[r6,#0x1e0]
)
STATIC_INIT_DETOUR = bytes.fromhex(
    thumb_b_w(0x8101AFD2, 0x812B58A4).hex()
    + "00bf00bf00bf00bf"  # four nops
)
STATIC_OBJECT_ASSIGNMENT = bytes.fromhex(
    "d6f8cc31"  # ldr.w r3,[r6,#0x1cc] (already-relocated V handler)
    "c6f8c831"  # str.w r3,[r6,#0x1c8]
)

# 0x812b5894-0x812b58bf is a 44-byte alignment gap between the final Thumb
# routine in the C runtime and the following ARM routine.  Include eight bytes
# of unique context on each side so the fixed-width cave patch cannot match a
# generic zero run elsewhere in the executable.
CODE_CAVE_PREFIX = bytes.fromhex("581a013830bd00bf")
CODE_CAVE_SUFFIX = bytes.fromhex("90f800f06de90245")
CODE_CAVE = CODE_CAVE_PREFIX + (b"\0" * 44) + CODE_CAVE_SUFFIX

# The first 16 cave bytes add Startup's seventh stack argument, call the
# runner through r8, restore the relocated "Startup ended" MOVW/MOVT pair,
# and branch back after both instructions.
STARTUP7_TRAMPOLINE = bytes.fromhex(
    "0291"      # str r1,[sp,#8] (dynamicassetdelivery = false)
    "c047"      # blx r8
    "49f61060"  # movw r0,#0x9e10 ("Startup ended")
    "c8f22c10"  # movt r0,#0x812c
    + thumb_b_w(0x812B58A0, 0x8101B362).hex()
)

# The remaining 24 cave bytes preserve CallStaticByteMethod, copy the already
# relocated V-method handler into ordinary CallStaticObjectMethod, and return
# to the next initializer at 0x8101afde. Four zero bytes retain the original
# ARM alignment boundary.
STATIC_INIT_TRAMPOLINE = (
    STATIC_BYTE_ASSIGNMENT
    + STATIC_OBJECT_ASSIGNMENT
    + thumb_b_w(0x812B58B8, 0x8101AFDE)
)
PATCHED_CODE_CAVE = (
    CODE_CAVE_PREFIX
    + STARTUP7_TRAMPOLINE
    + STATIC_INIT_TRAMPOLINE
    + (b"\0" * 4)
    + CODE_CAVE_SUFFIX
)
STARTUP_CALLSITE = bytes.fromhex(
    "c047"      # blx r8
    "49f61060"  # movw r0,#0x9e10
)
STARTUP7_CALLSITE = bytes.fromhex(
    thumb_b_w(0x8101B358, 0x812B5894).hex()
    +
    "00bf"      # nop
)

# SCE long relocation records for the absolute Thumb MOVW/MOVT instructions
# moved out of the two detour sites. Retargeting the records keeps ASLR valid
# while ensuring no loader relocation ever touches a branch instruction.
STATIC_BYTE_MOVW_RELOCATION = bytes.fromhex("002f00001d1f0000d2af0100")
STATIC_BYTE_MOVT_RELOCATION = bytes.fromhex("003000001d1f0000d6af0100")
STARTUP_MOVW_RELOCATION = bytes.fromhex("002f0000109e2c005ab30100")
STARTUP_MOVT_RELOCATION = bytes.fromhex("00300000109e2c005eb30100")
STATIC_BYTE_MOVW_CAVE_RELOCATION = bytes.fromhex("002f00001d1f0000a4582b00")
STATIC_BYTE_MOVT_CAVE_RELOCATION = bytes.fromhex("003000001d1f0000a8582b00")
STARTUP_MOVW_CAVE_RELOCATION = bytes.fromhex("002f0000109e2c0098582b00")
STARTUP_MOVT_CAVE_RELOCATION = bytes.fromhex("00300000109e2c009c582b00")

# The 2022.5 runner queries JNI entries that YoYo Loader intentionally does
# not implement.  It only needs method ID 0 back.  Retarget the lookup loop's
# own "not found" BEQ past the debugPrintf call to the existing ``movs r0,#0``.
# Do not write a branch over the call instead: its MOVW/MOVT/BL are relocated
# at every launch, which changes the branch target with the ASLR base and
# made some launches crash.
UNKNOWN_METHOD_EXIT = bytes.fromhex(
    "0ad0"      # beq to the diagnostic call
    "56f83410"  # ldr.w r1,[r6,r4,lsl #3]
    "2846"      # mov r0,r5
    "b2f2f8f8"  # bl strcmp
)
UNKNOWN_STATIC_METHOD_EXIT = bytes.fromhex(
    "0ad0"      # beq to the diagnostic call
    "56f83410"  # ldr.w r1,[r6,r4,lsl #3]
    "2846"      # mov r0,r5
    "b2f2d6f8"  # bl strcmp
)
QUIET_EXIT = bytes.fromhex("11d0")  # beq to movs r0,#0


# trophies_init() passes the app's title ID as the trophy set's ID. That has to be four
# letters and five digits, and WOHYY0984 is not, so the system refuses it. Pass the name of
# the first entry of app0:trophies.lst instead ("WOHB08400=0"): same length, no relocations.
TROPHY_CONTEXT_ARGUMENTS = bytes.fromhex(
    "4149"      # ldr r1,[pc,#0x104] (comm_id)
    "05f10802"  # add.w r2,r5,#8 (signature)
    "c0ef1000"  # vmov.i32 d16,#0
    "a1f12800"  # sub.w r0,r1,#0x28 (&trp_ctx)
    "cded000b"  # vstr d16,[sp] (options)
)
TROPHY_CONTEXT_FROM_LIST = bytes.fromhex(
    "0023"      # movs r3,#0
    "cde90033"  # strd r3,r3,[sp] (options)
    "04f14001"  # add.w r1,r4,#0x40 (achievements[0].name)
    "04f10c00"  # add.w r0,r4,#0xc (&trp_ctx)
    "05f10802"  # add.w r2,r5,#8 (signature)
)


# The system's dialogs switch analog sampling off, and the loader enables it only before the
# trophy setup dialog, so the left stick was dead. trophies_init() now enables it again at its
# end. The code goes where a failed sceNpTrophyCreateContext was reported with debugPrintf; that
# failure now returns directly. The MOVW/MOVT there stay (they are relocated, and harmless), and
# the call's relocation record moves from debugPrintf to sceCtrlSetSamplingModeExt.
TROPHY_FAILURE_BRANCH = bytes.fromhex(
    "061e"      # subs r6,r0,#0
    "6bdb"      # blt 0x81026026 (the report)
    "d822"      # movs r2,#0xd8
)
TROPHY_FAILURE_RETURN = bytes.fromhex(
    "061e"
    "64db"      # blt 0x81026018 (mov r0,r6 and return)
    "d822"
)
TROPHY_SETUP_END = bytes.fromhex(
    "0123"      # movs r3,#1
    "1e46"      # mov r6,r3
    "2360"      # str r3,[r4] (trophies_available)
    "3046"      # mov r0,r6
    "52b0"      # add sp,#0x148
    "bde8f081"  # pop.w {r4-r8,pc}
    "c8f24b14"  # movt r4,#0x814b (another path of the function)
    "75e7"      # b 0x81025f12
    "4ef20060"  # movw r0,#0xe600
    "3146"      # mov r1,r6
    "c8f22c10"  # movt r0,#0x812c
    "8cf226f8"  # bl debugPrintf
    "3046"      # mov r0,r6
    "52b0"      # add sp,#0x148
    "bde8f081"  # pop.w {r4-r8,pc}
)
TROPHY_SETUP_END_STICKS = (
    bytes.fromhex("08e0")  # b 0x81026026
    + TROPHY_SETUP_END[2:30]
    + bytes.fromhex(
        "0220"      # movs r0,#2 (SCE_CTRL_MODE_ANALOG_WIDE)
        "a1f2b6e8"  # blx sceCtrlSetSamplingModeExt (0x812c71a0)
        "0123"      # movs r3,#1
        "ece7"      # b 0x81026014
        "00bf"      # nop
    )
)
TROPHY_REPORT_RELOCATION = bytes.fromhex("000a00007d202b0030600200")
TROPHY_STICKS_RELOCATION = bytes.fromhex("000a00009e712c0032600200")


PATCHES = (
    (TROPHY_CONTEXT_ARGUMENTS, TROPHY_CONTEXT_FROM_LIST, "trophy set ID"),
    (TROPHY_FAILURE_BRANCH, TROPHY_FAILURE_RETURN, "trophy failure return"),
    (TROPHY_SETUP_END, TROPHY_SETUP_END_STICKS, "sticks after the trophy setup"),
    (TROPHY_REPORT_RELOCATION, TROPHY_STICKS_RELOCATION, "analog sampling call relocation"),
    (GAMEPAD_DESCRIPTION, GET_ASSET_MANAGER, "GetAssetManager JNI method"),
    (RELEASE_METHOD, OPEN_URL_METHOD, "OpenURL JNI no-op method"),
    (
        STATIC_BYTE_ASSIGNMENT,
        STATIC_INIT_DETOUR,
        "JNI initializer detour",
    ),
    (STARTUP_CALLSITE, STARTUP7_CALLSITE, "seven-argument Startup callsite"),
    (
        STATIC_BYTE_MOVW_RELOCATION,
        STATIC_BYTE_MOVW_CAVE_RELOCATION,
        "CallStaticByteMethod MOVW relocation",
    ),
    (
        STATIC_BYTE_MOVT_RELOCATION,
        STATIC_BYTE_MOVT_CAVE_RELOCATION,
        "CallStaticByteMethod MOVT relocation",
    ),
    (
        STARTUP_MOVW_RELOCATION,
        STARTUP_MOVW_CAVE_RELOCATION,
        "Startup string MOVW relocation",
    ),
    (
        STARTUP_MOVT_RELOCATION,
        STARTUP_MOVT_CAVE_RELOCATION,
        "Startup string MOVT relocation",
    ),
    (
        CODE_CAVE,
        PATCHED_CODE_CAVE,
        "safe JNI and Startup trampoline cave",
    ),
    (
        UNKNOWN_METHOD_EXIT,
        QUIET_EXIT + UNKNOWN_METHOD_EXIT[2:],
        "unknown JNI method diagnostic",
    ),
    (
        UNKNOWN_STATIC_METHOD_EXIT,
        QUIET_EXIT + UNKNOWN_STATIC_METHOD_EXIT[2:],
        "unknown static JNI method diagnostic",
    ),
)

# Optional: read the game from ux0:data instead of from inside the VPK. The APK
# path is not a real sprintf: GCC inlined it as a 14-byte copy of a 16-byte
# string slot, so a path longer than 13 characters also needs the last
# halfword store widened to a word. The runner never checks for an extension.
EXTERNAL_DATA_DIR = "ux0:data/woh"
EXTERNAL_APK_NAME = "gm"
APK_PATH_COPY = bytes.fromhex(
    "0fcb"      # ldm r3,{r0-r3}
    "07c4"      # stm r4!,{r0-r2}
    "49f2f862"  # movw r2,#0x96f8
    "49f20871"  # movw r1,#0x9708
    "2380"      # strh r3,[r4]
)
EXTERNAL_DATA_PATCHES = (
    (
        b"app0:game.apk".ljust(16, b"\0"),
        f"{EXTERNAL_DATA_DIR}/{EXTERNAL_APK_NAME}".encode().ljust(16, b"\0"),
        "external APK path",
    ),
    (APK_PATH_COPY, APK_PATH_COPY[:-2] + bytes.fromhex("2360"), "APK path copy length"),
    (
        b"app0:assets/%d.pvr".ljust(20, b"\0"),
        f"{EXTERNAL_DATA_DIR}/%d.pvr".encode().ljust(20, b"\0"),
        "external preloaded texture path",
    ),
    (
        b"app0:assets/%u.pvr".ljust(20, b"\0"),
        f"{EXTERNAL_DATA_DIR}/%u.pvr".encode().ljust(20, b"\0"),
        "external texture path",
    ),
)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().upper()


def check_relocations(original: bytes, patched: bytes) -> None:
    """Reject patches that the Vita would corrupt while relocating the module."""

    header, = struct.unpack_from("<I", patched, 28)
    count, = struct.unpack_from("<H", patched, 44)
    segments = [struct.unpack_from("<8I", patched, header + 32 * i) for i in range(count)]
    # Instruction bits outside the immediate, for each Thumb relocation type.
    opcodes = {
        10: (0xF800, 0xF000, 0xC000, 0xC000),  # R_ARM_THM_CALL: BL/BLX
        47: (0xFBF0, 0xF240, 0x8000, 0x0000),  # R_ARM_THM_MOVW_ABS_NC
        48: (0xFBF0, 0xF2C0, 0x8000, 0x0000),  # R_ARM_THM_MOVT_ABS
    }
    for kind, start, _, _, size, *_ in segments:
        if kind != 0x60000000:
            continue
        for record in range(start, start + size, 12):
            info, _, offset = struct.unpack_from("<3I", patched, record)
            if info & 0xF or info >> 20:
                raise RuntimeError("unsupported relocation record")
            where = segments[info >> 16 & 0xF][1] + offset
            moved = original[record:record + 12] != patched[record:record + 12]
            if not moved and original[where:where + 4] == patched[where:where + 4]:
                continue
            code = info >> 8 & 0xFF
            first, second = struct.unpack_from("<HH", patched, where)
            mask1, value1, mask2, value2 = opcodes.get(code, (0, 1, 0, 0))
            if first & mask1 != value1 or second & mask2 != value2:
                raise RuntimeError(
                    f"a patch overwrote the relocated instruction at {offset:#x}"
                )


def patch_standalone(
    original: bytes, verify_source: bool = True, external_data: bool = False
) -> bytes:
    """Return a patched standalone FSELF, rejecting ambiguous inputs."""

    source_hash = sha256(original)
    if verify_source and source_hash != EXPECTED_SOURCE_SHA256:
        raise ValueError(
            "unsupported YoYo Loader standalone binary: "
            f"expected {EXPECTED_SOURCE_SHA256}, got {source_hash}"
        )

    patches = PATCHES + (EXTERNAL_DATA_PATCHES if external_data else ())
    patched = original
    for old, new, label in patches:
        patched = patch_fself(patched, old, new, label)

    elf = extract_fself_bytes(patched)
    for old, new, label in patches:
        # The new trampoline deliberately contains the original BLX+MOVW
        # callsite sequence, so one occurrence there is expected.
        expected_old_count = (
            1
            if label in {"JNI initializer detour", "seven-argument Startup callsite"}
            else 0
        )
        if elf.count(old) != expected_old_count:
            raise RuntimeError(f"{label} original remains after patching")
        if any(new) and elf.count(new) != 1:
            raise RuntimeError(
                f"{label} replacement count is {elf.count(new)}, expected 1"
            )
    check_relocations(extract_fself_bytes(original), elf)
    return patched


def make_safe(fself: bytes) -> bytes:
    """Turn an "unsafe" FSELF into a "safe" one, which runs without "Enable Unsafe Homebrew".

    Only the authority ID in the header differs. Tested on a PS Vita with the setting off.
    """
    unsafe, safe = bytes.fromhex("010000000000002f"), bytes.fromhex("020000000000002f")
    if fself[0x80:0x88] != unsafe:
        raise ValueError("the FSELF does not have the expected authority ID")
    return fself[:0x80] + safe + fself[0x88:]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--allow-unknown-source",
        action="store_true",
        help="rely on unique patch signatures instead of the known source hash",
    )
    args = parser.parse_args()

    source = args.source.resolve()
    output = args.output.resolve()
    original = source.read_bytes()
    patched = patch_standalone(original, not args.allow_unknown_source)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(patched)
    print(f"created {output}")
    print(f"source SHA-256 {sha256(original)}")
    print(f"output SHA-256 {sha256(patched)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
