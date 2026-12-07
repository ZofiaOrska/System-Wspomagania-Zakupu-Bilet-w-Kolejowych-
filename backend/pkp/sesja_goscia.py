"""Logowanie goscia (OAuth2 + PKCE) i proba wystawienia biletu STOJACEGO.
Oferta w wyszukiwarce nie gwarantuje zakupu - przy wystawianiu bywa blad EP 577 ("wysoka frekwencja").
UWAGA: kazde udane wygenerujBilet zaklada transakcje na kilkanascie minut. Zakup nie jest finalizowany."""
import base64
import hashlib
import re
import time
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.parse import parse_qs, urlparse

import requests

import config

KLIENT_ID = "eic_guest"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/157.0.0.0 Safari/537.36")


def _pozostalo_s(wynik):
    """Ile sekund PKP jeszcze trzyma transakcje. czasNaOplacenie to bezwzgledny czas 'rrrr-mm-dd gg:mm:ss'
    (czas polski), zapasowo zakupMozliwyDo w tym samym zapisie. Brak lub zly zapis -> None."""
    for pole in ("czasNaOplacenie", "zakupMozliwyDo"):
        d = wynik.get(pole)
        if not isinstance(d, str):
            continue
        try:
            koniec = datetime.fromisoformat(d.replace(" ", "T")[:19])
        except ValueError:
            continue
        try:
            teraz = datetime.now(ZoneInfo("Europe/Warsaw")).replace(tzinfo=None)
        except Exception:                                    # brak bazy stref czasowych
            teraz = datetime.now()
        return max(0, int((koniec - teraz).total_seconds()))
    return None


class SesjaGoscia:
    def __init__(self, email):
        self.email = email
        self.s = requests.Session()
        self.s.headers.update({"user-agent": UA, "accept-language": "pl-PL,pl;q=0.9"})
        self.token = None
        self.wygasa = 0

    # ---------- logowanie goscia ----------
    def zaloguj(self):
        verifier = str(uuid.uuid4())  # w przegladarce tez UUID
        digest = hashlib.sha256(verifier.encode()).digest()
        challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
        state = str(uuid.uuid4())

        # 1. formularz -> _csrf (i ciasteczka sesji)
        r = self.s.get(f"{config.SSO}/oauth/register", params={
            "client_id": KLIENT_ID, "response_type": "code", "type": "guest",
            "state": state, "code_challenge": challenge, "t_m": "S256", "lang": "pl"})
        r.raise_for_status()
        m = (re.search(r'name=["\']_csrf["\'][^>]*value=["\']([^"\']+)', r.text)
             or re.search(r'value=["\']([^"\']+)["\'][^>]*name=["\']_csrf["\']', r.text))
        if not m:
            raise RuntimeError("Nie znaleziono _csrf w formularzu (zmiana strony albo blokada bota).")
        csrf = m.group(1)

        # 2. rejestracja goscia (bez podazania za przekierowaniem)
        r = self.s.post(f"{config.SSO}/register/guest", allow_redirects=False, data={
            "_csrf": csrf, "client_id": KLIENT_ID, "code_challenge": challenge,
            "t_m": "S256", "state": state, "email": self.email,
            "email-repeat": self.email, "consent_terms": "on"})
        if r.status_code != 303:
            raise RuntimeError(f"register/guest: oczekiwano 303, jest {r.status_code}")
        loc = r.headers["Location"]
        frag = parse_qs(urlparse(loc).fragment)
        if frag.get("state", [None])[0] != state:
            raise RuntimeError("state sie nie zgadza")
        code = frag["code"][0]

        # 3. wymiana kodu na token
        r = self.s.get(f"{config.SSO}/oauth/token/code/{code}", params={"code_verifier": verifier},
                       headers={"origin": "https://ebilet.intercity.pl",
                                "referer": "https://ebilet.intercity.pl/"})
        r.raise_for_status()
        dane = r.json()
        self.token = dane["access_token"]
        self.wygasa = time.time() + dane.get("expires_in", 3600) - 60

    def _naglowki(self):
        if not self.token or time.time() > self.wygasa:
            self.zaloguj()
        return {
            "authorization": f"Bearer {self.token}",
            "accept": "application/json",
            "content-type": "application/json",
            "app-version": config.WERSJA_APLIKACJI,
            f"app-version-{config.WERSJA_APLIKACJI}": "",
            "origin": "https://ebilet.intercity.pl",
            "referer": "https://ebilet.intercity.pl/",
        }

    # ---------- weryfikacja stania ----------
    def czy_stojacy_mozliwy(self, od_kod, do_kod, pociag, wyjazd, klasa=2):
        """wyjazd: 'YYYY-MM-DD HH:MM:SS'. Zwraca (True, {"cena", "pozostalo_s"}) albo (False, kod_bledu).
        pozostalo_s = ile sekund PKP trzyma transakcje (z czasNaOplacenie albo zakupMozliwyDo), None gdy brak."""
        payload = {
            "urzadzenieNr": config.URZADZENIE_NR, "metoda": "wygenerujBilet", "jezyk": "PL",
            "biletTyp": 1, "ofertaKod": 1, "liczbaRowerow": 0,
            "podrozni": [{"kodZakupowyZnizki": 1010, "spolkaKolejowaKod": 0}],
            "odcinki": [{
                "wyjazdData": wyjazd, "stacjaOdKod": od_kod, "stacjaDoKod": do_kod,
                "pociagNr": pociag, "klasa": klasa,
                "miejsca": [{"miejsceTypKod": 0, "usytowanieKod": 0,
                             "wyborMiejscaRodzaj": 0, "wagonNr": 0,
                             "miejsceNr": 0, "plecKod": 0}]}],
            "wersja": config.WERSJA_APLIKACJI,
            "url": "https://ebilet.intercity.pl/podsumowanie?fromLogin=true",
        }
        r = self.s.post(config.API_SPRZEDAZ, json=payload, headers=self._naglowki())
        r.raise_for_status()
        wynik = r.json()
        if wynik.get("bledy"):
            return False, wynik["bledy"][0].get("kod")      # np. 577
        return True, {"cena": wynik.get("cenaBilet"), "pozostalo_s": _pozostalo_s(wynik)}