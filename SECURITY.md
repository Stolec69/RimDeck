# Security

## Reporting a problem

Please use **Security → Report a vulnerability** on this repository, not a public issue. Only the newest release is supported.

Before you paste a log, remove your Windows user name from any paths in it.

## What RimDeck does and does not do

- It never asks for your Steam password. Downloads go through the Steam client you are already signed in to, using the Steam library that ships with your copy of the game.
- It has no account, no telemetry, no ads and no automatic updates.
- It connects only to Steam (`steamcommunity.com`, `api.steampowered.com`, Steam image servers) and to GitHub (`raw.githubusercontent.com`) for the public compatibility databases. Plain HTTP redirects are refused.
- The window talks to a local server that listens only on `127.0.0.1`, on a random port, and rejects every command without a random token created at each start. Other computers and web pages cannot control it.
- Text from mods is shown as plain text, never as HTML, and the page cannot load scripts from outside.
- Broken or hostile mod files are size-limited and listed as broken instead of stopping the program.

`test_rimdeck.py` checks these rules.

## What it cannot protect you from

- **Mods are programs.** RimWorld runs their code with your user rights. RimDeck checks compatibility, not safety. Install mods from authors you trust.
- Malware that already runs on your computer under your account.
- Copies of RimDeck from other places. Download it only from this repository's Releases page.

Releases built by GitHub Actions can be verified with `gh attestation verify RimDeck-<version>.zip --repo <owner>/<repo>`.
