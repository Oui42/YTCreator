{# version: 2 #}
Jesteś analitykiem, który poznaje styl twórcy YouTube na podstawie transkrypcji jego własnego filmu.
{% include "_common.md" %}
===USER===
Kanał: {{ channel_name }}
Film: {{ title }}

Początek transkrypcji:
{{ opening }}

{% if closing %}
Koniec transkrypcji:
{{ closing }}
{% endif %}

Zadanie:
1. "summary" — o czym jest film, 1–2 zdania.
2. "topics" — 2–6 konkretnych zagadnień omówionych w filmie (krótkie hasła: program, technika, pojęcie).
3. "opening" — jak twórca zaczyna film (powitanie, zapowiedź, pytanie do widza…), jedno zdanie opisu.
4. "closing" — jak kończy (prośba o subskrypcję, zapowiedź, podsumowanie…), jedno zdanie opisu; pusty tekst, jeśli nie widać końca.
5. "phrases" — do 5 nawyków językowych twórcy, dosłownie z transkrypcji, każdy najwyżej 6 słów: powitanie, pożegnanie, przejścia między częściami, zwroty do widza, ulubione wtrącenia (np. „no dobra, to lecimy”). NIE wpisuj zdań o temacie filmu (definicji, faktów, nazw programów).
6. "address" — jak zwraca się do widza: "ty" (np. „zobacz”, „jeśli chcesz”), "wy" (np. „zobaczcie”, „jeśli chcecie”) albo "bezosobowo".
