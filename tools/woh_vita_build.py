"""PS Vita outputs for the World of Horror patcher.

One VPK:     the game APK and the ten texture atlases sit inside the VPK.
VPK + data:  the VPK holds only the patched YoYo Loader; it reads the game from
             ux0:data/woh, so a game change does not need a reinstall.
Data only:   just the folder for ux0:data/, for a small VPK that is already installed.

Both use the D34 recipe (palette keys baked into the atlases, DXT3 pages 0, 7 and 8). Music and
other long sounds are OGG files that the game streams from its APK.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import struct
import subprocess
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import offline_externalize_vita_textures
from build_android_asset_swap import build
from build_android_vita_vpk import (
    BUILDER_ASSETS,
    BUILDER_STANDALONE,
    EXPECTED_RUNNER_SHA256,
    GAME_DATA,
    RUNNER,
    validate_textures,
)
from build_vita_loopcat_test import optimize, yyl_config
from package_standalone_vpk import package_vpk
from patch_yoyoloader_standalone import (
    EXTERNAL_APK_NAME,
    EXTERNAL_DATA_DIR,
    make_safe,
    patch_standalone,
)


TITLE_ID = "WOHYY0984"
DXT3_PAGES = (0, 7, 8)
PAGE_COUNT = 10  # the game's nine, then the redrawn fonts


@dataclass(frozen=True)
class VitaResources:
    utmt: Path
    prepare_script: Path
    audio_script: Path
    font_script: Path
    texture_script: Path
    builder: Path
    loader_vpk: Path
    keymap: Path
    ffmpeg: Path
    bubble: Path  # folder with icon0.png, bg.png and startup.png
    trophies: Path  # folder with TROPHY.TRP and trophies.txt, made by tools/make_trophies.py


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest().upper()


def data_folder(vpk: Path) -> Path:
    """Folder written beside a VPK in VPK + data mode."""
    return vpk.with_name(vpk.stem + "-data") / EXTERNAL_DATA_DIR.rpartition("/")[2]


def write_data(folder: Path, apk: Path, textures: Path, install: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(apk, folder / EXTERNAL_APK_NAME)
    for path in textures.glob("*.pvr"):
        shutil.copyfile(path, folder / path.name)
    (folder.parent / "INSTALL.txt").write_text(install, encoding="utf-8")
    print(f"Created {folder}", flush=True)


def prepare_data(
    resources: VitaResources, game_root: Path, data_file: Path, work: Path
) -> tuple[Path, Path]:
    droid, textures = work / "game-externalized.droid", work / "textures"
    arguments = [
        "--input", str(data_file), "--output", str(droid), "--textures", str(textures),
        "--utmt", str(resources.utmt), "--script", str(resources.texture_script),
        "--prepare-script", str(resources.prepare_script),
        "--prepare-script", str(resources.audio_script),
        "--prepare-script", str(resources.font_script),
        "--legacy-extn-layout", "--patch-crt-aspect", "--patch-dynadither",
        "--bake-palette-keys", "--manifest", str(work / "texture-manifest.json"),
    ]
    for page in range(PAGE_COUNT):
        arguments += ["--dxt3-page" if page in DXT3_PAGES else "--dxt1-page", str(page)]
    # Read by the audio script, which UndertaleModTool runs as a child process.
    os.environ["WOH_VITA_AUDIO_GROUP"] = str(game_root / "audiogroup1.dat")
    os.environ["WOH_VITA_AUDIO_EXPORT"] = str(work / "audio-wav")
    offline_externalize_vita_textures.main(arguments)
    return droid, textures


def convert_audio(ffmpeg: Path, wav_folder: Path) -> list[Path]:
    """Turn the exported long sounds into OGG files beside them."""
    def convert(wav: Path) -> None:
        subprocess.run(
            [str(ffmpeg), "-v", "error", "-nostdin", "-y", "-i", str(wav),
             "-map_metadata", "-1", "-c:a", "libvorbis", "-q:a", "4",
             str(wav.with_suffix(".ogg"))],
            check=True,
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(convert, sorted(wav_folder.glob("*.wav"))))
    sounds = sorted(wav_folder.glob("*.ogg"))
    if not sounds:
        raise RuntimeError("no long sounds were exported")
    return sounds


def patch_code(runner: bytes, changes: tuple[tuple[int, str, str], ...]) -> bytes:
    """Apply (offset, expected first word, new code) to the runner's ARM code."""
    patched = bytearray(runner)
    for offset, old, new in changes:
        if patched[offset : offset + 4] != bytes.fromhex(old):
            raise RuntimeError(f"unexpected runner code at {offset:#x}")
        code = bytes.fromhex(new)
        patched[offset : offset + len(code)] = code
    return bytes(patched)


def patch_text_measuring(runner: bytes) -> bytes:
    """Make the runner measure scaled fonts correctly.

    The redrawn fonts are scaled: a letter 7 wide is 20 wide in the texture and
    measures 6.94. The runner cut that to 6 when aligning text, and ignored the scale
    when splitting lines, so text sat too far right and wrapped at a third of its width.
    The offsets belong to the runner that EXPECTED_RUNNER_SHA256 names.
    """
    changes = (
        # CFontGM::TextWidth and TextHeight: vcvt (toward zero) -> vcvtr (to nearest).
        (0x2C593C, "c00abdee", "400abdee"),
        (0x2C5FF8, "c00abdee", "400abdee"),
        # CFontGM::GetShift: jump to a version that multiplies by the font's scale. It
        # replaces the start of CFontGM::Assign, which nothing in the runner calls.
        (0x2C21D8, "104c2de9", "510500ea"),
        (
            0x2C3724,
            "30482de9",
            "10402de90040a0e10020a0e322d70eeb000050e3fa00d011100a00ee"
            "231a94edc00ab8ee010a20ee400abdee100a10ee1080bde8",
        ),
    )
    return patch_code(runner, changes)


def patch_sound_streams(runner: bytes) -> bytes:
    """Let two songs stream at once.

    Every stream has a decoder thread, and all of them seek and read through the one
    file handle the runner keeps on game.apk, with nothing to stop one thread moving
    the position under another. A lone song is safe, but a run starts its mystery and
    combat songs together, so both read garbage and stopped. zip_fopen, zip_fread and
    zip_fclose now run under a lock.
    """
    return patch_code(runner, (
        # COggAudio::SyncDrawDebug, a debug overlay the game never opens, returns at
        # once. The rest of it holds: three entries that load the real function's
        # address; take the lock with ldrex/strex, or usleep(500) and retry; call;
        # release. The lock is a spare word at 0x77DF00 (the end of szLine, unused).
        (
            0x45D0DC,
            "f04f2de9",
            "1eff2fe1"
            "7cc09fe50cc08fe0050000ea74c09fe50cc08fe0020000ea6cc09fe50cc08fe0ffffffea"
            "0f502de960109fe501108fe09f0f91e1000050e30d00001a0100a0e3902f81e1000052e3"
            "f8ffff1a5ff07ff50f109de83cff2fe15ff07ff530109fe501108fe00020a0e3002081e5"
            "14d08de204f09de41ff07ff5f40100e3679608ebe8ffffea"
            "5d850700e988070021840700ec0d3200b80d3200",
        ),
        # The import stubs of the three functions jump to those entries.
        (0x67EF80, "00c68fe2", "5678f7ea"),
        (0x67EFA0, "00c68fe2", "5178f7ea"),
        (0x67EFB0, "00c68fe2", "5078f7ea"),
        # zip_fopen's failure path calls zip_fclose with the lock held: go direct.
        (0x4D583E, "a9f1b8eb", "fff771fe"),
    ))


def patch_mods(runner: bytes) -> bytes:
    """Let the game's own mod support find and show mods.

    directory_exists() reads the file type from stat(), which YoYo Loader leaves out, so the
    game never looked for mods. The loader does have scandir(), but that one fails when an
    earlier file error is still in errno. And a mod's pictures hold the game's palette keys,
    which prepare_data replaced in the game's own textures. See vita/mods.s for the source.
    """
    return patch_code(runner, (
        # More of COggAudio::SyncDrawDebug, behind the lock above: scandir() that clears
        # errno first, the loop that replaces the palette keys, and an fopen() without folders.
        (
            0x45D200,
            "000050e3",
            "1f402de9116708eb0010a0e3001080e51f40bde8818208ea009099e5008098e5990818e0"
            "160000daff1004e3ff1f4fe3c02000e3c02f4fe3403f0fe3ff3f4fe3aa4a0ae3aa4f4fe3"
            "555505e3555f4fe3ec670ae3ae6f4fe30070a0e100e097e501005ee104e0a00102005ee1"
            "05e0a00103005ee106e0a00104e087e4018058e2f5ffff1a18d04be2f08bbde810402de9"
            "08d04de2316708eb0040b0e10f00000a0010a0e30220a0e3508108eb0400a0e10d10a0e1"
            "118708eb00109de50400a0e1000051e3030000ba0010a0e30020a0e3468108eb010000ea"
            "087e08eb0040a0e30400a0e108d08de21080bde8",
        ),
        # DirectoryExists: does scandir() open it? The selector keeps no names.
        (
            0x43F1A8,
            "104c2de9",
            "10402de908d04de204108de214208fe20030a0e30f7800eb0000e0e1a00fa0e108d08de2"
            "1080bde80000a0e31eff2fe1",
        ),
        (0x331D6C, "ab2f0deb", "23ad04eb"),  # file_find_first lists through it too
        (0x35E8B8, "18d04be2", "56fa03ea"),  # ReadPNGFile leaves through the key loop
        # _ReadSaveFile and SaveFileExists: the Vita also opens folders, and an unused
        # picture slot of a mod names one. Its size of -1 crashed the runner.
        (0x365BA8, "ec440ceb", "b7dd03eb"),
        (0x366254, "41430ceb", "0cdc03eb"),
    ))


def split_language_file(data: bytes) -> bytes:
    """Do the work of the game's scrCsv_to_grid_new(file, 1, "|", "~") beforehand.

    The result is what the replacement in utmt_prepare_loopcat_vita.csx reads: a mark, width,
    height, then for each row its number of cells and their texts.
    """
    rows: list[list[str]] = [[]]
    cell, quoted, previous = "", False, ""
    for character in data.decode("utf-8-sig"):
        newline = previous == "\r" and character == "\n"
        if character == "~":
            if quoted and previous == "~":
                raise ValueError("doubled quote marks are not supported")
            quoted = not quoted
        elif quoted and newline:
            pass
        elif (character == "|" or newline) and not quoted:
            rows[-1].append(cell)
            cell = ""
            if newline:
                rows.append([])
        elif previous == "\\" and character == "n":
            cell = cell[:-1] + "\r"
        elif character not in "\r\n" or quoted:
            cell += character
        previous = character
    if cell:
        rows[-1].append(cell)
    if not rows[-1]:
        rows.pop()
    width = max(map(len, rows))
    result = struct.pack("<3H", 19031, width, len(rows))
    for row in rows:
        result += bytes([len(row)]) + b"".join(text.encode() + b"\0" for text in row)
    return result


def build_game_apk(
    loop_cat: Path, game_root: Path, droid: Path, sounds: list[Path], work: Path
) -> Path:
    full, apk = work / "android.apk", work / "game.apk"
    # prepare_data already applied the EXTN and shader patches to this droid.
    build(loop_cat, game_root, full, armv7_only=True, game_data=droid)
    optimize(full, apk, include_libcxx=True, drop_audio_groups=True)
    full.unlink()
    plain = apk.rename(work / "game-plain.apk")
    with (
        zipfile.ZipFile(plain) as source,
        zipfile.ZipFile(apk, "w", allowZip64=True) as archive,
    ):
        for info in source.infolist():
            data = source.read(info)
            if info.filename == RUNNER:
                if hashlib.sha256(data).hexdigest().upper() != EXPECTED_RUNNER_SHA256:
                    raise RuntimeError("unexpected Loop Cat runner")
                data = runner = patch_mods(patch_sound_streams(patch_text_measuring(data)))
            elif info.filename.startswith("assets/language/"):
                data = split_language_file(data)
            archive.writestr(info, data, info.compress_type)
        present = set(archive.namelist())
        for sound in sounds:
            name = f"assets/{sound.name}"
            if name in present:
                raise RuntimeError(f"duplicate sound: {name}")
            # Stored, because the runner streams sounds straight from the APK.
            archive.write(sound, name, zipfile.ZIP_STORED)
    plain.unlink()
    with zipfile.ZipFile(apk) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("game.apk CRC failure")
        if archive.read(RUNNER) != runner:
            raise RuntimeError("game.apk does not contain the patched runner")
        if hashlib.sha256(archive.read(GAME_DATA)).hexdigest().upper() != sha256(droid):
            raise RuntimeError("game.apk does not contain the patched game data")
    return apk


def package_vita(
    resources: VitaResources,
    game_root: Path,
    data_file: Path,
    loop_cat: Path,
    work: Path,
    output: Path,
    title: str,
    mode: str,
    debug_shaders: bool = False,
) -> dict[str, object]:
    external_data = mode != "vpk"
    print("[Preparing Vita game data and textures]", flush=True)
    droid, textures = prepare_data(resources, game_root, data_file, work)
    texture_info = validate_textures(textures, PAGE_COUNT)
    print("[Converting music]", flush=True)
    sounds = convert_audio(resources.ffmpeg, work / "audio-wav")
    print("[Building Vita game package]", flush=True)
    apk = build_game_apk(loop_cat, game_root, droid, sounds, work)

    copy_step = (
        f"copy the woh folder to ux0:data/, giving {EXTERNAL_DATA_DIR}/{EXTERNAL_APK_NAME}\n"
        f"and {EXTERNAL_DATA_DIR}/0.pvr to {PAGE_COUNT - 1}.pvr. The game does not start without it.\n"
    )
    if mode == "data":
        print("[Writing the data folder]", flush=True)
        write_data(output / EXTERNAL_DATA_DIR.rpartition("/")[2], apk, textures, (
            "WORLD OF HORROR 0.9.84 - PS Vita game data for the YoYo build\n\n"
            "With the small VPK installed, " + copy_step
        ))
        return {"mode": mode, "gameApkSha256": sha256(apk)}

    print("[Patching YoYo Loader]", flush=True)
    livearea = work / "livearea"
    livearea.mkdir()
    with zipfile.ZipFile(resources.builder) as source:
        eboot_data = make_safe(patch_standalone(
            source.read(BUILDER_STANDALONE), external_data=external_data
        ))
        for member, filename in BUILDER_ASSETS.items():
            (livearea / filename).write_bytes(source.read(member))
    for path in resources.bubble.glob("*.png"):
        shutil.copyfile(path, livearea / path.name)
    eboot, sfo, config = work / "eboot.bin", work / "param.sfo", work / "yyl.cfg"
    eboot.write_bytes(eboot_data)
    with zipfile.ZipFile(resources.loader_vpk) as source:
        sfo.write_bytes(source.read("sce_sys/param.sfo"))
    # The Loop Cat runner's console ABI does not match the loader's debug hooks.
    settings = yyl_config(False, debug_mode=False)
    # squeezeMem cuts the GPU parameter buffer from 16 MiB to 2 MiB. Starting a
    # mystery draws about 9000 one-pixel strips a frame, and the GPU crashed there.
    settings = settings.replace(b"squeezeMem=1", b"squeezeMem=0")
    # maximizeMem takes the 9 MB that the system keeps for its own windows. Without them
    # the trophy setup fails (0x800204C4).
    settings = settings.replace(b"maximizeMem=1", b"maximizeMem=0")
    if debug_shaders:
        settings = settings.replace(b"debugShaders=0", b"debugShaders=1")
    config.write_bytes(settings)

    manifest: dict[str, object] = {
        "format": 1,
        "mode": mode,
        "titleId": TITLE_ID,
        "gameApkSha256": sha256(apk),
        "gameDroidSha256": sha256(droid),
        "ebootSha256": hashlib.sha256(eboot_data).hexdigest().upper(),
        "externalTextures": texture_info,
        "dataFolder": EXTERNAL_DATA_DIR if external_data else None,
        "audio": f"{len(sounds)} long sounds streamed as OGG",
        "requirements": ["kubridge.skprx", "libshacccg.suprx"],
        "testStatus": "hardware-test candidate",
    }
    install = (
        "WORLD OF HORROR 0.9.84 - PS Vita test build\n\n"
        "Install the VPK with VitaShell.\n" + ("Also " + copy_step if external_data else "") +
        "Requires kubridge.skprx and libshacccg.suprx.\n"
    )
    print("[Packaging VPK]", flush=True)
    trophy_set = (resources.trophies / "trophies.txt").read_text().split()[0]
    package_vpk(
        sfo, eboot, None if external_data else apk, livearea, output, title, TITLE_ID,
        config, None if external_data else textures,
        {
            # The shared manifest would change the small VPK with every data build.
            "BUILD-MANIFEST.json": (json.dumps(
                {key: manifest[key] for key in ("format", "mode", "ebootSha256", "dataFolder")}
                if external_data else manifest, indent=2) + "\n").encode(),
            "INSTALL.txt": install.encode(),
            "keys.ini": resources.keymap.read_bytes(),
            f"sce_sys/trophy/{trophy_set}/TROPHY.TRP": (resources.trophies / "TROPHY.TRP").read_bytes(),
            # Only the set's ID, for the patched loader; the game unlocks by number.
            "trophies.lst": f"{trophy_set[:9]}=0\n".encode(),
        },
    )
    with zipfile.ZipFile(output) as check:
        if check.testzip() is not None:
            raise RuntimeError("VPK CRC failure")

    if external_data:
        write_data(data_folder(output), apk, textures, install)
    manifest["vpkBytes"] = output.stat().st_size
    manifest["vpkSha256"] = sha256(output)
    output.with_suffix(".vpk.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Created {output}", flush=True)
    print(f"SHA-256 {manifest['vpkSha256']}", flush=True)
    return manifest
