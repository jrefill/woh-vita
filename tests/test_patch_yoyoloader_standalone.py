import struct
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import patch_yoyoloader_standalone as patcher


class StandaloneTrampolineTests(unittest.TestCase):
    def test_open_url_reuses_exact_size_noop_method_name(self) -> None:
        self.assertEqual(len(patcher.RELEASE_METHOD), len(patcher.OPEN_URL_METHOD))
        self.assertEqual(patcher.OPEN_URL_METHOD, b"OpenURL\0")

    def test_thumb_branch_encoder_matches_verified_detours(self) -> None:
        self.assertEqual(
            patcher.thumb_b_w(0x8101AFD2, 0x812B58A4),
            bytes.fromhex("9af267bc"),
        )
        self.assertEqual(
            patcher.thumb_b_w(0x8101B358, 0x812B5894),
            bytes.fromhex("9af29cba"),
        )
        self.assertEqual(
            patcher.thumb_b_w(0x812B58B8, 0x8101AFDE),
            bytes.fromhex("65f591bb"),
        )

    def test_trampolines_fit_verified_alignment_gap(self) -> None:
        self.assertEqual(len(patcher.STARTUP7_TRAMPOLINE), 16)
        self.assertEqual(len(patcher.STATIC_INIT_TRAMPOLINE), 24)
        self.assertEqual(len(patcher.PATCHED_CODE_CAVE), len(patcher.CODE_CAVE))
        self.assertEqual(len(patcher.CODE_CAVE) - 16, 44)

    def test_relocations_move_from_detours_to_cave(self) -> None:
        moves = (
            (patcher.STATIC_BYTE_MOVW_RELOCATION, 0x1AFD2,
             patcher.STATIC_BYTE_MOVW_CAVE_RELOCATION, 0x2B58A4),
            (patcher.STATIC_BYTE_MOVT_RELOCATION, 0x1AFD6,
             patcher.STATIC_BYTE_MOVT_CAVE_RELOCATION, 0x2B58A8),
            (patcher.STARTUP_MOVW_RELOCATION, 0x1B35A,
             patcher.STARTUP_MOVW_CAVE_RELOCATION, 0x2B5898),
            (patcher.STARTUP_MOVT_RELOCATION, 0x1B35E,
             patcher.STARTUP_MOVT_CAVE_RELOCATION, 0x2B589C),
        )
        for old, old_offset, new, new_offset in moves:
            self.assertEqual(struct.unpack_from("<I", old, 8)[0], old_offset)
            self.assertEqual(struct.unpack_from("<I", new, 8)[0], new_offset)
            self.assertEqual(old[:8], new[:8])

    def test_sticks_are_enabled_after_the_trophy_setup(self) -> None:
        old, new = patcher.TROPHY_SETUP_END, patcher.TROPHY_SETUP_END_STICKS
        start = 0x81026012
        self.assertEqual(len(old), len(new))

        def branch(address: int) -> int:  # target of a two-byte B
            code, = struct.unpack_from("<H", new, address - start)
            self.assertEqual(code >> 11, 0b11100)
            return address + 4 + (((code & 0x7FF) ^ 0x400) - 0x400) * 2

        self.assertEqual(branch(start), 0x81026026)
        self.assertEqual(branch(0x81026038), start + 2)
        failure, = struct.unpack_from("<H", patcher.TROPHY_FAILURE_RETURN, 2)
        self.assertEqual(0x81025F4C + 4 + (failure & 0xFF) * 2, 0x81026018)
        # BLX: the call, and the addend from which the Vita works it out again.
        call = 0x81026032
        first, second = struct.unpack_from("<HH", new, call - start)
        self.assertEqual((first & 0xF800, second & 0xD001), (0xF000, 0xC000))
        sign = first >> 10 & 1
        i1, i2 = (1 ^ sign ^ second >> bit & 1 for bit in (13, 11))
        offset = (i1 << 23 | i2 << 22 | (first & 0x3FF) << 12 | (second & 0x7FE) << 1)
        self.assertEqual((call + 4 & ~3) + offset - (sign << 24), 0x812C71A0)
        info, addend, where = struct.unpack("<3I", patcher.TROPHY_STICKS_RELOCATION)
        self.assertEqual(info, struct.unpack_from("<I", patcher.TROPHY_REPORT_RELOCATION)[0])
        self.assertEqual(0x81000000 + where, call)
        self.assertEqual(addend, 0x2C71A0 - 2)

    def test_external_data_paths_fit_their_slots(self) -> None:
        for old, new, label in patcher.EXTERNAL_DATA_PATCHES:
            self.assertEqual(len(old), len(new), label)
            if b":" in new:
                self.assertEqual(new[-1], 0, label)

    def test_overwriting_a_relocated_instruction_is_rejected(self) -> None:
        def module(code: str) -> bytes:
            data = bytearray(52 + 64)
            struct.pack_into("<I", data, 28, 52)
            struct.pack_into("<H", data, 44, 2)
            struct.pack_into("<8I", data, 52, 1, 116, 0, 0, 4, 4, 5, 16)
            struct.pack_into("<8I", data, 84, 0x60000000, 120, 0, 0, 12, 0, 0, 4)
            return bytes(data) + bytes.fromhex(code) + struct.pack("<3I", 47 << 8, 0, 0)

        original = module("48f2e020")  # movw r0,#0x82e0
        patcher.check_relocations(original, original)
        patcher.check_relocations(original, module("49f61060"))
        with self.assertRaises(RuntimeError):
            patcher.check_relocations(original, module("05e000bf"))

    def test_safe_build_changes_only_the_authority_id(self) -> None:
        header = bytes(range(0x80))
        unsafe = header + bytes.fromhex("010000000000002f") + b"rest"
        safe = patcher.make_safe(unsafe)
        self.assertEqual(safe, header + bytes.fromhex("020000000000002f") + b"rest")
        with self.assertRaises(ValueError):
            patcher.make_safe(safe)


if __name__ == "__main__":
    unittest.main()
