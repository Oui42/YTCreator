# YTCreator — instrukcje dla Claude

Lokalna aplikacja wspierająca twórców YouTube: zbiera nowości, trendy i zagraniczne filmy z tematyki kanału,
proponuje tematy filmów i na żądanie generuje edytowalne scenariusze w Markdown. Całe AI działa **lokalnie**
(Ollama), dopasowane do sprzętu użytkownika.

**Aplikacja jest dla każdego twórcy.** Twórca podaje link do swojego kanału, a aplikacja sama
dopasowuje się do niego: tematykę, słowa kluczowe, języki, ulubione formaty i styl wyprowadza z kanału
(do potwierdzenia/edycji), a źródła i kanały do obserwowania **znajduje sama**. Nic, co dotyczy konkretnego
twórcy, nie może być zaszyte w kodzie — wszystko należy do `channel_profile`.

Pierwszy użytkownik (profil testowy, ustalony 2026-12-13):
- kanał: `https://www.youtube.com/channel/UCCjHJiv0Y-da4taBwnFQksw` (polski, grafika komputerowa),
- tematyka: **Blender / 3D**, **Photoshop / 2D**, **AI w grafice**,
- formaty: **tutoriale, newsy, porównania**; filmy zwykle **do 10 min** (domyślnie scenariusz ~8 min),
- widzowie: mieszanka poziomów,
- języki zagranicznych filmów: **angielski, niemiecki, hiszpański, japoński**,
- nie ma własnej listy źródeł → testuje automatyczne odkrywanie źródeł.

Ustawienia całej aplikacji (decyzje użytkownika): analiza **na przycisk** (harmonogram opcjonalny, domyślnie
wyłączony), YouTube **bez klucza API** na start, **osobny program okienkowy** (bez konsoli, ikona w zasobniku, okno wyboru przy zamykaniu), scenariusz z **przełącznikiem**
pełny tekst / szczegółowy konspekt.

## Dokumentacja (czytaj przed pracą nad daną częścią)

| Plik | Zawartość |
|---|---|
| [docs/01-wizja-i-wymagania.md](docs/01-wizja-i-wymagania.md) | Cel, użytkownik, wymagania funkcjonalne i niefunkcjonalne |
| [docs/02-architektura.md](docs/02-architektura.md) | Stack, struktura katalogów, model danych, przepływ zadań |
| [docs/03-agenci-ai.md](docs/03-agenci-ai.md) | Agenci, prompty, pipeline, profile sprzętowe i dobór modeli |
| [docs/04-zrodla-danych.md](docs/04-zrodla-danych.md) | YouTube, RSS, Reddit itd. — jak pobierać, limity, ryzyka |
| [docs/05-interfejs.md](docs/05-interfejs.md) | Ekrany, układ, zasady UX, edytor scenariuszy |
| [docs/06-roadmapa.md](docs/06-roadmapa.md) | Etapy (MVP → dalej), dziennik decyzji, otwarte pytania |

Gdy podejmiesz decyzję architektoniczną albo zmienisz założenie — dopisz ją do „Dziennika decyzji” w
`docs/06-roadmapa.md` i popraw dokument, którego dotyczy. Dokumentacja ma odpowiadać stanowi kodu.

## Zasady nadrzędne

1. **Lokalność i prywatność.** Żadnych chmurowych LLM. Sieć tylko do pobierania publicznych danych
   (YouTube, RSS, Reddit). Klucze API wyłącznie w `.env` / ustawieniach, nigdy w repo ani w logach.
2. **Sprzęt decyduje o modelach.** Nic nie zakłada konkretnego GPU. Wybór modelu, kontekstu i równoległości
   idzie przez profil sprzętowy (`docs/03-agenci-ai.md`). Zawsze musi istnieć ścieżka CPU-only.
3. **Jeden model w VRAM naraz.** Zadania LLM idą przez jedną kolejkę; agenci nie ładują modeli równolegle,
   chyba że profil wprost na to pozwala.
4. **Pipeline, nie „wolni” agenci.** Agenci to deterministyczne kroki z jasnym wejściem/wyjściem (JSON
   walidowany Pydantic). Żadnych nieograniczonych pętli narzędziowych — małe modele się w nich gubią.
5. **Każda propozycja tematu ma źródła.** Pomysł bez linków do materiałów, z których wynika, jest bezwartościowy
   i niesprawdzalny. Halucynowane fakty w scenariuszu oznaczamy, nie ukrywamy.
6. **UI przede wszystkim czytelne.** Interfejs po polsku, prosty, bez żargonu technicznego (patrz `05-interfejs.md`).
   Długie operacje zawsze pokazują postęp i dają się anulować.
7. **Wszystko per profil twórcy.** Źródła, materiały, pomysły, scenariusze, języki i formaty są przypisane
   do `channel_profile`; zapytania zawsze filtrują po aktywnym profilu. Wartości domyślne (np. lista
   języków, formatów) to sugestie, które twórca zmienia.
8. **Scenariusz należy do użytkownika.** Generowanie tylko na żądanie (przycisk). Edycje użytkownika nigdy nie są
   nadpisywane — każda regeneracja tworzy nową wersję.

## Konwencje kodu

- Backend: Python 3.12, FastAPI, SQLModel/SQLite, `httpx` (async), Pydantic v2. Formatowanie `ruff format`,
  lint `ruff check`, typy `mypy --strict` dla `app/core` i `app/agents`.
- Frontend: TypeScript + React + Vite, Tailwind, TanStack Query. Teksty UI w jednym pliku słownika (`pl.json`),
  żeby dało się dodać inne języki.
- Kod, nazwy i komentarze po angielsku; teksty dla użytkownika i dokumentacja po polsku.
- Prompty w osobnych plikach `backend/app/agents/prompts/*.md` (Jinja2), nie w stringach w kodzie.
- Testy: `pytest` (backend, z nagranymi odpowiedziami HTTP i atrapą LLM), `vitest` (frontend).
  Testy nie mogą wymagać działającego Ollamy ani sieci.

## Środowisko deweloperskie (maszyna użytkownika, stan na 2026-12-13)

- Windows 11, AMD Ryzen 7 9700X (8C/16T), 31 GB RAM, **NVIDIA RTX 5070 12 GB VRAM** (+ iGPU Radeon).
- Python 3.12.10, Node 26, Ollama 0.34.4 zainstalowany (usługa nie była uruchomiona).
- Profil sprzętowy tej maszyny: **„Średni GPU (12 GB)”**.
- Shell: PowerShell (domyślny) i Git Bash.

## Komendy

`uv` jest zainstalowany przez pip i **nie ma go w PATH** — wywołuj `python -m uv`. Na tej maszynie pobieranie
z PyPI wymaga `$env:UV_SYSTEM_CERTS="1"` (inspekcja TLS; `start.ps1` ustawia to sam).

```powershell
# instalacja/aktualizacja dla użytkownika: zależności, build frontendu, ikona, skrót „YTCreator” na pulpicie
.\scripts\install.ps1            # -StartMenu: także skrót w menu Start
# program okienkowy (to robi skrót): backend\.venv\Scripts\pythonw.exe -m app.desktop  (cwd: backend)
# tryb deweloperski w przeglądarce (backend --reload + Vite na http://localhost:5173 z proxy /api)
.\scripts\start.ps1 -Dev
# backend: testy, lint, typy
cd backend; python -m uv run pytest; python -m uv run ruff check app tests; python -m uv run ruff format app tests; python -m uv run mypy app
# frontend: typy + build, testy
cd frontend; npm run build; npm test
```

Program okienkowy (`backend/app/desktop/`): pywebview (WebView2) + pystray, backend uvicorn w wątku na 8765,
jedna instancja (drugie uruchomienie pokazuje okno przez `POST /api/desktop/show`), Ollama uruchamiana przy starcie
i zatrzymywana przy wyjściu **tylko jeśli to program ją uruchomił**, logi w `<data>/logs/app.log`.
Po zmianach we frontendzie program pokazuje stary build, dopóki nie zrobisz `npm run build` (albo `install.ps1`).
Program i podgląd/tryb dev zajmują ten sam port 8765 — nie uruchamiaj ich naraz.
Pliki `.ps1` muszą mieć UTF-8 **z BOM** (PowerShell 5.1 inaczej psuje polskie znaki).
Linki zewnętrzne (YouTube, artykuły) w etapie 1 muszą otwierać systemową przeglądarkę, a nie nawigować w oknie.

Podgląd w panelu przeglądarki: konfiguracja `ytcreator` w `.claude/launch.json` (serwuje zbudowany `frontend/dist`
— po zmianach we frontendzie najpierw `npm run build`). Zatrzymanie podglądu zabija też Ollamę uruchomioną
przyciskiem z aplikacji (drzewo procesów) — to artefakt podglądu, nie błąd.

Etap 1 (stan 2026-12-13): pipeline w `backend/app/agents/` (channel → discovery → collect → analyze → ideas,
scripts), API w `app/api/content.py`, zadania w tle `app/core/jobs.py` + SSE `/api/events`. Testy pipeline'u
(`tests/test_pipeline.py`) podmieniają YouTube, RSS i LLM atrapami. Python HTTPS korzysta z certyfikatów Windows
(`truststore` w `app/main.py`). Strojenie progów (dopasowanie źródeł, trafność, duplikaty) — stałe na górze
modułów agentów; zmiany odnotuj w dzienniku decyzji.

Etap 2 (w toku, 2026-12-13): wiele kanałów (`/api/profiles`, przełącznik w menu), ChannelAnalyst (`agents/style.py`),
utrzymanie źródeł i HN (`agents/maintenance.py`, `collectors/hn.py`), uczenie z odrzuceń (`services/feedback.py`),
asystent edytora (`agents/assist.py`, diff w `frontend/src/lib/diff.ts`). Reddit odłożony (brak dostępu bez klucza).

Etap 3 (w toku, 2026-12-13): TrendAnalyst (`agents/trends.py`, ekran `/trendy`), harmonogram (`core/scheduler.py`,
ustawienia `services/schedule.py`, domyślnie wyłączony) i limit czasu analizy (`JobContext.deadline`), opcjonalny
klucz YouTube API (`collectors/youtube_api.py`, licznik limitu w tabeli `setting`), kreator `/start`.

Etap 4 (w toku, 2026-12-13): eksport .docx/PDF (`services/export.py`, menu w edytorze) i prompter
(`components/Prompter.tsx`, `lib/prompter.ts`), opcjonalne rozpoznawanie mowy (`services/asr.py`, faster-whisper na
CPU; PyAV przypięty `<16`), aktualizacja yt-dlp (`services/updater.py`; testy ustawiają `YTC_BUILTIN_YTDLP=1`),
katalog wielu nisz + arXiv/GitHub, interfejs po angielsku (`i18n/en.json` — każdy nowy klucz dodawaj do obu
słowników, pilnuje tego `i18n.test.ts`). Spakowany program: `.\scripts\build.ps1` → `dist\YTCreator\YTCreator.exe`
i instalator `dist\YTCreator-<wersja>-setup.exe` (Inno Setup jest w `%LOCALAPPDATA%\Programs\Inno Setup 6`).

Etap 5 (w toku, 2026-12-13): tytuły (`agents/titles.py`) i miniatury (`agents/thumbnails.py`, render
`services/thumbs.py`, ekran `/scenariusze/:id/miniatury`), opcjonalny generator obrazów (`services/imagegen.py`
+ samodzielny `imagegen_worker.py` uruchamiany Pythonem dodatku z `<data>/runtime/imagegen`), styl montażu
(`agents/editing_style.py`, `services/media_analysis.py` — PyAV, bez ffmpeg), wstępny montaż → XML dla Premiere
(`agents/rough_cut.py`, `services/xmeml.py`, ekran `/montaz`), panel UXP `backend/app/premiere_panel/` (wydawany
jako .ccx przez `GET /api/premiere/panel`), aktualizacje programu z wydań GitHuba (`services/app_update.py`).
Testy: `tests/test_stage5*.py`, sztuczne nagrania z `tests/media_fixtures.py`. Nowe pliki danych dla spakowanego
programu dopisuj do `datas` w `packaging/ytcreator.spec`.

Etap 6 (w toku, 2026-12-13): rodzaje ujęć z filmów twórcy (`services/shot_types.py`, opcjonalna rola `Role.VISION`
= Gemma 3 z profilu, `editing_style.visual`), plan przebitek (`agents/broll.py`, prompt `broll_planner.md`,
`rough_cut.broll`, migracja 0007), grafiki (`services/graphics.py`), zrzuty stron przez Edge bez okna
(`services/screenshots.py`, DevTools przez `websockets`, czysty profil; strony z weryfikacją człowieka nie są
obchodzone), filmy ze źródeł jako kadr/wycinek zawsze z linkiem (`services/video_sources.py`, decyzja twórcy),
V2/V3 w XML (`xmeml.Overlay.layer`), sekcja „Przebitki” w karcie montażu. Testy:
`tests/test_stage6.py` (Edge i LLM podmienione). Wstępny montaż zapisuje słowa na osi po montażu (`result.words`).

Etap 7 (w toku, 2026-12-13): dodatek „Głos i avatar” — wspólny Python z PyTorch 2.9 cu128 w `<data>/runtime/ai`
(`services/ai_runtime.py`, składniki `voice`/`avatar` w `state.json`), workery `app/workers/*.py` (samodzielne, JSON
lines; w spec w `datas`, wyłączone z mypy). Zgoda i próbka głosu (`services/voice.py`: losowe zdanie z kodem,
faster-whisper „base”, enkoder mówcy Chatterboxa, próg 0,82), tekst do czytania (`services/speech_text.py`,
`num2words`), lektor → wstępny montaż (`agents/voiceover.py`, tabela `voiceover`, migracja 0008), avatar MuseTalk 1.5
bez mmcv/ffmpeg (`services/avatar.py`; twarz także z filmu kanału — `footage`/`clean_range`), mikrofon w oknie
programu (`desktop/permissions.py`), API `app/api/voice.py`, ekrany `/scenariusze/:id/lektor` i `/glos` (próba na wpisanym tekście, `voiceover.try_text`). Chatterbox z
przypiętego commita GitHuba (`--no-deps`). Zgody nie wolno „nagrywać” syntezą mowy — test robi twórca. Testy:
`tests/test_stage7.py` (workery i ASR podmienione).

Dane w trakcie developmentu: `./.data/` (ustawione w `backend/.env`, plik poza repo; wzór w `.env.example`).
Migracje: `backend/app/db/migrations/versions/` (alembic, uruchamiane automatycznie przy starcie).
