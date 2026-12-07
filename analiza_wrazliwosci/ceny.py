"""Wpisuje reczne ceny odcinkow (w groszach) do plikow kursow. Uruchomic z katalogu glownego projektu:
    python -m analiza_wrazliwosci.wpisz_ceny"""
import glob
import json
import os

FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "zebrane_dane")

# (nr kursu, stacja od, stacja do, {klasa: cena w groszach})
CENY = [
    (5, "Warszawa Wschodnia", "Dęblin", {"2": 2145, "1": 4300}),                 # Górski
    (11, "Kraków Główny", "Miechów", {"2": 1105, "1": 2400}),                    # Beskidy
    (16, "Warszawa Zachodnia", "Żyrardów", {"2": 1500, "1": 2300}),              # Skarbek
    (23, "Łochów", "Małkinia", {"1": 2300}),                                     # Słowacki
    (33, "Bydgoszcz Wschód", "Bydgoszcz Główna", {"1": 2300}),                   # Doker
    (36, "Bochnia", "Kraków Płaszów", {"1": 2300}),                              # Grottger
    (20, "Warszawa Centralna", "Częstochowa Stradom", {"1": 6100}),              # Fredro
    (20, "Częstochowa Stradom", "Opole Główne", {"1": 4200}),
    (20, "Częstochowa Stradom", "Wrocław Główny", {"1": 6000}),
    (20, "Częstochowa", "Opole Główne", {"2": 3100, "1": 4100}),
    (28, "Radom Główny", "Częstochowa Stradom", {"1": 5800}),                    # Bolko
    (28, "Częstochowa Stradom", "Opole Główne", {"1": 4200}),
    (28, "Częstochowa Stradom", "Wrocław Główny", {"1": 6000}),
    (28, "Częstochowa Stradom", "Oława", {"2": 4185, "1": 5900}),
]

wpisano, nieznalezione = 0, []
pliki = {}
for sciezka in sorted(glob.glob(os.path.join(FOLDER, "*.json"))):
    with open(sciezka, encoding="utf-8") as f:
        k = json.load(f)
    pliki[k["meta"]["nr"]] = (sciezka, k)

for nr, od, do, ceny in CENY:
    if nr not in pliki:
        nieznalezione.append(f"brak kursu {nr}")
        continue
    sciezka, k = pliki[nr]
    nazwy = [s["nazwa"] for s in k["meta"]["stacje"]]
    if od not in nazwy or do not in nazwy:
        nieznalezione.append(f"kurs {nr}: nie ma stacji {od} lub {do}")
        continue
    i, j = nazwy.index(od), nazwy.index(do)
    for klasa, gr in ceny.items():
        k["ceny"]["odcinki"][f"{klasa}:{i}-{j}"] = gr
    wpisano += 1
    print(f"{k['meta']['pociag']}: {od} -> {do} {ceny}")

for sciezka, k in pliki.values():
    with open(sciezka, "w", encoding="utf-8") as f:
        json.dump(k, f, ensure_ascii=False)
print(f"wpisano {wpisano} odcinkow z {len(CENY)}")
for n in nieznalezione:
    print("UWAGA:", n)