"""Game data for the Butterscotch Vita apps, used by woh_butterscotch_patcher.py and the build_butterscotch_data*.sh scripts.

python tools/woh_butterscotch_build.py 0.9.84|1.2 [pc] [same]
    rebuilds build/butterscotch-vita*/data from asset_swap/. "pc" makes build/butterscotch-pc/patched* instead, with the
    original textures, for tools/bs_run.py. "same" (1.2) reuses build/yyc/all12v, for when another build is using it.
    1.2 needs build/yyc/asm12.pkl here: python tools/yyc/asm.py. The patcher translates the code itself.

0.9.84 has GameMaker bytecode. 1.2 was compiled to machine code, so its code is translated back from the Mac program.
Sounds of 5 s or more become streamed OGG files, and the texture pages become one file of 8-bit pages.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import bs_textures
from build_android_asset_swap import CRT_ASPECT_CONSTANT, CRT_ASPECT_INITIALIZER, patch_dynadither_shader
from patcher_common import FFMPEG, REPO, UTMT, WOH_0984_SHA256, locate
from vita_shared_csx import shared_script
from woh_vita_build import convert_audio


@dataclass(frozen=True)
class Version:
    name: str
    data_sha256: str | None  # None: any 1.2.3.X, see woh_butterscotch_patcher.py
    title_id: str
    data_dir: str  # folder below ux0:data/, fixed in the app
    vpk: str
    folders: tuple[str, ...]


VERSIONS = {
    "0.9.84": Version("0.9.84", WOH_0984_SHA256, "WOHBS0984", "wohbs", "WOH-Butterscotch.vpk",
                      ("language", "mystery", "extra content")),
    "1.2": Version("1.2", None, "WOHBS1200", "wohbs12",
                   "WOH-Butterscotch-1.2.vpk", ("language", "extra content")),
}
SCRIPTS = {name: REPO / "tools" / name for name in (
    "utmt_vita_audio.csx", "utmt_butterscotch_vita.csx", "utmt_prepare_loopcat_vita.csx",
    "yyc/import12.csx", "yyc/vita12.csx", "yyc/tiny_pages.csx", "yyc/export_pages.csx",
)}
SOURCES = {
    "utmt/UndertaleModCli.exe": UTMT,
    "ffmpeg/ffmpeg.exe": FFMPEG,
    **{f"scripts/{name}": path for name, path in SCRIPTS.items()},
    **{f"apps/WOH-{name}-Android.apk": REPO / f"build/butterscotch-android/WOH-{name}-Android.apk" for name in VERSIONS},
    "apps/WOH-Butterscotch.vpk": REPO / "build/butterscotch-vita/WOH-Butterscotch.vpk",
    "apps/WOH-Butterscotch-1.2.vpk": REPO / "build/butterscotch-vita12/WOH-Butterscotch-1.2.vpk",
}


def resource(relative: str) -> Path:
    path = locate(relative, SOURCES)
    if not path.exists():
        raise FileNotFoundError(f"patcher resource is missing: {relative} ({path})")
    return path


def utmt(data_file: Path, scripts: list[Path], log: Path, output: Path | None = None, **env: Path) -> str:
    """Run UndertaleModTool. It can report a script error and still exit with 0, so the log is checked."""
    command = [str(resource("utmt/UndertaleModCli.exe")), "load", str(data_file)]
    for script in scripts:
        command += ["-s", str(script)]
    if output:
        output.unlink(missing_ok=True)
        command += ["-o", str(output)]
    with log.open("wb") as stream:
        code = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
                              env={**os.environ, **{key: str(value) for key, value in env.items()}}).returncode
    text = log.read_text("utf-8", "replace")
    if code or (output and not output.is_file()):
        raise RuntimeError(f"UndertaleModTool failed (exit code {code}):\n" + "\n".join(text.splitlines()[-15:]))
    return text


def load_translator(yyc: Path, mac_program: Path | None = None) -> None:
    """The translator's modules read these when they are imported, also in its worker processes."""
    os.environ["WOH_YYC"] = str(yyc)
    if mac_program:
        os.environ["WOH_MAC"] = str(mac_program)
    if not getattr(sys, "frozen", False):  # at the end, because tools/yyc/trace.py shares its name with a standard module
        sys.path += [str(REPO / "tools/yyc"), str(REPO / ".tooling/python")]


def translate(mac_program: Path, yyc: Path) -> None:
    print("[Translating the 1.2 game code]", flush=True)
    yyc.mkdir(parents=True, exist_ok=True)
    load_translator(yyc, mac_program)
    import asm
    failed = asm.translate()
    if failed:
        raise RuntimeError(f"{failed} functions of the Mac program could not be translated")


def build_textures(version: Version, data_file: Path, output: Path, work: Path) -> None:
    pages = None
    if version.name == "1.2":  # its pages are not PNG files
        pages = work / "pages"
        shutil.rmtree(pages, ignore_errors=True)
        pages.mkdir()
        utmt(data_file, [resource("scripts/yyc/export_pages.csx")], work / "pages.log", WOH_PAGES=pages)
    bs_textures.convert(data_file, output, pages)
    if pages:
        shutil.rmtree(pages)


def build_data(version: Version, data_file: Path, data: Path, work: Path, yyc: Path | None = None,
               keep_textures: bool = False, textures: bool = True, patched_code: bool = False) -> None:
    """Fill "data" with what goes to ux0:data/. For 1.2, "yyc" holds the translated code (asm12.pkl)."""
    game, audio, stage = data_file.parent, work / "audio", work / "stage.win"
    shutil.rmtree(audio, ignore_errors=True)
    for folder in (audio, data / "save"):
        folder.mkdir(parents=True, exist_ok=True)
    env = {"WOH_VITA_AUDIO_GROUP": game / "audiogroup1.dat", "WOH_VITA_AUDIO_EXPORT": audio}
    if keep_textures:
        env["WOH_KEEP_TEXTURES"] = "1"
    if version.name == "1.2":
        if not patched_code:
            load_translator(yyc)
            try:
                import vita12  # noqa: F401  (writes yyc/all12v)
            except (AssertionError, KeyError, ValueError, IndexError) as exc:
                raise RuntimeError(f"the Vita changes do not fit the code of this 1.2.3.X version: {exc!r}") from exc
        env["WOH_ASM"] = yyc / "all12v"
        scripts = ["yyc/import12.csx", "yyc/vita12.csx", "utmt_vita_audio.csx", "yyc/tiny_pages.csx"]
        scripts = [resource(f"scripts/{name}") for name in scripts]
    else:
        shared = work / "utmt_vita_shared.csx"
        shared.write_text(shared_script(resource("scripts/utmt_prepare_loopcat_vita.csx").read_text("utf-8")), "utf-8")
        scripts = [resource("scripts/utmt_vita_audio.csx"), resource("scripts/utmt_butterscotch_vita.csx"), shared]

    print("[Changing the game code and converting textures]", flush=True)
    with ThreadPoolExecutor(1) as pool:
        pages = pool.submit(build_textures, version, data_file, data / "textures.bin", work) if textures else None
        log = utmt(data_file, scripts, work / "utmt.log", stage, **env)
        if pages:
            pages.result()
    print("\n".join(line for line in log.splitlines() if line.startswith("Q ") or "streamed sounds" in line), flush=True)
    if version.name == "1.2" and "assemble failures 0; missing links 0; unlinked 0" not in log:
        raise RuntimeError("the translated 1.2 code did not go into the data file completely")

    content = stage.read_bytes()
    size = len(content)
    content, dither = patch_dynadither_shader(content)
    crt = content.count(CRT_ASPECT_INITIALIZER)
    content = content.replace(CRT_ASPECT_INITIALIZER, CRT_ASPECT_CONSTANT.ljust(len(CRT_ASPECT_INITIALIZER), b" "))
    if len(content) != size:
        raise RuntimeError("the shader fixes changed the size of the data file")
    print(f"shader fixes: dither {dither}, crt {crt}", flush=True)
    (data / "data.win").write_bytes(content)
    stage.unlink()

    print("[Converting music]", flush=True)
    sounds = convert_audio(resource("ffmpeg/ffmpeg.exe"), audio)
    for sound in [*sounds, *game.glob("*.ogg"), game / "options.ini"]:
        shutil.copyfile(sound, data / sound.name)
    for name in version.folders:
        shutil.copytree(game / name, data / name, dirs_exist_ok=True)
    print(f"{len(sounds)} OGG files, {sum(f.stat().st_size for f in sounds) / 1e6:.1f} MB", flush=True)
    shutil.rmtree(audio)


def main(arguments: list[str]) -> None:
    version = VERSIONS[arguments[0]]
    short = "12" if version.name == "1.2" else ""
    work = REPO / f"build/butterscotch-vita{short}"
    data = work / "data"
    pc = "pc" in arguments
    if pc:
        data = REPO / f"build/butterscotch-pc/patched{short}"
        work = data.with_name(data.name + ".work")
    work.mkdir(parents=True, exist_ok=True)
    made = data / "textures.bin"
    current = made.exists() and made.stat().st_mtime > (REPO / "tools/bs_textures.py").stat().st_mtime
    build_data(version, REPO / f"asset_swap/woh {version.name}/data.win", data, work, REPO / "build/yyc",
               keep_textures=pc, textures=not pc and not current, patched_code="same" in arguments)
    print("wrote", data)


if __name__ == "__main__":
    main(sys.argv[1:])
