"""Wypisuje kursy i odcinki planow, dla ktorych brakuje ceny (klasa z --klasa, domyslnie 2).
Uruchamiac z katalogu glownego projektu, po analizie z --ceny:
    python -m analiza_wrazliwosci.braki_cen --klasa 2"""
from backend.core import algorytm
from analiza_wrazliwosci import analiza_wag as a

for k in a.wczytaj():
    m, st = k["meta"], k["meta"]["stacje"]
    opis = f"{m['pociag']}, {m['od']} -> {m['do']}, odjazd {m['odjazd'].replace('T', ' ')}"
    if k["cena_caly"] is None:
        print(f"- BRAK CENY CALOSCI: {opis}")
        continue
    if a.trywialny(k["dane"]):
        continue
    braki = set()
    for w1 in a.WAGI_W1:
        for o in algorytm.uloz_plan(k["dane"], w1=w1, w2=a.W2)["odcinki"]:
            if not k["ceny"]["odcinki"].get(a.klucz_ceny(o)):
                braki.add((o["od"], o["do"]))
    if braki:
        print(f"- {opis}")
        for od, do in sorted(braki):
            godz = (st[od]["odjazd"] or st[od]["przyjazd"])[11:16]
            print(f"    odcinek: {st[od]['nazwa']} ({godz}) -> {st[do]['nazwa']}")
print("koniec")