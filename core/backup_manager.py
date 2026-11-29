import asyncio
import os
import zipfile
import logging
from pathlib import Path, PurePosixPath
from datetime import datetime
from typing import Callable, Optional
from core.messages import MessageError, MissingPathError, message

logger = logging.getLogger(__name__)


def safe_name(name: str) -> str:
    """Filesystem-safe version of a server name. Must match database.sync_backups."""
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in name)


def create_backup_sync(
    server_name: str,
    source_paths: list[str],
    backup_dir: str,
    install_path: str,
) -> dict:
    """
    Zip source_paths into a timestamped archive preserving paths relative to
    install_path, so the ZIP mirrors the real server folder structure.
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{safe_name(server_name)}_{timestamp}.zip"
    backup_path = Path(backup_dir) / filename
    backup_path.parent.mkdir(parents=True, exist_ok=True)
    size = _zip_paths(source_paths, str(backup_path), install_path)
    return {
        "filename": filename,
        "path": str(backup_path),
        "size_bytes": size,
    }


async def create_backup(
    server_name: str,
    source_paths: list[str],
    backup_dir: str,
    install_path: str,
) -> dict:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, create_backup_sync, server_name, source_paths, backup_dir, install_path)


def _atomic_zip(output_path: Path, fill) -> int:
    """Write a ZIP via a .part file and rename it only on success, so a failure
    halfway (locked file, disk full) never leaves a partial ZIP that
    database.sync_backups would later register as a valid backup."""
    part = output_path.with_name(output_path.name + ".part")
    try:
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            fill(zf)
        os.replace(part, output_path)
    finally:
        part.unlink(missing_ok=True)
    return output_path.stat().st_size


def _zip_paths(source_paths: list[str], output_path: str, install_path: str) -> int:
    return _atomic_zip(Path(output_path), lambda zf: _fill_paths(zf, source_paths, install_path))


def _fill_paths(zf: zipfile.ZipFile, source_paths: list[str], install_path: str) -> None:
    anchor = Path(install_path)
    for src in source_paths:
        src_path = Path(src)
        if not src_path.exists():
            logger.warning("Backup source path not found, skipping: %s", src)
            continue
        # Resolve arcname relative to install_path so ZIP mirrors server layout
        try:
            arcname_base = src_path.relative_to(anchor)
        except ValueError:
            # Path is outside install_path — fall back to basename
            arcname_base = Path(src_path.name)

        if src_path.is_dir():
            for file in src_path.rglob("*"):
                if file.is_file():
                    arc = arcname_base / file.relative_to(src_path)
                    zf.write(file, arc)
        else:
            zf.write(src_path, arcname_base)


async def import_folder(server_name: str, folder: str, backup_dir: str) -> dict:
    """
    Turn an arbitrary folder (e.g. an old copy of a server or of its save folder)
    into a regular backup ZIP. Paths inside the ZIP are relative to `folder`;
    restore_backup() works out where each file belongs.
    """
    src = Path(folder)
    if not src.is_dir():
        raise MissingPathError(message("backup.import.folder_missing", path=str(folder)))

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{safe_name(server_name)}_import_{safe_name(src.name)}_{timestamp}.zip"
    backup_path = Path(backup_dir) / filename
    backup_path.parent.mkdir(parents=True, exist_ok=True)

    def _fill(zf: zipfile.ZipFile) -> None:
        count = 0
        for file in src.rglob("*"):
            if file.is_file():
                zf.write(file, file.relative_to(src))
                count += 1
        if count == 0:
            raise MessageError(message("backup.import.folder_empty", path=str(folder)))

    def _zip_folder() -> int:
        return _atomic_zip(backup_path, _fill)

    size = await asyncio.get_running_loop().run_in_executor(None, _zip_folder)
    return {"filename": filename, "path": str(backup_path), "size_bytes": size}


# ── Restore ──────────────────────────────────────────────────────────────────

RestoreFallback = Callable[[str], Optional[str]]


def plan_restore(
    zip_path: Path,
    install_path: Path,
    allowed_paths: Optional[list[str]],
    fallback: Optional[RestoreFallback] = None,
) -> list[tuple[str, Path]]:
    """
    Decide where each ZIP entry goes. Returns [(member_name, destination), ...].

    Accepts several layouts so old or hand-made copies restore without repacking:
      1. Paths relative to the install folder (what create_backup produces).
      2. The same, wrapped in one or more extra top-level folders
         (e.g. "MyServer/savegame/..."): leading components are stripped until
         the remainder lands inside an allowed path.
      3. Anything else is offered to the driver's `fallback(relative_path)`,
         which may return a relative destination (e.g. loose save files ->
         "savegame/<file>") or None to skip.

    If allowed_paths is None (no driver) every entry is restored as-is.
    """
    root = install_path.resolve()
    allowed = [Path(p).resolve() for p in allowed_paths] if allowed_paths else []

    def _inside(dest: Path, base: Path) -> bool:
        try:
            dest.relative_to(base)
            return True
        except ValueError:
            return False

    def _is_allowed(dest: Path) -> bool:
        return not allowed or any(dest == a or _inside(dest, a) for a in allowed)

    plan: list[tuple[str, Path]] = []
    with zipfile.ZipFile(zip_path) as zf:
        for member in zf.infolist():
            if member.is_dir():
                continue
            parts = PurePosixPath(member.filename.replace("\\", "/")).parts
            if any(p == ".." for p in parts):
                continue  # zip-slip

            candidates = ["/".join(parts[i:]) for i in range(len(parts))]
            if fallback:
                mapped = fallback("/".join(parts))
                if mapped:
                    candidates.append(mapped)

            for rel in candidates:
                dest = (root / rel).resolve()
                if _inside(dest, root) and _is_allowed(dest):
                    plan.append((member.filename, dest))
                    break

    # Two entries landing on the same file means the ZIP holds several copies
    # (e.g. a whole folder of savegame_<date>/ snapshots). Refuse rather than
    # silently mixing worlds.
    seen: dict[Path, str] = {}
    for member_name, dest in plan:
        if dest in seen:
            raise MessageError(message("backup.restore.several_copies", name=dest.name,
                                       first=seen[dest], second=member_name))
        seen[dest] = member_name
    return plan


def apply_restore(zip_path: Path, plan: list[tuple[str, Path]]) -> int:
    with zipfile.ZipFile(zip_path) as zf:
        for member_name, dest in plan:
            dest.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(member_name) as src, open(dest, "wb") as out:
                while chunk := src.read(1024 * 1024):
                    out.write(chunk)
    return len(plan)


def delete_backup_file_sync(path: str) -> bool:
    try:
        p = Path(path)
        if p.exists():
            p.unlink()
        return True
    except Exception as e:
        logger.error("Failed to delete backup file %s: %s", path, e)
        return False


async def delete_backup_file(path: str) -> bool:
    return delete_backup_file_sync(path)
