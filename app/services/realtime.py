import asyncio
import json
from collections.abc import Mapping

from fastapi import WebSocket


class DashboardHub:
    def __init__(self):
        self.connections: set[WebSocket] = set()
        self.lock = asyncio.Lock()
        self.loop: asyncio.AbstractEventLoop | None = None

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        async with self.lock:
            self.connections.add(websocket)

    async def disconnect(self, websocket: WebSocket):
        async with self.lock:
            self.connections.discard(websocket)

    async def broadcast(self, message: Mapping):
        payload = json.dumps(dict(message), default=str)
        async with self.lock:
            peers = tuple(self.connections)
        stale = []
        for peer in peers:
            try:
                await peer.send_text(payload)
            except Exception:
                stale.append(peer)
        if stale:
            async with self.lock:
                self.connections.difference_update(stale)

    def publish_from_thread(self, message: Mapping):
        if self.loop and self.loop.is_running():
            asyncio.run_coroutine_threadsafe(self.broadcast(message), self.loop)


dashboard_hub = DashboardHub()
