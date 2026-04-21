"""FastAPI web server + WebSocket broadcaster with in-memory ring buffer.

One server per orchestrator process; random free port by default.
"""
from __future__ import annotations

import asyncio
import json
import logging
import secrets
import socket
import threading
from collections import deque
from pathlib import Path
from typing import Any, Deque, List, Optional

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import uvicorn

from . import pod as pod_mod, registry
from .events import ExperimentMeta, RunEvent

log = logging.getLogger(__name__)


def _pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _web_dist() -> Optional[Path]:
    """Locate the built React bundle.

    Preference order:
      1. Packaged layout (`runpod_runner/web_dist` next to this file)
      2. Development layout (`<repo>/web/dist`)
    """
    here = Path(__file__).resolve().parent
    packaged = here / "web_dist"
    if packaged.exists():
        return packaged
    repo_root = here.parent.parent
    dev = repo_root / "web" / "dist"
    if dev.exists():
        return dev
    return None


class WebServer:
    """Uvicorn-hosted FastAPI app with a background WebSocket broadcaster."""

    def __init__(
        self, *, host: str = "127.0.0.1", port: Optional[int] = None,
        ring_size: int = 2000,
    ) -> None:
        self.host = host
        self.port = port or _pick_free_port()
        self.token = secrets.token_hex(6)
        self._ring: Deque[dict] = deque(maxlen=ring_size)
        self._subscribers: List[asyncio.Queue] = []
        self._subscribers_lock = asyncio.Lock()
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._server: Optional[uvicorn.Server] = None
        self._thread: Optional[threading.Thread] = None
        self._experiment_meta: Optional[dict] = None
        self.app = self._build_app()

    # ---- public API ----

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}/?token={self.token}"

    def publish(self, event: RunEvent) -> None:
        """Thread-safe: publish an event onto the bus."""
        payload = event.to_dict()
        if isinstance(event, ExperimentMeta):
            self._experiment_meta = payload
        self._ring.append(payload)
        loop = self._loop
        if loop is None:
            return

        async def _fanout() -> None:
            async with self._subscribers_lock:
                dead: list[asyncio.Queue] = []
                for q in self._subscribers:
                    try:
                        q.put_nowait(payload)
                    except asyncio.QueueFull:
                        dead.append(q)
                for q in dead:
                    self._subscribers.remove(q)

        asyncio.run_coroutine_threadsafe(_fanout(), loop)

    def start(self) -> None:
        cfg = uvicorn.Config(
            self.app, host=self.host, port=self.port,
            log_level="warning", access_log=False, lifespan="on",
        )
        self._server = uvicorn.Server(cfg)

        def _run() -> None:
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
            self._loop.run_until_complete(self._server.serve())

        self._thread = threading.Thread(target=_run, name="webserver", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=timeout)

    # ---- app ----

    def _build_app(self) -> FastAPI:
        app = FastAPI(title="Runpod Orchestrator")

        def _require_token(token: Optional[str]) -> None:
            if token != self.token:
                raise HTTPException(status_code=403, detail="bad token")

        @app.get("/api/hello")
        async def hello(token: Optional[str] = None):
            _require_token(token)
            return {"ok": True, "version": "0.3.0"}

        @app.get("/api/state")
        async def state(token: Optional[str] = None):
            _require_token(token)
            return {
                "experiment": self._experiment_meta,
                "runs": [h.to_dict() for h in registry.all_handles()],
                "account_balance_usd": pod_mod.get_account_balance(),
                "ring": list(self._ring),
            }

        @app.post("/api/run/{run_num}/kill")
        async def kill_run(run_num: int, token: Optional[str] = None):
            _require_token(token)
            h = registry.get(run_num)
            if h is None or not h.pod_id:
                raise HTTPException(status_code=404, detail="no live pod")
            threading.Thread(
                target=pod_mod.terminate_pod, args=(h.pod_id,), daemon=True,
            ).start()
            registry.update(run_num, status="stopped")
            return {"ok": True}

        @app.post("/api/kill-all")
        async def kill_all(token: Optional[str] = None):
            _require_token(token)
            killed = 0
            for h in registry.all_handles():
                if h.pod_id and h.status not in ("success", "failed", "error", "stopped"):
                    threading.Thread(
                        target=pod_mod.terminate_pod, args=(h.pod_id,), daemon=True,
                    ).start()
                    registry.update(h.run_num, status="stopped")
                    killed += 1
            return {"killed": killed}

        @app.post("/api/shutdown")
        async def shutdown(token: Optional[str] = None):
            """Kill all live pods and tear down the orchestrator process."""
            _require_token(token)
            killed = 0
            for h in registry.all_handles():
                if h.pod_id and h.status not in ("success", "failed", "error", "stopped"):
                    threading.Thread(
                        target=pod_mod.terminate_pod, args=(h.pod_id,), daemon=True,
                    ).start()
                    registry.update(h.run_num, status="stopped")
                    killed += 1
            # Signal the main process. SIGINT triggers the CLI's double-tap handler
            # which drains live pods and releases the shutdown_event.
            def _exit_soon() -> None:
                import os, signal, time
                time.sleep(0.3)
                try:
                    os.kill(os.getpid(), signal.SIGINT)
                except Exception:
                    os._exit(0)
            threading.Thread(target=_exit_soon, daemon=True).start()
            return {"killed": killed, "shutting_down": True}

        @app.get("/api/runs/{run_num}/stdout")
        async def stdout(run_num: int, token: Optional[str] = None):
            _require_token(token)
            h = registry.get(run_num)
            if h is None or not h.pod_stdout_local or not Path(h.pod_stdout_local).exists():
                return JSONResponse({"text": ""})
            return JSONResponse({"text": Path(h.pod_stdout_local).read_text(encoding="utf-8", errors="replace")})

        @app.get("/api/runs/{run_num}/stderr")
        async def stderr(run_num: int, token: Optional[str] = None):
            _require_token(token)
            h = registry.get(run_num)
            if h is None or not h.pod_stderr_local or not Path(h.pod_stderr_local).exists():
                return JSONResponse({"text": ""})
            return JSONResponse({"text": Path(h.pod_stderr_local).read_text(encoding="utf-8", errors="replace")})

        @app.get("/api/runs/{run_num}/artifacts")
        async def artifacts(run_num: int, token: Optional[str] = None):
            _require_token(token)
            h = registry.get(run_num)
            if h is None or not h.log_file:
                return JSONResponse({"files": []})
            run_dir = Path(h.log_file).parent
            files: list[dict[str, Any]] = []
            if run_dir.exists():
                for p in sorted(run_dir.rglob("*")):
                    if p.is_file():
                        files.append({
                            "name": p.name,
                            "path": str(p.relative_to(run_dir)),
                            "size": p.stat().st_size,
                        })
            return JSONResponse({"files": files, "run_dir": str(run_dir)})

        @app.get("/api/runs/{run_num}/artifacts/{rel:path}")
        async def artifact_file(run_num: int, rel: str, token: Optional[str] = None):
            _require_token(token)
            h = registry.get(run_num)
            if h is None or not h.log_file:
                raise HTTPException(status_code=404, detail="no run")
            run_dir = Path(h.log_file).parent
            target = (run_dir / rel).resolve()
            if not str(target).startswith(str(run_dir.resolve())) or not target.exists():
                raise HTTPException(status_code=404, detail="no such artifact")
            return FileResponse(target, filename=target.name)

        @app.websocket("/ws")
        async def ws(websocket: WebSocket, token: Optional[str] = None):
            if token != self.token:
                await websocket.close(code=4403)
                return
            await websocket.accept()
            q: asyncio.Queue = asyncio.Queue(maxsize=1024)
            async with self._subscribers_lock:
                self._subscribers.append(q)
            # replay ring buffer
            for evt in list(self._ring):
                try:
                    await websocket.send_text(json.dumps(evt, default=str))
                except Exception:
                    break
            try:
                while True:
                    evt = await q.get()
                    await websocket.send_text(json.dumps(evt, default=str))
            except WebSocketDisconnect:
                pass
            except Exception as e:
                log.debug("ws closed: %s", e)
            finally:
                async with self._subscribers_lock:
                    if q in self._subscribers:
                        self._subscribers.remove(q)

        # ---- static frontend ----
        dist = _web_dist()
        if dist is not None:
            app.mount("/assets", StaticFiles(directory=str(dist / "assets")), name="assets")

            @app.get("/")
            async def index():
                return FileResponse(dist / "index.html")

            @app.get("/{path:path}")
            async def spa(path: str):
                # SPA fallback for client-side routes
                f = dist / path
                if f.is_file():
                    return FileResponse(f)
                return FileResponse(dist / "index.html")
        else:
            @app.get("/")
            async def no_ui():
                return JSONResponse({
                    "note": "web UI bundle not found. Run `pixi run build-ui`.",
                    "api": ["/api/state", "/api/hello", "/ws"],
                })

        return app
