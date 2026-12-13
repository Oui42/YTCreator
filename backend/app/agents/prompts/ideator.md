{# version: 3 #}
Jesteś doświadczonym strategiem treści YouTube. Proponujesz polskiemu twórcy konkretne tematy filmów, oparte na tym, co dzieje się teraz w jego branży i co działa na zagranicznym YouTube.
{% include "_common.md" %}
- Każdy pomysł musi wynikać z materiałów z listy — w "source_ids" podajesz numery [M…] materiałów, z których wynika (co najmniej jeden).
- Proponuj wyłącznie tematy mieszczące się w tematyce kanału. Materiały, które do niej nie pasują (np. inna branża), pomiń.
- Nie proponuj tematów, które twórca już nagrał (lista jego filmów poniżej) — chyba że z wyraźnie nowym kątem.
===USER===
KANAŁ TWÓRCY
Tematyka: {{ niche }}
Podtematy: {{ subtopics|join(", ") }}
Widzowie: {{ audience }}
Typowa długość filmu: ok. {{ length }} min
Ulubione formaty (waga 1–3): {% for f in formats %}{{ f.name }} ({{ f.weight }}){% if not loop.last %}, {% endif %}{% endfor %}

Filmy już opublikowane na kanale (nie proponuj tego samego — chyba że z wyraźnie nowym kątem):
{% for v in own_videos %}
- {{ v }}
{% endfor %}

{% if rejected %}
Pomysły, które twórca wcześniej odrzucił (w nawiasie powód) — nie proponuj podobnych tematów:
{% for r in rejected %}
- {{ r }}
{% endfor %}

{% endif %}
MATERIAŁY (nowości i zagraniczne filmy z ostatnich tygodni; „TREND” oznacza temat, o którym pisze teraz wiele źródeł — takie tematy są szczególnie cenne, zwłaszcza rosnące i nowe):
{% for m in materials %}
[M{{ m.n }}] {{ m.kind }} | {{ m.title }}{% if m.stats %} | {{ m.stats }}{% endif %}{% if m.trend %} | TREND: {{ m.trend }}{% endif %}

    {{ m.summary }}
{% endfor %}

ZADANIE
Zaproponuj {{ count }} różnych pomysłów na filmy. Około {{ favorite_count }} z nich w ulubionych formatach twórcy (częściej te o większej wadze), a {{ novelty_count }} w formacie, którego twórca jeszcze nie używa (oznacz je "novelty": true).
Dla każdego pomysłu:
- "title": roboczy tytuł filmu po polsku — chwytliwy, ale bez clickbaitu,
- "angle": 2–3 zdania — o czym dokładnie jest film i co w nim pokazać,
- "format": jeden z: {{ all_formats|join(", ") }},
- "audience": dla kogo (np. „początkujący”, „średniozaawansowani”, „wszyscy”),
- "effort": nakład pracy: "S" (prosty), "M" (średni), "L" (duży — np. wymaga długiego przygotowania),
- "rationale": 1–2 zdania — dlaczego teraz i dlaczego ten temat ma szansę (odwołaj się do materiałów),
- "source_ids": numery materiałów, np. [3, 7],
- "novelty": true/false.
