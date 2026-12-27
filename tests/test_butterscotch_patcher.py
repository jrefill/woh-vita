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


class InputTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_unknown_game_version_names_the_supported_ones(self):
        data = self.root / "data.win"
        data.write_bytes(b"other version")
        with self.assertRaisesRegex(ValueError, "0.9.84 and 1.2"):
            patcher.recognise(data)

    def test_version_is_recognised_from_the_data_file(self):
        data = self.root / "data.win"
        data.write_bytes(b"")
        with mock.patch.object(patcher, "digest", return_value=patcher.VERSIONS["1.2"].data_sha256):
            self.assertEqual(patcher.recognise(data).data_dir, "wohbs12")

    def test_mac_program_is_found_anywhere_in_the_game_folder(self):
        for place in ("wohgame.app/Contents/MacOS", "mac/wohgame.app/Contents/MacOS"):
            game = self.root / place.partition("/")[0] / "game"
            program = game / place / "wohgame"
            program.parent.mkdir(parents=True)
            program.write_bytes(b"mac program")
            with mock.patch.object(patcher, "MAC_SHA256", patcher_common.digest(program)):
                self.assertEqual(patcher.find_mac_program(game), program.resolve())

    def test_mac_program_of_another_version_is_refused(self):
        (self.root / "wohgame").write_bytes(b"1.01")
        with self.assertRaisesRegex(ValueError, "not the one of World of Horror 1.2"):
            patcher.find_mac_program(self.root)

    def test_missing_mac_program_is_explained(self):
        with self.assertRaisesRegex(ValueError, "also needs the Mac program"):
            patcher.find_mac_program(self.root)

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
