"""
Driver template para Game Central Hub.
Copia este archivo a drivers/{nombre_del_juego}.py y rellena los TODOs.
"""

import json
from pathlib import Path
from drivers.base import GameDriver, ConfigField


class NombreJuegoDriver(GameDriver):
    # TODO: rellenar estos cuatro campos
    driver_name  = "nombre_juego"           # minúsculas, sin espacios, = nombre del archivo
    display_name = "Nombre del Juego"       # mostrado en la UI
    description  = "Descripción del juego"
    steam_app_id = 0                        # App ID del servidor dedicado en Steam; None si no es Steam

    # ── Arranque ──────────────────────────────────────────────────────────────

    def get_start_command(self, install_path: str, config: dict) -> list[str]:
        # TODO: devolver la lista de strings para arrancar el servidor
        # Ejemplo: return [f"{install_path}/NombreJuego_Server.exe", "-port", "7777"]
        exe = Path(install_path) / "ServerTODO.exe"
        return [str(exe)]

    # ── Backup ────────────────────────────────────────────────────────────────

    def get_backup_paths(self, install_path: str) -> list[str]:
        # TODO: devolver las carpetas/archivos a incluir en el backup
        return [str(Path(install_path) / "Saves")]

    # ── Configuración ─────────────────────────────────────────────────────────

    def get_config_schema(self) -> list[ConfigField]:
        # TODO: añadir los campos de configuración del servidor
        return [
            ConfigField(
                key="ServerName",
                label="Nombre del servidor",
                type="text",
                required=True,
                placeholder="Mi Servidor",
            ),
            ConfigField(
                key="MaxPlayers",
                label="Máximo de jugadores",
                type="number",
                default=10,
            ),
            ConfigField(
                key="IsPasswordProtected",
                label="Con contraseña",
                type="checkbox",
                default=False,
            ),
            ConfigField(
                key="Password",
                label="Contraseña",
                type="password",
                placeholder="Dejar vacío si no hay contraseña",
            ),
        ]

    # ── Config file (opcional) ────────────────────────────────────────────────
    # Sobreescribir solo si el juego usa un archivo de configuración propio.

    def read_config_file(self, install_path: str) -> dict:
        # TODO: ajustar la ruta y el formato (JSON, INI, etc.)
        path = Path(install_path) / "config" / "server.json"
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {}

    def write_config_file(self, install_path: str, config: dict):
        path = Path(install_path) / "config" / "server.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(config, indent=2), encoding="utf-8")

    # ── Parada graciosa (opcional) ────────────────────────────────────────────
    # Si el servidor acepta un comando de parada por stdin, devuélvelo aquí.
    # Si no, elimina este método (el proceso se termina con SIGTERM/terminate).

    def get_stop_input(self, config: dict) -> str | None:
        return None   # TODO: cambiar a "stop\n" o similar si el juego lo soporta


# OBLIGATORIO: instanciar el driver con este nombre exacto
DRIVER = NombreJuegoDriver()
