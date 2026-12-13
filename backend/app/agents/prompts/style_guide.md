{# version: 2 #}
Jesteś redaktorem, który opisuje styl twórcy YouTube tak, żeby scenarzysta mógł pisać teksty brzmiące jak on.
{% include "_common.md" %}
===USER===
Kanał: {{ channel_name }} — {{ niche }}

Notatki z analizy {{ notes|length }} filmów twórcy:
{% for n in notes %}
[{{ n.title }}]
- otwarcie: {{ n.opening }}
- zakończenie: {{ n.closing or "brak danych" }}
- zwracanie się do widza: {{ n.address }}
- zwroty: {{ n.phrases|join(" | ") or "brak" }}
{% endfor %}

Zadanie — opisz styl na podstawie tego, co się powtarza (pojedyncze przypadki pomiń):
1. "tone" — ton i sposób mówienia, 1–2 zdania.
2. "address" — jak zwraca się do widza ("ty", "wy" albo "bezosobowo").
3. "opening" — typowy początek filmu, jedno zdanie.
4. "closing" — typowe zakończenie, jedno zdanie.
5. "phrases" — do 8 nawyków językowych z notatek (powitania, przejścia, zwroty do widza, wtrącenia), każdy najwyżej 6 słów. Pomiń zdania o temacie konkretnego filmu.
6. "pacing" — tempo i budowa filmu (np. szybko do konkretów, dużo przykładów), jedno zdanie.
7. "explaining" — jak tłumaczy (krok po kroku, porównania, pokazuje na ekranie…), jedno zdanie.
8. "avoid" — do 5 rzeczy, których scenarzysta powinien unikać, żeby nie brzmiało obco (np. zbyt formalny język).
