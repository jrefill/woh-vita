# Building

You only need this to change the port. To play, use the patcher from the releases.

Everything is built on Windows. The scripts expect these in a `.tooling` folder in the project:

| Folder in `.tooling` | What |
|---|---|
| `butterscotch` | [Butterscotch](https://github.com/ButterscotchRunner/Butterscotch) at `4ffed7f9e081764f79fbb213afed540ef158c4cf`, with `tools/butterscotch-woh.patch` applied |
| `openal-soft-vgl` | [OpenAL Soft for the Vita](https://github.com/Rinnegatamante/openal-soft) at `e2249c4026c2c2f6106047db4c18dd6237491f01`, with `tools/openal-soft-woh.patch` applied, built and installed into the VitaSDK |
| `vitasdk-softfp` | [VitaSDK](https://vitasdk.org), softfp version, with vitaGL |
| `cmake-4.4.4-windows-x86_64` | CMake |
| `undertale-mod-cli-0.9.2.0` | [UndertaleModTool](https://github.com/UnderminersTeam/UndertaleModTool) CLI 0.9.2.0 |
| `ffmpeg/ffmpeg-9.0.2-essentials_build` | FFmpeg |
| `jdk/jdk-25.0.4.1+1` | Eclipse Temurin JDK 25 |
| `downloads` | `YoYoLoader-Nightly.vpk` and `yoyoloader-builder-nightly.zip` from [YoYo Loader](https://github.com/Rinnegatamante/yoyoloader_vita) (YoYo patcher only) |
| `yoyoloader_vita` | YoYo Loader's source, for its license (YoYo patcher only) |

Also needed: Python 3.14 with Pillow, numpy, capstone and PyInstaller, Visual Studio 2022 (for Ninja), and the
Android SDK with an NDK and Android Studio. Your own game goes into `asset_swap/woh 0.9.84` and `asset_swap/woh 1.2`:
the trophy icons are taken from it.

```text
sh tools/build_butterscotch_vita.sh            the 0.9.84 app without the game
sh tools/build_butterscotch_vita.sh 12         the 1.2 app without the game
python tools/build_butterscotch_android.py     both Android apps without the game
powershell -File tools/build_patchers.ps1      both patchers and WOH-Saves.exe
```

`tests` has unit tests: run each file with Python, with `tools` and the project folder in `PYTHONPATH`.
`tools/vita_test.py` and `tools/bs_vita.py` install and test on a Vita that runs vitacompanion.
