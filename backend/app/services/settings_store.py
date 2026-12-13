"""JSON values in the `setting` table."""

from __future__ import annotations

import json
from typing import Any

from sqlmodel import Session

from app.db.models import Setting, utcnow


def get_value(session: Session, key: str, default: Any = None) -> Any:
    row = session.get(Setting, key)
    if row is None:
        return default
    return json.loads(row.value)


def set_value(session: Session, key: str, value: Any) -> None:
    row = session.get(Setting, key)
    payload = json.dumps(value, ensure_ascii=False)
    if row is None:
        session.add(Setting(key=key, value=payload))
    else:
        row.value = payload
        row.updated_at = utcnow()
        session.add(row)
    session.commit()
