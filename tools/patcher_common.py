"""Shared by the two patchers: woh_yoyo_patcher.py and woh_butterscotch_patcher.py."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path


WOH_0984_SHA256 = "9619E8025C1AE764B2E1B0255883648C2F88020FF4A77007BD856744A4AEBDA3"
REPO = Path(__file__).resolve().parents[1]
UTMT = REPO / ".tooling/undertale-mod-cli-0.9.2.0/UndertaleModCli.exe"
FFMPEG = REPO / ".tooling/ffmpeg/ffmpeg-9.0.2-essentials_build/bin/ffmpeg.exe"


ANDROID_TOOLS = Path.home() / "AppData/Local/Android/Sdk/build-tools/37.0.0"
SIGNING_SOURCES = {
    "android/zipalign.exe": ANDROID_TOOLS / "zipalign.exe",
    "android/apksigner.jar": ANDROID_TOOLS / "lib/apksigner.jar",
    "java/bin/java.exe": REPO / ".tooling/jdk/jdk-25.0.4.1+1/bin/java.exe",
    "signing/woh-patcher.keystore": REPO / "patcher/signing/woh-patcher.keystore",
}


@dataclass(frozen=True)
class SigningKey:
    keystore: Path | None = None  # None: the PC's Android debug key, else the bundled test key
    alias: str = "androiddebugkey"
    store_password: str = "android"
    key_password: str = "android"


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest().upper()


def locate(relative: str, sources: dict[str, Path]) -> Path:
    """A bundled resource, or the file in this repository that it is made from."""
    frozen = getattr(sys, "_MEIPASS", None)
    if frozen:
        return Path(frozen) / "resources" / relative
    return sources[relative]


def existing(path: Path, relative: str) -> Path:
    path = path.resolve()
    if not path.exists():
        raise FileNotFoundError(f"patcher resource is missing: {relative} ({path})")
    return path


def check_hash(path: Path, expected: str, label: str) -> None:
    actual = digest(path)
    if actual != expected:
        raise ValueError(
            f"{label} is not the supported exact release (SHA-256 {actual}; expected {expected})"
        )


def find_one(root: Path, name: str) -> Path:
    matches = sorted(path for path in root.rglob(name) if path.is_file())
    if len(matches) != 1:
        raise ValueError(f"expected exactly one {name} under {root}, found {len(matches)}")
    return matches[0]


def extract_zip(source: Path, destination: Path) -> None:
    with zipfile.ZipFile(source) as archive:
        destination.mkdir(parents=True, exist_ok=True)
        root = destination.resolve()
        for member in archive.infolist():
            target = (destination / member.filename).resolve()
            if target != root and root not in target.parents:
                raise ValueError(f"unsafe path in ZIP: {member.filename}")
        archive.extractall(destination)


def find_game(value: Path, extract_root: Path) -> Path:
    """The data.win named by a game folder, a data.win or a ZIP (which is extracted)."""
    value = value.resolve()
    if value.is_dir():
        data_file = find_one(value, "data.win")
    elif value.is_file() and value.suffix.lower() == ".zip":
        extract_zip(value, extract_root / "world-of-horror")
        data_file = find_one(extract_root / "world-of-horror", "data.win")
    elif value.is_file() and value.name.lower() == "data.win":
        data_file = value
    else:
        raise ValueError("World of Horror input must be its folder, data.win, or ZIP archive")
    return data_file


def require_game_files(game_root: Path, names: tuple[str, ...]) -> None:
    missing = [name for name in names if not (game_root / name).exists()]
    if missing:
        raise ValueError(f"World of Horror folder is missing: {', '.join(missing)}")


def run(command: list[str], label: str, env: dict[str, str] | None = None) -> None:
    print(f"[{label}]", flush=True)
    result = subprocess.run(command, text=True, env=env)
    if result.returncode:
        raise RuntimeError(f"{label} failed with exit code {result.returncode}")


def right_file_type(output: Path, mode: str) -> bool:
    """For the data mode the output is a folder; a dot in its name (0.9.84) is not a file type."""
    if mode == "data":
        return output.suffix.lower() not in (".vpk", ".apk", ".zip") and not output.is_file()
    return output.suffix.lower() == (".apk" if mode == "apk" else ".vpk")


def add_saves_argument(parser) -> None:
    parser.add_argument(
        "--saves", nargs="?", const="", metavar="FILE",
        help="also make a folder with your save for this device, from FILE or else from the PC game on this computer",
    )


def output_saves(source: str, version: str, target: str, output: Path) -> Path:
    """A "-saves" folder beside the output. WOH-Saves.exe, which is also a program of its own, does the work."""
    program = (Path(sys.executable).parent if getattr(sys, "frozen", False) else REPO / "build") / "WOH-Saves.exe"
    # The output of the data mode is a folder, so a dot in its name (0.9.84) is not a file type.
    name = output.stem if output.suffix.lower() in (".vpk", ".apk") else output.name
    folder = output.with_name(name + "-saves")
    command = [str(existing(program, program.name)), "--to", target, "--version", version, "--output", str(folder)]
    result = subprocess.run(command + (["--from", source] if source else []), capture_output=True, text=True, errors="replace")
    if result.returncode:
        raise ValueError(f"Saves: {result.stderr.strip()}")
    print(result.stdout.strip(), flush=True)
    return folder


def add_signing_arguments(parser) -> None:
    parser.add_argument("--keystore", type=Path, help="Android only: sign with this key")
    parser.add_argument("--key-alias", default="androiddebugkey")
    parser.add_argument("--store-password", default="android")
    parser.add_argument("--key-password", default="android")


def signing_key(args) -> SigningKey:
    return SigningKey(args.keystore, args.key_alias, args.store_password, args.key_password)


def align_and_sign(unaligned: Path, output: Path, key: SigningKey, large_pages: bool = False) -> None:
    """zipalign, sign and verify. "large_pages" aligns libraries for devices with 16 KB memory pages."""
    def tool(name: str) -> str:
        return str(existing(locate(name, SIGNING_SOURCES), name))

    keystore = key.keystore
    if keystore is None:
        keystore = Path.home() / ".android" / "debug.keystore"
        if not keystore.is_file():
            keystore = Path(tool("signing/woh-patcher.keystore"))
    keystore = keystore.resolve()
    if not keystore.is_file():
        raise FileNotFoundError(f"signing keystore does not exist: {keystore}")
    aligned = unaligned.with_name(unaligned.stem + "-aligned.apk")
    signed = unaligned.with_name(unaligned.stem + "-signed.apk")
    pages = ["-P", "16"] if large_pages else []
    run([tool("android/zipalign.exe"), "-f", *pages, "4", str(unaligned), str(aligned)], "Zip-aligning APK")
    signer = [tool("java/bin/java.exe"), "-jar", tool("android/apksigner.jar")]
    run(
        [
            *signer, "sign", "--ks", str(keystore), "--ks-key-alias", key.alias,
            "--ks-pass", "env:WOH_PATCHER_STORE_PASSWORD", "--key-pass", "env:WOH_PATCHER_KEY_PASSWORD",
            "--v4-signing-enabled", "false", "--out", str(signed), str(aligned),
        ],
        "Signing APK",
        env={**os.environ, "WOH_PATCHER_STORE_PASSWORD": key.store_password, "WOH_PATCHER_KEY_PASSWORD": key.key_password},
    )
    run([*signer, "verify", "--verbose", str(signed)], "Verifying APK signature")
    shutil.move(signed, output)  # last, so that an APK only appears when it is complete
