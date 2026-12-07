# PKP Seat Finder

System wspomagania wyboru miejsc w pociągach PKP Intercity (TLK/IC): gdy nie ma jednego wolnego miejsca
na całą trasę, układa przejazd z kilku miejsc (z jak najmniejszą liczbą zmian) i opcjonalnie sprawdza,
czy bilet stojący na dany odcinek da się faktycznie kupić.

## Uruchomienie
```
pip install -r requirements.txt
python -m backend.app
```
Potem otwórz http://127.0.0.1:5000 (polecenie wykonuj w katalogu głównym projektu).

## Struktura
- `config.py` – stałe (przerwa między zapytaniami do PKP, cache, limity)
- `data/stacje.json` – stacje z kodami `kod` / `eva` / `grm`
- `backend/endpointy.py` – adresy `/api/...` wołane przez stronę
- `backend/plan_service.py` – scenariusz: trasa → jedno miejsce → zbieranie danych → plan → weryfikacja stania
- `backend/core/` – logika bez sieci: `algorytm.py` (DP), `filtry.py` (reguły wyboru miejsc)
- `backend/pkp/` – rozmowa z PKP: `klient.py`, `parsery.py`, `sesja_goscia.py`
- `backend/tests/` – testy (`python -m backend.tests.test_algorytm`)
- `frontend/` – strona główna i strona pociągu
