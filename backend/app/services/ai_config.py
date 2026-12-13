"""Active hardware profile and effective model per role (profile defaults + user overrides)."""

from __future__ import annotations

from dataclasses import dataclass

from sqlmodel import Session

from app.core.hardware import detect_hardware
from app.llm.profiles import PROFILES_BY_ID, HardwareProfile, Role, recommend_profile
from app.services.settings_store import get_value, set_value

KEY_PROFILE = "ai.profile_id"  # None = follow recommendation
KEY_ROLE_MODELS = "ai.role_models"  # {role: tag} overrides
KEY_BENCHMARKS = "ai.benchmarks"  # {tag: BenchmarkResult dict}


@dataclass
class AiConfig:
    profile: HardwareProfile
    profile_is_auto: bool
    recommended_id: str
    recommended_reason: str
    role_models: dict[Role, str]
    overridden: set[Role]


def load_ai_config(session: Session) -> AiConfig:
    rec_id, reason = recommend_profile(detect_hardware())
    chosen = get_value(session, KEY_PROFILE)
    profile_id = chosen if chosen in PROFILES_BY_ID else rec_id
    profile = PROFILES_BY_ID[profile_id]

    overrides: dict[str, str] = get_value(session, KEY_ROLE_MODELS, {}) or {}
    role_models: dict[Role, str] = {}
    overridden: set[Role] = set()
    for role in Role:
        custom = overrides.get(role.value)
        if custom:
            role_models[role] = custom
            overridden.add(role)
        else:
            role_models[role] = profile.models[role]
    return AiConfig(profile, chosen not in PROFILES_BY_ID, rec_id, reason, role_models, overridden)


def save_ai_config(session: Session, profile_id: str | None, role_models: dict[str, str | None]) -> None:
    if profile_id is not None and profile_id not in PROFILES_BY_ID:
        raise ValueError(f"Nieznany profil: {profile_id}")
    set_value(session, KEY_PROFILE, profile_id)
    clean = {r: m.strip() for r, m in role_models.items() if m and m.strip() and r in Role._value2member_map_}
    set_value(session, KEY_ROLE_MODELS, clean)
