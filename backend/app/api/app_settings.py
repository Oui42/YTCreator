"""Application-level settings (desktop behaviour) and desktop shell control."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlmodel import Session

from app.db.session import get_session
from app.desktop import state
from app.services.settings_store import get_value, set_value

router = APIRouter(prefix="/api", tags=["app"])
SessionDep = Annotated[Session, Depends(get_session)]

CloseAction = Literal["ask", "tray", "quit"]


class AppSettings(BaseModel):
    close_action: CloseAction = "ask"


@router.get("/app/settings")
def read_settings(session: SessionDep) -> AppSettings:
    value = get_value(session, state.CLOSE_ACTION_KEY, "ask")
    return AppSettings(close_action=value if value in state.CLOSE_ACTIONS else "ask")


@router.put("/app/settings")
def update_settings(body: AppSettings, session: SessionDep) -> AppSettings:
    set_value(session, state.CLOSE_ACTION_KEY, body.close_action)
    return body


@router.post("/desktop/show")
def show_window() -> dict[str, bool]:
    """Used by a second launch of the app to bring the running window to front."""
    if state.shell is None:
        return {"shown": False}
    state.shell.show_window()
    return {"shown": True}
