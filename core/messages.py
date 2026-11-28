"""Operator-facing messages: English source strings in one catalog (design D15).

Code never builds finished sentences. It creates ``message(key, **params)`` — a small dict that is
stored as JSON (crash reasons, job results) and rendered when shown. English is the source
language; the translation system of change 3 (``panel-i18n``) translates these keys.

Each key appears once here; a test checks that every key used in the code exists and that the
parameters passed match the template's placeholders.
"""

from __future__ import annotations

import json
import string
from typing import Any

Message = dict[str, Any]   # {"key": str, "params": {name: value}}

CATALOG: dict[str, str] = {
    # Server states
    "state.not_installed": "Not installed",
    "state.installing": "Installing",
    "state.stopped": "Stopped",
    "state.starting": "Starting",
    "state.running": "Running",
    "state.stopping": "Stopping",
    "state.crashed": "Crashed",

    # Why a game stopped (core/exit_codes.py)
    "exit.access_violation": (
        "The game crashed with an access violation (0xC0000005). Repair the game files, then check "
        "its last lines below."),
    "exit.dll_not_found": (
        "The game could not start because a DLL it needs is missing (0xC0000135). Install the "
        "Microsoft Visual C++ Redistributable (x64) and, on Server Core, the App Compatibility "
        "feature, then start it again."),
    "exit.dll_init_failed": (
        "A DLL the game needs failed to initialise (0xC0000142). Restart the machine and start the "
        "game again; if it happens again, reinstall the Visual C++ Redistributable (x64)."),
    "exit.bad_image": (
        "The game or one of its DLLs is damaged or built for another architecture (0xC000007B). "
        "Repair the game files."),
    "exit.stack_buffer_overrun": (
        "The game stopped itself after detecting memory corruption (0xC0000409). Repair the game "
        "files and check its last lines below."),
    "exit.stack_overflow": (
        "The game crashed with a stack overflow (0xC00000FD). Check its last lines below and its "
        "configuration."),
    "exit.console_closed": "The game was closed from its console (Ctrl+C or the window was closed) (0xC000013A).",
    "exit.game_error": (
        "The game stopped with an error of its own (exit code -1). Check its configuration "
        "(ports, IP address, server name) and its last lines below."),
    "exit.generic_error": "The game stopped with an error (exit code 1). Check its last lines below.",
    "exit.unknown": "The game stopped with exit code {code} ({hex}). Check its last lines below.",
    "exit.ended_while_panel_down": (
        "The game ended while the panel was not running, so its exit code is unknown. Check its "
        "last lines below."),
    "exit.launch_failed": "The game could not be launched: {detail}",

    # Server page labels (templates/server_detail.html)
    "ui.crash.title": "Why the server stopped",
    "ui.crash.last_lines": "Last lines it printed",
    "ui.run_log": "View the run log",
    "ui.job_log": "View the job log",
    "ui.install.confirm": "Start the install, update or repair of this game with SteamCMD?",

    # Starting a server (core/game_runs.py)
    "server.start.not_installed": "The game is not installed yet. Install it first.",
    "server.start.already_running": "The server is already starting or running.",
    "server.restart.not_stopped": "The server did not stop within a minute, so it was not started again.",

    # Installing (core/server_service.py, routers/servers.py)
    "server.install.not_supported": "This game has no automatic install.",
    "server.install.bad_kind": "Unknown kind of install.",
    "server.install.stop_first": "Stop the server before installing, updating or repairing it.",
    "job.status.idle": "No install has run yet.",
    "job.phase.starting": "Starting SteamCMD",
    "job.phase.checking": "Checking the installed files",
    "job.phase.preparing": "Preparing the update",
    "job.phase.downloading": "Downloading",
    "job.phase.verifying": "Verifying the download",
    "job.phase.committing": "Installing the files",
    "job.phase.finished": "Finishing",
    "job.cancel": "Cancel",
    "job.cancel.requested": "Cancelling...",
    "job.cancel.nothing": "There is no install to cancel.",
    "job.cancel.not_here": (
        "This install is running from another program (manage.py) and cannot be cancelled from the panel."),

    # Jobs: refusals while another job runs (core/jobs.py)
    "job.busy.install": "An install is already in progress for this server (job {job}). Wait for it to finish or cancel it.",
    "job.busy.update": "An update is already in progress for this server (job {job}). Wait for it to finish or cancel it.",
    "job.busy.repair": "A repair is already in progress for this server (job {job}). Wait for it to finish or cancel it.",

    # Jobs: results
    "job.succeeded.installed": "The game was installed and verified.",
    "job.succeeded.up_to_date": "The game was already up to date.",
    "job.failed.not_downloaded": (
        "SteamCMD finished but the game was not downloaded (no complete installation was found). "
        "Start the install again."),
    "job.failed.no_result": (
        "The game was not downloaded: SteamCMD ended {attempts} time(s) without reporting a result. "
        "Start the install again. Last lines of its output:\n{last_lines}"),
    "job.failed.executable_missing": (
        "SteamCMD reported the game as installed, but its server program {executable} is missing. "
        "Run a repair."),
    "job.failed.steamcmd": "SteamCMD failed: \"{reason}\". Last lines of its output:\n{last_lines}",
    "job.failed.no_subscription": (
        "This game can only be downloaded with a Steam account that owns it, and the panel only "
        "uses the anonymous account for now. Check that the App ID is the dedicated server's, not "
        "the game's."),
    "job.failed.missing_configuration": (
        "Steam has no dedicated server for Windows with App ID {app_id} (it does not exist or is not "
        "available to anonymous accounts). Check the App ID."),
    "job.failed.steamcmd_not_ready": (
        "SteamCMD could not finish updating itself (last exit code {code}). Check the server's "
        "internet connection and start the install again."),
    "job.failed.server_not_stopped": "The server is {state}; stop it before installing, updating or repairing.",
    "job.failed.internal": "The install stopped because of an internal error: {detail}",
    "job.failed.stalled": (
        "SteamCMD stopped working for {minutes} minute(s) (no output, no log entries, no files "
        "written), so it was stopped. Start the install again."),
    "job.cancelled": "The install was cancelled.",
    "job.interrupted": "The install was interrupted because the panel stopped while it ran. Start it again.",
}


def _placeholders(template: str) -> set[str]:
    return {field for _, field, _, _ in string.Formatter().parse(template) if field}


def message(key: str, **params: Any) -> Message:
    """A message to store or show. Unknown keys and mismatched parameters are programming errors."""
    template = CATALOG[key]
    expected = _placeholders(template)
    missing = expected - params.keys()
    extra = params.keys() - expected
    if missing or extra:
        raise ValueError(f"message {key!r}: missing parameters {sorted(missing)}, extra parameters {sorted(extra)}")
    return {"key": key, "params": dict(params)}


def render(msg: Message | None) -> str:
    """English text of a message. A key this version does not know is shown as the key itself."""
    if not msg:
        return ""
    template = CATALOG.get(msg.get("key", ""))
    if template is None:
        return str(msg.get("key", ""))
    try:
        return template.format(**msg.get("params", {}))
    except (KeyError, IndexError, ValueError):
        return template


def dumps(msg: Message | None) -> str | None:
    return None if msg is None else json.dumps(msg, ensure_ascii=False, sort_keys=True)


def loads(text: str | None) -> Message | None:
    if not text:
        return None
    try:
        value = json.loads(text)
    except ValueError:
        return {"key": text, "params": {}}
    return value if isinstance(value, dict) and "key" in value else {"key": str(value), "params": {}}
