#!/usr/bin/env python3
"""Build isolated YoYo Loader asset-swap variants from donor APK runners."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import struct
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RUNNER = "lib/armeabi-v7a/libyoyo.so"
LIBCXX = "lib/armeabi-v7a/libc++_shared.so"
DONOR_SPLASHES = ("assets/splash.png", "assets/portrait_splash.png")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().upper()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def compression(name: str) -> int:
    lowered = name.lower()
    if lowered.endswith((".ogg", ".mp4")):
        return zipfile.ZIP_STORED
    if lowered.endswith(("english.ini", "yugothib.ttf")):
        return zipfile.ZIP_STORED
    return zipfile.ZIP_DEFLATED


def write_member(
    output: zipfile.ZipFile,
    name: str,
    data: bytes,
    date_time: tuple[int, int, int, int, int, int],
    external_attr: int = 0o644 << 16,
) -> None:
    info = zipfile.ZipInfo(name, date_time)
    info.compress_type = compression(name)
    info.external_attr = external_attr
    output.writestr(info, data)


def extract_payload(source_apk: Path, payload: Path) -> dict[str, dict[str, object]]:
    payload.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, dict[str, object]] = {}
    with zipfile.ZipFile(source_apk) as source:
        entries = {
            entry.filename: entry
            for entry in source.infolist()
            if entry.filename.startswith("assets/") and not entry.is_dir()
        }
        for name, entry in sorted(entries.items()):
            if name in DONOR_SPLASHES:
                continue
            relative = Path(name.removeprefix("assets/"))
            target = payload / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            data = source.read(entry)
            target.write_bytes(data)
            manifest[relative.as_posix()] = {
                "bytes": len(data),
                "sha256": sha256_bytes(data),
            }
    for required in ("game.droid", "audiogroup1.dat", "options.ini"):
        if required not in manifest:
            raise FileNotFoundError(f"source APK is missing assets/{required}")
    return manifest


def strip_native_shader_blobs(data: bytes) -> tuple[bytes, int]:
    """Clear Windows shader-blob pointers that an Android runner cannot consume."""
    patched = bytearray(data)
    cursor = 8
    shader_chunk = None
    while cursor + 8 <= len(patched):
        name = bytes(patched[cursor : cursor + 4])
        size = struct.unpack_from("<I", patched, cursor + 4)[0]
        if name == b"SHDR":
            shader_chunk = cursor + 8
            break
        cursor += 8 + size
    if shader_chunk is None:
        raise ValueError("PC data.win has no SHDR chunk")
    count = struct.unpack_from("<I", patched, shader_chunk)[0]
    for index in range(count):
        record = struct.unpack_from("<I", patched, shader_chunk + 4 + index * 4)[0]
        struct.pack_into("<II", patched, record + 32, 0, 0)
    return bytes(patched), count


def disable_shader_resources(data: bytes) -> tuple[bytes, int]:
    """Expose an empty SHDR resource table while retaining the original bytes."""
    patched = bytearray(data)
    cursor = 8
    while cursor + 8 <= len(patched):
        name = bytes(patched[cursor : cursor + 4])
        size = struct.unpack_from("<I", patched, cursor + 4)[0]
        if name == b"SHDR":
            shader_chunk = cursor + 8
            count = struct.unpack_from("<I", patched, shader_chunk)[0]
            struct.pack_into("<I", patched, shader_chunk, 0)
            return bytes(patched), count
        cursor += 8 + size
    raise ValueError("PC data.win has no SHDR chunk")


def extract_pc_payload(
    source_root: Path,
    payload: Path,
    strip_native_shaders: bool = False,
    disable_shaders: bool = False,
) -> dict[str, dict[str, object]]:
    """Prepare a PC VM build for an Android runner asset swap."""
    payload.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, dict[str, object]] = {}
    for source_path in sorted(path for path in source_root.rglob("*") if path.is_file()):
        if source_path.suffix.lower() in {".exe", ".dll"}:
            continue
        relative = source_path.relative_to(source_root)
        if relative.as_posix().lower() == "data.win":
            relative = Path("game.droid")
        target = payload / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shader_count = 0
        disabled_shader_count = 0
        if relative.as_posix() == "game.droid" and disable_shaders:
            patched, disabled_shader_count = disable_shader_resources(
                source_path.read_bytes()
            )
            target.write_bytes(patched)
        elif relative.as_posix() == "game.droid" and strip_native_shaders:
            patched, shader_count = strip_native_shader_blobs(source_path.read_bytes())
            target.write_bytes(patched)
        else:
            shutil.copy2(source_path, target)
        manifest[relative.as_posix()] = {
            "source": source_path.relative_to(ROOT).as_posix(),
            "bytes": target.stat().st_size,
            "sha256": sha256_file(target),
        }
        if shader_count:
            manifest[relative.as_posix()]["nativeShaderPointerPairsCleared"] = shader_count
        if disabled_shader_count:
            manifest[relative.as_posix()]["shaderResourcesDisabled"] = disabled_shader_count
    for required in ("game.droid", "audiogroup1.dat", "options.ini"):
        if required not in manifest:
            raise FileNotFoundError(f"PC build is missing {required}: {source_root}")
    return manifest


def build_swap(
    donor: Path,
    payload: Path,
    output: Path,
    include_libcxx: bool = True,
) -> dict[str, object]:
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(donor) as source:
        entries = {entry.filename: entry for entry in source.infolist()}
        if RUNNER not in entries:
            raise FileNotFoundError(f"donor is missing {RUNNER}: {donor}")
        donor_members = [RUNNER]
        if include_libcxx and LIBCXX in entries:
            donor_members.append(LIBCXX)
        donor_members.extend(name for name in DONOR_SPLASHES if name in entries)

        with zipfile.ZipFile(output, "w", allowZip64=True) as target:
            for name in donor_members:
                entry = entries[name]
                write_member(
                    target,
                    name,
                    source.read(entry),
                    entry.date_time,
                    entry.external_attr,
                )
            for source_path in sorted(path for path in payload.rglob("*") if path.is_file()):
                relative = source_path.relative_to(payload).as_posix()
                write_member(
                    target,
                    f"assets/{relative}",
                    source_path.read_bytes(),
                    (2023, 8, 1, 0, 0, 0),
                )

    with zipfile.ZipFile(output) as check:
        corrupt = check.testzip()
        if corrupt:
            raise RuntimeError(f"CRC failure in {output}: {corrupt}")
        runner = check.read(RUNNER)
        if runner[:5] != b"\x7fELF\x01" or int.from_bytes(runner[18:20], "little") != 40:
            raise RuntimeError(f"donor runner is not a 32-bit ARM ELF: {donor}")
        return {
            "donor": str(donor.relative_to(ROOT)).replace("\\", "/"),
            "donorSha256": sha256_file(donor),
            "runnerBytes": len(runner),
            "runnerSha256": sha256_bytes(runner),
            "apkBytes": output.stat().st_size,
            "apkSha256": sha256_file(output),
            "entries": len(check.infolist()),
            "optimizedForYoYoLoader": True,
            "bundledLibcxx": include_libcxx and LIBCXX in entries,
        }


def build_bundle(
    apk: Path,
    config: bytes,
    target_name: str,
    output: Path,
    variant: str,
    externalize: bool = True,
) -> dict[str, object]:
    target = f"data/gms/{target_name}"
    install = f"""WORLD OF HORROR - Vita asset-swap test ({variant})

Extract this ZIP at ux0:/ so the test build lands under:
  ux0:{target}/

This is independent from the existing WorldOfHorror build. YoYo Loader's
ordinary compression/file-selection optimization has already been applied.

{("For the first run, use YoYo Loader's Triangle menu to externalize assets with compressed textures." if externalize else "Do not run asset externalization for this diagnostic build; launch it directly.")}
Keep the included yyl.cfg beside game.apk.

APK SHA-256: {sha256_file(apk)}
"""
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", allowZip64=True) as bundle:
        info = zipfile.ZipInfo(f"{target}/game.apk", (2023, 8, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_STORED
        info.external_attr = 0o644 << 16
        with apk.open("rb") as source, bundle.open(info, "w", force_zip64=True) as dest:
            shutil.copyfileobj(source, dest, length=1024 * 1024)
        write_member(bundle, f"{target}/yyl.cfg", config, (2023, 8, 1, 0, 0, 0))
        write_member(bundle, "INSTALL.txt", install.encode("utf-8"), (2023, 8, 1, 0, 0, 0))
    return {
        "target": f"ux0:{target}/game.apk",
        "bundleBytes": output.stat().st_size,
        "bundleSha256": sha256_file(output),
    }


def config(force_gles1: bool) -> bytes:
    return (
        f"forceGLES1={int(force_gles1)}\n"
        "forceBilinear=0\n"
        "platTarget=1\n"
        "debugShaders=0\n"
        "debugMode=1\n"
        "noSplash=1\n"
        "maximizeMem=1\n"
        "maximizeNewlib=1\n"
        "netSupport=0\n"
        "squeezeMem=1\n"
        "disableAudio=0\n"
        "uncachedMem=1\n"
        "doubleBuffering=1\n"
    ).encode("ascii")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--source-apk",
        type=Path,
        default=ROOT / "build/android/WorldOfHorrorVita-restored-assets-streamed-menu-debug.apk",
    )
    parser.add_argument(
        "--stolen-memory",
        type=Path,
        default=ROOT / "asset_swap/StolenMemory.apk",
    )
    parser.add_argument(
        "--peace-death-2",
        type=Path,
        default=ROOT / "asset_swap/com.azamatika.peacedeathtwo_1.0.10.apk",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "build/vita-asset-swap",
    )
    parser.add_argument(
        "--woh-0984",
        type=Path,
        default=ROOT / "asset_swap/woh 0.9.84",
    )
    args = parser.parse_args()

    source_apk = args.source_apk.resolve()
    output = args.output.resolve()
    payload = output / "payload"
    payload_manifest = extract_payload(source_apk, payload)
    payload_0984 = output / "payload-0.9.84"
    payload_0984_manifest = extract_pc_payload(args.woh_0984.resolve(), payload_0984)
    payload_0984_no_native_shaders = output / "payload-0.9.84-no-native-shaders"
    payload_0984_no_native_shaders_manifest = extract_pc_payload(
        args.woh_0984.resolve(),
        payload_0984_no_native_shaders,
        strip_native_shaders=True,
    )
    payload_0984_no_shaders = output / "payload-0.9.84-no-shaders"
    payload_0984_no_shaders_manifest = extract_pc_payload(
        args.woh_0984.resolve(), payload_0984_no_shaders, disable_shaders=True
    )

    variants = (
        (
            "StolenMemory",
            args.stolen_memory.resolve(),
            True,
            "WorldOfHorrorAssetSwapStolen",
            True,
            True,
        ),
        (
            "StolenMemoryNoLibc",
            args.stolen_memory.resolve(),
            True,
            "WorldOfHorrorAssetSwapStolenNoLibc",
            False,
            False,
        ),
        (
            "PeaceDeath2",
            args.peace_death_2.resolve(),
            False,
            "WorldOfHorrorAssetSwapPeaceDeath2",
            True,
            True,
        ),
    )
    manifest: dict[str, object] = {
        "format": 1,
        "sourceApk": str(source_apk.relative_to(ROOT)).replace("\\", "/"),
        "sourceApkSha256": sha256_file(source_apk),
        "payload": payload_manifest,
        "woh0984Source": str(args.woh_0984.resolve().relative_to(ROOT)).replace("\\", "/"),
        "woh0984Payload": payload_0984_manifest,
        "woh0984NoNativeShadersPayload": payload_0984_no_native_shaders_manifest,
        "woh0984NoShadersPayload": payload_0984_no_shaders_manifest,
        "variants": {},
    }
    for (
        variant,
        donor,
        force_gles1,
        target_name,
        include_libcxx,
        externalize,
    ) in variants:
        folder = output / variant
        apk = folder / "game.apk"
        bundle = output / f"WorldOfHorror-Vita-AssetSwap-{variant}.zip"
        variant_manifest = build_swap(
            donor, payload, apk, include_libcxx=include_libcxx
        )
        variant_manifest["forceGLES1"] = force_gles1
        variant_manifest["externalizeBeforeBoot"] = externalize
        variant_manifest["bundle"] = build_bundle(
            apk,
            config(force_gles1),
            target_name,
            bundle,
            variant,
            externalize=externalize,
        )
        manifest["variants"][variant] = variant_manifest
        (folder / "yyl.cfg").write_bytes(config(force_gles1))

    variant = "WorldOfHorror0984-StolenMemoryNoLibc"
    folder = output / variant
    apk = folder / "game.apk"
    bundle = output / f"WorldOfHorror-Vita-AssetSwap-{variant}.zip"
    variant_manifest = build_swap(
        args.stolen_memory.resolve(), payload_0984, apk, include_libcxx=False
    )
    variant_manifest["forceGLES1"] = True
    variant_manifest["externalizeBeforeBoot"] = True
    variant_manifest["gameVersion"] = "0.9.84"
    variant_manifest["bundle"] = build_bundle(
        apk,
        config(True),
        "WorldOfHorror0984AssetSwap",
        bundle,
        variant,
        externalize=True,
    )
    manifest["variants"][variant] = variant_manifest
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "yyl.cfg").write_bytes(config(True))

    variant = "WorldOfHorror0984-PeaceDeath2-NoShaders"
    folder = output / variant
    apk = folder / "game.apk"
    bundle = output / f"WorldOfHorror-Vita-AssetSwap-{variant}.zip"
    variant_manifest = build_swap(
        args.peace_death_2.resolve(), payload_0984_no_shaders, apk, include_libcxx=True
    )
    variant_manifest["forceGLES1"] = True
    variant_manifest["externalizeBeforeBoot"] = True
    variant_manifest["gameVersion"] = "0.9.84"
    variant_manifest["shaderResourcesDisabled"] = 5
    variant_manifest["bundle"] = build_bundle(
        apk,
        config(True),
        "WorldOfHorror0984PeaceDeath2NoShaders",
        bundle,
        variant,
        externalize=True,
    )
    manifest["variants"][variant] = variant_manifest
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "yyl.cfg").write_bytes(config(True))

    variant = "WorldOfHorror0984-PeaceDeath2-NoNativeShaders"
    folder = output / variant
    apk = folder / "game.apk"
    bundle = output / f"WorldOfHorror-Vita-AssetSwap-{variant}.zip"
    variant_manifest = build_swap(
        args.peace_death_2.resolve(),
        payload_0984_no_native_shaders,
        apk,
        include_libcxx=True,
    )
    variant_manifest["forceGLES1"] = True
    variant_manifest["externalizeBeforeBoot"] = True
    variant_manifest["gameVersion"] = "0.9.84"
    variant_manifest["nativeShaderPointerPairsCleared"] = 5
    variant_manifest["bundle"] = build_bundle(
        apk,
        config(True),
        "WorldOfHorror0984PeaceDeath2NoNativeShaders",
        bundle,
        variant,
        externalize=True,
    )
    manifest["variants"][variant] = variant_manifest
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "yyl.cfg").write_bytes(config(True))

    variant = "WorldOfHorror0984-PeaceDeath2"
    folder = output / variant
    apk = folder / "game.apk"
    bundle = output / f"WorldOfHorror-Vita-AssetSwap-{variant}.zip"
    variant_manifest = build_swap(
        args.peace_death_2.resolve(), payload_0984, apk, include_libcxx=True
    )
    variant_manifest["forceGLES1"] = True
    variant_manifest["externalizeBeforeBoot"] = True
    variant_manifest["gameVersion"] = "0.9.84"
    variant_manifest["bundle"] = build_bundle(
        apk,
        config(True),
        "WorldOfHorror0984PeaceDeath2",
        bundle,
        variant,
        externalize=True,
    )
    manifest["variants"][variant] = variant_manifest
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "yyl.cfg").write_bytes(config(True))

    manifest_path = output / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (output / "README.md").write_text(
        "# World of Horror Vita asset-swap builds\n\n"
        "These builds are independent from the existing Android, YoYo Loader, and VPK artifacts.\n\n"
        "## Recommended test order\n\n"
        "1. Install `WorldOfHorror-Vita-AssetSwap-WorldOfHorror0984-PeaceDeath2-NoShaders.zip`. "
        "In YoYo Loader's Triangle menu, choose asset externalization with compressed textures before launching it.\n"
        "2. Preserve `yyl.log` and any Vita crash dump from the run. Each 0.9.84 build uses its own game folder, "
        "so they can coexist on the Vita.\n\n"
        "The APKs are already stripped and recompressed using YoYo Loader's ordinary APK optimization policy. "
        "The externalization step is still required because it creates the Vita-side texture files.\n\n"
        "Exact input, payload, runner, APK, and bundle hashes are recorded in `manifest.json`.\n",
        encoding="utf-8",
    )
    print(f"created asset-swap build at {output}")
    for variant, details in manifest["variants"].items():
        print(f"{variant}: {details['apkBytes']} bytes, SHA-256 {details['apkSha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
