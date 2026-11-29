"""Release packages for update tests (change panel-updates D5): a ZIP shaped like the one
setup/build-release.ps1 publishes, optionally broken in one way."""

from __future__ import annotations

import io
import zipfile

ENTRIES = {
    "VERSION": "{version}",
    "main.py": "print('panel')\n",
    "setup/setup-server.ps1": "# installer\n",
    "setup/update-panel.ps1": "# updater\n",
    "setup/runtime-exclude.txt": "tests\n",
}


def package(version: str = "1.3.0", drop: tuple[str, ...] = (), extra: dict[str, str] | None = None,
            version_text: str | None = None) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, text in ENTRIES.items():
            if name in drop:
                continue
            if name == "VERSION":
                text = version_text if version_text is not None else version
            zf.writestr(name, text)
        for name, text in (extra or {}).items():
            zf.writestr(name, text)
    return buffer.getvalue()
