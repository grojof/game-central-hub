# RuneScape: Dragonwilds settings file

`DedicatedServer.ini` is the file the real dedicated server wrote on its first start, with no
settings file and no arguments other than `RSDragonwilds -log` (change `dragonwilds-driver`,
task 1.1). The driver tests read and edit it; they must never rely on a key or format that does not
appear here or in that change's design.

- Recorded: 2026-12-12, Steam app 4019830, build 27267061, Windows 11, launched from
  `RSDragonwilds/Binaries/Win64/RSDragonwildsServer-Win64-Shipping.exe`.
- Written by the game to `RSDragonwilds/Saved/Config/WindowsServer/DedicatedServer.ini`: UTF-8
  without a BOM, CRLF line ends, the `;METADATA` comment first. The bytes are kept as they are
  (`tests/fixtures/** -text` in `.gitattributes`).
- No personal data: `OwnerId` is empty, and `ServerName`, `DefaultWorldName` and `ServerGuid` are
  values the game generated at random.
