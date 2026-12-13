"""Hardware profiles and model recommendations per agent role.

Model tags are candidates that must be re-checked against the current Ollama library and tested for Polish
quality (docs/03-agenci-ai.md). Users can override the model of every role in settings.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Any

from app.core.hardware import HardwareInfo


class Role(StrEnum):
    FAST = "fast"
    MAIN = "main"
    WRITER = "writer"
    EMBED = "embed"
    VISION = "vision"  # looks at video frames (shot types); optional


OPTIONAL_ROLES: frozenset[Role] = frozenset({Role.VISION})  # the program works without them

ROLE_LABELS_PL: dict[Role, str] = {
    Role.FAST: "Szybkie zadania (streszczenia, tagi)",
    Role.MAIN: "Analiza i pomysły",
    Role.WRITER: "Pisanie scenariuszy",
    Role.EMBED: "Wyszukiwanie podobieństw",
    Role.VISION: "Rozpoznawanie obrazów (opcjonalne)",
}


@dataclass(frozen=True)
class ModelInfo:
    tag: str
    size_gb: float  # approximate download size (Q4)
    note_pl: str


MODEL_CATALOG: dict[str, ModelInfo] = {
    m.tag: m
    for m in [
        ModelInfo("qwen3:1.7b", 1.4, "Bardzo mały, do prostych zadań na CPU"),
        ModelInfo("qwen3:4b", 2.5, "Mały i szybki, dobry JSON"),
        ModelInfo("qwen3:8b", 5.2, "Średni, dobre rozumowanie"),
        ModelInfo("qwen3:14b", 9.3, "Duży, mocne rozumowanie"),
        ModelInfo("qwen3:30b-a3b", 19.0, "MoE — szybki jak na swój rozmiar"),
        ModelInfo("qwen3:32b", 20.0, "Bardzo duży, najlepsze rozumowanie"),
        ModelInfo("gemma3:4b", 3.3, "Mały, dobry w wielu językach"),
        ModelInfo("gemma3:12b", 8.1, "Dobra polszczyzna i styl"),
        ModelInfo("gemma3:27b", 17.0, "Bardzo dobra polszczyzna i styl"),
        ModelInfo("bge-m3", 1.2, "Wielojęzyczne embeddingi (PL, EN, DE, ES, JA)"),
    ]
}


@dataclass(frozen=True)
class HardwareProfile:
    id: str
    name_pl: str
    description_pl: str
    speed_pl: str
    quality_pl: str
    models: dict[Role, str]
    num_ctx: int
    llm_parallel: int
    max_transcripts_per_run: int

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["models"] = {role.value: tag for role, tag in self.models.items()}
        return data


PROFILES: list[HardwareProfile] = [
    HardwareProfile(
        id="cpu_min",
        name_pl="Minimalny (procesor)",
        description_pl="Bez karty graficznej. Małe modele, analiza trwa dłużej.",
        speed_pl="wolna",
        quality_pl="podstawowa",
        models={
            Role.FAST: "qwen3:1.7b",
            Role.MAIN: "qwen3:4b",
            Role.WRITER: "gemma3:4b",
            Role.EMBED: "bge-m3",
            Role.VISION: "gemma3:4b",
        },
        num_ctx=4096,
        llm_parallel=1,
        max_transcripts_per_run=5,
    ),
    HardwareProfile(
        id="basic",
        name_pl="Podstawowy",
        description_pl="Karta graficzna 6–8 GB albo procesor z 32 GB RAM.",
        speed_pl="średnia",
        quality_pl="dobra",
        models={
            Role.FAST: "qwen3:4b",
            Role.MAIN: "qwen3:8b",
            Role.WRITER: "qwen3:8b",
            Role.EMBED: "bge-m3",
            Role.VISION: "gemma3:4b",
        },
        num_ctx=8192,
        llm_parallel=1,
        max_transcripts_per_run=15,
    ),
    HardwareProfile(
        id="mid_gpu",
        name_pl="Średni GPU",
        description_pl="Karta graficzna 10–12 GB. Dobry balans szybkości i jakości.",
        speed_pl="dobra",
        quality_pl="wysoka",
        models={
            Role.FAST: "qwen3:4b",
            Role.MAIN: "qwen3:14b",
            Role.WRITER: "gemma3:12b",
            Role.EMBED: "bge-m3",
            Role.VISION: "gemma3:12b",
        },
        num_ctx=8192,
        llm_parallel=1,
        max_transcripts_per_run=30,
    ),
    HardwareProfile(
        id="strong_gpu",
        name_pl="Mocny GPU",
        description_pl="Karta graficzna 16–24 GB. Duże modele, dłuższy kontekst.",
        speed_pl="dobra",
        quality_pl="bardzo wysoka",
        models={
            Role.FAST: "qwen3:8b",
            Role.MAIN: "qwen3:30b-a3b",
            Role.WRITER: "gemma3:27b",
            Role.EMBED: "bge-m3",
            Role.VISION: "gemma3:27b",
        },
        num_ctx=16384,
        llm_parallel=2,
        max_transcripts_per_run=60,
    ),
    HardwareProfile(
        id="enthusiast",
        name_pl="Entuzjasta",
        description_pl="32 GB+ pamięci karty (lub Mac z dużą pamięcią). Największe modele.",
        speed_pl="bardzo dobra",
        quality_pl="najwyższa",
        models={
            Role.FAST: "qwen3:8b",
            Role.MAIN: "qwen3:32b",
            Role.WRITER: "gemma3:27b",
            Role.EMBED: "bge-m3",
            Role.VISION: "gemma3:27b",
        },
        num_ctx=32768,
        llm_parallel=2,
        max_transcripts_per_run=100,
    ),
]

PROFILES_BY_ID: dict[str, HardwareProfile] = {p.id: p for p in PROFILES}


def recommend_profile(hw: HardwareInfo) -> tuple[str, str]:
    """Return (profile_id, reason in Polish) for detected hardware."""
    gpu = hw.best_gpu
    if hw.apple_silicon:
        usable = max(hw.ram_gb * 0.75 - 4, 0)  # leave room for macOS and apps
        reason = f"Mac z pamięcią współdzieloną {hw.ram_gb:.0f} GB (ok. {usable:.0f} GB dla modeli)"
        return _by_vram(usable), reason
    if gpu and gpu.vram_mb:
        vram_gb = gpu.vram_mb / 1024
        return _by_vram(vram_gb), f"{gpu.name} z {vram_gb:.0f} GB pamięci"
    if gpu:
        return "basic", f"{gpu.name} (nie udało się odczytać ilości pamięci — wybierz profil ręcznie)"
    if hw.ram_gb >= 28:
        return "basic", f"Brak karty graficznej, ale {hw.ram_gb:.0f} GB RAM — modele 7–9B na procesorze"
    return "cpu_min", f"Brak karty graficznej, {hw.ram_gb:.0f} GB RAM"


def _by_vram(vram_gb: float) -> str:
    if vram_gb >= 30:
        return "enthusiast"
    if vram_gb >= 15:
        return "strong_gpu"
    if vram_gb >= 10:
        return "mid_gpu"
    if vram_gb >= 5.5:
        return "basic"
    return "cpu_min"


def normalize_tag(tag: str) -> str:
    return tag if ":" in tag else f"{tag}:latest"
