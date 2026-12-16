<p align="center"><img src="docs/banner.jpg" alt="RimDeck: the modern, free mod manager for RimWorld on Windows"></p>

<p align="center">
  <a href="https://github.com/Stolec69/RimDeck/releases"><img src="https://img.shields.io/github/v/release/Stolec69/RimDeck?include_prereleases&label=download&color=e6b873&style=for-the-badge" alt="Download"></a>
  <a href="https://github.com/Stolec69/RimDeck/actions/workflows/build.yml"><img src="https://img.shields.io/github/actions/workflow/status/Stolec69/RimDeck/build.yml?label=tests&style=for-the-badge" alt="Tests"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPL--3.0-5d4d38?style=for-the-badge" alt="GPL-3.0 license"></a>
  <a href="https://ko-fi.com/stolec"><img src="https://img.shields.io/badge/ko--fi-support-c9774b?style=for-the-badge&logo=kofi&logoColor=white" alt="Support on Ko-fi"></a>
</p>

<p align="center"><b><a href="https://github.com/Stolec69/RimDeck/releases">Download for Windows</a></b> · <a href="README.pl.md">Polski opis</a> · <a href="../../issues/new/choose">Report a problem</a></p>

RimDeck downloads mods straight from the Steam Workshop, tells you what works with your game version, and fixes the usual problems before you press Play.

![Fixing missing mods and browsing the Workshop in RimDeck](docs/demo.gif)

> **Beta.** RimDeck backs up your mod list before every change, but please keep a copy of important saves.

## What it does

| | |
| --- | --- |
| **Workshop inside the app** | Search, browse collections or paste a link. Required mods are added for you. |
| **Clear compatibility** | Every mod is marked compatible, uncertain, incompatible or replaced by a newer version. |
| **One-click fixes** | Finds missing requirements, conflicts, duplicates and wrong load order, and fixes most of them. |
| **Smart sorting** | Uses the mods' own rules and the community rules database. |
| **Sets and saved games** | Switch between mod lists, or load the list straight from a saved game. Share it with a friend. |
| **Culprit finder** | Enables half of your mods at a time until it finds the one that breaks the game. |

| Home | Workshop | Check |
| --- | --- | --- |
| ![Home](docs/home.jpg) | ![Workshop](docs/workshop.jpg) | ![Check](docs/check.jpg) |

## Install

1. Download `RimDeck-<version>.zip` from [Releases](https://github.com/Stolec69/RimDeck/releases).
2. Extract the folder anywhere you can write to, for example your Documents.
3. Start Steam, then run `RimDeck.exe`.

You need Windows 10 or 11 and the Steam version of RimWorld. Windows may show a SmartScreen warning because the program is not signed with a paid certificate. The full source is here, GitHub builds each release from it, and every release has a SHA-256 checksum.

To uninstall, delete the folder. Your settings, sets and backups are in its `data` subfolder.

## Safety

No Steam password, no telemetry, no ads. Details and how to report a problem: [SECURITY.md](SECURITY.md).
Mods themselves are programs, so install only those you trust.

## Help the project

- Star the repository, so other players can find it.
- [Report a problem or suggest an idea](../../issues/new/choose).
- RimDeck is free and every feature stays free. If you want to say thanks, you can [leave a tip on Ko-fi](https://ko-fi.com/stolec).

## Build it yourself

With Python 3.13 installed, run `build.bat`. Tests alone: `python -X utf8 test_rimdeck.py`.

Translations live in `ui/en.json`; the keys are the Polish texts from the code.

## Credits

- [Use This Instead](https://github.com/emipa606/UseThisInstead) and [No Version Warning](https://github.com/emipa606/NoVersionWarning) by emipa606 (MIT)
- [Community Rules](https://github.com/RimSort/Community-Rules-Database) and [Steam Workshop](https://github.com/RimSort/Steam-Workshop-Database) databases by the RimSort community (CC0)

## License

[GPL-3.0](LICENSE). As an additional permission under section 7, RimDeck may be used together with Valve's Steam library (`steam_api64.dll`) that comes with the game. That file is not included here.

Portions of the materials used to create this content/mod are trademarks and/or copyrighted works of Ludeon Studios Inc. All rights reserved by Ludeon. This content/mod is not official and is not endorsed by Ludeon. RimDeck is also not affiliated with Valve.
