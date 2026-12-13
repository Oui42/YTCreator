import json

import httpx
import pytest

from app.llm.client import OllamaClient, OllamaError


def make_client(handler) -> OllamaClient:  # type: ignore[no-untyped-def]
    return OllamaClient("http://ollama.test", transport=httpx.MockTransport(handler))


async def test_version_none_when_unreachable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    assert await make_client(handler).version() is None


async def test_pull_streams_progress() -> None:
    lines = [{"status": "pulling manifest"}, {"status": "downloading", "completed": 5, "total": 10}]

    def handler(request: httpx.Request) -> httpx.Response:
        assert json.loads(request.content)["model"] == "qwen3:4b"
        return httpx.Response(200, content="\n".join(json.dumps(x) for x in lines) + "\n")

    events = [ev async for ev in make_client(handler).pull("qwen3:4b")]
    assert events == lines


async def test_pull_error_raises() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": "model not found"})

    with pytest.raises(OllamaError, match="model not found"):
        _ = [ev async for ev in make_client(handler).pull("nope")]


async def test_generate_retries_without_think() -> None:
    payloads: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        payloads.append(body)
        if "think" in body:
            return httpx.Response(400, json={"error": '"gemma3" does not support thinking'})
        return httpx.Response(200, json={"response": "ok"})

    res = await make_client(handler).generate("gemma3:12b", "hi")
    assert res["response"] == "ok"
    assert "think" in payloads[0] and "think" not in payloads[1]


async def test_benchmark_computes_tokens_per_second() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/generate":
            return httpx.Response(
                200,
                json={
                    "response": "Tekst",
                    "eval_count": 100,
                    "eval_duration": 2_000_000_000,
                    "load_duration": 0,
                },
            )
        return httpx.Response(200, json={"models": [{"name": "qwen3:4b", "size": 100, "size_vram": 100}]})

    res = await make_client(handler).benchmark("qwen3:4b", num_ctx=2048)
    assert res.tokens_per_s == 50.0
    assert res.gpu_fraction == 1.0
