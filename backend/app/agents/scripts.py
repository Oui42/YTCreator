"""ScriptWriter: outline (JSON) → sections written one by one and streamed to the editor."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from app.agents.style import style_text
from app.core.events import bus
from app.core.jobs import JobContext
from app.db.models import (
    ChannelProfile,
    Idea,
    IdeaSource,
    Item,
    ItemAnalysis,
    OwnVideo,
    Script,
    ScriptVersion,
    utcnow,
)
from app.db.session import get_engine
from app.llm.profiles import Role
from app.llm.service import chat_json, render_prompt, role_model, stream_text, untrusted
from app.services.embeddings import embed_one, ensure, own_video_text

WORDS_PER_MINUTE = 140
TONES = {"casual": "luźny, przyjazny", "neutral": "rzeczowy, spokojny", "energetic": "energiczny, dynamiczny"}


class OutlineSection(BaseModel):
    title: str
    goal: str
    points: list[str] = Field(max_length=6)
    visuals: str
    seconds: int = Field(ge=10, le=1800)
    source_refs: list[int] = Field(default_factory=list, max_length=6)


class Outline(BaseModel):
    hook_options: list[str] = Field(min_length=1, max_length=4)
    sections: list[OutlineSection] = Field(min_length=3, max_length=9)
    thumbnail_ideas: list[str] = Field(max_length=4)
    title_options: list[str] = Field(max_length=6)
    description: str
    tags: list[str] = Field(max_length=15)


def default_options(profile: ChannelProfile) -> dict[str, Any]:
    return {
        "mode": "full",
        "minutes": min(profile.typical_length_min or 8, 30) if profile.typical_length_min else 8,
        "tone": "casual",
        "audience": profile.audience,
        "notes": "",
    }


def _emit(script_id: int, **data: Any) -> None:
    bus.publish({"type": "script", "script_id": script_id, **data})


def _materials(idea_id: int | None) -> list[dict[str, Any]]:
    if idea_id is None:
        return []
    with Session(get_engine()) as s:
        rows = s.exec(
            select(Item, ItemAnalysis)
            .join(IdeaSource, col(IdeaSource.item_id) == col(Item.id))
            .join(ItemAnalysis, col(ItemAnalysis.item_id) == col(Item.id), isouter=True)
            .where(IdeaSource.idea_id == idea_id)
        ).all()
    out = []
    for n, (item, an) in enumerate(rows, 1):
        text = (an.summary_pl if an else "") + "\n" + (item.raw_text or "")
        if an and an.key_points:
            text = "Najważniejsze: " + "; ".join(an.key_points) + "\n" + text
        out.append({"n": n, "title": item.title, "url": item.url, "text": untrusted(text, 1800)})
    return out


async def _related_own(profile_id: int, text: str) -> list[OwnVideo]:
    with Session(get_engine()) as s:
        own = list(s.exec(select(OwnVideo).where(OwnVideo.profile_id == profile_id)))
    if not own:
        return []
    vecs = await ensure("own_video", [(v.id, own_video_text(v)) for v in own if v.id is not None])
    q = await embed_one(text)
    scored = sorted(((float(vecs[v.id] @ q), v) for v in own if v.id in vecs), key=lambda x: -x[0])
    return [v for sim, v in scored[:3] if sim >= 0.55]


_PREAMBLE = re.compile(
    r"^\s*(ok|okej|oto|jasne|dobrze|poniżej|here)\b[^\n]{0,160}(tekst|sekcj|scenariusz)[^\n]*:\s*\n", re.I
)
_SCREEN_IN_CODE = re.compile(r"^`+\s*(>?\s*\[EKRAN\][^`]*?)\s*`+\s*$", re.M)
_SCREEN_LINE = re.compile(r"^\s*>?\s*\[EKRAN\]\s*(.*)$", re.M)


def clean_section(text: str) -> str:
    """Tidy small-model output: drop "here is the text" preambles, fix citations and screen notes."""
    t = _PREAMBLE.sub("", text.strip(), count=1).strip()
    if len(t) > 2 and t[0] in '"„“' and t.count(t[0]) % 2 == 1:
        t = t[1:].lstrip()
    t = re.sub(r"\[\{\s*(\d+)\s*\}\]", r"[\1]", t)
    t = _SCREEN_IN_CODE.sub(r"\1", t)
    t = _SCREEN_LINE.sub(lambda m: f"\n> [EKRAN] {m.group(1).strip()}\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def _section_words(seconds: int) -> int:
    return max(40, round(seconds / 60 * WORDS_PER_MINUTE))


async def write_script(ctx: JobContext, script_id: int) -> dict[str, Any]:
    with Session(get_engine(), expire_on_commit=False) as s:
        script = s.get(Script, script_id)
        assert script is not None
        profile = s.get(ChannelProfile, script.profile_id)
        idea = s.get(Idea, script.idea_id) if script.idea_id else None
        assert profile is not None
        opts = {**default_options(profile), **(script.options or {})}
        script.status = "generating"
        s.add(script)
        s.commit()
    title = idea.title if idea else script.title
    angle = idea.angle if idea else ""
    fmt = idea.format if idea else "Tutorial"
    minutes = int(opts["minutes"])
    tone = TONES.get(str(opts["tone"]), str(opts["tone"]))
    materials = _materials(script.idea_id)
    related = await _related_own(profile.id, f"{title}. {angle}")  # type: ignore[arg-type]

    try:
        ctx.progress(0.03, "Planuję strukturę filmu…", force=True)
        _emit(script_id, event="status", text="Planuję strukturę filmu…")
        prompt = render_prompt(
            "script_outline",
            channel_name=profile.name,
            niche=profile.niche,
            style_notes=style_text(profile),
            audience=opts.get("audience") or profile.audience,
            title=title,
            angle=angle,
            format=fmt,
            minutes=minutes,
            words=minutes * WORDS_PER_MINUTE,
            tone=tone,
            notes=opts.get("notes") or "",
            related_own=[{"title": v.title, "youtube_id": v.youtube_id} for v in related],
            materials=materials,
        )
        async with ctx.llm():
            ctx.check()
            outline, outline_model = await chat_json(
                Role.MAIN, prompt, Outline, temperature=0.5, max_tokens=4096
            )

        header = _header(title, fmt, minutes, opts, outline, materials)
        body_parts: list[str] = []
        _emit(script_id, event="reset", text=header)
        writer = role_model(Role.WRITER).model
        total = len(outline.sections)
        for i, section in enumerate(outline.sections, 1):
            ctx.progress(
                0.1 + 0.85 * (i - 1) / total, f"Piszę sekcję {i}/{total}: {section.title}", force=True
            )
            heading = f"\n## {i}. {section.title} _(~{_fmt_time(section.seconds)})_\n\n"
            _emit(script_id, event="chunk", text=heading)
            sec_materials = [m for m in materials if m["n"] in section.source_refs] or (
                materials[:2] if i > 1 else []
            )
            sp = render_prompt(
                "script_section",
                channel_name=profile.name,
                niche=profile.niche,
                style_notes=style_text(profile),
                audience=opts.get("audience") or profile.audience,
                tone=tone,
                title=title,
                outline=[s.model_dump() for s in outline.sections],
                index=i,
                section=section.model_dump(),
                hook=outline.hook_options[0],
                words=_section_words(section.seconds),
                materials=sec_materials,
                mode=opts["mode"],
            )
            text = ""
            async with ctx.llm():
                async for chunk in stream_text(Role.WRITER, sp, temperature=0.7):
                    ctx.check()
                    text += chunk
                    _emit(script_id, event="chunk", text=chunk)
            body_parts.append(heading + clean_section(text) + "\n")
        footer = _footer(outline, materials, related)
        _emit(script_id, event="chunk", text=footer)
        content = header + "".join(body_parts) + footer
    except BaseException:
        with Session(get_engine()) as s:
            script = s.get(Script, script_id)
            if script:
                script.status = "draft"
                s.add(script)
                s.commit()
        _emit(script_id, event="error")
        raise

    with Session(get_engine()) as s:
        script = s.get(Script, script_id)
        assert script is not None
        number = script.current_version + 1
        s.add(
            ScriptVersion(
                script_id=script_id,
                number=number,
                content_md=content,
                author="ai",
                model=f"{outline_model} + {writer}",
                note="Wygenerowano" if number == 1 else "Wygenerowano ponownie",
            )
        )
        script.current_version = number
        script.draft_md = content
        script.status = "draft"
        script.updated_at = utcnow()
        s.add(script)
        if idea:
            db_idea = s.get(Idea, idea.id)
            if db_idea:
                db_idea.status = "scripted"
                s.add(db_idea)
        s.commit()
    _emit(script_id, event="done", version=number)
    return {"script_id": script_id, "version": number}


def _fmt_time(seconds: int) -> str:
    m, s = divmod(int(seconds), 60)
    return f"{m}:{s:02d}" if m else f"{s} s"


def _header(
    title: str, fmt: str, minutes: int, opts: dict[str, Any], o: Outline, materials: list[dict[str, Any]]
) -> str:
    mode = "pełny tekst" if opts["mode"] == "full" else "szczegółowy konspekt"
    lines = [
        f"# {title}",
        "",
        f"> **Format:** {fmt} · **Długość:** ~{minutes} min · **Forma:** {mode}",
        "",
        "## Propozycje tytułu",
        *[f"- {t}" for t in o.title_options],
        "",
        "## Pomysły na miniaturę",
        *[f"- {t}" for t in o.thumbnail_ideas],
        "",
        "## Haczyk — warianty",
        *[f"{i}. {h}" for i, h in enumerate(o.hook_options, 1)],
        "",
        "---",
    ]
    return "\n".join(lines) + "\n"


def _footer(o: Outline, materials: list[dict[str, Any]], related: list[OwnVideo]) -> str:
    lines = ["", "---", "", "## Opis pod filmem", "", o.description, "", "**Tagi:** " + ", ".join(o.tags), ""]
    if related:
        lines += [
            "## Twoje powiązane filmy",
            *[f"- [{v.title}](https://youtu.be/{v.youtube_id})" for v in related],
            "",
        ]
    if materials:
        lines += ["## Źródła", *[f"{m['n']}. [{m['title']}]({m['url']})" for m in materials], ""]
    lines += ["> Fragmenty oznaczone „[do sprawdzenia]” sprawdź przed nagraniem."]
    return "\n".join(lines) + "\n"
