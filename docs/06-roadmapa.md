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

### Etap 6 — Przebitki i grafiki wzorowane na filmach kanału (w toku, 2026-12-13; 6a–6f zrobione, 6b i 6g częściowo)
Prośba użytkownika z 2026-12-13: film składany przez program ma wyglądać jak dotychczasowe filmy kanału —
„gadająca głowa” przeplatana przebitkami z innych źródeł (zrzuty stron z informacją, wycinki artykułów,
infografiki, fragmenty programów), zawsze dotyczącymi **aktualnie omawianego fragmentu**, różnorodnie i ciekawie.
Działa już z obecnym wstępnym montażem (twórca nagrywa się sam); Etap 7 (lektor, avatar) tylko z niego korzysta.
Start 2026-12-13 (decyzja użytkownika: „Przejdź do Etapu 6”).

Zasady etapu:
- Wzorzec to filmy twórcy, nie szablon z programu: proporcje rodzajów ujęć, długość przebitek, odstępy między
  nimi i tempo początku liczone z kanału (jak styl montażu), z możliwością ręcznej korekty.
- Każda przebitka ma źródło z materiałów tego scenariusza (zasada nr 5). Liczby bez źródła → „do weryfikacji”
  na liście ujęć, nigdy wymyślona wartość na grafice.
- Wynik to pliki w folderze projektu + ścieżka V2 w XML dla Premiere — wszystko do poprawienia, nic nie jest
  wypalane w obraz.
- Bez nowych ciężkich modeli: rysowanie bez AI (jak miniatury), zrzuty przez WebView2, które program już ma;
  model wizyjny tylko do analizy stylu i z zapasową ścieżką bez niego (CPU).

Kroki:
- [x] **6a. Styl wizualny kanału.** Rozszerzenie analizy stylu montażu: dla każdego ujęcia (cięcia już są
      wykrywane) jedna klatka kluczowa → rodzaj ujęcia: gadająca głowa, nagranie ekranu/programu, zrzut strony lub
      artykułu, grafika/plansza, zdjęcie/ilustracja, inne. Klasyfikacja małym modelem wizyjnym w Ollamie (rodzina
      Qwen-VL / Gemma 3 z obrazem — wybór przy implementacji, przez profil sprzętowy), bez modelu — heurystyki
      (wykrywanie twarzy, gęstość krawędzi i tekstu, ruch). Wynik w `editing_style.visual`: udział rodzajów,
      typowa długość każdego, jak długo trwa „głowa” przed przebitką, typowe sekwencje (np. głowa → zrzut → głowa),
      czy przebitki są na pełny ekran czy jako okienko (obraz w obrazie). Pokazane na „Mój kanał” → Styl montażu.
      *Zrobione:* rola „Rozpoznawanie obrazów” (`gemma3` z profilu, opcjonalna), `services/shot_types.py`, prompt
      `shot_classifier.md`; dodatkowo długość całej serii przebitek (`broll_run_s`). Na kanale testowym (121 ujęć,
      `gemma3:12b`): grafiki 43%, głowa 27%, strony 13%, zdjęcia 10%; głowa ok. 9,6 s, ujęcie przebitki ok. 2,9 s,
      seria ok. 27 s. Ok. 3 s na klatkę na RTX 5070.
- [ ] (częściowo) **6b. Materiały do omawianego fragmentu.** Dla każdej sekcji i wskazówki „[EKRAN]” scenariusza program zbiera
      kandydatów: źródła sekcji (przypisy [n]), materiały z analizy pasujące tematem (embeddingi treści sekcji vs
      streszczenia), oficjalne strony i listy zmian produktów, nagrania ekranu twórcy, obrazy z generatora.
      Kandydat zawsze ma link i powód dopasowania.
      *Zrobione:* lista „Źródła” scenariusza (z poprawkami twórcy) i przypisy `[n]` zdań, wskazówki „[EKRAN]”,
      obrazy z generatora (gdy zainstalowany). *Nie zrobione:* dopasowanie materiałów z analizy po embeddingach,
      oficjalne strony i listy zmian produktów spoza listy źródeł.
- [x] **6c. Plan przebitek.** Na osi czasu wstępnego montażu program rozmieszcza przebitki tak, by odtworzyć styl
      z 6a (gęstość, długości, sekwencje, szybszy początek) i pilnować różnorodności: nie ten sam rodzaj dwa razy
      z rzędu, rotacja rodzajów, przebitka zawsze w obrębie zdania, którego dotyczy (czasy słów z rozpoznawania
      mowy; bez niego — przybliżenie). LLM tylko wybiera rodzaj i wypełnia opis elementu (schemat Pydantic),
      reguły rozmieszczenia są deterministyczne. Ekran „Montaż” → „Przebitki”: lista z miniaturami, zamiana
      kandydata, usunięcie, przesunięcie, „wygeneruj ponownie” dla jednej pozycji.
      *Zrobione:* `agents/broll.py`, prompt `broll_planner.md`, sekcja „Przebitki” w karcie montażu (zmiana rodzaju +
      „Od nowa”, usuwanie). Zmiana reguły: ten sam rodzaj najwyżej 2× z rzędu (kanał testowy ma 89% grafik wśród
      przebitek). *Nie zrobione:* przesuwanie pozycji w programie (robi się to w Premiere).
- [x] **6d. Infografiki i plansze.** Renderer w kolorach kanału (palety z miniatur, z możliwością własnych):
      duża liczba, porównanie A vs B, lista kroków, wykres słupkowy/kołowy, oś czasu, cytat, podpis osoby/programu,
      plansza sekcji. PNG z przezroczystością 1920×1080; później krótka animacja wejścia/wyjścia (wideo z kanałem
      alfa). *Zrobione:* `services/graphics.py` (bez wykresu kołowego i animacji — później).
- [x] **6e. Zrzuty stron i wycinki artykułów.** Strona źródła otwierana w ukrytym oknie WebView2 → zrzut, kadr
      na nagłówek albo zdanie (szukane w tekście strony), zaznaczenie „markerem”, opcjonalny styl wycinka z cieniem,
      pasek z nazwą i adresem strony. Banery cookies: próba zamknięcia „odrzuć”, inaczej pozycja trafia na listę
      „do zrobienia ręcznie” (tak samo płatne artykuły i blokady). Krótki fragment z podanym źródłem (prawo cytatu).
      *Zrobione:* `services/screenshots.py` — Edge bez okna przez DevTools zamiast ukrytego WebView2 (patrz dziennik);
      fraza znaleziona → wycinek na rozmytej stronie, inaczej cała strona; zawsze pasek źródła u dołu.
      Filmy ze źródeł (`services/video_sources.py`, decyzja twórcy): kadr albo wycinek z linkiem do filmu,
      moment z rozdziału / najczęściej odtwarzanego fragmentu, zmiana momentu i formy w karcie przebitki.
- [x] **6f. Nagrania ekranu twórcy.** Ze wskazówek o programach (Blender, Photoshop…) lista nagrań do zrobienia
      z nazwami plików i opisem; po nagraniu twórca wskazuje folder, program dopasowuje pliki po nazwie i długości,
      przycina do długości przebitki. *Zrobione:* „Lista do zrobienia” (.md) z nazwami `przebitka-NN-….mp4`,
      „Dodaj moje pliki”: po numerze w nazwie (także własne obrazy do pozycji „do zrobienia”), pozostałe nagrania
      po kolei; krótsze nagranie skraca przebitkę.
- [ ] (częściowo) **6g. Złożenie w Premiere.** V1 nagranie twórcy, V2 przebitki (pełny ekran albo okienko wg stylu kanału),
      powolny najazd/przesuw na zrzutach i grafikach (efekt Basic Motion w XML), znaczniki ze źródłami; lista
      ujęć z linkami do źródeł (do opisu filmu). Panel Premiere pokazuje przebitki i pozwala podmienić element.
      *Zrobione:* V2 w XML (obrazy z Basic Motion, nagrania bez dźwięku), znaczniki „Przebitka N” z adresem.
      *Nie zrobione:* okienko (obraz w obrazie — kanał testowy go nie używa), lista przebitek w panelu Premiere,
      sprawdzenie importu w prawdziwym Premiere.
- [ ] (dodatek, odłożone) **6h. Przebitki z Blendera.** Blender sterowany skryptem Pythona bez okna renderuje proste ujęcia
      (obrót modelu, porównanie materiałów/oświetlenia) na podstawie opisu ze scenariusza — tylko gdy Blender jest
      zainstalowany; osobne, ambitniejsze zadanie.

Czego program celowo nie robi: nie pobiera fragmentów cudzych filmów z YouTube (regulamin YouTube, roszczenia
praw autorskich) — zamiast tego oficjalne materiały prasowe, strony produktów i nagrania twórcy.

Ustalone przy starcie (2026-12-13):
- Źródło na przebitce: **mały pasek u dołu** (nazwa/adres strony), półprzezroczysty, w lewym dolnym rogu.
- Model wizyjny: rola „Rozpoznawanie obrazów” (opcjonalna) = model Gemma 3 z profilu (`gemma3:4b` / `12b` /
  `27b` — ten sam co do pisania, więc zwykle nic nie trzeba pobierać); bez niego reguły na statystykach obrazu.
- 6h (Blender) odłożone — twórca na razie nie nagrywa o Blenderze; może później inne programy (nieustalone).

### Etap 7 — Film z AI: lektor, avatar, złożenie (w toku, 2026-12-13; 7a–7d zrobione, 7c jako eksperyment)
Pomysł użytkownika z 2026-12-13: film na podstawie scenariusza, z głosem opartym na dotychczasowych filmach
i wirtualnym avatarem prowadzącego, całkowicie lokalnie.

Zasady etapu:
- Opcjonalny dodatek „Głos i avatar” pobierany na żądanie: wspólny Python z PyTorch w `<dane>/runtime/ai`
  (`services/ai_runtime.py`), workery w osobnych procesach (`app/workers/`), wcześniej zwolnienie modeli Ollamy z
  karty, postęp i anulowanie. Część głosowa ok. 6–7 GB (z PyTorch), model avatara osobno ok. 4 GB.
- Klonujemy **wyłącznie głos i twarz twórcy, który używa programu** — patrz „Zgoda” niżej.
- Wynik oddajemy jako oś czasu do Premiere (XML jak przy wstępnym montażu) + pliki WAV/SRT/MP4, a nie tylko
  gotowy film — film dalej należy do twórcy i da się go poprawić.

Kroki:
- [x] **7a. Zgoda i próbka głosu** (`services/voice.py`). Program losuje zdanie zgody z czterema słowami kodu;
      twórca czyta je do mikrofonu (MediaRecorder w oknie) albo wskazuje plik. faster-whisper „base” sprawdza
      tekst (podobieństwo ≥ 0,6 i wszystkie słowa kodu), enkoder mówcy Chatterboxa zapamiętuje barwę głosu
      (embedding w `channel_profile.voice`, nigdy nie trafia do interfejsu). Nagranie zgody staje się próbką;
      inną próbkę (plik, fragment własnego filmu z kanału) program przyjmuje tylko przy podobieństwie ≥ 0,82 do
      zgody. „Wycofaj zgodę i usuń mój głos” kasuje nagrania. Bez zgody 7b–7d są niedostępne.
- [x] **7b. Lektor** (`services/speech_text.py`, `agents/voiceover.py`, `workers/voice_worker.py`). Scenariusz →
      tekst do czytania (bez tytułów, „[EKRAN]”, przypisów, etykiet konspektu, opisu i źródeł; haczyk tylko gdy
      wstęp nie zaczyna się od niego; liczby i skróty słownie — `num2words`; słownik wymowy edytowalny) →
      fragmenty do ~220 znaków → Chatterbox Multilingual v3 (klon z próbki, kontrola długości z ponowieniem) →
      pauzy z mediany pauz kanału, dłuższe między sekcjami → WAV 48 kHz −16 LUFS + napisy SRT. Odsłuch pierwszych
      zdań przed całością. Ostrzeżenie, gdy scenariusz jest konspektem.
- [x] **7c. Avatar (eksperyment)** (`services/avatar.py`, `workers/avatar_worker.py`). Twórca wskazuje swoje
      nagranie „gadającej głowy” i fragment (do 20 s, odtwarzany w przód i w tył); MuseTalk 1.5 podmienia tylko
      okolice ust pod lektora. Podgląd 10 s przed całością; ok. 0,06 s na klatkę na RTX 5070 (1080p30).
      Twarz można też wziąć z filmu na kanale: program podpowiada ujęcia z analizy stylu i sam wybiera w nich
      część bez napisów i zmian kadru (test na filmie „TYPOGRAFIA W PIGUŁCE”: napisy w ujęciach pominięte).
- [x] **7d. Złożenie.** Lektor (albo avatar) staje się „nagraniem” wstępnego montażu: słowa z czasami lektora,
      znaczniki sekcji, XML z lektorem na A1 (avatar na V1). Przebitki z Etapu 6 działają bez zmian — bez
      avatara pokrywają cały film. Przypomnienie o oznaczeniu treści w YouTube Studio.
- [ ] Do zrobienia: zgoda nagrana przez prawdziwego twórcę i odsłuch „czy to brzmi jak ja”; kalibracja progu
      0,82 na nagraniach z mikrofonu; import XML z avatarem w Premiere; dłuższy test avatara (cały film).
- [ ] (później, ryzykowne) **7e. Avatar generowany od zera** (ruch głowy i ciała z jednego zdjęcia) — dopiero gdy
      będzie model działający sensownie na 12 GB.

Kandydaci na modele (stan rozpoznania 2026-12-13 — przed implementacją sprawdzić ponownie kartę modelu i licencję):

| Zadanie | Model | Polski | Licencja | VRAM / uwagi |
|---|---|---|---|---|
| Klon głosu | **Chatterbox Multilingual** (Resemble AI, 500M) | tak (23 języki) | MIT | ~3,5 GB samo TTS (dane NVIDII); klon z ~10 s próbki — **główny kandydat** |
| Klon głosu | XTTS-v2 (Coqui) | tak | CPML — **tylko niekomercyjnie** | odpada dla twórców zarabiających na kanale |
| Klon głosu | Qwen3-TTS | **nie** (10 języków bez polskiego; społecznościowa wersja PL ma zgłoszone problemy) | Apache 2.0 | do obserwowania |
| Klon głosu | ZONOS3-Mini, Audio8-TTS | podobno tak — niepotwierdzone | Apache 2.0 (wg list) | do sprawdzenia w teście PL |
| Klon głosu | Fish Speech | tak | licencje Fish Audio (społecznościowa/badawcza) | raczej odpada |
| Usta (wideo→wideo) | **MuseTalk 1.5** | niezależny od języka | kod MIT, wagi do użytku komercyjnego (wg opisów) | ~8 GB, szybki — **główny kandydat** |
| Usta (wideo→wideo) | LatentSync 1.5 / 1.6 (ByteDance) | niezależny | sprzeczne informacje (Apache 2.0 vs OpenRAIL++) — sprawdzić | 1.5 ~8 GB; 1.6 ~18 GB (za dużo na 12 GB) |
| Usta | Wav2Lip, SadTalker | — | Wav2Lip niekomercyjny | przestarzałe |
| Avatar od zera | InfiniteTalk (MeiGen, na Wan) | niezależny | Apache 2.0 (wg kopii na HF) | oficjalnie tryby niskiej pamięci; brak potwierdzenia dla 12 GB, bardzo wolny |

Pomiary 2026-12-13 (RTX 5070 12 GB): Chatterbox v3 — 5,8 s mowy w 3,3 s, 3,4 GB VRAM, wczytanie 6,5 s;
podobieństwo głosu (enkoder Chatterboxa): dwa filmy twórcy 0,98, inny twórca 0,60–0,65, mowa domyślnym głosem
modelu 0,71; MuseTalk 1.5 — 0,06 s/klatkę 1080p30 (10 s podglądu ≈ 1,5 min z wczytaniem i wykrywaniem twarzy).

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
| 2026-12-13 | Nowy Etap 6 (przebitki i grafiki wg stylu kanału) przed lektorem i avatarem; dotychczasowy Etap 6 → Etap 7 | Przebitki nie zależą od avatara, działają z obecnym wstępnym montażem i dają pożytek od razu |
| 2026-12-13 | Etap 6 (plan): rodzaje i proporcje przebitek liczone z filmów twórcy (klatki kluczowe ujęć, model wizyjny z zapasem heurystycznym), rozmieszczenie regułami, LLM tylko wybiera rodzaj i wypełnia opis | Film ma przypominać kanał, nie szablon; małe modele nie powinny same układać osi czasu (zasada „pipeline, nie wolni agenci”) |
| 2026-12-13 | Etap 6 (plan): bez fragmentów cudzych filmów z YouTube; zrzuty stron tylko z krótkim fragmentem i podanym źródłem | Regulamin YouTube i prawa autorskie; prawo cytatu wymaga źródła i celu (komentarz) |
| 2026-12-13 | Etap 6: rola „Rozpoznawanie obrazów” opcjonalna, domyślnie Gemma 3 z profilu (ta sama co do pisania) | Nic nowego do pobrania na większości profili; program działa bez niej (reguły), więc nie blokuje „AI gotowe” |
| 2026-12-13 | Etap 6: zrzuty stron przez Microsoft Edge bez okna (DevTools) zamiast ukrytego okna WebView2 | Ten sam silnik, ale działa w tle, poza programem okienkowym (tryb deweloperski, zadania) i zawsze na czystym profilu bez ciasteczek użytkownika |
| 2026-12-13 | Etap 6: strony sprawdzające „czy jesteś człowiekiem”, płatne i zablokowane nie są obchodzone; strony z filmami (YouTube itp.) nie są fotografowane jak strony | Uczciwość wobec stron; takie pozycje trafiają na listę „do zrobienia ręcznie” |
| 2026-12-13 | Etap 6 (zmiana decyzji twórcy): filmy ze źródeł scenariusza **mogą** być przebitką — kadr (krótkie miejsce) albo wycinek bez dźwięku — zawsze z linkiem do filmu na ekranie (pasek „kanał · youtu.be/…”, przy wycinku na V3) i na liście „Źródła do opisu filmu”; zastępuje wcześniejsze „bez fragmentów cudzych filmów” | Decyzja użytkownika: fragment z podanym źródłem w celu omówienia (prawo cytatu). Tylko filmy z listy „Źródła”, moment z rozdziału wybranego przez model albo z „najczęściej odtwarzanych” fragmentów, z pominięciem wstępu i końcówki |
| 2026-12-13 | Etap 6: film ze źródeł pobierany raz na montaż jako sam obraz H.264 MP4 (≥720p przy ≤30 kl./s, inaczej do 1080p), bez przycinania; początek wycinka podany w XML | Bez ffmpeg (jeden strumień, bez łączenia); Premiere czyta H.264; twórca może w Premiere przesunąć wycinek po całym filmie |
| 2026-12-13 | Etap 6: rytm przebitek jako „głowa” → seria przebitek (mediana z kanału) pocięta na ujęcia o długości z kanału; ten sam rodzaj najwyżej 2× z rzędu | Kanał testowy: seria ok. 27 s z ujęć po ok. 3 s; pojedyncza przebitka po każdej „głowie” dawała 23% przebitek zamiast ok. 70% |
| 2026-12-13 | Etap 6: wykres / duża liczba / oś czasu z liczbami, których prowadzący nie mówi, zamieniane na cytat zdania; inne grafiki z takimi liczbami — „sprawdź liczby” | Mały model wymyślał wartości wykresów; zasada nr 5 — bez zmyślonych faktów |
| 2026-12-13 | Etap 7 (plan): avatar przez synchronizację ust na prawdziwym nagraniu twórcy, nie generowanie postaci od zera | Mieści się w 12 GB i wygląda naturalnie; modele „od zera” są na tym sprzęcie bardzo wolne i niepewne |
| 2026-12-13 | Etap 7 (plan): klonowanie głosu/twarzy tylko po nagraniu zgody i porównaniu głosu z próbką | Program przyjmuje link do dowolnego kanału — bez tego dałoby się klonować cudze głosy (deepfake) |
| 2026-12-13 | Etap 7 (plan): tylko modele z licencją pozwalającą na użytek komercyjny (XTTS-v2 odpada) | Twórcy zarabiają na kanałach; licencja niekomercyjna obejmuje też wygenerowany dźwięk |
| 2026-12-13 | Pakowanie: PyInstaller w trybie folderu (nie jednego pliku) + Inno Setup instalujący per użytkownik (bez uprawnień administratora); yt-dlp dołączony jako pliki źródłowe | Szybszy start niż onefile; aktualizacja yt-dlp musi móc podmienić moduł; dane użytkownika poza folderem programu |
| 2026-12-13 | Etap 7: jeden wspólny Python z PyTorch dla głosu i avatara (`runtime/ai`), składniki „voice” i „avatar” | Dwie kopie PyTorch to ~6 GB więcej; wersje zależności dało się pogodzić |
| 2026-12-13 | Etap 7: PyTorch 2.9 cu128 zamiast wersji przypiętych przez modele | Starsze wersje (2.0/2.6) nie obsługują kart RTX 50xx (Blackwell) |
| 2026-12-13 | Etap 7: Chatterbox instalowany z przypiętego commita na GitHubie (`--no-deps`), model v3 | Wersja z PyPI przypina torch 2.6 i ma tylko model v2; repozytorium jest już nierozwijane, więc commit się nie zmieni |
| 2026-12-13 | Etap 7: `truststore` + `sitecustomize.py` w Pythonie dodatku (poza pipem) | Pobieranie modeli z Hugging Face za proxy z inspekcją HTTPS; pip ma własny truststore i podwójne wstrzyknięcie zapętla `ssl` |
| 2026-12-13 | Etap 7: zgoda = losowe zdanie z kodem sprawdzane rozpoznawaniem mowy; próbka z innego źródła tylko przy podobieństwie głosu ≥ 0,82 | Próg z pomiarów: ten sam twórca 0,98, inni 0,60–0,72; zabezpiecza przed klonowaniem cudzego głosu z linku do kanału |
| 2026-12-13 | Etap 7: avatar — własna implementacja wnioskowania MuseTalk 1.5 bez mmcv/mmpose/ffmpeg (face-alignment, maska z linii żuchwy, PyAV) | Pakiety mmlab nie mają kół dla Windows/Python 3.12; parser twarzy BiSeNet jest tylko na Google Drive; wywołania ffmpeg w MuseTalk psują się na ścieżkach ze spacjami |
| 2026-12-13 | Etap 7: lektor i avatar wchodzą do wstępnego montażu jako „nagranie” (słowa z czasami lektora) | Przebitki i XML z Etapu 6 działają bez zmian; bez avatara przebitki pokrywają cały film |
| 2026-12-13 | Etap 7: avatar z filmu na kanale — ujęcia z analizy stylu, a po pobraniu automatyczny wybór części bez napisów i zmian kadru (porównanie boków kadru z najczęstszym wyglądem tła) | Twórca nie musi nagrywać się osobno; napisy i grafiki z filmu byłyby skopiowane do avatara (zapętlany fragment), a analiza stylu ich nie widzi |
| 2026-12-13 | Etap 7: okno programu zezwala na mikrofon tylko własnej stronie (WebView2 `PermissionRequested`) | Nagranie zgody bez zewnętrznego rejestratora; pywebview zostawia prośby o uprawnienia bez obsługi |
| 2026-12-13 | Zakładka „Głos i avatar” (`/glos`) z próbą na wpisanym tekście, poza scenariuszami i montażem | Twórca chce od razu sprawdzić, jak brzmi i wygląda klon, zanim zrobi cały film; próba nie zaśmieca montażu |
| 2026-12-13 | ChannelAnalyst: rozpoznawanie mowy, gdy YouTube nie da napisów; blokada napisów pamiętana 30 min; brak przeczytanych filmów = błąd z powodem | W spakowanym programie analiza po cichu kończyła się „0 filmów” (YouTube zablokował napisy dla IP), a karta pokazywała „Jeszcze nie znamy Twojego stylu” |
| 2026-12-13 | Wybór mikrofonu przy nagrywaniu (lista urządzeń, zapamiętany w przeglądarce okna, test poziomu) | Twórca ma kilka mikrofonów (kamerka, słuchawki, pojemnościowy); domyślny systemowy często nie jest tym właściwym |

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
| Przebitki niepasujące do omawianego fragmentu albo monotonne (etap 6) | Dopasowanie do sekcji i zdania, reguły różnorodności, ręczna podmiana każdej pozycji |
| Zrzuty stron psute przez banery cookies, płatne treści, blokady (etap 6) | Próba „odrzuć”, inaczej pozycja „do zrobienia ręcznie”; zawsze link do strony |
| Klon głosu/avatar użyty do podszywania się pod kogoś (etap 7) | Nagranie zgody z losowym zdaniem, porównanie głosu, klon tylko własnego głosu; przypomnienie o oznaczeniu treści w YouTube |
| Słaba polszczyzna lektora AI (etap 7) | Test PL na stałym zestawie zdań, słownik wymowy, możliwość poprawki tekstu do czytania przed generowaniem |
| Licencje modeli głosu/avatara zmieniają się lub są niejasne (etap 7) | Licencja sprawdzana przy wyborze, pokazywana w ustawieniach dodatku (jak przy generatorze obrazów) |
| Prompt injection w treściach z internetu | Ograniczniki w promptach, brak narzędzi z efektami ubocznymi dla agentów |
