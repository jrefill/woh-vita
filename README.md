# WORLD OF HORROR for PS Vita

Unofficial port of [WORLD OF HORROR](https://store.steampowered.com/app/913740/WORLD_OF_HORROR/) (PC version 1.2.3.X or 0.9.84), running on [Butterscotch](https://github.com/ButterscotchRunner/Butterscotch). Both can also be built for Android.

The game's code and data are not included. **You need your own PC copy.**

Slopcoded with Claude, tested on a real Vita.

## Install

1. Download `WOH-Butterscotch-Patcher.zip` from the [releases](../../releases), extract it and run `WOH-Butterscotch-Patcher.exe` (Windows).
2. Select the game's `data.win`. For 1.2, keep `wohgame.app` in the same folder.
3. Choose a build type:
   - **One VPK**: everything inside. Install it and play.
   - **Small VPK + data**: install the VPK, copy the data folder to `ux0:data/`.
   - **Data only**: for the VPK from releases.
   - **Android APK**: for 64-bit devices with Android 7 or newer.

The Vita needs `libshacccg.suprx`. Trophies need NoTrpDrm (optional).

`WOH-Saves.exe` (in the patcher ZIP) moves your save between PC, Vita and Android.

## Director's Notes

Hey, the Director here.

This is a port of World of Horror for the PS Vita, written entirely by Opus 5.6 under my direction.
We used two different approaches: Yoyo loader and Butterscotch. The Yoyo loader version is 0.9.84 only and requires a Loop Cat copy, while the Butterscotch one is 0.9.84 and the latest 1.2.

Honestly, just use the Butterscotch one. They have all the same features: full game, achievements, mod support. The only reason I'm including the Yoyo loader version is because it took a while, so I might as well share it, maybe something in it's source could prove useful to someone. 

It runs at a steady 30 fps with minimal hicks, sharp text, mostly fluid animation, small load times.

Oh yeah, it can also be compiled for android, although you can also use Winlator and it's basically the same.

I would appreciate any Issues with bugs you find.

Tips are appreciated.

## Tips

<div align="center">
  <a href="https://buymeacoffee.com/jrefill">
    <img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" alt="Buy Me a Coffee" height="48">
  </a>
</div>
<div><p></p></div>

| Coin | Address |
|---|---|
| Soylana (SOL) | `146DASjG8fNzrCv6f7tXJXppML5Wfu6GDfZGH8e4RJbb` |
| Bitcoin (BTC) | `bc1prfkvf3fr4t7uz46xzd9g3xsnpupe2ydtuxkj3fs6nkghyq6z0e8sga39l4` |
| Ethereum (ETH) | `0xA21d2955Ab19871aB09d75bd8168752b343d523C` |

## Controls

| | |
|---|---|
| Touch, or left stick + Cross | Cursor and click |
| Circle | Right click (take back the last combat move) |
| D-pad | Jump between buttons |
| L / R | Turn pages |
| Hold L + R for 3 s | Restart |

## Mods

Put each mod in its own folder in `ux0:data/wohbs12/mods` (1.2) or `ux0:data/wohbs/mods` (0.9.84). Steam Workshop items work as they are.

## Credits

panstasz and Ysbryd Games (the game), the Butterscotch developers (AGPL-3.0), Rinnegatamante (vitaGL).

## License and legal

- The port, the patcher and the build scripts are licensed under the [AGPL-3.0](LICENSE), without any warranty. Use them at your own risk. Libraries and tools: [THIRD-PARTY-NOTICES.txt](THIRD-PARTY-NOTICES.txt).
- This is an unofficial fan project. All trademarks belong to their owners.
- Files made by the patcher contain the game. They are for your own use, don't share them.
