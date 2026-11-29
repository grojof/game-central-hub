"""
Mock game server for development and tests.
It prints output like a game server, so the panel can be tried without real games.

From the panel: add a server with the "generic" driver and set
  Executable: <the Python of your venv>
  Arguments: tools/mock_server.py --name TestServer

--on-break says what it does when the panel asks it to close (Ctrl+Break, change unattended-servers
D1): "save" prints that it saves and exits 0, like a game that shuts down cleanly; "ignore" keeps
running, like a game the panel must end by force.
"""

import argparse
import random
import signal
import sys
import time
from datetime import datetime

parser = argparse.ArgumentParser()
parser.add_argument("--name", default="MockServer", help="Server name")
parser.add_argument("--port", type=int, default=7777, help="Simulated port")
parser.add_argument("--players", type=int, default=3, help="Simulated players")
parser.add_argument("--on-break", choices=("save", "ignore"), default="save",
                    help="What to do on Ctrl+Break: save and exit, or ignore it")
args = parser.parse_args()


def log(msg: str):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)


def on_break(signum, frame):
    if args.on_break == "ignore":
        log("Close request ignored.")
        return
    log("Shutdown signal received. Saving world...")
    log("World saved. Goodbye.")
    sys.exit(0)


if hasattr(signal, "SIGBREAK"):          # Windows only
    signal.signal(signal.SIGBREAK, on_break)


def pause(seconds: float) -> None:
    """Sleep in short slices: Python runs a SIGBREAK handler only between them."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        time.sleep(min(0.1, max(0.0, end - time.monotonic())))

PLAYER_NAMES = ["Alice", "Player42", "CaptainAlex", "XxGamerxX", "SteelWolf"]
connected_players: list[str] = []

log(f"=== {args.name} starting ===")
pause(0.5)
log("Loading configuration...")
pause(0.3)
log("Initializing world data...")
pause(1.2)
log(f"World loaded. Listening on port {args.port}")
log("Server ready - max players: 20")

# Simulated players already online
for i in range(min(args.players, len(PLAYER_NAMES))):
    connected_players.append(PLAYER_NAMES[i])
    log(f"Player '{PLAYER_NAMES[i]}' connected ({len(connected_players)} online)")
    pause(0.4)

EVENTS = [
    lambda: log(f"Player '{random.choice(connected_players)}' chatted: 'gg'"),
    lambda: log("Autosaving world..."),
    lambda: log(f"Tick rate: {random.randint(18, 20)} TPS"),
    lambda: log(f"{len(connected_players)} player(s) online"),
    lambda: (lambda p: (connected_players.append(p), log(f"Player '{p}' connected ({len(connected_players)} online)")))(
        random.choice([n for n in PLAYER_NAMES if n not in connected_players]) if len(connected_players) < len(PLAYER_NAMES) else PLAYER_NAMES[0]
    ),
    lambda: (lambda: (log(f"Player '{connected_players[-1]}' disconnected"), connected_players.pop()) if connected_players else None)(),
]

try:
    while True:
        pause(random.uniform(3, 10))
        if connected_players:
            random.choice(EVENTS)()
        else:
            log("No players online. Waiting...")
except KeyboardInterrupt:
    log("Shutdown signal received. Saving world...")
    time.sleep(0.8)
    log("World saved. Goodbye.")
    sys.exit(0)
