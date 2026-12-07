"""Testy jednostkowe filtrow, parserow i przygotowania danych (filtry.py, parsery.py, plan_service.py)
oraz test algorytmu na rzeczywistych danych zapisanych do analizy wrazliwosci."""
import glob
import json
import os
import time
from datetime import datetime

import pytest

import config
from backend import plan_service as svc
from backend.core import algorytm, filtry
from backend.core.algorytm import STOI, uloz_plan
from backend.pkp import PKPError, klient, parsery
from backend.tests.config_test import KORZEN, stacje_testowe, trasa_testowa
from backend.tests.test_algorytm import sprawdz_plan


# ------------------------------------ filtry ------------------------------------
def miejsce(klasa=2, wolne=True, spec=""):
    return {"nr": 1, "klasa": klasa, "wolne": wolne, "specjalne": spec}


def test_filtry_pasuje_miejsce():
    assert filtry.pasuje_miejsce(miejsce(), {2})
    assert not filtry.pasuje_miejsce(miejsce(klasa=1), {2})
    assert not filtry.pasuje_miejsce(miejsce(wolne=False), {2})
    assert not filtry.pasuje_miejsce(miejsce(spec="7"), {2})
    assert filtry.pasuje_miejsce(miejsce(klasa=1), {1, 2})


def test_filtry_kwalifikuje_ignoruje_zajetosc():
    assert filtry.kwalifikuje(miejsce(wolne=False), {2})
    assert not filtry.kwalifikuje(miejsce(spec="1"), {2})
    assert not filtry.kwalifikuje(miejsce(klasa=1), {2})


def test_filtry_pierwsze_pasujace():
    lista = [miejsce(wolne=False), miejsce(spec="3"), {**miejsce(), "nr": 3}, {**miejsce(), "nr": 4}]
    assert filtry.pierwsze_pasujace(lista, {2})["nr"] == 3
    assert filtry.pierwsze_pasujace([miejsce(wolne=False)], {2}) is None


def test_filtry_wagony_i_opcje_skladu():
    wagony = [{"numer": 1, "klasy": [1]}, {"numer": 2, "klasy": [2]}, {"numer": 3, "klasy": [1, 2]}]
    assert [w["numer"] for w in filtry.wybierz_wagony(wagony, {1})] == [1, 3]
    assert [w["numer"] for w in filtry.wybierz_wagony(wagony, {2})] == [2, 3]
    assert filtry.opcje_skladu(wagony) == {"klasa1": True, "klasa2": True}
    assert filtry.opcje_skladu([{"numer": 2, "klasy": [2]}]) == {"klasa1": False, "klasa2": True}


# ------------------------------------ parsery ------------------------------------
SVG = """<svg width="400" height="120" xmlns="http://www.w3.org/2000/svg">
<g id="w1-grp-1" transform="translate(10,20)" aria-label="Miejsce 11 klasa 2"><image class="place" x="5" y="7" status="1" transform="translate(1,2)"/></g>
<g id="w1-grp-2" aria-label="Miejsce 12 klasa 2"><image class="place" x="30" y="7" status="0"/></g>
<g id="w1-grp-3" aria-label="Miejsce 13 klasa 1"><image class="place" x="60" y="7" status="1"/><eic:special ref="7"/></g>
<g id="w1-grp-4" aria-label="Miejsce 14 klasa 2 rower"><image class="place" x="90" y="7" status="1"/></g>
<g id="w1-grp-5" aria-label="Miejsce 15 klasa 2"><image class="place" x="3" y="4" status="1" transform="matrix(1 0 0 1 3 4)"/></g>
<g id="w1-grp-6" aria-label="Schowek"><image class="place" x="1" y="1" status="1"/></g>
</svg>"""


def test_parsuj_svg_numer_klasa_status_specjalne():
    m = {x["nr"]: x for x in parsery.parsuj_svg(SVG)}
    assert sorted(m) == [11, 12, 13, 14, 15]                      # element bez numeru miejsca jest pomijany
    assert (m[11]["klasa"], m[11]["wolne"], m[11]["specjalne"]) == (2, True, "")
    assert m[12]["wolne"] is False
    assert (m[13]["klasa"], m[13]["specjalne"]) == (1, "7")
    assert m[14]["specjalne"] == "1"                              # miejsce dla rowerow


def test_parsuj_svg_polozenie_sumuje_przesuniecia():
    m = {x["nr"]: x for x in parsery.parsuj_svg(SVG)}
    assert m[11]["xy"] == (5 + 10 + 1, 7 + 20 + 2)                # wspolrzedne + grupa + element
    assert m[12]["xy"] == (30, 7)
    assert m[15]["xy"] == (3 + 3, 4 + 4)                          # przesuniecie zapisane macierza
    assert m[11]["wym"] == (400.0, 120.0)


def test_parsuj_svg_pusty():
    assert parsery.parsuj_svg("<svg width='10' height='10'></svg>") == []


def test_pkp_czas_i_znacznik():
    assert parsery.pkp_czas("Thu Nov 12 10:25:00 CET 2026") == datetime(2026, 11, 12, 10, 25)
    assert parsery.pkp_czas("2026-12-06T14:53:00") == datetime(2026, 12, 6, 14, 53)
    assert parsery.znacznik(datetime(2026, 12, 6, 14, 53)) == "202612061453"
    with pytest.raises(PKPError):
        parsery.pkp_czas("to nie jest data")


def test_godzina_stacji_uzywa_zapasowej():
    s = {"dataWyjazdu": "2026-12-06T10:00:00"}
    assert parsery.godzina_stacji(s, "dataPrzyjazdu", "dataWyjazdu") == datetime(2026, 12, 6, 10, 0)


def test_typ_wagonu():
    assert parsery.typ_wagonu("1,2,WITHOUT_COMPARTMENTS") == "bez"
    assert parsery.typ_wagonu("1,2,WITH_COMPARTMENTS") == "przedzialowy"
    assert parsery.typ_wagonu("1,2,MIXED") == "mieszany"


# --------------------------- kolejnosc wagonow i polozenia ---------------------------
@pytest.mark.parametrize("poczatkowa,nowa,oczekiwana", [
    ([], [1, 2, 3], [1, 2, 3]),
    ([1, 2, 3], [1, 2], [1, 2, 3]),
    ([1, 2, 3], [1, 2, 3, 4], [1, 2, 3, 4]), 
    ([1, 2, 3], [4, 1, 2, 3], [4, 1, 2, 3]),         
    ([1, 2, 3], [3, 9], [1, 2, 3, 9])
])

def test_scalanie_kolejnosci_wagonow(poczatkowa, nowa, oczekiwana):
    k = list(poczatkowa)
    svc._scal_kolejnosc(k, nowa)
    assert k == oczekiwana


def test_polozenia_miejsc_w_skladzie():
    miejsca = {
        "1-1": {"wagon": 1, "xy": (10, 5), "wym": (400, 100)},
        "2-1": {"wagon": 2, "xy": (20, 6), "wym": (400, 100)},
        "3-1": {"wagon": 3, "xy": (10, 50), "wym": (400, 100)},
        "4-1": {"wagon": 4, "xy": None, "wym": (400, 100)},
    }
    svc._dodaj_polozenia(miejsca, [1, 2, 3, 4])
    assert miejsca["1-1"]["poz"] == (10, 5)
    assert miejsca["2-1"]["poz"] == (420, 6)
    assert miejsca["3-1"]["poz"] == (800 + 10, 50)
    assert miejsca["4-1"]["poz"] is None


# ------------------------------- zbieranie danych -------------------------------
class FalszywePKP:
    """Atrapa serwera PKP dla trasy: 5 stacji, stacja 2 techniczna (bez wsiadania i wysiadania).
    Odcinki aktywne: 0-1, 1-3, 3-4. Wagon 1 (klasa 2), wagon 2 (klasa 1)."""

    def __init__(self, nazwy):
        self.nazwy = nazwy
        self.eva = [svc.STACJE[n]["eva"] for n in nazwy]
        self.zapytania = 0
        self.sklad = [{"numer": 1, "schemat": "1,WITH_COMPARTMENTS", "klasy": [2]},
                      {"numer": 2, "schemat": "2,WITH_COMPARTMENTS", "klasy": [1]}]
        # miejsce -> {indeks stacji poczatku odcinka aktywnego: stan} ; None = wagonu nie ma
        self.stany = {11: {0: True, 1: False, 3: True},
                      12: {0: True, 1: None, 3: True},
                      13: {0: False, 1: True, 3: True}}

    def pobierz_sklad(self, kategoria, numer, od, do, d, a, przerwa=True):
        self.zapytania += 1
        return self.sklad

    def pobierz_miejsca_wagonu(self, kategoria, numer, wagon, schemat, d, a, od, do):
        self.zapytania += 1
        k = self.eva.index(od["eva"])
        lista = []
        for nr, stany in self.stany.items():
            if stany[k] is None:
                continue
            lista.append({"nr": nr, "klasa": 2, "wolne": stany[k], "specjalne": "", "xy": (10 * nr, 5), "wym": (400, 100)})
        lista.append({"nr": 14, "klasa": 2, "wolne": True, "specjalne": "7", "xy": (1, 1), "wym": (400, 100)})   # specjalne
        lista.append({"nr": 15, "klasa": 1, "wolne": True, "specjalne": "", "xy": (2, 2), "wym": (400, 100)})    # inna klasa
        return lista


@pytest.fixture
def pkp(monkeypatch):
    nazwy = stacje_testowe(5)
    f = FalszywePKP(nazwy)
    monkeypatch.setattr(klient, "pobierz_sklad", f.pobierz_sklad)
    monkeypatch.setattr(klient, "pobierz_miejsca_wagonu", f.pobierz_miejsca_wagonu)
    f.trasa = trasa_testowa(nazwy, flagi=[(True, True), (True, True), (False, False), (True, True), (True, True)])
    return f


def test_zbierz_dane_ciagi_dostepnosci(pkp):
    dane = svc.zbierz_dane(("IC", 1, pkp.nazwy[0], pkp.nazwy[-1], "2026-12-06T10:00"), pkp.trasa, {"klasy": {2}})
    m = {x["nr"]: x["wolne"] for x in dane["miejsca"]}
    assert sorted(m) == [11, 12, 13]                    # bez miejsca specjalnego (14) i miejsca klasy 1 (15)
    assert m[11] == "1001"                              # odcinek 1-3 obejmuje odcinki rozkladowe 1 i 2
    assert m[12] == "1--1"                              # wagonu brak w skladzie na odcinku 1-3
    assert m[13] == "0111"
    assert dane["zmiana_mozliwa"] == [True, True, False, True, True]
    assert dane["stacje"] == pkp.nazwy


def test_zbierz_dane_liczba_zapytan(pkp):
    """Liczba zapytan wynosi n * (1 + W): n = 3 odcinki aktywne, W = 1 wagon wybranej klasy."""
    dane = svc.zbierz_dane(("IC", 1, pkp.nazwy[0], pkp.nazwy[-1], "2026-12-06T10:00"), pkp.trasa, {"klasy": {2}})
    assert dane["zapytania"] == 3 * (1 + 1) == pkp.zapytania


def test_zbierz_dane_brak_kodow_stacji(pkp):
    pkp.trasa[1]["eva"] = 999999999
    with pytest.raises(ValueError, match="Brak kodow PKP"):
        svc.zbierz_dane(("IC", 1, pkp.nazwy[0], pkp.nazwy[-1], "2026-12-06T10:00"), pkp.trasa, {"klasy": {2}})


def test_zbierz_dane_anulowanie(pkp):
    with pytest.raises(svc.Przerwano):
        svc.zbierz_dane(("IC", 1, pkp.nazwy[0], pkp.nazwy[-1], "2026-12-06T10:00"), pkp.trasa, {"klasy": {2}},
                        anuluj=lambda: True)
    assert pkp.zapytania == 0


def test_zbierz_dane_a_potem_plan(pkp):
    """Dane z zbierz_dane trafiaja do algorytmu: plan sklada sie z miejsc wolnych na swoich odcinkach."""
    p = ("IC", 1, pkp.nazwy[0], pkp.nazwy[-1], "2026-12-06T10:00")
    dane = svc.zbierz_dane(p, pkp.trasa, {"klasy": {2}})
    plan = uloz_plan(dane, w1=0.5, w2=1)
    # miejsca 11 i 12 sa wolne na odcinku 1 (to samo F1); remis rozstrzyga odleglosc do miejsca 13, a 12 jest blizej
    assert [(o["od"], o["do"], o["miejsce"]) for o in plan["odcinki"]] == [(0, 1, "1-12"), (1, 4, "1-13")]
    assert plan["R"] == 10
    sprawdz_plan(dane, plan, 0.5, 1)
    assert [o["miejsce"] for o in uloz_plan(dane)["odcinki"]] == [STOI]          # przy w1 = 3 zmiana sie nie oplaca
    opis = svc.opisz_plan(plan, {"stacje": pkp.trasa}, dane, ceny={(0, 1): 1000})
    assert opis["odcinki"][0]["cena"] == 1000 and opis["odcinki"][0]["stoi"] is False
    assert opis["Z"] == 1 and opis["S"] == 3


# --------------------------- algorytm na rzeczywistych danych ---------------------------
PLIKI = sorted(glob.glob(os.path.join(KORZEN, "analiza_wrazliwosci", "zebrane_dane", "*.json")))


def kursy_rzeczywiste():
    for plik in PLIKI:
        with open(plik, encoding="utf-8") as f:
            k = json.load(f)
        for klasa in (1, 2):
            miejsca = [m for m in k["dane"]["miejsca"] if m["klasa"] == klasa]
            if miejsca:
                yield pytest.param({**k["dane"], "miejsca": miejsca}, id=f"{k['meta']['pociag']}-kl{klasa}")


@pytest.mark.skipif(not PLIKI, reason="brak zebranych danych kursow")
@pytest.mark.parametrize("dane", list(kursy_rzeczywiste()))
def test_plan_na_rzeczywistych_kursach(dane):
    plan = uloz_plan(dane)
    sprawdz_plan(dane, plan, algorytm.W1, algorytm.W2)
    assert plan["F1"] <= 0                                          # nie gorzej niz cala trasa bez miejsca
    n = len(dane["stacje"]) - 1
    zm = algorytm.zmiana_mozliwa(dane)
    stacje = [i for i in range(n + 1) if i in (0, n) or zm[i]]
    if any(all(m["wolne"][i] == "1" for i in range(n)) for m in dane["miejsca"]):
        assert plan["Z"] == 0 and plan["S"] == len(stacje) - 1      # jest miejsce na calej trasie


# ------------------------------- czas obliczen algorytmu -------------------------------
@pytest.mark.parametrize("n,k", [(8, 400), (16, 400), (32, 400)])
def test_czas_obliczen_algorytmu(n, k):
    import random
    rng = random.Random(5)
    dane = {"stacje": [f"S{i}" for i in range(n + 1)],
            "miejsca": [{"id": f"1-{j}", "wagon": 1, "nr": j,
                         "wolne": "".join("1" if rng.random() < 0.6 else "0" for _ in range(n)),
                         "poz": (rng.random() * 500, rng.random() * 100)} for j in range(k)]}
    t = time.perf_counter()
    uloz_plan(dane)
    czas = time.perf_counter() - t
    print(f"CZAS n={n} |J|={k}: {czas * 1000:.0f} ms")
    assert czas < 1.0