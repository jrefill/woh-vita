import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import woh_vita_build as build  # noqa: E402

STUBS = {0x67EF80: 0x45D0E0, 0x67EFA0: 0x45D0EC, 0x67EFB0: 0x45D0F8}
OLD = {0x45D0DC: "f04f2de9", 0x4D583E: "a9f1b8eb", **dict.fromkeys(STUBS, "00c68fe2")}


class SoundLockTests(unittest.TestCase):
    def runner(self):
        data = bytearray(0x680000)
        for offset, code in OLD.items():
            data[offset : offset + 4] = bytes.fromhex(code)
        return bytes(data)

    def word(self, data, offset):
        return int.from_bytes(data[offset : offset + 4], "little")

    def test_stubs_jump_to_the_lock(self):
        patched = build.patch_sound_streams(self.runner())
        for stub, entry in STUBS.items():
            word = self.word(patched, stub)
            self.assertEqual(word >> 24, 0xEA)
            step = (word & 0xFFFFFF) - ((word & 0x800000) << 1)
            self.assertEqual(stub + 8 + step * 4, entry)

    def test_entries_load_the_real_functions(self):
        patched = build.patch_sound_streams(self.runner())
        for entry, target in ((0x45D0E0, 0x4D5648), (0x45D0EC, 0x4D59E0), (0x45D0F8, 0x4D5524)):
            literal = entry + 8 + (self.word(patched, entry) & 0xFFF)
            address = (entry + 12 + self.word(patched, literal)) & 0xFFFFFFFF
            self.assertEqual(address, target | 1)  # bit 0: Thumb code

    def test_refuses_another_runner(self):
        with self.assertRaises(RuntimeError):
            build.patch_sound_streams(bytes(0x680000))


if __name__ == "__main__":
    unittest.main()
