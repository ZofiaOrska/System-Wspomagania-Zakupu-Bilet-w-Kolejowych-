"""Rozmowa z PKP: zapytania HTTP (bez logowania). Pilnuje przerwy miedzy zapytaniami.
Stacje to slowniki {"kod": ..., "eva": ..., "grm": ...} (z data/stacje.json)."""
import json
import random
import threading
import time
from datetime import datetime, timedelta

import requests

import config
from backend.pkp import PKPError
from backend.pkp.parsery import godzina_stacji, parsuj_svg, pkp_czas, typ_wagonu

API = config.API_POCIAGI
API_BAZA = config.API_BAZA
HEADERS = {
    "accept": "application/json, text/plain, */*", "content-type": "application/json",
    "accept-language": "pl-PL,pl;q=0.9,en;q=0.8",
    "origin": "https://ebilet.intercity.pl", "referer": "https://ebilet.intercity.pl/",
    "sec-fetch-dest": "empty", "sec-fetch-mode": "cors", "sec-fetch-site": "same-site",
    "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/149.0.0.0 Safari/537.36",
}
HEADERS_GET = {k: v for k, v in HEADERS.items() if k != "content-type"}

_blokada = threading.Lock()
_ostatnie = [0.0]
_sesja = requests.Session()


def _wyslij(metoda, url, **kw):
    """Jedno zapytanie. Przy bledzie polaczenia ponawia (nowa sesja, coraz dluzsza pauza)."""
    global _sesja
    blad = None
    for proba in range(config.PROBY_POLACZENIA):
        try:
            return _sesja.request(metoda, url, timeout=60, **kw)
        except requests.RequestException as e:
            blad = e
            _sesja = requests.Session()
            time.sleep(config.PAUZA_PO_BLEDZIE_S * (proba + 1))
    raise PKPError(f"Blad polaczenia z PKP ({type(blad).__name__}).")


def pkp(metoda, url, przerwa=True, **kw):
    """Jedyne miejsce, ktore wysyla zapytania do PKP. Zwraca (status, tekst).
    przerwa=True: czeka miedzy zapytaniami (zbieranie danych). przerwa=False: bez czekania (to, na co czeka uzytkownik)."""
    if not przerwa:
        try:
            r = _wyslij(metoda, url, **kw)
        finally:
            _ostatnie[0] = time.monotonic()
        return r.status_code, r.text
    with _blokada:
        czekaj = _ostatnie[0] + config.PRZERWA_S + random.uniform(0, config.PRZERWA_LOSOWA_S) - time.monotonic()
        if czekaj > 0:
            time.sleep(czekaj)
        try:
            r = _wyslij(metoda, url, **kw)
        finally:
            _ostatnie[0] = time.monotonic()
    return r.status_code, r.text


def _zapytanie_o_polaczenia(od, do, data, godzina):
    """Cialo zapytania wyszukajPolaczenia. data = 'rrrr-mm-dd', godzina = 'gg:mm'."""
    nastepny = (datetime.strptime(data, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")
    body = {
        "metoda": "wyszukajPolaczenia", "wersja": "1.6.20_mobile",
        "url": f"https://ebilet.intercity.pl/wyszukiwanie?dwyj={data}&swyj={od['kod']}&sprzy={do['kod']}"
               f"&time={godzina.replace(':', '%3A')}&przy=0&sprzez=&ticket100=1010&ticket50=&polbez=0",
        "dataWyjazdu": f"{data} {godzina[:2]}:00:00", "dataPrzyjazdu": f"{nastepny} 23:59:59",
        "stacjaWyjazdu": od["kod"], "stacjaPrzyjazdu": do["kod"], "stacjePrzez": [],
        "czasNaPrzesiadkeMin": 0, "czasNaPrzesiadkeMax": 1440, "liczbaPrzesiadekMax": 0,
        "polaczeniaBezposrednie": 0, "polaczeniaNajszybsze": 0, "liczbaPolaczen": 0,
        "kategoriePociagow": [], "kodyPrzewoznikow": [], "rodzajeMiejsc": [], "typyMiejsc": [],
        "atrybutyHandlowe": [], "braille": 0, "urzadzenieNr": 956,
    }
    return body


def szukaj_polaczen(od, do, data, godzina):
    """Bezposrednie pociagi TLK/IC w danym dniu. data = 'rrrr-mm-dd', godzina = 'gg:mm'."""
    body = _zapytanie_o_polaczenia(od, do, data, godzina)
    status, tekst = pkp("POST", API, headers=HEADERS, json=body)
    try:
        wynik = json.loads(tekst)
    except ValueError:
        raise PKPError(f"PKP zwrocilo {status} i nieczytelna odpowiedz.")
    if wynik.get("bledy"):
        raise PKPError(f"PKP zwrocilo blad: {wynik['bledy'][0].get('opisy', wynik['bledy'][0])}")
    pociagi = []
    for p in wynik.get("polaczenia", []):
        if len(p["pociagi"]) != 1:                     # przesiadka = wiecej niz jeden element
            continue
        x = p["pociagi"][0]
        if x["nrPociagu"] == 0 or x["kategoriaPociagu"] not in ("TLK", "IC"):
            continue
        pociagi.append({
            "kategoria": x["kategoriaPociagu"], "numer": x["nrPociagu"], "nazwa": x["nazwaPociagu"],
            "odjazd": x["dataWyjazdu"][:16], "przyjazd": x["dataPrzyjazdu"][:16],
            "czas_jazdy_min": x["czasJazdy"],
        })
    pociagi.sort(key=lambda t: t["odjazd"])
    return pociagi


def pobierz_trase(kategoria, numer, od, do, odjazd):
    """Wszystkie stacje miedzy od a do (z flagami wsiadania i wysiadania) + czasy przejazdu.
    Zwraca (lista stacji, datetime odjazdu z od, datetime przyjazdu do do)."""
    status, tekst = pkp("POST", API, headers=HEADERS, json={
        "metoda": "pobierzTrasePrzejazdu", "jezyk": "PL", "wersja": "1.5.10_mobile",
        "url": "https://ebilet.intercity.pl/wybormiejsc",
        "dataWyjazdu": f"{odjazd[:10]}T{odjazd[11:16]}:00",
        "stacjaWyjazdu": od["eva"], "stacjaPrzyjazdu": do["eva"],
        "numerPociagu": numer, "urzadzenieNr": 956})
    if status != 200:
        raise PKPError(f"PKP zwrocilo {status} przy pobieraniu trasy.")
    try:
        wpisy = json.loads(tekst)["trasePrzejezdu"]["trasaPrzejazdu"]
    except (ValueError, KeyError, TypeError):
        raise PKPError("Nieoczekiwana odpowiedz PKP (trasa).")
    ev = [int(s["stacja"]) for s in wpisy]
    try:
        i, j = ev.index(od["eva"]), ev.index(do["eva"])
    except ValueError:
        raise PKPError("Pociag nie zatrzymuje sie na wybranych stacjach.")
    if i >= j:
        raise PKPError("Nieprawidlowy kierunek trasy.")
    wpisy = wpisy[i:j + 1]
    stacje = []
    for k, s in enumerate(wpisy):
        minuty = None
        if k + 1 < len(wpisy):
            nast = wpisy[k + 1]
            if (nast.get("dataPrzyjazdu") or nast.get("dataWyjazdu")) and (s.get("dataWyjazdu") or s.get("dataPrzyjazdu")):
                minuty = int((godzina_stacji(nast, "dataPrzyjazdu", "dataWyjazdu")      # stacja bez godzin (np. techniczna)
                              - godzina_stacji(s, "dataWyjazdu", "dataPrzyjazdu")).total_seconds() // 60)   # nie ma czasu przejazdu
        stacje.append({"nazwa": s["nazwaStacji"], "peron": s.get("peron") or "", "tor": s.get("tor") or "",
                       "minuty_do_nastepnej": minuty,
                       # dodatkowe pola dla zbierania danych: kazdy odcinek pytamy o swoje godziny
                       "eva": int(s["stacja"]),
                       "wsiadanie": bool(s.get("dozwoloneWsiadanie")),
                       "wysiadanie": bool(s.get("dozwoloneWysiadanie")),
                       "przyjazd": pkp_czas(s["dataPrzyjazdu"]).isoformat(timespec="minutes") if s.get("dataPrzyjazdu") else None,
                       "odjazd": pkp_czas(s["dataWyjazdu"]).isoformat(timespec="minutes") if s.get("dataWyjazdu") else None})
    return (stacje, godzina_stacji(wpisy[0], "dataWyjazdu", "dataPrzyjazdu"),
            godzina_stacji(wpisy[-1], "dataPrzyjazdu", "dataWyjazdu"))


def pobierz_sklad(kategoria, numer, od, do, d, a, przerwa=True):
    """Wagony jadace na calym przedziale. d, a = odjazd z od / przyjazd do do ('rrrrmmddggmm')."""
    url = f"{API_BAZA}/grm/sklad/wbnet/{kategoria}/{numer}/{a}/{od['grm']}/{d}/{do['grm']}"
    status, tekst = pkp("GET", url, headers=HEADERS_GET, przerwa=przerwa)
    if status == 404:
        return []
    if status != 200:
        raise PKPError(f"PKP zwrocilo {status} przy pobieraniu skladu.")
    try:
        sk = json.loads(tekst)
        schematy = sk.get("wagonySchemat", {})
        niedostepne = set(sk.get("wagonyNiedostepne", []))
        wagony = []
        for w in sk.get("wagony", []):
            if w in niedostepne or str(w) not in schematy:
                continue
            wagony.append({
                "numer": w, "schemat": schematy[str(w)], "typ": typ_wagonu(schematy[str(w)]),
                "klasy": [k for k, lista in ((1, sk.get("klasa1", [])), (2, sk.get("klasa2", []))) if w in lista],
                "rower": "309" in sk.get("wagonyUdogodnienia", {}).get(str(w), []),
            })
    except (ValueError, TypeError, AttributeError):
        raise PKPError("Nieoczekiwana odpowiedz PKP (sklad).")
    return wagony


def pobierz_miejsca_wagonu(kategoria, numer, wagon, schemat, d, a, od, do):
    """Lista miejsc wagonu na przedziale od -> do (patrz parsuj_svg) albo None, gdy wagonu tam nie ma."""
    url = f"{API_BAZA}/grm/wagon/svg/wbnet/{kategoria}/{numer}/{wagon}/{schemat}/{d}/{a}/{od['grm']}/{do['grm']}"
    status, tekst = pkp("GET", url, headers=HEADERS_GET)
    if status == 404:
        return None
    if status != 200 or "<svg" not in tekst[:300]:
        raise PKPError(f"PKP zwrocilo {status} przy pobieraniu wagonu.")
    return parsuj_svg(tekst)


def link_do_biletu(od, do, odjazd):
    """Adres strony PKP z wyszukanym przejazdem. odjazd = 'rrrr-mm-ddTgg:mm'."""
    return (f"https://ebilet.intercity.pl/wyszukiwanie?dwyj={odjazd[:10]}&swyj={od['kod']}"
            f"&sprzy={do['kod']}&time={odjazd[11:13]}%3A{odjazd[14:16]}"
            f"&przy=0&sprzez=&ticket100=1010&ticket50=&polbez=0")


# ---------- ceny (sprawdzCenyLite) ----------
def cena_przejazdu(kategoria, numer, od, do, odjazd, klasa):
    """Cena biletu (w groszach) na przejazd od -> do danym pociagiem w danej klasie albo None, gdy PKP jej nie poda.
    Dwa zapytania: wyszukajPolaczenia (daje idPolaczenia), potem sprawdzCenyLite z tym identyfikatorem.
    Ceny sa dodatkiem, wiec blad nigdy nie przerywa planu. odjazd = 'rrrr-mm-ddTgg:mm'."""
    try:
        status, tekst = pkp("POST", API, headers=HEADERS,
                            json=_zapytanie_o_polaczenia(od, do, odjazd[:10], odjazd[11:16]))
        for p in json.loads(tekst).get("polaczenia", []):
            x = p["pociagi"][0] if len(p.get("pociagi", [])) == 1 else None
            if not x or x["nrPociagu"] != numer or x["dataWyjazdu"][:16].replace(" ", "T") != odjazd:
                continue
            status, tekst = pkp("POST", f"{API_BAZA}/server/public/endpoint/Sprzedaz", headers=HEADERS, json={
                "metoda": "sprawdzCenyLite", "wersja": "1.6.20_mobile", "url": "https://ebilet.intercity.pl/wyszukiwanie",
                                "jezyk": "PL", "biletTyp": 1, "urzadzenieNr": 956,
                "ofertyZaznaczone": [{"ofertaKod": 4, "uwzglednic": 0}, {"ofertaKod": 14, "uwzglednic": 0},
                                     {"ofertaKod": 15, "uwzglednic": 0}],
                "polaczenia": [{"idPolaczenia": p["idPolaczenia"], "odcinki": [{
                    "wyjazdData": x["dataWyjazdu"], "stacjaOdKod": x["stacjaWyjazdu"], "stacjaDoKod": x["stacjaPrzyjazdu"],
                    "pociagNr": x["nrPociagu"], "kategoriaPociagu": x["kategoriaPociagu"]}]}],
                "podrozni": [{"kodZakupowyZnizki": 1010}]})
            if status != 200:
                return None
            for c in json.loads(tekst)["cenyPolaczen"]:
                ceny = [e["cena"] for e in c.get("ceny", []) if e.get("klasa") == klasa and e.get("rodzajMiejscaKod") == 1]
                if ceny:
                    return min(ceny)                 # najnizsza oferta (np. cena promocyjna) w tej klasie
            return None
    except (PKPError, ValueError, KeyError, TypeError, IndexError):
        return None
    return None
