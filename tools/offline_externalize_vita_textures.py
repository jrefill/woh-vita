#!/usr/bin/env python3
"""Externalize modern GameMaker texture pages for YoYo Loader on Vita.

UndertaleModTool performs the data-file rewrite so version-specific TXTR pointer
layouts remain valid. Pillow's BCn encoder produces the DXT5 payload stored in
the PVR v3 wrapper consumed by YoYo Loader.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import tempfile
import zipfile
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageChops

from build_android_asset_swap import (
    patch_crt_shader,
    patch_dynadither_shader,
    patch_legacy_extn_layout,
)


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_UTMT = ROOT / ".tooling/undertale-mod-cli-0.9.2.0/UndertaleModCli.exe"
DEFAULT_SCRIPT = ROOT / "tools/utmt_externalize_vita_textures.csx"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def marker_png(index: int) -> bytes:
    if not 0 <= index <= 0xFFFFFF:
        raise ValueError(f"texture index {index} does not fit YoYo Loader's marker")
    image = Image.new("RGBA", (2, 1))
    image.putdata(
        [
            (0xDE, 0xAD, 0xBE, 0xFF),
            (index & 0xFF, (index >> 8) & 0xFF, (index >> 16) & 0xFF, 0xFF),
        ]
    )
    output = BytesIO()
    image.save(output, format="PNG", optimize=False)
    return output.getvalue()


STANDARD_PALETTE_REPLACEMENTS = (
    ((0xFF, 0x40, 0xFF), (0xFF, 0xFF, 0xFF, 0xFF)),
    ((0xC0, 0x00, 0xC0), (0xFF, 0xFF, 0xFF, 0xFF)),
    ((0x40, 0xFF, 0xFF), (0xEC, 0xA7, 0xAE, 0xFF)),
)


def bake_standard_palette(image: Image.Image) -> tuple[Image.Image, int]:
    """Replace WoH's opaque palette keys before lossy BC3 compression."""
    rgba = image.convert("RGBA")
    rgb = rgba.convert("RGB")
    changed = 0
    for source, target in STANDARD_PALETTE_REPLACEMENTS:
        difference = ImageChops.difference(rgb, Image.new("RGB", rgb.size, source))
        red, green, blue = difference.split()
        any_difference = ImageChops.lighter(ImageChops.lighter(red, green), blue)
        mask = any_difference.point(lambda value: 255 if value == 0 else 0)
        changed += mask.histogram()[255]
        rgba.paste(target, mask=mask)
    return rgba, changed


# White, black and these two greys are the four levels a BC1 block can hold exactly.
GREY_KEYS = (((0xFF, 0x40, 0xFF), 0xAA), ((0xC0, 0x00, 0xC0), 0x55))
GREY_TOLERANCE = 6  # the palette shader accepts 7


def key_mask(rgb: Image.Image, color: tuple[int, int, int], tolerance: int = 0) -> Image.Image:
    red, green, blue = ImageChops.difference(rgb, Image.new("RGB", rgb.size, color)).split()
    largest = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    return largest.point(lambda value: 255 if value <= tolerance else 0)


def bake_palette_keys(image: Image.Image, pixel_format: str) -> tuple[Image.Image, int]:
    """Bake the palette keys so the two greys stay recognisable after compression.

    A grey that a block cannot hold becomes white, which is what the one-bit option
    shows for both greys anyway.
    """
    rgb = image.convert("RGB")
    masks = [(key_mask(rgb, source), level) for source, level in GREY_KEYS]
    baked, changed = bake_standard_palette(image)
    for mask, level in masks:
        baked.paste((level, level, level, 255), mask=mask)
    for _ in range(3):
        encoded = BytesIO()
        baked.save(encoded, format="DDS", pixel_format=pixel_format)
        encoded.seek(0)
        green = Image.open(encoded).convert("RGB").getchannel("G")
        lost = 0
        for index, (mask, level) in enumerate(masks):
            wrong = green.point(
                lambda value, level=level: 255 if abs(value - level) > GREY_TOLERANCE else 0
            )
            wrong = ImageChops.darker(wrong, mask)
            count = wrong.histogram()[255]
            if count:
                lost += count
                baked.paste((255, 255, 255, 255), mask=wrong)
                masks[index] = (ImageChops.subtract(mask, wrong), level)
        if not lost:
            break
    return baked, changed


def dds_payload(
    image_path: Path,
    pixel_format: str = "DXT5",
    bake_palette: bool = False,
    bake_keys: bool = False,
) -> tuple[int, int, bytes, int]:
    with Image.open(image_path) as source:
        if bake_keys:
            image, changed = bake_palette_keys(source, pixel_format)
        elif bake_palette:
            image, changed = bake_standard_palette(source)
        else:
            image = source.convert("RGBA")
            changed = 0
        width, height = image.size
        encoded = BytesIO()
        image.save(encoded, format="DDS", pixel_format=pixel_format)
    dds = encoded.getvalue()
    if dds[:4] != b"DDS ":
        raise RuntimeError(f"Pillow did not create a DDS stream for {image_path}")
    payload = dds[128:]
    block_bytes = 8 if pixel_format == "DXT1" else 16
    expected = ((width + 3) // 4) * ((height + 3) // 4) * block_bytes
    if len(payload) != expected:
        raise RuntimeError(
            f"unexpected DXT5 size for {image_path}: {len(payload)} != {expected}"
        )
    return width, height, payload, changed


def write_pvr(
    path: Path, width: int, height: int, payload: bytes, pixel_format: int = 0x0B
) -> None:
    # PVR v3, DXT5/BC3, one surface/face/mipmap. Pillow emits ordinary linear
    # BC3 blocks, so the metadata size must remain zero: YoYo Loader then uses
    # glCompressedTexImage2D and lets vitaGL perform the platform swizzle. Its
    # four-byte metadata path is reserved for BC3 already swizzled on a Vita.
    header = struct.pack(
        "<IIQIIIIIIIII",
        0x03525650,
        0,
        pixel_format,
        0,
        0,
        height,
        width,
        1,
        1,
        1,
        1,
        0,
    )
    path.write_bytes(header + payload)


def require_empty(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    if any(directory.iterdir()):
        raise FileExistsError(f"output texture directory is not empty: {directory}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    source_group = parser.add_mutually_exclusive_group(required=True)
    source_group.add_argument("--input", type=Path, help="source game.droid")
    source_group.add_argument("--apk", type=Path, help="APK containing assets/game.droid")
    parser.add_argument("--output", required=True, type=Path, help="patched game.droid")
    parser.add_argument(
        "--textures", required=True, type=Path, help="empty directory for numbered PVR files"
    )
    parser.add_argument("--utmt", type=Path, default=DEFAULT_UTMT)
    parser.add_argument("--script", type=Path, default=DEFAULT_SCRIPT)
    parser.add_argument(
        "--prepare-script",
        action="append",
        type=Path,
        default=[],
        help="additional UndertaleModTool script to run before externalization",
    )
    parser.add_argument("--legacy-extn-layout", action="store_true")
    parser.add_argument("--patch-crt-aspect", action="store_true")
    parser.add_argument("--patch-dynadither", action="store_true")
    parser.add_argument(
        "--bake-standard-palette",
        action="store_true",
        help="replace WoH palette-key pixels with STANDARD one-bit colors",
    )
    parser.add_argument(
        "--bake-palette-keys",
        action="store_true",
        help="like --bake-standard-palette, but keep the two-bit greys as AA and 55",
    )
    parser.add_argument(
        "--dxt1-page",
        action="append",
        type=int,
        default=[],
        help="texture-page index to encode as DXT1/PVR instead of DXT5/PVR",
    )
    parser.add_argument(
        "--dxt3-page",
        action="append",
        type=int,
        default=[],
        help="texture-page index to encode as DXT3/PVR instead of DXT5/PVR",
    )
    parser.add_argument("--manifest", type=Path)
    args = parser.parse_args(argv)

    source_container = (args.input or args.apk).resolve()
    output = args.output.resolve()
    textures = args.textures.resolve()
    utmt = args.utmt.resolve()
    script = args.script.resolve()
    prepare_scripts = [path.resolve() for path in args.prepare_script]
    if (
        not source_container.is_file()
        or not utmt.is_file()
        or not script.is_file()
        or any(not path.is_file() for path in prepare_scripts)
    ):
        raise FileNotFoundError("input data, UndertaleModCli, or CSX script is missing")
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        raise FileExistsError(f"refusing to overwrite {output}")
    require_empty(textures)

    with tempfile.TemporaryDirectory(
        prefix="woh-vita-textures-", dir=output.parent
    ) as temporary:
        temp = Path(temporary)
        if args.apk:
            source = temp / "game.droid"
            with zipfile.ZipFile(source_container) as apk:
                with apk.open("assets/game.droid") as reader, source.open("wb") as writer:
                    shutil.copyfileobj(reader, writer, length=1024 * 1024)
        else:
            source = source_container
        source_data_sha256 = sha256(source)
        exports = temp / "exports"
        markers = temp / "markers"
        exports.mkdir()
        markers.mkdir()
        # The current build has only a handful of pages; generating all marker
        # IDs keeps the CSX independent of data-file internals.
        for index in range(256):
            (markers / f"{index}.png").write_bytes(marker_png(index))

        environment = os.environ.copy()
        environment["WOH_VITA_TEXTURE_EXPORT"] = str(exports)
        environment["WOH_VITA_TEXTURE_MARKERS"] = str(markers)
        scripts = [str(path) for path in prepare_scripts] + [str(script)]
        script_arguments = []
        for script_path in scripts:
            script_arguments.extend(("--scripts", script_path))
        subprocess.run(
            [str(utmt), "load", str(source), *script_arguments, "--output", str(output)],
            check=True,
            cwd=ROOT,
            stdin=subprocess.DEVNULL,  # it waits forever on an open, silent input
            env=environment,
        )
        post_patches = {}
        if args.legacy_extn_layout:
            patched, details = patch_legacy_extn_layout(output.read_bytes())
            output.write_bytes(patched)
            post_patches["legacyExtnLayout"] = details
        if args.patch_crt_aspect:
            patched, count = patch_crt_shader(output.read_bytes())
            output.write_bytes(patched)
            post_patches["crtAspectInitializersPatched"] = count
        if args.patch_dynadither:
            patched, count = patch_dynadither_shader(output.read_bytes())
            output.write_bytes(patched)
            post_patches["dynaditherShaderStagesPatched"] = count

        exported = sorted(exports.glob("*.png"), key=lambda path: int(path.stem))
        if not exported:
            raise RuntimeError("UndertaleModTool exported no texture pages")
        records = []
        for expected_index, image_path in enumerate(exported):
            index = int(image_path.stem)
            if index != expected_index:
                raise RuntimeError("exported texture indices are not contiguous")
            use_dxt1 = index in args.dxt1_page
            use_dxt3 = index in args.dxt3_page
            if use_dxt1 and use_dxt3:
                raise ValueError(f"texture page {index} cannot be both DXT1 and DXT3")
            dds_format = "DXT1" if use_dxt1 else ("DXT3" if use_dxt3 else "DXT5")
            pvr_format = 0x07 if use_dxt1 else (0x09 if use_dxt3 else 0x0B)
            width, height, payload, palette_pixels = dds_payload(
                image_path,
                pixel_format=dds_format,
                bake_palette=args.bake_standard_palette,
                bake_keys=args.bake_palette_keys,
            )
            target = textures / f"{index}.pvr"
            write_pvr(target, width, height, payload, pvr_format)
            records.append(
                {
                    "index": index,
                    "width": width,
                    "height": height,
                    "format": (
                        "DXT1/BC1 in PVR v3"
                        if use_dxt1
                        else ("DXT3/BC2 in PVR v3" if use_dxt3 else "DXT5/BC3 in PVR v3")
                    ),
                    "bytes": target.stat().st_size,
                    "sha256": sha256(target),
                    "standardPalettePixels": palette_pixels,
                }
            )

    manifest = {
        "format": 1,
        "source": str(source_container),
        "sourceKind": "APK assets/game.droid" if args.apk else "game.droid",
        "sourceDataSha256": source_data_sha256,
        "patchedData": str(output),
        "patchedDataBytes": output.stat().st_size,
        "patchedDataSha256": sha256(output),
        "textureCount": len(records),
        "textureBytes": sum(row["bytes"] for row in records),
        "standardPaletteBaked": args.bake_standard_palette,
        "paletteKeysBaked": args.bake_palette_keys,
        "standardPalettePixels": sum(
            row["standardPalettePixels"] for row in records
        ),
        "prepareScripts": [str(path) for path in prepare_scripts],
        "postPatches": post_patches,
        "textures": records,
    }
    manifest_path = (args.manifest or textures / "manifest.json").resolve()
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(
        f"externalized {len(records)} textures; patched data is {output.stat().st_size} bytes; "
        f"PVR payload is {manifest['textureBytes']} bytes"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
