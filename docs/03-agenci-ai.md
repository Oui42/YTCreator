# 03 — Agenci AI, pipeline i profile sprzętowe

## Filozofia

Lokalne modele 4–14B są dobre w **wąskich, dobrze opisanych zadaniach** z krótkim kontekstem i ustrukturyzowanym
wyjściem, a słabe w długich, autonomicznych pętlach z narzędziami. Dlatego:

- „Agent” = klasa z rolą modelu, szablonem promptu, schematem wejścia i wyjścia (Pydantic → JSON Schema dla
  `format` w Ollamie), polityką ponowień i walidacją.
- Orkiestracja jest w kodzie (`pipeline.py`), nie w LLM.
- Długie teksty → map-reduce (streszczenia fragmentów, potem streszczenie streszczeń).
- Każdy krok jest idempotentny i zapisuje wynik do bazy — przebieg można wznowić po przerwaniu.
- Temperatura niska (0.1–0.3) dla analizy/JSON, wyższa (0.6–0.8) dla pomysłów i scenariuszy.

## Role modeli

Agenci nie wskazują konkretnego modelu, tylko **rolę**. Profil sprzętowy mapuje rolę → model.

| Rola | Do czego | Wymagania |
|---|---|---|
| `fast` | streszczenia, tagowanie, ocena istotności, tłumaczenie tytułów | szybki, poprawny JSON, rozumie EN |
| `main` | analiza trendów, pomysły, analiza kanału | rozumowanie, dobry polski |
| `writer` | scenariusze, akcje edytora | najlepszy polski i styl, dłuższy kontekst |
| `embed` | embeddingi do deduplikacji, klastrów, podobieństwa | wielojęzyczny (PL+EN) |
| `vision` (opcj., etap 6) | rodzaj ujęcia na klatkach filmów twórcy (styl wizualny) | model z obrazem; domyślnie Gemma 3 z profilu (ten sam co `writer`, więc zwykle nic do pobrania); nie blokuje gotowości programu — bez niego reguły na statystykach obrazu |
| `asr` (opcj.) | transkrypcja audio, gdy brak napisów | faster-whisper na CPU (int8) — nie zajmuje VRAM; limit filmów na analizę wg profilu (`services/asr.PER_RUN`) |

Na słabszym sprzęcie `main` i `writer` mogą być tym samym modelem (mniej przeładowań).

## Agenci

> **Stan implementacji (etap 1).** Poniżej opis docelowy; w kodzie (`backend/app/agents/`) działa uproszczona
> wersja — różnice:
> - **ProfileBuilder** (`channel.py`): jedno wywołanie `main` (lista do 50 filmów, opisy z RSS, transkrypcje
>   3 najpopularniejszych); format każdego filmu klasyfikuje LLM, wagi formatów (1–3) liczy kod
>   (udział × wyniki względem mediany); długość = mediana długości filmów.
> - **SourceScout** (`discovery.py`): frazy — dla języka kanału słowa kluczowe, dla angielskiego `keywords_en`,
>   dla pozostałych `fast`; 5 fraz × 20 wyników `ytsearch`; do 15 kandydatów na język (wg liczby trafień);
>   RSS kandydata → aktywność (90 dni), mediana wyświetleń, embedding tytułów vs profil. Aktywne: do 8 na język
>   i tylko przy dopasowaniu ≥ 50%; dalsze 6 jako propozycje. Uzasadnienie składa kod (bez LLM).
>   Strony: katalog niszy dopasowany embeddingiem (> 0,35), kanał RSS weryfikowany/autodetekowany, 5 aktywnych
>   + 5 propozycji. Reddit, HN i domeny z opisów filmów — etap 2.
> - **Prefiltr** (`analyze.py`): tylko embedding vs profil (próg 0,38), budżet artykułów i filmów z profilu
>   sprzętowego; filmy sortowane wg dopasowanie × outlier.
> - **NewsScout / VideoScout**: oba na `fast`; transkrypcje dzielone po 9000 znaków (maks. 6 części, notatki
>   `fast`), potem analiza filmu.
> - **Ideator** (`ideas.py`): jedna partia 10 pomysłów z 30 materiałów (pół filmy, pół artykuły; trafność ≥ 55);
>   pomysły bez poprawnego źródła odrzucane; duplikat własnego filmu ≥ 0,86, powtórka pomysłu z 60 dni ≥ 0,90;
>   oceny `fit / trend / novelty / format / total`; „nowy format” zaznacza LLM (prompt prosi o ~2 na 10).
> - **ScriptWriter** (`scripts.py`): konspekt `main` (JSON), sekcje `writer` strumieniowane przez SSE;
>   do promptu trafiają źródła pomysłu i do 3 podobnych własnych filmów (linki w scenariuszu); wynik czyszczony
>   w kodzie (`clean_section`). Szablon: nagłówek (tytuły, miniatury, warianty haczyka) → sekcje → opis, tagi,
>   powiązane filmy, źródła.
> - TrendAnalyst, ChannelAnalyst i akcje w edytorze doszły w etapach 2–3; nadal nie ma partii pomysłów.

### 0a. ProfileBuilder (`fast` + `main`) — przy dodaniu kanału i na żądanie
- Wejście: ostatnie ~30–50 filmów kanału twórcy (tytuły, opisy, tagi, długości, statystyki, transkrypcje
  kilku najpopularniejszych).
- Wyjście (propozycja profilu do zatwierdzenia):
  `{niche_pl, subtopics[], keywords[], channel_language, formats[{name, weight}], typical_length_min,
  audience_level, style_notes, suggested_search_languages[]}`.
- `formats` liczone częściowo bez LLM (klasyfikacja tytułów `fast` do listy formatów + udział i wyniki
  względem średniej kanału); wagi = udział × skuteczność.
- `suggested_search_languages`: angielski + 3 języki z największą liczbą treści w tej niszy (szacunek LLM,
  zweryfikowany liczbą wyników wyszukiwania w etapie odkrywania); twórca może zmienić.
- Kanał pusty/brak linku → tylko formularz, bez tego agenta.

### 0b. SourceScout (`fast` + `embed`, głównie bez LLM) — odkrywanie źródeł
Cel: twórca nie musi znać żadnych źródeł. Działa przy tworzeniu profilu i okresowo (np. co 7 dni).

**Kanały YouTube:**
1. Dla każdego języka wyszukiwania: frazy z `keywords`/`subtopics` przetłumaczone przez `fast`.
2. Wyszukiwanie filmów (yt-dlp `ytsearch`, sortowanie po trafności i dacie) → zbiór kanałów kandydatów.
3. Dla kandydata (bez LLM, metadane z RSS/yt-dlp): częstotliwość publikacji, ostatnia aktywność,
   liczba subskrypcji, mediana wyświetleń, udział filmów pasujących tematycznie (podobieństwo embeddingów
   tytułów do profilu), ile razy wypadł w różnych wyszukiwaniach.
4. Ocena `source_score` = dopasowanie tematyczne × aktywność × zasięg (z logarytmem, żeby nie faworyzować
   tylko gigantów — mniejsze kanały z wybiciami są cenne) × powtarzalność.
5. Top-K (np. 10 na język) → włączone automatycznie; kolejne → „propozycje”. `fast` pisze 1-zdaniowe
   uzasadnienie po polsku.

**Strony i społeczności:**
- Domeny najczęściej linkowane w opisach dobrze ocenionych filmów i we wpisach z Reddita/HN
  → autodetekcja RSS (`<link rel="alternate" type="application/rss+xml">`, typowe ścieżki `/feed`, `/rss`).
- Subreddity: wyszukiwarka subredditów Reddita po słowach kluczowych + liczba członków i aktywność.
- Katalog startowy niszy (jeśli pasuje do profilu) jako dodatkowi kandydaci — przechodzą tę samą ocenę.

**Utrzymanie:** źródło bez publikacji > 90 dni → wyłączone; źródło, którego materiały mają stale niską
`relevance` → obniżona ocena i ewentualne wyłączenie (z informacją w UI); źródła zablokowane przez twórcę
nigdy nie wracają.

**Stan w etapie 2** (`agents/discovery.py`, `agents/maintenance.py`):
- domeny z opisów filmów: liczone raz na kanał, tylko z filmów o trafności ≥ 60, min. 2 kanały, bez serwisów
  społecznościowych/sklepów (lista `_SKIP_HOSTS`); strona z wykrytym RSS → propozycja,
- Hacker News (`collectors/hn.py`, Algolia API) dodawany jako propozycja; zbiera wpisy z ≥ 20 punktami dla
  4 pierwszych słów kluczowych EN,
- Reddit — odłożony (publiczne endpointy bez klucza zwracają 403/404),
- utrzymanie po każdym zbieraniu: brak publikacji > 120 dni → `stale`; po analizie: średnia trafność < 30
  z ≥ 5 materiałów (60 dni) → `proposed`. Źródła dodane albo włączone ręcznie (`origin=user`, `stats.pinned`)
  pomijane,
- ponowne odkrywanie przy „Odśwież analizę”, gdy ostatnie było > 7 dni temu.

### 1. NewsScout (`fast`)
- Wejście: nowe `item` typu article/post (tytuł, tekst przycięty do N tokenów, źródło).
- Wyjście: `{summary_pl, tags[], relevance:0-100, key_points[], is_news:boolean, entities[]}`.
- Przed LLM: tani filtr słów kluczowych + embedding-similarity do profilu kanału — materiały wyraźnie spoza
  tematyki odrzucamy bez LLM (oszczędność czasu na CPU).

### 2. VideoScout (`fast` → `main`)
- Wejście: film zagraniczny (metadane + transkrypcja, jeśli jest).
- Kroki: oblicz `outlier_score` (bez LLM) → dla top-N filmów pobierz transkrypcję → streszczenie map-reduce
  → analiza: `{summary_pl, format, hook, structure[], value_proposition, why_it_works, tags[], relevance}`.
- Liczba analizowanych transkrypcji ograniczona profilem (`max_transcripts_per_run`).

### 3. TrendAnalyst (`embed` + `main`)
- Klastrowanie embeddingów materiałów z ostatnich X dni (HDBSCAN lub agglomerative; bez LLM).
- Dla każdego klastra: dynamika (liczba materiałów i zaangażowanie dziś vs poprzednie okna).
- LLM tylko nazywa i opisuje klaster: `{label_pl, description_pl, why_now}` na podstawie tytułów/streszczeń.

**Stan w etapie 3** (`agents/trends.py`, prompt `trend_namer.md`): materiały z 28 dni, które przeszły prefiltr
(także nieprzeanalizowane i duplikaty — wiele stron o tym samym to właśnie sygnał), bez przeanalizowanych o
trafności < 40. Grupowanie: zachłanne centroidy w dwóch przejściach (próg podobieństwa 0,70 — 0,66 na
prawdziwych danych mieszało niezwiązane tematy), bez dodatkowych bibliotek. Trend = ≥ 3 materiały z ≥ 2 różnych
źródeł (jeden kanał wrzucający serię podobnych filmów to nie trend). Dynamika: materiały z ostatnich 7 dni vs
średnia tygodniowa z 3 wcześniejszych tygodni → `new / up / flat / down`; ocena = log(świeżość × popularność
filmów) × różnorodność źródeł × wzrost. Najlepsze 8 nazywa `main` (`in_niche: false` → pomijany). Trend z
≥ 60% tych samych materiałów co poprzedni zachowuje nazwę bez wywołania LLM, z ≥ 30% — datę „zauważony”.
Ideator dostaje przy materiałach dopisek `TREND: nazwa (rośnie)`, a ocena `trend` pomysłu bierze maksimum z
dotychczasowej i siły trendu jego źródeł (0,35–0,9).

### 4. ChannelAnalyst (`embed` + `main`)
- Wejście: filmy z kanału użytkownika (tytuły, opisy, statystyki, transkrypcje).
- Wyjście (`channel_insight`): poruszone tematy, najlepsze formaty (względem średniej kanału),
  podsumowanie stylu (sposób zwracania się do widza, długość zdań, typowe zwroty, humor, struktura intro).
- Style summary + 1–2 krótkie fragmenty transkrypcji jako przykłady stylu do promptu scenarzysty (few-shot).

**Bez napisów** (2026-12-13): gdy YouTube nie da napisów (brak albo blokada „za dużo zapytań”), ChannelAnalyst
rozpoznaje mowę z audio filmu (faster-whisper na CPU: model z ustawień albo „base”, ok. 150 MB, pierwsze 12 min;
3,5-minutowy film w ok. 10 s). Gdy nie przeczyta żadnego filmu, zadanie kończy się błędem z powodem (karta „Twój
styl” go pokazuje), a nie pustym sukcesem.

**Stan w etapie 2** (`agents/style.py`): 6 własnych filmów (połowa najpopularniejszych, połowa najnowszych);
dla każdego `fast` robi notatki z początku i końca transkrypcji (`own_video_notes.md`: streszczenie, tematy,
otwarcie, zakończenie, nawyki językowe, forma zwracania się), potem `main` składa opis stylu
(`style_guide.md`). Forma „ty/wy” ustalana w kodzie większością notatek, zwroty filtrowane do ≤ 8 słów.
Wynik w `channel_profile.style_guide` (edytowalne pola na „Mój kanał”), streszczenia w `own_video.summary`.
`style_text()` zamienia go na tekst dla ScriptWritera i asystenta edytora; Ideator dostaje tytuły ze streszczeniami.
Uruchamiany na końcu „Analizy kanału” i przyciskiem „Przeanalizuj mój styl”.

### 5. Ideator (`main`)
- Wejście (kompaktowe, mieści się w kontekście profilu): profil kanału, `channel_insight`, top trendy,
  top nowości, top wybicia filmowe, ostatnio odrzucone pomysły (z powodami), już zapisane pomysły,
  **preferowane formaty z wagami** (ok. 80% pomysłów w ulubionych formatach twórcy, ok. 20% „spróbuj czegoś
  nowego” — oznaczone w UI).
- Wyjście: lista `{title, angle, audience, format, effort, rationale, source_refs[]}` — `source_refs` to ID
  materiałów z wejścia (model wybiera z listy, nie wymyśla linków).
- Post-processing w kodzie: walidacja `source_refs`, podobieństwo do `own_video` i istniejących pomysłów
  (embeddingi) → ostrzeżenie/odfiltrowanie duplikatów, wyliczenie ocen:
  - `freshness` — wiek źródeł,
  - `potential` — outlier score / dynamika trendu,
  - `fit` — podobieństwo do profilu i najlepszych formatów kanału,
  - `uniqueness` — 1 − max podobieństwo do własnych filmów,
  - `total` — ważona suma (wagi w ustawieniach; później korygowane odrzuceniami).
- Generuje 2–3 partie po kilka pomysłów zamiast jednej długiej listy (małe modele lepiej trzymają jakość).

**Uczenie się z decyzji (etap 2, `services/feedback.py`):** z ostatnich 120 dni — zapisane/zrobione pomysły vs
odrzucone. Mnożnik formatu = 1 ± 0,5 według wygładzonego odsetka akceptacji (od 3 decyzji). Odrzucenia
„za trudne” nie obciążają formatu ani tematu (tylko pracochłonność). Odrzucone z powodów tematycznych
(`done`, `off`, `boring`) trafiają do promptu Ideatora („nie proponuj podobnych”) i odfiltrowują nowe pomysły
o podobieństwie ≥ 0,85 (≥ 0,75 → ocena × 0,8). Mnożnik zapisywany jako `scores.learned`, UI to wyjaśnia.

### 6. ScriptWriter (`writer`) — tylko na żądanie
- Wejście: pomysł + streszczenia jego źródeł + opcje (długość, format, ton, poziom) + styl kanału.
- Generowanie dwuetapowe:
  1. **Konspekt** (JSON): tytuły do wyboru, hook, sekcje z celami i szacowanym czasem.
  2. **Sekcje** — każda generowana osobno (stream do UI), z konspektem i poprzednią sekcją w kontekście.
     Dzięki temu długi scenariusz mieści się w małym kontekście.
- Na końcu: opis filmu, tagi, propozycje miniatury, lista źródeł, sekcja „Do weryfikacji” (twierdzenia
  faktograficzne, wersje programów, liczby).
- Długość tekstu do przeczytania: ~130–150 słów/min mowy → cel słów wyliczany z długości filmu.
  Domyślna długość dla tego kanału: ~8 min (filmy użytkownika mają zwykle do 10 min).
- **Tryb (przełącznik w UI):**
  - `full` — pełny tekst „Mówię:” do przeczytania + „Na ekranie:”,
  - `outline` — szczegółowy konspekt: punkty do omówienia, kroki w programie, kluczowe zdania (hook, CTA)
    w całości; reszta mówiona własnymi słowami. Krótszy i szybszy do wygenerowania.
  Tryb zapisywany w `script.options`; zmiana trybu istniejącego scenariusza = regeneracja do nowej wersji.

### 7. Editor (`writer`) — akcje w edytorze
- Wejście: zaznaczony fragment + otaczający kontekst + akcja (przepisz/skróć/rozwiń/potoczniej/
  regeneruj sekcję) + opcjonalna instrukcja użytkownika.
- Wyjście: nowy fragment (stream), pokazywany jako propozycja do akceptacji/odrzucenia.

**Stan w etapie 2** (`agents/assist.py`, `POST /api/scripts/{id}/assist`): akcje popraw / skróć / rozwiń /
prościej / bardziej w moim stylu / przepisz sekcję / własne polecenie; kontekst 1500 znaków przed i po.
Odpowiedź strumieniowana NDJSON przez bramkę LLM z priorytetem interaktywnym. Edytor pokazuje zmiany słowo
po słowie; „Zastąp” to zwykła zmiana w edytorze (autozapis, Ctrl+Z). Porównanie wersji: diff linii z obecnym tekstem.

### 8. TitleCrafter (`writer`) — tytuły na żądanie (etap 5)
- Bez LLM: `title_patterns` porównuje tytuły najlepszych zagranicznych filmów z niszy (górne 30% wg wybicia,
  ostatnie 120 dni, trafność ≥ 55) ze wszystkimi — cechy: liczba, pytanie, nawias, separator, WIELKIE litery,
  wykrzyknik, emoji, „vs”, „jak…”; wynik: udział i „lift”, typowa długość.
- LLM (`title_crafter.md`): skrót scenariusza (nagłówki i pierwsze zdania, bez sekcji planistycznych) + wzorce +
  najlepsze tytuły twórcy → 8 tytułów (≤ 70 znaków) z opisem wzorca. Zapis w `script.extras.titles`.

### 9. ThumbnailDesigner (`main`) — miniatury na żądanie (etap 5)
- LLM (`thumbnail_designer.md`, temperatura 0,8) projektuje 3 koncepcje: napis (≤ 7 słów), wyróżnione słowo,
  dopisek, układ (5), paleta (6), plakietka (tylko przy prawdziwej nowości), opis zdjęcia, prompt obrazu po
  angielsku (bez tekstu). `clean_concept` poprawia nieznane układy/palety.
- Render bez LLM (Pillow): 1920×1080, dopasowanie wielkości napisu do realnych obrysów liter, cień, kontur,
  przyciemnienie pod napisem. Poprawki twórcy renderują się od razu, bez AI.
- Tło „Obraz od AI”: generator obrazów (dodatek, SDXL) w osobnym procesie, po zwolnieniu modeli Ollamy
  (`keep_alive: 0`), w tym samym slocie LLM — zasada „jeden model w VRAM”.

### 10. EditingStyle i RoughCut (bez LLM, etap 5)
- EditingStyle: 4 ostatnie filmy twórcy (90 s – 25 min), pierwsze 12 min; cięcia z różnicy klatek, pauzy z
  poziomu dźwięku → średnie ujęcie, cięcia/min, tempo pierwszych 30 s, mediana i 75. percentyl pauz, udział mowy.
- RoughCut: mowa z poziomu dźwięku → (opcjonalnie) słowa z faster-whisper (`word_timestamps`) → usunięcie
  powtórek → łączenie mowy przez pauzy ≤ progu, margines 0,1 s → znaczniki ze scenariusza (dopasowanie
  `SequenceMatcher` słów scenariusza do rozpoznanych) → sugestie „Zmiana kadru” gdy długo nic się nie dzieje
  (≥ 2,5× średniego ujęcia kanału) → XML FCP7 + lista ujęć.

### 11. Styl wizualny (`vision`, opcjonalnie, etap 6)
- Część EditingStyle: po wykryciu cięć jedna klatka ze środka każdego ujęcia (do 40 na film, 512 px, JPEG) →
  prompt `shot_classifier.md` z obrazem → `talking_head | screen_program | web_page | graphic | photo | other`
  + „obraz w obrazie” + krótka notatka. Klatki, których model nie rozpozna, zostają z odpowiedzią reguł (jasność,
  gęstość krawędzi, nasycenie, liczba kolorów, odcienie skóry w środku kadru).
- Wynik `editing_style.visual`: udział rodzajów (wg czasu), typowa długość każdego, długość „głowy” przed
  przebitką, długość jednej przebitki i całej serii przebitek, udział okienka, udział „głowy” w pierwszych 30 s,
  najczęstsze sekwencje, opis. Model w slocie LLM (jeden model w VRAM).

### 12. BrollPlanner (`main`, etap 6) — przebitki na żądanie
- Wejście: wstępny montaż (słowa z czasami na osi po montażu, `result.words`), scenariusz (zdania, wskazówki
  „[EKRAN]”, przypisy `[n]`, lista „Źródła”), styl wizualny kanału.
- Deterministycznie: czasy zdań (dopasowanie słów scenariusza do rozpoznanych; bez mowy — wg pozycji, „≈”),
  miejsca: wskazówki „[EKRAN]” najpierw, potem rytm kanału („głowa” → seria przebitek pocięta na ujęcia o długości
  z kanału; w pierwszych 30 s krócej, jeśli kanał tak robi), dozwolone rodzaje na miejsce (proporcje kanału,
  najwyżej 2× z rzędu ten sam, zdanie z przypisem → strona źródła, treść wskazówki → rodzaj).
- LLM (`broll_planner.md`, grupy do 6 miejsc w obrębie sekcji) tylko wybiera spośród dozwolonych rodzajów i
  wypełnia element: strona + fraza do zaznaczenia, film + rozdział, grafika (układ + krótkie teksty), co nagrać,
  opis obrazu.
- Filmy ze źródeł (rodzaj `video`): z udziału „strony” kanału połowa idzie na filmy (całość, gdy nie ma stron);
  zdanie z przypisem do filmu → film. Moment: wybrany rozdział, w nim najczęściej odtwarzany fragment, z dala od
  innych wycinków tego filmu, bez pierwszych 15 s i końcówki. Miejsce < 2,5 s → kadr, dłuższe → wycinek.
  Jeden film daje najwyżej ok. 1 przebitkę na minutę swojej długości (2–6); nadmiar dostaje inny rodzaj.
- Walidacja: strona tylko ze źródła, które nie jest filmem (film pokazywany jest kadrem/wycinkiem z linkiem);
  liczby na grafice porównywane z wypowiedzią (także słownie: „trzy” = 3) — wykres / duża liczba / oś czasu z
  liczbami, których nikt nie powiedział, zamieniane na cytat zdania; reszta oznaczana „sprawdź liczby”.
- Pliki: grafiki (`services/graphics.py`), zrzuty stron (`services/screenshots.py`), obrazy z generatora (gdy
  dodatek jest zainstalowany), kadry i wycinki filmów (`services/video_sources.py`), lista nagrań do zrobienia;
  potem XML z przebitkami na V2 (pasek z linkiem nad wycinkiem na V3).

### 13. Lektor i avatar (etap 7, bez LLM; modele dodatku „Głos i avatar”)
- **Tekst do czytania** (`services/speech_text.py`): tylko to, co mówi prowadzący — od pierwszej sekcji „##”,
  bez propozycji tytułu, miniatur, opisu, powiązanych filmów, źródeł, „[EKRAN]”, przypisów `[n]` i linii
  przypisów, etykiet konspektu („**Pożegnanie:**”); z wariantów haczyka pierwszy, i tylko gdy wstęp nie zaczyna się
  od tego samego zdania. Forma mówiona: słownik wymowy kanału (domyślny: AI, 3D, GPU…), skróty („np.” → „na
  przykład”), liczby słownie (`num2words`, „3,5” → „trzy przecinek pięć”). Fragmenty z całych zdań do ~220 znaków;
  pauza po fragmencie = mediana pauz z filmów kanału (0,15–1,2 s), po akapicie dłuższa, po sekcji 0,9 s.
- **Mowa** (`workers/voice_worker.py`): Chatterbox Multilingual v3 (MIT, Resemble AI, znak wodny Perth),
  `language_id` z języka kanału, klon z próbki wzorcowej (`prepare_conditionals`), ekspresja i „wierność próbce”
  (cfg) z ustawień głosu. Każdy fragment sprawdzany długością (0,45–2,3× oczekiwanej przy 14 znakach/s) — inaczej
  ponowienie z innym ziarnem (do 3 prób); cisza na brzegach przycinana; złożenie z pauzami, −16 LUFS, WAV 48 kHz.
  Czasy fragmentów → napisy SRT (linie ≤ 42 znaki, 2 linie na napis) i słowa z czasami (rozłożone wg długości).
- **Zgoda** (`services/voice.py`): rozpoznawanie mowy faster-whisper „base” (CPU), porównanie słów z wylosowanym
  zdaniem (≥ 0,6) i obecność 4 słów kodu; enkoder mówcy Chatterboxa (`ve.pt`, 256 liczb, kosinus) — próg 0,82
  dla próbek spoza nagrania zgody.
- **Avatar** (`workers/avatar_worker.py`, eksperyment): MuseTalk 1.5 (UNet w przestrzeni latentnej SD-VAE,
  warunkowany cechami Whisper tiny; kod i wagi MIT). Klatki nagrania twórcy (fragment do 20 s, w przód i w tył),
  68 punktów twarzy (`face_alignment`, wygładzone w czasie), kadr jak w MuseTalk (od nosa w górę o odległość nosa
  od brody), dolna połowa kadru maskowana i dorysowywana pod dźwięk, wklejenie przez miękką maskę z linii żuchwy
  do czubka nosa. fp16 na GPU, partie po 8 klatek, wynik H.264 (libx264, zapasowo NVENC/MF/MPEG-4) + AAC (PyAV).

## Szablon scenariusza (wyjście ScriptWriter)

```markdown
# {Tytuł roboczy}

> **Format:** tutorial · **Długość:** ~12 min · **Odbiorca:** średniozaawansowany · **Wygenerowano:** 2026-12-13 (model)

## Propozycje tytułów
1. …
2. …

## Hook (0:00–0:30)
**Mówię:** …
**Na ekranie:** …

## 1. {Sekcja} (~2 min)
**Mówię:** …
**Na ekranie:** kroki w programie / B-roll / zrzut

…

## Zakończenie i CTA

## Miniatura — propozycje
## Opis filmu
## Tagi
## Źródła
## Do weryfikacji
- [ ] …
```

## Profile sprzętowe

Wykrywanie (`core/hardware.py`): RAM (`psutil`), CPU (rdzenie), GPU NVIDIA (`nvidia-smi` / NVML: nazwa, VRAM),
AMD/Intel (Windows: WMI — uwaga, `AdapterRAM` bywa zawyżony/zaniżony; preferować informacje z Ollamy
`/api/ps` i logów), Apple Silicon (pamięć zunifikowana). iGPU ignorujemy przy wyborze profilu.
Użytkownik zawsze może ręcznie zmienić profil i model dla każdej roli.

| Profil | Warunek (orientacyjnie) | Klasa modeli `main`/`writer` | `fast` | Kontekst | Równoległość LLM | Transkrypcje/przebieg |
|---|---|---|---|---|---|---|
| **Minimalny (CPU)** | brak GPU, 8–16 GB RAM | 3–4B Q4 | 1–2B Q4 | 4k | 1 | 5 |
| **Podstawowy** | GPU 6–8 GB lub CPU + 32 GB RAM | 7–9B Q4 | 3–4B Q4 | 8k | 1 | 15 |
| **Średni GPU** | GPU 10–12 GB | 12–14B Q4 | 4B Q4 | 8–16k | 1 (2 dla `fast`) | 30 |
| **Mocny GPU** | GPU 16–24 GB | 24–32B Q4 | 7–8B Q4 | 16–32k | 2 | 60 |
| **Entuzjasta** | GPU 32 GB+ / multi-GPU / Mac 64 GB+ | 32B+ / MoE | 8B | 32k+ | 2–4 | 100 |

Reguła kontrolna: rozmiar modelu (GB) + KV cache dla wybranego kontekstu ≤ ~90% VRAM. Jeśli model się nie mieści,
Ollama rozleje go na CPU — działa, ale wolno; UI ma to pokazywać („model częściowo na CPU — wolniej”).
Benchmark startowy (opcjonalny, ~1 min): zmierz tokeny/s dla `fast` i `main`, zapisz, użyj do szacowania
czasu przebiegu i ewentualnej sugestii zmiany profilu.

**Maszyna użytkownika (RTX 5070 12 GB, 31 GB RAM) → „Średni GPU”.**

### Kandydaci na modele (do weryfikacji przy implementacji!)

Rynek modeli zmienia się co kilka miesięcy — katalog w `llm/models.py` ma być łatwy do aktualizacji, a przed
implementacją trzeba sprawdzić aktualną bibliotekę Ollamy i porównać jakość **języka polskiego**
(krótki własny test: streszczenie EN→PL i fragment scenariusza, ocena ręczna). Rodziny, od których warto zacząć:
Qwen (3.x), Gemma (3.x), Llama, Mistral/Ministral, Bielik (polski model — sprawdzić dostępność w Ollamie/GGUF;
potencjalnie najlepszy jako `writer` dla PL). Embeddingi wielojęzyczne: `bge-m3`, `nomic-embed-text` (v2 multilingual),
`multilingual-e5`. Modele „thinking” wyłączać/ograniczać tryb rozumowania dla zadań `fast` (koszt czasu).

Każde wywołanie LLM loguje: rolę, model, liczbę tokenów we/wy, czas, tokeny/s — widoczne w panelu zadań
(w trybie szczegółowym) i przydatne do strojenia profili.

## Pipeline przebiegu (kolejność)

```
0. discover_sources   (io+fast) SourceScout — przy pierwszym przebiegu profilu i co ~7 dni
1. collect            (io)   wszystkie włączone źródła → item (nowe, deduplikacja hash)
2. prefilter          (cpu)  słowa kluczowe + embedding vs profil → odrzucenie oczywistego szumu
3. video_metrics      (cpu)  outlier_score; wybór top-N do transkrypcji
4. transcripts        (io)   napisy (yt-dlp / youtube-transcript-api); brak → opcjonalnie ASR
5. analyze_items      (fast) NewsScout + streszczenia transkrypcji (map)
6. analyze_videos     (main) VideoScout (reduce + analiza)
7. embed              (embed) wszystkie nowe item_analysis
8. trends             (cpu+main) klastry, dynamika, nazwy
9. channel_refresh    (main) jeśli kanał zmienił się od ostatniego razu
10. ideate            (main) Ideator + scoring + deduplikacja
```

Stan w etapie 2 (`agents/run.py`): odkrywanie źródeł (gdy profil nie ma aktywnych albo minęło > 7 dni) →
zbieranie (+ oznaczanie wygasłych źródeł) → prefiltr z deduplikacją artykułów (≥ 0,92) → szczegóły i
transkrypcje wybranych filmów → NewsScout → VideoScout → przeniesienie słabych źródeł do propozycji → Ideator.
Etap 3: po VideoScout i utrzymaniu źródeł działa TrendAnalyst (krok 8), potem Ideator. Krok 9 (ChannelAnalyst)
działa przy analizie kanału i na przycisk. Opcjonalny limit czasu przebiegu (`schedule.max_minutes`, dotyczy też
analizy ręcznej): po jego upływie pobieranie szczegółów filmów, NewsScout i VideoScout przerywają pętle
(`JobContext.out_of_time()`), a trendy i pomysły liczą się z tego, co już jest (`stats.time_limited`).
Przebieg jest przyrostowy: analizowane są tylko nowe materiały (status `new`), resztę biorą z bazy trendy i Ideator.

Grupowanie po rolach minimalizuje przeładowania modeli. Każdy krok raportuje postęp (`x/y`) do `job`.
Kroki 5–6 mają twardy budżet (liczba elementów) z profilu, reszta czeka na kolejny przebieg.

## Wersjonowanie promptów i jakość

- Prompty w `agents/prompts/<nazwa>.md` z nagłówkiem `{# version: N #}`; `prompt_version` zapisywany przy
  wynikach. Plik: część systemowa, linia `===USER===`, część użytkownika; wspólne zasady w `_common.md`.
- Treść z internetu zawsze przez `untrusted()` (znaczniki `<<< >>>`, przycięcie) — model ma jej nie wykonywać.
- Zestaw „złotych” przykładów (`tests/fixtures/eval/`) do ręcznej/półautomatycznej oceny po zmianie promptu
  lub modelu (np. czy JSON się waliduje, czy streszczenie jest po polsku, czy pomysły mają źródła).
- Na błąd walidacji JSON: 1 ponowienie z komunikatem błędu, potem oznaczenie elementu jako `error`.
