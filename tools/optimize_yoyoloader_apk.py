#!/usr/bin/env python3
"""Apply YoYo Loader Vita's APK file-selection/compression policy offline."""

from __future__ import annotations

import argparse
import shutil
import zipfile
from pathlib import Path


def keep(name: str) -> bool:
    return (
        (("assets/" in name or "res/raw" in name) and not name.endswith("/"))
        or name == "lib/armeabi-v7a/libyoyo.so"
        or name == "lib/armeabi-v7a/libc++_shared.so"
    )


def compression(name: str) -> int:
    if ".ogg" in name or ".mp4" in name:
        return zipfile.ZIP_STORED
    # GameMaker loads non-default audio groups through AssetManager file
    # descriptors and seeks within the group container. Deflated ZIP members
    # cannot provide that interface, leaving music silent while core SFX work.
    if name.startswith("assets/audiogroup") and name.endswith(".dat"):
        return zipfile.ZIP_STORED
    if "english.ini" in name or "yugothib.ttf" in name:
        return zipfile.ZIP_STORED
    return zipfile.ZIP_DEFLATED


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    args.output.parent.mkdir(parents=True, exist_ok=True)
    kept = 0
    with zipfile.ZipFile(args.source) as source:
        with zipfile.ZipFile(args.output, "w", allowZip64=True) as output:
            for original in source.infolist():
                if not keep(original.filename):
                    continue
                info = zipfile.ZipInfo(original.filename, original.date_time)
                info.compress_type = compression(original.filename)
                info.external_attr = original.external_attr
                with source.open(original) as reader, output.open(
                    info, "w", force_zip64=True
                ) as writer:
                    shutil.copyfileobj(reader, writer, length=1024 * 1024)
                kept += 1
    print(
        f"optimized {args.source.resolve()} -> {args.output.resolve()} "
        f"({kept} entries)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
