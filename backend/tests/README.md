Testy systemu

Uruchamianie (z katalogu głównego projektu):

wymgania:
pip install pytest
python -m pytest backend/tests -v

Pojedynczy plik: python -m pytest backend/tests/test_algorytm.py -v 
Z czasami testów: python -m pytest backend/tests -v -s (test czasu wypisuje linie "CZAS ...")

Pliki:

test_algorytm.py – testy jednostkowe algorytmu (przykłady, przypadki brzegowe, porównanie z przeglądem zupełnym)
test_dane.py – parsery, filtry, scalanie wagonów, zbieranie danych, dane rzeczywiste z analiza_wrazliwosci/zebrane_dane
test_integracyjny.py – klient PKP, logowanie gościa, API Flask, zadania w tle, weryfikacja biletów
conftest.py – wspólne funkcje pomocnicze i czyszczenie stanu między testami

Testy nie łączą się z serwerem PKP. Testy na danych rzeczywistych korzystają z plików JSON z folderu analiza_wrazliwosci/zebrane_dane.