# WORLD OF HORROR Butterscotch Patcher

Builds World of Horror for PS Vita or Android on the open-source Butterscotch
engine, from files you supply. It does not contain or download the game.

| Version | You need | Installs as | Saves (and data) |
| --- | --- | --- | --- |
| 0.9.84 | the game | `WOHBS0984` | `ux0:data/wohbs` |
| 1.2.3.X | the game, with its `wohgame.app` | `WOHBS1200` | `ux0:data/wohbs12` |

Both can be installed at the same time, also beside the YoYo version. Each has
its own saves.

## Use

1. Extract the whole patcher ZIP to a writable folder.
2. Run `WOH-Butterscotch-Patcher.exe`.
3. Select the game's `data.win` or a ZIP of the game. The version is recognised.
4. Choose the build type.
5. Choose where to save it and click the build button.

Version 1.2.3.X also needs the Mac program that comes with the game, because the
Windows one is compiled to machine code. The patcher finds it by itself: keep
`wohgame.app` in the same folder (or ZIP) as `data.win`. It then translates the
game's code on your PC, which takes a minute or more.

- **One VPK** has everything inside. Install it with VitaShell.
- **Small VPK + data**: copy the folder inside the `-data` folder (`wohbs` or
  `wohbs12`) to `ux0:data/`, then install the VPK.
- **Data only** makes just that folder, for when the small VPK (the one on
  VitaDB) is already installed.
- **Android APK**: for 64-bit ARM devices with Android 7.0 or newer
  and OpenGL ES 3. It is signed with this PC's Android debug key, or else with
  the bundled public test key. 0.9.84 installs as `com.horror.wohbs0984` and 1.2
  as `com.horror.wohbs1200`; saves and mods are in `Android/data/<name>/files`.

All Vita types install as the same app, so one replaces the other and the saves
stay. After changing from data folder to one VPK, everything in the data folder
except `save` and `mods` can be deleted.

The Vita needs `libshacccg.suprx`. Trophies also need the NoTrpDrm plugin.

## Saves

`WOH-Saves.exe` moves your save between the PC game, the Vita and Android, in any
direction. Select a `save.ito` (the PC game's is found by itself) and the device,
and it makes a folder to copy, with an `INSTALL.txt` that says where. It never
changes the save it reads. In the patcher, tick "Also output my save from the PC
game" (`--saves` on the command line) to get that folder beside your build.

- A save only works in its own game version, 0.9.84 or 1.2.
- With NoTrpDrm, the achievements in a save unlock their Vita trophies for good as
  soon as the game starts. Untick "Keep achievements" in `WOH-Saves.exe` to leave
  them out.
- Screen settings are not carried over.

## Mods

Characters, events, enemies and mysteries made for the game's own mod system
work, with both build types. Nothing has to be patched again.

1. Start the game once. It creates `ux0:data/wohbs/mods` (0.9.84) or
   `ux0:data/wohbs12/mods` (1.2).
2. Copy each mod into it, in a folder of its own. A Steam Workshop item can be
   copied as it is. The mod's folder must contain `character`, `custom` or
   `mystery`:

   ```text
   mods/some mod/character/some_character.ito
   mods/some mod/character/some_character/portrait.png
   mods/other mod/mystery/other_mystery.ito
   ```

3. Restart the game. Delete a mod's folder to remove it.

To try it, copy `extra content` from the PC game to `mods`: it has the
game's own samples.

- Steam keeps Workshop items on the PC in
  `Steam/steamapps/workshop/content/913740`, one numbered folder per item.
  Mods that point to their own files through that Steam folder work too.
- Pictures must be PNG, sounds OGG.
- A mod must suit the game version. Mysteries for 1.2 may end with a fight,
  for example, which 0.9.84 does not know: it needs all eight stages. In
  0.9.84 a fight may also show no enemy when the mod was made for 1.2.
- Finish a saved playthrough before you add or remove mods. The game saves
  a modded character's portrait as a number that depends on the installed mods.
- Mods that replace `data.win` are not supported.
- If a mod does not show up, look for `Mods:` and `sprite_add` in
  `ux0:data/wohbs/bs.log` (or `wohbs12`).

## Command line

```text
WOH-Butterscotch-Patcher-CLI.exe --mode vpk      --woh "C:\Games\World of Horror" --output WorldOfHorror.vpk
WOH-Butterscotch-Patcher-CLI.exe --mode vpk-data --woh "C:\Games\World of Horror" --output WorldOfHorror.vpk
WOH-Butterscotch-Patcher-CLI.exe --mode data     --woh "C:\Games\World of Horror" --output WorldOfHorror-data
WOH-Butterscotch-Patcher-CLI.exe --mode apk      --woh "C:\Games\World of Horror" --output WorldOfHorror.apk
```

## Supported versions

- 0.9.84, only with this `data.win` (SHA-256):
  `9619E8025C1AE764B2E1B0255883648C2F88020FF4A77007BD856744A4AEBDA3`
- 1.2.3.X. Tested: 1.2.3.1, 1.2.3.2 and 1.2.3.4. Others are accepted too: the patcher
  stops with an error if their code does not fit. `data.win`, `wohgame.app` and
  `worldofhorror.exe` must be from the same version.

After a game update, build again and install over the old one. The saves stay.

## State

Both versions run on the console at about 28-30 fps in menu, town and mysteries.
A whole playthrough has not been checked. Mod characters, mysteries, events and
fights were tested on the console in both versions. On Android both
run at full speed on a Pixel 5a, checked up to the first town and mystery.

## License and legal

Unofficial fan project, not affiliated with or endorsed by panstasz, Ysbryd
Games, YoYo Games, Sony, Google or Valve. World of Horror belongs to its owners.
You need your own legal copy. What the patcher makes contains the game:
it is for your own use, do not share it.

The patcher is free software under the AGPL-3.0 (`LICENSE.txt`), without any
warranty. The game's art used for icons, LiveArea and trophies is not covered by
that license. `THIRD-PARTY-NOTICES.txt` has the licenses of everything included.

## Included third-party software

- Butterscotch (AGPL-3.0): the finished apps. The licence, the source commit and
  the changes made for this game are in `_internal/resources/apps`.
- UndertaleModTool CLI 0.9.2.0 (GPL-3.0), with its `LICENSE.txt`.
- FFmpeg, with its licence.
- Android SDK `zipalign` and `apksigner`, with Google's `NOTICE.txt`.
- Eclipse Temurin/OpenJDK runtime, with its legal files.
