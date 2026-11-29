"""Browser tests: the real panel in its own process, driven by the installed Microsoft Edge.

Each test gets a fresh panel (``run.py`` from the ``app_copy`` of the runtime files) with a
temporary configuration, database and folders, on a free port, and a headless Edge page already
logged in. Nothing is downloaded: Playwright drives the Edge that Windows 11 and the GitHub
Windows runners ship. Games started by a test are detached from the panel, so teardown kills every
process whose working folder is inside the test's temporary folder.
"""

from __future__ import annotations

import base64
import os
import socket
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import httpx2 as httpx
import psutil
import pytest
import yaml

from core.processes import kill_tree
from tests.helpers import wait_until

REPO_ROOT = Path(__file__).resolve().parents[2]
MOCK_SERVER = REPO_ROOT / "tools" / "mock_server.py"
ADMIN_PASSWORD = "browser-test-password"   # set with manage.py secure: not the default password


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if Path(str(item.fspath)).is_relative_to(Path(__file__).parent):
            item.add_marker(pytest.mark.browser)


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@dataclass
class Panel:
    """A running panel: its base URL, configuration and an HTTP client logged in as admin."""

    url: str
    config: dict
    root: Path
    http: httpx.Client
    process: subprocess.Popen     # in its own process group: Ctrl+Break reaches only the panel

    def create_mock_server(self, name: str = "Mock") -> int:
        """Create a generic server that runs tools/mock_server.py, and return its id."""
        install = self.root / "gameservers" / name.lower().replace(" ", "-")
        install.mkdir(parents=True, exist_ok=True)
        response = self.http.post("/servers", data={"name": name, "driver_name": "generic",
                                                    "install_path": str(install)})
        assert response.status_code == 303, response.text
        server_id = int(response.headers["location"].rsplit("/", 1)[1])
        saved = self.http.post(f"/servers/{server_id}/config",
                               data={"executable": sys.executable, "arguments": str(MOCK_SERVER)})
        assert saved.status_code == 200, saved.text
        return server_id


def _login(client: httpx.Client) -> None:
    response = client.post("/login", data={"username": "admin", "password": ADMIN_PASSWORD})
    assert response.status_code == 303, response.text


@pytest.fixture
def panel(app_copy: Path, tmp_path: Path) -> Iterator[Panel]:
    port = _free_port()
    config = {
        "app": {"host": "127.0.0.1", "port": port, "secret_key": "browser-test-secret",
                "manage_firewall": False,   # a panel process: no test fixture can stop its netsh
                "session_expire_hours": 1, "default_admin_username": "admin",
                "default_admin_password": "test-admin-password"},
        "paths": {"steamcmd": str(tmp_path / "steamcmd"), "steamcmd_auto_detect": False,
                  "servers_base": str(tmp_path / "gameservers"),
                  "backups": str(tmp_path / "gameservers" / "backups"), "data": str(tmp_path / "data")},
        "steamcmd": {"common_paths": []},
    }
    for value in config["paths"].values():
        assert not isinstance(value, str) or Path(value).is_relative_to(tmp_path), value
    config_path = tmp_path / "config.yaml"
    config_path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    env = {**os.environ, "GAMEHUB_CONFIG": str(config_path), "PYTHONUTF8": "1", "GAMEHUB_UNATTENDED": "0",
           "GAMEHUB_NEW_PASSWORD_B64": base64.b64encode(ADMIN_PASSWORD.encode()).decode()}

    # Set a real admin password first, as deploy.bat does, so the panel is usable at once.
    secured = subprocess.run([sys.executable, "manage.py", "secure"], cwd=app_copy, env=env,
                             capture_output=True, text=True, timeout=60)
    assert secured.returncode == 0, secured.stdout + secured.stderr
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))   # new secret_key

    log = (tmp_path / "panel.log").open("w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "run.py"], cwd=app_copy, env=env, stdout=log,
                            stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
    url = f"http://127.0.0.1:{port}"

    def answers() -> bool:
        if proc.poll() is not None:
            raise RuntimeError(f"the panel exited with {proc.returncode}:\n"
                               + (tmp_path / "panel.log").read_text(encoding="utf-8"))
        try:
            return httpx.get(f"{url}/login", timeout=2).status_code == 200
        except httpx.HTTPError:
            return False

    client = httpx.Client(base_url=url, timeout=30, follow_redirects=False)
    try:
        wait_until(answers, timeout=60, interval=0.2, message="the panel to answer /login")
        _login(client)
        yield Panel(url=url, config=config, root=tmp_path, http=client, process=proc)
    finally:
        client.close()
        if proc.poll() is None:
            kill_tree(proc.pid, timeout=10)
        proc.wait(timeout=30)
        log.close()
        root = tmp_path.resolve()
        for other in psutil.process_iter(["cwd"]):   # detached games started by the test
            try:
                cwd = other.info.get("cwd")
                if cwd and Path(cwd).resolve().is_relative_to(root):
                    kill_tree(other.pid, timeout=10)
            except (psutil.Error, OSError):
                continue


@pytest.fixture(scope="module")
def edge():
    """One headless Edge per test module; a clear failure when it cannot be launched.

    Not session-wide: Playwright's sync API keeps an event loop running in the main thread while
    it is open, and the rest of the suite calls ``asyncio.run()``.

    ``GAMEHUB_BROWSER_CHANNEL`` picks another installed Chromium browser (for example ``chrome``).
    """
    from playwright.sync_api import Error, sync_playwright

    channel = os.environ.get("GAMEHUB_BROWSER_CHANNEL", "msedge")
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, headless=True)
        except Error as exc:
            pytest.fail(f"The browser '{channel}' (Microsoft Edge by default) could not be launched for the browser tests. They drive the "
                        "Edge installed on this machine (no browser is downloaded); install Edge or "
                        f"run the other tests with -m 'not browser'.\n{exc}", pytrace=False)
        yield browser
        browser.close()


@pytest.fixture
def page(edge, panel: Panel):
    """A fresh browser context logged in to ``panel``."""
    context = edge.new_context(base_url=panel.url, locale="en-US")
    page = context.new_page()
    page.goto("/login")
    page.fill("input[name=username]", "admin")
    page.fill("input[name=password]", ADMIN_PASSWORD)
    page.click("button[type=submit]")
    page.wait_for_url(f"{panel.url}/")
    yield page
    context.close()
