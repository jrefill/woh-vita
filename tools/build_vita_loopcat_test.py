#!/usr/bin/env python3
"""Package the verified Loop Cat Android asset swap for YoYo Loader Vita."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import zipfile
from pathlib import Path

from build_vita_asset_swap import disable_shader_resources
from optimize_yoyoloader_apk import compression, keep


ROOT = Path(__file__).resolve().parents[1]
RUNNER = "lib/armeabi-v7a/libyoyo.so"
REQUIRED = ("assets/game.droid", "assets/audiogroup1.dat", "assets/options.ini", RUNNER)
CORE_ASSETS = {
    "assets/game.droid",
    "assets/audiogroup1.dat",
    "assets/options.ini",
    "assets/splash.png",
    "assets/portrait_splash.png",
}
TARGET_NAME = "WorldOfHorror0984LoopCat112Test"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def sha256_member(archive: zipfile.ZipFile, name: str) -> str:
    digest = hashlib.sha256()
    with archive.open(name) as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def optimize(
    source_apk: Path,
    output_apk: Path,
    include_libcxx: bool,
    libcxx_override: bytes | None = None,
    runner_override: bytes | None = None,
    disable_shaders: bool = False,
    externalize_datafiles: bool = False,
    game_droid_override: bytes | None = None,
    drop_audio_groups: bool = False,
    audio_group1_override: bytes | None = None,
) -> tuple[int, int]:
    kept = 0
    disabled_shader_count = 0
    with zipfile.ZipFile(source_apk) as source, zipfile.ZipFile(
        output_apk, "w", allowZip64=True
    ) as output:
        for original in source.infolist():
            if not keep(original.filename):
                continue
            if (
                drop_audio_groups
                and original.filename.startswith("assets/audiogroup")
                and original.filename.endswith(".dat")
            ):
                continue
            if (
                externalize_datafiles
                and original.filename.startswith("assets/")
                and original.filename not in CORE_ASSETS
            ):
                continue
            if (
                not include_libcxx
                and original.filename == "lib/armeabi-v7a/libc++_shared.so"
            ):
                continue
            info = zipfile.ZipInfo(original.filename, original.date_time)
            info.compress_type = compression(original.filename)
            info.external_attr = original.external_attr
            with output.open(info, "w", force_zip64=True) as writer:
                if original.filename == RUNNER and runner_override is not None:
                    writer.write(runner_override)
                elif (
                    libcxx_override is not None
                    and original.filename == "lib/armeabi-v7a/libc++_shared.so"
                ):
                    writer.write(libcxx_override)
                elif original.filename == "assets/game.droid" and (
                    game_droid_override is not None or disable_shaders
                ):
                    game_data = (
                        game_droid_override
                        if game_droid_override is not None
                        else source.read(original)
                    )
                    if disable_shaders:
                        game_data, disabled_shader_count = disable_shader_resources(
                            game_data
                        )
                    writer.write(game_data)
                elif (
                    original.filename == "assets/audiogroup1.dat"
                    and audio_group1_override is not None
                ):
                    writer.write(audio_group1_override)
                else:
                    with source.open(original) as reader:
                        shutil.copyfileobj(reader, writer, length=1024 * 1024)
            kept += 1
    return kept, disabled_shader_count


def yyl_config(force_gles1: bool, debug_mode: bool = True) -> bytes:
    # This is a GMS 2022.5 runner with working GLSL ES shaders, so retain the
    # normal programmable pipeline rather than forcing the GLES1 fallback.
    return (
        f"forceGLES1={int(force_gles1)}\n"
        "forceBilinear=0\n"
        "platTarget=1\n"
        "debugShaders=0\n"
        f"debugMode={int(debug_mode)}\n"
        "noSplash=1\n"
        "maximizeMem=1\n"
        "maximizeNewlib=1\n"
        "videoSupport=0\n"
        "netSupport=0\n"
        "squeezeMem=1\n"
        "disableAudio=0\n"
        "uncachedMem=1\n"
        "doubleBuffering=1\n"
    ).encode("ascii")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--source",
        type=Path,
        default=ROOT
        / "build/android-asset-swap-loopcat112-gms2022/"
        "WorldOfHorror-0.9.84-Branded-armv7-debug-signed.apk",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "build/vita-asset-swap-loopcat112-gms2022",
    )
    parser.add_argument("--target-name", default=TARGET_NAME)
    parser.add_argument("--no-libcxx", action="store_true")
    parser.add_argument(
        "--libcxx-apk",
        type=Path,
        help="replace libc++_shared.so with the copy from another APK",
    )
    parser.add_argument(
        "--runner-apk",
        type=Path,
        help="replace the ARMv7 GameMaker runner with the copy from another APK",
    )
    parser.add_argument(
        "--runner-file",
        type=Path,
        help="replace the ARMv7 GameMaker runner with an extracted libyoyo.so",
    )
    parser.add_argument(
        "--game-maker-version",
        default="2022.5",
        help="payload container version recorded in the diagnostic manifest",
    )
    parser.add_argument(
        "--donor-label",
        default="Loop Cat 1.1.2",
        help="runner donor description recorded in the diagnostic manifest",
    )
    parser.add_argument("--force-gles1", action="store_true")
    parser.add_argument(
        "--disable-runner-debug",
        action="store_true",
        help=(
            "disable YoYo Loader's runner console hooks; useful for runners "
            "whose TRelConsole ABI is incompatible with the loader"
        ),
    )
    parser.add_argument("--disable-shaders", action="store_true")
    parser.add_argument(
        "--drop-audio-groups",
        action="store_true",
        help="omit audiogroup*.dat after sounds have been externalized",
    )
    parser.add_argument(
        "--audio-group1",
        type=Path,
        help="replace assets/audiogroup1.dat with a compact registration group",
    )
    parser.add_argument(
        "--game-droid",
        type=Path,
        help="replace assets/game.droid before applying Vita-specific patches",
    )
    parser.add_argument(
        "--loose-datafiles",
        action="store_true",
        help="also place non-core APK assets loose beside game.apk",
    )
    parser.add_argument(
        "--root-datafiles",
        action="store_true",
        help=(
            "place non-core APK assets at the game-folder root so relative "
            "GameMaker file paths resolve through YoYo Loader's fopen hook"
        ),
    )
    parser.add_argument(
        "--ux0-language-dir",
        help="also package localization tables in this directory at the ux0 root",
    )
    parser.add_argument(
        "--apk-language-dir",
        type=Path,
        help=(
            "inject exactly 16 localization tables as assets/language/*.jn "
            "inside game.apk"
        ),
    )
    parser.add_argument(
        "--apk-audio-dir",
        type=Path,
        help=(
            "inject 33 external OGG sounds at assets/ and assets/assets/ "
            "inside game.apk for Android AssetManager lookup"
        ),
    )
    parser.add_argument(
        "--externalize-datafiles",
        action="store_true",
        help="remove non-core data files from the APK and provide them loose",
    )
    parser.add_argument(
        "--direct-launch",
        action="store_true",
        help="instruct the tester to skip Vita asset externalization",
    )
    parser.add_argument(
        "--externalized-textures-dir",
        type=Path,
        help=(
            "package prebuilt numbered .pvr textures at the game-folder root; "
            "use with a game.droid containing YoYo Loader texture markers"
        ),
    )
    args = parser.parse_args()
    if args.no_libcxx and args.libcxx_apk:
        parser.error("--no-libcxx and --libcxx-apk are mutually exclusive")
    if args.drop_audio_groups and args.audio_group1:
        parser.error("--drop-audio-groups and --audio-group1 are mutually exclusive")
    if args.runner_apk and args.runner_file:
        parser.error("--runner-apk and --runner-file are mutually exclusive")
    if args.ux0_language_dir and any(
        c in args.ux0_language_dir for c in '/\\:\"'
    ):
        parser.error("--ux0-language-dir must be one safe directory name")
    if args.externalized_textures_dir and not args.game_droid:
        parser.error("--externalized-textures-dir requires --game-droid")

    source = args.source.resolve()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    apk = output / "game.apk"
    config_path = output / "yyl.cfg"
    variant_parts = []
    if args.no_libcxx:
        variant_parts.append("NoLibc")
    if args.libcxx_apk:
        variant_parts.append("CompatLibc")
    if args.runner_apk or args.runner_file:
        variant_parts.append("RecoveredRunner")
    if args.force_gles1:
        variant_parts.append("GLES1")
    if args.disable_runner_debug:
        variant_parts.append("NoRunnerDebug")
    if args.disable_shaders:
        variant_parts.append("NoShaders")
    if args.drop_audio_groups:
        variant_parts.append("ExternalAudio")
    if args.game_droid:
        variant_parts.append("PatchedData")
    if args.loose_datafiles:
        variant_parts.append("LooseFiles")
    if args.root_datafiles:
        variant_parts.append("RootFiles")
    if args.ux0_language_dir:
        variant_parts.append("AbsoluteLanguage")
    if args.apk_language_dir:
        variant_parts.append("ApkLanguage")
    if args.apk_audio_dir:
        variant_parts.append("ApkAudio")
    if args.externalize_datafiles:
        variant_parts.append("ExternalData")
    if args.direct_launch:
        variant_parts.append("Direct")
    if args.externalized_textures_dir:
        variant_parts.append("OfflineDXT5")
    variant = "-".join(variant_parts) if variant_parts else "Externalized"
    bundle = output / f"WorldOfHorror-0.9.84-LoopCat112-Vita-{variant}-Test.zip"

    libcxx_override = None
    libcxx_source = None
    if args.libcxx_apk:
        libcxx_source = args.libcxx_apk.resolve()
        with zipfile.ZipFile(libcxx_source) as donor:
            libcxx_override = donor.read("lib/armeabi-v7a/libc++_shared.so")
    runner_override = None
    runner_source = None
    if args.runner_apk:
        runner_source = args.runner_apk.resolve()
        with zipfile.ZipFile(runner_source) as donor:
            runner_override = donor.read(RUNNER)
    elif args.runner_file:
        runner_source = args.runner_file.resolve()
        runner_override = runner_source.read_bytes()
    kept_entries, disabled_shader_count = optimize(
        source,
        apk,
        include_libcxx=not args.no_libcxx,
        libcxx_override=libcxx_override,
        runner_override=runner_override,
        disable_shaders=args.disable_shaders,
        externalize_datafiles=args.externalize_datafiles,
        game_droid_override=(args.game_droid.resolve().read_bytes() if args.game_droid else None),
        drop_audio_groups=args.drop_audio_groups,
        audio_group1_override=(
            args.audio_group1.resolve().read_bytes() if args.audio_group1 else None
        ),
    )
    apk_language_files: dict[str, bytes] = {}
    if args.apk_language_dir:
        language_dir = args.apk_language_dir.resolve()
        apk_language_files = {
            path.name: path.read_bytes()
            for path in sorted(language_dir.glob("*.jn"))
            if path.is_file()
        }
        if len(apk_language_files) != 16:
            raise RuntimeError(
                f"expected 16 localization tables, found {len(apk_language_files)}"
            )
        with zipfile.ZipFile(apk) as check:
            existing = set(check.namelist())
            matching_existing = {
                name
                for name, data in apk_language_files.items()
                if f"assets/language/{name}" in existing
                and check.read(f"assets/language/{name}") == data
            }
        collisions = [
            f"assets/language/{name}"
            for name in apk_language_files
            if f"assets/language/{name}" in existing
            and name not in matching_existing
        ]
        if collisions:
            raise RuntimeError(
                "APK contains different localization tables: "
                + ", ".join(collisions)
            )
        missing_language_files = {
            name: data
            for name, data in apk_language_files.items()
            if name not in matching_existing
        }
        with zipfile.ZipFile(apk, "a", allowZip64=True) as output_apk:
            for name, data in sorted(missing_language_files.items()):
                info = zipfile.ZipInfo(
                    f"assets/language/{name}", (2023, 8, 1, 0, 0, 0)
                )
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                output_apk.writestr(info, data)
        kept_entries += len(missing_language_files)
    apk_audio_files: dict[str, bytes] = {}
    if args.apk_audio_dir:
        audio_dir = args.apk_audio_dir.resolve()
        apk_audio_files = {
            path.name: path.read_bytes()
            for path in sorted(audio_dir.glob("*.ogg"))
            if path.is_file()
        }
        if len(apk_audio_files) != 33 or "woh_menu.ogg" not in apk_audio_files:
            raise RuntimeError(
                f"expected 33 OGG sounds including woh_menu.ogg, found {len(apk_audio_files)}"
            )
        targets = {
            target: data
            for name, data in apk_audio_files.items()
            for target in (f"assets/{name}", f"assets/assets/{name}")
        }
        with zipfile.ZipFile(apk) as check:
            collisions = sorted(set(targets) & set(check.namelist()))
        if collisions:
            raise RuntimeError("APK already contains audio targets: " + ", ".join(collisions))
        with zipfile.ZipFile(apk, "a", allowZip64=True) as output_apk:
            for name, data in sorted(targets.items()):
                if not data.startswith((b"OggS", b"RIFF")):
                    raise RuntimeError(f"external sound is neither Ogg nor RIFF/WAV: {name}")
                info = zipfile.ZipInfo(name, (2023, 8, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_STORED
                info.external_attr = 0o644 << 16
                output_apk.writestr(info, data)
        kept_entries += len(targets)
    config_path.write_bytes(
        yyl_config(args.force_gles1, debug_mode=not args.disable_runner_debug)
    )

    with zipfile.ZipFile(apk) as check:
        names = set(check.namelist())
        required = tuple(
            name
            for name in REQUIRED
            if not (args.drop_audio_groups and name.startswith("assets/audiogroup"))
        )
        missing = [name for name in required if name not in names]
        if missing:
            raise FileNotFoundError("optimized APK is missing: " + ", ".join(missing))
        corrupt = check.testzip()
        if corrupt:
            raise RuntimeError(f"CRC failure in optimized APK: {corrupt}")
        runner_header = check.read(RUNNER)[:20]
        if (
            runner_header[:5] != b"\x7fELF\x01"
            or int.from_bytes(runner_header[18:20], "little") != 40
        ):
            raise RuntimeError("libyoyo.so is not a 32-bit ARM ELF")
        member_hashes = {name: sha256_member(check, name) for name in required}
    loose_files: dict[str, bytes] = {}
    if (
        args.loose_datafiles
        or args.root_datafiles
        or args.externalize_datafiles
        or args.ux0_language_dir
    ):
        with zipfile.ZipFile(source) as source_check:
            loose_files = {
                name.removeprefix("assets/"): source_check.read(name)
                for name in sorted(source_check.namelist())
                if name.startswith("assets/") and name not in CORE_ASSETS
            }
    externalized_textures: dict[str, bytes] = {}
    if args.externalized_textures_dir:
        texture_dir = args.externalized_textures_dir.resolve()
        externalized_textures = {
            path.name: path.read_bytes()
            for path in sorted(texture_dir.glob("*.pvr"), key=lambda path: int(path.stem))
            if path.is_file() and path.stem.isdigit()
        }
        if not externalized_textures:
            raise RuntimeError("externalized texture directory contains no numbered .pvr files")
        expected = [f"{index}.pvr" for index in range(len(externalized_textures))]
        if list(externalized_textures) != expected:
            raise RuntimeError("externalized texture files must be contiguous from 0.pvr")

    target = f"data/gms/{args.target_name}"
    if args.externalized_textures_dir:
        launch_instructions = (
            "Use the YoYo Loader v1.04 Startup7 test installed for the previous "
            "run, then launch this entry directly. Its textures were externalized "
            "and DXT5-compressed on the PC. Do not run Optimize APK or either "
            "asset-externalization command on the Vita."
        )
    elif args.direct_launch:
        launch_instructions = (
            "Launch this entry directly. Do not run either Optimize APK or asset "
            "externalization."
        )
    else:
        launch_instructions = (
            "Before the first launch, open YoYo Loader's Triangle menu for this "
            "entry and externalize assets using compressed textures. Do not run "
            "Optimize APK: game.apk has already been stripped and recompressed with "
            "YoYo Loader's policy."
        )
    instructions = f"""WORLD OF HORROR 0.9.84 - Loop Cat 1.1.2 Vita test ({variant})

Extract this ZIP at ux0:/ so the test lands under:
  ux0:{target}/

This is independent from every earlier World of Horror test build.

{launch_instructions}

If it crashes, preserve yyl.log and the newest psp2core dump.

game.apk SHA-256: {sha256_file(apk)}
"""
    manifest = {
        "format": 1,
        "title": f"WORLD OF HORROR 0.9.84 - Loop Cat 1.1.2 Vita test ({variant})",
        "target": f"ux0:{target}/",
        "sourceApk": str(source.relative_to(ROOT)).replace("\\", "/"),
        "sourceApkSha256": sha256_file(source),
        "gameApkBytes": apk.stat().st_size,
        "gameApkSha256": sha256_file(apk),
        "keptEntries": kept_entries,
        "gameMakerDataVersion": args.game_maker_version,
        "donor": args.donor_label,
        "runnerSource": (
            str(runner_source.relative_to(ROOT)).replace("\\", "/")
            if runner_source
            else "source APK"
        ),
        "runnerSha256": member_hashes[RUNNER],
        "forceGLES1": args.force_gles1,
        "runnerDebugMode": not args.disable_runner_debug,
        "bundledLibcxx": not args.no_libcxx,
        "libcxxSource": (
            str(libcxx_source.relative_to(ROOT)).replace("\\", "/")
            if libcxx_source
            else "source APK" if not args.no_libcxx else None
        ),
        "libcxxSha256": (
            hashlib.sha256(libcxx_override).hexdigest().upper()
            if libcxx_override is not None
            else member_hashes.get("lib/armeabi-v7a/libc++_shared.so")
        ),
        "externalizeCompressedTexturesBeforeBoot": not args.direct_launch,
        "shaderResourcesDisabled": disabled_shader_count,
        "gameDroidSource": (
            str(args.game_droid.resolve().relative_to(ROOT)).replace("\\", "/")
            if args.game_droid
            else "source APK"
        ),
        "looseDataFiles": len(loose_files),
        "looseDataBytes": sum(len(data) for data in loose_files.values()),
        "looseDataLocation": (
            "game-folder root" if args.root_datafiles else "assets subdirectory"
        ),
        "ux0LanguageDirectory": args.ux0_language_dir,
        "apkLanguageSource": (
            str(args.apk_language_dir.resolve().relative_to(ROOT)).replace("\\", "/")
            if args.apk_language_dir
            else None
        ),
        "apkLanguageFiles": len(apk_language_files),
        "apkLanguageBytes": sum(len(data) for data in apk_language_files.values()),
        "apkAudioSource": (
            str(args.apk_audio_dir.resolve().relative_to(ROOT)).replace("\\", "/")
            if args.apk_audio_dir
            else None
        ),
        "apkAudioFiles": len(apk_audio_files),
        "apkAudioBytes": sum(len(data) for data in apk_audio_files.values()),
        "dataFilesRemovedFromApk": args.externalize_datafiles,
        "audioGroupsRemovedFromApk": args.drop_audio_groups,
        "audioGroup1Source": (
            str(args.audio_group1.resolve().relative_to(ROOT)).replace("\\", "/")
            if args.audio_group1
            else None
        ),
        "offlineExternalizedTextures": len(externalized_textures),
        "offlineExternalizedTextureBytes": sum(
            len(data) for data in externalized_textures.values()
        ),
        "members": member_hashes,
    }
    manifest_bytes = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
    (output / "manifest.json").write_bytes(manifest_bytes)
    (output / "INSTALL.txt").write_text(instructions, encoding="utf-8")

    with zipfile.ZipFile(bundle, "w", allowZip64=True) as archive:
        apk_info = zipfile.ZipInfo(f"{target}/game.apk", (2023, 8, 1, 0, 0, 0))
        apk_info.compress_type = zipfile.ZIP_STORED
        apk_info.external_attr = 0o644 << 16
        with apk.open("rb") as reader, archive.open(
            apk_info, "w", force_zip64=True
        ) as writer:
            shutil.copyfileobj(reader, writer, length=1024 * 1024)
        for name, data in (
            (
                f"{target}/yyl.cfg",
                yyl_config(
                    args.force_gles1,
                    debug_mode=not args.disable_runner_debug,
                ),
            ),
            ("INSTALL.txt", instructions.encode("utf-8")),
            ("manifest.json", manifest_bytes),
        ):
            info = zipfile.ZipInfo(name, (2023, 8, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, data)
        if args.loose_datafiles or args.root_datafiles or args.externalize_datafiles:
            for relative, data in loose_files.items():
                info = zipfile.ZipInfo(
                    (
                        f"{target}/{relative}"
                        if args.root_datafiles
                        else f"{target}/assets/{relative}"
                    ),
                    (2023, 8, 1, 0, 0, 0),
                )
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                archive.writestr(info, data)
        if args.ux0_language_dir:
            language_files = {
                Path(relative).name: data
                for relative, data in loose_files.items()
                if relative.startswith("language/") and relative.endswith(".jn")
            }
            if len(language_files) != 16:
                raise RuntimeError(
                    f"expected 16 localization tables, found {len(language_files)}"
                )
            for name, data in sorted(language_files.items()):
                info = zipfile.ZipInfo(
                    f"{args.ux0_language_dir}/{name}",
                    (2023, 8, 1, 0, 0, 0),
                )
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                archive.writestr(info, data)
        for name, data in externalized_textures.items():
            info = zipfile.ZipInfo(
                f"{target}/assets/{name}", (2023, 8, 1, 0, 0, 0)
            )
            info.compress_type = zipfile.ZIP_STORED
            info.external_attr = 0o644 << 16
            archive.writestr(info, data)

    with zipfile.ZipFile(bundle) as check:
        corrupt = check.testzip()
        if corrupt:
            raise RuntimeError(f"CRC failure in transfer bundle: {corrupt}")

    manifest["bundleBytes"] = bundle.stat().st_size
    manifest["bundleSha256"] = sha256_file(bundle)
    (output / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    print(f"created {bundle}")
    print(f"game.apk SHA-256 {manifest['gameApkSha256']}")
    print(f"bundle SHA-256 {manifest['bundleSha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
