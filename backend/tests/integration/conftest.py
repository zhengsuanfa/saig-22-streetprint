"""Real processes: a uvicorn API server and a separate `python -m app.worker`, sharing one isolated SQLite DB + file dir.

Ports: only the aux range 7220–7229 (never 5xxx/8xxx/6xxx/9xxx used by other projects or the dev stack).
"""
from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, Optional

import httpx
import pytest

from app.config import settings

BACKEND = Path(__file__).resolve().parents[2]
PY = sys.executable


def _free_port() -> int:
    for port in range(7220, 7230):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError("no free port in 7220–7229")


class Stack:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.port = _free_port()
        self.base = f"http://127.0.0.1:{self.port}"
        self.api: Optional[subprocess.Popen] = None
        self.worker: Optional[subprocess.Popen] = None
        self.logs = data_dir / "logs"
        self.logs.mkdir(parents=True, exist_ok=True)
        self._n = 0

    def env(self, **extra) -> Dict[str, str]:
        e = {k: v for k, v in os.environ.items() if not k.startswith("SAIG_")}
        e.update({"STREETPRINT_ENV": "test", "STREETPRINT_IGNORE_DOTENV": "1", "STREETPRINT_DATA_DIR": str(self.data_dir),
                  "STREETPRINT_PORT": str(self.port), "STREETPRINT_LEASE_SECONDS": "3", "PYTHONUNBUFFERED": "1"})
        e.update(extra)
        return e

    def seed(self) -> None:
        r = subprocess.run([PY, "-m", "app.seed"], cwd=BACKEND, env=self.env(), capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stderr[-2000:]

    def start_api(self) -> None:
        self._n += 1
        log = open(self.logs / f"api-{self._n}.log", "w")
        self.api = subprocess.Popen([PY, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(self.port), "--log-level", "warning"],
                                    cwd=BACKEND, env=self.env(), stdout=log, stderr=subprocess.STDOUT)
        t0 = time.time()
        while time.time() - t0 < 30:
            try:
                if httpx.get(f"{self.base}/api/v1/health", timeout=1).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            if self.api.poll() is not None:
                raise RuntimeError((self.logs / f"api-{self._n}.log").read_text()[-2000:])
            time.sleep(0.2)
        raise RuntimeError("api did not start")

    def stop_api(self) -> None:
        if self.api and self.api.poll() is None:
            self.api.send_signal(signal.SIGTERM)
            try:
                self.api.wait(10)
            except subprocess.TimeoutExpired:
                self.api.kill()
                self.api.wait(5)
        self.api = None

    def start_worker(self) -> subprocess.Popen:
        self._n += 1
        log = open(self.logs / f"worker-{self._n}.log", "w")
        self.worker = subprocess.Popen([PY, "-m", "app.worker"], cwd=BACKEND, env=self.env(), stdout=log, stderr=subprocess.STDOUT)
        return self.worker

    def kill_worker(self, sig=signal.SIGKILL) -> None:
        if self.worker and self.worker.poll() is None:
            self.worker.send_signal(sig)
            self.worker.wait(10)
        self.worker = None

    def client(self) -> httpx.Client:
        return httpx.Client(base_url=self.base, timeout=60)

    def close(self) -> None:
        self.kill_worker(signal.SIGTERM)
        self.stop_api()


@pytest.fixture(scope="module")
def stack():
    d = settings.data_dir / f"integration-{os.getpid()}-{int(time.time())}"
    d.mkdir(parents=True, exist_ok=True)
    s = Stack(d)
    s.seed()
    s.start_api()
    try:
        yield s
    finally:
        s.close()
