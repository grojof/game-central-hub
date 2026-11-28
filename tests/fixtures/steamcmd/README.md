# Recorded SteamCMD output

Real output from SteamCMD on Windows 11, used by the tests of the verified install
(change `server-runtime-and-jobs`, task 1.1). The code may only rely on SteamCMD strings and
behaviour that appear here. To add a case, record it the same way and keep it anonymised.

- Recorded: 2026-11-28, SteamCMD client version `1794537082`, Windows 11 (Spanish UI), anonymous login.
- Command shape: `steamcmd +@ShutdownOnFailedCommand 1 +@NoPromptForPassword 1 +force_install_dir <dir>
  +login anonymous +app_update <id> [validate] +quit`, `cwd` = the SteamCMD folder, stdin closed,
  stdout and stderr piped. Exact arguments and exit codes per case: `cases.json`.
- Anonymised: the recording folder is replaced by `C:\gamehub` (`steamcmd\`, `gameservers\<folder>`).
  From `content_log.txt` only the app and depot lines are kept (CDN host lines reveal the region).

| File | Case | Exit code |
|------|------|-----------|
| `first-run-self-update.txt` | first run of a freshly extracted SteamCMD with `+quit`: it updates itself and relaunches | 7 |
| `second-run-quit.txt` | next `+quit` run, already updated | 0 |
| `install-1007-validate.txt` | install of app 1007 (Steamworks SDK Redist) with `validate` | 0 |
| `update-1007-up-to-date.txt` | same app again, without `validate` | 0 |
| `install-70-no-subscription.txt` | app 70 (Half-Life, needs a licence) with anonymous login | 8 |
| `install-invalid-app.txt` | app 999999999 (does not exist) | 8 |
| `download-1963720.txt` | 462 MB install (Core Keeper Dedicated Server) with `validate` | 0 |
| `download-1963720.content_log.txt` | the lines SteamCMD's own `logs\content_log.txt` gained during that download | - |
| `appmanifest_1963720.during-{1,2,3}.acf` | the manifest each time it changed during that download | - |
| `appmanifest_1963720.acf`, `appmanifest_1007.acf` | manifests after a complete install | - |

## What the recordings show

1. **The outcome is one English line**: `Success! App '<id>' fully installed.`,
   `Success! App '<id>' already up to date.` or `ERROR! Failed to install app '<id>' (<reason>)`
   with reasons `No subscription` and `Missing configuration` (invalid app id). Failures exit 8.
2. **Other lines are localised**: the self-check lines (`[  0%] Buscando actualizaciones
   disponibles...`) follow the Windows display language, so they must never be matched. Output is UTF-8.
3. **Self-update**: the first run exits 7 after `Update complete, launching...` (the relaunched copy
   is not the process that was started); the next run exits 0. Completion is decided by the exit
   code of `+quit` runs, not by text.
4. **Stdout is fully buffered when piped**: every line, including all `Update state (0x61)
   downloading, progress: …` lines, arrives in one burst when SteamCMD exits (33.7 s into a 34 s
   download). Stdout can give the final result but not live progress or liveness.
5. **Live signals**: SteamCMD's `logs\content_log.txt` is written as it works, with timestamps, in
   English (`AppID <id> App update changed : Running Update,Downloading,Staging,`, `… Verifying
   Staged,`, `… Committing,`, `AppID <id> finished update`, `scheduler finished : … (result No Error, …)`),
   and the install folder grows in real time (439 MB of 462 MB after 6 s).
6. **Manifest**: written when the update starts (`StateFlags` `1026`, `BytesToStage` = total
   size), at the end of the download and when complete (`StateFlags` `4`, `UpdateResult` `0`). It is
   not updated continuously, so it gives the total for a percentage but not the progress itself.
7. **Two sessions at once** from the same SteamCMD folder, for different install folders, both
   completed (exit 0, manifests complete). The content log is shared, so its lines are filtered by app id.
