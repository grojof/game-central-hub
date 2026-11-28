"""
Mock game server para desarrollo.
Simula la salida de un servidor de juego para probar el panel sin juegos reales.

Uso en config.yaml del driver generic:
  executable: python
  arguments: tools/mock_server.py

O desde la UI: añade un servidor con driver "generic" y pon
  Executable: python
  Arguments: tools/mock_server.py --name "Mi Servidor Test"
"""

import time
import random
import sys
import argparse
from datetime import datetime

parser = argparse.ArgumentParser()
parser.add_argument("--name", default="MockServer", help="Nombre del servidor")
parser.add_argument("--port", type=int, default=7777, help="Puerto simulado")
parser.add_argument("--players", type=int, default=3, help="Jugadores simulados")
args = parser.parse_args()


def log(msg: str):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)


PLAYER_NAMES = ["Guillermo", "Player42", "CaptainAlex", "XxGamerxX", "SteelWolf"]
connected_players: list[str] = []

log(f"=== {args.name} starting ===")
time.sleep(0.5)
log("Loading configuration...")
time.sleep(0.3)
log("Initializing world data...")
time.sleep(1.2)
log(f"World loaded. Listening on port {args.port}")
log(f"Server ready — max players: 20")

# Simular jugadores iniciales
for i in range(min(args.players, len(PLAYER_NAMES))):
    connected_players.append(PLAYER_NAMES[i])
    log(f"Player '{PLAYER_NAMES[i]}' connected ({len(connected_players)} online)")
    time.sleep(0.4)

EVENTS = [
    lambda: log(f"Player '{random.choice(connected_players)}' chatted: 'gg'"),
    lambda: log(f"Autosaving world..."),
    lambda: log(f"Tick rate: {random.randint(18, 20)} TPS"),
    lambda: log(f"{len(connected_players)} player(s) online"),
    lambda: (lambda p: (connected_players.append(p), log(f"Player '{p}' connected ({len(connected_players)} online)")))(
        random.choice([n for n in PLAYER_NAMES if n not in connected_players]) if len(connected_players) < len(PLAYER_NAMES) else PLAYER_NAMES[0]
    ),
    lambda: (lambda: (log(f"Player '{connected_players[-1]}' disconnected"), connected_players.pop()) if connected_players else None)(),
]

try:
    while True:
        time.sleep(random.uniform(3, 10))
        if connected_players:
            random.choice(EVENTS)()
        else:
            log("No players online. Waiting...")
except KeyboardInterrupt:
    log("Shutdown signal received. Saving world...")
    time.sleep(0.8)
    log("World saved. Goodbye.")
    sys.exit(0)
