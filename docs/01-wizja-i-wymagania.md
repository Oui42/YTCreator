# 01 — Wizja i wymagania

## Problem

Twórca małego/średniego kanału po kilku filmach traci pomysły i energię. Śledzenie nowości (premiery narzędzi,
aktualizacje Blendera/Adobe/Unreala, nowe techniki, viralowe tutoriale zagraniczne) zajmuje godziny, a potem
i tak trzeba wymyślić, *co z tego zrobić na własnym kanale* i napisać scenariusz.

## Cel produktu

Aplikacja, która codziennie (lub na żądanie) robi research za twórcę i odpowiada na trzy pytania:

1. **Co się dzieje?** — nowości, trendy, popularne zagraniczne filmy w tematyce kanału.
2. **O czym mógłbym nagrać?** — lista konkretnych propozycji tematów, uzasadnionych danymi i dopasowanych
   do tego, co już jest na kanale (bez powtórek, z wykorzystaniem luk).
3. **Jak to opowiedzieć?** — na kliknięcie: scenariusz filmu w Markdown, który można edytować i eksportować.

Wszystko lokalnie, za darmo w eksploatacji, na sprzęcie użytkownika.

## Użytkownik

- **Docelowo każdy twórca YouTube**, w dowolnej niszy i języku. Dodaje swój kanał, a aplikacja się do niego
  dopasowuje. Nie musi być programistą ani znać żadnych źródeł — aplikacja znajduje je sama.
- **Pierwszy użytkownik i profil testowy:** polski twórca o grafice komputerowej (Blender/3D, Photoshop/2D,
  AI w grafice), formaty: tutoriale, newsy, porównania, filmy do 10 min.
- Konsekwencja: tematyka, słowa kluczowe, języki, formaty, źródła i styl są danymi profilu kanału,
  nigdy kodem. Szablony nisz (np. „grafika komputerowa”) są tylko punktem startowym dla odkrywania źródeł.

## Słownik

| Pojęcie | Znaczenie |
|---|---|
| Profil kanału | Kanał twórcy + tematyka, słowa kluczowe, język kanału, języki wyszukiwania, preferowane formaty, styl, odbiorcy |
| Odkrywanie źródeł | Automatyczne wyszukiwanie kanałów YouTube, stron i społeczności pasujących do profilu |
| Źródło | Miejsce pobierania danych (kanał RSS, subreddit, zapytanie YouTube, kanał YT obserwowany) |
| Materiał (item) | Pojedynczy artykuł, post albo film pobrany ze źródła |
| Trend | Temat/klaster, którego popularność rośnie w czasie (wiele materiałów, rosnące wskaźniki) |
| Pomysł (topic idea) | Propozycja filmu: tytuł roboczy, kąt, uzasadnienie, źródła, ocena |
| Scenariusz | Dokument Markdown z konspektem i tekstem filmu, wersjonowany |
| Przebieg (run) | Jedno uruchomienie pipeline'u analizy |
| Profil sprzętowy | Zestaw ustawień modeli dopasowany do CPU/RAM/GPU |

## Wymagania funkcjonalne

### F1. Profil kanału i konfiguracja startowa
- F1.1 Dodanie kanału przez link (formaty `/channel/UC…`, `/@handle`, `/c/…`, link do filmu) → rozpoznanie
  `channel_id`.
- F1.2 **Automatyczny profil:** aplikacja analizuje filmy kanału i proponuje tematykę, słowa kluczowe,
  język kanału, preferowane formaty (np. tutorial / news / porównanie), typową długość, poziom widzów i styl.
  Twórca zatwierdza lub poprawia — wszystkie pola edytowalne.
- F1.3 Kanał bez filmów albo bez linku → krótki formularz (tematyka, formaty, języki) zamiast analizy.
- F1.4 **Języki wyszukiwania** — lista per profil (domyślna sugestia: angielski + najpopularniejsze języki
  niszy, np. niemiecki, hiszpański, japoński); twórca dodaje/usuwa.
- F1.5 **Preferowane formaty** — lista per profil z wagami (wpływa na ranking pomysłów i domyślny format
  scenariusza); można dopisać własny format.
- F1.6 **Wiele profili kanałów** — od początku w modelu danych; przełącznik profilu w UI (etap 2).
  Każdy profil ma osobne źródła, materiały, pomysły i scenariusze.
- F1.7 Wykrycie sprzętu, wybór/pobranie modeli (wspólne dla wszystkich profili).

### F1A. Automatyczne odkrywanie źródeł
- F1A.1 Twórca nie musi znać żadnych źródeł. Na podstawie profilu aplikacja **sama znajduje**:
  zagraniczne kanały YouTube z tej tematyki (w każdym języku wyszukiwania), strony/blogi z kanałami RSS,
  społeczności (subreddity), ewentualnie repozytoria/feedy producentów narzędzi.
- F1A.2 Każde znalezione źródło ma ocenę dopasowania i krótkie uzasadnienie („publikuje 2×/tydz.,
  12 z ostatnich 15 filmów o Blenderze”). Najlepsze są włączane automatycznie, reszta czeka jako propozycje.
- F1A.3 Twórca widzi źródła oznaczone „znalezione automatycznie”, może je wyłączyć, zablokować („nie pokazuj
  więcej”) albo dodać własne ręcznie.
- F1A.4 Odkrywanie powtarza się okresowo (np. przy co którymś przebiegu): nowe kanały, wygasłe źródła
  (brak publikacji > 90 dni) są wyłączane, źródła, które nigdy nie dają trafnych materiałów, tracą ocenę.
- F1A.5 Katalogi startowe nisz (np. „grafika komputerowa”) to tylko podpowiedź dla odkrywania, nie stała lista.

### F2. Analiza nowości
- F2.1 Pobieranie artykułów z RSS/Atom, wpisów z Reddita i Hacker News według profilu.
- F2.2 Deduplikacja (ten sam news z wielu serwisów = jeden temat z wieloma źródłami).
- F2.3 Streszczenie po polsku (2–4 zdania) + tagi + ocena istotności dla kanału (0–100).
- F2.4 Widok listy nowości z filtrami (okres, tag, źródło, istotność).

### F3. Analiza zagranicznych filmów YouTube
- F3.1 Wyszukiwanie najnowszych filmów po słowach kluczowych we wszystkich językach wyszukiwania profilu
  (frazy tłumaczone automatycznie, edytowalne)
  i śledzenie listy obserwowanych kanałów.
- F3.2 Metadane: tytuł, kanał, data, wyświetlenia, polubienia, komentarze, długość, miniatura.
- F3.3 Wskaźnik „wybicia” (outlier score): wyświetlenia względem typowych wyników danego kanału
  i względem wieku filmu — to lepszy sygnał niż surowe wyświetlenia.
- F3.4 Pobranie transkrypcji (napisy) i streszczenie: o czym jest, struktura, hook, co jest wartością.
- F3.5 Opcjonalnie: analiza tytułów/miniatur (wzorce), najczęstsze pytania z komentarzy.

### F4. Trendy
- F4.1 Grupowanie materiałów w klastry tematyczne (embeddingi) i liczenie dynamiki w czasie.
- F4.2 Lista trendów: nazwa, opis, wykres aktywności, przykładowe materiały, kierunek (↑/→/↓).

### F5. Analiza kanału użytkownika
- F5.1 Pobranie listy filmów z kanału (tytuły, opisy, statystyki, transkrypcje jeśli dostępne).
- F5.2 Mapa tematów już poruszonych, najlepiej działające formaty, styl wypowiedzi (do scenariuszy).
- F5.3 Odświeżanie na żądanie i automatycznie przy przebiegu.

### F6. Propozycje tematów
- F6.1 Generowanie listy pomysłów (np. 10–20 na przebieg) łączących nowości, trendy, wybicia i luki kanału.
- F6.2 Każdy pomysł: tytuł roboczy, kąt/hook, dla kogo, format (z preferowanych formatów profilu — przewagę
  mają formaty, które twórca lubi; inne pojawiają się rzadziej jako „spróbuj czegoś nowego”),
  szacowany nakład pracy, uzasadnienie, **linki do źródeł**, ocena (aktualność, potencjał, dopasowanie,
  unikalność), ostrzeżenie o podobieństwie do istniejących filmów kanału.
- F6.3 Akcje: ★ zapisz, ✕ odrzuć (z opcjonalnym powodem — uczy ranking), „Więcej takich”, „Generuj scenariusz”.
- F6.4 Ręczne dodanie własnego pomysłu (też można z niego wygenerować scenariusz).

### F7. Scenariusze
- F7.1 Generowanie na żądanie z pomysłu; wcześniej krótki formularz opcji: długość filmu, format, ton,
  poziom odbiorcy, dodatkowe uwagi.
- F7.2 Struktura: tytuł(y) do wyboru, hook (pierwsze 15–30 s), konspekt, sekcje z tekstem do przeczytania
  i wskazówkami ekranowymi (B-roll, zrzuty, kroki w programie), CTA, propozycje miniatury, opis i tagi,
  lista źródeł do weryfikacji.
- F7.3 Styl dopasowany do kanału użytkownika (na podstawie transkrypcji jego filmów, jeśli dostępne).
- F7.4 Generowanie strumieniowe (tekst pojawia się na bieżąco), z możliwością przerwania.
- F7.5 Edytor Markdown z podglądem, autozapisem, historią wersji i porównaniem wersji.
- F7.6 Akcje AI na zaznaczonym fragmencie: „przepisz”, „skróć”, „rozwiń”, „bardziej potocznie”,
  „wygeneruj ponownie tę sekcję”. Wynik jako propozycja do akceptacji, nie nadpisanie.
- F7.7 Eksport: `.md`, kopiuj do schowka, (później) `.docx`/PDF i tryb promptera.

### F8. Przebiegi i harmonogram
- F8.1 Ręczne „Odśwież analizę” + opcjonalny harmonogram (np. codziennie o 7:00).
- F8.2 Panel zadań: co się dzieje, postęp, czas, błędy, możliwość anulowania.
- F8.3 Przebieg przyrostowy — nie przetwarzamy ponownie materiałów już przeanalizowanych.

### F9. Ustawienia
- F9.1 Profil sprzętowy (auto + ręczna zmiana), modele per rola agenta, długość kontekstu.
- F9.2 Klucz YouTube Data API (opcjonalny), limity, częstotliwość.
- F9.3 Zarządzanie źródłami, słowami kluczowymi, obserwowanymi kanałami.

## Wymagania niefunkcjonalne

| ID | Wymaganie |
|---|---|
| N1 | Działa w pełni offline poza pobieraniem danych publicznych. Brak telemetrii. |
| N2 | Działa na CPU-only z 16 GB RAM (wolniej, mniejsze modele); optymalnie na GPU 8 GB+. |
| N3 | UI responsywne nawet podczas pracy LLM (praca w tle, kolejka). |
| N4 | Przebieg analizy na profilu „Średni GPU” w rozsądnym czasie (cel: < 20 min dla ~150 materiałów). |
| N5 | Odporność: błąd jednego źródła nie przerywa przebiegu; ponowienia z backoffem. |
| N6 | Szanowanie limitów i regulaminów serwisów (patrz `04-zrodla-danych.md`). |
| N7 | Dane w jednym katalogu użytkownika (łatwy backup), SQLite. |
| N8 | Interfejs po polsku, dostępny (kontrast, klawiatura), czytelny na ekranie 1366×768+. |
| N9 | Instalacja możliwie prosta dla nietechnicznej osoby (docelowo jeden instalator / skrypt startowy). |

## Poza zakresem (na teraz)

- Publikowanie na YouTube, edycja wideo, generowanie miniatur obrazem (może później — Stable Diffusion/Flux lokalnie).
- Chmurowe modele AI.
- Wielu użytkowników / konta / synchronizacja.
