"""Local WebSocket server that receives barcodes from the Android scanner app."""
import asyncio
import hmac
import json
import threading
import uuid

from PySide6.QtCore import QObject, Signal
from websockets.asyncio.server import serve

import database as db


class ScannerServer(QObject):
    barcode_received = Signal(str, str, str, int)   # device_id, device_name, barcode, quantity
    device_connected = Signal(str, str, str)    # device_id, name, ip
    device_disconnected = Signal(str)           # device_id
    server_status = Signal(bool, str)           # running, message

    def __init__(self, parent=None):
        super().__init__(parent)
        self._thread = None
        self._loop = None
        self._stop = None
        self._clients = {}      # device_id -> websocket
        self._names = {}
        self.port = 0
        self.running = False
        self.error = None

    # ------------------------------------------------------------ lifecycle
    def start(self, port):
        self.stop()
        self.port = int(port)
        self.error = None
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, name="ScannerServer", daemon=True)
        self._thread.start()
        self._ready.wait(5)
        return self.running

    def stop(self):
        loop, stop = self._loop, self._stop
        if loop and stop and loop.is_running():
            loop.call_soon_threadsafe(stop.set)
        if self._thread:
            self._thread.join(4)
        self._thread = None
        self.running = False

    def _run(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        try:
            loop.run_until_complete(self._main())
        except Exception as e:  # noqa: BLE001
            self.error = str(e)
            self._ready.set()
            self.server_status.emit(False, f"Scanner server error: {e}")
        finally:
            self.running = False
            loop.close()

    async def _main(self):
        self._stop = asyncio.Event()
        try:
            async with serve(self._handler, "0.0.0.0", self.port, ping_interval=20,
                             ping_timeout=20, max_size=65536):
                self.running = True
                self._ready.set()
                self.server_status.emit(True, f"Scanner server listening on port {self.port}")
                await self._stop.wait()
        except OSError as e:
            self.error = f"Cannot start scanner server on port {self.port}: {e.strerror or e}"
            self._ready.set()
            self.server_status.emit(False, self.error)

    # -------------------------------------------------------------- clients
    async def _handler(self, ws):
        device_id = None
        try:
            raw = await asyncio.wait_for(ws.recv(), 10)
            msg = json.loads(raw)
            token = db.get_setting("pair_token")
            if (msg.get("type") != "auth" or not token
                    or not hmac.compare_digest(str(msg.get("token", "")), token)):
                await ws.send(json.dumps({"type": "auth_failed"}))
                await ws.close(4001, "bad token")
                return
            device_id = str(msg.get("device_id") or uuid.uuid4().hex)[:64]
            name = str(msg.get("name") or "Android scanner")[:60]
            ip = ws.remote_address[0] if ws.remote_address else ""
            old = self._clients.get(device_id)
            if old is not None:
                try:
                    await old.close(4002, "replaced")
                except Exception:  # noqa: BLE001
                    pass
            self._clients[device_id] = ws
            self._names[device_id] = name
            db.upsert_device(device_id, name, ip)
            await ws.send(json.dumps({"type": "auth_ok", "device_id": device_id, "pos": db.APP_NAME}))
            self.device_connected.emit(device_id, name, ip)
            async for raw in ws:
                try:
                    m = json.loads(raw)
                except ValueError:
                    continue
                kind = m.get("type")
                if kind == "scan":
                    code = str(m.get("barcode", "")).strip()[:128]
                    if code:
                        try:
                            qty = max(1, min(int(m.get("qty", 1)), 999))
                        except (TypeError, ValueError):
                            qty = 1
                        db.device_scanned(device_id)
                        self.barcode_received.emit(device_id, name, code, qty)
                elif kind == "ping":
                    await ws.send(json.dumps({"type": "pong"}))
        except Exception:  # noqa: BLE001  (timeouts, bad JSON, dropped Wi-Fi)
            pass
        finally:
            if device_id and self._clients.get(device_id) is ws:
                del self._clients[device_id]
                self._names.pop(device_id, None)
                db.device_offline(device_id)
                self.device_disconnected.emit(device_id)

    # ------------------------------------------------------------- commands
    def connected_ids(self):
        return list(self._clients.keys())

    def _submit(self, coro):
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(coro, self._loop)

    def send_to(self, device_id, obj):
        ws = self._clients.get(device_id)
        if ws is not None:
            self._submit(ws.send(json.dumps(obj)))

    def disconnect_device(self, device_id):
        ws = self._clients.get(device_id)
        if ws is not None:
            self._submit(ws.close(4003, "disconnected by POS"))

    def disconnect_all(self):
        for did in list(self._clients):
            self.disconnect_device(did)
