"""Wspolne narzedzia testow. Uruchomienie z katalogu glownego projektu:  python -m pytest backend/tests -v"""
import os
import sys
from datetime import datetime, timedelta

import pytest

KORZEN = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if KORZEN not in sys.path:
    sys.path.insert(0, KORZEN)

import config                                    # noqa: E402
from backend import plan_service as svc          # noqa: E402


def stacje_testowe(n):
    """n rzeczywistych stacji ze slownika (rozne kody eva) w stalej kolejnosci."""
    wybrane, widziane = [], set()
    for nazwa, k in svc.STACJE.items():
        if k["eva"] and k["eva"] not in widziane:
            widziane.add(k["eva"])
            wybrane.append(nazwa)
        if len(wybrane) == n:
            break
    return wybrane


def trasa_testowa(nazwy, flagi=None, start="2026-12-06T10:00"):
    """Lista stacji w formacie zwracanym przez klient.pobierz_trase. flagi[i] = (wsiadanie, wysiadanie)."""
    t0 = datetime.fromisoformat(start)
    stacje = []
    for i, nazwa in enumerate(nazwy):
        ws, wy = (flagi[i] if flagi else (True, True))
        czas = (t0 + timedelta(minutes=20 * i)).isoformat(timespec="minutes")
        stacje.append({"nazwa": nazwa, "peron": "1", "tor": "1", "minuty_do_nastepnej": 20,
                       "eva": svc.STACJE[nazwa]["eva"], "wsiadanie": ws, "wysiadanie": wy,
                       "przyjazd": czas, "odjazd": czas})
    return stacje


@pytest.fixture(autouse=True)
def czysty_stan(monkeypatch, tmp_path):
    """Kazdy test zaczyna z pustymi pamieciami podrecznymi i zadaniami; plik diagnostyczny trafia do katalogu tymczasowego."""
    for s in (svc._cache_trasy, svc._cache_skladu, svc._zadania, svc._klucze):
        s.clear()
    monkeypatch.setattr(config, "KORZEN", str(tmp_path))
    yield