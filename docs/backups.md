---
type: how-to
title: "Backups and restore"
description: "Create, download, upload, import and restore game server backups from the panel, including old backups from another server or host."
tags: [backups, restore, enshrouded, panel]
audience: operator
related: [deploy.md, games.md, adding-drivers.md]
---

# Backups and restore

Everything is done in the panel: **game server → Backups tab**. Each backup is a ZIP in
`C:\gamehub\gameservers\backups` (key `paths.backups` in [configuration.md](configuration.md)).

## Actions

| Button | What it does |
|-------|----------|
| **Create backup** | ZIP with the paths defined by the game's driver (saves + config) |
| **Upload backup** | Uploads a `.zip` from your browser |
| **Import folder** | Turns a folder or ZIP that is already on the server (`<backups>\import\` or an absolute path) into a backup |
| **Download** | Downloads the ZIP |
| **Restore** | Restores the ZIP over the installation (the server must be **stopped**) |
| **Delete** | Deletes the ZIP |

## Automatic backups

The nightly maintenance makes one backup per server and day: it stops the game cleanly first,
so the copy is never taken while the game writes it ([games.md](games.md#running-unattended)).
These backups are marked **Automatic** in the table.

- **How many are kept:** the last 7 per server, unless you change it on the **Maintenance** card
  (from 1 to 100). The oldest automatic backups beyond that number are deleted, file and record.
  Manual, uploaded and imported backups are never deleted by this.
- **Disk use:** at most that many ZIPs per server, each the size of a manual backup. Look at the
  sizes in the table to know how much 7 take.
- **When a backup fails** (for example, the disk is full), the last maintenance result on the card
  says why, and the game is started again anyway.

## Which ZIPs the restore accepts

The restorer only writes inside the driver's backup paths and discards everything else
(executables, logs, DLLs…). It accepts:

- The panel's own layout (paths relative to the installation folder).
- The same layout inside an extra root folder (`MyServer/savegame/...`).
- Whatever the driver knows how to relocate. In Enshrouded: loose save files
  (`3ad85aea`, `3ad85aea-1`…) or a renamed folder such as `savegame_backup/`.

If two files in the ZIP would go to the same destination (for example a folder with several
`savegame_<date>/` copies), the restore is rejected so saves don't get mixed. If the ZIP
contains nothing recognizable, it fails: it never reports a false success.

```mermaid
flowchart LR
    Z["ZIP"] --> P["Plan destinations<br/>direct path → without root folder → driver"]
    P --> Q{"Duplicate<br/>destinations or empty?"}
    Q -- "Yes" --> X["Reject<br/>without touching anything"]
    Q -- "No" --> S["Move current save aside<br/>(only if the ZIP contains a save)"]
    S --> W["Write files"]
    W --> F["Driver adjustments<br/>e.g. bind IP → 0.0.0.0"]

    classDef action fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
    classDef decision fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef safeguard fill:#dcfce7,stroke:#16a34a,color:#14532d
    classDef stop fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
    class Z,P,W action
    class Q decision
    class S,F safeguard
    class X stop
```

## Restore an old backup (another PC or host)

Example with Enshrouded: you have the save folder `savegame_backup` and its
`enshrouded_server.json` on your PC.

**With the deploy tool (recommended).** `deploy.bat` → **3. Install a game**, if the
server doesn't exist yet, or **4. Restore a save copy**, if it already exists and is stopped:

- Folder or ZIP: `...\MyWorld\savegame_backup`
- Extra files: `...\MyWorld\enshrouded_server.json`

The tool packages the backup, uploads it, restores it and leaves it registered in the
*Backups* tab. You don't need to start the game first. Guide: [deploy.md](deploy.md#install-a-game).

**From the panel.**

1. Create the game server (**Add server** → *Enshrouded* → *Install / Update*) and leave it stopped.
2. Compress the save folder and the JSON into a ZIP and upload it with **Upload backup**. If it is
   already on the server, in `C:\gamehub\gameservers\backups\import\`, use **Import folder**.
3. Click **Restore** on that row.
4. Read the message: restored files, where the previous save was moved
   (`savegame.pre-restore-<date>`) and whether the bind IP was fixed. If something fails halfway, the
   error also tells you where the moved save is.
5. Start the server.

Don't upload the folder that contains **all** your backups (`savegame`, `savegame_03122025`, …):
pick a single save.

### Enshrouded notes

- The dedicated server's save is always named `3ad85aea*`. A save from a
  **local** (non-dedicated) world has a different identifier and the server won't load it unless you rename it.
- An `enshrouded_server.json` from a hosting provider usually sets `"ip"` to the host's public IP; the
  restorer changes it to `0.0.0.0`. The `queryPort` is kept: if it isn't the default `15637`,
  forward it on the router (the driver opens the Windows firewall when the game starts).
- `*.new` files are half-finished writes and are ignored.
- A ZIP with only `enshrouded_server.json` restores the configuration without touching the save.
- More driver details in [games.md](games.md).
