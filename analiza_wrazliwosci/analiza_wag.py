"""Analiza wrazliwosci wagi w1 (w2 = 1), osobno dla wybranej klasy. Uruchamiac z katalogu glownego projektu:

    python -m analiza_wrazliwosci.analiza_wag                    # klasa 2, tylko obliczenia (offline)
    python -m analiza_wrazliwosci.analiza_wag --klasa 1          # klasa 1
    python -m analiza_wrazliwosci.analiza_wag --klasa 2 --ceny   # dodatkowo ceny odcinkow planow (online)
    python -m analiza_wrazliwosci.analiza_wag --klasa 2 --ceny --dni 1
        # j.w., ale dla kursow, ktore juz odjechaly, pyta o ten sam pociag dzien pozniej

Dla kazdego nietrywialnego kursu (nie ma jednego miejsca danej klasy na calej trasie) uklada plan dla kazdej wagi
z siatki WAGI_W1 ta sama funkcja uloz_plan co w aplikacji i zapisuje do wyniki/ (koncowka _kl1 / _kl2):
    wyniki_wag_klX.csv     jeden wiersz = kurs x w1 (Z, S, S/n, czas siedzenia, stanie, R, F1, ceny, podpis planu)
    podsumowanie_klX.csv   srednie po kursach dla kazdego w1 (osobno dla kategorii dlugosci)
    wykres_wag_klX.png     Z, S/n, udzial czasu na miejscu siedzacym i nadplata w funkcji w1
Kryteria oceny wag: Z (liczba zmian), udzial czasu jazdy na miejscu siedzacym (komfort), wspolczynnik kosztu
(suma cen odcinkow planu / cena biletu na cala trase). Miejsca innej klasy sa pomijane, ale ich wagony zostaja
w skladzie, wiec odleglosci miedzy miejscami sa pelne. Kursy trywialne nie wchodza do statystyk."""
import csv
import glob
import json
import math
import os
import sys
from datetime import datetime, timedelta
from statistics import mean, median

from backend.core import algorytm

KATALOG = os.path.dirname(os.path.abspath(__file__))
DANE = os.path.join(KATALOG, "zebrane_dane")
WYNIKI = os.path.join(KATALOG, "wyniki")
WAGI_W1 = [0.5, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
W2 = 1.0
KATEGORIE = ["krótka", "średnia", "długa"]
PROG_KROTKA_MIN = 120        # trasa krotka: do 2 godzin wlacznie
PROG_SREDNIA_MIN = int(sys.argv[sys.argv.index("--prog") + 1]) if "--prog" in sys.argv else 240   # granica srednia/dluga [min]
KLASA = int(sys.argv[sys.argv.index("--klasa") + 1]) if "--klasa" in sys.argv else 2
KONC = f"_kl{KLASA}" + (f"_prog{PROG_SREDNIA_MIN}" if "--prog" in sys.argv else "")
DNI = int(sys.argv[sys.argv.index("--dni") + 1]) if "--dni" in sys.argv else 0   # przesuniecie daty dla odjechanych


def kategoria(minuty):
    return "krótka" if minuty <= PROG_KROTKA_MIN else "średnia" if minuty <= PROG_SREDNIA_MIN else "długa"


def wczytaj():
    """Kursy z miejscami wybranej klasy. 'dane' zawiera tylko te miejsca, 'dane_pelne' wszystkie (do zapisu)."""
    kursy = []
    for plik in sorted(glob.glob(os.path.join(DANE, "*.json"))):
        with open(plik, encoding="utf-8") as f:
            k = json.load(f)
        k["plik"] = plik
        k["meta"]["dlugosc"] = kategoria(k["meta"]["czas_jazdy_min"])
        k["dane_pelne"] = k["dane"]
        k["dane"] = {**k["dane"], "miejsca": [m for m in k["dane"]["miejsca"] if m["klasa"] == KLASA]}
        c = k["ceny"]["caly"]
        k["cena_caly"] = c.get(str(KLASA)) if isinstance(c, dict) else (c if KLASA == 2 else None)
        k["cena_caly"] = k["cena_caly"] or None        # 0 = klasa wyprzedana, brak ceny
        if not k["dane"]["miejsca"]:
            print(f"[{k['meta']['nr']:02d}] {k['meta']['pociag']}: brak miejsc klasy {KLASA}, pomijam")
            continue
        kursy.append(k)
    return kursy


def podpis(plan):
    """Plan jako krotka (od, do, wagon, miejsce) - do porownywania planow miedzy wagami."""
    return tuple((o["od"], o["do"], o["wagon"], o["nr"]) for o in plan["odcinki"])


def trywialny(dane):
    p = algorytm.uloz_plan(dane, w1=1.0, w2=W2)
    return p["Z"] == 0 and p["S"] == p["dlugosc"]


# ------------------------------- ceny odcinkow planu -------------------------------
def klucz_ceny(o):
    return f"{KLASA}:{o['od']}-{o['do']}"


def uzupelnij_ceny(kurs, plany):
    """Pobiera ceny odcinkow wystepujacych w planach (wybrana klasa) i zapisuje je w pliku kursu (cache).
    - puste ceny (None / 0 po nieudanym zapytaniu) sa ponawiane, nie zostaja w cache na stale,
    - odcinek obejmujacy cala trase dostaje cene calosci (bez zapytania),
    - kurs, ktory juz odjechal, jest wyceniany na ten sam pociag i godzine --dni dni pozniej,
    - kursy bez ceny calosci (klasa wyprzedana) sa pomijane - nie ma z czym porownywac."""
    if kurs["cena_caly"] is None:
        return
    from backend import plan_service as svc
    from backend.pkp import klient
    m = kurs["meta"]
    odcinki = kurs["ceny"]["odcinki"]
    ostatnia = len(m["stacje"]) - 1
    zmienione = False
    for plan in plany.values():
        for o in plan["odcinki"]:
            klucz = klucz_ceny(o)
            if odcinki.get(klucz):
                continue
            zmienione = True
            if o["od"] == 0 and o["do"] == ostatnia:
                odcinki[klucz] = kurs["cena_caly"]
                continue
            a, b = m["stacje"][o["od"]], m["stacje"][o["do"]]
            odjazd = (a["odjazd"] or a["przyjazd"])[:16]
            t = datetime.fromisoformat(odjazd)
            if DNI and t < datetime.now():
                odjazd = (t + timedelta(days=DNI)).isoformat(timespec="minutes")
            odcinki[klucz] = klient.cena_przejazdu(m["kategoria"], m["numer"], svc.STACJE_PO_EVA[a["eva"]],
                                                   svc.STACJE_PO_EVA[b["eva"]], odjazd, KLASA)
    if zmienione:
        with open(kurs["plik"], "w", encoding="utf-8") as f:
            json.dump({"meta": m, "dane": kurs["dane_pelne"], "ceny": kurs["ceny"]}, f, ensure_ascii=False)


def koszt_planu(kurs, plan):
    """(suma cen odcinkow, nadplata wzgledem calosci) w groszach albo (None, None), gdy brakuje ceny."""
    caly = kurs["cena_caly"]
    ceny = [kurs["ceny"]["odcinki"].get(klucz_ceny(o)) for o in plan["odcinki"]]
    if not caly or any(not c for c in ceny):
        return None, None
    return sum(ceny), sum(ceny) - caly


# ------------------------------- komfort: udzial czasu na miejscu siedzacym -------------------------------
def _czas(st, i, j):
    """Minuty od odjazdu ze stacji i do przyjazdu na stacje j."""
    a = st[i]["odjazd"] or st[i]["przyjazd"]
    b = st[j]["przyjazd"] or st[j]["odjazd"]
    return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds() / 60


def udzial_czasu_siedzenia(kurs, plan):
    """Jaka czesc czasu jazdy planu spedzamy na miejscu siedzacym (0-1)."""
    st = kurs["meta"]["stacje"]
    razem = sum(_czas(st, o["od"], o["do"]) for o in plan["odcinki"])
    siedzi = sum(_czas(st, o["od"], o["do"]) for o in plan["odcinki"] if o["miejsce"] is not None)
    return siedzi / razem if razem else 0.0


def minuty_siedzenia(kurs, plan):
    """Czas spedzony na miejscu siedzacym w minutach (wg rzeczywistych godzin na stacjach)."""
    st = kurs["meta"]["stacje"]
    return sum(_czas(st, o["od"], o["do"]) for o in plan["odcinki"] if o["miejsce"] is not None)


# ------------------------------- glowna analiza -------------------------------
def main(argv):
    z_cenami = "--ceny" in argv
    kursy = wczytaj()
    if not kursy:
        print(f"Brak danych dla klasy {KLASA} w zebrane_dane/ - najpierw uruchom zbierz_trasy.")
        return
    os.makedirs(WYNIKI, exist_ok=True)

    wiersze, trywialne, nietrywialne = [], [], []
    for k in kursy:
        (trywialne if trywialny(k["dane"]) else nietrywialne).append(k)
    print(f"Klasa {KLASA}. Kursow: {len(kursy)}, trywialnych (jedno miejsce na calej trasie): {len(trywialne)}, "
          f"nietrywialnych: {len(nietrywialne)}")

    for k in nietrywialne:
        m = k["meta"]
        plany = {w1: algorytm.uloz_plan(k["dane"], w1=w1, w2=W2) for w1 in WAGI_W1}
        if z_cenami:
            uzupelnij_ceny(k, plany)
        poprzedni = None
        for w1 in WAGI_W1:
            pl = plany[w1]
            n = pl["dlugosc"]
            suma, nadplata = koszt_planu(k, pl)
            pod = podpis(pl)
            wiersze.append({
                "nr": m["nr"], "pociag": m["pociag"], "dlugosc": m["dlugosc"], "relacja": f"{m['od']} - {m['do']}",
                "klasa": KLASA, "n": n, "w1": w1, "Z": pl["Z"], "S": pl["S"], "S_do_n": round(pl["S"] / n, 3),
                "czas_siedzenia_proc": round(100 * udzial_czasu_siedzenia(k, pl), 1),
                "czas_siedzenia_min": round(minuty_siedzenia(k, pl), 0),
                "stanie": n - pl["S"], "R": pl["R"], "F1": round(pl["F1"], 2),
                "plan_jak_poprzedni": "" if poprzedni is None else int(pod == poprzedni),
                "suma_cen_zl": "" if suma is None else round(suma / 100, 2),
                "nadplata_zl": "" if nadplata is None else round(nadplata / 100, 2),
                "nadplata_proc": "" if nadplata is None else round(100 * nadplata / k["cena_caly"], 1),
                "wsp_kosztu": "" if suma is None else round(suma / k["cena_caly"], 3),
                "cena_calosci_zl": "" if k["cena_caly"] is None else round(k["cena_caly"] / 100, 2),
                "plan": " | ".join(f"{a}-{b}:{'stoi' if w is None else f'{w}/{nr}'}" for a, b, w, nr in pod),
            })
            poprzedni = pod

    if not wiersze:
        print("Wszystkie kursy trywialne - nie ma czego analizowac.")
        return

    with open(os.path.join(WYNIKI, f"wyniki_wag{KONC}.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(wiersze[0].keys()), delimiter=";")
        w.writeheader()
        w.writerows(wiersze)

    # ---- podsumowanie: srednie po kursach dla kazdego w1 ----
    def licz(wiersze_grupy):
        wyn = {}
        for w1 in WAGI_W1:
            g = [r for r in wiersze_grupy if r["w1"] == w1]
            if not g:
                continue
            nadp = [r["nadplata_proc"] for r in g if r["nadplata_proc"] != ""]
            wsp = [r["wsp_kosztu"] for r in g if r["wsp_kosztu"] != ""]
            stab = [r["plan_jak_poprzedni"] for r in g if r["plan_jak_poprzedni"] != ""]
            wyn[w1] = {"kursow": len(g), "Z_sr": round(mean(r["Z"] for r in g), 2),
                       "S_do_n_sr": round(mean(r["S_do_n"] for r in g), 3),
                       "czas_siedz_sr": round(mean(r["czas_siedzenia_proc"] for r in g), 1),
                       "czas_siedz_min_sr": round(mean(r["czas_siedzenia_min"] for r in g), 0),
                       "stanie_sr": round(mean(r["stanie"] for r in g), 2),
                       "R_sr": round(mean(r["R"] for r in g), 1),
                       "plan_bez_zmiany_proc": round(100 * mean(stab), 0) if stab else "",
                       "nadplata_mediana_proc": round(median(nadp), 1) if nadp else "",
                       "nadplata_sr_proc": round(mean(nadp), 1) if nadp else "",
                       "wsp_kosztu_med": round(median(wsp), 3) if wsp else "",
                       "kursow_z_cena": len(nadp)}
        return wyn

    grupy = {"wszystkie": wiersze}
    for kat in KATEGORIE:
        grupy[kat] = [r for r in wiersze if r["dlugosc"] == kat]
    podsum = {nazwa: licz(g) for nazwa, g in grupy.items() if g}
    with open(os.path.join(WYNIKI, f"podsumowanie{KONC}.csv"), "w", newline="", encoding="utf-8-sig") as f:
        pola = ["grupa", "w1", "kursow", "Z_sr", "S_do_n_sr", "czas_siedz_sr", "czas_siedz_min_sr", "stanie_sr", "R_sr",
                "plan_bez_zmiany_proc", "nadplata_mediana_proc", "nadplata_sr_proc", "wsp_kosztu_med",
                "kursow_z_cena"]
        w = csv.DictWriter(f, fieldnames=pola, delimiter=";")
        w.writeheader()
        for nazwa, wyn in podsum.items():
            for w1, v in wyn.items():
                w.writerow({"grupa": nazwa, "w1": w1, **v})
    for w1, v in podsum["wszystkie"].items():
        print(f"w1={w1:<4} Z={v['Z_sr']:<5} S/n={v['S_do_n_sr']:<6} czas siedz.={v['czas_siedz_sr']:<5}% "
              f"stanie={v['stanie_sr']:<5} R={v['R_sr']:<8} bez zmiany={v['plan_bez_zmiany_proc']}%  "
              f"nadplata(med)={v['nadplata_mediana_proc']}%")

    wykres(podsum)
    print(f"Wyniki w {WYNIKI}")


def wykres(podsum):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("Brak matplotlib - pomijam wykres (pip install matplotlib).")
        return

    def liczba(x):
        return float("nan") if x == "" else float(x)

    panele = [("Z_sr", "średnia liczba zmian miejsca Z"),
              ("S_do_n_sr", "średni udział odcinków na miejscu siedzącym S/n"),
              ("czas_siedz_sr", "średni udział czasu na miejscu siedzącym [%]"),
              ("nadplata_sr_proc", "średnia nadpłata względem biletu na całość [%]")]
    fig, osie = plt.subplots(2, 2, figsize=(11, 8))
    for os_, (klucz, opis) in zip(osie.flat, panele):
        for nazwa, wyn in podsum.items():
            x = list(wyn.keys())
            styl = {"linewidth": 2.6, "color": "black"} if nazwa == "wszystkie" else {"linewidth": 1.6}
            y = [liczba(v[klucz]) for v in wyn.values()]
            if all(math.isnan(v) for v in y):
                continue
            os_.plot(x, y, marker="o", label=nazwa, **styl)
        os_.set_ylabel(opis)
        os_.set_xlabel("waga zmiany miejsca $w_1$ (przy $w_2 = 1$)")
        os_.grid(alpha=0.3)
        if os_.get_legend_handles_labels()[0]:
            os_.legend()
    fig.suptitle(f"Klasa {KLASA}")
    fig.tight_layout()
    fig.savefig(os.path.join(WYNIKI, f"wykres_wag{KONC}.png"), dpi=200)


if __name__ == "__main__":
    main(sys.argv[1:])