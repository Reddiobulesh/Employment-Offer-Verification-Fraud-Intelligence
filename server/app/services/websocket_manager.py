from __future__ import annotations

import logging
from typing import Any, Dict, List

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class WebSocketManager:
    """Manages active WebSocket clients per scan_id and replays latest state on connect."""

    def __init__(self) -> None:
        self._connections: Dict[str, List[WebSocket]] = {}
        self._latest_state: Dict[str, Dict[str, Any]] = {}

    async def connect(self, scan_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections.setdefault(scan_id, []).append(websocket)
        if scan_id in self._latest_state:
            try:
                await websocket.send_json(self._latest_state[scan_id])
            except Exception as exc:
                logger.debug("WebSocket initial replay failed for %s: %s", scan_id, exc)

    def disconnect(self, scan_id: str, websocket: WebSocket) -> None:
        conns = self._connections.get(scan_id, [])
        if websocket in conns:
            conns.remove(websocket)
        if not conns and scan_id in self._connections:
            del self._connections[scan_id]

    async def broadcast_progress(self, scan_id: str, payload: Dict[str, Any]) -> None:
        self._latest_state[scan_id] = payload
        conns = list(self._connections.get(scan_id, []))
        stale: List[WebSocket] = []
        for ws in conns:
            try:
                await ws.send_json(payload)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self.disconnect(scan_id, ws)

    def clear_state(self, scan_id: str) -> None:
        self._latest_state.pop(scan_id, None)


ws_manager = WebSocketManager()
