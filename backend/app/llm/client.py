"""Thin async client for the Ollama HTTP API."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import httpx

BENCHMARK_PROMPT = (
    "Napisz po polsku krótki akapit (4–5 zdań) dla początkujących o tym, czym jest oświetlenie trzypunktowe "
    "w grafice 3D."
)


class OllamaError(RuntimeError):
    pass


@dataclass
class BenchmarkResult:
    model: str
    tokens_per_s: float | None
    load_s: float
    total_s: float
    gpu_fraction: float | None  # share of the model held in VRAM (1.0 = fully on GPU)
    sample: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class OllamaClient:
    def __init__(self, base_url: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._base_url = base_url.rstrip("/")
        self._transport = transport

    def _client(self, timeout: float | None = 10.0) -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url=self._base_url, timeout=timeout, transport=self._transport)

    async def version(self) -> str | None:
        """Return Ollama version, or None when it is not reachable."""
        try:
            async with self._client(timeout=2.0) as c:
                r = await c.get("/api/version")
                r.raise_for_status()
                return str(r.json().get("version", "?"))
        except httpx.HTTPError:
            return None

    async def list_models(self) -> list[dict[str, Any]]:
        async with self._client() as c:
            r = await c.get("/api/tags")
            r.raise_for_status()
            models: list[dict[str, Any]] = r.json().get("models", [])
            return models

    async def running_models(self) -> list[dict[str, Any]]:
        async with self._client() as c:
            r = await c.get("/api/ps")
            r.raise_for_status()
            models: list[dict[str, Any]] = r.json().get("models", [])
            return models

    async def unload_all(self) -> list[str]:
        """Free the GPU: ask Ollama to unload every loaded model now (keep_alive 0)."""
        names = [m.get("name") or m.get("model") for m in await self.running_models()]
        async with self._client(timeout=60.0) as c:
            for name in filter(None, names):
                r = await c.post("/api/generate", json={"model": name, "keep_alive": 0})
                if r.status_code >= 400:  # embedding-only models do not support generate
                    await c.post("/api/embed", json={"model": name, "input": [], "keep_alive": 0})
        return [n for n in names if n]

    async def pull(self, model: str) -> AsyncIterator[dict[str, Any]]:
        """Stream pull progress events: {status, completed?, total?} or {error}."""
        async with (
            self._client(timeout=None) as c,
            c.stream("POST", "/api/pull", json={"model": model, "stream": True}) as r,
        ):
            if r.status_code >= 400:
                body = (await r.aread()).decode(errors="replace")
                raise OllamaError(_error_text(body) or f"HTTP {r.status_code}")
            async for line in r.aiter_lines():
                if line.strip():
                    yield json.loads(line)

    async def generate(
        self, model: str, prompt: str, options: dict[str, Any] | None = None, think: bool | None = False
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "options": options or {},
        }
        if think is not None:
            payload["think"] = think
        async with self._client(timeout=600.0) as c:
            r = await c.post("/api/generate", json=payload)
            if r.status_code == 400 and think is not None and "think" in r.text.lower():
                # Model does not support the thinking switch — retry without it.
                return await self.generate(model, prompt, options, think=None)
            if r.status_code >= 400:
                raise OllamaError(_error_text(r.text) or f"HTTP {r.status_code}")
            result: dict[str, Any] = r.json()
            return result

    async def chat(
        self,
        model: str,
        messages: list[dict[str, str]],
        options: dict[str, Any] | None = None,
        format: dict[str, Any] | str | None = None,  # noqa: A002 — Ollama's parameter name
        think: bool | None = False,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
            "options": options or {},
        }
        if format is not None:
            payload["format"] = format
        if think is not None:
            payload["think"] = think
        async with self._client(timeout=900.0) as c:
            r = await c.post("/api/chat", json=payload)
            if r.status_code == 400 and think is not None and "think" in r.text.lower():
                return await self.chat(model, messages, options, format, think=None)
            if r.status_code >= 400:
                raise OllamaError(_error_text(r.text) or f"HTTP {r.status_code}")
            result: dict[str, Any] = r.json()
            return result

    async def chat_stream(
        self,
        model: str,
        messages: list[dict[str, str]],
        options: dict[str, Any] | None = None,
        think: bool | None = False,
    ) -> AsyncIterator[str]:
        """Yield content chunks as they are generated."""
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": True,
            "options": options or {},
        }
        if think is not None:
            payload["think"] = think
        async with self._client(timeout=900.0) as c, c.stream("POST", "/api/chat", json=payload) as r:
            if r.status_code >= 400:
                body = (await r.aread()).decode(errors="replace")
                if r.status_code == 400 and think is not None and "think" in body.lower():
                    async for chunk in self.chat_stream(model, messages, options, think=None):
                        yield chunk
                    return
                raise OllamaError(_error_text(body) or f"HTTP {r.status_code}")
            async for line in r.aiter_lines():
                if not line.strip():
                    continue
                data = json.loads(line)
                if "error" in data:
                    raise OllamaError(str(data["error"]))
                content = (data.get("message") or {}).get("content") or ""
                if content:
                    yield content

    async def embed(self, model: str, texts: list[str]) -> list[list[float]]:
        async with self._client(timeout=300.0) as c:
            r = await c.post("/api/embed", json={"model": model, "input": texts})
            if r.status_code >= 400:
                raise OllamaError(_error_text(r.text) or f"HTTP {r.status_code}")
            embeddings: list[list[float]] = r.json().get("embeddings", [])
            return embeddings

    async def benchmark(self, model: str, num_ctx: int, embedding: bool = False) -> BenchmarkResult:
        start = time.perf_counter()
        if embedding:
            await self.embed(model, [BENCHMARK_PROMPT] * 8)
            total = time.perf_counter() - start
            return BenchmarkResult(model, None, 0.0, round(total, 2), await self._gpu_fraction(model), "")
        res = await self.generate(model, BENCHMARK_PROMPT, {"num_ctx": num_ctx, "num_predict": 160})
        total = time.perf_counter() - start
        eval_count = res.get("eval_count") or 0
        eval_ns = res.get("eval_duration") or 0
        tps = round(eval_count / (eval_ns / 1e9), 1) if eval_count and eval_ns else None
        return BenchmarkResult(
            model=model,
            tokens_per_s=tps,
            load_s=round((res.get("load_duration") or 0) / 1e9, 2),
            total_s=round(total, 2),
            gpu_fraction=await self._gpu_fraction(model),
            sample=str(res.get("response", "")).strip()[:600],
        )

    async def _gpu_fraction(self, model: str) -> float | None:
        try:
            for m in await self.running_models():
                if m.get("name") == model or m.get("model") == model or m.get("name") == f"{model}:latest":
                    size = m.get("size") or 0
                    return round((m.get("size_vram") or 0) / size, 2) if size else None
        except httpx.HTTPError:
            return None
        return None


def _error_text(body: str) -> str | None:
    try:
        err = json.loads(body).get("error")
        return str(err) if err else None
    except (json.JSONDecodeError, AttributeError):
        return body.strip()[:300] or None


def find_ollama_executable() -> str | None:
    found = shutil.which("ollama")
    if found:
        return found
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidate = Path(local) / "Programs" / "Ollama" / "ollama.exe"
        if candidate.exists():
            return str(candidate)
    return None


_started: subprocess.Popen[bytes] | None = None


def start_ollama_server() -> bool:
    """Start `ollama serve` in the background. Returns False when Ollama is not installed.

    The process is remembered so the desktop app can stop it on exit (only if we started it).
    """
    global _started
    exe = find_ollama_executable()
    if not exe:
        return False
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    _started = subprocess.Popen(  # noqa: S603
        [exe, "serve"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
        creationflags=flags,
        close_fds=True,
    )
    return True


def stop_started_ollama() -> None:
    """Stop Ollama (with its model runners) if this process started it."""
    global _started
    proc, _started = _started, None
    if proc is None or proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(  # noqa: S603
            ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
            capture_output=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            check=False,
        )
    else:
        proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
