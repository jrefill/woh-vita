# WORLD OF HORROR YoYo Patcher

Runs World of Horror 0.9.84 on GameMaker's own (YoYo) runner, taken from Loop
Cat, on the PS Vita. You supply both games; the patcher does not contain
or download World of Horror or Loop Cat.

There is also the separate Butterscotch patcher, which needs no Loop Cat and can
build version 1.2 and Android apps as well.

## Use

1. Extract the whole patcher ZIP to a writable folder.
2. Run `WOH-YoYo-Patcher.exe` to open the desktop interface.
3. Select World of Horror 0.9.84's `data.win` or original ZIP.
4. Select the unmodified Loop Cat 1.1.2 APK.
5. Choose the build type: one VPK, a small VPK + data, or data only.
6. Choose where to save the result and click the build button.

The interface shows each build phase, a live log, cancellation controls, and a
button to reveal the completed file. The separate
`WOH-YoYo-Patcher-CLI.exe` remains available for scripts and automation.

The input files must match these exact SHA-256 values:

- World of Horror 0.9.84 `data.win`:
  `9619E8025C1AE764B2E1B0255883648C2F88020FF4A77007BD856744A4AEBDA3`
- Loop Cat 1.1.2 APK:
  `67B2AA9FA42548A3FC2AD93757298E8D20F2FE28FC22819F29D2B2404BE2EAD5`

## Build types

Runs on the console: menu, town, mysteries and fights load, at about 28-30 fps in
town. A whole playthrough has not been checked. Needs `kubridge.skprx` and
`libshacccg.suprx`, but not "Enable Unsafe Homebrew"; trophies also need the
NoTrpDrm plugin.

```text
WOH-YoYo-Patcher-CLI.exe --mode vpk      --woh ... --loop-cat ... --output WorldOfHorror.vpk
WOH-YoYo-Patcher-CLI.exe --mode vpk-data --woh ... --loop-cat ... --output WorldOfHorror.vpk
WOH-YoYo-Patcher-CLI.exe --mode data     --woh ... --loop-cat ... --output WorldOfHorror-data
```

- `vpk` makes one VPK with everything inside.
- `vpk-data` makes a VPK of about 3 MB and a `WorldOfHorror-data` folder beside
  it. Install the VPK, then copy the `woh` folder inside to `ux0:data/`, giving
  `ux0:data/woh/gm` and `0.pvr` to `9.pvr`. Later game changes only need the
  changed files copied.
- `data` makes only the `woh` folder, for when the small VPK is already installed.

The VPKs use title ID `WOHYY0984`, so installing one replaces the other. With
vitacompanion running on the Vita, `tools/vita_test.py test WorldOfHorror.vpk`
installs, launches and collects results, sending only what changed.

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
work in builds made since 2026-12-26, with every build type. Older builds must
be made and installed again once.

1. Start the game once. It creates `ux0:data/gms/WOHYY0984/assets`, which also
   holds the save (`save.ito`).
2. Copy the mod's `character`, `custom` or `mystery` folder into it. All mods
   share these three folders, so merge them, without a folder per mod:

   ```text
   ux0:data/gms/WOHYY0984/assets/character/some_character.ito
   ux0:data/gms/WOHYY0984/assets/character/some_character/portrait.png
   ux0:data/gms/WOHYY0984/assets/mystery/other_mystery.ito
   ```

3. Restart the game. To remove a mod, delete its files, not `save.ito`.

- Pictures must be PNG, sounds OGG.
- Two mods with a file of the same name cannot be used together.
- A mod must suit version 0.9.84. Mysteries need all eight stages. Many
  Workshop mods are made for 1.2: use the Butterscotch build of 1.2 for those.
- Events that lead on to files through Steam's `workshop` folder do not work in
  this build.
- Finish a saved playthrough before you add or remove mods.
- Mods that replace `data.win` are not supported.

## License and legal

Unofficial fan project, not affiliated with or endorsed by panstasz, Ysbryd
Games, YoYo Games, Sony or Valve. World of Horror and
Loop Cat belong to their owners. You need your own legal copies. What the patcher makes contains the game (and Loop Cat's runner):
it is for your own use, do not share it.

The patcher is free software under the AGPL-3.0 (`LICENSE.txt`), without any
warranty. The game's art used for icons, LiveArea and trophies is not covered by
that license. `THIRD-PARTY-NOTICES.txt` has the licenses of everything included.

## Included third-party tooling

- UndertaleModTool CLI 0.9.2.0 (GPL-3.0); its `LICENSE.txt` is included beside
  the tool.
- YoYo Loader standalone builder; its license is included.
- FFmpeg (GPL-3.0); its license is included.

