"""Automatic analysis settings: optional daily schedule (off by default) and a run time limit."""

from __future__ import annotations

from pydantic import BaseModel, Field
from sqlmodel import Session

from app.services.settings_store import get_value, set_value

SCHEDULE_KEY = "schedule"
LAST_SCHEDULED_KEY = "schedule_last_date"  # local date (YYYY-MM-DD) of the last scheduled start


class ScheduleSettings(BaseModel):
    enabled: bool = False
    time: str = Field(default="07:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    max_minutes: int = Field(default=0, ge=0, le=600)  # 0 = no limit; applies to every analysis run


def load_schedule(session: Session) -> ScheduleSettings:
    raw = get_value(session, SCHEDULE_KEY, {})
    try:
        return ScheduleSettings.model_validate(raw or {})
    except ValueError:
        return ScheduleSettings()


def save_schedule(session: Session, value: ScheduleSettings) -> None:
    set_value(session, SCHEDULE_KEY, value.model_dump())
