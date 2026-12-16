# RimDeck

[Polski opis](README.pl.md)

A modern, free mod manager for RimWorld on Windows. It downloads mods straight from the Steam Workshop and tells you what works with your game version before you press Play.

![RimDeck](docs/screenshot.jpg)

> Beta. RimDeck backs up your mod list before every change, but please keep a copy of important saves.

## Features

- **Workshop inside the app:** search, collections, pasted links, required mods added automatically.
- **Clear compatibility:** every mod is marked compatible, uncertain, incompatible or replaced by a newer version.
- **Check:** missing requirements, conflicts, wrong load order and duplicates, most with a one-click fix.
- **Sorting** by the mods' own rules and the community rules database.
- **Sets and backups:** switch mod lists, load the list from a saved game, share it with a friend.
- **Culprit finder:** enables half of your mods at a time until it finds the one that breaks the game.
- English and Polish interface.

## Install

1. Download `RimDeck-<version>.zip` from [Releases](../../releases).
2. Extract the folder anywhere you can write to, for example your Documents.
3. Start Steam, then run `RimDeck.exe`.

You need Windows 10 or 11 and the Steam version of RimWorld. Windows may show a SmartScreen warning because the program is not signed with a paid certificate. The full source is here, and each release has a SHA-256 checksum.

To uninstall, delete the folder. Your settings, sets and backups are in its `data` subfolder.

## Safety

No Steam password, no telemetry, no ads. Details and how to report a problem: [SECURITY.md](SECURITY.md).
Mods themselves are programs, so install only those you trust.

## Build it yourself

With Python 3.13 installed, run `build.bat`. Tests alone: `python -X utf8 test_rimdeck.py`.

Translations live in `ui/en.json`; the keys are the Polish texts from the code.

## Credits

- [Use This Instead](https://github.com/emipa606/UseThisInstead) and [No Version Warning](https://github.com/emipa606/NoVersionWarning) by emipa606 (MIT)
- [Community Rules](https://github.com/RimSort/Community-Rules-Database) and [Steam Workshop](https://github.com/RimSort/Steam-Workshop-Database) databases by the RimSort community (CC0)

## License

[GPL-3.0](LICENSE). As an additional permission under section 7, RimDeck may be used together with Valve's Steam library (`steam_api64.dll`) that comes with the game. That file is not included here.

Portions of the materials used to create this content/mod are trademarks and/or copyrighted works of Ludeon Studios Inc. All rights reserved by Ludeon. This content/mod is not official and is not endorsed by Ludeon. RimDeck is also not affiliated with Valve.
