#!/usr/bin/env python3
"""Butterscotch patcher: World of Horror 0.9.84 or 1.2 for PS Vita or Android, from owned inputs.

--mode vpk       one VPK with everything inside (default)
--mode vpk-data  a small VPK plus a data folder to copy to ux0:data/
--mode data      only that data folder, for the small VPK that VitaDB has
--mode apk       signed Android app

The game version is recognised from data.win. The two versions install as separate
apps with separate saves. 1.2 also needs the Mac program that comes with the game
(wohgame.app), because the Windows one has no code that can be converted. It is
found by itself in the game folder or ZIP.
"""

from __future__ import annotations

import argparse
import multiprocessing
import shutil
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from package_standalone_vpk import write_bytes, write_path
from patcher_common import (
    SigningKey, add_saves_argument, add_signing_arguments, align_and_sign, digest, find_game, output_saves,
    require_game_files, right_file_type, signing_key,
)
from woh_butterscotch_build import VERSIONS, Version, build_data, resource, translate


MAC_PROGRAM = "wohgame"
MAC_SHA256 = "81278D02DB737CBAF9C1A60908585BDA3DB664228E48DBC8FE1E5FB60647A4D3"


def recognise(data_file: Path) -> Version:
    found = digest(data_file)
    for version in VERSIONS.values():
        if version.data_sha256 == found:
            return version
    raise ValueError(
        f"this data.win is not a supported version. Supported: World of Horror {' and '.join(VERSIONS)} "
        f"for Windows (SHA-256 {found})"
    )


def find_mac_program(game: Path) -> Path:
    """The Mac program of 1.2, anywhere in the game folder or the extracted ZIP."""
    found = sorted(path for path in game.rglob(MAC_PROGRAM) if path.is_file())
    for program in found:
        if digest(program) == MAC_SHA256:
            return program.resolve()
    if found:
        raise ValueError(f"the Mac program {found[0]} is not the one of World of Horror 1.2")
    raise ValueError(
        "World of Horror 1.2 also needs the Mac program that comes with the game, but there is no "
        f"wohgame.app in {game}. Put it beside data.win, or select a ZIP or folder that has both"
    )


def data_folder(vpk: Path, version: Version) -> Path:
    return vpk.with_name(vpk.stem + "-data") / version.data_dir


def write_whole_vpk(app: Path, data: Path, output: Path) -> None:
    """The app with the game in its "game" folder, where the engine looks first."""
    with zipfile.ZipFile(app) as source, zipfile.ZipFile(output, "w", allowZip64=True) as archive:
        for info in source.infolist():
            write_bytes(archive, info.filename, source.read(info), zipfile.ZIP_DEFLATED)
        for path in sorted(path for path in data.rglob("*") if path.is_file()):
            packed = path.suffix.lower() in (".ogg", ".png", ".bin")  # these would not get smaller
            write_path(archive, f"game/{path.relative_to(data).as_posix()}", path,
                       zipfile.ZIP_STORED if packed else zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(output) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("VPK CRC failure")


def write_apk(app: Path, data: Path, output: Path) -> None:
    """The Android app with the game as one ZIP inside, which the app unpacks at its first start."""
    game = output.with_name("game.zip")
    with zipfile.ZipFile(game, "w") as archive:
        for path in sorted(path for path in data.rglob("*") if path.is_file()):
            write_path(archive, path.relative_to(data).as_posix(), path,
                       zipfile.ZIP_STORED if path.suffix.lower() in (".ogg", ".png") else zipfile.ZIP_DEFLATED)
    shutil.copyfile(app, output)
    with zipfile.ZipFile(output, "a") as archive:
        write_path(archive, "assets/game.zip", game, zipfile.ZIP_STORED)
    game.unlink()


def write_data_folder(version: Version, data: Path, folder: Path, vpk: str) -> None:
    shutil.copytree(data, folder, dirs_exist_ok=True)
    (folder.parent / "INSTALL.txt").write_text(
        f"WORLD OF HORROR {version.name} - PS Vita, Butterscotch engine\n\n"
        f"1. Copy the {version.data_dir} folder to ux0:data/, giving ux0:data/{version.data_dir}/data.win\n"
        f"2. Install {vpk} with VitaShell, if it is not installed yet.\n\n"
        "Requires libshacccg.suprx. Trophies also need the NoTrpDrm plugin.\n"
        f"Saves are kept in ux0:data/{version.data_dir}/save, so leave that folder in place when you update.\n",
        encoding="utf-8",
    )
    print(f"Created {folder}", flush=True)


def build(woh_input: Path, output: Path | None, mode: str = "vpk", keep_work: bool = False,
          key: SigningKey = SigningKey(), saves: str | None = None) -> Path:
    started = time.time()
    parent = output.resolve().parent if output else Path.cwd()
    parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="woh-butterscotch-patcher-", dir=parent))
    try:
        data_file = find_game(woh_input, work)
        version = recognise(data_file)
        require_game_files(data_file.parent, ("audiogroup1.dat", "options.ini", *version.folders))
        extracted = work / "world-of-horror"
        mac = find_mac_program(extracted if extracted.exists() else data_file.parent) if version.name == "1.2" else None
        ending = {"vpk": ".vpk", "vpk-data": "-small.vpk", "data": "-data", "apk": "-Android.apk"}[mode]
        output = (output or parent / f"WorldOfHorror-{version.name}-Butterscotch{ending}").resolve()
        app = resource(f"apps/WOH-{version.name}-Android.apk" if mode == "apk" else f"apps/{version.vpk}")
        print(f"Inputs verified: World of Horror {version.name}", flush=True)
        if saves is not None:  # first, so that a missing save is known before the long work
            output_saves(saves, version.name, "android" if mode == "apk" else "vita", output)

        if mac:
            translate(mac, work / "yyc")
        data = work / "data"
        build_data(version, data_file, data, work, work / "yyc",
                   keep_textures=mode == "apk", textures=mode != "apk")  # 8-bit pages are for the Vita

        if mode == "apk":
            print("[Writing the APK]", flush=True)
            write_apk(app, data, work / "app.apk")
            align_and_sign(work / "app.apk", output, key, large_pages=True)
        elif mode == "data":
            print("[Writing the data folder]", flush=True)
            write_data_folder(version, data, output / version.data_dir, version.vpk)
        else:
            print("[Writing the VPK]", flush=True)
            made = work / "app.vpk"
            if mode == "vpk-data":
                shutil.copyfile(app, made)
                write_data_folder(version, data, data_folder(output, version), output.name)
            else:
                write_whole_vpk(app, data, made)
            made.replace(output)  # last, so that a VPK only appears when it is complete
        print(f"Created {output}", flush=True)
        print(f"Finished in {time.time() - started:.0f} seconds", flush=True)
        return output
    finally:
        if keep_work:
            print(f"Working files retained at {work}", flush=True)
        else:
            shutil.rmtree(work, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--woh", type=Path, required=True, help="0.9.84 or 1.2 folder, data.win, or ZIP")
    parser.add_argument("--mode", choices=("vpk", "vpk-data", "data", "apk"), default="vpk")
    parser.add_argument("--output", type=Path, help="output .vpk or .apk, or a folder for data; vpk-data writes its data folder beside the VPK")
    add_saves_argument(parser)
    add_signing_arguments(parser)
    parser.add_argument("--keep-work", action="store_true")
    args = parser.parse_args()
    if args.output and not right_file_type(args.output, args.mode):
        parser.error(f"--output has the wrong file type for --mode {args.mode}")
    try:
        build(args.woh, args.output, args.mode, args.keep_work, signing_key(args), args.saves)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
