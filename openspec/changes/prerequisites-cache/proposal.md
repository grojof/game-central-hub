# Proposal

## Why

The server installer gets its prerequisites in a different way for each one, and checks almost
none of them (`analysis/2026-11-28-redesign.md` §2.1, §4.5):

- **Python is installed system-wide.** The installer installs Python 3.14 from python.org for the
  whole machine, or uses whichever 3.14 it finds, and then builds a virtual environment from it.
  The panel's Python can therefore change under it when something else updates or removes that
  Python. python.org also stops producing this installer from Python 3.16 on.
- **Downloads are not verified.** Visual C++, DirectX and WinSW come from whatever the URL serves
  at that moment, with no hash check:
  - Visual C++ uses an "always latest" link, or winget;
  - WinSW is skipped altogether once a copy exists, so it is never updated or verified.
- **Nothing is kept for the next time.** Every update downloads the same things again, and a
  server without internet can only install if someone drops the files by hand into
  `setup\redist\`.
- **Visual C++ is checked by DLL presence**, not by version, so an old runtime is never updated.
- **An operating system DLL is copied.** The installer copies `dsound.dll`, taken from another
  Windows, into `System32`. Redistributing OS files is not allowed. Decision 9 (§5) is to verify on
  a clean VM and warn instead of copying.
- **A problem appears only when the game fails.** Nobody is told a prerequisite is missing until a
  game fails to start with `0xC0000135`, and the operator has to know what that means
  (`docs/games.md`).
- **`C:\gamehub` is writable by any local user.** It inherits the permissions of `C:\`. The panel
  and the games run as LocalSystem from inside it, so a local user could replace a program that
  Windows then runs as SYSTEM, or read `config.yaml` and its `secret_key`. Moving Python into
  `C:\gamehub\python` makes this more important, so the owner asked to fix it in this change.

Change 8 (`release-distribution`) relies on this change's cache of verified prerequisites.

## What Changes

- **One manifest of prerequisites.** `prerequisites.json`, at the root of the repository, pins
  every third-party file the installer uses: the embeddable Python, pip, Visual C++, DirectX June
  2010 and WinSW. Each entry has its version, official URL and SHA256. The same file also lists the
  Windows components that games need (Server Core App Compatibility, Media Foundation,
  `dsound.dll`) and how to check each one. Each pinned version follows the 14-day rule in
  `docs/dependencies.md`.
- **Verified downloads, kept in a cache.**
  - A file is used only if its SHA256 matches the manifest.
  - Files are kept in `C:\gamehub\cache` and reused on every update. They are downloaded again only
    when the manifest pins a new version, or when the cached copy no longer matches.
  - A file that does not match is deleted and named in the error.
  - Files no longer in the manifest are removed after a successful installation.
- **Everything is obtained before anything changes.** The installer fetches and verifies every file
  and builds the new Python runtime while the panel keeps running. Only then does it stop the
  service. A failed download leaves the panel running as it was, and the message says what to do.
- **Offline mode.** With `-Offline`, the installer never uses the network. It takes everything from
  the cache or from the package. If something is missing, it lists all of it and stops before
  changing anything.
- **The deploy tool brings the prerequisites from the PC.** `deploy.ps1` can download them on the
  PC into the project's `cache\`, verify them and send them in the package together with the
  Python packages (a wheelhouse). The server checks them again before using them. This replaces
  dropping files into `setup\redist\`, which is no longer read.
- **BREAKING: private Python, no system Python.**
  - The panel runs with its own embeddable Python 3.14.10 in `C:\gamehub\python`, with its packages
    installed from the verified wheelhouse. The installer no longer installs or uses a system
    Python, and no longer creates `app\.venv`.
  - An update rebuilds this runtime only when the pinned Python or the dependency lock changed. It
    is built next to the current one and swapped in, so a failure leaves the old runtime working.
  - The old `app\.venv` is removed after a successful update. A system Python installed by earlier
    versions is left alone, and the summary says the panel no longer uses it.
  - The parameters `-PythonInstallerVersion`, `-PythonInstallerUrl` and `-SkipPythonInstall` are
    removed.
- **Visual C++ by version.** The installed Visual C++ runtime version is read from the registry. The
  pinned version is installed only when the installed one is missing or older.
- **WinSW pinned and verified,** including a copy already on the server: one that does not match
  the pinned hash is replaced.
- **No OS DLL is copied any more.** The `dsound.dll` copy is removed. If `dsound.dll` (or another
  file the games need) is still missing after the Windows components are installed, the installer
  says which games may not start and what to do.
- **The panel shows the prerequisites.** The System page lists each prerequisite games need:
  whether it is present, which games need it and, when it is missing, what to do. It is checked
  live, so it changes after the operator fixes something, without reinstalling.
- **Only administrators can change `C:\gamehub`.** The installer sets the permissions of the
  installation folder: Administrators and SYSTEM have full control, and no one else has access.
  This also protects `config.yaml` and the database.
- **Installer and deploy messages in English.** `setup-server.ps1` and `deploy.ps1` are being
  largely rewritten, so their messages are now in English like the rest of the repository. The
  panel's UI stays bilingual. The Spanish `setup\redist\COLOCA_AQUI.txt` is removed.
- Out of scope:
  - SteamCMD: the panel downloads it, it updates itself, and it needs internet to download games
    anyway;
  - Windows components that come from Windows Update or an ISO (App Compatibility, Media
    Foundation): they are still installed as today, with the existing `-...Source` options, and
    are not cached;
  - a dedicated service account instead of LocalSystem (a later change);
  - permissions of game or data folders the operator moved outside `C:\gamehub`, which are
    documented as the operator's responsibility;
  - downloading releases of the panel itself (change 8);
  - the htmx 4.0.2 update.

## Capabilities

### New Capabilities

- `prerequisites-cache`: the prerequisites manifest, how a file is verified, the cache and its
  clean-up, offline mode, obtaining everything before anything changes, and the deploy tool
  bringing prerequisites from the PC.

### Modified Capabilities

- `panel-installer`:
  - "Supported Python version" and "Virtual environment matches the Python version" are removed,
    replaced by "Private Python runtime" and "The runtime matches the pinned Python and lock";
  - "Verified dependency installation" now installs from the verified wheelhouse;
  - "Only runtime files in the installed application" now also removes the old `.venv` as a
    leftover;
  - added: Visual C++ by version, game DLLs checked but never copied, WinSW pinned and verified,
    and the installation folder writable only by administrators.
- `deploy-tool`: "Package contains only what is needed" may now include the verified
  prerequisites and wheelhouse, and never `setup\redist`. The deploy tool runs `manage.py` with
  the private runtime.
- `panel-ui`: added "The System page shows the game prerequisites".

## Impact

- **Code:**
  - `setup/setup-server.ps1` is largely rewritten: manifest, cache, runtime build and swap, VC++
    version, WinSW, DLL report, ACL, English messages;
  - `setup/deploy.ps1`: fills the PC cache and the wheelhouse, puts them in the package, uses the
    new Python path for `manage.py`, English messages;
  - new `prerequisites.json`;
  - new `core/prerequisites.py`: reading the manifest and the live checks;
  - `routers/system.py`, `templates/system.html` and the locales;
  - `manage.py`: its docstring path;
  - `.gitignore`: `setup/redist` rules removed, `/cache/` kept;
  - `setup/redist/COLOCA_AQUI.txt` removed.
- **Tests:**
  - Pester for every new installer and deploy function, with downloads mocked;
  - pytest for the manifest, the live checks and the System page;
  - `installer-e2e` gains an offline update run and checks the private runtime, the service path
    and the folder permissions;
  - a check that the repository holds no third-party binaries.
- **Systems:** existing servers move from the system Python and `.venv` to `C:\gamehub\python` on
  their next update. The service definition is rewritten to the new executable. The first update
  after this change also resets the permissions of `C:\gamehub`, which may take a while on large
  game folders.
- **Dependencies:** no new Python packages. pip is now pinned in the manifest.
- **Docs:**
  - `docs/setup-production.md`, `docs/deploy.md`, `docs/games.md` (Windrose and DLLs),
    `docs/configuration.md` and `docs/dependencies.md` (wheelhouse);
  - `docs/architecture.md`, the `hub-core` skill, `THIRD_PARTY_NOTICES.md`, `README.md`;
  - CHANGELOG.
