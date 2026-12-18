"""Async & thread-safe WebSocket ConnectionManager and /ws/alerts endpoint."""
from __future__ import annotations

import asyncio
from typing import Any
from weakref import WeakKeyDictionary

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from app.core.state import runtime_state


class ConnectionManager:
    """Manages active WebSocket clients and broadcasts WsEnvelope JSON frames."""

    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()
        self._lock = asyncio.Lock()
        self._send_locks: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = WeakKeyDictionary()

    def _get_send_lock(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        lock = self._send_locks.get(loop)
        if lock is None:
            lock = asyncio.Lock()
            self._send_locks[loop] = lock
        return lock

    @property
    def active_count(self) -> int:
        return len(self._connections)

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections.add(websocket)

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            self._connections.discard(websocket)

    async def send_personal_json(self, websocket: WebSocket, payload: dict[str, Any] | BaseModel) -> None:
        data = payload.model_dump() if isinstance(payload, BaseModel) else payload
        async with self._get_send_lock():
            await websocket.send_json(data)

    async def broadcast(self, envelope: dict[str, Any] | BaseModel) -> None:
        data = envelope.model_dump() if isinstance(envelope, BaseModel) else envelope
        async with self._lock:
            targets = list(self._connections)
        if not targets:
            return

        stale: list[WebSocket] = []
        async with self._get_send_lock():
            for ws in targets:
                try:
                    await ws.send_json(data)
                except Exception:
                    stale.append(ws)

        if stale:
            async with self._lock:
                for ws in stale:
                    self._connections.discard(ws)

    def broadcast_from_thread(
        self,
        loop: asyncio.AbstractEventLoop | None,
        envelope: dict[str, Any] | BaseModel,
    ) -> None:
        """Schedule a broadcast onto an asyncio event loop from a background worker thread."""
        if loop is None or loop.is_closed() or not loop.is_running():
            return
        try:
            asyncio.run_coroutine_threadsafe(self.broadcast(envelope), loop)
        except RuntimeError:
            pass


ws_manager = ConnectionManager()
ws_router = APIRouter()


@ws_router.websocket("/ws/alerts")
async def alerts_websocket(websocket: WebSocket) -> None:
    await ws_manager.connect(websocket)
    try:
        snapshot = runtime_state.get_ws_snapshot_dict()
        await ws_manager.send_personal_json(websocket, snapshot)
        while True:
            msg = await websocket.receive_text()
            if msg.strip().lower() == "ping":
                snap = runtime_state.get_ws_snapshot_dict()
                snap["type"] = "heartbeat"
                await ws_manager.send_personal_json(websocket, snap)
    except WebSocketDisconnect:
        pass
    finally:
        await ws_manager.disconnect(websocket)
