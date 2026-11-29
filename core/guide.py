"""The step guide of a new server (spec panel-ui "Step guide for a new server", design D6).

Each step is derived from the server's real state; "ports" from the operator's confirmation, since
the panel cannot check the router. Steps that do not apply (no automatic install, no ports to
forward) are left out. Once the server has started the guide is not shown.
"""

from __future__ import annotations

import json


def _configured(driver, inst: dict) -> bool:
    try:
        saved = json.loads(inst.get("config_json") or "{}")
    except ValueError:
        saved = {}
    if saved:
        return True
    try:
        return bool(driver.read_config_file(inst["install_path"])) if driver else False
    except Exception:   # an unreadable game file is not a configured server
        return False


def steps(driver, inst: dict, row: dict, connection) -> list[dict] | None:
    """``[{"key", "status": "done" | "next" | "pending"}]``, or None once the server has run."""
    if row.get("started_at"):
        return None
    found: list[tuple[str, bool]] = []
    if driver is not None and getattr(driver, "steam_app_id", None) is not None:
        found.append(("install", row.get("state") not in ("not_installed", "installing")))
    found.append(("configure", _configured(driver, inst)))
    if connection is not None and connection.ports:
        found.append(("ports", bool(inst.get("ports_confirmed_at"))))
    found.append(("start", False))
    result, next_given = [], False
    for key, done in found:
        if done:
            status = "done"
        elif not next_given:
            status, next_given = "next", True
        else:
            status = "pending"
        result.append({"key": key, "status": status})
    return result
