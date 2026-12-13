# 06 — Roadmapa, decyzje, otwarte pytania

## Etapy

Zasada: każdy etap kończy się działającą, używalną aplikacją, którą użytkownik może sprawdzić.

### Etap 0 — Fundamenty ✅ (2026-12-13)
- [x] `git init`, `.gitignore`, struktura `backend/` + `frontend/`, `uv`, Vite, ruff, pytest, vitest
- [x] FastAPI z `/api/system/health`, SQLite + alembic, konfiguracja `.env`
- [x] Frontend: layout z menu, routing, słownik `pl.json`, motyw jasny/ciemny/systemowy
- [x] `scripts/start.ps1` + `start.cmd` (dwuklik)
- [x] Wykrywanie sprzętu + profile + klient Ollama (lista modeli, pull z postępem SSE, test wydajności,
      uruchamianie Ollamy z aplikacji), ekran Ustawienia → AI i sprzęt
- [x] Program okienkowy: okno bez konsoli, ikona w zasobniku, okno wyboru przy zamykaniu, jedna instancja,
      zakładka Ustawienia → Aplikacja, `scripts/install.ps1` tworzy skrót na pulpicie
- Zweryfikowane na maszynie użytkownika: profil „Średni GPU”, gemma3:12b ≈ 66 tokenów/s w całości na GPU,
  poprawna polszczyzna w próbce.

### Etap 1 — MVP: od źródeł do scenariusza ✅ (2026-12-13)
- [x] Dodanie kanału linkiem (`/channel/UC…`, `@handle`, `/c/…`, link do filmu) + ProfileBuilder
      (tematyka, podtematy, słowa kluczowe PL/EN, formaty z wagami, długość, styl, języki) z ekranem zatwierdzenia/edycji
- [x] Embeddingi (bge-m3, wektory float32 w SQLite, podobieństwo w numpy)
- [x] SourceScout v1: frazy per język (`fast`), `ytsearch`, RSS kandydatów, ocena dopasowanie × aktywność × zasięg;
      katalog stron niszy z weryfikacją/autodetekcją RSS; auto-włączanie najlepszych, reszta jako propozycje
- [x] Kolektory: YouTube RSS kanałów, RSS/Atom stron (ostatnie 45 dni, deduplikacja po hashu)
- [x] Kolejka zadań (trwała w bazie), postęp na żywo (SSE `/api/events`), anulowanie, priorytet zadań interaktywnych do LLM
- [x] Prefiltr embeddingami + budżet per profil sprzętowy; NewsScout + VideoScout (outlier score z korektą wieku,
      transkrypcje, map-reduce dla długich)
- [x] Ideator: pomysły tylko ze źródłami (walidacja numerów materiałów), pomijanie podobnych do własnych filmów
      i powtórek, oceny, „nowy format”
- [x] Ekran Pomysły (nowe/zapisane/ze scenariuszem/odrzucone z powodem)
- [x] ScriptWriter (konspekt JSON → sekcje strumieniowane) + edytor CodeMirror z podglądem, autozapis, wersje,
      przywracanie, ponowne generowanie bez utraty edycji, eksport .md (systemowe okno zapisu w programie), kopiowanie
- [x] Ekrany Nowości i Filmy (filtry, sortowanie), Mój kanał, Ustawienia → Źródła, Pulpit z listą kroków i pasek zadań
- Test na prawdziwych danych (kanał testowy): profil 1 min, pełna analiza ok. 10 min (33 źródła, 271 materiałów,
  30 filmów + 19 artykułów przeanalizowanych, 10 pomysłów), scenariusz ~5 min w ok. 2 min.

### Etap 2 — Jakość i dopasowanie (w toku, 2026-12-13)
- [x] Deduplikacja semantyczna: ta sama wiadomość z kilku stron analizowana raz (`analyze.dedupe`, próg 0,92)
- [x] **Wiele profili kanałów**: przełącznik w menu, „Dodaj kanał” (`/kanal/nowy`), zakładka Ustawienia → Kanał,
      usuwanie kanału razem z jego danymi
- [~] SourceScout v2: domeny z opisów dobrze pasujących filmów (propozycje), utrzymanie źródeł (wygasłe po 120 dniach
      bez publikacji, słabe → propozycje; źródeł włączonych ręcznie nie rusza), ponowne odkrywanie co 7 dni przy analizie.
      **Reddit odłożony** — publiczne JSON/RSS Reddita zwracają 403/404 bez klucza (do sprawdzenia: oficjalne API z kluczem)
- [x] ChannelAnalyst: transkrypcje 6 własnych filmów → opis stylu (edytowalny na „Mój kanał”) + streszczenia filmów;
      styl trafia do ScriptWritera i asystenta edytora, streszczenia do Ideatora i wykrywania duplikatów
- [x] Uczenie się z decyzji o pomysłach: odrzucenia z powodem (kody), korekta wagi formatu (0,5–1,5), pomijanie tematów
      podobnych do odrzuconych, informacja o korekcie przy pomyśle
- [x] Akcje AI w edytorze (zaznaczenie → propozycja z podglądem zmian → „Zastąp”, Ctrl+Z cofa), przepisanie sekcji,
      porównanie wersji z obecnym tekstem
- [~] Hacker News (propozycja źródła, popularne wpisy dla słów kluczowych EN); Reddit — patrz wyżej

### Etap 3 — Trendy i automatyzacja (w toku, 2026-12-13)
- [x] TrendAnalyst (klastry embeddingów, dynamika tydzień do tygodnia, nazwy z LLM), ekran Trendy ze szczegółami,
      karta na pulpicie, trendy w Ideatorze
- [x] Harmonogram przebiegów (opcjonalny, domyślnie wyłączony, wszystkie zatwierdzone kanały po kolei), limit czasu
      analizy; przebieg był już przyrostowy, budżety per profil sprzętowy z etapu 1
- [x] Opcjonalny klucz YouTube API z licznikiem limitu (wyszukiwanie z datami, szczegóły filmów hurtem)
- [x] Kreator pierwszego uruchomienia (AI → kanał → profil → źródła i pierwsza analiza)
- Test na prawdziwych danych (kanał testowy): z 162 materiałów 2 trendy („Rola AI w grafice”, „Nowe funkcje
  Photoshop 2027”); największe grupy były z jednego kanału i słusznie odpadły.

### Etap 4 — Wygoda i dystrybucja (w toku, 2026-12-13)
- [x] ASR (faster-whisper, CPU int8) dla filmów bez napisów — opcjonalne, domyślnie wyłączone, model pobierany
      na żądanie (Ustawienia → AI i sprzęt)
- [x] Eksport .docx/PDF (i Markdown) z menu edytora; tryb promptera (pełny ekran, tempo w słowach/min, lustro)
- [x] Katalog startowy dla innych nisz (gaming, tech, kulinaria, foto/film, muzyka, programowanie; strony PL i EN)
- [x] Interfejs po angielsku (`en.json`, przełącznik w Ustawienia → Aplikacja); komunikaty backendu nadal po polsku
- [x] Auto-aktualizacja yt-dlp (PyPI + SHA-256, raz dziennie, działa po restarcie)
- [x] Pakowanie: PyInstaller (folder z `YTCreator.exe`) + instalator Inno Setup — `scripts\build.ps1`
- [x] arXiv (cs.GR, cs.CV) i wydania z GitHuba (ComfyUI, Krita) jako kandydaci źródeł
- [ ] Google Trends — pominięte (brak stabilnego dostępu bez klucza); analiza komentarzy — do następnego etapu

### Etap 5 — Tytuły, miniatury i montaż (w toku, 2026-12-13)
Zakres ustalony z użytkownikiem 2026-12-13.
- [x] Tytuły: wzorce tytułów najlepszych filmów z niszy (bez LLM: długość, liczby, pytania, nawiasy, separator,
      wielkie litery, „jak…”) + 8 propozycji od AI dla scenariusza, każda z opisem wzorca (`agents/titles.py`,
      ekran „Tytuł i miniatura” w edytorze)
- [x] Miniatury: AI proponuje 3 projekty (napis, wyróżnione słowo, układ, kolory, opis obrazu); render 1920×1080
      (PNG/JPG) na zdjęciu twórcy, kadrze z nagrania, obrazie z generatora albo gradiencie; poprawki napisu,
      układu i kolorów renderują się od razu, bez AI (`agents/thumbnails.py`, `services/thumbs.py`)
- [x] Opcjonalny lokalny generator obrazów (SDXL / SDXL-Turbo; dodatek pobierany na żądanie, osobny proces)
      — kod i interfejs gotowe; **pełna instalacja (~10 GB) nie była jeszcze testowana na tej maszynie**
- [x] Styl montażu z filmów kanału: cięcia na minutę, średnie ujęcie, tempo początku, pauzy, udział mowy
      (`agents/editing_style.py`, `services/media_analysis.py`, „Mój kanał” → Styl montażu)
- [x] Wstępny montaż surowego nagrania: cisza dłuższa niż typowa pauza twórcy wycinana, powtórzone ujęcia
      usuwane (z rozpoznawaniem mowy), znaczniki z nagłówków i „[EKRAN]” scenariusza, sugestie zmiany kadru
      wg tempa kanału; plik XML (FCP7) do importu w Premiere i lista ujęć (`agents/rough_cut.py`, ekran „Montaż”)
- [x] Panel UXP w Premiere Pro (`app/premiere_panel`, pobierany z programu jako .ccx): lista montaży, import
      osi czasu jednym kliknięciem, lista ujęć i scenariusz — **niesprawdzony jeszcze w Premiere**
- [x] Aktualizacje programu: sprawdzanie najnowszego wydania na GitHubie (na kliknięcie), pobranie instalatora
      z postępem i uruchomienie go (`services/app_update.py`, Ustawienia → Aplikacja)

## Dziennik decyzji

| Data | Decyzja | Powód |
|---|---|---|
| 2026-12-13 | Lokalna aplikacja webowa: FastAPI + React/Vite, później ewentualnie Tauri | Najlepszy ekosystem AI w Pythonie + najłatwiejszy czytelny UI i edytor MD |
| 2026-12-13 | Ollama jako runtime LLM, za abstrakcją `llm/` | Prosta instalacja na Windows, GPU/CPU, JSON Schema output, keep_alive |
| 2026-12-13 | Własny pipeline zamiast LangChain/CrewAI | Małe modele wymagają ścisłej kontroli; mniej zależności |
| 2026-12-13 | SQLite zamiast osobnej bazy wektorowej; ~~sqlite-vec~~ → wektory jako BLOB float32 + numpy | Jeden plik, łatwy backup; przy tysiącach wektorów numpy wystarcza, bez rozszerzenia natywnego |
| 2026-12-13 | Modele wskazywane rolą (`fast/main/writer/embed`), mapowane profilem sprzętowym | Dopasowanie do sprzętu bez zmian w kodzie |
| 2026-12-13 | YouTube działa bez klucza API (RSS + yt-dlp), klucz opcjonalny | Niski próg wejścia; drogi `search.list` w API |
| 2026-12-13 | Scenariusz: konspekt JSON → sekcje osobno | Mieści się w małym kontekście, lepsza jakość, stream sekcjami |
| 2026-12-13 | Tryby scenariusza `full` / `outline` wybierane przełącznikiem | Decyzja użytkownika |
| 2026-12-13 | Analiza ręczna (na przycisk), harmonogram opcjonalny | Decyzja użytkownika |
| 2026-12-13 | ~~Aplikacja w przeglądarce~~ → program okienkowy: pywebview (WebView2) + pystray, backend w tym samym procesie, start przez `pythonw` ze skrótu | Decyzja użytkownika; pywebview zamiast Tauri — bez Rusta, jeden proces Pythona łatwo zamknąć w całości |
| 2026-12-13 | Zamykanie okna: pytanie (zasobnik / zamknij / anuluj) z opcją zapamiętania; Ollama zatrzymywana przy wyjściu tylko, jeśli program ją uruchomił | Decyzja użytkownika; nie wyłączamy cudzej instancji Ollamy |
| 2026-12-13 | Start bez klucza YouTube API | Decyzja użytkownika |
| 2026-12-13 | Aplikacja dla każdego twórcy: profil wyprowadzany automatycznie z kanału, wszystko per profil | Decyzja użytkownika |
| 2026-12-13 | Źródła odkrywane automatycznie (SourceScout) już w MVP; katalogi nisz tylko jako podpowiedź | Użytkownik nie ma własnych źródeł, inni twórcy też często nie mają |
| 2026-12-13 | Języki wyszukiwania i preferowane formaty jako edytowalne listy per profil | Każdy twórca ma inne upodobania |
| 2026-12-13 | Embeddingi przeniesione do etapu 1 | Potrzebne do oceny dopasowania odkrytych źródeł |
| 2026-12-13 | Stack: React 19, React Router 8, TanStack Query 5, Tailwind 4, Vite 8, TS 7; FastAPI + SQLModel + alembic | Aktualne wersje w chwili startu |
| 2026-12-13 | Produkcyjnie backend serwuje zbudowany frontend (jeden port 8765); Vite tylko w trybie dev | Prostsze uruchamianie dla użytkownika |
| 2026-12-13 | YouTube: RSS kanałów jako główne źródło danych (daty, wyświetlenia, opisy), yt-dlp tylko do wyszukiwania, listy filmów kanału i szczegółów wybranych filmów | RSS jest szybki i bez limitów; `ytsearch` nie zwraca dat |
| 2026-12-13 | `truststore` — Python korzysta z magazynu certyfikatów Windows | Antywirusy/proxy z inspekcją TLS (np. na maszynie dev) psuły HTTPS |
| 2026-12-13 | Treści z internetu w promptach zawsze w znacznikach `<<< >>>` z zakazem wykonywania poleceń | Ochrona przed prompt injection z artykułów/opisów filmów |
| 2026-12-13 | Wyjście małych modeli czyszczone w kodzie (wstępy „Oto tekst…”, przypisy, wskazówki [EKRAN]); numery materiałów usuwane z uzasadnień pomysłów | Małe modele trzymają się formatu niedokładnie; źródła pokazujemy osobno |
| 2026-12-13 | Źródła z dopasowaniem < 50% trafiają tylko do propozycji; pomysły tylko z materiałów o trafności ≥ 55 | Pierwszy test dał kilka źródeł spoza tematyki (fotografia, grawerowanie) |
| 2026-12-13 | Kandydaci modeli dla „Średni GPU”: qwen3:4b / qwen3:14b / gemma3:12b / bge-m3 (`app/llm/profiles.py`) | gemma3:12b już był na maszynie i dobrze pisze po polsku; reszta do weryfikacji |
| 2026-12-13 | Kilka kanałów w jednej bazie: aktywny profil w ustawieniach, wszystkie zapytania filtrują po nim; usunięcie kanału kasuje jego dane | Zasada „wszystko per profil”; prostsze niż osobne bazy |
| 2026-12-13 | Reddit odłożony: publiczne `.json`/`.rss` zwracają 403/404 bez klucza; Hacker News przez Algolia API (bez klucza), domyślnie jako propozycja | Zasada „bez kluczy na start”; HN pasuje głównie do tematów technicznych |
| 2026-12-13 | Utrzymanie źródeł: wygasłe po 120 dniach bez publikacji, średnia trafność < 30 z ≥ 5 materiałów → propozycje; włączone ręcznie (`stats.pinned`) nietykalne | Automat nie może cofać decyzji twórcy |
| 2026-12-13 | Ponowne odkrywanie źródeł przy analizie, gdy ostatnie starsze niż 7 dni | Nowe kanały pojawiają się stale; tydzień to rozsądny koszt |
| 2026-12-13 | ChannelAnalyst w zadaniu „Analiza kanału” (krok po profilu) + osobny przycisk; opis stylu jako edytowalne pola w `channel_profile.style_guide` | Styl ma być widoczny i poprawialny, nie ukryty w promptach |
| 2026-12-13 | Uczenie z odrzuceń bez trenowania: mnożnik wagi formatu (Laplace, min. 3 decyzje), pomijanie pomysłów o podobieństwie ≥ 0,85 do odrzuconych z powodów tematycznych, ostrzeżenie (×0,8) od 0,75 | Przewidywalne, wyjaśnialne, działa od kilku decyzji |
| 2026-12-13 | Asystent edytora strumieniuje NDJSON bezpośrednio z endpointu (nie przez kolejkę zadań), ale przez tę samą bramkę LLM z priorytetem interaktywnym; nic nie zapisuje — zmienia tylko „Zastąp” | Krótka, interaktywna operacja; scenariusz należy do użytkownika |
| 2026-12-13 | Duplikaty artykułów: podobieństwo ≥ 0,92 do lepszego lub już przeanalizowanego → status `duplicate` | Ta sama premiera opisana przez 5 stron zjadała budżet analizy |
| 2026-12-13 | Trendy: własne grupowanie centroidami (próg 0,70) zamiast HDBSCAN/sklearn; trend wymaga ≥ 3 materiałów z ≥ 2 źródeł | Bez nowej ciężkiej zależności; na prawdziwych danych największe grupy pochodziły z jednego kanału |
| 2026-12-13 | Trendy przeliczane od nowa w każdym przebiegu; ciągłość przez wspólne materiały (nazwa przy ≥ 60%, data „zauważony” przy ≥ 30%); wykres z dat materiałów zamiast tabeli `trend_snapshot` | Grupy nie mają stałej tożsamości między przebiegami; daty materiałów dają wykres od razu, bez historii |
| 2026-12-13 | Harmonogram: jedna godzina dla wszystkich zatwierdzonych kanałów, po kolei; nadrabianie tego samego dnia; włączenie po dzisiejszej godzinie → pierwsza analiza jutro | Prosto dla twórcy z kilkoma kanałami; brak niespodziewanego startu |
| 2026-12-13 | Limit czasu analizy dotyczy też analizy ręcznej i przerywa tylko streszczanie, nie trendy ani pomysły | Na słabym sprzęcie analiza zawsze kończy się pomysłami |
| 2026-12-13 | Klucz YouTube API w ustawieniach (lub `.env`), wysyłany w nagłówku; API tylko tam, gdzie daje przewagę (wyszukiwanie z datami — maks. 10 na odkrywanie, szczegóły filmów hurtem), reszta bez klucza | Limit 10 000 jednostek; `search.list` kosztuje 100 |
| 2026-12-13 | Kreator: AI przed linkiem do kanału | Analiza kanału wymaga działających modeli |
| 2026-12-13 | Eksport po stronie backendu: python-docx i fpdf2 z systemową czcionką TTF (Arial/Calibri/DejaVu); w programie natywne okno zapisu | Bez LibreOffice/Pandoc; polskie znaki w PDF wymagają czcionki Unicode |
| 2026-12-13 | Prompter liczy tempo w słowach na minutę (domyślnie 140), bez sekcji Źródła/Do weryfikacji, wskazówki ekranowe opcjonalne | Twórca myśli tempem mówienia, nie pikselami |
| 2026-12-13 | ASR: faster-whisper na CPU (int8), model „small” domyślnie, limit filmów na analizę wg profilu sprzętowego (1–8), tylko pierwsze 20 min, dźwięk kasowany od razu; status transkrypcji `asr` | Nie konkuruje z LLM o VRAM; ścieżka CPU-only działa wszędzie; transkrypcja 2 min audio w ~2 s (tiny) na maszynie dev |
| 2026-12-13 | PyAV przypięty `<16` | faster-whisper 1.2 nie działa z PyAV 19 (`metadata_errors`) |
| 2026-12-13 | Aktualizacja yt-dlp: wheel z PyPI sprawdzany SHA-256, rozpakowany do `<dane>/runtime/yt-dlp/<wersja>` i wstawiany na początek `sys.path` przy starcie; uszkodzona wersja → powrót do wbudowanej | Działa tak samo w venv i w spakowanym programie; nie wymaga reinstalacji |
| 2026-12-13 | Katalog nisz to jedna lista kandydatów oceniana embeddingami — strony z innych nisz same spadają na koniec | Nie trzeba wybierać niszy ręcznie; dodanie strony to jeden wpis |
| 2026-12-13 | Feed arXiv może być pusty (weekendy) — oznaczony `may_be_empty` i akceptowany przy weryfikacji | Inaczej odkrywanie w weekend odrzucałoby arXiv |
| 2026-12-13 | Język interfejsu w `localStorage`, zmiana przeładowuje okno; daty i liczby wg języka | `t()` nie jest reaktywne; przeładowanie jest najprostsze i niezawodne |
| 2026-12-13 | Generator obrazów jako osobny dodatek (własny Python + PyTorch + diffusers w `<dane>/runtime/imagegen`, pobierany na żądanie), uruchamiany jako osobny proces po zwolnieniu modeli Ollamy | Ollama nie generuje obrazów na Windows (funkcja tylko eksperymentalnie na macOS, usunięta w 0.32.6); PyTorch to ~3 GB — nie może obciążać instalatora; osobny proces zwalnia VRAM po zakończeniu |
| 2026-12-13 | Miniatury zawsze działają bez generatora: obraz to zdjęcie twórcy, kadr z nagrania albo gradient; AI układa napis i kompozycję | Generator jest opcjonalny i ciężki; ścieżka CPU-only musi istnieć |
| 2026-12-13 | Montaż przez plik XML (format Final Cut Pro 7, importowany przez Premiere) + panel UXP, który z niego korzysta | XML działa w każdej wersji Premiere i bez wtyczki; panel to wygoda, nie wymóg |
| 2026-12-13 | Styl montażu liczony bez LLM z obrazu 240p i osobnego dźwięku (YouTube podaje je osobno; łączenie wymagałoby ffmpeg), pliki kasowane od razu; wynik w `channel_profile.editing_style` (migracja 0006) | Szybkie (~2 s na film), bez dodatkowych narzędzi; osobna kolumna, bo analiza stylu pisania nadpisuje `style_guide` |
| 2026-12-13 | Cięcia wykrywane różnicą kolorów pomniejszonych klatek (64×36) z progiem względnym; mowa z poziomu dźwięku (próg między szumem a głośnością mowy) | Skala szarości gubiła cięcia między ujęciami o podobnej jasności; próg względny ignoruje ruch w kadrze |
| 2026-12-13 | Wstępny montaż zawsze działa bez rozpoznawania mowy (tylko cisza, znaczniki ≈ wg położenia w tekście); z rozpoznawaniem — powtórki (fraza powtórzona albo te same dwa słowa po krótkiej przerwie; zostaje ostatnie podejście) i dokładne znaczniki przez dopasowanie słów do scenariusza | Ścieżka CPU-only bez dodatkowych modeli; rozpoznawanie mowy to już istniejący, opcjonalny dodatek |
| 2026-12-13 | Najdłuższa pozostawiona pauza = 75. percentyl pauz w filmach twórcy (0,25–0,9 s) | Montaż ma brzmieć jak dotychczasowe filmy kanału, a nie jak „szarpany” jump cut |
| 2026-12-13 | Aktualizacje programu tylko na kliknięcie, z publicznej listy wydań GitHuba; instalator tylko z hostów GitHuba, o nazwie `YTCreator-<wersja>-setup.exe` i zgodnym rozmiarze | Prywatność (brak automatycznych połączeń) i ochrona przed podmienionym plikiem |
| 2026-12-13 | Pakowanie: PyInstaller w trybie folderu (nie jednego pliku) + Inno Setup instalujący per użytkownik (bez uprawnień administratora); yt-dlp dołączony jako pliki źródłowe | Szybszy start niż onefile; aktualizacja yt-dlp musi móc podmienić moduł; dane użytkownika poza folderem programu |

## Odpowiedzi użytkownika (2026-12-13)

| Pytanie | Odpowiedź | Wpływ |
|---|---|---|
| Tematyka | Blender / 3D, Photoshop / 2D, AI w grafice | Zestaw startowy źródeł i słów kluczowych tylko dla tych obszarów |
| Widzowie | Mieszanka poziomów | Poziom wybierany per scenariusz, domyślnie „początkujący + średni” |
| Długość filmów | Do 10 minut | Domyślnie ~8 min (~1100 słów pełnego tekstu); krótsze formaty w Ideatorze |
| Klucz YouTube API | Na start bez klucza | Etap 1 tylko RSS + yt-dlp; klucz w etapie 3 jako opcja |
| Języki filmów | Angielski + inne | Lista języków w profilu kanału, domyślnie `en`; streszczenia zawsze po polsku |
| Kiedy analiza | Na przycisk | Harmonogram w etapie 3, domyślnie wyłączony |
| Gdzie aplikacja | ~~W przeglądarce~~ → **osobny program okienkowy** (zmiana 2026-12-13) | Bez konsoli, zasobnik, okno wyboru przy zamykaniu, proces kończy się po zamknięciu |
| Forma scenariusza | Przełącznik | Tryby `full` (tekst do przeczytania) i `outline` (szczegółowy konspekt) |

| Kanał | `https://www.youtube.com/channel/UCCjHJiv0Y-da4taBwnFQksw` | Profil testowy; docelowo każdy twórca dodaje swój kanał |
| Własne źródła | Brak — aplikacja ma szukać sama | Agent SourceScout w etapie 1 |
| Języki | Angielski, niemiecki, hiszpański, japoński | Domyślne `search_languages` profilu testowego; lista per profil |
| Formaty | Tutoriale, newsy, porównania | Domyślne formaty profilu testowego; formaty per profil z wagami |

## Otwarte pytania do użytkownika

Brak na teraz. Kolejne pojawią się przy testach z prawdziwymi danymi (np. trafność znalezionych źródeł).

## Ryzyka

| Ryzyko | Łagodzenie |
|---|---|
| Automatycznie znalezione źródła są nietrafne lub spamerskie | Ocena wieloczynnikowa, top-K auto, reszta jako propozycje, blokowanie przez twórcę, spadek oceny przy niskiej trafności |
| Wiele języków × wiele fraz = dużo zapytań wyszukiwania | Budżet zapytań per przebieg, odkrywanie rzadko (co ~7 dni), cache wyników |
| Słaba polszczyzna małych modeli | Test PL przy wyborze modeli, osobna rola `writer`, kandydat: Bielik; few-shot ze stylu kanału |
| Zmiany w YouTube psujące yt-dlp / transkrypcje | Abstrakcja kolektora, ścieżka API, czytelny komunikat w UI, łatwa aktualizacja |
| Blokady Reddita / feedów | Kolektory opcjonalne, OAuth Reddit, cache, umiarkowane tempo |
| Halucynacje w pomysłach/scenariuszach | Źródła wybierane z listy ID, sekcja „Do weryfikacji”, niska temperatura dla analiz |
| Długi czas przebiegu na CPU | Prefilter bez LLM, budżety profilu, przebieg przyrostowy, wyniki pokazywane na bieżąco |
| Prompt injection w treściach z internetu | Ograniczniki w promptach, brak narzędzi z efektami ubocznymi dla agentów |
