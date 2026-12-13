# 05 — Interfejs użytkownika

## Zasady UX (nadrzędne: przejrzystość, czytelność, łatwość)

1. **Jedna główna akcja na ekran**, wyraźnie wyróżniona (np. „Odśwież analizę”, „Generuj scenariusz”).
2. **Język ludzki, po polsku.** Bez „embedding”, „token”, „inference” w głównym UI — te tylko w Ustawieniach
   zaawansowanych / trybie szczegółowym. Np. „Model pisze scenariusz… (sekcja 3 z 7)”. Od etapu 4 interfejs
   ma też wersję angielską (`en.json`, Ustawienia → Aplikacja); komunikaty postępu z backendu są po polsku.
3. **Zawsze widać, co się dzieje:** pasek zadań w tle (postęp, szacowany czas, „Anuluj”), puste stany
   z instrukcją, co zrobić („Brak pomysłów — kliknij Odśwież analizę, potrwa ok. 10 min”).
4. **Każda informacja AI ma źródło** — linki/ikony źródeł przy streszczeniach, trendach i pomysłach.
5. **Nic nie ginie:** autozapis, historia wersji, cofanie, potwierdzenia tylko dla akcji nieodwracalnych.
6. **Spokojny wygląd:** dużo światła, czytelna typografia (16 px treść), ograniczona paleta, tryb jasny/ciemny
   (domyślnie wg systemu — twórcy grafiki często pracują w ciemnym), ikony + podpisy (nie same ikony).
7. **Klawiatura:** skróty dla najczęstszych akcji (`Ctrl+S` wersja, `Ctrl+Enter` generuj, `/` szukaj).
8. **Dostępność:** kontrast WCAG AA, focus widoczny, działa przy 1366×768.

## Układ

```
┌──────────────┬──────────────────────────────────────────────────────────────┐
│ YTCreator    │  Nagłówek ekranu                    [Główna akcja]           │
│              ├──────────────────────────────────────────────────────────────┤
│ ◉ Pulpit     │                                                              │
│ ○ Pomysły    │                      Treść ekranu                            │
│ ○ Scenariusze│                                                              │
│ ─────────    │                                                              │
│ ○ Nowości    │                                                              │
│ ○ Filmy      │                                                              │
│ ○ Trendy     │                                                              │
│ ○ Mój kanał  │                                                              │
│ ─────────    │                                                              │
│ ○ Ustawienia │                                                              │
│              ├──────────────────────────────────────────────────────────────┤
│ ● GPU: OK    │ ▸ Analiza w toku: Streszczanie filmów 12/30 · ~6 min  [Anuluj]│
└──────────────┴──────────────────────────────────────────────────────────────┘
```

Kolejność menu odzwierciedla to, czego twórca potrzebuje najczęściej: najpierw **Pomysły** i **Scenariusze**,
potem materiały źródłowe. Status sprzętu/modelu w rogu (zielony/żółty/czerwony + tooltip).

## Ekrany

### Pulpit
- Powitanie + data ostatniej analizy + przycisk **Odśwież analizę**.
- Karty: „Top 5 pomysłów na dziś”, „Rosnące trendy” (3 z mini-wykresem), „Wybijające się filmy” (3 miniatury),
  „Najważniejsze nowości” (5), „Twoje ostatnie scenariusze”.
- Każda karta prowadzi do pełnego ekranu.

### Pomysły (najważniejszy ekran)
- Lista kart, sortowanie: ocena / najnowsze; filtry: format, nakład pracy, status (nowe/zapisane/odrzucone).
- Karta pomysłu:
  ```
  ┌───────────────────────────────────────────────────────────────┐
  │ Blender 5.x: nowe narzędzie X w 10 minut          ★ 86/100    │
  │ Tutorial · średni nakład · dla średniozaawansowanych          │
  │ Dlaczego: 3 zagraniczne filmy z wybiciem ×4, temat rośnie...  │
  │ Źródła: [▶ Film A] [📰 Artykuł B] [💬 Reddit C]  +2            │
  │ ⚠ Podobny do Twojego filmu „…” (2025)                         │
  │ [Generuj scenariusz]   [★ Zapisz]  [✕ Odrzuć]  [Więcej takich] │
  └───────────────────────────────────────────────────────────────┘
  ```
- Rozwinięcie karty: pełne uzasadnienie, rozbicie oceny (aktualność, potencjał, dopasowanie, unikalność)
  jako paski, lista źródeł ze streszczeniami.
- „Odrzuć” → opcjonalny szybki powód (już było / nie moja tematyka / za trudne / nieciekawe).
- Przycisk „+ Własny pomysł”.

### Generowanie scenariusza (okno dialogowe)
- Na górze przełącznik **Pełny tekst | Szczegółowy konspekt** (zapamiętuje ostatni wybór).
- Pola z rozsądnymi wartościami domyślnymi (z profilu kanału): długość (3/5/**8**/10/15 min — domyślnie 8,
  bo filmy kanału mają do 10 min), format, ton (jak na kanale / luźny / ekspercki), poziom odbiorcy
  (domyślnie „początkujący i średni”), „Dodatkowe uwagi” (tekst).
- Szacowany czas generowania wg benchmarku. **[Generuj]** → przejście do edytora, tekst pojawia się na żywo,
  sekcja po sekcji, z przyciskiem „Zatrzymaj”.

### Scenariusze
- Lista: tytuł, pomysł źródłowy, status (szkic/gotowy/nagrany), data zmiany, wyszukiwarka.
- **Edytor** (dwa panele, przełączane: Edycja | Podgląd | Obok siebie):
  - lewy: CodeMirror 6 z podświetlaniem Markdown, spis sekcji (outline) do nawigacji,
  - prawy: podgląd renderowany,
  - pasek: Zapisz wersję · Historia · Eksport (.md / kopiuj) · licznik słów i **szacowany czas mówienia**,
  - zaznaczenie tekstu → pływające menu AI: Przepisz · Skróć · Rozwiń · Potoczniej · Własne polecenie…
    Wynik pokazany jako różnica (stary/nowy) z [Akceptuj] [Odrzuć] [Spróbuj ponownie],
  - przy nagłówku sekcji: „Wygeneruj tę sekcję ponownie”,
  - checklista „Do weryfikacji” klikalna,
  - Historia: lista wersji (AI/użytkownik, data), podgląd, porównanie dwóch wersji, przywrócenie.
  - **Stan w etapie 2:** zamiast pływającego menu jest przycisk „Popraw z AI” (aktywny po zaznaczeniu) i lista
    „Przepisz sekcję…”; okno pokazuje tekst powstający na żywo, potem zmiany słowo po słowie (zielone dodane,
    czerwone usunięte) z przyciskami Zastąp · Inna propozycja · Zostaw mój tekst. W historii wersja może być
    porównana z obecnym tekstem (porównanie dwóch dowolnych wersji — później).
- Autozapis szkicu co kilka sekund; ostrzeżenie przy zamykaniu, jeśli zapis się nie udał.
- **Eksport (etap 4):** menu „Eksportuj” → Word (.docx), PDF, Markdown; w programie natywne okno zapisu,
  w przeglądarce pobranie pliku. Eksportowany jest bieżący tekst z edytora.
- **Prompter (etap 4):** pełnoekranowa nakładka z czarnym tłem: Start/Pauza (Spacja lub kliknięcie), tempo
  w słowach na minutę (↑/↓), wielkość tekstu, lustro (do szyby promptera), opcjonalne wskazówki ekranowe,
  linia czytania na 1/3 wysokości, czas upłynięty/całkowity; bez sekcji Źródła i Do weryfikacji. Ustawienia
  zapamiętywane.

- **Tytuł i miniatura (etap 5):** przycisk w edytorze → ekran `/scenariusze/:id/miniatury`.
  - Tytuły: „Zaproponuj tytuły” (8 propozycji z liczbą znaków, wzorcem i uzasadnieniem; Kopiuj, Użyj jako tytuł),
    rozwijane „Co działa w tytułach w Twojej niszy” (udziały wzorców w najlepszych vs wszystkich filmach).
  - Miniatury: wybór tła (Kolorowe tło / Moje zdjęcie / Kadr z nagrania / Obraz od AI — ostatnie wyłączone bez
    generatora, z odnośnikiem do ustawień), tytuł, „Zaprojektuj 3 miniatury”; karty z podglądem, pobieraniem
    JPG/PNG 1920×1080 i edycją (napis, wyróżnione słowo, dopisek, układ, plakietka, kolory, wielkie litery).

### Montaż (etap 5)
- Formularz: nagranie (okno wyboru pliku w programie, w przeglądarce pole ze ścieżką), scenariusz (opcjonalny),
  suwak najdłuższej pauzy (domyślnie ze stylu montażu), rozpoznawanie mowy i usuwanie powtórek (wyłączone, gdy
  rozpoznawanie mowy nie jest włączone — z odnośnikiem do ustawień).
- Karty montaży: postęp, statystyki (nagranie / po montażu / wycięto / powtórki), lista ujęć i znaczników
  (≈ = przybliżone), „Pobierz dla Premiere (XML)”, „Lista ujęć” (.md), usuwanie.
- Instrukcja importu w Premiere i pobranie panelu YTCreator (.ccx) z instrukcją instalacji.
- Edytor scenariusza ma przycisk „Wstępny montaż” (otwiera ekran z wybranym scenariuszem).
- **Przebitki (etap 6)** — sekcja w karcie montażu ze scenariuszem: „Dobierz przebitki” / „Dobierz od nowa”
  (postęp, anulowanie), informacja o rytmie („mówisz ok. X s, przebitka ok. Y s” albo zachęta do analizy stylu),
  siatka kart: podgląd (kliknięcie → pełny obraz), czas i długość (≈ przybliżone), plakietka „gotowe” /
  „do zrobienia”, rodzaj i opis, zdanie prowadzącego, źródło (link), „sprawdź liczby”, co nagrać i nazwa pliku;
  akcje: wybór rodzaju + „Od nowa” (jedna pozycja), usuń; przy filmie ze źródła: moment (m:ss), „Wycinek” /
  „Kadr”, „Pobierz ten moment”. Nad kartami blok „Źródła do opisu filmu” z przyciskiem „Kopiuj”. „Lista do zrobienia” (.md) i folder z własnymi plikami
  („Wybierz folder” w programie okienkowym, „Dodaj moje pliki”: pliki `przebitka-NN…` po numerze, pozostałe
  nagrania po kolei). Pobrany ponownie XML zawiera przebitki na V2.

### Głos i avatar (etap 7) — `/glos`
- Pozycja „Głos i avatar” w menu (pod „Mój kanał”). Bez dodatku: karta dodatku z przyciskiem pobrania.
- Karta „Twój głos — zgoda” (ta sama co na ekranie lektora: zgoda, próbka, brzmienie, słownik wymowy).
- Przy każdym nagrywaniu: lista „Mikrofon:” (domyślny w systemie albo konkretne urządzenie — kamerka, słuchawki,
  mikrofon pojemnościowy; wybór zapamiętany na tym komputerze), „Sprawdź mikrofon” ze wskaźnikiem poziomu
  („Cicho” / „Dobrze słychać” / „Za głośno”), ten sam wskaźnik w trakcie nagrania. Odłączony mikrofon → nagranie
  z domyślnego z informacją.
- **Wypróbuj na własnym tekście** (po zgodzie): pole tekstu (do 1500 znaków, licznik), „Także z avatarem”
  (wybór twarzy jak w karcie lektora: ujęcie z filmu na kanale albo plik + „Od”/„Do”), przycisk „Przeczytaj
  moim głosem” / „Zrób fragment filmu”, postęp, odtwarzacz ostatniej próby i „Użyty fragment filmu”. Próba nie
  trafia do scenariuszy ani montażu (`<dane>/voice/<kanał>/proba/`, tylko ostatnia).

### Lektor (etap 7) — `/scenariusze/:id/lektor`
- Otwierany przyciskiem „Lektor (Twój głos)” w edytorze scenariusza. Bez dodatku: karta „Dodatek „Głos i avatar””
  (rozmiar, licencja MIT i znak wodny, „Pobierz i zainstaluj”, postęp).
- **Twój głos — zgoda:** „Wylosuj zdanie zgody” → duże zdanie do przeczytania; „Nagraj mikrofonem” (licznik,
  „Zatrzymaj”, odsłuch przed wysłaniem, min. 8 s) albo „Wybierz plik”; „Sprawdź i zapisz zgodę” (postęp; przy
  błędzie — co program usłyszał). Po zgodzie: próbka do klonowania (odtwarzacz, źródło, zgodność %), „Zmień
  próbkę” (mikrofon/plik albo fragment własnego filmu: lista filmów kanału + „Od sekundy”), „Brzmienie i
  wymowa” (suwaki ekspresji i wierności próbce, słownik wymowy „słowo = jak przeczytać”), „Wycofaj zgodę i usuń
  mój głos” z potwierdzeniem.
- **Lektor:** ostrzeżenie przy konspekcie, szacowany czas i liczba fragmentów, „Pokaż, co przeczyta lektor”
  (tekst po rozwinięciu skrótów), „Odsłuch (pierwsze zdania)”, „Przeczytaj cały scenariusz” (postęp z
  pozostałym czasem, anulowanie w zadaniach). Lista lektorów: odtwarzacz, „WAV”, „Napisy (SRT)”, „Otwórz montaż
  (przebitki, XML)” (`/montaz#ciecie-N`), usuń (razem z montażem). Pod spodem przypomnienie o oznaczeniu w
  YouTube Studio.
- **Avatar (eksperyment)** w karcie lektora: pobranie modelu (ok. 4 GB), źródło twarzy „Z filmu na kanale” (lista
  ujęć, w których twórca mówi do kamery, z miniaturą i zakresem; najlepsze zaznaczone) albo „Z pliku”, pola „Od”/„Do”,
  „Podgląd (10 s)” i „Zrób avatar do całego lektora”, odtwarzacz wyniku, „Użyty fragment filmu: …” (część ujęcia bez napisów),
  informacja „Avatar jest na ścieżce V1”.
- Ustawienia → AI i sprzęt: ta sama karta dodatku z „Usuń dodatek”.

### Wiele kanałów (etap 2)
- Przełącznik kanału na górze menu (avatar + nazwa); lista kanałów, „Dodaj kanał”, „Zarządzaj kanałami”.
- Przełączenie przeładowuje wszystkie dane i wraca na Pulpit. Ustawienia → Kanał: lista, przełącz, usuń
  (z potwierdzeniem, kasuje dane kanału).
- „Mój kanał” → sekcja „Twój styl”: opis stylu z ChannelAnalyst w edytowalnych polach, przycisk ponownej analizy.

### Nowości
- Lista z filtrami (okres: 24 h/7 dni/30 dni, tag, źródło, minimalna istotność).
- Element: tytuł (PL tłumaczenie + oryginał w tooltipie), źródło, data, streszczenie, tagi, istotność, link.
- Akcja: „Zrób z tego pomysł” (tworzy pomysł z tym źródłem, opcjonalnie od razu AI rozwija kąt).

### Filmy (zagraniczne)
- Siatka miniatur lub tabela; sortowanie: wybicie / najnowsze / wyświetlenia.
- Plakietka „×4,2 wybicie”, wyświetlenia, wiek, kanał, długość.
- Szczegóły: streszczenie PL, struktura, hook, dlaczego działa, link do YouTube (otwiera przeglądarkę),
  akcje „Zrób z tego pomysł”, „Obserwuj ten kanał”.

### Trendy
- Lista trendów z kierunkiem (Nowy / Rośnie / Stabilny / Słabnie), opisem, mini-wykresem aktywności
  (materiały dziennie przez 28 dni, ostatni tydzień wyróżniony), liczbą materiałów i źródeł, 3 przykładami.
- Szczegóły (`/trendy/:id`): duży wykres, „Dlaczego teraz”, „Pomysły z tego trendu”, filmy i artykuły.
- „Przelicz trendy” — przeliczenie bez pobierania nowych materiałów. Na pulpicie karta „Rosnące trendy” (bez słabnących).

### Mój kanał
- Podsumowanie: liczba filmów, najlepsze formaty, mapa poruszonych tematów (chmura/lista), opis stylu.
- **Twój styl:** „Przeanalizuj mój styl” z paskiem postępu; gdy analiza nie przeczyta żadnego filmu — komunikat
  z powodem (np. blokada napisów przez YouTube) zamiast „Jeszcze nie znamy Twojego stylu”.
- Lista filmów z wynikami względem średniej kanału. Przycisk „Synchronizuj kanał”.
- **Styl montażu (etap 5):** „Przeanalizuj montaż” → opis tempa i 4 liczby (średnie ujęcie, cięcia na minutę,
  typowa pauza, udział mowy) z listą filmów, z których policzono.
- **Co jest na ekranie (etap 6):** opis i pasek udziałów rodzajów ujęć (gadająca głowa, nagranie programu,
  strona / artykuł, grafika, zdjęcie) z typową długością; informacja, czy rozpoznał model, czy reguły
  (z podpowiedzią o modelu „Rozpoznawanie obrazów”).

### Ustawienia (zakładki)
- **Kanał:** link, tematyka, podtematy, słowa kluczowe, ulubione formaty (z wagami), języki wyszukiwania,
  typowa długość, odbiorcy, notatki o stylu; „Przeanalizuj kanał ponownie” (nowa propozycja do porównania).
- **Źródła:** trzy sekcje — *Aktywne*, *Propozycje* (znalezione, czekają: [Włącz] [Ukryj]),
  *Zablokowane*. Przy każdym: plakietka „znalezione automatycznie” / „dodane przez Ciebie”, język,
  ocena + uzasadnienie, status ostatniego pobrania (✓/⚠). Przyciski: „Szukaj nowych źródeł teraz”,
  „+ Dodaj ręcznie” (RSS, subreddit, fraza YouTube, kanał YouTube).
- **AI i sprzęt:** wykryty sprzęt, profil (z opisem w prostych słowach: „Szybkość: średnia, Jakość: wysoka”),
  modele per rola (zaawansowane), pobieranie modeli z postępem, test wydajności. Rola „Rozpoznawanie obrazów
  (opcjonalne)” nie wlicza się do „brakujących modeli”.
- **Harmonogram:** automatyczna analiza (wył./codziennie o…, z datą następnej), limit czasu analizy (dotyczy też ręcznej).
- **YouTube API:** klucz (opcjonalny, pole hasła, „Sprawdź i zapisz”, „Usuń klucz”), pasek zużycia limitu dziś,
  własny dzienny limit programu.
- **Dane:** lokalizacja, eksport/backup, czyszczenie cache.
- **AI i sprzęt → Generator obrazów (etap 5):** wybór modelu z licencją, „Pobierz i zainstaluj (ok. X GB)” z
  postępem, „Usuń dodatek z dysku” z potwierdzeniem.
- **Aplikacja → Aktualizacje programu (etap 5):** wersja, „Sprawdź aktualizacje”, „Pobierz nową wersję”,
  „Zainstaluj i uruchom ponownie”, co nowego; w wersji uruchamianej z kodu — wskazówka „git pull”.

## Kreator pierwszego uruchomienia (4 kroki) — ten sam przy „+ Dodaj kanał”

**Stan w etapie 3** (`/start`, przy dodawaniu kanału `/start?nowy=1`): kolejność zmieniona względem planu —
najpierw AI (analiza kanału potrzebuje modeli): 1. AI na komputerze (sprzęt, Ollama z linkiem do pobrania,
modele z paskiem postępu), 2. link do kanału z postępem analizy, 3. edycja i zatwierdzenie profilu, 4. szukanie
źródeł i pierwsza analiza (można przejść do pulpitu, analiza trwa w tle). Kreator zaczyna od pierwszego
niezrobionego kroku; pokazuje się sam raz, przy pierwszym uruchomieniu bez kanału, potem jest dostępny z listy
„Przygotowanie” na pulpicie. Pominięcie linku (ręczny formularz) — jeszcze nie ma.

1. Witaj + link do Twojego kanału (można pominąć → krótki formularz zamiast analizy).
2. „Tak widzimy Twój kanał”: aplikacja analizuje filmy (~1–3 min, postęp) i pokazuje propozycję profilu
   jako czytelną kartę do poprawienia: tematyka, podtematy (tagi do kliknięcia/usunięcia), ulubione formaty
   (przełączniki z suwakiem „jak często”, np. Tutoriale ●●●, Newsy ●●○, Porównania ●●○, + własny),
   typowa długość, poziom widzów, języki wyszukiwania (np. 🇬🇧 🇩🇪 🇪🇸 🇯🇵 + dodaj), styl. [Zatwierdź].
3. Sprzęt: „Wykryliśmy RTX 5070 12 GB — polecamy profil Średni GPU” + pobranie modeli (pasek postępu,
   rozmiar w GB). Gdy Ollama nie działa/nie jest zainstalowana — jasna instrukcja z przyciskiem „Sprawdź ponownie”.
4. Szukanie źródeł + pierwsza analiza: „Szukam kanałów i stron o Twojej tematyce… znaleziono 27”.
   Można zostawić w tle i oglądać pierwsze wyniki, gdy się pojawiają.

## Wiele kanałów
- Na górze menu bocznego przełącznik profilu (awatar + nazwa kanału ▾) z pozycją „+ Dodaj kanał”.
- Wszystkie ekrany pokazują dane tylko aktywnego profilu. Ustawienia AI/sprzętu są wspólne.
