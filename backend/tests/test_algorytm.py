"""Testy jednostkowe algorytmu ukladania planu (backend/core/algorytm.py)"""
import itertools
import random

import pytest

from backend.core.algorytm import STOI, odleglosc, uloz_plan, zmiana_mozliwa

LICZBA_LOSOWYCH = 1000
WAGI = [0.5, 1, 2, 3, 5]


def dane_z(wolne, poz=None, zmiana=None):
    """wolne: {id: 'ciag 1/0 po odcinkach rozkladowych'}, poz: {id: (x, y)}, zmiana: lista bool po stacjach."""
    n = len(next(iter(wolne.values())))
    miejsca = [{"id": mid, "wagon": 1, "nr": i + 1, "wolne": w, "klasa": 2, "poz": (poz or {}).get(mid)}
               for i, (mid, w) in enumerate(wolne.items())]
    dane = {"stacje": [f"S{i}" for i in range(n + 1)], "miejsca": miejsca}
    if zmiana is not None:
        dane["zmiana_mozliwa"] = zmiana
    return dane


def stany_modelu(dane, plan):
    """Plan jako lista stanow po odcinkach MODELU (miedzy stacjami, na ktorych mozliwa jest zmiana miejsca)."""
    n = len(dane["stacje"]) - 1
    zmiana = zmiana_mozliwa(dane)
    stacje = [i for i in range(n + 1) if i in (0, n) or zmiana[i]]
    return [next(o["miejsce"] for o in plan["odcinki"] if o["od"] <= stacje[k] and o["do"] >= stacje[k + 1])
            for k in range(len(stacje) - 1)]


def kryteria(stany, poz, w1, w2):
    """(F1, R) policzone dla ciagu stanow na odcinkach modelu."""
    S = sum(s is not STOI for s in stany)
    Z = sum(a != b for a, b in zip(stany, stany[1:]))
    R = sum(odleglosc(poz.get(a), poz.get(b)) for a, b in zip(stany, stany[1:])
            if a != b and a is not STOI and b is not STOI)
    return w1 * Z - w2 * S, R, Z, S


def pelny_przeglad(dane, w1, w2):
    """Najlepsza para (F1, R) wsrod wszystkich przydzialow miejsc do odcinkow modelu (przeglad zupelny, bez algorytmu programowania dynamicznego)."""
    n = len(dane["stacje"]) - 1
    zmiana = zmiana_mozliwa(dane)
    stacje = [i for i in range(n + 1) if i in (0, n) or zmiana[i]]
    wolne = {m["id"]: [all(m["wolne"][i] == "1" for i in range(stacje[k], stacje[k + 1]))
                       for k in range(len(stacje) - 1)] for m in dane["miejsca"]}
    poz = {m["id"]: m["poz"] for m in dane["miejsca"]}
    opcje = [[mid for mid, w in wolne.items() if w[k]] + [STOI] for k in range(len(stacje) - 1)]
    najlepsza = None
    for ciag in itertools.product(*opcje):
        f1, r, _, _ = kryteria(ciag, poz, w1, w2)
        para = (round(f1, 9), round(r, 9))
        if najlepsza is None or para < najlepsza:
            najlepsza = para
    return najlepsza


def sprawdz_plan(dane, plan, w1, w2):
    """ sprawdzenie dla kazdego planu: ciaglosc, miejsca wolne na pokrytych odcinkach, zmiany tylko na dozwolonych stacjach,
    a Z, S, R i F1 zgodne z ich definicja."""
    n = len(dane["stacje"]) - 1
    zmiana = zmiana_mozliwa(dane)
    wolne = {m["id"]: m["wolne"] for m in dane["miejsca"]}
    poz = {m["id"]: m["poz"] for m in dane["miejsca"]}
    odc = plan["odcinki"]
    assert odc[0]["od"] == 0 and odc[-1]["do"] == n
    for a, b in zip(odc, odc[1:]):
        assert a["do"] == b["od"] and a["miejsce"] != b["miejsce"]
        assert zmiana[a["do"]], "zmiana miejsca na stacji, na ktorej nie wolno wsiasc i wysiasc"
    for o in odc:
        if o["miejsce"] is not STOI:
            assert all(wolne[o["miejsce"]][i] == "1" for i in range(o["od"], o["do"]))
    stany = stany_modelu(dane, plan)
    f1, r, z, s = kryteria(stany, poz, w1, w2)
    assert (plan["Z"], plan["S"]) == (z, s)
    assert plan["F1"] == pytest.approx(f1) and plan["R"] == pytest.approx(r, abs=0.01)


def losowe(rng):
    n = rng.randint(2, 6)
    k = rng.randint(1, 4)
    p = rng.choice([0.3, 0.5, 0.8])
    wolne = {f"m{j}": "".join("1" if rng.random() < p else "0" for _ in range(n)) for j in range(k)}
    poz = {mid: (rng.randint(0, 20), rng.randint(0, 20)) for mid in wolne}
    zmiana = [True] + [rng.random() < 0.7 for _ in range(n - 1)] + [True]
    return dane_z(wolne, poz, zmiana)


# ----------------------------przypadki testowe----------------------------------------------------------
def test_przyklad_z_tabeli_3_1():
    """realizacja przykladu z tab. 3.1 (n = 4, trzy miejsca, w1 = 2, w2 = 1): plan optymalny to miejsce 1 na odcinku 1,
    a potem miejsce 3 na odcinkach 2-4, czyli Z = 1, S = 4, F1 = -2."""
    dane = dane_z({"1": "1100", "2": "1010", "3": "0111"})
    plan = uloz_plan(dane, w1=2, w2=1)
    assert (plan["Z"], plan["S"], plan["F1"]) == (1, 4, -2)
    assert [(o["od"], o["do"], o["miejsce"]) for o in plan["odcinki"]] == [(0, 1, "1"), (1, 4, "3")]


@pytest.mark.parametrize("w1,w2", [(w, 1) for w in WAGI])
def test_zgodnosc_z_przegladem_zupelnym(w1, w2):
    """Programowanie dynamiczne daje te same wartosci (F1, R) co przeglad zupelny na losowych danych."""
    rng = random.Random(100 + int(w1 * 10))
    for _ in range(LICZBA_LOSOWYCH // len(WAGI)):
        dane = losowe(rng)
        plan = uloz_plan(dane, w1=w1, w2=w2)
        sprawdz_plan(dane, plan, w1, w2)
        assert (round(plan["F1"], 9), round(plan["R"], 9)) == pelny_przeglad(dane, w1, w2), dane


def test_miejsce_wolne_na_calej_trasie():
    """Gdy jedno miejsce jest wolne na calej trasie: jeden odcinek, Z = 0, S = n, F1 = -w2 * n (podrozdzial 3.2)."""
    plan = uloz_plan(dane_z({"a": "1111", "b": "1011"}), w1=3, w2=1)
    assert (plan["Z"], plan["S"], plan["F1"], len(plan["odcinki"])) == (0, 4, -4, 1)
    assert plan["odcinki"][0]["miejsce"] == "a"


def test_brak_wolnych_miejsc():
    """Gdy zadne miejsce nie jest wolne, cala trasa jest bez gwarancji miejsca: Z = 0, S = 0, F1 = 0."""
    plan = uloz_plan(dane_z({"a": "0000", "b": "0000"}))
    assert (plan["Z"], plan["S"], plan["F1"]) == (0, 0, 0)
    assert [o["miejsce"] for o in plan["odcinki"]] == [STOI]


def test_remis_f1_rozstrzyga_odleglosc():
    """Dwa plany o tym samym F1: wybierane jest miejsce blizsze (kryterium R)."""
    dane = dane_z({"A": "10", "B": "01", "C": "01"}, poz={"A": (0, 0), "B": (1, 0), "C": (10, 0)})
    plan = uloz_plan(dane, w1=1, w2=1)
    assert [o["miejsce"] for o in plan["odcinki"]] == ["A", "B"]
    assert plan["R"] == 1


def test_odleglosc_pomijana_przy_staniu_miedzy_miejscami():
    """Jezeli miedzy dwoma miejscami pasazer jedzie bez miejsca, odleglosc miedzy nimi nie wchodzi do R."""
    dane = dane_z({"A": "100", "B": "001"}, poz={"A": (0, 0), "B": (50, 0)})
    plan = uloz_plan(dane, w1=0.5, w2=1)
    assert [o["miejsce"] for o in plan["odcinki"]] == ["A", STOI, "B"]
    assert plan["R"] == 0


def test_zmiana_miejsca_oplaca_sie_tylko_przy_zysku_wiekszym_niz_w1_do_w2():
    """Dla w1/w2 = 2 zmiana na miejsce siedzace na 2 odcinki nie zmniejsza F1, a na 3 odcinki zmniejsza (podrozdzial 3.2)."""
    dwa = uloz_plan(dane_z({"A": "1100"}), w1=2, w2=1)
    trzy = uloz_plan(dane_z({"A": "1110"}), w1=2, w2=1)
    assert dwa["F1"] == 0
    assert (trzy["F1"], trzy["S"]) == (-1, 3)


def test_stacje_bez_mozliwosci_zmiany_nie_dziela_odcinkow():
    """Stacja, na ktorej nie wolno jednoczesnie wsiasc i wysiasc, nie moze byc miejscem zmiany."""
    # miejsce A jest wolne na odcinkach 1-2, B na odcinkach 2-3; zmiana A -> B bylaby naturalna na stacji 2
    dane = dane_z({"A": "110", "B": "011"}, zmiana=[True, True, False, True])
    plan = uloz_plan(dane, w1=0.5, w2=1)
    granice = {o["od"] for o in plan["odcinki"]} | {o["do"] for o in plan["odcinki"]}
    assert 2 not in granice
    sprawdz_plan(dane, plan, 0.5, 1)


def test_podzakres_trasy():
    """Parametry od i do ograniczaja plan do fragmentu trasy; indeksy w wyniku dotycza pelnej listy stacji."""
    dane = dane_z({"A": "0110", "B": "0010"})
    plan = uloz_plan(dane, od=1, do=3)
    assert plan["odcinki"][0]["od"] == 1 and plan["odcinki"][-1]["do"] == 3
    assert plan["odcinki"][0]["miejsce"] == "A"


def test_brak_wspolrzednych_daje_zerowa_odleglosc():
    plan = uloz_plan(dane_z({"A": "10", "B": "01"}), w1=0.5, w2=1)
    assert plan["R"] == 0


def test_wynik_jest_deterministyczny():
    rng = random.Random(7)
    dane = losowe(rng)
    assert uloz_plan(dane) == uloz_plan(dane)


# ------------------------------ funkcje pomocnicze ------------------------------
def test_odleglosc_taksowkowa():
    assert odleglosc((0, 0), (3, 4)) == 7
    assert odleglosc((5, 1), (2, 5)) == 7
    assert odleglosc((2, 2), (2, 2)) == 0
    assert odleglosc(None, (1, 1)) == 0


def test_zmiana_mozliwa_z_flag_stacji():
    dane = {"stacje": [{"wsiadanie": True, "wysiadanie": True}, {"wsiadanie": True, "wysiadanie": False},
                       {"wsiadanie": False, "wysiadanie": True}, {"wsiadanie": False, "wysiadanie": False}]}
    assert zmiana_mozliwa(dane) == [True, False, False, False]
    assert zmiana_mozliwa({"stacje": ["A", "B"], "zmiana_mozliwa": [True, False]}) == [True, False]