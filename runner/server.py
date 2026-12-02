"""The runner's local server: serves the built web app (dist/) to this machine and runs its model.

  GET /runner/hello        {"runner": "basecamp-one", "protocol": 1, "version": ...}: the page uses the runner
  GET /models/index.json   the built-in models (Store), instead of the site's
  WS  /runner/engine       the engine messages (engine.py, src/engine/runner-engine.js)
  WS  /runner/updates      update state and the page's answers (updater.py, src/runner-update.js)
  GET anything else        the file from the site folder

Bound to 127.0.0.1 only. The engine socket accepts only this server's own page (Origin check), so no other website
open in a browser on this machine can drive the runner. One page at a time: a new connection takes over.
"""
import asyncio
import json
import mimetypes
import os
from http import HTTPStatus
from pathlib import Path

from websockets.asyncio.server import serve
from websockets.datastructures import Headers
from websockets.http11 import Response

from codec import decode, encode
from engine import Engine

PROTOCOL = 1
TYPES = {".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".html": "text/html; charset=utf-8",
         ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".webp": "image/webp", ".wasm": "application/wasm",
         ".woff2": "font/woff2", ".txt": "text/plain; charset=utf-8", ".md": "text/plain; charset=utf-8"}


def response(status, body=b"", content_type="text/plain; charset=utf-8"):
    headers = Headers([("Content-Type", content_type), ("Content-Length", str(len(body))),
                       ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff")])
    return Response(status.value, status.phrase, headers, body)


class Server:
    def __init__(self, site, store, port, version, on_idle=None, on_install=None):
        self.site, self.store, self.port, self.version = Path(site).resolve(), store, port, version
        self.origins = {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}
        self.engine = Engine(store, self._send_from_thread)
        self.loop, self.outbox, self.connection = None, None, None
        self.on_idle, self.on_install = on_idle, on_install
        self.updater, self.update_sockets = None, set()

    # Engine threads -> the current page, in order.
    def _send_from_thread(self, message):
        if self.loop and self.outbox:
            self.loop.call_soon_threadsafe(self.outbox.put_nowait, encode(message))

    def process_request(self, connection, request):
        path = request.path.split("?", 1)[0]
        if path in ("/runner/engine", "/runner/updates"):
            origin = request.headers.get("Origin")
            if origin not in self.origins:
                return response(HTTPStatus.FORBIDDEN, b"Not this app's page")
            return None                                   # continue with the WebSocket handshake
        if path == "/runner/hello":
            body = json.dumps({"runner": "basecamp-one", "protocol": PROTOCOL, "version": self.version}).encode()
            return response(HTTPStatus.OK, body, "application/json")
        if path == "/models/index.json":
            return response(HTTPStatus.OK, json.dumps(self.store.catalogue()).encode(), "application/json")
        relative = "index.html" if path in ("/", "") else path.lstrip("/")
        target = (self.site / relative).resolve()
        if self.site not in target.parents and target != self.site or not target.is_file():
            return response(HTTPStatus.NOT_FOUND, b"Not found")
        kind = TYPES.get(target.suffix.lower()) or mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        return response(HTTPStatus.OK, target.read_bytes(), kind)

    # ---------- updates (updater.py): state to every open page; "download" / "install" from the page ----------
    def update_changed(self, state):
        if self.loop:
            self.loop.call_soon_threadsafe(self._broadcast_update, state)

    def _broadcast_update(self, state):
        for socket in list(self.update_sockets):
            asyncio.ensure_future(socket.send(json.dumps(state)))

    async def update_handler(self, connection):
        self.update_sockets.add(connection)
        try:
            await connection.send(json.dumps(self.updater.state if self.updater else {"state": "unavailable"}))
            async for message in connection:
                request = json.loads(message) if isinstance(message, str) else {}
                if not self.updater:
                    continue
                if request.get("type") == "download":
                    self.updater.download()
                elif request.get("type") == "install" and self.updater.state.get("state") == "ready":
                    self.updater.apply(os.getpid())
                    if self.on_install:
                        self.on_install()             # stop the server; the swap starts when this process exits
        finally:
            self.update_sockets.discard(connection)

    async def handler(self, connection):
        if connection.request.path.split("?", 1)[0] == "/runner/updates":
            return await self.update_handler(connection)
        if self.connection is not None:                   # one page at a time: the newest takes over
            await self.connection.close(1000, "Opened in another window")
        self.connection, self.outbox = connection, asyncio.Queue()
        outbox = self.outbox

        async def pump():
            while True:
                await connection.send(await outbox.get())
        sender = asyncio.create_task(pump())
        try:
            async for frame in connection:
                if isinstance(frame, (bytes, bytearray)):
                    self.engine.handle(decode(bytes(frame)))
        finally:
            sender.cancel()
            if self.connection is connection:
                self.connection, self.outbox = None, None
                if self.on_idle:
                    self.on_idle()

    async def run(self, stop):
        self.loop = asyncio.get_running_loop()
        async with serve(self.handler, "127.0.0.1", self.port, process_request=self.process_request,
                         max_size=512 * 2 ** 20, compression=None, ping_interval=None):
            await stop
