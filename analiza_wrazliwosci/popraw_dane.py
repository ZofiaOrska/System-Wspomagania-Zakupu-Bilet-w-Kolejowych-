"""Reczne poprawki danych kursow. Uruchomic z katalogu glownego projektu:
    python -m analiza_wrazliwosci.popraw_dane"""
import glob
import json
import os

FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "zebrane_dane")

# stacje, na ktorych nie mozna kupic biletu na odcinek, wiec zmiana miejsca jest niemozliwa (klucz: nr kursu)
ZAKAZ_ZMIANY = {20: ["Kochanowice"],      # Fredro
                28: ["Kochanowice"]}      # Bolko

# reczne ceny odcinkow w groszach: (nr kursu, stacja od, stacja do, {klasa: cena})
CENY_ODCINKOW = [(21, "Poznań Główny", "Gniezno", {"1": 2600, "2": 1102})]    # Pomorzanin

for sciezka in sorted(glob.glob(os.path.join(FOLDER, "*.json"))):
    with open(sciezka, encoding="utf-8") as f:
        k = json.load(f)
    nr, pociag = k["meta"]["nr"], k["meta"]["pociag"]
    nazwy = k["dane"]["stacje"]
    zmiana = False
    for st in ZAKAZ_ZMIANY.get(nr, []):
        i = nazwy.index(st)
        k["dane"]["zmiana_mozliwa"][i] = False
        zmiana = True
        print(f"{pociag}: zmiana miejsca zablokowana na stacji {st} (indeks {i})")
    for kn, od, do, ceny in CENY_ODCINKOW:
        if kn != nr:
            continue
        i, j = nazwy.index(od), nazwy.index(do)
        for klasa, gr in ceny.items():
            k["ceny"]["odcinki"][f"{klasa}:{i}-{j}"] = gr
            print(f"{pociag}: cena {klasa}:{i}-{j} ({od} -> {do}) = {gr / 100:.2f} zl")
        zmiana = True
    if zmiana:
        with open(sciezka, "w", encoding="utf-8") as f:
            json.dump(k, f, ensure_ascii=False)