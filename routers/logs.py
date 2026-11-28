import asyncio
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from auth_utils import verify_session_token
from core.process_manager import process_manager

router = APIRouter()


@router.websocket("/ws/logs/{instance_id}")
async def ws_logs(websocket: WebSocket, instance_id: int):
    # Validate session cookie before accepting
    token = websocket.cookies.get("session")
    if not token or not verify_session_token(token):
        await websocket.close(code=1008)
        return

    await websocket.accept()

    # Send buffered log lines first
    for line in process_manager.get_log_buffer(instance_id):
        await websocket.send_text(line)

    queue: asyncio.Queue = asyncio.Queue(maxsize=200)
    await process_manager.subscribe(instance_id, queue)

    try:
        while True:
            try:
                line = await asyncio.wait_for(queue.get(), timeout=30.0)
                await websocket.send_text(line)
            except asyncio.TimeoutError:
                # Send a keepalive ping
                try:
                    await websocket.send_text("\x00")
                except Exception:
                    break
    except WebSocketDisconnect:
        pass
    finally:
        await process_manager.unsubscribe(instance_id, queue)
