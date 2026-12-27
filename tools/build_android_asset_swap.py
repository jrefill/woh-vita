#!/usr/bin/env python3
"""Build a complete, signable Android APK using a VM donor and PC data.win."""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
KEEP_DONOR_ASSETS = {"assets/splash.png", "assets/portrait_splash.png"}
CRT_ASPECT_INITIALIZER = (
    b"vec2 aspect = vec2(u_crt_sizes.x/u_crt_sizes.x, "
    b"u_crt_sizes.y/u_crt_sizes.x);"
)
CRT_ASPECT_CONSTANT = b"vec2 aspect = vec2(1.0, 1.0);"
DYNADITHER_FUNCTION = b"int patCalc(float opacity, int xPos, int yPos)"
DYNADITHER_MAIN = b"void main()"
DYNADITHER_UNSAFE_LOOKUP = b"lookup[xPos][yPos]"
DYNADITHER_SAFE_FUNCTION = b"""int patCalc(float opacity, int xPos, int yPos)\r
{\r
    int p = xPos * 4 + yPos;\r
    float t = 6.0;\r
    if (p == 0) t = 1.0; else if (p == 1) t = 12.0;\r
    else if (p == 2) t = 3.0; else if (p == 3) t = 10.0;\r
    else if (p == 4) t = 14.0; else if (p == 5) t = 5.0;\r
    else if (p == 6) t = 16.0; else if (p == 7) t = 7.0;\r
    else if (p == 8) t = 4.0; else if (p == 9) t = 9.0;\r
    else if (p == 10) t = 2.0; else if (p == 11) t = 11.0;\r
    else if (p == 12) t = 15.0; else if (p == 13) t = 8.0;\r
    else if (p == 14) t = 13.0;\r
    if (opacity * 16.0 >= t) return 1;\r
    return 0;\r
}\r
\r
"""


def find_form_chunk(data: bytes | bytearray, wanted: bytes) -> tuple[int, int]:
    """Return the payload offset and size for one top-level FORM chunk."""
    cursor = 8
    while cursor + 8 <= len(data):
        name = bytes(data[cursor : cursor + 4])
        size = struct.unpack_from("<I", data, cursor + 4)[0]
        if name == wanted:
            return cursor + 8, size
        cursor += 8 + size
    raise ValueError(f"PC data.win has no {wanted.decode('ascii')} chunk")


def validate_legacy_extn_layout(data: bytes | bytearray) -> dict[str, int]:
    """Validate the pointer-list EXTN layout expected by the Loop Cat runner."""
    chunk, size = find_form_chunk(data, b"EXTN")
    chunk_end = chunk + size
    extension_count = struct.unpack_from("<I", data, chunk)[0]
    if extension_count != 1:
        raise ValueError(f"expected one extension, found {extension_count}")
    extension = struct.unpack_from("<I", data, chunk + 4)[0]
    if not chunk <= extension <= chunk_end - 20:
        raise ValueError(f"extension record pointer is outside EXTN: 0x{extension:x}")
    file_list = struct.unpack_from("<I", data, extension + 12)[0]
    option_list = struct.unpack_from("<I", data, extension + 16)[0]
    if not chunk <= file_list <= chunk_end - 8:
        raise ValueError(f"file-list pointer is outside EXTN: 0x{file_list:x}")
    if not chunk <= option_list <= chunk_end - 4:
        raise ValueError(f"option-list pointer is outside EXTN: 0x{option_list:x}")
    file_count = struct.unpack_from("<I", data, file_list)[0]
    if file_count != 1:
        raise ValueError(f"expected one extension file, found {file_count}")
    file_record = struct.unpack_from("<I", data, file_list + 4)[0]
    if not chunk <= file_record <= chunk_end - 20:
        raise ValueError(f"file record pointer is outside EXTN: 0x{file_record:x}")
    option_count = struct.unpack_from("<I", data, option_list)[0]
    if option_count != 0:
        raise ValueError(f"expected an empty option list, found {option_count}")
    return {
        "extensionCount": extension_count,
        "extensionRecord": extension,
        "fileList": file_list,
        "fileCount": file_count,
        "fileRecord": file_record,
        "optionList": option_list,
        "optionCount": option_count,
    }


def patch_legacy_extn_layout(data: bytes) -> tuple[bytes, dict[str, int]]:
    """Convert WoH's inline EXTN file count to the older pointer-list layout.

    World of Horror stores ``file_count, first_file_record`` directly in the
    extension record.  Loop Cat expects pointers to a file list and an option
    list.  WoH's EXTN chunk has twelve padding bytes at its tail, enough for
    ``[count, file_pointer]`` and an empty option list without shifting FORM.
    """
    patched = bytearray(data)
    chunk, size = find_form_chunk(patched, b"EXTN")
    chunk_end = chunk + size
    extension_count = struct.unpack_from("<I", patched, chunk)[0]
    if extension_count != 1:
        raise ValueError(f"legacy EXTN patch expects one extension, found {extension_count}")
    extension = struct.unpack_from("<I", patched, chunk + 4)[0]
    if not chunk <= extension <= chunk_end - 20:
        raise ValueError(f"extension record pointer is outside EXTN: 0x{extension:x}")
    file_count = struct.unpack_from("<I", patched, extension + 12)[0]
    file_record = struct.unpack_from("<I", patched, extension + 16)[0]
    if file_count != 1:
        raise ValueError(f"legacy EXTN patch expects one extension file, found {file_count}")
    if not chunk <= file_record <= chunk_end - 20:
        raise ValueError(f"extension file pointer is outside EXTN: 0x{file_record:x}")

    file_list = chunk_end - 12
    option_list = chunk_end - 4
    file_record_end = file_record + 20
    if file_list < file_record_end:
        raise ValueError("EXTN chunk has insufficient padding for legacy pointer lists")
    struct.pack_into("<II", patched, file_list, file_count, file_record)
    struct.pack_into("<I", patched, option_list, 0)
    struct.pack_into("<II", patched, extension + 12, file_list, option_list)
    details = validate_legacy_extn_layout(patched)
    return bytes(patched), details


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def display_path(path: Path) -> str:
    """Use a project-relative path when possible, otherwise a normal absolute path."""
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def is_signature(name: str) -> bool:
    upper = name.upper()
    return upper.startswith("META-INF/") and upper.endswith(
        (".RSA", ".DSA", ".EC", ".SF", ".MF")
    )


def compression(name: str) -> int:
    if name.lower().endswith((".ogg", ".mp3", ".mp4")):
        return zipfile.ZIP_STORED
    return zipfile.ZIP_DEFLATED


def collect_payload(pc_root: Path, game_data: Path | None = None) -> list[tuple[Path, str]]:
    """Map a desktop/export asset tree into an APK asset payload.

    GameMaker exports call the serialized game either ``data.win`` or
    ``game.droid`` depending on which stage produced the directory.  Treat
    both names as the same replacement slot so ``--game-data`` cannot be
    silently ignored for an already-Android-shaped payload tree.
    """
    payload: list[tuple[Path, str]] = []
    for source in sorted(path for path in pc_root.rglob("*") if path.is_file()):
        if source.suffix.lower() in {".exe", ".dll"}:
            continue
        relative = source.relative_to(pc_root).as_posix()
        if relative.lower() in {"data.win", "game.droid"}:
            relative = "game.droid"
            if game_data is not None:
                source = game_data
        payload.append((source, f"assets/{relative}"))
    return payload


def write_member(
    output: zipfile.ZipFile,
    name: str,
    data: bytes,
    date_time: tuple[int, int, int, int, int, int],
    compress_type: int,
    external_attr: int = 0o644 << 16,
) -> None:
    info = zipfile.ZipInfo(name, date_time)
    info.compress_type = compress_type
    info.external_attr = external_attr
    output.writestr(info, data)


def patch_crt_shader(data: bytes) -> tuple[bytes, int]:
    """Remove a GLES-illegal global initializer without changing FORM offsets."""
    count = data.count(CRT_ASPECT_INITIALIZER)
    if count == 0:
        raise ValueError("CRT uniform-dependent aspect initializer was not found")
    replacement = CRT_ASPECT_CONSTANT.ljust(len(CRT_ASPECT_INITIALIZER), b" ")
    return data.replace(CRT_ASPECT_INITIALIZER, replacement), count


def patch_dynadither_shader(data: bytes) -> tuple[bytes, int]:
    """Replace SceShaccCg-unsafe dynamic matrix indexing without moving FORM data."""
    patched = bytearray(data)
    starts: list[int] = []
    cursor = 0
    while True:
        start = patched.find(DYNADITHER_FUNCTION, cursor)
        if start < 0:
            break
        starts.append(start)
        cursor = start + len(DYNADITHER_FUNCTION)
    if not starts:
        raise ValueError("shd_dynadither patCalc function was not found")

    for start in reversed(starts):
        end = patched.find(DYNADITHER_MAIN, start)
        if end < 0:
            raise ValueError("shd_dynadither main function was not found")
        original = bytes(patched[start:end])
        if DYNADITHER_UNSAFE_LOOKUP not in original:
            raise ValueError("shd_dynadither function has an unexpected implementation")
        if len(DYNADITHER_SAFE_FUNCTION) > len(original):
            raise ValueError("bounded shd_dynadither replacement does not fit in place")
        replacement = DYNADITHER_SAFE_FUNCTION.ljust(len(original), b" ")
        patched[start:end] = replacement

    if DYNADITHER_UNSAFE_LOOKUP in patched:
        raise ValueError("an unsafe shd_dynadither matrix lookup remains")
    return bytes(patched), len(starts)


def strip_native_shader_blobs(data: bytes) -> tuple[bytes, int]:
    """Clear Windows shader-blob pointers that an Android runner cannot consume."""
    patched = bytearray(data)
    shader_chunk, _ = find_form_chunk(patched, b"SHDR")

    count = struct.unpack_from("<I", patched, shader_chunk)[0]
    for index in range(count):
        record = struct.unpack_from("<I", patched, shader_chunk + 4 + index * 4)[0]
        struct.pack_into("<II", patched, record + 32, 0, 0)
    return bytes(patched), count


def disable_shader_resources(data: bytes) -> tuple[bytes, int]:
    """Expose an empty SHDR table while retaining the original chunk bytes."""
    patched = bytearray(data)
    shader_chunk, _ = find_form_chunk(patched, b"SHDR")
    count = struct.unpack_from("<I", patched, shader_chunk)[0]
    struct.pack_into("<I", patched, shader_chunk, 0)
    return bytes(patched), count


def patch_manifest_version_code(data: bytes, old: int, new: int) -> bytes:
    """Replace one binary-AXML integer versionCode without decoding the manifest."""
    old_bytes = struct.pack("<I", old)
    matches = data.count(old_bytes)
    if matches != 1:
        raise ValueError(
            f"expected one binary manifest versionCode {old}, found {matches}"
        )
    return data.replace(old_bytes, struct.pack("<I", new), 1)


def build(
    donor: Path,
    pc_root: Path,
    output: Path,
    patch_crt_aspect: bool = False,
    armv7_only: bool = False,
    strip_native_shaders: bool = False,
    disable_shaders: bool = False,
    game_data: Path | None = None,
    runner_apk: Path | None = None,
    version_code_from: int | None = None,
    version_code_to: int | None = None,
    legacy_extn_layout: bool = False,
) -> dict[str, object]:
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = collect_payload(pc_root, game_data)

    with zipfile.ZipFile(donor) as source_apk, zipfile.ZipFile(
        output, "w", allowZip64=True
    ) as target_apk:
        for entry in source_apk.infolist():
            if entry.is_dir() or is_signature(entry.filename):
                continue
            if (
                armv7_only
                and entry.filename.startswith("lib/")
                and not entry.filename.startswith("lib/armeabi-v7a/")
            ):
                continue
            if entry.filename.startswith("assets/") and entry.filename not in KEEP_DONOR_ASSETS:
                continue
            entry_data = source_apk.read(entry)
            if entry.filename == "AndroidManifest.xml" and version_code_to is not None:
                if version_code_from is None:
                    raise ValueError("version_code_from is required with version_code_to")
                entry_data = patch_manifest_version_code(
                    entry_data, version_code_from, version_code_to
                )
            write_member(
                target_apk,
                entry.filename,
                entry_data,
                entry.date_time,
                entry.compress_type,
                entry.external_attr,
            )
        if runner_apk is not None:
            with zipfile.ZipFile(runner_apk) as runner_source:
                for entry in runner_source.infolist():
                    if entry.is_dir() or not entry.filename.startswith("lib/"):
                        continue
                    if armv7_only and not entry.filename.startswith("lib/armeabi-v7a/"):
                        continue
                    write_member(
                        target_apk,
                        entry.filename,
                        runner_source.read(entry),
                        entry.date_time,
                        entry.compress_type,
                        entry.external_attr,
                    )
        crt_initializers_patched = 0
        native_shader_pairs_cleared = 0
        shader_resources_disabled = 0
        legacy_extn_details: dict[str, int] | None = None
        for source, name in payload:
            data = source.read_bytes()
            if name == "assets/game.droid":
                if legacy_extn_layout:
                    data, legacy_extn_details = patch_legacy_extn_layout(data)
                if disable_shaders:
                    data, shader_resources_disabled = disable_shader_resources(data)
                elif strip_native_shaders:
                    data, native_shader_pairs_cleared = strip_native_shader_blobs(data)
                if patch_crt_aspect:
                    data, crt_initializers_patched = patch_crt_shader(data)
            write_member(
                target_apk,
                name,
                data,
                (2022, 6, 1, 0, 0, 0),
                compression(name),
            )

    with zipfile.ZipFile(output) as check:
        corrupt = check.testzip()
        if corrupt:
            raise RuntimeError(f"CRC failure in {output}: {corrupt}")
        required = {"AndroidManifest.xml", "classes.dex", "resources.arsc", "assets/game.droid"}
        missing = required.difference(check.namelist())
        if missing:
            raise RuntimeError(f"Android APK is missing: {', '.join(sorted(missing))}")
        manifest = {
            "donor": display_path(donor),
            "donorSha256": sha256_file(donor),
            "source": display_path(pc_root),
            "apkBytes": output.stat().st_size,
            "apkSha256": sha256_file(output),
            "entries": len(check.infolist()),
            "payloadFiles": len(payload),
        }
        if crt_initializers_patched:
            manifest["crtAspectInitializersPatched"] = crt_initializers_patched
        if armv7_only:
            manifest["abis"] = ["armeabi-v7a"]
        if native_shader_pairs_cleared:
            manifest["nativeShaderPointerPairsCleared"] = native_shader_pairs_cleared
        if shader_resources_disabled:
            manifest["shaderResourcesDisabled"] = shader_resources_disabled
        if legacy_extn_details is not None:
            manifest["legacyExtnLayout"] = legacy_extn_details
        if game_data is not None:
            manifest["gameData"] = display_path(game_data)
            manifest["gameDataSha256"] = sha256_file(game_data)
        if runner_apk is not None:
            manifest["runnerApk"] = display_path(runner_apk)
            manifest["runnerApkSha256"] = sha256_file(runner_apk)
        if version_code_to is not None:
            manifest["versionCode"] = version_code_to
        return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--donor", type=Path, default=ROOT / "asset_swap/StolenMemory.apk")
    parser.add_argument("--source", type=Path, default=ROOT / "asset_swap/woh 0.9.84")
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "build/android-asset-swap/WorldOfHorror-0.9.84-StolenMemory-unsigned.apk",
    )
    parser.add_argument(
        "--patch-crt-aspect",
        action="store_true",
        help="replace the CRT shader's GLES-illegal uniform global initializer",
    )
    parser.add_argument(
        "--armv7-only",
        action="store_true",
        help="remove donor native libraries for every ABI except armeabi-v7a",
    )
    parser.add_argument(
        "--strip-native-shaders",
        action="store_true",
        help="clear Windows-native shader blob pointers but retain GLSL sources",
    )
    parser.add_argument(
        "--disable-shaders",
        action="store_true",
        help="set the GameMaker SHDR resource count to zero",
    )
    parser.add_argument(
        "--legacy-extn-layout",
        action="store_true",
        help="convert EXTN to the pointer-list layout expected by older runners",
    )
    parser.add_argument(
        "--game-data",
        type=Path,
        help="override the source directory's data.win with this serialized game file",
    )
    parser.add_argument(
        "--runner-apk",
        type=Path,
        help="copy native libraries from a separate ABI split APK",
    )
    parser.add_argument("--version-code-from", type=int)
    parser.add_argument("--version-code-to", type=int)
    args = parser.parse_args()
    manifest = build(
        args.donor.resolve(),
        args.source.resolve(),
        args.output.resolve(),
        patch_crt_aspect=args.patch_crt_aspect,
        armv7_only=args.armv7_only,
        strip_native_shaders=args.strip_native_shaders,
        disable_shaders=args.disable_shaders,
        game_data=args.game_data.resolve() if args.game_data else None,
        runner_apk=args.runner_apk.resolve() if args.runner_apk else None,
        version_code_from=args.version_code_from,
        version_code_to=args.version_code_to,
        legacy_extn_layout=args.legacy_extn_layout,
    )
    manifest_path = args.output.resolve().with_suffix(".json")
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
