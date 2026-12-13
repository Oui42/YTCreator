# 02 — Architektura

## Decyzja: program okienkowy z interfejsem webowym (backend Python + frontend React w oknie WebView2)

```
┌──────────── Okno programu (pywebview → WebView2) · ikona w zasobniku (pystray) ─────┐
│  React + TS + Vite  ·  Tailwind  ·  TanStack Query  ·  edytor Markdown (CodeMirror) │
└───────────────▲───────────────────────────────▲────────────────────────────────────┘
                │ REST (JSON)                   │ SSE (postęp zadań, strumień tekstu LLM)
┌───────────────┴───────────────────────────────┴────────────────────────────────────┐
│ FastAPI (127.0.0.1:8765)                                                           │
│  api/  ── routery: channel, sources, items, videos, trends, ideas, scripts, jobs,  │
│           settings, system                                                         │
│  core/ ── konfiguracja, profil sprzętowy, kolejka zadań, harmonogram, zdarzenia    │
│  collectors/ ── youtube, rss, reddit, hackernews, (trends)                         │
│  agents/ ── pipeline + agenci + prompty                                            │
│  llm/ ── klient Ollama, embeddingi, kontrola kontekstu, structured output           │
│  db/ ── SQLModel + SQLite (wektory jako BLOB float32, podobieństwo w numpy)         │
└───────────────┬───────────────────────────────┬────────────────────────────────────┘
                │ HTTP localhost:11434          │ HTTPS (dane publiczne)
          ┌─────┴─────┐                ┌────────┴──────────────────────────┐
          │  Ollama   │                │ YouTube API / yt-dlp, RSS, Reddit │
          └───────────┘                └───────────────────────────────────┘
```

**Dlaczego tak:**
- Python ma najlepszy ekosystem do AI/scrapingu (yt-dlp, feedparser, youtube-transcript-api, faster-whisper).
- UI w przeglądarce = najprostszy sposób na ładny, czytelny interfejs i dobry edytor Markdown.
- Ollama: prosta instalacja na Windows, obsługa GPU NVIDIA/AMD/CPU, zarządzanie modelami, structured output
  (`format` = JSON Schema), `keep_alive` do kontroli VRAM. Warstwa `llm/` ma być abstrakcją — żeby dało się
  później dodać llama.cpp server / LM Studio (API zgodne z OpenAI).
- **Program okienkowy** (`app/desktop`): pywebview otwiera natywne okno z silnikiem WebView2 (Edge, wbudowany
  w Windows 11), backend działa w tym samym procesie w wątku. Uruchamiany przez `pythonw` ze skrótu — bez konsoli.
  Zamknięcie okna: okno wyboru „Minimalizuj do zasobnika / Zamknij program / Anuluj” z opcją zapamiętania
  (ustawienie `app.close_action`: ask | tray | quit, zmieniane też w Ustawienia → Aplikacja). Wyjście zatrzymuje
  serwer, ikonę w zasobniku i Ollamę (jeśli to program ją uruchomił) i kończy proces.
- Później: pakowanie do jednego `.exe`/instalatora (PyInstaller + Inno Setup), żeby nie wymagać Pythona i Node.

Odrzucone: Tauri (wymaga Rusta i osobnego procesu backendu do pilnowania), Electron (ciężki), czysty desktop Qt (gorszy edytor/UX, wolniejszy rozwój), LangChain/CrewAI
(zbędna warstwa, trudniej kontrolować małe modele — piszemy cienki własny pipeline).

## Struktura repozytorium (stan po etapie 1)

```
YTCreator/
├─ CLAUDE.md
├─ docs/
├─ backend/
│  ├─ pyproject.toml            # uv
│  ├─ app/
│  │  ├─ main.py                # FastAPI app, routery, migracje + odzyskanie przerwanych zadań, truststore
│  │  ├─ api/                   # routery HTTP: system (AI/sprzęt), app_settings, content (etap 1)
│  │  ├─ services/              # settings_store, ai_config, profiles (aktywny profil), embeddings (cache wektorów),
│  │  │                         # export (.docx/PDF), asr (faster-whisper), updater (aktualizacja yt-dlp)
│  │  ├─ core/
│  │  │  ├─ config.py           # ustawienia (pydantic-settings, .env)
│  │  │  ├─ hardware.py         # wykrywanie sprzętu
│  │  │  ├─ jobs.py             # zadania w tle (trwałe w bazie), postęp, anulowanie, PriorityGate dla LLM
│  │  │  └─ events.py           # szyna zdarzeń SSE
│  │  ├─ collectors/
│  │  │  ├─ youtube.py          # yt-dlp (kanał, lista filmów, wyszukiwanie, szczegóły), RSS kanału, transkrypcje
│  │  │  ├─ web.py              # RSS/Atom, autodetekcja kanału RSS, tekst artykułu (trafilatura)
│  │  │  └─ catalog.py          # startowy katalog stron niszy (tylko kandydaci do oceny)
│  │  ├─ agents/                # kroki pipeline'u: channel (ProfileBuilder), discovery (SourceScout),
│  │  │  │                      # collect, analyze (prefiltr, NewsScout, VideoScout), ideas (Ideator),
│  │  │  │                      # scripts (ScriptWriter), run (cały przebieg „Odśwież analizę”)
│  │  │  └─ prompts/*.md        # szablony Jinja2: część systemowa, linia ===USER===, część użytkownika
│  │  ├─ llm/
│  │  │  ├─ client.py           # Ollama (generate, chat, chat_stream, embed, pull, benchmark)
│  │  │  ├─ service.py          # rola → model, chat_json (schemat + 1 poprawka), stream_text, embed_texts
│  │  │  └─ profiles.py         # profile sprzętowe i katalog modeli
│  │  ├─ desktop/               # program okienkowy (pywebview + zasobnik)
│  │  └─ db/
│  │     ├─ models.py           # SQLModel
│  │     ├─ session.py
│  │     └─ migrations/         # alembic
│  └─ tests/                    # atrapa LLM i YouTube — bez sieci i Ollamy
├─ frontend/
│  ├─ package.json
│  └─ src/
│     ├─ pages/                 # Dashboard, Ideas, Scripts, ScriptEditor, Materials (Nowości/Filmy), Channel, settings/*
│     ├─ components/            # Layout, JobBar, ScriptOptionsDialog, ui.tsx (Modal, Badge, ChipsInput…)
│     ├─ lib/                   # api.ts (klient), events.ts (SSE + klucze zapytań), queries.ts, format.ts, theme.ts
│     └─ i18n/pl.json, en.json   # słowniki UI (test pilnuje tych samych kluczy i {zmiennych})
├─ packaging/                   # ytcreator.spec (PyInstaller), ytcreator.iss (Inno Setup), launcher.py
└─ scripts/
   ├─ install.ps1               # zależności, build frontendu, ikona, skrót na pulpicie (program bez konsoli)
   ├─ build.ps1                 # spakowany program dist\YTCreator\YTCreator.exe + instalator (jeśli jest Inno Setup)
   └─ start.ps1                 # tryb deweloperski w przeglądarce (-Dev: Vite + --reload)
```

Dane użytkownika: `%LOCALAPPDATA%\YTCreator\` → `ytcreator.db`, `cache/` (transkrypcje, miniatury), `logs/`,
`exports/`. Ścieżka konfigurowalna (`YTC_DATA_DIR`). Uwaga: w środowisku deweloperskim Claude może używać
`./.data/` w repo (w `.gitignore`).

## Model danych (SQLite)

```
channel_profile   id, name, youtube_channel_id, channel_url, language, niche, subtopics[json],
                  keywords[json], search_languages[json], formats[json: {name, weight}],
                  typical_length_min, audience, style_notes, style_guide[json: tone, address, opening,
                  closing, phrases, pacing, explaining, avoid], style_analyzed_at, editing_style[json: avg_shot_s,
                  cuts_per_min, hook_cuts_per_min, pause_median_s, pause_p75_s, speech_share, rough_cut{...},
                  visual{shares, median_len_s, head_run_s, broll_len_s, broll_run_s, pip_share, …} (etap 6),
                  videos[... shots[{start, end, kind, pip, note}]]], voice[json: pending{text, code},
                  consent{text, heard, text_score, verified_at, path, embedding}, reference{path, source,
                  similarity, seconds}, lexicon, settings] (etap 7), profile_origin(auto|manual),
                  status(draft|active), last_discovery_at, last_run_at, created_at
source            id, profile_id, type(rss|reddit|hn|yt_search|yt_channel|trends), name, config[json],
                  language, enabled, origin(discovered|catalog|user), status(active|proposed|blocked|stale),
                  score, score_reason, last_fetched_at, last_error, fetch_interval_min
item              id, source_id, kind(article|post|video), external_id, url, title, author,
                  published_at, fetched_at, raw_text, lang, content_hash, cluster_id?, status
                  (new|filtered|duplicate|analyzed|error)
video_meta        item_id, channel_id, channel_title, duration_s, views, likes, comments,
                  thumbnail_url, outlier_score, transcript_status, transcript_path
item_analysis     item_id, summary_pl, tags[json], relevance(0-100), key_points[json],
                  model, prompt_version, created_at
embedding         kind(item|own_video|idea), ref_id, model, dim, vector[BLOB float32, znormalizowany]
trend             id, profile_id, run_id, label, description, why_now, direction(new|up|flat|down), score,
                  item_count, recent_count, previous_avg, sources_count, series[json: materiały/dzień, 28 dni],
                  first_seen, updated_at      # przeliczane od nowa w każdym przebiegu (patrz niżej)
trend_item        trend_id, item_id
own_video         id, profile_id, youtube_id, title, description, published_at, views, likes,
                  duration_s, format, transcript, summary, topics[json]   # summary/topics: ChannelAnalyst
idea              id, profile_id, run_id, title, angle, audience, format, effort(S|M|L),
                  rationale, scores[json: fit, trend, novelty, format, learned, total],
                  similar_own[json], status(new|saved|rejected|scripted), reject_reason(done|off|boring|hard|tekst),
                  origin(ai|user), created_at
idea_source       idea_id, item_id      # pomysły z trendu = pomysły, których źródła należą do trendu
script            id, idea_id?, title, current_version_id, options[json], extras[json: titles, titles_at],
                  created_at, updated_at
thumbnail         id, profile_id, script_id, batch, n, concept[json], background[json: kind, path, time_s],
                  image_path, created_at          # PNG 1920×1080 w <dane>/thumbnails
rough_cut         id, profile_id, script_id?, source_path, status(processing|done|failed), settings[json],
                  media[json], result[json: clips, retakes, shots, words(na osi po montażu), stats],
                  broll[json: status, dir, rhythm, items[{n, t0, t1, kind, text, source, highlight, graphic,
                  recording, file, status(ready|todo), note}], stats, folder] (etap 6), xml_path, created_at
voiceover         id, profile_id, script_id, status(processing|done|failed), settings[json: exaggeration,
                  cfg_weight, temperature, pause_s, script_version], chunks[json: {n, text, spoken, section,
                  pause_after}], result[json: duration, timings, words, srt_path, chars], audio_path,
                  avatar[json: status(processing|preview|done|failed), source, source_name, youtube_id?, start_s,
                  end_s, path, media, preview_path, error], rough_cut_id?, error, created_at        # etap 7, migracja 0008
script_version    id, script_id, number, content_md, author(ai|user), model, note, created_at
run               id, profile_id, started_at, finished_at, status, stats[json], hardware_profile
job               id, profile_id?, type, ref_id?(np. script_id), title, status(queued|running|done|failed|cancelled), progress(0-1),
                  message, error, result[json], created_at, started_at, finished_at
setting           key, value[json]   # m.in. schedule, schedule_last_date, youtube_api {key, daily_limit},
                                     # youtube_api_quota {day, used}, app.active_profile_id
```

Zasady:
- `content_hash` (znormalizowany tytuł + URL kanoniczny) do deduplikacji; bliskie duplikaty przez podobieństwo
  embeddingów (> ~0.9) łączymy w ten sam klaster.
- Wyniki LLM zapisują `model` i `prompt_version` — pozwala to ponowić analizę po zmianie promptu/modelu.
- Scenariusze nigdy nie są nadpisywane: edycja użytkownika = autozapis do wersji roboczej; „Zapisz wersję”
  lub regeneracja tworzy nowy `script_version`.

## Kolejka zadań i współbieżność

- Własna, prosta kolejka w procesie (asyncio) z trwałym stanem w tabeli `job` (bez Celery/Redis).
- **Dwie pule:**
  - `io` — pobieranie danych (współbieżność np. 4–8, limit per domena),
  - `llm` — wywołania modeli; współbieżność = `profile.llm_parallel` (zwykle 1).
- Zadania LLM grupowane wg modelu, żeby uniknąć przeładowań VRAM (najpierw wszystkie streszczenia modelem
  „szybkim”, potem analiza modelem „głównym”).
- Priorytety: interaktywne (generowanie scenariusza, akcje w edytorze) > przebieg w tle. Interaktywne zadanie
  może wywłaszczyć kolejkę przebiegu między krokami.
- Anulowanie: flaga sprawdzana między krokami + przerwanie strumienia HTTP do Ollamy.
- Postęp i strumienie tekstu: Server-Sent Events `/api/events` i `/api/scripts/{id}/stream`.

## API (stan w etapie 2)

```
GET  /api/system/health | hardware | ai        PUT /api/system/ai
POST /api/system/ollama/start   POST /api/system/models/pull (SSE)   POST /api/system/benchmark
GET/PUT /api/app/settings       POST /api/desktop/show
GET/PUT /api/schedule {enabled, time "HH:MM", max_minutes} → + next_run, queued
GET/PUT /api/youtube-api {key?: null=bez zmian | ""=usuń, daily_limit} → {has_key, key_hint, from_env,
        daily_limit, used_today} — klucz sprawdzany przed zapisem, nigdy nie wraca do frontendu
GET  /api/events                                 SSE: {type: job, job} | {type: script, script_id, event, text}
GET  /api/jobs                  POST /api/jobs/{id}/cancel
GET  /api/profiles   POST /api/profiles/{id}/activate   DELETE /api/profiles/{id} (kasuje dane kanału)
GET  /api/profile               PUT /api/profile          POST /api/profile/analyze {url} → zadanie
POST /api/profile/style → zadanie (ChannelAnalyst)
GET  /api/sources               POST /api/sources {url}   PATCH /api/sources/{id} {status}
POST /api/sources/discover → zadanie
POST /api/runs → zadanie „Odśwież analizę” (odkrywanie, gdy brak źródeł lub > 7 dni → zbieranie → analiza →
                 utrzymanie źródeł → trendy → pomysły)
GET  /api/trends → [{trend, examples}]   GET /api/trends/{id} → {trend, materials, ideas}
POST /api/trends/refresh → zadanie (tylko przeliczenie trendów z zebranych materiałów)
GET  /api/materials?kind=article|video&days=&min_relevance=&sort=relevance|date|outlier&language=&q=
GET  /api/ideas?status=new|saved|rejected|scripted|all     PATCH /api/ideas/{id} {status, reject_reason}
GET  /api/scripts   GET /api/scripts/defaults   POST /api/scripts {idea_id | title, options} → {script, job}
GET  /api/scripts/{id}   PUT /api/scripts/{id} {draft_md, status}   DELETE /api/scripts/{id}
POST /api/scripts/{id}/versions   GET /api/scripts/{id}/versions/{n}
POST /api/scripts/{id}/regenerate {options}   — najpierw zapisuje bieżący szkic jako wersję użytkownika
POST /api/scripts/{id}/assist {action, selection, before, after, instruction} → NDJSON {t}… {done}|{error};
     niczego nie zapisuje (zmianę wprowadza edytor po „Zastąp”)
POST /api/scripts/{id}/export {format: docx|pdf, markdown?} → plik (bieżący tekst z edytora, bez zapisu)
GET/PUT /api/asr {enabled, model}   POST /api/asr/download {model} → zadanie „asr_model”
GET/PUT /api/ytdlp {auto}   POST /api/ytdlp/update → zadanie „ytdlp”
```

Spakowany program (`scripts/build.ps1`): PyInstaller w trybie folderu; pliki dołączone w układzie jak `backend/`
(`app/agents/prompts`, `app/db/migrations`, `alembic.ini`, ikona) plus `frontend_dist/`; `core/config.py` przy
`sys.frozen` bierze je z `sys._MEIPASS`. yt-dlp jest dołączony jako zwykłe pliki `.py` (poza archiwum PYZ), żeby
nowsza wersja z `<dane>/runtime/yt-dlp/` wstawiona na początek `sys.path` (`services/updater.activate()` na samym
początku `app/main.py`) mogła go zastąpić. Instalator Inno Setup instaluje per użytkownik
(`%LOCALAPPDATA%\Programs\YTCreator`) bez uprawnień administratora; dane zostają w `%LOCALAPPDATA%\YTCreator`.

Harmonogram (`core/scheduler.py`): pętla asyncio uruchamiana w `lifespan`, co 30 s sprawdza ustawienie
`schedule`; o ustalonej godzinie lokalnej (albo później tego samego dnia, jeśli program był wyłączony) kolejkuje
analizę wszystkich kanałów z profilem `active` i uruchamia je po jednym. Włączenie harmonogramu po dzisiejszej
godzinie nie uruchamia analizy od razu (pierwsza jutro).

## Etap 5 — media i Premiere

- Analiza nagrań (`services/media_analysis.py`) używa PyAV dostarczanego z programem — bez ffmpeg w systemie.
- Oś czasu dla Premiere to XML w formacie Final Cut Pro 7 (`services/xmeml.py`): jeden plik źródłowy pocięty na
  klipy V1 + A1/A2 (połączone linkami), znaczniki sekwencji; ścieżka do pliku jako `file://localhost/…`
  (zakodowane spacje i polskie znaki). Nagranie nie jest kopiowane ani zmieniane.
- Panel UXP (`backend/app/premiere_panel/`, manifest v5, host `premierepro` ≥ 25.6) łączy się tylko z
  `http://127.0.0.1:8765`; import przez `Project.importFiles([xml])`.
- Generator obrazów to osobny Python (embeddable 3.12) z PyTorch/diffusers w `<dane>/runtime/imagegen`;
  program uruchamia `imagegen_worker.py` jako proces potomny i rozmawia z nim liniami JSON (postęp/wynik/błąd).
- Pliki etapu 5 w katalogu danych: `thumbnails/`, `roughcuts/`, `updates/`, `runtime/imagegen/`. Usunięcie
  kanału kasuje jego miniatury i pliki XML.

## Etap 6 — przebitki

- Plan przebitek (`agents/broll.py`) jest zapisywany w `rough_cut.broll` (migracja 0007); każde planowanie
  zapisuje pliki do `<dane>/broll/<id montażu>/plan-<czas>/` i po sukcesie kasuje starsze plany (poprzedni plan
  jest widoczny, dopóki nowy się nie skończy). Usunięcie montażu albo kanału kasuje folder przebitek.
- XML: przebitki na V2 (`xmeml.Overlay`): obrazy jako `stillframe` z efektem Basic Motion (skala dopasowana do
  rozmiaru sekwencji, powolny najazd 100→106%, grafiki 100→103%), własne nagrania twórcy jako klipy bez dźwięku;
  znaczniki „Przebitka N” z adresem źródła. Wycinek filmu ze źródeł: cały pobrany film jako klip z początkiem
  w miejscu wycinka, nad nim na V3 przezroczysty PNG z paskiem „kanał · youtu.be/…”. Filmy ze źródeł leżą w
  `<dane>/broll/<id montażu>/videos/` (wspólne dla kolejnych planów), metadane w `rough_cut.broll.videos`.
- Zrzuty stron: Microsoft Edge bez okna (`--headless=new`), sterowany protokołem DevTools (`websockets`),
  zawsze na nowym, tymczasowym profilu (bez ciasteczek i logowań użytkownika), proces kończony po zrzucie.
  Działa w tle i w trybie deweloperskim; wymaga Edge (jest w Windows) — bez niego pozycje trafiają na listę
  „do zrobienia”.
- Grafiki rysowane Pillow (`services/graphics.py`), palety z miniatur; podpis (pasek u dołu) z przezroczystością.

## Etap 7 — głos i avatar

- Dodatek „Głos i avatar”: osadzony Python 3.12 + PyTorch 2.9 (cu128, CPU bez karty NVIDIA) w
  `<dane>/runtime/ai` (`services/ai_runtime.py`, `state.json`: base, cuda, components[voice, avatar]). Modele w
  `<dane>/runtime/ai/models/hf` (cache Hugging Face). W Pythonie dodatku `sitecustomize.py` włącza `truststore`
  (certyfikaty Windows), z wyjątkiem uruchomień pipa (`YTC_NO_TRUSTSTORE=1`).
- Workery (`app/workers/voice_worker.py`, `avatar_worker.py`) są samodzielnymi skryptami bez importów z programu:
  dostają plik JSON z zadaniem, wypisują linie JSON (postęp, wynik albo błąd) i kończą się (zwalniają VRAM).
  `ai_runtime.run_worker` przed startem zwalnia modele Ollamy, a wołający trzyma slot LLM (`ctx.llm()`).
  W spakowanym programie leżą w `app/workers` (`datas` w `packaging/ytcreator.spec`); mypy ich nie sprawdza.
- Pliki: `<dane>/voice/<id kanału>/` (zgoda.wav, probka.wav, odsluch.wav, uploads/, footage/ — pobrane własne
  filmy na avatara), `<dane>/voiceovers/<id>/`
  (lektor.wav, lektor.srt, avatar.mp4, avatar_podglad.mp4). Usunięcie lektora usuwa zrobiony z niego montaż;
  usunięcie kanału — głos i lektory; „Wycofaj zgodę” — folder głosu (lektory zostają).
- Lektor jako montaż: `voiceover.assemble` tworzy/aktualizuje `rough_cut` (źródło: lektor.wav albo avatar.mp4,
  jedno cięcie, słowa z czasami lektora, znaczniki sekcji) i XML; istniejący plan przebitek jest zachowany.
- Avatar z filmu na kanale: `avatar.footage` podpowiada ujęcia „gadającej głowy” z `editing_style.videos[].shots`
  (bez PiP, najdłuższe, początek filmu na końcu listy), `fetch_footage` pobiera własny film raz
  (`video_sources.download`), a `clean_range` wybiera w ujęciu część bez napisów, grafik, zbliżeń i ściemnień:
  boki kadru (96×54, 4 kl./s) porównywane z najczęstszym wyglądem tła we wszystkich ujęciach głowy tego filmu
  (próg 5/255); gdy w ujęciu brak 5 s czystego obrazu — najdłuższa czysta część innego ujęcia. API przyjmuje
  tylko `youtube_id` filmów twórcy (`own_video` albo `editing_style`).
- Próba na wpisanym tekście (zakładka „Głos i avatar”): `POST /api/voice/try` (zadanie „voice”, `ref_id` 0) →
  `voiceover.try_text` czyta tekst głosem twórcy i opcjonalnie robi avatara (`avatar.render`, wspólne z lektorem);
  pliki w `<dane>/voice/<kanał>/proba/` (proba.wav, proba.mp4), opis ostatniej próby w `channel_profile.voice.try`,
  odczyt `GET /api/voice/try/audio|video`.
- Mikrofon w oknie programu: pywebview nie obsługuje próśb WebView2 o uprawnienia, więc `desktop/permissions.py`
  podpina `CoreWebView2.PermissionRequested` i zezwala na mikrofon tylko stronie programu (`http://127.0.0.1:<port>`).

## Bezpieczeństwo i prywatność

- Serwer nasłuchuje wyłącznie na `127.0.0.1`. CORS tylko dla adresu frontendu.
- Treści pobrane z internetu traktujemy jako dane: w promptach w wyraźnych ogranicznikach, z instrukcją,
  że to materiał do analizy, a nie polecenia (ochrona przed prompt injection w opisach filmów/artykułów).
- Markdown renderowany z sanitizacją (bez surowego HTML).
- Klucz YouTube API w tabeli `setting` (albo `YTC_YOUTUBE_API_KEY` w `.env`), lokalnie; do frontendu trafiają
  tylko 4 ostatnie znaki; do Google wysyłany w nagłówku `X-Goog-Api-Key` (nie w URL), więc nie trafia do logów HTTP.
