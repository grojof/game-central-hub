import aiosqlite
from pathlib import Path
from typing import Optional

_db_path: str = ""


async def init_db(path: str):
    global _db_path
    _db_path = path
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    async with aiosqlite.connect(path) as db:
        await db.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                hashed_password TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS server_instances (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                driver_name TEXT NOT NULL,
                install_path TEXT NOT NULL,
                config_json TEXT DEFAULT '{}',
                auto_restart INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS backups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                server_id INTEGER NOT NULL,
                filename TEXT NOT NULL,
                path TEXT NOT NULL,
                size_bytes INTEGER DEFAULT 0,
                is_auto INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (server_id) REFERENCES server_instances(id)
            );
        """)
        await db.commit()


async def _fetchone(query: str, params=()) -> Optional[dict]:
    async with aiosqlite.connect(_db_path) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(query, params) as cursor:
            row = await cursor.fetchone()
            return dict(row) if row else None


async def _fetchall(query: str, params=()) -> list[dict]:
    async with aiosqlite.connect(_db_path) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(query, params) as cursor:
            rows = await cursor.fetchall()
            return [dict(r) for r in rows]


async def _execute(query: str, params=()) -> int:
    async with aiosqlite.connect(_db_path) as db:
        cursor = await db.execute(query, params)
        await db.commit()
        return cursor.lastrowid


# --- Users ---

async def get_user_by_username(username: str) -> Optional[dict]:
    return await _fetchone("SELECT * FROM users WHERE username = ?", (username,))


async def get_user_by_id(user_id: int) -> Optional[dict]:
    return await _fetchone("SELECT * FROM users WHERE id = ?", (user_id,))


async def create_user(username: str, hashed_password: str) -> int:
    return await _execute(
        "INSERT INTO users (username, hashed_password) VALUES (?, ?)",
        (username, hashed_password),
    )


async def update_user_password(user_id: int, hashed_password: str):
    await _execute(
        "UPDATE users SET hashed_password = ? WHERE id = ?",
        (hashed_password, user_id),
    )


# --- Server instances ---

async def list_instances() -> list[dict]:
    return await _fetchall("SELECT * FROM server_instances ORDER BY name")


async def get_instance(instance_id: int) -> Optional[dict]:
    return await _fetchone("SELECT * FROM server_instances WHERE id = ?", (instance_id,))


async def create_instance(name: str, driver_name: str, install_path: str, config_json: str = "{}") -> int:
    return await _execute(
        "INSERT INTO server_instances (name, driver_name, install_path, config_json) VALUES (?, ?, ?, ?)",
        (name, driver_name, install_path, config_json),
    )


async def update_instance_config(instance_id: int, config_json: str):
    await _execute(
        "UPDATE server_instances SET config_json = ? WHERE id = ?",
        (config_json, instance_id),
    )


async def delete_instance(instance_id: int):
    await _execute("DELETE FROM backups WHERE server_id = ?", (instance_id,))
    await _execute("DELETE FROM server_instances WHERE id = ?", (instance_id,))


# --- Backups ---

async def list_backups(server_id: Optional[int] = None) -> list[dict]:
    if server_id is not None:
        return await _fetchall(
            "SELECT * FROM backups WHERE server_id = ? ORDER BY created_at DESC",
            (server_id,),
        )
    return await _fetchall("SELECT * FROM backups ORDER BY created_at DESC")


async def create_backup_record(
    server_id: int, filename: str, path: str, size_bytes: int, is_auto: bool = False
) -> int:
    return await _execute(
        "INSERT INTO backups (server_id, filename, path, size_bytes, is_auto) VALUES (?, ?, ?, ?, ?)",
        (server_id, filename, path, size_bytes, 1 if is_auto else 0),
    )


async def get_backup(backup_id: int) -> Optional[dict]:
    return await _fetchone("SELECT * FROM backups WHERE id = ?", (backup_id,))


async def delete_backup_record(backup_id: int):
    await _execute("DELETE FROM backups WHERE id = ?", (backup_id,))


async def sync_backups(server_id: int, backup_dir: str) -> list[dict]:
    """
    Reconcile the backups table with what's actually on disk:
    - Remove DB records whose file no longer exists.
    - Register ZIPs found in backup_dir that match this server but aren't in the DB.
    Returns the up-to-date list.
    """
    from pathlib import Path
    import re

    existing = await list_backups(server_id)

    # 1. Purge records whose file is gone
    for b in existing:
        if not Path(b["path"]).exists():
            await delete_backup_record(b["id"])

    # 2. Find ZIPs on disk that belong to this server
    inst = await get_instance(server_id)
    if not inst:
        return await list_backups(server_id)

    backup_path = Path(backup_dir)
    if not backup_path.exists():
        return await list_backups(server_id)

    from core.backup_manager import safe_name as _safe_name

    known_paths = {b["path"] for b in existing}
    # Names produced by backup_manager / routers.backups:
    #   <safe>_<YYYYmmdd_HHMMSS>.zip, <safe>_upload_*.zip, <safe>_import_*.zip
    # Anchoring on those suffixes stops server "Ensh" claiming "Ensh_2_*" ZIPs.
    own = re.compile(rf"^{re.escape(_safe_name(inst['name']))}_(\d{{8}}_\d{{6}}|upload_|import_)")

    for zip_file in sorted(backup_path.glob("*.zip")):
        if str(zip_file) in known_paths:
            continue
        if not own.match(zip_file.name):
            continue
        size = zip_file.stat().st_size
        await create_backup_record(server_id, zip_file.name, str(zip_file), size)

    return await list_backups(server_id)
