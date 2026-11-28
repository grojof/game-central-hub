import asyncio
import os
import shutil
import zipfile
from datetime import UTC, datetime
from functools import partial
from html import escape
from pathlib import Path

from fastapi import APIRouter, Depends, Request, UploadFile, File, Form
from fastapi.responses import HTMLResponse, FileResponse

import database
from auth_utils import get_current_user
from core.backup_manager import (
    apply_restore,
    delete_backup_file,
    import_folder,
    plan_restore,
    safe_name,
)
from core.driver_loader import get_driver
from core import i18n, messages, server_service
from core.server_service import Refused
from core.web import request_language, templates

router = APIRouter()

# Drop-zone for old copies (folders or ZIPs) uploaded by setup/deploy.ps1 or by hand.
IMPORT_SUBDIR = "import"


def backup_row_html(request: Request, instance_id: int, backup_id: int, filename: str, size_bytes: int,
                    created_at: str | None = None) -> str:
    """Single source for a backup table row: the same partial the server page includes."""
    row = {"id": backup_id, "filename": filename, "size_bytes": size_bytes,
           "created_at": created_at or datetime.now(UTC).isoformat()}
    return templates.get_template("partials/backup_row.html").render(request=request, b=row, server_id=instance_id)


def import_dir(backup_dir: str) -> Path:
    return Path(backup_dir) / IMPORT_SUBDIR


def list_import_candidates(backup_dir: str) -> list[str]:
    """Folders and ZIPs waiting in <backups>/import/ (shown in the UI selector)."""
    base = import_dir(backup_dir)
    if not base.is_dir():
        return []
    return sorted(
        p.name for p in base.iterdir()
        if p.is_dir() or p.suffix.lower() == ".zip"
    )


async def _instance(instance_id: int) -> dict:
    inst = await database.get_instance(instance_id)
    if not inst:
        raise Refused(messages.message("server.not_found"), status=404)
    return inst


async def _backup_file(backup_id: int, instance_id: int | None = None) -> tuple[dict, Path]:
    backup = await database.get_backup(backup_id)
    if not backup or (instance_id is not None and backup["server_id"] != instance_id):
        raise Refused(messages.message("backup.not_found"), status=404)
    path = Path(backup["path"])
    if not path.exists():
        raise Refused(messages.message("backup.file_missing", path=str(path)), status=404)
    return backup, path


@router.delete("/backups/{backup_id}", response_class=HTMLResponse)
async def delete_backup(backup_id: int, user=Depends(get_current_user)):
    backup = await database.get_backup(backup_id)
    if backup:
        await delete_backup_file(backup["path"])
        await database.delete_backup_record(backup_id)
    return HTMLResponse("")


@router.get("/backups/{backup_id}/download")
async def download_backup(backup_id: int, user=Depends(get_current_user)):
    backup, path = await _backup_file(backup_id)
    return FileResponse(
        path=str(path),
        filename=backup["filename"],
        media_type="application/zip",
    )


@router.post("/servers/{instance_id}/backup/upload", response_class=HTMLResponse)
async def upload_backup(
    request: Request,
    instance_id: int,
    file: UploadFile = File(...),
    user=Depends(get_current_user),
):
    inst = await _instance(instance_id)

    original = Path(file.filename or "").name  # strip any client-side directories
    if not original.lower().endswith(".zip"):
        raise Refused(messages.message("backup.upload.not_zip"), status=422)

    backup_dir = request.app.state.config["paths"]["backups"]
    Path(backup_dir).mkdir(parents=True, exist_ok=True)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{safe_name(inst['name'])}_upload_{safe_name(Path(original).stem)}_{stamp}.zip"
    dest_path = Path(backup_dir) / filename
    part_path = dest_path.with_suffix(".zip.part")

    # Stream to a temp file, validate (CRC of every entry), then move into place:
    # a bad upload never replaces or deletes an existing backup.
    def _save_and_validate() -> bool:
        try:
            with part_path.open("wb") as out:
                shutil.copyfileobj(file.file, out, length=1024 * 1024)
            with zipfile.ZipFile(part_path) as zf:
                if zf.testzip() is not None:
                    return False
            os.replace(part_path, dest_path)
            return True
        except (OSError, zipfile.BadZipFile):
            return False
        finally:
            part_path.unlink(missing_ok=True)

    if not await asyncio.get_running_loop().run_in_executor(None, _save_and_validate):
        raise Refused(messages.message("backup.upload.corrupt"), status=422)

    size_bytes = dest_path.stat().st_size
    backup_id = await database.create_backup_record(instance_id, filename, str(dest_path), size_bytes)
    return HTMLResponse(backup_row_html(request, instance_id, backup_id, filename, size_bytes))


@router.post("/servers/{instance_id}/backup/import", response_class=HTMLResponse)
async def import_backup(
    request: Request,
    instance_id: int,
    source: str = Form(""),
    user=Depends(get_current_user),
):
    """
    Register an old copy as a backup of this server. `source` is either an entry
    of <backups>/import/ (folder or ZIP) or an absolute path on the server.
    Folders are zipped; ZIPs are copied. Restore then works as with any backup.
    """
    inst = await _instance(instance_id)

    backup_dir = request.app.state.config["paths"]["backups"]
    source = source.strip().strip('"')
    if not source:
        raise Refused(messages.message("backup.import.nothing"), status=422)

    candidate = Path(source)
    if not candidate.is_absolute():
        candidate = import_dir(backup_dir) / source
    if not candidate.exists():
        raise Refused(messages.message("backup.import.folder_missing", path=str(candidate)), status=404)

    if candidate.is_dir():
        meta = await import_folder(inst["name"], str(candidate), backup_dir)   # MessageError: 422
    elif candidate.suffix.lower() == ".zip":
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"{safe_name(inst['name'])}_import_{safe_name(candidate.stem)}_{stamp}.zip"
        dest = Path(backup_dir) / filename
        await asyncio.get_running_loop().run_in_executor(None, shutil.copy2, candidate, dest)
        meta = {"filename": filename, "path": str(dest), "size_bytes": dest.stat().st_size}
    else:
        raise Refused(messages.message("backup.import.bad_type"), status=422)

    backup_id = await database.create_backup_record(
        instance_id, meta["filename"], meta["path"], meta["size_bytes"]
    )
    return HTMLResponse(backup_row_html(request, instance_id, backup_id, meta["filename"], meta["size_bytes"]))


@router.post("/servers/{instance_id}/restore/{backup_id}", response_class=HTMLResponse)
async def restore_backup(
    request: Request,
    instance_id: int,
    backup_id: int,
    user=Depends(get_current_user),
):
    inst = await _instance(instance_id)
    # An install or update would be writing the same files.
    await asyncio.to_thread(server_service.ensure_no_active_job, instance_id)
    row = await asyncio.to_thread(server_service.runtime_row, inst, get_driver(inst["driver_name"]))
    if row["state"] in ("starting", "running", "stopping"):
        raise Refused(messages.message("backup.restore.stop_first"))

    _, zip_path = await _backup_file(backup_id, instance_id)

    install_path = inst["install_path"]
    driver = get_driver(inst["driver_name"])
    allowed = driver.get_backup_paths(install_path) if driver else None
    fallback = partial(driver.restore_fallback_path, install_path) if driver else None

    def _restore() -> int:
        plan = plan_restore(zip_path, Path(install_path), allowed, fallback)
        if not plan:
            raise messages.MessageError(messages.message("backup.restore.nothing_recognised"))
        if driver and (note := driver.pre_restore(install_path, [dest for _, dest in plan])):
            notes.append(note)
        count = apply_restore(zip_path, plan)
        if driver and (note := driver.post_restore(install_path)):
            notes.append(note)
        return count

    notes: list = []
    try:
        count = await asyncio.get_running_loop().run_in_executor(None, _restore)
    except messages.MessageError as exc:
        raise Refused(exc.message, status=422, details=notes) from exc
    except OSError as exc:
        # Keep the pre_restore note: it says where the previous world was moved.
        raise Refused(messages.message("backup.restore.failed", reason=str(exc)), status=500, details=notes) from exc

    lang = request_language(request)
    extra = "".join(f'<br><span class="text-slate-400">{escape(messages.render(n, lang))}</span>' for n in notes)
    return HTMLResponse(
        f'<span class="text-emerald-400 text-xs">✓ {escape(i18n.t(lang, "backup.restore.done", count=count))}'
        f'{extra}</span>'
    )
