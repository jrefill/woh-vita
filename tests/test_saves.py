import argparse
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
PROGRAM = ROOT / "build/WOH-Saves.exe"
if not PROGRAM.is_file():
    raise unittest.SkipTest("build/WOH-Saves.exe is not built")

import patcher_common


def save(events, earned="yes", newline="\r\n"):
    lines = ["[options]", 'ful="1.000000"', 'palette="40.000000"', "[achievement]", f'1,1="{earned}"', '1,2=""', "[events]"]
    lines += [f'{n:03}="yes"' for n in range(1, events + 1)]
    lines += ["[town]", 'status="1.000000"', 'character[0,3]="KIRIE"', 'doom[0,0]="26.000000"', 'slot[0]="\u6050 NOTE=\ufffd"']
    return (newline.join(lines) + newline).encode("utf-8")


class SavesTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source = self.root / "save.ito"
        self.source.write_bytes(save(250))

    def run_tool(self, *arguments, output="out"):
        return subprocess.run([str(PROGRAM), "--from", str(self.source), "--output", str(self.root / output), *arguments],
                              capture_output=True, text=True)

    def test_each_device_gets_the_save_in_its_place(self):
        for events, target, place in (
            (250, "vita", "wohbs12/save/save.ito"), (160, "vita", "wohbs/save/save.ito"),
            (160, "vita-yoyo", "gms/WOHYY0984/assets/save.ito"),
            (250, "android", "com.horror.wohbs1200/files/save/save.ito"),
            (160, "android", "com.horror.wohbs0984/files/save/save.ito"), (250, "pc", "wohgame/save.ito"),
        ):
            with self.subTest(target=target, events=events):
                self.source.write_bytes(save(events))
                self.assertEqual(self.run_tool("--to", target, output=f"{target}{events}").returncode, 0)
                self.assertTrue((self.root / f"{target}{events}" / place).is_file())

    def test_only_screen_settings_are_left_out_and_the_source_stays(self):
        self.run_tool("--to", "vita")
        made = (self.root / "out/wohbs12/save/save.ito").read_bytes()
        self.assertEqual(made, save(250, newline="\n").replace(b'ful="1.000000"\n', b""))
        self.assertEqual(self.source.read_bytes(), save(250))

    def test_there_and_back_gives_the_same_save(self):
        self.source.write_bytes(save(250).replace(b'ful="1.000000"\r\n', b""))
        before = self.source.read_bytes()
        self.run_tool("--to", "vita")
        self.source = self.root / "out/wohbs12/save/save.ito"
        self.run_tool("--to", "pc", output="back")
        self.assertEqual((self.root / "back/wohgame/save.ito").read_bytes(), before)

    def test_achievements_can_be_left_out(self):
        for earned in ("yes", "0421"):
            self.source.write_bytes(save(250, earned))
            self.assertIn("1 achievement,", self.run_tool("--to", "vita").stdout)
            self.run_tool("--to", "vita", "--no-achievements")
            made = (self.root / "out/wohbs12/save/save.ito").read_bytes()
            self.assertIn(b'1,1=""', made)
            self.assertIn(b'001="yes"', made)

    def test_wrong_version_and_wrong_files_are_refused(self):
        self.assertIn("is from World of Horror 1.2", self.run_tool("--to", "vita", "--version", "0.9.84").stderr)
        self.assertEqual(self.run_tool("--to", "vita-yoyo").returncode, 1)
        self.source.write_bytes(b"[options]\nful=1\n")
        self.assertIn("not a World of Horror save", self.run_tool("--to", "vita").stderr)
        self.assertFalse((self.root / "out").exists())

    def test_a_save_that_it_did_not_make_is_never_overwritten(self):
        real = self.root / "wohgame/save.ito"
        real.parent.mkdir()
        real.write_bytes(b"precious")
        self.assertIn("already a save", self.run_tool("--to", "pc", output=".").stderr)
        self.assertEqual(real.read_bytes(), b"precious")

    def test_patcher_option_puts_the_folder_beside_the_output(self):
        parser = argparse.ArgumentParser()
        patcher_common.add_saves_argument(parser)
        self.assertIsNone(parser.parse_args([]).saves)
        self.assertEqual(parser.parse_args(["--saves"]).saves, "")
        for name, folder in (("Game-1.2.vpk", "Game-1.2-saves"), ("Game-0.9.84-data", "Game-0.9.84-data-saves")):
            made = patcher_common.output_saves(str(self.source), "1.2", "vita", self.root / name)
            self.assertEqual(made.name, folder)
            self.assertTrue((made / "wohbs12/save/save.ito").is_file())
        with self.assertRaisesRegex(ValueError, "Saves: .*1.2"):
            patcher_common.output_saves(str(self.source), "0.9.84", "vita", self.root / "x.vpk")


if __name__ == "__main__":
    unittest.main()
