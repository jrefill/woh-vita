#!/usr/bin/env python3
"""YoYo patcher: World of Horror 0.9.84 on GameMaker's own runner, for the PS Vita.

--mode vpk       one self-contained VPK (default)
--mode vpk-data  a small VPK plus a data folder to copy to ux0:data/
--mode data      only that data folder, for a small VPK that is already installed
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

from patcher_common import (
    FFMPEG, UTMT, WOH_0984_SHA256, add_saves_argument, check_hash, existing, find_game, find_one, locate,
    output_saves, require_game_files, right_file_type,
)


WOH_DATA_SHA256 = WOH_0984_SHA256
LOOP_CAT_SHA256 = "67B2AA9FA42548A3FC2AD93757298E8D20F2FE28FC22819F29D2B2404BE2EAD5"
TITLE = "WORLD OF HORROR"
OUTPUT_NAMES = {
    "vpk": "WorldOfHorror-0.9.84-Vita.vpk",
    "vpk-data": "WorldOfHorror-0.9.84-Vita-small.vpk",
    "data": "WorldOfHorror-0.9.84-Vita-data",
}


def resource_path(relative: str) -> Path:
    root = Path(__file__).resolve().parents[1]
    return locate(relative, {
        "utmt/UndertaleModCli.exe": UTMT,
        "utmt/woh_loopcat_vita.csx": root / "tools/utmt_prepare_loopcat_vita.csx",
        "utmt/woh_external_audio.csx": root / "tools/utmt_vita_audio.csx",
        "utmt/woh_fonts.csx": root / "tools/utmt_vita_fonts.csx",
        "utmt/woh_external_textures.csx": root / "tools/utmt_externalize_vita_textures.csx",
        "vita/yoyoloader-builder.zip": root / ".tooling/downloads/yoyoloader-builder-nightly.zip",
        "vita/yoyoloader.vpk": root / ".tooling/downloads/YoYoLoader-Nightly.vpk",
        "vita/ffmpeg.exe": FFMPEG,
        "vita/livearea": root / "vita/livearea",
        "vita/trophies": root / "build/trophies/0.9.84",
        "vita/keys.ini": root / "vita/keys.ini",
    })


def resolve_woh(value: Path, extract_root: Path) -> tuple[Path, Path]:
    data_file = find_game(value, extract_root)
    check_hash(data_file, WOH_DATA_SHA256, "World of Horror data.win")
    require_game_files(data_file.parent, ("audiogroup1.dat", "options.ini"))
    return data_file.parent, data_file


def resolve_loop_cat(value: Path) -> Path:
    value = value.resolve()
    apk = find_one(value, "Loop+Cat_1.1.2_APKPure.apk") if value.is_dir() else value
    if not apk.is_file() or apk.suffix.lower() != ".apk":
        raise ValueError("Loop Cat input must be the 1.1.2 APK")
    check_hash(apk, LOOP_CAT_SHA256, "Loop Cat 1.1.2 APK")
    return apk


def require_resource(relative: str) -> Path:
    return existing(resource_path(relative), relative)


def build_vita(
    woh_input: Path,
    loop_cat_input: Path,
    output: Path,
    mode: str,
    debug_shaders: bool = False,
    keep_work: bool = False,
    saves: str | None = None,
) -> dict[str, object]:
    # Imported here so that --help and wrong options answer without loading Pillow.
    from woh_vita_build import VitaResources, package_vita

    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    resources = VitaResources(
        utmt=require_resource("utmt/UndertaleModCli.exe"),
        prepare_script=require_resource("utmt/woh_loopcat_vita.csx"),
        audio_script=require_resource("utmt/woh_external_audio.csx"),
        font_script=require_resource("utmt/woh_fonts.csx"),
        texture_script=require_resource("utmt/woh_external_textures.csx"),
        builder=require_resource("vita/yoyoloader-builder.zip"),
        loader_vpk=require_resource("vita/yoyoloader.vpk"),
        keymap=require_resource("vita/keys.ini"),
        ffmpeg=require_resource("vita/ffmpeg.exe"),
        bubble=require_resource("vita/livearea"),
        trophies=require_resource("vita/trophies"),
    )
    work = Path(tempfile.mkdtemp(prefix="woh-yoyo-patcher-", dir=output.parent))
    try:
        game_root, data_file = resolve_woh(woh_input, work)
        loop_cat = resolve_loop_cat(loop_cat_input)
        print("Inputs verified: World of Horror 0.9.84 and Loop Cat 1.1.2", flush=True)
        if saves is not None:  # first, so that a missing save is known before the long work
            output_saves(saves, "0.9.84", "vita-yoyo", output)
        return package_vita(
            resources, game_root, data_file, loop_cat, work, output,
            title=TITLE, mode=mode, debug_shaders=debug_shaders,
        )
    finally:
        if keep_work:
            print(f"Working files retained at {work}", flush=True)
        else:
            shutil.rmtree(work, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--woh", type=Path, required=True, help="0.9.84 folder, data.win, or ZIP")
    parser.add_argument("--loop-cat", type=Path, required=True, help="Loop Cat 1.1.2 APK")
    parser.add_argument("--mode", choices=("vpk", "vpk-data", "data"), default="vpk")
    parser.add_argument("--output", type=Path, help="output .vpk; for data, a folder")
    parser.add_argument(
        "--debug-shaders", action="store_true",
        help="make YoYo Loader dump the shaders it compiles",
    )
    add_saves_argument(parser)
    parser.add_argument("--keep-work", action="store_true")
    args = parser.parse_args()

    if args.output is None:
        args.output = Path.cwd() / OUTPUT_NAMES[args.mode]
    elif not right_file_type(args.output, args.mode):
        parser.error(f"--output has the wrong file type for --mode {args.mode}")

    try:
        build_vita(
            args.woh, args.loop_cat, args.output, args.mode, args.debug_shaders, args.keep_work, args.saves,
        )
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
