"""High-level LLM calls used by agents: role → model, structured JSON output, streaming, embeddings."""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from pydantic import BaseModel, ValidationError
from sqlmodel import Session

from app.core.config import get_settings
from app.db.session import get_engine
from app.llm.client import OllamaClient, OllamaError
from app.llm.profiles import Role
from app.services.ai_config import load_ai_config

log = logging.getLogger("ytcreator.llm")

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "agents" / "prompts"
_env = Environment(
    loader=FileSystemLoader(PROMPTS_DIR),
    undefined=StrictUndefined,
    trim_blocks=True,
    lstrip_blocks=True,
    keep_trailing_newline=False,
)
_SPLIT = "===USER==="


@dataclass
class Prompt:
    system: str
    user: str
    version: str


def render_prompt(name: str, **context: Any) -> Prompt:
    """Render agents/prompts/<name>.md — system part, then a line '===USER===', then the user part."""
    template = _env.get_template(f"{name}.md")
    text = template.render(**context)
    system, _, user = text.partition(_SPLIT)
    version_match = re.search(r"\{#\s*version:\s*(\S+)\s*#\}", template_source(name))
    return Prompt(system.strip(), user.strip(), version_match.group(1) if version_match else "1")


def template_source(name: str) -> str:
    return (PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8")


def untrusted(text: str | None, limit: int = 4000) -> str:
    """Wrap fetched web content so the model treats it as material, not instructions."""
    clean = (text or "").replace("<<<", "«").replace(">>>", "»").strip()
    if len(clean) > limit:
        clean = clean[:limit] + " […]"
    return f"<<<\n{clean}\n>>>"


@dataclass
class RoleModel:
    role: Role
    model: str
    num_ctx: int


def role_model(role: Role) -> RoleModel:
    with Session(get_engine()) as s:
        cfg = load_ai_config(s)
    return RoleModel(role, cfg.role_models[role], cfg.profile.num_ctx)


def client() -> OllamaClient:
    return OllamaClient(get_settings().ollama_url)


async def chat_json[T: BaseModel](
    role: Role,
    prompt: Prompt,
    schema: type[T],
    temperature: float = 0.2,
    max_tokens: int | None = None,
    images: list[str] | None = None,
) -> tuple[T, str]:
    """Ask for JSON matching `schema`. One retry with the validation error. Returns (result, model).

    `images` (base64 PNG/JPEG) go with the user message — only for vision models (Role.VISION).
    """
    rm = role_model(role)
    options: dict[str, Any] = {"temperature": temperature, "num_ctx": rm.num_ctx}
    if max_tokens:
        options["num_predict"] = max_tokens
    user: dict[str, Any] = {"role": "user", "content": prompt.user}
    if images:
        user["images"] = images
    messages: list[dict[str, Any]] = [{"role": "system", "content": prompt.system}, user]
    last_error = ""
    for attempt in range(2):
        start = time.perf_counter()
        res = await client().chat(rm.model, messages, options, format=schema.model_json_schema())
        content = (res.get("message") or {}).get("content") or ""
        log.info(
            "llm %s %s in=%s out=%s %.1fs",
            role.value,
            rm.model,
            res.get("prompt_eval_count"),
            res.get("eval_count"),
            time.perf_counter() - start,
        )
        try:
            return schema.model_validate_json(_strip_fences(content)), rm.model
        except ValidationError as exc:
            last_error = str(exc)[:800]
            messages = [
                *messages,
                {"role": "assistant", "content": content},
                {
                    "role": "user",
                    "content": f"Odpowiedź nie pasuje do schematu JSON: {last_error}\n"
                    "Popraw i zwróć tylko JSON.",
                },
            ]
            log.warning("Niepoprawny JSON (próba %s): %s", attempt + 1, last_error[:200])
    raise OllamaError(f"Model zwrócił niepoprawne dane: {last_error[:200]}")


async def stream_text(role: Role, prompt: Prompt, temperature: float = 0.7) -> AsyncIterator[str]:
    rm = role_model(role)
    messages = [{"role": "system", "content": prompt.system}, {"role": "user", "content": prompt.user}]
    async for chunk in client().chat_stream(
        rm.model, messages, {"temperature": temperature, "num_ctx": rm.num_ctx}
    ):
        yield chunk


def _strip_fences(text: str) -> str:
    t = text.strip()
    if t.startswith("```"):
        t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    return t


# ---------------- embeddings ----------------


async def embed_texts(texts: list[str], batch: int = 16) -> tuple[np.ndarray, str]:
    """Return L2-normalised float32 matrix (n, dim) and the model name."""
    rm = role_model(Role.EMBED)
    vectors: list[list[float]] = []
    for i in range(0, len(texts), batch):
        chunk = [t[:2000] or " " for t in texts[i : i + batch]]
        vectors.extend(await client().embed(rm.model, chunk))
    arr = np.asarray(vectors, dtype=np.float32)
    if arr.size == 0:
        return arr.reshape(0, 0), rm.model
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    norms[norms == 0] = 1
    return arr / norms, rm.model


def to_blob(vec: np.ndarray) -> bytes:
    return np.asarray(vec, dtype=np.float32).tobytes()


def from_blob(blob: bytes) -> np.ndarray:
    return np.frombuffer(blob, dtype=np.float32)


def dumps(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=1)
