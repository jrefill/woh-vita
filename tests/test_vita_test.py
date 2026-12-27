"""Tests for tools/vita_test.py against an in-process fake vitacompanion."""

import contextlib
import io
import socketserver
import struct
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import vita_test  # noqa: E402

TITLE = "TESTAPP01"
APP = f"ux0:/app/{TITLE}"


def sfo(title: str) -> bytes:
    value = title.encode() + b"\0"
    header = struct.pack("<4s4I", b"\0PSF", 0x101, 36, 48, 1)
    return (header + struct.pack("<HHIII", 0, 0x204, len(value), len(value), 0)
            + b"TITLE_ID\0".ljust(12, b"\0") + value)


class FakeVita:
    def __init__(self):
        self.files, self.dirs = {}, {"ux0:", "ux0:/data", "ux0:/app", "ux0:/data/gms",
                                      "ux0:/data/gms/shared"}
        self.uploads, self.commands = [], []
        self.crash = self.other_app = self.truncate = False
        self.writes_log = True
        fake = self

        class Command(socketserver.StreamRequestHandler):
            def handle(self):
                text = self.rfile.readline().decode().strip()
                fake.commands.append(text)
                self.wfile.write(fake.answer(text).encode())

        class Ftp(socketserver.StreamRequestHandler):
            def say(self, text):
                self.wfile.write(text.encode() + b"\r\n")

            def handle(self):
                self.say("220 ready")
                listener = None
                for line in self.rfile:
                    verb, _, arg = line.decode().strip().partition(" ")
                    arg = arg.rstrip("/")
                    if verb in ("USER", "TYPE"):
                        self.say("230 ok" if verb == "USER" else "200 ok")
                    elif verb in ("PASV", "EPSV"):
                        listener = socketserver.socket.create_server(("127.0.0.1", 0))
                        port = listener.getsockname()[1]
                        self.say(f"227 ok (127,0,0,1,{port >> 8},{port & 255})"
                                 if verb == "PASV" else f"229 ok (|||{port}|)")
                    elif verb == "SIZE":
                        self.say(f"213 {len(fake.files[arg])}" if arg in fake.files else "550 no")
                    elif verb == "MKD":
                        ok = arg not in fake.dirs and arg.rpartition("/")[0] in fake.dirs
                        fake.dirs |= {arg} if ok else set()
                        self.say(f'257 "{arg}"' if ok else "550 no")
                    elif verb == "DELE":
                        self.say("250 ok" if fake.files.pop(arg, None) is not None else "550 no")
                    elif verb in ("MLSD", "RETR", "STOR"):
                        good = {"MLSD": arg in fake.dirs, "RETR": arg in fake.files,
                                "STOR": arg.rpartition("/")[0] in fake.dirs}[verb]
                        if not good:
                            self.say("550 no")
                            listener.close()
                            continue
                        self.say("150 go")
                        with listener.accept()[0] as data:
                            if verb == "STOR":
                                body = b""
                                while chunk := data.recv(65536):
                                    body += chunk
                                if fake.truncate and arg.endswith("eboot.bin"):
                                    body = body[:-1]
                                fake.files[arg] = body
                                fake.uploads.append(arg)
                            else:
                                data.sendall(fake.files[arg] if verb == "RETR" else fake.mlsd(arg))
                        listener.close()
                        listener = None
                        self.say("226 done")
                    else:
                        self.say("502 unsupported")
                if listener:
                    listener.close()

        self.servers = []
        for handler in (Ftp, Command):
            server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler)
            server.daemon_threads = True
            threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
            self.servers.append(server)
        self.vita = vita_test.Vita("127.0.0.1", *(s.server_address[1] for s in self.servers),
                                   poll=0.02)

    def mlsd(self, root):
        lines = [f"type=dir;size=0;modify=20260101000000; {d.rpartition('/')[2]}"
                 for d in self.dirs if d.rpartition("/")[0] == root]
        lines += [f"type=file;size={len(b)};modify=20260101000000; {f.rpartition('/')[2]}"
                  for f, b in self.files.items() if f.rpartition("/")[0] == root]
        return "".join(line + "\r\n" for line in lines).encode()

    def answer(self, text):
        verb, _, arg = text.partition(" ")
        if verb == "promote":
            for path in [p for p in self.files if p.startswith(APP + "/")]:
                del self.files[path]
            for path in [p for p in self.files if p.startswith(arg + "/")]:
                self.files[APP + path[len(arg):]] = self.files.pop(path)
            for folder in [d for d in self.dirs if d == arg or d.startswith(arg + "/")]:
                self.dirs.remove(folder)
                self.dirs.add(APP + folder[len(arg):])
            return "Promoted.\n"
        if verb == "launch":
            if self.other_app:
                return "Launched (close the open app to start it).\n"
            if self.writes_log:
                self.files["ux0:/data/gms/shared/yyl.log"] = b"new log contents"
            if self.crash:
                self.files["ux0:/data/psp2core-9-0x01-eboot.bin.psp2dmp"] = b"not a real dump"
            return "Launched.\n"
        if verb == "screenshot":
            self.dirs |= {"ux0:/picture", "ux0:/picture/SCREENSHOT", "ux0:/picture/SCREENSHOT/ab"}
            self.files["ux0:/picture/SCREENSHOT/ab/new.png"] = b"png"
            return "Screenshot requested.\n"
        if verb == "quit":
            return "Error: cannot quit the app. Is the TITLEID correct?\n"
        return "ok\n"

    def close(self):
        for server in self.servers:
            server.shutdown()
            server.server_close()


class VitaTestCase(unittest.TestCase):
    def setUp(self):
        self.fake = FakeVita()
        self.addCleanup(self.fake.close)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.output = io.StringIO()
        redirect = contextlib.redirect_stdout(self.output)
        redirect.__enter__()
        self.addCleanup(redirect.__exit__, None, None, None)

    def deploy(self, **changes):
        files = {"sce_sys/param.sfo": sfo(TITLE), "eboot.bin": b"code",
                 "game.apk": b"game", "assets/0.pvr": b"texture" * 20000, "yyl.cfg": b"a=1"}
        files.update({name.replace("__", "/").replace("_dot_", "."): body
                      for name, body in changes.items()})
        path = self.folder / "app.vpk"
        with zipfile.ZipFile(path, "w") as vpk:
            for name, body in files.items():
                if body is not None:
                    vpk.writestr(name, body)
        self.fake.uploads.clear()
        self.fake.commands.clear()
        return self.fake.vita.deploy(path)

    def uploaded(self):
        return {p.rpartition("/")[2] for p in self.fake.uploads} - {vita_test.MANIFEST}

    def run_app(self, **options):
        return self.fake.vita.run(TITLE, self.folder / "out", 0.1, **options)

    def test_first_deploy_promotes_then_only_changes_are_sent(self):
        self.assertEqual(self.deploy(), TITLE)
        self.assertEqual(self.fake.files[f"{APP}/assets/0.pvr"], b"texture" * 20000)
        self.assertTrue(any(c.startswith("promote") for c in self.fake.commands))
        self.deploy()
        self.assertEqual(self.uploaded(), set())
        self.deploy(eboot_dot_bin=b"new code")
        self.assertEqual(self.uploaded(), {"eboot.bin"})
        self.assertEqual(self.fake.files[f"{APP}/eboot.bin"], b"new code")
        self.assertFalse(any(c.startswith("promote") for c in self.fake.commands))

    def test_removed_file_is_deleted_but_app_created_file_stays(self):
        self.deploy()
        self.fake.files[f"{APP}/save.dat"] = b"save"
        self.deploy(yyl_dot_cfg=None)
        self.assertNotIn(f"{APP}/yyl.cfg", self.fake.files)
        self.assertEqual(self.fake.files[f"{APP}/save.dat"], b"save")

    def test_system_file_change_promotes(self):
        self.deploy()
        self.deploy(sce_sys__icon0_dot_png=b"icon")
        self.assertTrue(any(c.startswith("promote") for c in self.fake.commands))

    def test_short_upload_fails_and_is_resent(self):
        self.fake.truncate = True
        with self.assertRaisesRegex(vita_test.VitaError, "expected 4"):
            self.deploy()
        self.fake.truncate = False
        self.deploy()
        self.assertIn("eboot.bin", self.uploaded())
        self.assertNotIn("param.sfo", self.uploaded())
        self.assertEqual(self.fake.files[f"{APP}/eboot.bin"], b"code")

    def test_external_data_is_synced_without_reinstalling(self):
        with self.assertRaisesRegex(vita_test.VitaError, "no game inside"):
            self.deploy(game_dot_apk=None)
        folder = self.folder / "app-data/woh"
        folder.mkdir(parents=True)
        (folder / "gm").write_bytes(b"game one")
        (folder / "0.pvr").write_bytes(b"texture")
        self.deploy(game_dot_apk=None)
        self.assertEqual(self.fake.files["ux0:/data/woh/gm"], b"game one")
        (folder / "gm").write_bytes(b"game two")
        self.deploy(game_dot_apk=None)
        self.assertEqual(self.uploaded(), {"gm"})
        self.assertEqual(self.fake.files["ux0:/data/woh/gm"], b"game two")
        self.assertFalse(any(c.startswith("promote") for c in self.fake.commands))

    def test_fetch_collects_a_folder(self):
        self.fake.dirs.add("ux0:/data/gms/shared/glsl")
        self.fake.files["ux0:/data/gms/shared/glsl/one.vert"] = b"shader"
        self.run_app(fetch=["ux0:/data/gms/shared/glsl"])
        self.assertEqual((self.folder / "out/one.vert").read_bytes(), b"shader")

    def test_run_without_crash_collects_log_and_screenshot(self):
        self.assertFalse(self.run_app(inputs="press cross; wait 1ms; release cross"))
        self.assertEqual({p.name for p in (self.folder / "out").iterdir()}, {"yyl.log", "new.png"})
        self.assertNotIn("quit all", self.fake.commands)

    def test_crash_collects_only_the_new_dump(self):
        self.fake.files["ux0:/data/psp2core-1-0x01-eboot.bin.psp2dmp"] = b"old"
        self.fake.crash = True
        self.assertTrue(self.run_app())
        names = {p.name for p in (self.folder / "out").iterdir()}
        self.assertIn("psp2core-9-0x01-eboot.bin.psp2dmp", names)
        self.assertNotIn("psp2core-1-0x01-eboot.bin.psp2dmp", names)
        self.assertIn("dump analysis failed", self.output.getvalue())

    def test_stale_log_is_reported_not_copied(self):
        self.fake.files["ux0:/data/gms/shared/yyl.log"] = b"old log"
        self.fake.writes_log = False
        self.run_app()
        self.assertFalse((self.folder / "out/yyl.log").exists())
        self.assertIn("unchanged since before the launch", self.output.getvalue())

    def test_other_open_app_stops_the_run(self):
        self.fake.other_app = True
        with self.assertRaisesRegex(vita_test.VitaError, "another app is open"):
            self.run_app()


if __name__ == "__main__":
    unittest.main()
