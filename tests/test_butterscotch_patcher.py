import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

try:
    import numpy  # noqa: F401
except ImportError:
    raise unittest.SkipTest("numpy is not installed")

import patcher_common
import woh_butterscotch_patcher as patcher


def write_data(path, name, *chunks):
    """A data.win with only a game name (after the 8 bytes of GEN8) and empty chunks."""
    gen8 = struct.pack("<II", 17, 8 + 8 + 8) + name + b"\0"
    body = b"GEN8" + struct.pack("<I", len(gen8)) + gen8 + b"".join(chunk + bytes(4) for chunk in chunks)
    path.write_bytes(b"FORM" + struct.pack("<I", len(body)) + body)


def program_text(release):
    return b"program\0DESCENT\r\n\t" + release + b"\0" + release + b"\0"


class InputTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_unknown_game_version_names_the_supported_ones(self):
        data = self.root / "data.win"
        data.write_bytes(b"other version")
        with self.assertRaisesRegex(ValueError, "0.9.84 and 1.2.3.X"):
            patcher.recognise(data)

    def test_version_is_recognised_from_the_data_file(self):
        data = self.root / "data.win"
        data.write_bytes(b"")
        with mock.patch.object(patcher, "digest", return_value=patcher.VERSIONS["0.9.84"].data_sha256):
            self.assertEqual(patcher.recognise(data).data_dir, "wohbs")
        write_data(data, b"wohgame")
        self.assertEqual(patcher.recognise(data).data_dir, "wohbs12")
        for name, chunks in ((b"other", ()), (b"wohgame", (b"CODE",))):
            write_data(data, name, *chunks)
            with self.assertRaises(ValueError):
                patcher.recognise(data)

    def test_mac_program_is_found_anywhere_in_the_game_folder(self):
        for place in ("wohgame.app/Contents/MacOS", "mac/wohgame.app/Contents/MacOS"):
            game = self.root / place.partition("/")[0] / "game"
            program = game / place / "wohgame"
            program.parent.mkdir(parents=True)
            for release in ("1.2.3.1", "1.2.3.4", "1.2.3.10"):
                program.write_bytes(program_text(release.encode()))
                self.assertEqual(patcher.find_mac_program(game, game / "data.win"), (program.resolve(), release))

    def test_mac_program_of_another_version_is_refused(self):
        for content, name in ((b"1.01", "unknown"), (program_text(b"1.2.2.9"), "1.2.2.9"), (program_text(b"1.2.4.1"), "1.2.4.1")):
            (self.root / "wohgame").write_bytes(content)
            with self.assertRaisesRegex(ValueError, f"is version {name}. Supported: 1.2.3.X"):
                patcher.find_mac_program(self.root, self.root / "data.win")

    def test_programs_of_two_versions_are_refused(self):
        (self.root / "wohgame").write_bytes(program_text(b"1.2.3.1"))
        (self.root / "worldofhorror.exe").write_bytes(program_text(b"1.2.3.4"))
        with self.assertRaisesRegex(ValueError, "same version"):
            patcher.find_mac_program(self.root, self.root / "data.win")

    def test_missing_mac_program_is_explained(self):
        with self.assertRaisesRegex(ValueError, "also needs the Mac program"):
            patcher.find_mac_program(self.root, self.root / "data.win")

    def test_whole_vpk_has_the_app_and_the_game_but_no_save_folder(self):
        app, data, output = self.root / "app.vpk", self.root / "data", self.root / "out.vpk"
        with zipfile.ZipFile(app, "w") as archive:
            archive.writestr("eboot.bin", b"engine")
        (data / "extra content").mkdir(parents=True)
        (data / "save").mkdir()
        (data / "data.win").write_bytes(b"game")
        (data / "extra content/a.png").write_bytes(b"picture")
        patcher.write_whole_vpk(app, data, output)
        with zipfile.ZipFile(output) as archive:
            self.assertEqual({name: archive.read(name) for name in archive.namelist()}, {
                "eboot.bin": b"engine", "game/data.win": b"game", "game/extra content/a.png": b"picture"})

    def test_apk_has_the_app_and_the_game_as_one_zip(self):
        app, data, output = self.root / "app.apk", self.root / "data", self.root / "out.apk"
        with zipfile.ZipFile(app, "w") as archive:
            archive.writestr("classes.dex", b"app")
        (data / "save").mkdir(parents=True)
        (data / "data.win").write_bytes(b"game")
        patcher.write_apk(app, data, output)
        with zipfile.ZipFile(output) as archive:
            self.assertEqual(archive.namelist(), ["classes.dex", "assets/game.zip"])
            with archive.open("assets/game.zip") as inner, zipfile.ZipFile(inner) as game:
                self.assertEqual({name: game.read(name) for name in game.namelist()}, {"data.win": b"game"})
        with zipfile.ZipFile(app) as archive:
            self.assertEqual(archive.namelist(), ["classes.dex"])

    def test_output_type_fits_the_mode(self):
        for name, mode, fits in (
            ("WorldOfHorror-0.9.84-Vita-data", "data", True), ("data", "data", True), ("a.vpk", "data", False),
            ("a-0.9.84.vpk", "vpk", True), ("a.vpk", "vpk-data", True), ("a-0.9.84", "vpk", False),
            ("a.apk", "apk", True), ("a.vpk", "apk", False),
        ):
            self.assertEqual(patcher_common.right_file_type(Path(name), mode), fits, (name, mode))

    def test_zip_cannot_write_outside_its_folder(self):
        archive = self.root / "bad.zip"
        with zipfile.ZipFile(archive, "w") as output:
            output.writestr("../outside.txt", "x")
        with self.assertRaisesRegex(ValueError, "unsafe path"):
            patcher_common.extract_zip(archive, self.root / "out")
        self.assertFalse((self.root / "outside.txt").exists())

    def test_failed_build_leaves_no_files(self):
        (self.root / "data.win").write_bytes(b"other version")
        output = self.root / "out"
        with self.assertRaises(ValueError):
            patcher.build(self.root / "data.win", output / "game.vpk")
        self.assertEqual(list(output.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
