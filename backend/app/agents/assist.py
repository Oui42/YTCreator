"""Editor actions: rewrite a selected fragment of a script on request (streamed; the creator decides)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Literal

from app.agents.scripts import clean_section
from app.agents.style import style_text
from app.core.jobs import PRIORITY_INTERACTIVE, llm_gate
from app.db.models import ChannelProfile, Script
from app.llm.profiles import Role
from app.llm.service import render_prompt, stream_text

Action = Literal["improve", "shorten", "expand", "simplify", "style", "section", "custom"]

CONTEXT_CHARS = 1500
MAX_SELECTION = 12_000

TASKS: dict[str, str] = {
    "improve": "Popraw fragment: płynniej, konkretniej, bez powtórzeń. Długość podobna do oryginału.",
    "shorten": "Skróć fragment mniej więcej o połowę, zostawiając najważniejsze informacje.",
    "expand": "Rozwiń fragment: dodaj wyjaśnienie, przykład albo przejście, "
    "ale bez nowych faktów spoza kontekstu.",
    "simplify": "Przepisz fragment prostszym językiem, zrozumiałym dla początkujących. "
    "Wyjaśnij trudne pojęcia.",
    "style": "Przepisz fragment tak, żeby brzmiał jak twórca — według opisu jego stylu.",
    "section": "Napisz tę sekcję scenariusza od nowa, w innym ujęciu, zachowując jej tytuł, cel i długość.",
}


def task_for(action: str, instruction: str) -> str:
    if action == "custom":
        return instruction.strip() or TASKS["improve"]
    task = TASKS[action]
    return f"{task} Dodatkowo: {instruction.strip()}" if instruction.strip() else task


async def rewrite(
    profile: ChannelProfile,
    script: Script,
    action: str,
    selection: str,
    before: str = "",
    after: str = "",
    instruction: str = "",
) -> AsyncIterator[str]:
    prompt = render_prompt(
        "editor_assist",
        channel_name=profile.name,
        niche=profile.niche,
        title=script.title,
        style=style_text(profile),
        before=before[-CONTEXT_CHARS:],
        selection=selection[:MAX_SELECTION],
        after=after[:CONTEXT_CHARS],
        task=task_for(action, instruction),
    )
    async with llm_gate.slot(PRIORITY_INTERACTIVE):
        async for chunk in stream_text(Role.WRITER, prompt, temperature=0.6):
            yield chunk


def finish(text: str, selection: str) -> str:
    """Final tidy-up; keeps the fragment's leading heading if the model dropped it."""
    out = clean_section(text)
    first = selection.lstrip().split("\n", 1)[0]
    if first.startswith("#") and not out.lstrip().startswith("#"):
        out = f"{first}\n\n{out}"
    return out
