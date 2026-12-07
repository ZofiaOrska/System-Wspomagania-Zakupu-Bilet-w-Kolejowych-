"""Zbieranie danych do analizy wag. Uruchamiac z katalogu glownego projektu:

    python -m analiza_wrazliwosci.zbierz_trasy           # wszystkie kursy, od najwczesniejszego odjazdu
    python -m analiza_wrazliwosci.zbierz_trasy 3 17      # tylko kursy o podanych numerach
    python -m analiza_wrazliwosci.zbierz_trasy --ponow   # nadpisz juz zebrane pliki

Dla kazdego kursu powstaje plik zebrane_dane/<nr>_<pociag>.json z danymi w tej postaci, w jakiej pobiera je
aplikacja (plan_service.zbierz_dane), plus metadane i ceny calego przejazdu w klasie 1 i 2.
Kursy sa zbierane wg czasu odjazdu, bo po odjezdzie PKP nie podaje juz miejsc."""
import json
import os
import sys
import time
from datetime import datetime

from backend import plan_service as svc
from backend.pkp import PKPError

KATALOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "zebrane_dane")
OPCJE = {"klasy": {1, 2}}

D = "2026-12-06"

# (nr, kategoria dlugosci, stacja od, stacja do, odjazd, numer pociagu, nazwa)
# Kategoria wg czasu jazdy: krotka <= 1h30, srednia 1h30-3h30, dluga > 3h30.
TRASY = [
    (3, "średnia", "Warszawa Centralna", "Białystok", f"{D}T14:53", 146, "Wigry"),
    (4, "średnia", "Rzeszów Główny", "Kraków Główny", f"{D}T16:44", 3603, "Wyspiański"),
    (5, "średnia", "Warszawa Centralna", "Lublin Główny", f"{D}T16:41", 8202, "Górski"),
    (6, "średnia", "Szczecin Główny", "Poznań Główny", f"{D}T18:31", 8610, "Merkury"),
    (7, "średnia", "Katowice", "Wrocław Główny", f"{D}T18:55", 3600, "Siemiradzki"),
    (8, "średnia", "Wrocław Główny", "Katowice", f"{D}T16:10", 8306, "Zefir"),
    (9, "średnia", "Warszawa Centralna", "Katowice", f"{D}T14:04", 107, "Sobieski"),
    (10, "średnia", "Poznań Główny", "Warszawa Centralna", f"{D}T15:27", 8112, "Podlasiak"),
    (11, "średnia", "Kraków Główny", "Warszawa Centralna", f"{D}T18:04", 4161, "Beskidy"),
    (12, "średnia", "Warszawa Centralna", "Gdańsk Główny", f"{D}T13:01", 1514, "Żeglarz"),
    (13, "średnia", "Wrocław Główny", "Toruń Główny", f"{D}T14:54", 6118, "Niegocin"),
    (14, "średnia", "Warszawa Centralna", "Poznań Główny", f"{D}T15:32", 2704, "Zielonogórzanin"),
    (15, "średnia", "Toruń Główny", "Wrocław Główny", f"{D}T17:47", 1614, "Mamry"),
    (16, "średnia", "Warszawa Centralna", "Katowice", f"{D}T18:20", 5425, "Skarbek"),
    (17, "długa", "Kraków Główny", "Warszawa Centralna", f"{D}T15:33", 3532, "Orłowicz"),
    (18, "długa", "Warszawa Centralna", "Wrocław Główny", f"{D}T14:12", 1628, "Mickiewicz"),
    (19, "długa", "Warszawa Centralna", "Kraków Główny", f"{D}T14:08", 5326, "Sienkiewicz"),
    (20, "długa", "Warszawa Centralna", "Wrocław Główny", f"{D}T13:20", 1642, "Fredro"),
    (21, "długa", "Wrocław Główny", "Gdynia Główna", f"{D}T17:00", 6508, "Pomorzanin"),
    (23, "długa", "Wrocław Główny", "Białystok", f"{D}T13:35", 6520, "Słowacki"),
    (24, "długa", "Gdynia Główna", "Kraków Główny", f"{D}T10:43", 5360, "Witkacy"),
    (25, "długa", "Kołobrzeg", "Przemyśl Główny", f"{D}T08:13", 8310, "KossakDl"),
    (26, "długa", "Świnoujście", "Kraków Główny", f"{D}T13:15", 8302, "ChelmonskiDl"),
    (27, "średnia", "Warszawa Centralna", "Kielce Główne", f"{D}T16:16", 5324, "Żeromski"),
    (28, "długa", "Radom Główny", "Wrocław Główny", f"{D}T13:49", 2602, "Bolko"),
    (29, "długa", "Warszawa Centralna", "Gdynia Główna", f"{D}T17:01", 1516, "GeneralKruszewski"),
    (30, "długa", "Kraków Główny", "Poznań Główny", f"{D}T14:17", 38106, "Osterwa"),
    (31, "długa", "Poznań Główny", "Kraków Główny", f"{D}T15:43", 73102, "Pulaski"),
    (32, "długa", "Katowice", "Gdańsk Główny", f"{D}T08:42", 45102, "Flisak"),
    (33, "długa", "Katowice", "Gdańsk Główny", f"{D}T13:34", 4522, "Doker"),
    (34, "długa", "Lublin Główny", "Kraków Główny", f"{D}T14:39", 2302, "Jadwiga"),
    (35, "krótka", "Wrocław Główny", "Poznań Główny", f"{D}T20:03", 3830, "Ślązak"),
    (36, "krótka", "Tarnów", "Katowice", f"{D}T19:05", 3604, "Grottger")]


def sciezka(nr, numer, nazwa):
    return os.path.join(KATALOG, f"{nr:02d}_{numer}_{nazwa}.json")


def znajdz_kategorie(od, do, odjazd, numer):
    """Kategoria PKP (TLK/IC) kursu: z wyszukiwarki, po numerze pociagu i godzinie odjazdu."""
    for t in svc.szukaj_polaczen(od, do, odjazd[:10], odjazd[11:16]):
        if t["numer"] == numer and t["odjazd"].replace(" ", "T") == odjazd:
            return t["kategoria"], t["czas_jazdy_min"]
    return None, None


def zbierz(wpis):
    nr, dlugosc, od, do, odjazd, numer, nazwa = wpis
    kategoria, czas_min = znajdz_kategorie(od, do, odjazd, numer)
    if not kategoria:
        raise PKPError(f"Wyszukiwarka nie zwrocila pociagu {numer} {nazwa} o {odjazd}.")
    p = (kategoria, numer, od, do, odjazd)
    tr = svc.trasa_stacje(p)
    t0 = time.time()
    dane = svc.zbierz_dane(p, tr["stacje"], OPCJE,
                           postep=lambda z, r: print(f"\r   zapytania {z}/{r}", end="", flush=True))
    print()
    ceny = {str(k): svc.cena_przejazdu(p, k) for k in (1, 2)}   # grosze albo None (klasa wyprzedana / brak)
    teraz = datetime.now()
    return {
        "meta": {
            "nr": nr, "dlugosc": dlugosc, "pociag": f"{kategoria} {numer} {nazwa}", "kategoria": kategoria,
            "numer": numer, "od": od, "do": do, "odjazd": odjazd, "czas_jazdy_min": czas_min, "klasy": [1, 2],
            "zebrano": teraz.isoformat(timespec="seconds"),
            "godzin_do_odjazdu": round((datetime.fromisoformat(odjazd) - teraz).total_seconds() / 3600, 1),
            "czas_zbierania_s": round(time.time() - t0),
            "stacje": tr["stacje"],                        # pelne dane stacji (eva, godziny) - potrzebne do cen
        },
        "dane": dane,                                       # {"stacje", "zmiana_mozliwa", "miejsca", "zapytania"}
        "ceny": {"caly": ceny, "odcinki": {}},              # odcinki uzupelnia analiza_wag.py --ceny
    }


def main(argv):
    ponow = "--ponow" in argv
    numery = {int(a) for a in argv if a.isdigit()}
    os.makedirs(KATALOG, exist_ok=True)
    wpisy = sorted((w for w in TRASY if not numery or w[0] in numery), key=lambda w: w[4])
    for wpis in wpisy:
        nr, _, od, do, odjazd, numer, nazwa = wpis
        plik = sciezka(nr, numer, nazwa)
        if os.path.exists(plik) and not ponow:
            print(f"[{nr:02d}] {nazwa}: juz zebrane, pomijam")
            continue
        print(f"[{nr:02d}] {numer} {nazwa}: {od} -> {do}, {odjazd}")
        try:
            wynik = zbierz(wpis)
        except (PKPError, ValueError) as e:
            print(f"   BLAD: {e}")
            continue
        with open(plik, "w", encoding="utf-8") as f:
            json.dump(wynik, f, ensure_ascii=False)
        opis_ceny = ", ".join(f"kl. {k}: {v / 100:.2f} zl" if v else f"kl. {k}: brak"
                              for k, v in wynik["ceny"]["caly"].items())
        print(f"   zapisano; miejsc {len(wynik['dane']['miejsca'])}, "
              f"stacji {len(wynik['dane']['stacje'])}, {opis_ceny}")


if __name__ == "__main__":
    main(sys.argv[1:])