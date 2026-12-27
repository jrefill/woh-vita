"""Writes the license files that go with the apps, the patchers and the repository, from the real license texts.

python tools/make_licenses.py
  licenses/APP-LICENSES.txt         -> licenses.txt in the VPKs, assets/licenses.txt in the APKs
  licenses/THIRD-PARTY-NOTICES.txt  -> patchers and repository: the same plus the patchers' own tools
  release/github/                   -> LICENSE and THIRD-PARTY-NOTICES.txt
Texts that are not on this PC with their library are in licenses/upstream.
"""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
T, V, UP = ROOT / ".tooling", ROOT / ".tooling/butterscotch/vendor", ROOT / "licenses/upstream"
SOURCE = "https://github.com/jrefill/woh-vita"
LEGAL = f"""WORLD OF HORROR for PS Vita and Android - license and legal notice

This is an unofficial fan project. It is not affiliated with, authorized or endorsed by Pawel Kozminski (panstasz),
Ysbryd Games, YoYo Games, Sony Interactive Entertainment, Google or Valve.

WORLD OF HORROR, its name, code, art, music and text belong to their owners. No rights to them are given here. The app
icon, LiveArea and trophy pictures are based on the game's art, belong to the game's owners and are NOT covered by the
license below.

The game itself is not included. You need your own legal copy. Files made by the patcher contain the game: they are for
your own use only, do not share them.

All product names and trademarks belong to their owners and are used only to say what this project works with.

The engine in the apps is Butterscotch with changes. It is free software under the GNU Affero General Public License,
version 3, and so are the patcher and the build scripts of this project (Copyright (C) 2026 jrefill). They come WITHOUT
ANY WARRANTY, to the extent permitted by law. You use them at your own risk.

Source code, with all changes and build scripts: {SOURCE}
"""
HEAD = subprocess.run(["git", "-C", str(T / "butterscotch"), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()


def between(path, start, end, before=0):
    """The notice inside a source file: from the line with `start` to the line with `end`."""
    lines = path.read_text("utf-8", errors="replace").splitlines()
    first = next(i for i, line in enumerate(lines) if start in line)
    last = next(i for i, line in enumerate(lines) if i >= first and end in line)
    return "\n".join(lines[first - before : last + 1])


def packages(name):
    """Where pip keeps the license of a package that the patchers contain."""
    for folder in [T / "python", T / "pyinstaller", *map(Path, sys.path)]:
        for info in folder.glob(f"{name}-*.dist-info"):
            found = [p for p in info.rglob("*") if p.is_file() and p.name.upper().startswith(("LICENSE", "COPYING"))]
            if found:
                return min(found, key=lambda p: len(p.parts))
    raise SystemExit(f"No license found for {name}")


STB = "ALTERNATIVE A - MIT License"
# name, license, where it is from, its text (a file or a string)
APPS = [
    ("Butterscotch", "AGPL-3.0", f"https://github.com/ButterscotchRunner/Butterscotch at {HEAD}, changed by tools/butterscotch-woh.patch", T / "butterscotch/LICENSE"),
    ("vitaGL (PS Vita)", "LGPL-3.0", "https://github.com/Rinnegatamante/vitaGL at 3dddc43eff782a7ae7cc4b26498aba58fcf875c2", T / "vitaGL-yoyoloader/COPYING.LESSER"),
    ("vitaShaRK (PS Vita)", "LGPL-3.0", "https://github.com/Rinnegatamante/vitaShaRK", "Same license text as vitaGL."),
    ("GNU General Public License 3.0", "the terms that the LGPL-3.0 above builds on", "https://www.gnu.org/licenses/", UP / "GPL-3.0.txt"),
    ("SceShaccCgExt (PS Vita)", "LGPL-2.1", "https://github.com/bythos14/SceShaccCgExt", UP / "SceShaccCgExt.txt"),
    ("OpenAL Soft (PS Vita)", "LGPL-2.0-or-later", "https://github.com/Rinnegatamante/openal-soft at e2249c4026c2c2f6106047db4c18dd6237491f01, changed by tools/openal-soft-woh.patch", T / "openal-soft-vgl/COPYING"),
    ("pthread-embedded (PS Vita)", "LGPL-2.1", "https://github.com/vitasdk/pthread-embedded; the LGPL-2.1 text is under SceShaccCgExt", UP / "pthread-embedded.txt"),
    ("math-neon (PS Vita)", "MIT", "https://github.com/Rinnegatamante/math-neon", "By Lachlan Tychsen-Smith. Licence: MIT (expat)\n\n" + between(V / "box2d/LICENSE", "Permission is hereby", "SOFTWARE.")),
    ("taiHEN (PS Vita)", "MIT", "https://github.com/yifanlu/taiHEN", UP / "taiHEN.txt"),
    ("vita-headers (PS Vita)", "MIT", "https://github.com/vitasdk/vita-headers", UP / "vita-headers.txt"),
    ("GCC runtime libraries (PS Vita)", "GPL-3.0 with the GCC Runtime Library Exception", "https://gcc.gnu.org", UP / "gcc-exception.txt"),
    ("newlib (PS Vita)", "BSD-style licenses", "https://github.com/vitasdk/newlib", UP / "newlib.txt"),
    ("zlib (PS Vita)", "Zlib", "https://zlib.net", between(T / "vitasdk-softfp/arm-vita-eabi/include/zlib.h", "Copyright (C) 1995", "jloup@gzip.org")),
    ("miniaudio (Android)", "MIT-0 or public domain", "https://miniaud.io", between(V / "miniaudio/miniaudio.h", "ALTERNATIVE 2 - MIT No Attribution", "SOFTWARE.")),
    ("Box2D", "MIT", "https://box2d.org", V / "box2d/LICENSE"),
    ("bzip2", "bzip2 license", "https://sourceware.org/bzip2/", T / "butterscotch/src/android/frontend/app/src/main/res/raw/license_bzip2.txt"),
    ("miniz", "MIT", "https://github.com/richgel999/miniz", V / "miniz/LICENSE"),
    ("stb_ds, stb_image, stb_image_write, stb_vorbis", "MIT or public domain", "https://github.com/nothings/stb", between(V / "stb/image/stb_image.h", STB, "SOFTWARE.")),
    ("Wuffs", "Apache-2.0 or MIT", "https://github.com/google/wuffs", "Copyright 2017 The Wuffs Authors.\n\n" + (UP / "Apache-2.0.txt").read_text("utf-8")),
    ("RSA Data Security, Inc. MD5 Message-Digest Algorithm", "RSA-MD", "RFC 1321", between(V / "md5/md5.h", "Copyright (C) 1991-2", "documentation and/or software.")),
    ("SHA-1 in C by Steve Reid; base64 by WEI Zhicheng", "public domain", "included with Butterscotch", ""),
]
TOOLS = [
    ("UndertaleModTool CLI 0.9.2.0", "GPL-3.0", "https://github.com/UnderminersTeam/UndertaleModTool/tree/0.9.2.0; its text is in _internal/resources/utmt/LICENSE.txt", "Contains Underanalyzer (MPL-2.0), Magick.NET (Apache-2.0), SharpZipLib, Newtonsoft.Json and\nMicrosoft .NET with Roslyn (MIT)."),
    ("FFmpeg 9.0.2 essentials build by gyan.dev", "GPL-3.0", "https://www.gyan.dev/ffmpeg/builds/; source: https://github.com/FFmpeg/FFmpeg/commit/946fcce07b", "The license text is beside ffmpeg.exe."),
    ("Eclipse Temurin / OpenJDK 25", "GPL-2.0 with the Classpath Exception", "https://adoptium.net", "Only in the Butterscotch patcher. The license texts are in _internal/resources/java/legal."),
    ("Android SDK zipalign and apksigner", "Apache-2.0", "https://developer.android.com/tools", "Only in the Butterscotch patcher. The notices are in _internal/resources/android/NOTICE.txt."),
    ("YoYo Loader (YoYo patcher only)", "MIT", "https://github.com/Rinnegatamante/yoyoloader_vita", T / "yoyoloader_vita/LICENSE"),
    ("Python 3.14", "PSF-2.0", "https://www.python.org", Path(sys.base_prefix) / "LICENSE.txt"),
    ("PyInstaller 6.16", "GPL-2.0-or-later with an exception for the programs made with it", "https://pyinstaller.org", packages("pyinstaller")),
    *((name, kind, f"https://pypi.org/project/{name}/", packages(name)) for name, kind in (
        ("numpy", "BSD-3-Clause and others"), ("pillow", "MIT-CMU"), ("capstone", "BSD-3-Clause"),
        ("psutil", "BSD-3-Clause"), ("pyyaml", "MIT"), ("charset_normalizer", "MIT"))),
]


def write(path, title, parts):
    out = [LEGAL, title, ""]
    out += [f"- {name}: {kind}" for name, kind, _, _ in parts]
    for name, kind, where, text in parts:
        text = text.read_text("utf-8", errors="replace") if isinstance(text, Path) else text
        out += ["", "=" * 100, f"{name} - {kind}", where, "=" * 100, "", text.strip("\n")]
    path.write_text("\n".join(out).replace("\r", "") + "\n", "utf-8", newline="\n")
    print(path.relative_to(ROOT), path.stat().st_size)


write(ROOT / "licenses/APP-LICENSES.txt", "The app contains:", APPS)
write(ROOT / "licenses/THIRD-PARTY-NOTICES.txt", "The apps and the patchers contain:", APPS + TOOLS)
shutil.copyfile(T / "butterscotch/LICENSE", ROOT / "release/github/LICENSE")
shutil.copyfile(ROOT / "licenses/THIRD-PARTY-NOTICES.txt", ROOT / "release/github/THIRD-PARTY-NOTICES.txt")
