import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import woh_vita_build as build  # noqa: E402

CAVE, KEYS, OPEN = 0x45D200, 0x45D218, 0x45D28C
OLD = {CAVE: "000050e3", 0x43F1A8: "104c2de9", 0x331D6C: "ab2f0deb", 0x35E8B8: "18d04be2",
       0x365BA8: "ec440ceb", 0x366254: "41430ceb"}


class ModsTests(unittest.TestCase):
    def runner(self):
        data = bytearray(0x680000)
        for offset, code in OLD.items():
            data[offset : offset + 4] = bytes.fromhex(code)
        return bytes(data)

    def target(self, data, offset):
        word = int.from_bytes(data[offset : offset + 4], "little")
        step = (word & 0xFFFFFF) - ((word & 0x800000) << 1)
        return word >> 24, offset + 8 + step * 4

    def test_branches(self):
        patched = build.patch_mods(self.runner())
        for offset, kind, target in (
            (0x331D6C, 0xEB, CAVE),
            (0x35E8B8, 0xEA, KEYS),
            (0x43F1BC, 0xEB, CAVE),
            (0x365BA8, 0xEB, OPEN),
            (0x366254, 0xEB, OPEN),
            (OPEN + 8, 0xEB, 0x676F60),  # fopen
            (CAVE + 4, 0xEB, 0x676E50),  # __errno
            (CAVE + 20, 0xEA, 0x67DC20),  # scandir
        ):
            self.assertEqual(self.target(patched, offset), (kind, target), hex(offset))

    def test_stays_inside_the_replaced_functions(self):
        before, after = self.runner(), build.patch_mods(self.runner())
        changed = [i for i, pair in enumerate(zip(before, after)) if pair[0] != pair[1]]
        for i in changed:
            self.assertTrue(
                0x45D200 <= i < 0x45D5EC or 0x43F1A8 <= i < 0x43F200
                or 0x331D6C <= i < 0x331D70 or 0x35E8B8 <= i < 0x35E8BC
                or 0x365BA8 <= i < 0x365BAC or 0x366254 <= i < 0x366258, hex(i))

    def test_refuses_another_runner(self):
        with self.assertRaises(RuntimeError):
            build.patch_mods(bytes(0x680000))


if __name__ == "__main__":
    unittest.main()
