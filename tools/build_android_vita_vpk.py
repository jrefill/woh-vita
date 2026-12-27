#!/usr/bin/env python3
"""Build the World of Horror standalone Vita VPK from the working Android port."""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import tempfile
import zipfile
from pathlib import Path

from package_standalone_vpk import package_vpk
from patch_yoyoloader_standalone import patch_standalone


ROOT = Path(__file__).resolve().parents[1]
KEYMAP = ROOT / "vita/keys.ini"
BUILDER_STANDALONE = "builder/standalone.bin"
BUILDER_ASSETS = {
    "builder/assets/icon0.png": "icon0.png",
    "builder/assets/bg.png": "bg.png",
    "builder/assets/startup.png": "startup.png",
    "builder/assets/template.xml": "template.xml",
}
RUNNER = "lib/armeabi-v7a/libyoyo.so"
GAME_DATA = "assets/game.droid"
AUDIO_GROUP1 = "assets/audiogroup1.dat"
LANGUAGE_PROBE = "assets/language/woh_enm.jn"
EXPECTED_RUNNER_SHA256 = (
    "8A7051C7600A4624300555F6C11CA1ECAA819387198AE565BDAAE0C3B8691C0B"
)
EXPECTED_GAME_DATA_SHA256 = (
    "25A161EE04F0CF195149E3771D47018C5DED64065A5D256F10BFA18011D4BDA1"
)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().upper()


def validate_apk(apk: Path) -> dict[str, object]:
    with zipfile.ZipFile(apk) as archive:
        corrupt = archive.testzip()
        if corrupt:
            raise RuntimeError(f"APK CRC failure: {corrupt}")
        names = set(archive.namelist())
        missing = [
            name
            for name in (RUNNER, GAME_DATA, AUDIO_GROUP1, LANGUAGE_PROBE)
            if name not in names
        ]
        if missing:
            raise FileNotFoundError("APK is missing: " + ", ".join(missing))
        runner = archive.read(RUNNER)
        game_data = archive.read(GAME_DATA)
        audio_group1 = archive.read(AUDIO_GROUP1)
        if len(audio_group1) != 5_860_950 or audio_group1[:4] != b"FORM":
            raise RuntimeError("expected the ultra-low-memory audiogroup1.dat")
        count = struct.unpack_from("<I", audio_group1, 16)[0]
        offsets = struct.unpack_from(f"<{count}I", audio_group1, 20)
        formats = [audio_group1[offset + 4 : offset + 8] for offset in offsets]
        if count != 33 or formats.count(b"RIFF") != 32 or formats.count(b"OggS") != 1:
            raise RuntimeError("audio-group entries do not match original SOND flags")
        if runner[:5] != b"\x7fELF\x01" or int.from_bytes(runner[18:20], "little") != 40:
            raise RuntimeError("Android runner is not a 32-bit ARM ELF")
        runner_hash = sha256(runner)
        data_hash = sha256(game_data)
        if runner_hash != EXPECTED_RUNNER_SHA256:
            raise RuntimeError(f"unexpected Loop Cat runner hash: {runner_hash}")
        if data_hash != EXPECTED_GAME_DATA_SHA256:
            raise RuntimeError(f"unexpected offline game.droid hash: {data_hash}")
        return {
            "bytes": apk.stat().st_size,
            "sha256": sha256(apk.read_bytes()),
            "entries": len(archive.infolist()),
            "runnerSha256": runner_hash,
            "gameDroidSha256": data_hash,
            "audioGroup1Bytes": len(audio_group1),
        }


def validate_textures(textures: Path, count: int = 9) -> list[dict[str, object]]:
    paths = sorted(
        (path for path in textures.glob("*.pvr") if path.stem.isdigit()),
        key=lambda path: int(path.stem),
    )
    expected = [f"{index}.pvr" for index in range(count)]
    if [path.name for path in paths] != expected:
        raise RuntimeError(
            f"expected contiguous external textures 0.pvr through {count - 1}.pvr"
        )

    result = []
    for path in paths:
        data = path.read_bytes()
        if len(data) < 52:
            raise RuntimeError(f"truncated PVR: {path}")
        header = struct.unpack_from("<IIQIIIIIIIII", data)
        magic, _flags, pixel_format = header[:3]
        height, width = header[5:7]
        depth, surfaces, faces, mipmaps, metadata = header[7:12]
        expected_format = 0x09 if int(path.stem) in (0, 7, 8) else 0x07
        bytes_per_block = 8 if expected_format == 0x07 else 16
        expected_bytes = (
            52
            + ((width + 3) // 4)
            * ((height + 3) // 4)
            * bytes_per_block
        )
        if magic != 0x03525650 or pixel_format != expected_format:
            expected_name = "DXT1" if expected_format == 0x07 else "DXT3"
            raise RuntimeError(f"texture is not {expected_name}/PVR v3: {path}")
        if (depth, surfaces, faces, mipmaps, metadata) != (1, 1, 1, 1, 0):
            raise RuntimeError(f"unsupported PVR layout: {path}")
        if len(data) != expected_bytes:
            raise RuntimeError(f"unexpected PVR payload size: {path}")
        result.append(
            {
                "name": path.name,
                "width": width,
                "height": height,
                "format": "DXT1/BC1" if pixel_format == 0x07 else "DXT3/BC2",
                "bytes": len(data),
                "sha256": sha256(data),
            }
        )
    return result


def validate_audio_assets(audio_assets: Path) -> list[dict[str, object]]:
    paths = sorted(path for path in audio_assets.glob("*.ogg") if path.is_file())
    if len(paths) != 33 or not any(path.name == "woh_menu.ogg" for path in paths):
        raise RuntimeError("expected 33 external OGG sounds including woh_menu.ogg")
    result = []
    for path in paths:
        data = path.read_bytes()
        if not data.startswith(b"OggS"):
            raise RuntimeError(f"external sound is not Ogg: {path}")
        result.append({"name": path.name, "bytes": len(data), "sha256": sha256(data)})
    return result


def validate_exact_audio_assets(audio_assets: Path) -> list[dict[str, object]]:
    paths = sorted(path for path in audio_assets.iterdir() if path.is_file())
    if len(paths) != 33 or not any(path.name == "woh_menu" for path in paths):
        raise RuntimeError("expected 33 exact-name sounds including woh_menu")
    result = []
    for path in paths:
        data = path.read_bytes()
        if not data.startswith(b"OggS"):
            raise RuntimeError(f"exact-name external sound is not Ogg: {path}")
        result.append({"name": path.name, "bytes": len(data), "sha256": sha256(data)})
    return result


def build(
    builder: Path,
    loader_vpk: Path,
    apk: Path,
    textures: Path,
    config: Path,
    output: Path,
    title: str,
    title_id: str,
) -> dict[str, object]:
    apk_info = validate_apk(apk)
    texture_info = validate_textures(textures)
    output.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(dir=output.parent) as temporary:
        stage = Path(temporary)
        asset_dir = stage / "livearea"
        asset_dir.mkdir()
        with zipfile.ZipFile(builder) as source:
            required = {BUILDER_STANDALONE, *BUILDER_ASSETS}
            missing = sorted(required - set(source.namelist()))
            if missing:
                raise FileNotFoundError("builder ZIP is missing: " + ", ".join(missing))
            original_eboot = source.read(BUILDER_STANDALONE)
            for member, filename in BUILDER_ASSETS.items():
                (asset_dir / filename).write_bytes(source.read(member))

        patched_eboot = patch_standalone(original_eboot)
        eboot = stage / "eboot.bin"
        eboot.write_bytes(patched_eboot)

        with zipfile.ZipFile(loader_vpk) as source:
            param_sfo = stage / "param.sfo"
            param_sfo.write_bytes(source.read("sce_sys/param.sfo"))

        manifest: dict[str, object] = {
            "format": 1,
            "route": "Android ARMv7 VM runner through patched YoYo Loader standalone",
            "title": title,
            "titleId": title_id,
            "apk": apk_info,
            "externalTextures": texture_info,
            "externalTextureBytes": sum(item["bytes"] for item in texture_info),
            "audioMode": "32 ultra-low-memory PCM WAV streams plus one original compressed OGG",
            "paletteMode": "STANDARD one-bit palette baked into external atlases",
            "loader": {
                "builderSha256": sha256(builder.read_bytes()),
                "sourceStandaloneSha256": sha256(original_eboot),
                "patchedStandaloneSha256": sha256(patched_eboot),
                "patches": [
                    "GetAssetManager JNI method",
                    "OpenURL JNI no-op method",
                    "CallStaticObjectMethod JNI slot with CallStaticByteMethod preserved",
                    "seven-argument Startup ABI in verified executable padding",
                    "SCE MOVW/MOVT relocations retargeted into executable padding",
                    "quiet unknown JNI diagnostics",
                ],
            },
            "requirements": ["kubridge.skprx", "libshacccg.suprx"],
            "input": {
                "keymap": "keys.ini",
                "cross": "left mouse click plus native gamepad Cross",
                "circle": "right mouse click plus native gamepad Circle",
                "rightAnalog": "mouse cursor",
            },
            "testStatus": "candidate; current graphics-good embedded-audio data plus 5.86 MiB flag-matched group requires Vita hardware retest",
        }
        install = f"""WORLD OF HORROR 0.9.84 - standalone Vita candidate

Install this VPK normally with VitaShell.

Required before launch:
  - kubridge.skprx
  - libshacccg.suprx at ur0:data/libshacccg.suprx or
    ur0:data/external/libshacccg.suprx

This package contains the already-tested Android ARMv7 build, the patched
YoYo Loader standalone runtime, and nine PC-externalized atlases. Do not
run YoYo Loader's Optimize APK or texture-externalization commands.

Texture pages 0, 7, and 8 use DXT3 to preserve their fractional-alpha noise,
character-card backing, event-card, and button graphics. The other six pages
remain on the proven DXT1 path. This uses the current graphics-preparation data
without the external-audio rewrite. Its original group loading and SOND flags
remain intact. The 32 embedded WAV entries are 11.025 kHz mono 8-bit PCM; the
one compressed entry remains Ogg. The group is 5.86 MiB instead of 67.2 MiB.
The known-good STANDARD one-bit palette remains baked into the atlases. The
live 63-palette shader experiment is deliberately excluded because its first
hardware build regressed into a YoYo Loader startup crash.

Controls at the title screen:
  - Right stick moves the mouse cursor.
  - Cross generates the left click required by the opening screen.
  - Circle generates a right click.

This is a hardware-test candidate, not a confirmed release. If it crashes,
preserve yyl.log and the newest psp2core dump.
"""
        package_vpk(
            param_sfo,
            eboot,
            apk,
            asset_dir,
            output,
            title,
            title_id,
            config,
            textures,
            {
                "BUILD-MANIFEST.json": (json.dumps(manifest, indent=2) + "\n").encode(),
                "INSTALL.txt": install.encode(),
                "keys.ini": KEYMAP.read_bytes(),
            },
        )

    with zipfile.ZipFile(output) as check:
        corrupt = check.testzip()
        if corrupt:
            raise RuntimeError(f"VPK CRC failure: {corrupt}")
        expected_members = {
            "eboot.bin",
            "game.apk",
            "yyl.cfg",
            "BUILD-MANIFEST.json",
            "INSTALL.txt",
            "keys.ini",
            *(f"assets/{index}.pvr" for index in range(9)),
        }
        missing = sorted(expected_members - set(check.namelist()))
        if missing:
            raise FileNotFoundError("VPK is missing: " + ", ".join(missing))
        if check.read("eboot.bin") != patched_eboot:
            raise RuntimeError("packaged eboot does not match patched standalone")
        if check.read("keys.ini") != KEYMAP.read_bytes():
            raise RuntimeError("packaged input keymap does not match vita/keys.ini")
        if check.getinfo("game.apk").compress_type != zipfile.ZIP_STORED:
            raise RuntimeError("game.apk must be stored without outer VPK compression")
        for index in range(9):
            if check.getinfo(f"assets/{index}.pvr").compress_type != zipfile.ZIP_STORED:
                raise RuntimeError("external PVR files must be stored without compression")

    manifest["vpkBytes"] = output.stat().st_size
    manifest["vpkSha256"] = sha256(output.read_bytes())
    manifest_path = output.with_suffix(output.suffix + ".json")
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--builder",
        type=Path,
        default=ROOT / ".tooling/downloads/yoyoloader-builder-nightly.zip",
    )
    parser.add_argument(
        "--loader-vpk",
        type=Path,
        default=ROOT / ".tooling/downloads/YoYoLoader-Nightly.vpk",
        help="stock VPK supplying the PARAM.SFO template",
    )
    parser.add_argument(
        "--apk",
        type=Path,
        default=ROOT
        / "build/vita-asset-swap-loopcat112-offline-dxt13-nodebug-ultralowmem-audio/game.apk",
    )
    parser.add_argument(
        "--textures",
        type=Path,
        default=ROOT / "build/vita-asset-swap-loopcat112-offline-dxt13-audio-pathfix/textures",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=ROOT
        / "build/vita-asset-swap-loopcat112-offline-dxt13-nodebug-ultralowmem-audio/yyl.cfg",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "build/vita/WorldOfHorror-0.9.84-DXT13-UltraLowMemAudio-Test.vpk",
    )
    parser.add_argument("--title", default="WORLD OF HORROR")
    parser.add_argument("--title-id", default="WOHORROR1")
    args = parser.parse_args()

    manifest = build(
        args.builder.resolve(),
        args.loader_vpk.resolve(),
        args.apk.resolve(),
        args.textures.resolve(),
        args.config.resolve(),
        args.output.resolve(),
        args.title,
        args.title_id,
    )
    print(f"created {args.output.resolve()}")
    print(f"VPK SHA-256 {manifest['vpkSha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
