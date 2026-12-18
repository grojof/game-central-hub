# Proposal

> Status: proposal only. Its design and tasks are written when the work starts, after
> `secure-remote-access` (owner's decision of 2026-12-18 to split them). This file keeps what is
> already known, so nothing is lost.

## Why

Game servers run as LocalSystem. The analysis listed this as a medium risk: a flaw in a game server
compromises the machine
([analysis/2026-11-28-redesign.md](../../../analysis/2026-11-28-redesign.md) §2.3 and decision 2 of
§5). The game servers are what players reach from the internet through the forwarded ports, whether
or not the panel itself is exposed.

The owner chose the minimal version: games under a limited account, while the panel stays
LocalSystem. Moving the panel itself would need a privileged helper for its self-update, which runs
the installer, and for the firewall.

## What is already known

**A probe on GitHub's disposable Windows machines.** It ran as LocalSystem through a scheduled
task, on the throwaway branch `probe/game-account`:
- `NetUserAdd` level 1, `NetUserSetInfo` 1003 and `LsaAddAccountRights` (`SeBatchLogonRight` plus
  the interactive, remote-interactive and network deny rights) work from LocalSystem. `net user /add`
  with a long password hangs on a prompt. After the deny rights, an interactive logon is refused
  (1385) and a batch logon works.
- `CreateProcessAsUserW` with the default desktop started a Python test game:
  - it ran as the account, with its driver's environment variables;
  - it wrote its own folder and was refused in `C:\Windows` and `C:\Program Files`;
  - the panel's Ctrl+Break helper closed it with exit code 0;
  - `kill_tree` ended it.

**An independent review of the first plan.** It found what a correct version must solve:
1. **Junctions.**
   - Any account can create a directory junction in its own folder. The panel, as LocalSystem,
     follows it when it deletes RocksDB `LOCK` files, writes driver config files, copies Windrose's
     Steamworks DLLs or Conan's mods, and zips backups.
   - Confirmed on 2026-12-18: `Path.rglob` from a game folder followed a junction into another
     folder.
   - Every panel file operation in a game folder needs one guard that refuses reparse points.
     Restore already checks resolved paths (`core/backup_manager.py`).
2. **Inherited handles.** `CreateProcessAsUserW` with inherited handles and no
   `PROC_THREAD_ATTRIBUTE_HANDLE_LIST` passes the panel's pipe to the game. The direct launch then
   never returns, so it times out, counts as a crash and is restarted.
3. **Passwords.**
   - Setting a password and logging on can race between two launches; a failed logon counts
     toward the lockout policy.
   - Prefer an S4U logon (`LsaLogonUser`, no password at all), or at least a global mutex around
     both steps.
4. **Window station.** The probe's test game never loaded `user32`. Unreal Engine servers do, and may
   die with 0xC0000142 without access to the window station. Probe with a test game that loads
   `user32`, with `lpDesktop=""` and an explicit grant, and with a real Unreal server.
5. **Language and renames.** Check the account's groups by SID (Users is S-1-5-32-545), and grant
   folders by SID, so a Spanish Windows or a renamed account works.
6. **Fallback.** A logon or profile failure must be a distinct launcher result, so the game starts
   as before with a notice, not a crash. Keep `breakaway_denied` for the direct path.
7. **Ctrl+Break.** The helper, as LocalSystem, attaches to a console the limited account controls.
   Run it with a duplicate of the game's token instead.
8. **Untested games.**
   - Test all five drivers under the account.
   - Give each server an opt-out, since an access error loops through automatic restarts.
9. **Continuous integration.**
   - A job in `ci.yml` driven by the `changes` job, so it can be required.
   - It covers the launcher, `console_signal`, `process_watch`, `processes`, `mock_server`,
     `drivers/base.py` and the account module.
   - The test game must be readable by the account; grant it in the test setup, never in the panel.
10. **Test barriers.** An autouse `no_account_changes` fixture, and `limited_game_account: false` in
    the test configurations.
11. **First grant.** The first `icacls` grant on a large folder runs under the server lock. A grant
    cut off half-way must not be skipped forever: use `/C /Q`, and check a file inside the folder.
12. **To document:**
    - members of Users hold the shutdown right;
    - a compromised account with the batch right can register its own S4U task;
    - install folders on other drives inherit Modify for Authenticated Users;
    - uninstalling should remove the account.

## What Changes (to be confirmed in the design)

- **The account.** Games run under `gamehub-games`, which the panel manages: Users only, the batch
  right, the other logons denied, and no stored password.
- **Folder permissions.** Modify only on the install folders of the games it runs.
- **File operations in game folders.** The panel refuses reparse points in every operation it does
  there.
- **Fallback.** A game that cannot use the account starts as before, with a notice on its page. A
  setting turns the account off, globally and per server.

## Capabilities

### New Capabilities
- `game-account`: the games run under a limited Windows account the panel manages (draft spec in
  this change, to be revised with the design).

### Modified Capabilities
- To be decided in the design: `server-lifecycle` (launch, stop helper) and `panel-security`
  (reparse points in game folders).

## Impact

To be detailed in the design:
- `core/launcher.py`, `core/game_process.py`, `core/game_runs.py`, `core/console_signal.py`;
- a new `core/game_account.py`;
- the drivers' file operations and `core/backup_manager.py`;
- a migration for the notice;
- `config.yaml`;
- a LocalSystem CI job;
- docs.

There are no installer changes.
