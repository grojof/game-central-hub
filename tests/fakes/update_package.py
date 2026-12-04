"""Release packages for update tests (change panel-updates D5): a ZIP shaped like the one
setup/build-release.ps1 publishes, optionally broken in one way."""

from __future__ import annotations

import io
import zipfile

import database

ENTRIES = {
    "VERSION": "{version}",
    "main.py": "print('panel')\n",
    "setup/setup-server.ps1": "# installer\n",
    "setup/update-panel.ps1": "# updater\n",
    "setup/runtime-exclude.txt": "tests\n",
}


def package(version: str = "1.3.0", drop: tuple[str, ...] = (), extra: dict[str, str] | None = None,
            version_text: str | None = None, revision: str | None = None) -> bytes:
    """A release package. ``revision`` is its newest database migration: the code's head by default,
    as a real package of this code has; "" for a package without migrations."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, text in ENTRIES.items():
            if name in drop:
                continue
            if name == "VERSION":
                text = version_text if version_text is not None else version
            zf.writestr(name, text)
        head = database.SCHEMA_HEAD if revision is None else revision
        if head:
            zf.writestr(f"migrations/versions/{head}_newest.py", f'"""x"""\nrevision = "{head}"\ndown_revision = None\n')
            zf.writestr("migrations/versions/0001_initial.py", '"""x"""\nrevision = "0001"\ndown_revision = None\n')
        for name, text in (extra or {}).items():
            zf.writestr(name, text)
    return buffer.getvalue()
