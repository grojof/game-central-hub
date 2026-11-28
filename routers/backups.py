import asyncio
import os
import shutil
import zipfile
from datetime import datetime
from functools import partial
from html import escape
from pathlib import Path

from fastapi import APIRouter, Depends, Request, UploadFile, File, Form, HTTPException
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
from core import messages, server_service

router = APIRouter()

# Drop-zone for old copies (folders or ZIPs) uploaded by setup/deploy.ps1 or by hand.
IMPORT_SUBDIR = "import"


def _msg(text: str, color: str = "red", status_code: int = 200) -> HTMLResponse:
    # Always 200: htmx 1.9 does not swap 4xx/5xx responses, so an error status
    # would leave the message area empty. `status_code` is kept for readability.
    return HTMLResponse(f'<span class="text-{color}-400 text-xs">{escape(text)}</span>')


def backup_row_html(instance_id: int, backup_id: int, filename: str, size_bytes: int, when: str = "ahora") -> str:
    """Single source for a backup table row (template list, create, upload, import)."""
    size_mb = round(size_bytes / 1024 / 1024, 1)
    name = escape(filename)
    return (
        f'<tr id="backup-{backup_id}" class="border-t border-slate-700">'
        f'<td class="py-2 pr-4 text-white break-all text-sm">{name}</td>'
        f'<td class="py-2 pr-4 text-slate-400 text-sm whitespace-nowrap">{escape(when)}</td>'
        f'<td class="py-2 pr-4 text-slate-400 text-sm whitespace-nowrap">{size_mb} MB</td>'
        f'<td class="py-2 whitespace-nowrap">'
        f'<a href="/backups/{backup_id}/download" class="text-sky-400 hover:text-sky-300 text-xs mr-3">⬇ Descargar</a>'
        f'<button hx-post="/servers/{instance_id}/restore/{backup_id}" '
        f'hx-confirm="¿Restaurar este backup? El servidor debe estar parado. Se sobreescribirán los datos actuales." '
        f'hx-target="#restore-msg" hx-swap="innerHTML" '
        f'class="text-amber-400 hover:text-amber-300 text-xs mr-3">↩ Restaurar</button>'
        f'<button hx-delete="/backups/{backup_id}" hx-target="#backup-{backup_id}" hx-swap="outerHTML" '
        f'hx-confirm="¿Eliminar este backup?" '
        f'class="text-red-400 hover:text-red-300 text-xs">✕ Eliminar</button>'
        f'</td>'
        f'</tr>'
    )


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


@router.delete("/backups/{backup_id}", response_class=HTMLResponse)
async def delete_backup(backup_id: int, user=Depends(get_current_user)):
    backup = await database.get_backup(backup_id)
    if backup:
        await delete_backup_file(backup["path"])
        await database.delete_backup_record(backup_id)
    return HTMLResponse("")


@router.get("/backups/{backup_id}/download")
async def download_backup(backup_id: int, user=Depends(get_current_user)):
    backup = await database.get_backup(backup_id)
    if not backup:
        raise HTTPException(status_code=404, detail="Backup no encontrado")
    path = Path(backup["path"])
    if not path.exists():
        raise HTTPException(status_code=404, detail="Archivo de backup no encontrado en disco")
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
    inst = await database.get_instance(instance_id)
    if not inst:
        return _msg("Servidor no encontrado.", status_code=404)

    original = Path(file.filename or "").name  # strip any client-side directories
    if not original.lower().endswith(".zip"):
        return _msg("Solo se admiten archivos .zip.", status_code=400)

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
        except Exception:
            return False
        finally:
            part_path.unlink(missing_ok=True)

    if not await asyncio.get_running_loop().run_in_executor(None, _save_and_validate):
        return _msg("El archivo ZIP está corrupto o no es válido.", status_code=400)

    size_bytes = dest_path.stat().st_size
    backup_id = await database.create_backup_record(instance_id, filename, str(dest_path), size_bytes)
    return HTMLResponse(backup_row_html(instance_id, backup_id, filename, size_bytes))


@router.post("/servers/{instance_id}/backup/import", response_class=HTMLResponse)
async def import_backup(
    request: Request,
    instance_id: int,
    source: str = Form(...),
    user=Depends(get_current_user),
):
    """
    Register an old copy as a backup of this server. `source` is either an entry
    of <backups>/import/ (folder or ZIP) or an absolute path on the server.
    Folders are zipped; ZIPs are copied. Restore then works as with any backup.
    """
    inst = await database.get_instance(instance_id)
    if not inst:
        return _msg("Servidor no encontrado.", status_code=404)

    backup_dir = request.app.state.config["paths"]["backups"]
    source = source.strip().strip('"')
    if not source:
        return _msg("Indica una carpeta o ZIP a importar.", status_code=400)

    candidate = Path(source)
    if not candidate.is_absolute():
        candidate = import_dir(backup_dir) / source
    if not candidate.exists():
        return _msg(f"No existe en el servidor: {candidate}", status_code=404)

    try:
        if candidate.is_dir():
            meta = await import_folder(inst["name"], str(candidate), backup_dir)
        elif candidate.suffix.lower() == ".zip":
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"{safe_name(inst['name'])}_import_{safe_name(candidate.stem)}_{stamp}.zip"
            dest = Path(backup_dir) / filename
            await asyncio.get_running_loop().run_in_executor(None, shutil.copy2, candidate, dest)
            meta = {"filename": filename, "path": str(dest), "size_bytes": dest.stat().st_size}
        else:
            return _msg("Solo se pueden importar carpetas o archivos .zip.", status_code=400)
    except Exception as e:
        return _msg(f"Error importando: {e}", status_code=500)

    backup_id = await database.create_backup_record(
        instance_id, meta["filename"], meta["path"], meta["size_bytes"]
    )
    return HTMLResponse(backup_row_html(instance_id, backup_id, meta["filename"], meta["size_bytes"]))


@router.post("/servers/{instance_id}/restore/{backup_id}", response_class=HTMLResponse)
async def restore_backup(
    instance_id: int,
    backup_id: int,
    user=Depends(get_current_user),
):
    inst = await database.get_instance(instance_id)
    if not inst:
        return _msg("Servidor no encontrado.", status_code=404)

    try:
        await asyncio.to_thread(server_service.ensure_no_active_job, instance_id)
    except server_service.Refused as exc:   # an install or update is writing the same files
        return HTMLResponse(f'<p class="text-red-400 text-xs">{escape(messages.render(exc.message))}</p>',
                            status_code=exc.status)
    row = await asyncio.to_thread(server_service.runtime_row, inst, get_driver(inst["driver_name"]))
    if row["state"] in ("starting", "running", "stopping"):
        return _msg("⚠ Detén el servidor antes de restaurar un backup.")

    backup = await database.get_backup(backup_id)
    if not backup or backup["server_id"] != instance_id:
        return _msg("Backup no encontrado.", status_code=404)

    zip_path = Path(backup["path"])
    if not zip_path.exists():
        return _msg("Archivo de backup no encontrado en disco.", status_code=404)

    install_path = inst["install_path"]
    driver = get_driver(inst["driver_name"])
    allowed = driver.get_backup_paths(install_path) if driver else None
    fallback = partial(driver.restore_fallback_path, install_path) if driver else None

    def _restore() -> int:
        plan = plan_restore(zip_path, Path(install_path), allowed, fallback)
        if not plan:
            raise ValueError(
                "El ZIP no contiene ningún archivo reconocible para este juego "
                "(revisa la estructura en 'Formato del archivo de backup')."
            )
        if driver and (note := driver.pre_restore(install_path, [dest for _, dest in plan])):
            notes.append(note)
        count = apply_restore(zip_path, plan)
        if driver and (note := driver.post_restore(install_path)):
            notes.append(note)
        return count

    notes: list[str] = []
    try:
        count = await asyncio.get_running_loop().run_in_executor(None, _restore)
    except Exception as e:
        # Keep the pre_restore note: it says where the previous world was moved.
        detail = " ".join([f"Error restaurando: {e}."] + notes)
        return _msg(detail, status_code=500)

    extra = "".join(f'<br><span class="text-slate-400">{escape(n)}</span>' for n in notes)
    return HTMLResponse(
        f'<span class="text-emerald-400 text-xs">✓ Restaurados {count} archivos. '
        f'Puedes arrancar el servidor.{extra}</span>'
    )
