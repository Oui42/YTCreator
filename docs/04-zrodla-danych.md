# 04 — Źródła danych

Każdy kolektor implementuje `async def collect(source: Source, since: datetime) -> list[RawItem]`,
ma własny limit zapytań, cache HTTP (ETag/Last-Modified), timeout i ponowienia z backoffem.
Błąd kolektora zapisuje się w `source.last_error` i nie przerywa przebiegu.
Wszystkie żądania wysyłają neutralny `User-Agent` aplikacji (bez danych użytkownika).

## YouTube

Dwie ścieżki — aplikacja ma działać także **bez klucza API**.

| Potrzeba | Z kluczem (YouTube Data API v3) | Bez klucza |
|---|---|---|
| Wyszukiwanie po frazie | `search.list` (**100 jednostek** za wywołanie!) | `yt-dlp "ytsearch20:fraza"` (flat: tytuł, kanał, wyświetlenia — **bez dat**; `ytsearchdate` nie działa) |
| Nowe filmy obserwowanych kanałów | `playlistItems.list` na playliście „uploads” (1 jedn.) | RSS: `https://www.youtube.com/feeds/videos.xml?channel_id=…` (ostatnie 15 filmów, darmowe) |
| Statystyki filmów | `videos.list` do 50 ID naraz (1 jedn.) | `yt-dlp --dump-json` (wolniej) |
| Średnie kanału (do outlier score) | `channels.list` + ostatnie uploady | yt-dlp na liście uploadów |
| Kanał użytkownika | jak wyżej | jak wyżej |
| Transkrypcje | API nie daje cudzych napisów; przy wielu zapytaniach YouTube czasowo blokuje napisy dla IP (`IpBlocked`, 429 — także przez yt-dlp) | `youtube-transcript-api`; po blokadzie 30 min przerwy (`youtube.captions_blocked`), zapas: rozpoznawanie mowy z audio (audio pobiera się normalnie) |

**Stan etapu 1 (bez klucza):** RSS kanału jest głównym źródłem (data, wyświetlenia, opis, miniatura —
ok. 0,3 s/kanał). yt-dlp służy do: rozpoznania kanału z linku, listy filmów kanału twórcy
(`/channel/<id>/videos`, flat, ~1 s), wyszukiwania (~1,3 s) i szczegółów wybranych filmów (~1,3 s/film:
długość, polubienia, komentarze, pełny opis). Transkrypcje: `youtube-transcript-api` 1.x (`list` + `fetch`),
preferowany język filmu, potem ręczne napisy, potem automatyczne. Outlier: `views / (mediana RSS kanału ×
min(1, √(wiek_dni/14)))`. Na maszynach z inspekcją TLS potrzebny `truststore` (wstrzykiwany przy starcie).

**Stan etapu 3 (opcjonalny klucz, `collectors/youtube_api.py`):** klucz twórcy w Ustawienia → YouTube API
(sprawdzany wywołaniem za 1 jednostkę). Z kluczem: do 10 pierwszych wyszukiwań w odkrywaniu źródeł idzie przez
`search.list` (filmy z 90 dni, `relevanceLanguage`), reszta przez yt-dlp; szczegóły wybranych filmów hurtem przez
`videos.list` (50 filmów = 1 jednostka), brakujące przez yt-dlp. Licznik zużycia w bazie (dzień wg czasu
pacyficznego — wtedy Google odnawia limit), własny limit programu (domyślnie 10 000). Po wyczerpaniu albo błędzie
klucza program wraca do ścieżki bez klucza.

- Dzienny limit API: domyślnie 10 000 jednostek → budżetować: wyszukiwania (drogie) ograniczyć do kilkunastu fraz
  dziennie, resztę robić przez RSS + `videos.list`. Licznik zużycia w ustawieniach.
- `outlier_score ≈ views / mediana_views_ostatnich_N_filmów_kanału`, skorygowane o wiek filmu
  (wyświetlenia/dzień w pierwszych dniach). Filmy < 24 h traktować ostrożnie.
- Brak napisów → opcjonalny ASR (faster-whisper na CPU, int8) na samym dźwięku pobranym przez yt-dlp — dla
  najlepszych filmów z analizy, limit wg profilu sprzętowego (1–8 na analizę), tylko pierwsze 20 min; plik audio
  kasowany od razu. Domyślnie wyłączony; model (75–1500 MB) pobierany z Hugging Face na żądanie.
- yt-dlp aktualizuje się często (YouTube zmienia stronę) — program raz dziennie sprawdza PyPI i pobiera nowszą
  wersję (sprawdzenie SHA-256), która działa po ponownym uruchomieniu; można to wyłączyć w Ustawienia → Aplikacja.
- Dodatek „Głos i avatar” (etap 7, na żądanie): Python z python.org, PyTorch z download.pytorch.org (cu128),
  pakiety z PyPI, Chatterbox jako archiwum przypiętego commita z GitHuba (resemble-ai/chatterbox), modele z
  Hugging Face (ResembleAI/chatterbox, TMElyralab/MuseTalk, stabilityai/sd-vae-ft-mse, openai/whisper-tiny) i
  wagi wykrywania twarzy `face_alignment` (adrianbulat.com). Próbka głosu z własnego filmu twórcy: sam dźwięk
  przez yt-dlp (jak przy ASR), z niego 20 s od wskazanej sekundy. Nic z głosu ani tekstów nie jest wysyłane.
- Styl montażu (etap 5, na kliknięcie): z kilku **własnych** filmów twórcy pobierany jest mały strumień obrazu
  (240p, bez dźwięku) i osobno dźwięku; YouTube podaje je osobno i bywa, że odmawia jednego formatu (HTTP 403),
  więc program próbuje kolejnych (najpierw HLS). Pliki są w katalogu tymczasowym i kasowane po analizie.
- Styl wizualny (etap 6): z tych samych pobranych plików program wyciąga po jednej klatce na ujęcie (do 40 na
  film) i rozpoznaje rodzaj ujęcia lokalnym modelem z obrazem; klatki nie są zapisywane na dysku.
- Zrzuty stron do przebitek (etap 6, na kliknięcie „Dobierz przebitki”): tylko strony z listy „Źródła” danego
  scenariusza (bez stron z filmami — YouTube, Vimeo, TikTok), w ukrytym Edge na czystym, tymczasowym profilu.
  Baner cookies: program klika „odrzuć / tylko niezbędne”, jeśli go znajdzie, i ukrywa pozostałe nakładki.
  Strony, które sprawdzają, czy odwiedza je człowiek, oraz płatne lub zablokowane strony **nie są obchodzone** —
  trafiają na listę „do zrobienia ręcznie”. Na zrzucie zawsze pasek z nazwą i adresem strony (prawo cytatu).
- Filmy ze źródeł jako przebitki (etap 6, decyzja twórcy): tylko filmy z listy „Źródła” scenariusza. yt-dlp
  pobiera metadane (tytuł, kanał, rozdziały, „najczęściej odtwarzane” fragmenty), a sam obraz (H.264 MP4, bez
  dźwięku) raz na montaż do `<dane>/broll/<id>/videos/`; kasowany razem z montażem. Na ekranie zawsze pasek
  „kanał · youtu.be/…”, a linki trafiają na listę „Źródła do opisu filmu”.
- GitHub (etap 5): publiczna lista wydań `Oui42/YTCreator` — tylko po kliknięciu „Sprawdź aktualizacje”.
- Szanować ToS: tylko dane publiczne, umiarkowane tempo; wideo pobierane tylko do analizy stylu własnych filmów
  twórcy i do przebitek z filmów, które sam podał w źródłach (z linkiem); audio wyłącznie do lokalnej
  transkrypcji, opcjonalnie, z wyłącznikiem. Transkrypcje służą do analizy, scenariusze nie mogą kopiować
  cudzych tekstów — prompt pisarza wymaga własnych sformułowań.

## Odkrywanie źródeł (domyślna ścieżka)

Twórcy zwykle nie mają listy źródeł — aplikacja znajduje je sama (agent SourceScout, `03-agenci-ai.md`).
Odkrywanie korzysta z tych samych kolektorów (yt-dlp search, YouTube RSS, Reddit, autodetekcja RSS na
stronach) i tych samych limitów. Wyszukiwania wykonywane są w każdym języku z `search_languages` profilu
(dla profilu testowego: en, de, es, ja), frazy tłumaczone przez `fast` i zapisywane do edycji.
Japoński: słowa kluczowe i tytuły w CJK — embeddingi muszą być wielojęzyczne (bge-m3 radzi sobie z JA).

## Katalog startowy (tylko podpowiedź dla odkrywania)

Od etapu 4 katalog (`collectors/catalog.py`) obejmuje też inne nisze: gaming, tech/sprzęt, kulinaria,
foto/film, produkcję muzyki i programowanie (strony PL i EN), arXiv (cs.GR, cs.CV — feed bywa pusty w weekendy,
stąd `may_be_empty`) i wydania z GitHuba (ComfyUI, Krita). Wszystkie wpisy są oceniane embeddingami względem
profilu, więc strony z innych nisz same spadają na koniec. Strony bez działającego feedu zostały usunięte
(sprawdzone 2026-12-13).

### Grafika komputerowa

Poniższe źródła to kandydaci dla profili o tematyce graficznej — przechodzą normalną ocenę SourceScout.
Dla profilu testowego (Blender/3D, Photoshop/2D, AI w grafice) najwyżej oceniane powinny być źródła z tych
obszarów; silniki gier, Houdini, Maya, Substance, VFX — niżej.

RSS/Atom (adresy feedów zweryfikować przy implementacji — mogły się zmienić):
- **Blender:** blender.org (news, developer blog `code.blender.org`), BlenderNation
- **Branża CG/VFX/gamedev:** 80 Level, CG Channel, CGSociety/CG Spectrum blogi, befores & afters, fxguide
- **Producenci:** Adobe Blog (Creative Cloud), Unreal Engine blog, Unity blog, Maxon (Cinema 4D/ZBrush/Redshift),
  SideFX (Houdini), Autodesk (Maya/3ds Max), Foundry (Nuke, Mari), Adobe Substance 3D, Epic/Quixel, Affinity
- **AI w grafice:** blogi Stability AI, Black Forest Labs, Runway; Hugging Face blog (filtrowany słowami kluczowymi)
- **Polskie:** do uzupełnienia z użytkownikiem (otwarte pytanie)

Reddit (JSON bez logowania, `https://www.reddit.com/r/<sub>/top.json?t=week`, max ~1 żądanie/2 s; jeśli
Reddit zablokuje dostęp anonimowy → OAuth „script app” opcjonalnie w ustawieniach):
`r/blender`, `r/computergraphics`, `r/3Dmodeling`, `r/photoshop`, `r/StableDiffusion`,
`r/GraphicDesign`, `r/comfyui`, `r/DigitalPainting`, `r/vfx`, `r/Substance3D`, `r/unrealengine`,
`r/Houdini`, `r/Maya`, `r/ZBrush`. Dodatkowo subreddity znalezione wyszukiwarką Reddita po słowach kluczowych.

Hacker News (Algolia API, `hn.algolia.com/api/v1/search_by_date?query=…`) — filtr słów kluczowych
(rendering, Blender, Gaussian splatting, shader, GPU…).

Opcjonalnie / później:
- **Google Trends** — brak oficjalnego darmowego API; biblioteki nieoficjalne są niestabilne → tylko jako
  opcjonalny, wyłączany kolektor, jego błędy nie mogą psuć przebiegu.
- **ArtStation / Behance** — trendy wizualne (tylko jeśli jest legalny feed/API).
- **GitHub trending / releases** — nowe narzędzia open source (np. releases Blendera, dodatków).
- **arXiv (cs.GR)** — nowe techniki (Gaussian splatting, NeRF, neural rendering) — dobre na „co nadchodzi”.

## Przetwarzanie tekstu

- Ekstrakcja treści artykułu: `trafilatura` (jeśli feed ma tylko zajawkę), z limitem długości.
- Wykrywanie języka: `lingua`/`fasttext` lub prosty heurystyczny — tylko by wiedzieć, czy tłumaczyć.
- Normalizacja URL (usuwanie `utm_*`), hash do deduplikacji.
