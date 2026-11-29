# Design

## Context

`setup/setup-server.ps1` (856 lines, Spanish messages) installs the panel on Windows Server 2019,
2022 and 2025, including Server Core. It runs as Administrator from the source folder, either by
hand or through `deploy.ps1`, which sends a ZIP of the project over WinRM. What it does today:

- **Python:** it finds a Python 3.14 through `py -3.14` or the PATH. Otherwise it downloads the
  python.org installer for 3.14.10 and installs it for all users. Then it builds
  `C:\gamehub\app\.venv` from that Python and installs `requirements.txt` with `--require-hashes
  --only-binary=:all:`.
- **Visual C++:** it checks three DLLs in `System32`. If any is missing, it uses
  `setup\redist\VC_redist.x64.exe`, or winget, or the "latest" `aka.ms` link. Nothing is verified.
- **DirectX:** it uses the offline June 2010 package from `setup\redist`, or `dxwebsetup.exe`.
  Then it copies `dsound.dll`, `d3dx9_43.dll` and `xinput1_3.dll` from `setup\redist` into
  `System32` if they are still missing.
- **Windows components:** the App Compatibility FOD (on Server Core only) and Media Foundation come
  from Windows Update or the `-...Source` options.
- **WinSW:** it uses `C:\gamehub\tools\WinSW.exe` if that exists. Otherwise it copies it from
  `setup\redist`, or downloads v2.12.0 from GitHub without a hash.
- **Folders:** `C:\gamehub` is created with the permissions it inherits from `C:\`, which give
  Authenticated Users modify access.

`setup\redist\` is git-ignored except for a Spanish `COLOCA_AQUI.txt`. `/cache/` is already
git-ignored. The deploy tool asks whether to include `setup\redist` in the package. Its
`Invoke-Manage` runs `app\.venv\Scripts\python.exe manage.py`.

The panel reads nothing about prerequisites. The System page shows only CPU and memory. Drivers
(`drivers/*.py`) do not declare what they need. Only `docs/games.md` says that Windrose (Unreal
Engine 5) needs App Compatibility, Media Foundation and DirectX.

**Facts checked for this design:**

- **Python documentation (3.14, "Using Python on Windows"):**
  - The embeddable package includes the standard library as a ZIP of `.pyc` files, `python.exe` and
    `python314.dll`. It excludes pip, Tcl/Tk and the docs.
  - It is "(almost) fully isolated" and ignores the registry and environment variables.
  - Its `._pth` file lists the module search path exactly.
  - "Third-party packages should be installed by the application installer alongside the embedded
    distribution."
  - The traditional full installer "is deprecated since 3.14 and will not be produced for Python
    3.16 or later".
- **pip:** its documentation offers `pip.pyz` as experimental and "not for production". pip's own
  `__main__` supports running from its wheel (`python pip-X.whl/pip ...`). The spike (task 1.1)
  confirms this on the embeddable 3.14.10.
- **WinSW (GitHub releases, read 2026-11-29):**
  - v2.12.0 dates from 2023-01-28;
  - v2.13.0 from 2026-11-15;
  - v2.14.0 from 2026-11-23, with `WinSW-x64.exe` published with a SHA256 digest;
  - `v.2.14.1` has no assets.
  - Under the 14-day rule (`docs/dependencies.md`), v2.13.0 is eligible today and v2.14.0 on
    2026-12-07.
- **Visual C++:** Microsoft Learn offers only the "latest" permalink `aka.ms/vc14/vc_redist.x64.exe`
  for v14. The winget manifest for 14.52.37029.0 (released 2026-11-06) gives a fixed
  `download.visualstudio.microsoft.com/download/pr/<guid>/<sha256>/VC_redist.x64.exe` address with
  its SHA256.

**Spike (task 1.1, 2026-11-29, Windows 11, in the scratchpad).** The embeddable 3.14.10 ZIP (SHA256
`90905e64...`, matching the python.org release page) was run with pip 26.2.2, the version bundled
with 3.14.10. Results:

- **pip from its wheel:** `python.exe pip-26.2.2-py3-none-any.whl/pip --version` works.
- **Downloading the lock:** `pip download --require-hashes --only-binary=:all:` fetched the 29
  locked wheels in 5.9 s.
- **The offline second run:** with `--no-index --find-links`, every wheel was reported "already
  downloaded", in 2.5 s with no network.
- **Installing:** `pip install --target Lib\site-packages` installed exactly the 29 locked versions
  in 18 s, and `pip list --path` returns them as JSON. No `.pth` file is installed.
- **The `._pth` of D4:** `sys.flags` shows `isolated=1`, `no_site=1` and `safe_path=True`, and
  `site.ENABLE_USER_SITE` is `None`. The path is exactly the ZIP, the runtime folder,
  `Lib\site-packages` and the AppDir.
- **The panel:** `run.py`, started with the working directory `C:\`, served `/login` (200), and
  `manage.py --help` worked.
- **Runtime DLLs:** the embeddable ships its own `vcruntime140.dll` and `vcruntime140_1.dll`, so
  the panel does not depend on the system Visual C++ runtime. The games still do.

The NuGet fallback is not needed.

**Pinned values (task 1.2, 2026-11-29).** Each was downloaded twice, and the two hashes were the
same.

- **Python:** embeddable 3.14.10 (`90905e64...`, as published on python.org).
- **pip:** 26.2.2, the same bytes as the wheel bundled with CPython 3.14.10, released
  2026-10-20.
- **Visual C++:** 14.52.37029.0 (`9c02c9ed...`, as in the winget manifest), Authenticode-signed by
  Microsoft Corporation.
- **DirectX:** June 2010 (`053f76dc...`), signed by Microsoft Corporation.
- **WinSW:** 2.12.0 (`05b82d46...`, not signed).
- **The Visual C++ registry key** `HKLM\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\X64`
  exists with `Installed`, `Version` (`v14.51.36247.00` on this machine), `Major`, `Minor`, `Bld`
  and `Rbld`, and so does its `WOW6432Node` twin.

## Goals / Non-Goals

**Goals:**

- Every third-party file is pinned by version, official address and SHA256, and verified on every
  use.
- Downloads are cached once, an installation can run without internet, and the panel stays up when
  a download fails.
- The panel runs from a private Python runtime that nothing else on the machine can change.
- An update swaps the runtime atomically.
- No OS file is copied. Missing game DLLs are reported, by the installer and on the System page.
- `C:\gamehub` can be changed only by Administrators and SYSTEM.
- The installer and deploy messages are in English.

**Non-Goals:**

- SteamCMD: the panel downloads it, it updates itself, and it needs the network anyway.
- Caching Windows components (FOD, Media Foundation). They come from Windows Update or an ISO.
- A dedicated service account.
- Signing the panel's own package (change 8 adds release checksums).
- Securing folders the operator moved outside the installation folder.
- Translating the installer into Spanish.

## Decisions

### D1. One manifest, `prerequisites.json`, at the repository root

**What it is.** An ASCII JSON file, read by `setup-server.ps1` and `deploy.ps1` (PowerShell 5.1
`ConvertFrom-Json`) and by the panel (`core/prerequisites.py`). It lives at the root so it travels
with the application: the installer copies it into `app\`, where the panel reads it. It has two
lists:

```json
{
  "schema": 1,
  "downloads": [
    {"id": "python", "version": "3.14.10",
     "url": "https://www.python.org/ftp/python/3.14.10/python-3.14.10-embed-amd64.zip",
     "file": "python-3.14.10-embed-amd64.zip", "sha256": "<64 hex>"},
    {"id": "pip", "version": "<the pip bundled with 3.14.10>", "url": "https://files.pythonhosted.org/...",
     "file": "pip-<v>-py3-none-any.whl", "sha256": "..."},
    {"id": "vc_redist", "version": "14.52.37029.0", "url": "https://download.visualstudio.microsoft.com/download/pr/.../VC_redist.x64.exe", ...},
    {"id": "directx", "version": "9.29.1974", "url": "https://download.microsoft.com/download/8/4/A/84A35BF1-DAFE-4AE8-82AF-AD2AE20B6B14/directx_Jun2010_redist.exe", ...},
    {"id": "winsw", "version": "2.12.0", "url": "https://github.com/winsw/winsw/releases/download/v2.12.0/WinSW-x64.exe", ...}
  ],
  "game_prerequisites": [
    {"id": "vc_runtime", "check": {"vc_runtime_min": "14.52.37029.0"}, "provided_by": "vc_redist"},
    {"id": "directx", "check": {"system_files": ["d3dx9_43.dll", "xinput1_3.dll"]}, "provided_by": "directx"},
    {"id": "app_compat", "check": {"system_files": ["opengl32.dll"]}, "provided_by": "windows:ServerCore.AppCompatibility"},
    {"id": "media_foundation", "check": {"system_files": ["ResampleDmo.dll"]}, "provided_by": "windows:Server-Media-Foundation"},
    {"id": "dsound", "check": {"system_files": ["dsound.dll"]}, "provided_by": "windows"}
  ]
}
```

**How the values are chosen.**

- The hashes and the pip version are recorded at apply time from the official sources (task 1.2).
- WinSW is 2.12.0, the version servers already run. 2.13.0 is eligible by date, but its release
  calls itself "largely experimental", has breaking changes, and publishes `WinSW-x64.exe_Release`
  instead of `WinSW-x64.exe`. 2.14.0 fixes the file names but is eligible only from 2026-12-07.
  Moving to 2.14.x is a later, separate bump.
- The Visual C++ version is the newest eligible winget version, at its fixed CDN address. The
  address embeds the hash, so it cannot silently change content.

**What the test suite checks:**

- each download has an HTTPS address on an allowed host (`www.python.org`,
  `files.pythonhosted.org`, `download.visualstudio.microsoft.com`, `download.microsoft.com`,
  `github.com`), a version, a file name without path separators and a 64-hex SHA256;
- ids are unique;
- every `provided_by` is either a download id or a `windows` source.

**Why not:**

- *Authenticode-only checks for Microsoft's "latest" links* would accept whatever Microsoft serves
  next. That is not reproducible, and a version check is still needed.
- *Keeping URLs in the script*, as today, leaves nothing for the panel or the deploy tool to read,
  and no single place to bump versions.
- *`setup/prereqs.json`*, as the analysis suggested: `setup/` is not copied into the application,
  and the panel needs the checks.

### D2. Cache layout, verification and download

**Where files go.**

- Cache: `<InstallRoot>\cache\<id>\<version>\<file>`, plus `<InstallRoot>\cache\wheels\` for the
  Python packages.
- On the PC, the same layout under the project's `cache\`.
- In a package: `prerequisites\` at its root.

These functions live in `setup/prerequisites.ps1`, which `setup-server.ps1` and `deploy.ps1` both
dot-source, along with `Invoke-Python` and `Get-PipFailureMessage`.

**How a file is obtained (`Get-Prerequisite`).** It looks in order:

1. the cache;
2. the package's `prerequisites\` (copied into the cache);
3. a download, unless offline.

The cached copy is hashed with .NET's `SHA256` each time it is used, not only after download. It
does not use `Get-FileHash`: an apply-time integration test showed that Windows PowerShell 5.1
started from an environment with PowerShell 7's module path cannot find it. A mismatch deletes the file and moves on to the next source.

**How a download is made safe.**

- The download goes to `<file>.part` with `Invoke-WebRequest -UseBasicParsing`. TLS 1.2 is forced
  on PowerShell 5.1, and `$ProgressPreference` is silenced, which makes `Invoke-WebRequest` many
  times faster.
- The file is hashed, then renamed into place. A leftover `.part` is deleted before any attempt.
- Only manifest entries can be downloaded, because the function takes a manifest entry, not a URL.

**Clean-up after a successful installation.** Folders under `cache\<id>\` whose version is not in
the manifest are removed, along with wheels that the lock no longer names (matched by file name
against the lock's `name==version`). Nothing is removed on failure.

**Why not:**

- *Content-addressed names (`cache\<sha256>`)* are harder to read for an operator who copies files
  by hand.
- *`Start-BitsTransfer`* is not available in WinRM sessions without extra setup.

### D3. Python packages: one wheelhouse, filled and installed by the embeddable Python's own pip

**The tool interpreter.** The embeddable Python, with pip run from its pinned wheel, is the only
Python the installer and the deploy tool use. The PC does not need a Python either.

**Filling the wheelhouse.**

1. Offline first:
   `python.exe <pip.whl>\pip download --no-index --find-links <cache\wheels> --find-links <package\prerequisites\wheels> --dest <cache\wheels> --require-hashes --only-binary=:all: -r requirements.txt`.
   With every wheel present, this makes no network request.
2. If that fails and the installer is online, the same command with the index (no `--no-index`)
   downloads what is missing.
3. Offline, the missing names, parsed from pip's "No matching distribution" output, join the
   missing-files list.

pip checks every wheel against the lock's hashes (`--require-hashes`). On the PC, the deploy tool
adds `--platform win_amd64 --python-version 3.14 --implementation cp --abi cp314`, so an ARM64 PC
running the amd64 embeddable under emulation still fetches the server's wheels.

**Installing.** `pip install --no-index --find-links <cache\wheels> --require-hashes
--only-binary=:all: --target <runtime>\Lib\site-packages -r requirements.txt`. The existing
`Get-PipFailureMessage` keeps naming the package for hash, unhashed and missing failures.

**Why not:**

- *`pip.pyz`*: experimental, and pip itself says not for production.
- *A system or NuGet Python to run pip*: a second Python to pin and verify. NuGet is kept as the
  fallback if the spike fails (Open Questions).
- *Unpacking wheels by hand*: that reimplements pip's RECORD, data and scripts handling.

### D4. The private runtime: built aside, recorded, swapped

**Layout.** `<InstallRoot>\python\` is the extracted embeddable ZIP plus `Lib\site-packages`. Its
`python314._pth` is rewritten to:

```
python314.zip
.
Lib\site-packages
<AppDir>
```

There is no `import site`, so no user site-packages and no `.pth` processing (the spike checks
that no locked package needs one). The application folder is listed explicitly, so `run.py` and
`manage.py` import the panel's modules whatever the working directory.

**The build record.** `runtime.json` holds the Python version, the SHA256 of the embeddable ZIP,
the SHA256 of `requirements.txt` and the AppDir.

**Reuse.** The runtime is reused when `python.exe`, `python314._pth` and `runtime.json` exist and
the record matches.

**Build and check.** Otherwise the installer builds `python.new\` while the service still runs:

1. delete any leftover `python.new\`;
2. extract with `[IO.Compression.ZipFile]::ExtractToDirectory`;
3. write the `._pth` file;
4. install the wheelhouse;
5. check: `python.exe -c` imports the panel's direct dependencies (those of `requirements.in`), and
   `pip list --path Lib\site-packages --format=json` equals the lock's name/version set ("exactly
   the locked versions");
6. write `runtime.json` last.

**Swap.** After the service stops, `python` is renamed to `python.old` and `python.new` to
`python`. These are renames on the same volume, so the swap is instant. If a later step fails, the
swap is reversed before the service is restarted. On success `python.old` is deleted.

**The service.** The WinSW XML points to `<InstallRoot>\python\python.exe -u run.py`, with the
working directory AppDir. `-u` replaces `PYTHONUNBUFFERED`, which the isolated embeddable Python
ignores (the spike showed `ignore_environment=1`); without it the service log would arrive late. `.venv` stays in `KeepInApplication`, so the copy never removes it. The finish
phase removes it once the service runs on the new runtime: until the new service definition is
written, the old one may still point at `.venv`.

**Restoring after a failure.** `Restore-PythonRuntime` swaps back only when `python.old` exists. On the
first update from the venv layout there is no `python.old`, so the new, verified runtime stays in
place, and the service definition points either to it (if it was already rewritten) or to the
untouched `.venv`.

**Why not:**

- *A venv from the embeddable*: not supported, and it gives nothing more for a private runtime.
- *Installing into the existing runtime in place*: stale packages, and no rollback.
- *The Python install manager (`py install --target`)*: needs the MSIX App Installer, which is not
  on Server Core by default. It is a candidate source of the same embeddable ZIP once 3.16 drops
  the classic installer.

### D5. Visual C++ by version

**Detection.** The installed version is read from
`HKLM\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\X64` (and its `WOW6432Node` twin): `Installed`
= 1 and `Major`/`Minor`/`Bld`/`Rbld` form a `[version]`. It is compared with the manifest's
`vc_runtime_min`, which equals the pinned download.

**Install.** `/install /quiet /norestart`, with these exit codes:

- 0: done;
- 3010 or 1641: restart needed, which goes into the summary;
- 1638: a newer version is installed, which counts as present;
- anything else: a warning that names the code and says games may not start, and the installation
  continues, as today.

The panel's check (D7) reads the same key with `winreg`.

**What is removed.** The DLL-presence check, winget, the `aka.ms` link and `setup\redist`.

**Why not:**

- *DLL presence*: misses old runtimes.
- *winget*: absent on Server Core, and unreliable without a user session.

### D6. DirectX, Windows components and game DLLs

**DirectX.** The pinned June 2010 offline package is extracted with `/Q /T:<temp>` and installed
with `DXSETUP.exe /silent`, as today. It is skipped when `d3dx9_43.dll` and `xinput1_3.dll` are
present. The web installer path is removed, because it cannot be pinned.

**Windows components.** The App Compatibility FOD and Media Foundation are unchanged.

**Game DLLs.** The copy loop is removed. Once the service runs on the new runtime, the installer
runs `manage.py prerequisites` with it. That command uses the panel's own checks
(`core/prerequisites.py`, D7), so the summary and the System page cannot disagree. It prints, in
English:

- each missing item;
- which games need it, from the drivers (D7);
- what to do.

The installer keeps only the cheap presence checks it needs to decide what to install (the
Visual C++ version, the two DirectX DLLs). If the command fails, the summary says to open the
System page instead; this does not fail the installation.

For `dsound.dll`, the advice says that this Windows edition does not include it, that Unreal Engine
games such as Windrose may not start, and that a Windows Server with Desktop Experience includes it.
A copy that an earlier installer put in `System32` is left alone: removing a file that a working
game uses would break it, and the file is not ours to manage.

### D7. Checks in the panel and what the drivers declare

**`core/prerequisites.py`.**

- It loads the manifest from the application folder and evaluates each `game_prerequisites`
  entry:
  - `system_files`: each name exists in `%WINDIR%\System32`;
  - `vc_runtime_min`: the registry version is at least the minimum. It returns `outdated` with
    both versions when it is older.
- `System32` and the registry reader are module-level injection points for tests, like
  `tail._open`.
- No network access, no subprocess, and each check costs microseconds, so it runs on every page
  view.

**What the drivers declare.** `GameDriver` gains `prerequisites: tuple[str, ...] = ()`, filled
from what each game was seen to need:

- Windrose: `vc_runtime`, `directx`, `app_compat`, `media_foundation`, `dsound`;
- Enshrouded and Conan Exiles Enhanced: `vc_runtime`;
- the generic driver: none.

A unit test checks that every id exists in the manifest.

**The System page.** It gains a server-rendered "Prerequisites for games" card. Each entry shows:

- its name;
- a state badge with text and icon (present, missing, outdated);
- "needed by" with the games' display names;
- when not present, what happens and what to do.

Strings live in the locales (`system.prereq.<id>.name`, `.missing`, `.advice`, the state labels),
in both languages.

**Why not:**

- *An installer report file read by the panel*: it goes stale as soon as the operator fixes
  something by hand. The spec requires a live check.
- *Calling `Get-WindowsCapability`*: slow (DISM), needs elevation, and the DLL tells the same
  thing.

### D8. Only Administrators and SYSTEM in the installation folder

**`Set-InstallRootAccess`.**

1. **Guard.** It refuses (throws before any change) when `InstallRoot` is a drive root or is, or is
   inside, `%WINDIR%`, `%ProgramFiles%`, `%ProgramFiles(x86)%`, `%ProgramData%` or
   `%SystemDrive%\Users`.
2. **Already correct.** `Get-Acl` shows protected (non-inherited) rules that are exactly
   S-1-5-32-544 and S-1-5-18 with FullControl, ContainerInherit and ObjectInherit: nothing to do,
   so updates stay fast.
3. **Otherwise:**
   - `icacls <root> /inheritance:r /grant:r *S-1-5-32-544:(OI)(CI)F *S-1-5-18:(OI)(CI)F`;
   - `icacls <root> /setowner *S-1-5-32-544 /T /C /Q`, so a file a local user created while the
     folder was open no longer lets them change its permissions;
   - `icacls <root>\* /reset /T /C /Q`, which replaces explicit permissions below with the
     inherited ones.
   - The first update may take minutes on large game folders, and the installer says so before it
     starts.

**When it runs.** Right after the folders are created, before anything is cached, so the cache is
protected before it holds files that run as SYSTEM.

Well-known SIDs (`*S-1-5-32-544`) make it independent of the Windows language ("Administradores").

**Why not:**

- *`Set-Acl`*: on PowerShell 5.1 it tries to write the owner and fails without SeRestorePrivilege
  in some sessions.
- *Granting Users read access*: `config.yaml` holds `secret_key`, and `data\hub.db` holds the
  password hash.

### D9. Installer flow

The main program becomes these phases. Phases 1 to 4 run while the service still runs, and nothing
in the application or the service changes before phase 5.

1. **Prepare:** check admin, the folder guard, create folders, set access (D8), and read the
   manifest.
2. **Plan:** decide what is needed:
   - the runtime (reuse or build);
   - Visual C++ (by version);
   - DirectX (by DLLs);
   - WinSW (the hash of `tools\WinSW.exe` and of `tools\<service>.exe`).
3. **Acquire:** obtain every needed file (D2) and the wheelhouse (D3), collecting all failures.
   One error lists them all: offline, how to bring them with the deploy tool; online, check the
   internet or bring them with the deploy tool.
4. **Build and system prerequisites:**
   - build `python.new` (D4);
   - install Visual C++, the Windows components and DirectX.

   They do not touch the panel, so they can run with the service up.
5. **Switch:**
   - stop the service;
   - copy the application (with `prerequisites.json`);
   - swap the runtime;
   - update `config.yaml` (port and paths), run with the new runtime;
   - set the firewall;
   - install WinSW and the service.
6. **Finish:**
   - start the service and check it answers;
   - remove `python.old`, `app\.venv` and the `setup\redist` leftovers;
   - prune the cache;
   - print the summary: paths, runtime, game prerequisites (D6), restarts needed, and the system
     Python no longer used.

A failure in phase 5 swaps the runtime back and starts the service again, extending today's
behaviour. The parameters `-PythonInstallerVersion`, `-PythonInstallerUrl` and
`-SkipPythonInstall` are removed. `-Offline` is added, and the other `-Skip...` and `-...Source`
options stay. A run with removed parameters fails at binding with PowerShell's own error, which
names the parameter. `docs/setup-production.md` lists what replaced them.

### D10. Deploy tool

**Preparing the package.** The question "include setup\redist?" becomes "Include the prerequisites
(only needed if the server has no internet)?". It is the default for a first install, as today.
When yes:

1. **The PC cache.** The tool fills it (D2), extracts the embeddable Python to a temporary folder,
   and fills `cache\wheels` with the server's wheels (D3).
2. **What the server already has.** It asks the server with a small `Invoke-OnTarget` script that
   hashes `<InstallRoot>\cache\<id>\<version>\<file>` and lists `cache\wheels`.
3. **The package.** It adds only what the server lacks under `prerequisites\`.

A download that fails on the PC stops the deploy with the file's name. A partial package is never
sent as complete.

**What is never packaged.** The project's `cache\` is never packaged wholesale; `runtime-exclude.txt`
gains `cache` and `prerequisites`. `setup\redist` is never packaged.

**`Invoke-Manage`.** It uses `<InstallRoot>\python\python.exe` when present, otherwise
`app\.venv\Scripts\python.exe`, which is what the old layout reads before its first update.
Otherwise it says the panel is not installed. All messages are in English.

### D11. Messages in English

The installer and the deploy tool are operator tools that run before the panel exists. They are
not part of the panel's UI (`panel-i18n`) and stay ASCII, as PowerShell 5.1 requires. Their
messages are rewritten in English, keeping the same meaning and the "what happened + what to do"
shape. Pester assertions that match Spanish text change with them. `install.bat` is already in
English. `deploy.bat`'s Spanish comment is translated.

### D12. Testing

**Pester (`tests/ps/`).** The side-effect barrier already blocks `Invoke-WebRequest`,
`Start-Process`, service and firewall cmdlets. `icacls` and `[IO.Compression.ZipFile]` are added.
New `Describe` blocks, with TestDrive folders and mocks:

- `Get-Prerequisite`: cache hit; cache mismatch then download; `.part` leftover; package copy;
  offline missing; unlisted id refused;
- the plan and acquire phases: every failure listed in one error; no stop of the service on
  failure (`Stop-Service` not called);
- the runtime: the `._pth` contents; reuse by record; rebuild on a lock change; a failed build
  leaves `python` untouched; swap and swap-back;
- Visual C++ from a mocked registry: missing, older, same, newer; exit codes 0, 3010, 1638 and
  other;
- WinSW hash mismatch replaced;
- the game prerequisite report (`Write-GamePrerequisiteReport` running `manage.py prerequisites`);
- `Set-InstallRootAccess`: the guard refuses roots and system folders; skipped when already
  correct; `icacls` arguments use SIDs, not names;
- deploy: package contents with and without prerequisites, only what the server lacks,
  `setup\redist` never packaged, and `Invoke-Manage` choosing the runtime.

**pytest.**

- `tests/unit/test_prerequisites_manifest.py`: the D1 checks.
- `tests/unit/test_prerequisites.py`: `system_files` and `vc_runtime_min` with a temporary
  `System32` and a fake registry.
- `tests/unit/test_driver_prerequisites.py`.
- `tests/api/test_system_page.py`: the states, needed-by, advice, EN/ES, and fixed without
  reinstalling.
- `tests/unit/test_no_binaries.py`: `git ls-files` has no `.exe`, `.dll`, `.msi`, `.cab`, `.whl`,
  `.pyd` or `.zip`, and nothing under `setup/redist/` (`COLOCA_AQUI.txt` is removed).

**`installer-e2e` (real, on `windows-latest`).**

- The `actions/setup-python` step is removed, to show the panel needs no system Python.
- It installs, updates, then runs `-Offline` with the cache full.
- It asserts:
  - the service executable is `<root>\python\python.exe`;
  - the `._pth` contents;
  - there is no `.venv`;
  - the ACL is exactly Administrators and SYSTEM;
  - the cache holds each manifest file;
  - the offline run logs no download.

**Manual (owner).** A clean Server Core VM: after App Compatibility and Media Foundation, is
`dsound.dll` present? The result goes into `docs/games.md`, and into the advice text if needed.

## Risks / Trade-offs

- **A pinned address disappears** (Microsoft removes an old Visual C++ payload, or GitHub an
  asset). The download fails with the file's name and the advice to bring the prerequisites from
  the PC or to update the panel. Bumping is a one-line manifest change plus its hash.
  `installer-e2e` downloads everything whenever `setup/**` or the manifest changes; it gains
  `prerequisites.json` in its path filter.
- **The embeddable lacks something the panel uses.** It ships `_sqlite3`, `ssl` and `ctypes`.
  It lacks Tcl/Tk, pip and `ensurepip`, none of which the panel uses. The spike (task 1.1) starts the real panel on it
  before anything else is built, and `installer-e2e` runs it for real.
- **The first ACL pass is slow** on servers with large game folders. It runs once and the installer
  warns. Later runs skip it.
- **Removing parameters breaks scripts** that call the installer with `-SkipPythonInstall`. They
  fail at once with PowerShell's message, before anything changes. Documented in
  `setup-production.md` and the CHANGELOG.
- **WinRM upload of large packages** (DirectX is about 95 MB). Only what the server lacks is sent,
  and including prerequisites stays optional.
- **dsound.dll on Server Core**: new installs may lack it where before it was copied. That is
  decision 9; the panel and the installer say so plainly. Existing copies are kept.
- **Games needing a DLL not listed**: the crash advice in `docs/games.md` stays, and a driver can
  add an id as it is learned.

## Migration Plan

**What happens on the first update of an existing server:**

1. The ACL pass runs once.
2. The cache is filled, from the PC or from the internet.
3. `python.new` is built while the service runs, and swapped in.
4. The service XML is rewritten to the private runtime, and the service restarts.
5. `app\.venv` is removed.
6. The system Python and any `dsound.dll` already in `System32` stay.

**Rollback to a version before this change** (using `deploy\backups\app-*.zip` and the old
installer): the old installer still finds the system Python, or reinstalls it, and recreates
`.venv`. It rewrites the service XML to the venv. The `python\` and `cache\` folders are left
unused. The stricter ACL stays, which the old version does not mind (it runs as SYSTEM).

There are no schema or configuration migrations: `config.yaml` keeps its keys.

## Security

- **Inputs.**
  - The manifest comes from the source package the operator runs. Only listed ids can be
    downloaded, from HTTPS addresses on allowed hosts, enforced by a test. Every file is hashed
    before each use.
  - The package itself is not signed. Change 8 adds release checksums.
  - Wheels are checked by pip against the lock's hashes, with `--only-binary=:all:`, and with
    `--no-index` whenever the files are local.
- **Paths.**
  - Cache paths are built from manifest ids, versions and file names; the test rejects separators
    and `..`.
  - The ACL guard refuses drive roots and system folders, so a mistyped `-InstallRoot "C:\"` cannot
    strip `C:\`.
  - Extraction goes to a fresh `python.new`.
- **Processes as LocalSystem.** The installer runs vendor installers with fixed silent arguments
  from verified files. The panel runs `python.exe` from a folder that only Administrators and
  SYSTEM can write, which closes today's local privilege escalation through the writable
  `C:\gamehub` (`.venv`, `tools\`, `gameservers\`).
- **Secrets.** `config.yaml` and `data\hub.db` are no longer readable by local users. No new
  secrets.
- **TOCTOU.** A file is hashed and then run from the protected cache. The window is closed by the
  ACL; a user who can write there is already an administrator.

## Open Questions

- **The spike (task 1.1).** If pip cannot run from its wheel on the embeddable 3.14.10, the
  fallback is the NuGet `python` package as the tool interpreter for pip, with the embeddable still
  as the service's runtime. The design is updated before going further.
- **WinSW 2.14.x.** Pinned to 2.12.0 for now (D1). A later bump, once 2.14.x is eligible and has
  run on a test server.
- **dsound.dll on a clean Server Core VM**, with App Compatibility and Media Foundation (manual
  check by the owner). The result changes only the advice text and `docs/games.md`.
