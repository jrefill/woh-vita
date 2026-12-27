#!/usr/bin/env python3
"""Package a YoYo Loader standalone game VPK on modern Windows."""

from __future__ import annotations

import argparse
import shutil
import struct
import tempfile
import zipfile
from pathlib import Path


ARCHIVE_DATE = (2023, 8, 1, 0, 0, 0)


def write_bytes(
    archive: zipfile.ZipFile,
    archive_name: str,
    data: bytes,
    compress_type: int,
) -> None:
    info = zipfile.ZipInfo(archive_name, ARCHIVE_DATE)
    info.compress_type = compress_type
    info.external_attr = 0o644 << 16
    archive.writestr(
        info,
        data,
        compress_type=compress_type,
        compresslevel=9 if compress_type == zipfile.ZIP_DEFLATED else None,
    )


def write_path(
    archive: zipfile.ZipFile,
    archive_name: str,
    source: Path,
    compress_type: int,
) -> None:
    if compress_type == zipfile.ZIP_DEFLATED:
        write_bytes(archive, archive_name, source.read_bytes(), compress_type)
        return
    info = zipfile.ZipInfo(archive_name, ARCHIVE_DATE)
    info.compress_type = compress_type
    info.external_attr = 0o644 << 16
    with source.open("rb") as reader, archive.open(
        info, "w", force_zip64=True
    ) as writer:
        shutil.copyfileobj(reader, writer, length=1024 * 1024)


def patch_sfo(template: Path, title: str, title_id: str) -> bytes:
    data = bytearray(template.read_bytes())
    magic, _version, keys_offset, values_offset, count = struct.unpack_from(
        "<4sIIII", data
    )
    if magic != b"\0PSF":
        raise ValueError(f"not a PSF file: {template}")

    replacements = {
        "STITLE": title,
        "TITLE": title,
        "TITLE_ID": title_id,
    }
    for index in range(count):
        entry_offset = 20 + index * 16
        key_offset, value_format, _length, max_length, value_offset = struct.unpack_from(
            "<HHIII", data, entry_offset
        )
        key_start = keys_offset + key_offset
        key_end = data.index(0, key_start)
        key = data[key_start:key_end].decode("utf-8")
        if key not in replacements:
            continue
        if value_format != 0x0204:
            raise ValueError(f"unexpected format for {key}: 0x{value_format:04x}")
        encoded = replacements[key].encode("utf-8") + b"\0"
        if len(encoded) > max_length:
            raise ValueError(f"{key} exceeds its {max_length}-byte PSF slot")
        start = values_offset + value_offset
        data[start : start + max_length] = encoded.ljust(max_length, b"\0")
        struct.pack_into("<I", data, entry_offset + 4, len(encoded))
    return bytes(data)


def package_vpk(
    template_sfo: Path,
    eboot: Path,
    apk: Path | None,
    assets: Path,
    output: Path,
    title: str,
    title_id: str,
    config: Path | None = None,
    external_assets: Path | list[Path] | tuple[Path, ...] | None = None,
    extra_files: dict[str, bytes] | None = None,
    extra_stored_files: dict[str, bytes] | None = None,
) -> None:
    if len(title_id) != 9 or not title_id.isalnum() or title_id.upper() != title_id:
        raise ValueError("title ID must be exactly 9 uppercase letters or digits")

    required_assets = {
        "icon0.png": "sce_sys/icon0.png",
        "bg.png": "sce_sys/livearea/contents/bg.png",
        "startup.png": "sce_sys/livearea/contents/startup.png",
        "template.xml": "sce_sys/livearea/contents/template.xml",
    }
    for source_name in required_assets:
        if not (assets / source_name).is_file():
            raise FileNotFoundError(assets / source_name)

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=output.parent, suffix=".vpk", delete=False) as temp:
        temporary_output = Path(temp.name)
    try:
        with zipfile.ZipFile(temporary_output, "w", allowZip64=True) as archive:
            write_bytes(
                archive,
                "sce_sys/param.sfo",
                patch_sfo(template_sfo, title, title_id),
                zipfile.ZIP_DEFLATED,
            )
            write_path(
                archive,
                "eboot.bin",
                eboot,
                zipfile.ZIP_DEFLATED,
            )
            if apk is not None:
                write_path(archive, "game.apk", apk, zipfile.ZIP_STORED)
            if config is not None:
                if not config.is_file():
                    raise FileNotFoundError(config)
                write_path(
                    archive,
                    "yyl.cfg",
                    config,
                    zipfile.ZIP_DEFLATED,
                )
            if external_assets is not None:
                roots = (
                    [external_assets]
                    if isinstance(external_assets, Path)
                    else list(external_assets)
                )
                written_assets: set[str] = set()
                for root in roots:
                    if not root.is_dir():
                        raise NotADirectoryError(root)
                    for source_path in sorted(
                        path for path in root.rglob("*") if path.is_file()
                    ):
                        relative = source_path.relative_to(root).as_posix()
                        archive_name = f"assets/{relative}"
                        if archive_name in written_assets:
                            raise ValueError(f"duplicate external asset: {archive_name}")
                        written_assets.add(archive_name)
                        write_path(
                            archive,
                            archive_name,
                            source_path,
                            zipfile.ZIP_STORED,
                        )
            for archive_name, data in sorted((extra_files or {}).items()):
                write_bytes(
                    archive,
                    archive_name,
                    data,
                    zipfile.ZIP_DEFLATED,
                )
            for archive_name, data in sorted((extra_stored_files or {}).items()):
                write_bytes(
                    archive,
                    archive_name,
                    data,
                    zipfile.ZIP_STORED,
                )
            for source_name, archive_name in required_assets.items():
                write_path(
                    archive,
                    archive_name,
                    assets / source_name,
                    zipfile.ZIP_DEFLATED,
                )
        temporary_output.replace(output)
    except Exception:
        temporary_output.unlink(missing_ok=True)
        raise


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--template-sfo", required=True, type=Path)
    parser.add_argument("--eboot", required=True, type=Path)
    parser.add_argument("--apk", required=True, type=Path)
    parser.add_argument("--assets", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--title", default="WORLD OF HORROR")
    parser.add_argument("--title-id", default="WOHYY0984")
    parser.add_argument(
        "--config",
        type=Path,
        help="optional YoYo Loader standalone yyl.cfg to embed at the VPK root",
    )
    parser.add_argument(
        "--external-assets",
        type=Path,
        help="optional directory to package below app0:assets/",
    )
    args = parser.parse_args()
    package_vpk(
        args.template_sfo.resolve(),
        args.eboot.resolve(),
        args.apk.resolve(),
        args.assets.resolve(),
        args.output.resolve(),
        args.title,
        args.title_id,
        args.config.resolve() if args.config else None,
        args.external_assets.resolve() if args.external_assets else None,
    )
    print(f"created {args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
