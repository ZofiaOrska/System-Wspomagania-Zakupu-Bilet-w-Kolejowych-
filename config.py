"""Stale aplikacji w jednym miejscu."""
import os

KORZEN = os.path.dirname(os.path.abspath(__file__))
PLIK_STACJE = os.path.join(KORZEN, "data", "stacje.json")
KATALOG_FRONTEND = os.path.join(KORZEN, "frontend")

# ---- PKP ----
API_BAZA = "https://api-gateway.intercity.pl"
API_POCIAGI = f"{API_BAZA}/server/public/endpoint/Pociagi"      # wyszukiwanie, trasa (bez logowania)
API_SPRZEDAZ = f"{API_BAZA}/server/private/endpoint/Sprzedaz"   # wygenerujBilet (wymaga goscia)
SSO = "https://sso.intercity.pl/oauth_server"
URZADZENIE_NR = 956
WERSJA_APLIKACJI = "1.6.20"
PRZERWA_S = 0.5              # minimalna przerwa miedzy zapytaniami do PKP
PRZERWA_LOSOWA_S = 0.5       # plus losowe 0-0,5 s

# ---- aplikacja ----
CACHE_S = 600                # tyle trzymamy trase i gotowy plan
PRZERWA_WERYFIKACJA_S = 6.0  # przerwa miedzy kolejnymi wygenerujBilet

# ---- ochrona dla utraty polaczenia ----
PROBY_POLACZENIA = 4         # ile razy ponawiamy zapytanie po bledzie polaczenia
PAUZA_PO_BLEDZIE_S = 3.0     # pauza przed ponowieniem (razy numer proby)

EMAIL_WERYFIKACJI = "aaabbb@gmail.com"  # adres uzywany przy weryfikacji biletow stojacych
