#!/usr/bin/env python3
"""Install, launch and collect results from a PS Vita running vitacompanion.

    python tools/vita_test.py status
    python tools/vita_test.py deploy build/vita/SOME.vpk
    python tools/vita_test.py run [--wait 90] [--inputs replay.txt] [--fetch ux0:/data/x.txt]
    python tools/vita_test.py test build/vita/SOME.vpk      (deploy, then run)
    python tools/vita_test.py shot | get REMOTE [LOCAL] | cmd "nosleep status"

The first deploy uploads everything to a staging folder and promotes it. Later
deploys upload only the files whose SHA-256 changed. The hashes live beside the
app in vita_test.json; an interrupted upload continues when rerun.

For the patcher's VPK + data output, the "<vpk name>-data" folder beside the VPK
is found automatically. The folder in it (woh, wohbs or wohbs12) is synced to
ux0:/data the same way.

run exits with 0 if no crash was seen, 2 after a crash, 1 on an error. It only
ever quits the title under test.
"""

from __future__ import annotations

import argparse
import contextlib
import ftplib
import hashlib
import io
import json
import os
import re
import socket
import struct
import subprocess
import sys
import time
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_HOST = os.environ.get("VITA_IP", "vita.local")  # set VITA_IP to the address that vitacompanion shows
FTP_PORT = 1337
CMD_PORT = 1338
MANIFEST = "vita_test.json"
STAGING = "ux0:/data/vita_test_stage"
DATA_PARENT = "ux0:/data"
LOG_FOLDER = "ux0:/data/gms/shared"
LOG = "yyl.log"
SCREENSHOTS = "ux0:/picture/SCREENSHOT"
DUMP_NAME = re.compile(r"psp2core-[\w.-]+\.psp2dmp")
TITLE_ID = re.compile(r"[A-Z0-9]{9}")


class VitaError(Exception):
    pass


def sfo_title_id(data: bytes) -> str:
    magic, _, keys, values, count = struct.unpack_from("<4s4I", data)
    if magic != b"\0PSF":
        raise VitaError("param.sfo is malformed")
    for index in range(count):
        key, _, length, _, value = struct.unpack_from("<HHIII", data, 20 + index * 16)
        name = data[keys + key:].split(b"\0", 1)[0]
        if name == b"TITLE_ID":
            title = data[values + value:][:length].split(b"\0", 1)[0].decode("ascii")
            if TITLE_ID.fullmatch(title):
                return title
    raise VitaError("param.sfo has no valid TITLE_ID")


class Payload:
    """Files to put in one folder on the Vita, with their hashes."""

    def __init__(self) -> None:
        self.sizes: dict[str, int] = {}
        self.openers: dict[str, Callable[[], BinaryIO]] = {}
        self.hashes: dict[str, str] = {}

    def add(self, name: str, size: int, opener: Callable[[], BinaryIO]) -> None:
        if ":" in name or ".." in name.split("/") or name.startswith("/") or name == MANIFEST:
            raise VitaError(f"unsafe file name: {name}")
        with opener() as source:
            self.hashes[name] = hashlib.file_digest(source, "sha256").hexdigest()
        self.sizes[name], self.openers[name] = size, opener

    @classmethod
    def from_vpk(cls, vpk: zipfile.ZipFile) -> Payload:
        payload = cls()
        for info in vpk.infolist():
            if not info.is_dir():
                payload.add(info.filename, info.file_size, lambda info=info: vpk.open(info))
        return payload

    @classmethod
    def from_folder(cls, folder: Path) -> Payload:
        payload = cls()
        for path in sorted(p for p in folder.rglob("*") if p.is_file()):
            payload.add(path.relative_to(folder).as_posix(), path.stat().st_size,
                        lambda path=path: path.open("rb"))
        return payload


class Vita:
    def __init__(self, host: str, ftp_port: int = FTP_PORT, cmd_port: int = CMD_PORT,
                 poll: float = 3.0):
        self.host, self.ftp_port, self.cmd_port, self.poll = host, ftp_port, cmd_port, poll

    # --- command server -------------------------------------------------

    def command(self, text: str, timeout: float = 30, check: bool = True) -> str:
        reply = b""
        with socket.create_connection((self.host, self.cmd_port), 10) as connection:
            connection.settimeout(timeout)
            connection.sendall(text.strip().encode() + b"\n")
            while chunk := connection.recv(65536):
                reply += chunk
        answer = reply.decode("utf-8", "replace").strip()
        if check and (not answer or "Error:" in answer):
            raise VitaError(f"'{text[:60]}' failed: {answer or 'no reply'}")
        return answer

    # --- FTP ------------------------------------------------------------

    @contextlib.contextmanager
    def ftp(self):
        client = ftplib.FTP(timeout=60)
        client.connect(self.host, self.ftp_port, 10)
        try:
            client.login()
            client.voidcmd("TYPE I")
            yield client
        finally:
            client.close()

    @staticmethod
    def listing(ftp: ftplib.FTP, path: str) -> dict[str, dict[str, str]] | None:
        """Entries of a directory, or None if it does not exist."""
        try:
            return {name: facts for name, facts in ftp.mlsd(path.rstrip("/") + "/")
                    if name not in (".", "..")}
        except ftplib.error_perm as error:
            if str(error).startswith("550"):
                return None
            raise

    @staticmethod
    def read(ftp: ftplib.FTP, path: str) -> bytes:
        data = io.BytesIO()
        ftp.retrbinary(f"RETR {path}", data.write)
        return data.getvalue()

    @staticmethod
    def download(ftp: ftplib.FTP, path: str, target: Path) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(target.name + ".part")
        with partial.open("wb") as output:
            ftp.retrbinary(f"RETR {path}", output.write, 65536)
        partial.replace(target)

    # --- deploy ---------------------------------------------------------

    def manifest(self, ftp: ftplib.FTP, root: str) -> dict[str, str | None] | None:
        entries = self.listing(ftp, root)
        if entries is None or MANIFEST not in entries:
            return None
        try:
            loaded = json.loads(self.read(ftp, f"{root}/{MANIFEST}"))
            return loaded if isinstance(loaded, dict) else None
        except ValueError:
            return None

    def sync(self, ftp: ftplib.FTP, root: str, payload: Payload) -> None:
        """Make the tracked files under root match the payload."""
        wanted = payload.hashes
        known = self.manifest(ftp, root) or {}
        made: set[str] = set()

        def make_parents(path: str) -> None:
            parts = path.split("/")
            for end in range(2, len(parts)):
                folder = "/".join(parts[:end])
                if folder not in made:
                    made.add(folder)
                    # Existing folders are refused too; a real problem shows up in STOR.
                    with contextlib.suppress(ftplib.error_perm):
                        ftp.mkd(folder)

        def save() -> None:
            ftp.storbinary(f"STOR {root}/{MANIFEST}",
                           io.BytesIO(json.dumps(known, indent=1).encode()))

        make_parents(f"{root}/{MANIFEST}")
        for name in [name for name in known if name not in wanted]:
            with contextlib.suppress(ftplib.error_perm):
                ftp.delete(f"{root}/{name}")
            del known[name]
            save()

        changed = [name for name, digest in wanted.items() if known.get(name) != digest]
        total = sum(payload.sizes[name] for name in changed)
        print(f"Uploading {len(changed)} of {len(wanted)} files ({total / 1e6:.1f} MB)")
        for name in changed:
            path, size = f"{root}/{name}", payload.sizes[name]
            make_parents(path)
            known[name] = None  # unfinished until its size is confirmed
            save()
            started = time.monotonic()
            with payload.openers[name]() as source:
                ftp.storbinary(f"STOR {path}", source, 65536)
            stored = ftp.size(path)
            if stored != size:
                raise VitaError(f"{path} is {stored} bytes on the Vita, expected {size}")
            known[name] = wanted[name]
            save()
            seconds = max(time.monotonic() - started, 0.001)
            print(f"  {name}: {size / 1e6:.1f} MB, {size / 1e6 / seconds:.1f} MB/s")

    def deploy(self, vpk_path: Path, full: bool = False) -> str:
        outer = vpk_path.with_name(vpk_path.stem + "-data")
        folders = [path for path in outer.iterdir() if path.is_dir()] if outer.is_dir() else []
        with zipfile.ZipFile(vpk_path) as vpk:
            package = Payload.from_vpk(vpk)
            wanted = package.hashes
            data = None
            if not wanted.keys() & {"game.apk", "game/data.win"}:
                if len(folders) != 1:
                    raise VitaError(f"this VPK has no game inside, and {outer} "
                                    "is missing or does not hold exactly one folder")
                data = Payload.from_folder(folders[0])
                data_root = f"{DATA_PARENT}/{folders[0].name}"
            title = sfo_title_id(vpk.read("sce_sys/param.sfo"))
            app = f"ux0:/app/{title}"
            self.command(f"quit {title}", check=False)

            with self.ftp() as ftp:
                if data is not None:
                    print(f"Game data in {data_root}")
                    self.sync(ftp, data_root, data)
                installed = self.manifest(ftp, app)
                # LiveArea and SFO changes only take effect through a promotion.
                system = {n for n in wanted.keys() | (installed or {}).keys()
                          if n.startswith("sce_sys/")}
                if not full and installed is not None and all(
                        installed.get(n) == wanted.get(n) for n in system):
                    print(f"Updating {title} in place")
                    self.sync(ftp, app, package)
                    return title
                print(f"Full install of {title}")
                self.sync(ftp, f"{STAGING}/{title}", package)
            print("Promoting...")
            print(self.command(f"promote {STAGING}/{title}", timeout=600))
            return title

    # --- run ------------------------------------------------------------

    def state(self) -> tuple[set[str], tuple[str, str] | None]:
        """Crash dumps present, and the size and time of yyl.log."""
        with self.ftp() as ftp:
            entries = self.listing(ftp, "ux0:/data")
            log = (self.listing(ftp, LOG_FOLDER) or {}).get(LOG)
        if entries is None:
            raise VitaError("ux0:/data could not be listed")
        return ({name for name in entries if DUMP_NAME.fullmatch(name)},
                (log.get("size", ""), log.get("modify", "")) if log else None)

    def screenshots(self, ftp: ftplib.FTP) -> set[str]:
        found: set[str] = set()
        for name, facts in (self.listing(ftp, SCREENSHOTS) or {}).items():
            path = f"{SCREENSHOTS}/{name}"
            if facts.get("type") == "dir":
                found |= {f"{path}/{child}" for child, info in
                          (self.listing(ftp, path) or {}).items() if info.get("type") != "dir"}
            else:
                found.add(path)
        return found

    def settled(self, ftp: ftplib.FTP, path: str, timeout: float = 60) -> None:
        """Wait until a file being written stops growing."""
        deadline, previous = time.monotonic() + timeout, -1
        while time.monotonic() < deadline:
            size = ftp.size(path) or 0
            if size and size == previous:
                return
            previous = size
            time.sleep(min(self.poll, 1))
        raise VitaError(f"{path} was still changing after {timeout:.0f} seconds")

    def screenshot(self, folder: Path) -> Path:
        with self.ftp() as ftp:
            before = self.screenshots(ftp)
            self.command("screenshot")
            deadline = time.monotonic() + max(self.poll * 7, 1)
            while time.monotonic() < deadline:
                time.sleep(min(self.poll, 1))
                if new := self.screenshots(ftp) - before:
                    path = sorted(new)[0]
                    self.settled(ftp, path)
                    target = folder / Path(path).name
                    self.download(ftp, path, target)
                    return target
        raise VitaError("no screenshot appeared; the app may block them")

    def run(self, title: str, folder: Path, wait: float, inputs: str | None = None,
            fetch: list[str] | None = None, keep_running: bool = False) -> bool:
        """Launch the title and collect results. Returns True after a crash."""
        self.command(f"quit {title}", check=False)
        old_dumps, old_log = self.state()
        problems: list[str] = []
        reply = self.command(f"launch {title}")
        print(reply)
        if "close the open app" in reply:
            raise VitaError("another app is open on the Vita; close it there, then rerun")
        folder.mkdir(parents=True, exist_ok=True)

        started, dumps = time.monotonic(), set()
        if inputs:
            try:
                self.command(inputs, timeout=600)
            except (VitaError, OSError) as error:
                problems.append(f"inputs: {error}")
        while True:
            try:
                dumps = self.state()[0] - old_dumps
            except (*ftplib.all_errors, VitaError) as error:
                print(f"  Vita not answering, still waiting ({error})")
            remaining = wait - (time.monotonic() - started)
            if dumps or remaining <= 0:
                break
            time.sleep(min(self.poll, remaining))
        elapsed = time.monotonic() - started
        print(f"Crash dump after about {elapsed:.0f} s" if dumps
              else f"No crash dump after {elapsed:.0f} s")

        if not dumps:
            try:
                print(f"Saved {self.screenshot(folder)}")
            except (*ftplib.all_errors, VitaError) as error:
                problems.append(f"screenshot: {error}")
        if not keep_running:
            # Closing the app also releases yyl.log.
            self.command(f"quit {title}", check=False)
            time.sleep(min(self.poll, 1))

        # A crash can land between the last poll and here.
        new_dumps, new_log = self.state()
        dumps |= new_dumps - old_dumps
        if new_log is None:
            problems.append(f"{LOG}: not present (the loader only writes it with debugMode=1)")
        elif new_log == old_log:
            problems.append(f"{LOG}: unchanged since before the launch, so not copied")
        wanted = [f"ux0:/data/{name}" for name in sorted(dumps)]
        if new_log is not None and new_log != old_log:
            wanted.append(f"{LOG_FOLDER}/{LOG}")
        for path in fetch or []:
            try:
                with self.ftp() as ftp:
                    inside = self.listing(ftp, path)
            except ftplib.all_errors:
                inside = None
            wanted += [path] if inside is None else [
                f"{path.rstrip('/')}/{name}" for name, facts in inside.items()
                if facts.get("type") != "dir"]
        for path in wanted:
            target = folder / re.split(r"[/:\\]", path)[-1]
            try:
                with self.ftp() as ftp:
                    if path.endswith(".psp2dmp"):
                        self.settled(ftp, path)
                    self.download(ftp, path, target)
                print(f"Saved {target}")
            except (*ftplib.all_errors, VitaError) as error:
                problems.append(f"{path}: {error}")
                continue
            if target.suffix == ".psp2dmp":
                analyze(target, problems)
        for problem in problems:
            print(f"NOT COLLECTED - {problem}")
        print(f"Results: {folder}")
        return bool(dumps)


def analyze(dump: Path, problems: list[str]) -> None:
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools/analyze_psp2_core.py"), str(dump)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    report = dump.with_suffix(".txt")
    report.write_text(result.stdout + result.stderr, encoding="utf-8")
    if result.returncode:
        problems.append(f"dump analysis failed, see {report}")
    else:
        print(f"Saved {report}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default=DEFAULT_HOST,
                        help="Vita address (default: VITA_IP, else %(default)s)")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("status", help="check both servers; changes nothing")

    deploying = argparse.ArgumentParser(add_help=False)
    deploying.add_argument("vpk", type=Path)
    deploying.add_argument("--full", action="store_true", help="reinstall every file")
    running = argparse.ArgumentParser(add_help=False)
    running.add_argument("--wait", type=float, default=120, help="seconds to watch for a crash")
    running.add_argument("--inputs", type=Path, help="saved 'record stop' output to replay")
    running.add_argument("--fetch", action="append", default=[], metavar="REMOTE",
                         help="another file, or folder of files, to collect; repeatable")
    running.add_argument("--keep-running", action="store_true")

    commands.add_parser("deploy", parents=[deploying], help="install or update a VPK")
    run = commands.add_parser("run", parents=[running], help="launch and collect results")
    run.add_argument("--title-id", default="WOHYY0984")
    commands.add_parser("test", parents=[deploying, running], help="deploy, then run")
    commands.add_parser("shot", help="save a screenshot into logs/")
    get = commands.add_parser("get", help="download one file")
    get.add_argument("remote")
    get.add_argument("local", type=Path, nargs="?")
    raw = commands.add_parser("cmd", help="send a raw vitacompanion command")
    raw.add_argument("text")
    args = parser.parse_args()
    vita = Vita(args.host)

    try:
        if args.action == "status":
            print(vita.command("version"))
            dumps, log = vita.state()
            print(f"FTP: ok\nCrash dumps in ux0:/data: {len(dumps)}")
            print(f"{LOG}: " + (f"{log[0]} bytes, {log[1]}" if log else "none"))
        elif args.action == "cmd":
            print(vita.command(args.text, timeout=600))
        elif args.action == "shot":
            print(f"Saved {vita.screenshot(ROOT / 'logs/screenshots')}")
        elif args.action == "get":
            target = args.local or ROOT / "logs" / re.split(r"[/:\\]", args.remote)[-1]
            with vita.ftp() as ftp:
                vita.download(ftp, args.remote, target)
            print(f"Saved {target}")
        else:
            inputs = None
            if args.action != "deploy" and args.inputs:
                inputs = args.inputs.read_text(encoding="utf-8")
            title = args.title_id if args.action == "run" else vita.deploy(args.vpk, args.full)
            if args.action != "deploy":
                stamp = time.strftime("%Y%m%d-%H%M%S")
                crashed = vita.run(title, ROOT / f"logs/vita-{stamp}-{title}", args.wait,
                                   inputs, args.fetch, args.keep_running)
                return 2 if crashed else 0
    except (*ftplib.all_errors, VitaError, zipfile.BadZipFile) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
