"""Builds the Android apps for World of Horror 0.9.84 and 1.2 without the game: build/butterscotch-android/WOH-VERSION-Android.apk.

python tools/build_butterscotch_android.py [--abi arm64-v8a]
Needs Pillow, the Android SDK with an NDK, and Android Studio. They are not signed and do not start by themselves: the Butterscotch
patcher adds the user's game and signs it (woh_butterscotch_patcher.py --mode apk).
"""
import argparse, os, shutil, subprocess, sys, zipfile
from pathlib import Path

from PIL import Image

REPO = Path(__file__).resolve().parent.parent
SRC, ENGINE = REPO / "tools/bs_android", REPO / ".tooling/butterscotch"
OUT = REPO / "build/butterscotch-android"
SDK = Path(os.environ.get("ANDROID_HOME") or Path(os.environ["LOCALAPPDATA"]) / "Android/Sdk")
newest = lambda folder: max(folder.iterdir(), key=lambda p: [int(n) if n.isdigit() else 0 for n in p.name.replace("android-", "").split(".")])
JAVA = Path(os.environ.get("JAVA_HOME") or "C:/Program Files/Android/Android Studio/jbr") / "bin"
TOOLS, NDK, CMAKE = SDK / "build-tools/36.0.0", newest(SDK / "ndk"), SDK / "cmake/3.22.1/bin"
PLATFORM = SDK / "platforms/android-36/android.jar"
PACKAGES = {"0.9.84": "com.horror.wohbs0984", "1.2": "com.horror.wohbs1200"}  # separate apps with separate saves; the Java code is shared


def run(*command):
    env = {**os.environ, "JAVA_HOME": str(JAVA.parent), "PATH": f"{JAVA}{os.pathsep}{os.environ['PATH']}"}
    r = subprocess.run([str(c) for c in command], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    if r.returncode:
        lines = r.stdout.splitlines()
        sys.exit("\n".join([l for l in lines if "error" in l.lower()][:40] or lines[-40:]) + f"\nFAILED: {Path(str(command[0])).name}")
    return r.stdout


def main():
    a = argparse.ArgumentParser(); a.add_argument("--abi", default="arm64-v8a"); o = a.parse_args()
    native, work = OUT / f"native-{o.abi}", OUT / "work"
    shutil.rmtree(work, ignore_errors=True)
    for d in (native, work / "classes", work / "res/mipmap-xxxhdpi"): d.mkdir(parents=True, exist_ok=True)

    print("[engine]", flush=True)
    run(CMAKE / "cmake.exe", "-G", "Ninja", f"-DCMAKE_MAKE_PROGRAM={(CMAKE / 'ninja.exe').as_posix()}", "-S", ENGINE, "-B", native,
        f"-DCMAKE_TOOLCHAIN_FILE={(NDK / 'build/cmake/android.toolchain.cmake').as_posix()}", f"-DANDROID_ABI={o.abi}", "-DANDROID_PLATFORM=android-24",
        "-DCMAKE_BUILD_TYPE=Release", "-DPLATFORM=android", "-DENABLE_MODERN_GL=ON", "-DENABLE_LEGACY_GL=OFF", "-DAUDIO_BACKEND=miniaudio", "-DVIDEO_BACKEND=none", "-DENABLE_VM_TRACING=OFF", "-DENABLE_VM_GML_PROFILER=OFF",
        f"-DCMAKE_C_FLAGS=-std=gnu99 -ffile-prefix-map={ENGINE.as_posix()}/=")  # no folder names of the build PC in the app
    (OUT / "native.log").write_text(run(CMAKE / "cmake.exe", "--build", native), "utf-8")
    run(NDK / "toolchains/llvm/prebuilt/windows-x86_64/bin/llvm-strip.exe", "--strip-unneeded", "-o", work / "libbutterscotch.so", native / "libbutterscotch.so")

    print("[app]", flush=True)
    run(JAVA / "javac.exe", "-Xlint:-options", "-source", "11", "-target", "11", "-classpath", PLATFORM, "-d", work / "classes", *SRC.rglob("*.java"))
    run(JAVA / "java.exe", "-cp", TOOLS / "lib/d8.jar", "com.android.tools.r8.D8", "--release", "--min-api", "24", "--lib", PLATFORM, "--output", work, *(work / "classes").rglob("*.class"))
    # Android 8+ cuts the 432 pixel picture to the launcher's shape; older versions show its middle as it is.
    banner = REPO / "patcher/branding/android_banner.png"
    shutil.copy(banner, work / "res/mipmap-xxxhdpi/icon_foreground.png")
    Image.open(banner).crop((72, 72, 360, 360)).resize((192, 192), Image.LANCZOS).save(work / "res/mipmap-xxxhdpi/icon.png")
    (work / "res/mipmap-anydpi-v26").mkdir()
    (work / "res/mipmap-anydpi-v26/icon.xml").write_text(
        '<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android"><background android:drawable="@android:color/black"/>'
        '<foreground android:drawable="@mipmap/icon_foreground"/></adaptive-icon>', "utf-8")
    run(TOOLS / "aapt2.exe", "compile", "--dir", work / "res", "-o", work / "res.zip")
    for version, package in PACKAGES.items():
        apk, manifest = work / "app.apk", work / "AndroidManifest.xml"
        apk.unlink(missing_ok=True)
        shutil.copyfile(SRC / "AndroidManifest.xml", manifest)
        run(TOOLS / "aapt2.exe", "link", "-I", PLATFORM, "--manifest", manifest, "--rename-manifest-package", package,
            "--min-sdk-version", "24", "--target-sdk-version", "34", "--version-code", "3", "--version-name", f"{version}-port1", "-o", apk, work / "res.zip")
        with zipfile.ZipFile(apk, "a", zipfile.ZIP_STORED) as z:
            z.write(work / "classes.dex", "classes.dex", zipfile.ZIP_DEFLATED)
            z.write(REPO / "licenses/APP-LICENSES.txt", "assets/licenses.txt", zipfile.ZIP_DEFLATED)
            z.write(work / "libbutterscotch.so", f"lib/{o.abi}/libbutterscotch.so")
        final = OUT / f"WOH-{version}-Android.apk"
        shutil.move(apk, final)
        print(final, f"{final.stat().st_size / 1e6:.1f} MB")
    shutil.rmtree(work)


main()
